"""One training set out of the two halves: the mind's export of local talk (its pairs_local.jsonl) and
the public pairs, a person's reply against the live model's to the same lines.

- **train.jsonl**: the export's `train` rows and the public ones of the people not held out. His own
  lines are at most `his_share_max` of its human side, or the picker would learn to tell him from
  the rest; it keeps as many different ones as fit.
- **holdouts.jsonl**: every other row of the export, its split kept, and the public pairs of the
  people held out. **No training step may read it**, nor the export's `gate_only` rows, which are in it.

Both are written together, once: the gate takes the sha256 of holdouts.jsonl as a model's `public`, so
that a model and its unseen people are of one split. The same inputs and seed give the same bytes, and a
file that exists is never replaced. A run merges with `merge_once`, which keeps the set it has."""
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from .files import Refused, jsonl, read_jsonl, sha256, write_new
from .public import (TWITCH, Context, Emit, asked, evenly, few_held_out, left_out_replies, model_reply, read_contexts,
                     with_share)
from .text import CHANNEL_TAGS, channel_tag, left_out, normalize

HIS = ("slot", "draft")     # the sources whose human side is a line of his
SOURCES = (*HIS, "flag")
HELD_OUT = ("holdout_time", "after_cut", "holdout_flags", "gate_only")
CHANNEL = channel_tag("irc")    # a public chat room is nearest to a Discord channel
RECORD = "merged.json"      # beside a run's set: what it was merged from


def _local(path: Path) -> list[dict]:
    """The export's rows; refused when they are not the ones its manifest names."""
    try:
        named = json.loads(path.with_name("manifest.json").read_bytes())["files"][path.name]
    except (OSError, ValueError, KeyError, TypeError):
        raise Refused("local_pairs_without_manifest") from None
    if sha256(path) != named:
        raise Refused("local_pairs_changed")
    rows = read_jsonl(path)
    for r in rows:
        if r["source"] not in SOURCES or r["split"] not in ("train", *HELD_OUT):
            raise Refused("local_pairs_unknown_split")
        if not {r["human"]["channel"], r["bot"]["channel"]} <= set(CHANNEL_TAGS):
            raise Refused("local_pairs_channel_no_tag")
    return rows


def _side(ref: str, c: Context, text: str, speaker: str) -> dict:
    """A side as the export has it. What a public line has no value for (its time, and whether the mind's
    word list calls it explicit) is null."""
    return {"ref": ref, "conv": c.id, "ts": None, "channel": CHANNEL, "context": [normalize(x) for x in c.lines],
            "text": text, "speaker": speaker, "explicit": None, "words": len(text.split())}


def _public(contexts: list[Context], replied: dict[tuple[str, str], str],
            counts: Counter) -> dict[str, list[tuple[Context, dict]]]:
    """The public pairs by split, each with its context."""
    people = {split: {c.speaker for c in contexts if c.split == split} for split in ("train", "holdout_speakers")}
    if people["train"] & people["holdout_speakers"]:
        raise Refused("speaker_on_both_sides")
    out = defaultdict(list)
    for c in contexts:
        reply = replied.get((c.id, asked(c)))
        if reply is None:
            counts["no_reply"] += 1
            continue
        human_why, (answer, model_why) = left_out(c.human_reply), model_reply(reply)
        if human_why or model_why:
            counts[f"human_{human_why}" if human_why else f"model_{model_why}"] += 1
            continue
        human, bot = normalize(c.human_reply), normalize(answer)
        out[c.split].append((c, {
            "id": f"public:{c.id}", "source": "public", "human": _side(f"p:{c.id}", c, human, c.speaker),
            "bot": _side(f"m:{c.id}", c, bot, "live"), "weight": 1.0, "split": c.split, "context_crosses_cut": False}))
    return out


