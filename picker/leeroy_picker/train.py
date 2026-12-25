"""Trains the picker: DeBERTa-v3-base with one number as its answer, on pairs of a person's line and a
model's in the same place. The loss is Bradley-Terry's, weighted: the higher the person's line scores above
the other, the smaller it is.

It trains on one file and never on a held-out row; holdouts.jsonl is only scored after each epoch, for the
log. Nothing is chosen by that: the weights kept are always the last ones, and the gate decides.

A stopped training goes on from its last checkpoint as if it had not been stopped. torch and transformers
are imported when it starts; nothing is ever downloaded."""
import json
import math
import os
import random
import shutil
import time
from array import array
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from .files import Failed, Refused, check_out, read_jsonl, sha256
from .score import TOKENIZER, VERSION, Encoder, Line, compared, digest

WARM_UP = 0.1           # the part of the steps in which the rate rises
WEIGHT_DECAY = 0.01
GRAD_MAX = 1.0
POOL = 50               # batches whose pairs are sorted by length together
STEP_EVERY = 20
WEIGHTS = "model.safetensors"
HEAD = ("pooler", "classifier")     # what a base model has no weights for


@dataclass(frozen=True)
class Config:
    max_len: int = 192
    epochs: int = 3
    lr: float = 2e-5
    batch: int = 32     # pairs
    bf16: bool = True
    seed: int = 1234
    checkpoint_every_min: float = 10.0


def bt_loss(s_h: float, s_b: float, weight: float) -> float:
    """weight * -log(sigmoid(s_h - s_b)), for scores of any size."""
    ahead = s_h - s_b
    return weight * (math.log1p(math.exp(-abs(ahead))) + max(-ahead, 0.0))


def batch_loss(torch, scores, weight):
    """The mean of bt_loss over a batch whose scores are the human sides', then the others'."""
    human, bot = scores.float().chunk(2)
    return (weight * torch.nn.functional.softplus(bot - human)).mean()


def lr_at(step: int, steps: int, peak: float) -> float:
    warm = max(1, round(WARM_UP * steps))
    return peak * min(1.0, (step + 1) / warm, (steps - step) / max(1, steps - warm))


def batches(lengths: Sequence[int], size: int, *, seed: int, epoch: int) -> list[list[int]]:
    """Every index once, in an order of the epoch's own; a batch is of like lengths."""
    order, rng, out = list(range(len(lengths))), random.Random(f"{seed}:{epoch}"), []
    rng.shuffle(order)
    for at in range(0, len(order), POOL * size):
        pool = sorted(order[at:at + POOL * size], key=lengths.__getitem__)
        out += [pool[i:i + size] for i in range(0, len(pool), size)]
    rng.shuffle(out)
    return out


def read_pairs(train: Path, holdouts: Path) -> tuple[list[dict], list[dict]]:
    """The rows of both files; refused when anything held out would be trained on."""
    if Path(train).name.lower() == "holdouts.jsonl":
        raise Refused("training_on_holdouts")
    rows, held = read_jsonl(train), read_jsonl(holdouts)
    if any(r["split"] != "train" for r in rows) or {r["id"] for r in rows} & {r["id"] for r in held}:
        raise Refused("training_on_holdouts")
    if not rows:
        raise Refused("no_train_pairs")
    return rows, held


def inputs(cfg: Config, base: Path, train: Path, holdouts: Path, manifest: Path) -> dict:
    """What decides the weights, as version.json has it. `trained_on` and `public` are the gate's."""
    how = {k: v for k, v in asdict(cfg).items() if k != "checkpoint_every_min"}
    return {"trained_on": sha256(manifest), "public": sha256(holdouts), "train": sha256(train), "base": digest(base),
            "config": how, "max_len": cfg.max_len}


def _torch():
    """torch, with transformers told to stay off the network and off stdout."""
    for name, value in (("HF_HUB_OFFLINE", "1"), ("TRANSFORMERS_OFFLINE", "1"), ("HF_HUB_DISABLE_TELEMETRY", "1"),
                        ("HF_HUB_DISABLE_PROGRESS_BARS", "1"), ("TRANSFORMERS_VERBOSITY", "error")):
        os.environ[name] = value
    import torch
    return torch


def tokenizer(base: Path):
    """The base model's tokenizer, which it has as SentencePiece pieces only, as the `tokenizers` one that
    serving loads too. transformers builds the same from them, but reads the file through protobuf."""
    import sentencepiece
    from transformers import DebertaV2Tokenizer
    pieces = sentencepiece.SentencePieceProcessor(model_file=str(Path(base) / "spm.model"))
    made = DebertaV2Tokenizer(vocab=[(pieces.id_to_piece(i), pieces.get_score(i)) for i in range(pieces.get_piece_size())])
    if (made.pad_token_id, made.cls_token_id, made.sep_token_id, made.unk_token_id) != (
            pieces.pad_id(), pieces.bos_id(), pieces.eos_id(), pieces.unk_id()):
        raise Refused("tokenizer_differs")
    return made.backend_tokenizer


