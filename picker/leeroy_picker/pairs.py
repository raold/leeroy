"""One training set out of the two halves: the mind's export of local talk (its pairs_local.jsonl) and
the public pairs, a person's reply against the live model's to the same lines.

- **train.jsonl**: the export's `train` rows and the public ones of the people not held out. His own
  lines are at most `his_share_max` of its human side, or the picker would learn to tell him from
  the rest; it keeps as many different ones as fit.
- **holdouts.jsonl**: every other row of the export, its split kept, and the public pairs of the
  people held out. **No training step may read it**, nor the export's `gate_only` rows, which are in it.

Both are written together, once: the gate takes the sha256 of holdouts.jsonl as a model's `public`, so
that a model and its unseen people are of one split. The same inputs and seed give the same bytes, and a
file that exists is never replaced."""
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from .files import Refused, jsonl, read_jsonl, sha256, write_new
from .public import TWITCH, Context, Emit, asked, evenly, model_reply, read_contexts, warn_if_few, with_share
from .text import CHANNEL_TAGS, channel_tag, left_out, normalize

HIS = ("slot", "draft")     # the sources whose human side is a line of his
SOURCES = (*HIS, "flag")
HELD_OUT = ("holdout_time", "after_cut", "holdout_flags", "gate_only")
CHANNEL = channel_tag("irc")    # a public chat room is nearest to a Discord channel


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


def _public(contexts: list[Context], replies: list[dict], counts: Counter) -> dict[str, list[tuple[Context, dict]]]:
    """The public pairs by split, each with its context."""
    people = {split: {c.speaker for c in contexts if c.split == split} for split in ("train", "holdout_speakers")}
    if people["train"] & people["holdout_speakers"]:
        raise Refused("speaker_on_both_sides")
    replied = {(r["id"], r["context"]): r["reply"] for r in replies}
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


def merge(local: Path, public_replies: Path, contexts: Path, *, his_share_max: float = 0.25,
          twitch_share_max: float = 0.20, seed: str, out: Path | None = None, emit: Emit | None = None,
          again: bool = False) -> tuple[Path, Path]:
    """train.jsonl and holdouts.jsonl in the folder `out`, by default the export's own. `again`: they may be
    there from an earlier merge of the same."""
    local, emit = Path(local), emit or (lambda event: None)
    rows = _local(local)
    counts = Counter(no_reply=0, human_nick=0, human_empty=0, model_nick=0, model_think=0, model_empty=0,
                     twitch_share=0, his_share=0)
    public = {}
    for split, pairs in _public(read_contexts(contexts), read_jsonl(public_replies), counts).items():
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

    folder = Path(out) if out else local.parent
    paths = folder / "train.jsonl", folder / "holdouts.jsonl"
    write_new({path: jsonl(part) for path, part in zip(paths, (train, holdouts))}, again=again)
    emit({"type": "eval", **{f"train_{k}": v for k, v in Counter(r["source"] for r in train).items()},
          **{f"holdouts_{k}": v for k, v in Counter(r["split"] for r in holdouts).items()},
          **{f"public_words_{who}": median(r[side]["words"] for rows in public.values() for r in rows)
             for who, side in (("human", "human"), ("model", "bot"))},
          "his_share": round(sum(r["source"] in HIS for r in train) / len(train), 4),
          **{f"left_out_{k}": v for k, v in counts.items()}})
    warn_if_few(len(public.get("holdout_speakers", ())), emit)
    return paths
