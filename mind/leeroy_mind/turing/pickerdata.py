"""The picker's training pairs, exported from local talk (`turing picker export`): a `human` line
against a `bot` line, both masked and normalized (pickertext), each with up to four lines of
context.

- **slot**: in one stretch of a whisper pair or DM (no silence over GAP_S), his line answering her
  against her line answering him, paired as the night judge's are (turing.pairs); in a game
  channel, his line against a member's when the last line before each, by anyone but the two of
  them, is the same line, at most ANSWER_S earlier. A line is in one slot pair at most.
- **draft**: a captured turn's raw first draft against his nearest line in its conversation on its
  side of the cut. The line the turn became must be in the corpus: a voiced or deleted one, or
  another group's, is not.
- **flag**: a line he flagged as a bot moment, weighted FLAG_WEIGHT, against another line of the
  same member from the same calendar week (`human` by label only), in her same conversation when
  there is one.

Splits. Both sides of a pair lie on the same side of the cut, by the lines' own times. Before it,
the newest HOLDOUT_TIME of the conversations, by their first line, are `holdout_time` and the
rest `train`; a member's whispers and DMs with him are one conversation, as in the talk bank.
After it, slot pairs are `after_cut` and flags `holdout_flags`, whose lines no slot pair uses, and
drafts are `gate_only`: the gate reads them to see that a picker is no content filter, and **no
training step may read them** (pickerbase.train stops at any pair but a `train` one). So no
conversation is in both `train` and `holdout_time`, and no line is a side in two splits, but for the
late lines a `gate_only` draft stands against. A context is not cut, though: a late line's may show
lines from before the cut, which may be sides in `train`. Such a pair is marked
(`context_crosses_cut`) and counted in the manifest, so an evaluation can also report without them.

Left out: every conversation and turn of the talk bank's test split, machine text, and a member's
oldest `train` pairs over the cap (`capped`); the other splits measure and are never trimmed. The
manifest counts it all, and what the mask left (`unmasked`). Read only on mind.db; the files hold
private text, so `check_out` keeps them out of the data dir and of any git checkout but its ignored
picker-data/. The manifest stays with the data and never goes to an outside judge: it holds the
seed, and with it the opaque ids can be worked back to the members' guids."""
import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Literal, Sequence

from leeroy_mind.config import load_config
from leeroy_mind.llm.presets import LIVE
from leeroy_mind.signals import flags as marks
from leeroy_mind.talk.pastes import is_addon_row
from leeroy_mind.talk.turns import TurnKind

from . import blind, corpus, pairs
from .corpus import Line
from .pickertext import CONTEXT_LINES, channel_tag, context_lines, prepared

MEMBER_SHARE_MAX = 0.03
EVEN_SHARES = 3         # or this many even shares, where that is more: 3 * pairs / members
FLAG_WEIGHT = 3.0
HOLDOUT_TIME = 0.20
GAP_S = pairs.SEGMENT_GAP_S     # 1800 s: a longer silence starts another stretch
ANSWER_S = 180.0
BENCH_PROMPTS = 200
EXCLUDED = ("test_lock", "machine", "member_cap", "draft_line", "flag_line", "no_partner", "empty")
SPLITS = ("train", "holdout_time", "after_cut", "holdout_flags", "gate_only")
EVER = float("inf")


class Refused(Exception):
    """A fixed reason, printed as it is; nothing was written."""


@dataclass(frozen=True)
class Side:
    ref: str                    # "c:<id>", "d:<id>", or "b:<bakeoff_turn id>" for a raw draft
    conv: str                   # an opaque id of the conversation the splits keep whole
    ts: float
    channel: str                # already its tag (CHANNEL_TAGS): never tagged again
    context: tuple[str, ...]    # oldest first
    text: str
    speaker: str                # an opaque id
    explicit: bool              # the blind rule `explicit`: a stratifier, never a filter
    words: int


@dataclass(frozen=True)
class PairRow:
    id: str
    source: Literal["slot", "draft", "flag"]
    human: Side
    bot: Side
    weight: float
    split: Literal["train", "holdout_time", "after_cut", "holdout_flags", "gate_only"]
    context_crosses_cut: bool   # a late pair, one of whose contexts shows a line from before the cut