def _rows(local: Path, public_replies: Path, contexts: Path, *, his_share_max: float = 0.25,
          twitch_share_max: float = 0.20, seed: str, emit: Emit | None, for_run: bool) -> tuple[list[dict], list[dict]]:
    """The rows of train.jsonl and of holdouts.jsonl. `for_run`: a warning is a refusal, whose code has its
    numbers, as nobody reads it between the phases of a run."""
    emit = emit or (lambda event: None)
    rows, asked_for = _local(local), read_contexts(contexts)
    replied = {(r["id"], r["context"]): r["reply"] for r in read_jsonl(public_replies)}
    _, warnings = left_out_replies(replied[key] for c in asked_for if (key := (c.id, asked(c))) in replied)
    counts = Counter(no_reply=0, human_nick=0, human_empty=0, model_nick=0, model_think=0, model_empty=0,
                     twitch_share=0, his_share=0)
    public = {}
    for split, pairs in _public(asked_for, replied, counts).items():
        twitch = evenly((p for p in pairs if p[0].corpus == TWITCH), ident=lambda p: p[0].id,
                        of=lambda p: p[0].speaker, seed=seed)
        kept = with_share([p for p in pairs if p[0].corpus != TWITCH], twitch, twitch_share_max)
        counts["twitch_share"] += len(pairs) - len(kept)
        public[split] = [row for _, row in kept]
    if not public.get("train"):
        raise Refused("no_public_pairs")
    learned = [r for r in rows if r["split"] == "train"]
    his = evenly((r for r in learned if r["source"] in HIS), ident=lambda r: r["id"], of=lambda r: r["human"]["ref"],
                 seed=seed)
    train = with_share([r for r in learned if r["source"] not in HIS] + public["train"], his, his_share_max)
    counts["his_share"] = len(learned) + len(public["train"]) - len(train)
    holdouts = [r for r in rows if r["split"] != "train"] + public.get("holdout_speakers", [])
    emit({"type": "eval", **{f"train_{k}": v for k, v in Counter(r["source"] for r in train).items()},
          **{f"holdouts_{k}": v for k, v in Counter(r["split"] for r in holdouts).items()},
          **{f"public_words_{who}": median(r[side]["words"] for rows in public.values() for r in rows)
             for who, side in (("human", "human"), ("model", "bot"))},
          "his_share": round(sum(r["source"] in HIS for r in train) / len(train), 4),
          **{f"left_out_{k}": v for k, v in counts.items()}})
    warnings += few_held_out(len(public.get("holdout_speakers", ())))
    for warning in warnings:
        emit(warning)
    if for_run and warnings:
        _, (what, n), (_, of) = warnings[0].items()
        raise Refused(f"{what}_{n}_of_{of}")
    return train, holdouts


def _files(folder: Path, rows: tuple[list[dict], list[dict]]) -> dict[Path, bytes]:
    return {folder / name: jsonl(part) for name, part in zip(("train.jsonl", "holdouts.jsonl"), rows, strict=True)}


def merge(local: Path, public_replies: Path, contexts: Path, *, his_share_max: float = 0.25,
          twitch_share_max: float = 0.20, seed: str, out: Path | None = None,
          emit: Emit | None = None) -> tuple[Path, Path]:
    """train.jsonl and holdouts.jsonl in the folder `out`, by default the export's own."""
    files = _files(Path(out or Path(local).parent), _rows(
        local, public_replies, contexts, his_share_max=his_share_max, twitch_share_max=twitch_share_max, seed=seed,
        emit=emit, for_run=False))
    write_new(files)
    return tuple(files)


def check(local: Path, public_replies: Path, contexts: Path, *, seed: str, emit: Emit | None = None) -> None:
    """Refused as `merge_once` would refuse these files; writes nothing."""
    _rows(local, public_replies, contexts, seed=seed, emit=emit, for_run=True)


def merge_once(local: Path, public_replies: Path, contexts: Path, *, seed: str, out: Path,
               emit: Emit | None = None) -> tuple[Path, Path]:
    """`merge` for a run. Every go of a run starts at its first phase, where Ollama may give a reply it did not
    give before: a set that is there is kept, and replies that came later do not count. Refused when it was
    merged from another export, other contexts or another seed, or is not what was written. A merge that was
    stopped between its files is made again: nothing was trained on a half. A set no picker should come of
    (few_held_out, left_out_replies) is refused before anything is written."""
    out, manifest = Path(out), Path(local).with_name("manifest.json")
    if not manifest.is_file():
        raise Refused("local_pairs_without_manifest")
    record = {"manifest": sha256(manifest), "contexts": sha256(contexts), "seed": seed}
    paths = out / "train.jsonl", out / "holdouts.jsonl"
    there = [p for p in paths if p.exists()]
    if there:
        try:
            was = json.loads((out / RECORD).read_bytes())
        except (OSError, ValueError):
            raise Refused("output_exists", there[0].name) from None
        if {k: was.get(k) for k in record} != record:
            raise Refused("merged_from_other_inputs", RECORD)
        for p in there:
            if sha256(p) != was.get(p.name):
                raise Refused("merged_set_changed", p.name)
        if len(there) == len(paths):
            if emit:
                emit({"type": "eval", "merged_before": 1})
            return paths
    for p in (*there, out / RECORD):
        p.unlink(missing_ok=True)
    files = _files(out, _rows(local, public_replies, contexts, seed=seed, emit=emit, for_run=True))
    sums = {path.name: hashlib.sha256(raw).hexdigest() for path, raw in files.items()}
    write_new({out / RECORD: json.dumps(record | sums, indent=1).encode() + b"\n", **files})
    return tuple(files)