def load_model(folder: Path):
    """In 32 bits: the published weights have 16, transformers keeps what a file has, and a step of 2e-5
    is lost in 16 bits."""
    torch = _torch()
    from transformers import DebertaV2ForSequenceClassification
    model, about = DebertaV2ForSequenceClassification.from_pretrained(
        folder, num_labels=1, dtype=torch.float32, local_files_only=True, output_loading_info=True)
    if {k.split(".")[0] for k in about["missing_keys"]} - set(HEAD) or about["mismatched_keys"]:
        raise Refused("base_incomplete")
    return model


def _pad(torch, ids: Sequence[Sequence[int]], device: str):
    """(input_ids, attention_mask). The pad id is 0, as the mask hides it any would do."""
    width = -(-max(map(len, ids)) // 8) * 8
    table, mask = (torch.zeros((len(ids), width), dtype=torch.long) for _ in range(2))
    for i, line in enumerate(ids):
        table[i, :len(line)] = torch.tensor(line, dtype=torch.long)
        mask[i, :len(line)] = 1
    return table.to(device, non_blocking=True), mask.to(device, non_blocking=True)


def _forward(torch, model, ids, device: str, bf16: bool):
    table, mask = _pad(torch, ids, device)
    with torch.autocast(device, dtype=torch.bfloat16, enabled=bf16):
        return model(input_ids=table, attention_mask=mask).logits[:, 0]


def _scores(torch, model, ids, device: str, bf16: bool, size: int = 128) -> list[float]:
    order, out = sorted(range(len(ids)), key=lambda i: len(ids[i])), [0.0] * len(ids)
    model.eval()
    with torch.inference_mode():
        for at in range(0, len(order), size):
            some = order[at:at + size]
            for i, got in zip(some, _forward(torch, model, [ids[i] for i in some], device, bf16).float().tolist()):
                out[i] = got
    model.train()
    return out


def encoded_scores(folder: Path, lines: Sequence[Line]) -> list[float]:
    """A trained model's scores in 32 bits, on the CPU: what its export must give."""
    max_len = json.loads((Path(folder) / VERSION).read_text(encoding="utf-8"))["max_len"]
    return _scores(_torch(), load_model(folder), Encoder(Path(folder) / TOKENIZER, max_len)(lines), "cpu", False, size=1)


def _by_split(held: Sequence[dict], scores: Sequence[float]) -> dict:
    won = defaultdict(list)
    for r, human, bot in zip(held, scores[:len(held)], scores[len(held):]):
        won[r["split"]].append((human > bot) + 0.5 * (human == bot))
    return {k: v for split, of in sorted(won.items())
            for k, v in ((f"auc_{split}", round(sum(of) / len(of), 4)), (f"n_{split}", len(of)))}


def _encode(encoder: Encoder, rows: Sequence[dict]) -> tuple[list[array], int]:
    """The ids of the human sides, then of the others, and how many of them had to be shortened."""
    asked = [(i, one, sides) for i, r in enumerate(rows) for one, sides in compared(r)]
    out, cut = {"human": [None] * len(rows), "bot": [None] * len(rows)}, 0
    for at in range(0, len(asked), 2000):
        some = asked[at:at + 2000]
        every, shortened = encoder.encode([one for _, one, _ in some])
        for (i, _, sides), got in zip(some, every, strict=True):
            for side, ids in zip(sides, got, strict=True):
                out[side][i] = array("i", ids)
        cut += shortened
    return out["human"] + out["bot"], cut


def train(cfg: Config, *, base: Path, train: Path, holdouts: Path, out: Path, emit: Callable[[dict], object],
          manifest: Path | None = None, device: str = "cuda") -> Path:
    """The trained model in the new folder `out`: weights, tokenizer.json and version.json. `base` is what
    fetch.checked_model() gave, `manifest` the dataset's (default: beside `train`). A folder that holds the
    model of just these inputs is returned as it is. Failed: "oom", "nan_loss"."""
    out, manifest = check_out(out), Path(manifest or Path(train).with_name("manifest.json"))
    rows, held = read_pairs(train, holdouts)
    key = inputs(cfg, base, train, holdouts, manifest)
    if out.exists():
        try:
            about = json.loads((out / VERSION).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            about = {}
        if {k: about.get(k) for k in key} != key:
            raise Refused("output_exists", out.name)
        emit({"type": "eval", "trained_before": 1})
        return out
    torch = _torch()
    if device == "cuda" and not torch.cuda.is_available():
        raise Refused("no_gpu")
    work = out.with_name(out.name + ".part")
    work.mkdir(parents=True, exist_ok=True)
    try:
        model = _run(torch, cfg, key, base, rows, held, work, emit, device)
    except torch.OutOfMemoryError:
        raise Failed("oom") from None
    new = work / "model"
    shutil.rmtree(new, ignore_errors=True)
    model.save_pretrained(new)
    shutil.copyfile(work / TOKENIZER, new / TOKENIZER)
    (new / VERSION).write_text(json.dumps(
        {"version": f"deberta-v3-base-{sha256(new / WEIGHTS)[:12]}", **key}, indent=1) + "\n", encoding="utf-8")
    os.replace(new, out)
    shutil.rmtree(work)
    return out


def _run(torch, cfg: Config, key: dict, base: Path, rows, held, work: Path, emit, device: str):
    """The model after its last step, or after those a checkpoint in `work` leaves to do."""
    torch.manual_seed(cfg.seed)
    tokenizer(base).save(str(work / TOKENIZER))
    encoder = Encoder(work / TOKENIZER, cfg.max_len)
    (ids, cut), (held_ids, _) = _encode(encoder, rows), _encode(encoder, held)
    lengths = [max(len(ids[i]), len(ids[i + len(rows)])) for i in range(len(rows))]
    order = [batches(lengths, cfg.batch, seed=cfg.seed, epoch=e) for e in range(cfg.epochs)]
    per_epoch, plan = len(order[0]), [b for epoch in order for b in epoch]
    emit({"type": "loaded", "pairs": len(rows), "holdouts": len(held), "steps": len(plan),
          "cut_share": round(cut / len(ids), 4)})

    model = load_model(base).to(device)
    model.train()
    decayed = [p for p in model.parameters() if p.ndim > 1]     # not the biases and the norms
    optimizer = torch.optim.AdamW([
        {"params": decayed, "weight_decay": WEIGHT_DECAY},
        {"params": [p for p in model.parameters() if p.ndim <= 1], "weight_decay": 0.0}], lr=cfg.lr)
    saved, start = work / "checkpoint.pt", 0
    if saved.is_file():
        was = torch.load(saved, map_location="cpu", weights_only=True)
        if was["key"] == key:
            model.load_state_dict(was["model"])
            optimizer.load_state_dict(was["optimizer"])
            torch.set_rng_state(was["rng"])
            if device == "cuda":
                torch.cuda.set_rng_state(was["cuda"])
            start = was["step"]
            emit({"type": "eval", "resumed_at": start})
        del was

    def save(step: int) -> None:
        tmp = saved.with_suffix(".new")
        torch.save({"key": key, "step": step, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
                    "rng": torch.get_rng_state(), "cuda": torch.cuda.get_rng_state() if device == "cuda" else None}, tmp)
        os.replace(tmp, saved)
        emit({"type": "checkpoint", "step": step, "path": saved.as_posix()})
    began = last_save = time.monotonic()
    for step in range(start, len(plan)):
        batch = plan[step]
        for group in optimizer.param_groups:
            group["lr"] = lr_at(step, len(plan), cfg.lr)
        scores = _forward(torch, model, [ids[i] for i in batch] + [ids[i + len(rows)] for i in batch], device, cfg.bf16)
        loss = batch_loss(torch, scores, torch.tensor([float(rows[i]["weight"]) for i in batch], device=device))
        value = loss.item()
        if not math.isfinite(value):
            raise Failed("nan_loss")
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), GRAD_MAX)
        optimizer.step()
        optimizer.zero_grad(set_to_none=True)
        done = step + 1
        if done % STEP_EVERY == 0 or done == len(plan):
            took = max(time.monotonic() - began, 1e-6)
            emit({"type": "step", "step": done, "of": len(plan), "loss": round(value, 4),
                  "pairs_s": round((done - start) * cfg.batch / took, 1)})
        if done % per_epoch == 0:
            emit({"type": "eval", "epoch": done // per_epoch,
                  **_by_split(held, _scores(torch, model, held_ids, device, cfg.bf16))})
        if done < len(plan) and time.monotonic() - last_save >= cfg.checkpoint_every_min * 60:
            save(done)
            last_save = time.monotonic()
    if device == "cuda":
        emit({"type": "eval", "vram_peak_mb": round(torch.cuda.max_memory_allocated() / 2 ** 20)})
    return model.to("cpu")