@dataclass(frozen=True)
class _Pick:
    """A pair before its text is read. For a draft, `bot` is the line its turn became, `turn` the
    captured turn and `text` the raw first draft."""
    source: str
    human: Line
    bot: Line
    split: str = ""
    turn: object = None
    text: str = ""

    @property
    def bot_ref(self) -> str:
        return f"b:{self.turn.id}" if self.turn else self.bot.ref


def check_out(out: Path, data_dir: Path) -> Path:
    """`out` resolved (links and `..` followed), refused in the data dir, and in a git checkout or
    worktree unless strictly below its picker-data/, which the repo ignores."""
    target, data = Path(out).expanduser().resolve(), Path(data_dir).expanduser().resolve()
    if target.is_relative_to(data):
        raise Refused("--out is inside the data dir")
    top = next((p for p in (target, *target.parents) if (p / ".git").exists()), None)
    if top is not None and top / "picker-data" not in target.parents:
        raise Refused("--out is inside a git checkout and not below its picker-data/")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise Refused("--out is not empty: every export gets a folder of its own")
    return target


def unit_of(line: Line) -> str:
    """The conversation the splits and the bank's test lock keep whole (eval.bank.conversation_of)."""
    return f"private:{line.conv.split(':')[1]}" if line.family == "private" else line.conv


def _machine_rows(conn, human: int) -> int:
    """The rows the corpus leaves out only for being machine text."""
    names, n = corpus.tables(conn), 0
    for table, query, make, spoken, at in (
            ("chat_line", corpus._CHAT, corpus._chat, corpus._spoken_chat, 5),
            ("discord_message", corpus._DISCORD, corpus._discord, corpus._spoken_discord, 4)):
        for row in conn.execute(query + "1" + spoken(names)) if table in names else ():
            row = tuple(row)
            n += is_addon_row(row[at]) and make((*row[:at], "typed", *row[at + 1:]), human) is not None
    return n


class _Talk:
    """The corpus read once, and the pairs drawn from it."""

    def __init__(self, conn, *, human: int, cut: float, seed: str, masker, cfg: blind.BlindCfg,
                 turns: frozenset, conversations: frozenset):
        from leeroy_mind.bakeoff.plan import read_captured
        self.conn, self.human, self.cut, self.seed = conn, human, cut, seed
        self.masker, self.cfg = masker, cfg
        self.lines = corpus.read_lines(conn, human=human, start=0.0, end=EVER)
        self.by_ref = {x.ref: x for x in self.lines}
        self.convs: dict[str, list[Line]] = defaultdict(list)
        self.place: dict[str, int] = {}                 # ref -> its place in its conversation
        self.began: dict[str, tuple[float, str]] = {}   # a conversation's first line, and itself
        for x in self.lines:
            self.place[x.ref] = len(self.convs[x.conv])
            self.convs[x.conv].append(x)
            self.began.setdefault(unit_of(x), (x.ts, unit_of(x)))
        self.captured = read_captured(conn, since=0.0, until=EVER)
        # the test split's conversations by their keys, and by the lines of its turns
        self.locked_units = conversations | {unit_of(x) for t in self.captured if t.id in turns
                                             if (x := self.turn_line(t))}
        flags = marks.flags(conn, start=0.0, end=EVER) if "owner_flag" in corpus.tables(conn) else []
        self.flagged = {m["ref"] for m in flags}
        self.excluded = Counter(dict.fromkeys(EXCLUDED, 0), machine=_machine_rows(conn, human))
        self.boundary: tuple[float, str] | None = None
        self._empty: set[str] = set()
        self._clean: dict[str, str] = {}

    # -- which lines and splits ------------------------------------------------------------------

    def clean(self, text: str) -> str:
        if text not in self._clean:
            self._clean[text], = prepared([text], self.masker)
        return self._clean[text]

    def usable(self, ref: str, text: str) -> bool:
        """Whether anything is left of a line once normalized ("?!" leaves nothing)."""
        if not self.clean(text):
            self._empty.add(ref)
        return bool(self.clean(text))

    def late(self, line: Line) -> bool:
        return line.ts >= self.cut

    def locked(self, line: Line) -> bool:
        return unit_of(line) in self.locked_units

    def split_of(self, line: Line) -> str:
        """The split of a line before the cut: its whole conversation's."""
        held = self.boundary is not None and self.began[unit_of(line)] >= self.boundary
        return "holdout_time" if held else "train"

    def set_boundary(self, drawn: Sequence[Line]) -> None:
        """The newest HOLDOUT_TIME of the conversations that `drawn`, lines before the cut, are in."""
        began = sorted({self.began[unit_of(x)] for x in drawn})
        held = round(HOLDOUT_TIME * len(began))
        self.boundary = began[-held] if held else None

    def turn_line(self, turn) -> Line | None:
        """The first line a captured turn became, when the corpus holds it as hers."""
        line = self.by_ref.get(turn.refs[0]) if turn.refs else None
        return line if line is not None and line.speaker == turn.guid and not line.human else None

    # -- the pairs -------------------------------------------------------------------------------

    def picks(self) -> list[_Pick]:
        flagged = [x for x in map(self.by_ref.get, self.flagged) if x is not None and not x.human]
        self.excluded["flag_line"] = len(self.flagged) - len(flagged)
        flagged = sorted((x for x in flagged if self.usable(x.ref, x.text)), key=lambda x: (x.ts, x.ref))
        self.excluded["test_lock"] += sum(map(self.locked, flagged))
        flagged = [x for x in flagged if not self.locked(x)]
        out = [self.flag(x) for x in flagged if self.late(x)]
        held = {ref for p in out if p for ref in (p.human.ref, p.bot.ref)}
        early = []
        for p in self.private_slots(held) + self.game_slots(held):
            if self.locked(p.bot):
                self.excluded["test_lock"] += 1
            elif self.late(p.bot):
                out.append(replace(p, split="after_cut"))
            else:
                early.append(p)
        drafts = self.drafts()
        out += [replace(p, split="gate_only") for p in drafts if self.late(p.bot)]
        early += [p for p in drafts if not self.late(p.bot)]
        self.set_boundary([p.bot for p in early] + [x for x in flagged if not self.late(x)])
        out += [replace(p, split=self.split_of(p.bot)) for p in early]
        out += [self.flag(x) for x in flagged if not self.late(x)]
        self.excluded["empty"] = len(self._empty)
        return [p for p in out if p]

    def private_slots(self, held: set[str]) -> list[_Pick]:
        out = []
        segs = pairs._segments(self.lines)
        for start, end in ((None, self.cut), (self.cut, None)):
            his, hers = pairs._slots(segs, start, end, held, set())
            by_seg = defaultdict(list)
            for s in his:
                if self.usable(s.line.ref, s.line.text):
                    by_seg[s.seg].append(s)
            taken: set[str] = set()
            for s in hers:
                mate = pairs._partner(s, by_seg, taken) if self.usable(s.line.ref, s.line.text) else None
                if mate is not None:
                    taken.add(mate.line.ref)
                    out.append(_Pick("slot", mate.line, s.line))
        return out

    def game_slots(self, held: set[str]) -> list[_Pick]:
        out, taken = [], set(held)
        for conv in self.convs.values():
            if conv[0].family == "game":
                for at, asked in enumerate(conv):
                    his, hers = (None, None) if asked.human else self._answers(conv, at, taken)
                    if his and hers and self.late(his) == self.late(hers):
                        taken.update((his.ref, hers.ref))
                        out.append(_Pick("slot", his, hers))
        return out

    def _answers(self, conv: list[Line], at: int, taken: set[str]) -> tuple[Line | None, Line | None]:
        """His first free line and one member's after `conv[at]`, before anyone else speaks."""
        his = hers = member = None
        for k in range(at + 1, len(conv)):
            x = conv[k]
            if x.ts - conv[at].ts > ANSWER_S or x.speaker == conv[at].speaker:
                break
            if not x.human:
                if member not in (None, x.speaker):
                    break
                member = x.speaker
            if x.ref in taken or not self.usable(x.ref, x.text):
                continue
            if x.human:
                his = his or x
            else:
                hers = hers or x
        return his, hers

    def drafts(self) -> list[_Pick]:
        out = []
        his: dict[tuple[str, bool], list[Line]] = {}
        for turn in self.captured:
            text = pairs._raw(turn.attempt, turn.sent.reply, turn.first.reply)
            line = self.turn_line(turn)
            if text is None:
                continue
            if line is None:
                self.excluded["draft_line"] += 1
            elif self.locked(line):
                self.excluded["test_lock"] += 1
            elif self.usable(f"b:{turn.id}", text):
                key = line.conv, self.late(line)
                if key not in his:
                    his[key] = [x for x in self.convs[line.conv] if x.human and self.late(x) == self.late(line)
                                and self.usable(x.ref, x.text)]
                mate = min(his[key], key=lambda x: (abs(x.ts - line.ts), x.ts, x.ref), default=None)
                if mate is None:
                    self.excluded["no_partner"] += 1
                else:
                    out.append(_Pick("draft", mate, line, turn=turn, text=text))
        return out

    def flag(self, line: Line) -> _Pick | None:
        """A flagged line against a seeded choice of her unflagged lines that may share its split."""
        week = lambda x: datetime.fromtimestamp(x.ts).isocalendar()[:2]
        split = "holdout_flags" if self.late(line) else self.split_of(line)
        pool = [x for x in self.lines if x.speaker == line.speaker and x.ref not in self.flagged
                and week(x) == week(line) and self.late(x) == self.late(line) and not self.locked(x)
                and (self.late(x) or self.split_of(x) == split) and self.usable(x.ref, x.text)]
        pool = [x for x in pool if unit_of(x) == unit_of(line)] or pool
        if not pool:
            self.excluded["no_partner"] += 1
            return None
        # her unflagged line is the `human` side here and may be the `bot` side of a slot pair: a pair
        # says only which of its two lines is the better one, so a ranker learns from both
        return _Pick("flag", random.Random(f"{self.seed}|{line.ref}").choice(pool), line, split)

    # -- what is written -------------------------------------------------------------------------

    def row(self, p: _Pick) -> PairRow:
        his = context_lines(self.conn, p.human.ref, human=self.human)
        if p.turn:  # no line of the corpus: those before its turn, in the corpus's order
            conv = self.convs[p.bot.conv]
            hers = [x for x in conv[:self.place[p.bot.ref]] if x.ref not in p.turn.refs][-CONTEXT_LINES:]
        else:
            hers = context_lines(self.conn, p.bot.ref, human=self.human)
        return PairRow(f"{p.source}:{p.bot_ref}", p.source,
                       self.side(p.human.ref, p.human, p.human.text, his),
                       self.side(p.bot_ref, p.bot, p.text if p.turn else p.bot.text, hers),
                       FLAG_WEIGHT if p.source == "flag" else 1.0, p.split,
                       self.late(p.bot) and not all(map(self.late, (*his, *hers))))

    def side(self, ref: str, line: Line, text: str, context: Sequence[Line]) -> Side:
        said = self.clean(text)
        return Side(ref, self.opaque(unit_of(line)), line.ts, channel_tag(line.channel),
                    tuple(self.clean(x.text) for x in context), said, self.opaque(line.speaker),
                    blind.rule(text, "explicit", self.cfg), len(said.split()))

    def opaque(self, what) -> str:
        return hashlib.blake2b(f"{self.seed}|{what}".encode(), digest_size=8).hexdigest()

    def bench(self) -> list[dict]:
        """The newest reply turns' requests as they were sent (unmasked: the latency bench asks the
        local live model them again), none of the bank's test split."""
        turns = [t for t in self.captured if t.turn_kind == TurnKind.REPLY_HUMAN
                 and (line := self.turn_line(t)) and not self.locked(line)]
        turns.sort(key=lambda t: (t.ts, t.id), reverse=True)
        return [{"id": f"b:{t.id}", "messages": t.sent.messages, "options": t.sent.options}
                for t in turns[:BENCH_PROMPTS]]


def capped(picks: list[_Pick]) -> tuple[list[_Pick], dict]:
    """`picks` with each member's newest `train` pairs only, and the cap's counts. The limit is
    MEMBER_SHARE_MAX of the train pairs, or EVEN_SHARES even shares of them where that is more,
    counted once before any is removed: so a quiet member never lowers what another may give."""
    train = sorted((p for p in picks if p.split == "train"),
                   key=lambda p: (p.bot.ts, p.source, p.bot_ref), reverse=True)
    members = len({p.bot.speaker for p in train})
    limit = max(math.floor(MEMBER_SHARE_MAX * len(train)),
                math.ceil(EVEN_SHARES * len(train) / members)) if members else 0
    given: Counter = Counter()
    kept = [p for p in picks if p.split != "train"]
    for p in train:
        given[p.bot.speaker] += 1
        if given[p.bot.speaker] <= limit:
            kept.append(p)
    shares = {}
    for split in SPLITS:
        hers = Counter(p.bot.speaker for p in kept if p.split == split)
        shares[split] = round(max(hers.values()) / hers.total(), 4) if hers else 0.0
    return kept, {"members": members, "pairs": len(train), "limit": limit,
                  "removed": len(picks) - len(kept), "largest_share": shares}


def unmasked(rows: list[PairRow], masker) -> dict:
    """How many finished texts and contexts (one each per side) still hold a listed word."""
    parts = [part for r in rows for s in (r.human, r.bot) for part in ((s.text,), s.context)]
    out = {}
    for kind, words in (("name", masker.names), ("guild", masker.guilds), ("place", masker.places)):
        left = {text: blind.leftover(text, words) for text in {t for part in parts for t in part}}
        found = [{left[t] for t in part} for part in parts]
        out[kind] = {"whole": sum("whole" in x for x in found),
                     "glued": sum("glued" in x and "whole" not in x for x in found)}
    return out


def _jsonl(rows) -> bytes:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")


def export(conn, *, human: int, cut: float, bank: Path, out: Path, seed: str, masker) -> dict:
    """The dataset of the talk in `conn`, written to the new folder `out`; its manifest. `bank` is a
    bank version's folder. Refused, with nothing written, for an `out` that `check_out` refuses, a
    bank whose test split has changed, or word lists that would leave guild names unmasked or
    explicit lines unmarked."""
    from leeroy_mind.eval.bank import load_cases, open_bank
    out = check_out(out, masker.data_dir)
    cfg = blind.load_local(masker.data_dir) if masker.guilds else blind.BlindCfg()
    if not cfg.guild_names or not cfg.explicit:
        raise Refused("turing/blind.toml in the data dir must be readable and list guild_names (or guild "
                      "names stay unmasked) and explicit (or no line is marked)")
    path, manifest = open_bank(Path(bank).parents[2], Path(bank).name)
    cases = load_cases(path, manifest, "test")
    talk = _Talk(conn, human=human, cut=cut, seed=seed, masker=masker, cfg=cfg,
                 turns=frozenset(c["turn"] for c in cases),
                 conversations=frozenset(c["conversation"] for c in cases))
    drawn = talk.picks()
    kept, cap = capped(drawn)
    talk.excluded["member_cap"] = cap["removed"]
    rows = [talk.row(p) for p in sorted(kept, key=lambda p: (p.bot.ts, p.source, p.bot_ref))]
    preset = {"model": load_config(masker.data_dir / "mind.toml").models.live, "think": LIVE.think,
              "options": dict(LIVE.options)}
    files = {"pairs_local.jsonl": _jsonl(map(asdict, rows)), "bench_prompts.jsonl": _jsonl(talk.bench()),
             "preset.json": (json.dumps(preset, indent=1) + "\n").encode()}
    counts: dict[str, Counter] = {}
    for r in rows:
        counts.setdefault(r.source, Counter())[r.split] += 1
    timed = [r for r in rows if r.split == "holdout_time"]
    crossing = Counter(r.split for r in rows if r.context_crosses_cut)
    times = {split: [s.ts for r in rows if r.split == split for s in (r.human, r.bot)] for split in SPLITS}
    data = {"version": out.name, "cut": cut, "bank": path.name, "seed": seed,
            # the first and last line of each split's sides
            "windows": {split: [min(ts), max(ts)] if ts else None for split, ts in times.items()},
            "counts": {k: dict(v) for k, v in counts.items()},
            "holdout_time": {"pairs": len(timed), "members": len({r.bot.speaker for r in timed}),
                             "conversations": len({r.bot.conv for r in timed}),
                             # the first line of the oldest conversation held out
                             "began_from": talk.boundary[0] if talk.boundary else None},
            "context_crosses_cut": {split: crossing[split] for split in SPLITS[2:]},  # the late ones
            "his_lines": len({r.human.ref for r in rows if r.source != "flag"}),
            "members": len({r.bot.speaker for r in rows}), "flags": len(talk.flagged),
            "member_cap": cap, "unmasked": unmasked(rows, masker),
            "excluded": dict(talk.excluded),
            "files": {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}}
    out.mkdir(parents=True, exist_ok=True)
    for name, raw in files.items():
        (out / name).write_bytes(raw)
    # last, so a folder with a manifest is a whole dataset
    (out / "manifest.json").write_bytes((json.dumps(data, indent=1, sort_keys=True) + "\n").encode())
    return data
