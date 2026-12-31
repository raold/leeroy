"""The installed picker as a judge, every night on the CPU: unit `picker` of the panel stage
(panel.py), through talk/pickclient.py. Nothing while no picker is installed (pickergate.install), nor
when an ONNX picker's process is missing or fails (log `turing_picker_no_client`).

- picker.pair_auc, picker.neg_caught, picker.pos_rate: the pairs the night judge judged in the window
  (turing_pair), scored by the picker: his line above hers, his above a raw draft, and the designated
  one of two of his;
- picker.blind_auc: the latest blind set (blind.py), when there is one, each line without its context
  as its judges read it. A malformed set is skipped and counted (log `turing_picker_blind_skipped`);
- picker.sent_score_median: the members' lines in the window, a seeded sample of SENT_MAX when there
  are more. A diagnostic only: best-of-n selects on the picker, so this rises with it whether or not
  the lines got better.

It writes nothing and leaves no process behind when its stage is cancelled (his login, the mind
stopping) or it has taken UNIT_S (log `turing_picker_stopped`).

Only lines said after the training cut count in the first two, on either side. `Reader` gives a line
the way the dataset does, for the baseline's scores file too (picker_cli.py). Read only on mind.db;
nothing here logs or prints text."""
import asyncio
import json
import random
import re
import statistics
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from leeroy_mind.logs import log

from leeroy_mind.talk import pickclient

from . import blind, corpus, pairs, pickergate
from .panel import Metric
from .pickertext import CHANNEL_TAGS, CONTEXT_LINES, Masker, channel_tag, prepared

EVER = float("inf")
SCORE_S = 5.0       # for one request: nobody waits for an answer at night
UNIT_S = 180.0      # for the whole unit, the picker's loading included
TICK_S = 0.1        # how often it looks whether it must end
SENT_MAX = 400      # members' lines scored a night; the judge's pairs and the blind set are small
_LINE = re.compile(r"^L(\d+) \(\w+\): (.*)$", re.M)
_KEY = re.compile(r"^\| (\d+) \| (HUMAN|AI) \| (\w+) \| (\S+) \|$", re.M)


class Stopped(Exception):
    """The unit has to end now; its text is the reason's code only."""


@dataclass(frozen=True)
class Said:
    """What a scorer reads of a line, masked and normalized."""
    context: tuple[str, ...]
    channel: str
    text: str


@dataclass(frozen=True)
class Control:
    id: str
    kind: str           # turing_pair's: test, negative, positive
    his: Said
    other: Said         # hers, a raw draft, or another line of his


class Reader:
    """The corpus read once, and its lines as a picker reads them."""

    def __init__(self, conn, *, human: int, cut: float, data_dir: Path,
                 ended: Callable[[], str | None] = lambda: None):
        self.conn, self.cut, self.data_dir, self.ended = conn, cut, Path(data_dir), ended
        self.masker = Masker(conn, human=human, data_dir=data_dir)
        self.convs: dict[str, list[corpus.Line]] = defaultdict(list)
        self.place: dict[str, tuple[corpus.Line, int]] = {}
        for x in corpus.read_lines(conn, human=human, start=0.0, end=EVER):
            self.place[x.ref] = x, len(self.convs[x.conv])
            self.convs[x.conv].append(x)
        self._clean: dict[str, str] = {}

    def clean(self, text: str) -> str:
        if text not in self._clean:
            if reason := self.ended():
                raise Stopped(reason)
            self._clean[text], = prepared([text], self.masker)
        return self._clean[text]

    def said(self, ref: str, text: str | None = None) -> Said | None:
        """The line `ref`, or `text` said in its place; None when nothing of it is left."""
        line, at = self.place[ref]
        text = self.clean(line.text if text is None else text)
        before = self.convs[line.conv][max(0, at - CONTEXT_LINES):at]
        return Said(tuple(self.clean(x.text) for x in before), channel_tag(line.channel), text) if text else None

    def late(self, ref: str) -> bool:
        return ref in self.place and self.place[ref][0].ts >= self.cut

    def _marked(self, ref: str) -> Said | None:
        """A judged pair's marked line or raw draft, when it was said after the cut."""
        text = None
        if ref.startswith("b:"):
            row = self.conn.execute("SELECT refs, attempt, reply, first_reply FROM bakeoff_turn WHERE id = ?",
                                    (int(ref[2:]),)).fetchone()
            text = pairs._raw(*row[1:]) if row else None
            if text is None:
                return None
            try:
                ref = json.loads(row[0])[0]
            except (ValueError, TypeError, LookupError):
                return None
        return self.said(ref, text) if self.late(ref) else None

    def controls(self, *, start: float = 0.0, end: float = EVER) -> list[Control]:
        """The pairs judged from `start` to `end`, but the baseline's; one whose lines are gone, empty
        or older than the cut is left out."""
        if "turing_pair" not in corpus.tables(self.conn):
            return []
        out = []
        for night, unit, kind, his_ref, other_ref in self.conn.execute(
                "SELECT night, unit, kind, his_ref, other_ref FROM turing_pair WHERE kind != 'baseline' "
                "AND ts >= ? AND ts < ? ORDER BY night, unit", (start, end)):
            his, other = self._marked(his_ref), self._marked(other_ref)
            if his and other:
                out.append(Control(f"{night}:{unit}", kind, his, other))
        return out

    def blind_set(self) -> tuple[list[tuple[str, bool, Said]] | None, int]:
        """The latest finished blind set that can be read, as (id, whether it is his, the line), None
        without one; and how many finished ones were skipped as malformed."""
        sets, skipped = [], 0
        for d in (self.data_dir / blind.BLIND_DIR).glob("*"):
            if not ((d / "manifest.json").is_file() and (d / "blind-key.md").is_file()):
                continue
            try:
                manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
                text = dict(_LINE.findall((d / "blind-lines.md").read_text(encoding="utf-8")))
                key = (d / "blind-key.md").read_text(encoding="utf-8").partition("## blind-convos.md")[0]
                # a key's channel is its tag already, whisper or dm: channel_tag takes the channel as it is stored
                marked = [(f"{d.name}:{n}", truth == "HUMAN", channel, ref, text[n])
                          for n, truth, channel, ref in _KEY.findall(key) if channel in CHANNEL_TAGS]
                if len(marked) != manifest["lines"]:
                    raise ValueError
                sets.append((float(manifest["until"]), d.name, marked))
            except (OSError, ValueError, LookupError, TypeError):
                skipped += 1
        if not sets:
            return None, skipped
        return [(ident, his, Said((), channel, said)) for ident, his, channel, ref, text in max(sets)[2]
                if self.late(ref) and (said := self.clean(text))], skipped

    def sent(self, *, start: float, end: float) -> list[Said]:
        """The members' lines from `start` to `end`, SENT_MAX of them at most: a sample, seeded by the
        window's end so a night repeats itself."""
        refs = [ref for ref, (x, _) in self.place.items() if not x.human and start <= x.ts < end]
        if len(refs) > SENT_MAX:
            refs = random.Random(str(int(end))).sample(refs, SENT_MAX)
        return [said for ref in refs if (said := self.said(ref))]


def compared(his: Said, other: Said) -> list[tuple[Said, ...]]:
    """What to ask for a pair: both in one request when they answer the same lines, so that they are read
    with as many of them, else each alone. The gate's scores are made so too (score.compared in picker/)."""
    if (his.context, his.channel) == (other.context, other.channel):
        return [(his, other)]
    return [(his,), (other,)]


def scores(scorer: pickclient.PickClient | pickclient.BaselineScorer, asked: Iterable[tuple[Said, ...]],
           ended: Callable[[], str | None]) -> dict[tuple[Said, ...], list[float]] | None:
    """The scores of each request's lines, which have one context and channel; higher for more human. None
    when the picker process is missing or goes: a metric is of all its lines or none. Stopped, its process
    gone, soon after `ended` gives a reason."""
    async def each():
        if not await scorer.ready():
            return None
        out = {}
        for some in dict.fromkeys(asked):
            out[some] = await scorer.score(some[0].context, some[0].channel, [s.text for s in some])
            if out[some] is None:
                return None
            await asyncio.sleep(0)  # the baseline waits for nothing, and the loop below must run
        return out

    async def go():
        work = asyncio.create_task(each())
        try:
            while not (await asyncio.wait([work], timeout=TICK_S))[0]:
                if reason := ended():
                    raise Stopped(reason)
            return work.result()
        finally:
            work.cancel()
            await scorer.close()
    return asyncio.run(go())


def picker_panel(conn, *, human: int, start: float, end: float, data_dir: Path,
                 stop: threading.Event | None = None) -> dict[str, Metric]:
    """The metrics; {} without a picker, and when it was stopped or out of time. `stop` may be set from
    another thread."""
    root = Path(data_dir).parent
    current = pickclient.installed(root)
    if current is None:
        return {}
    until = time.monotonic() + UNIT_S

    def ended():
        return "stop" if stop and stop.is_set() else "time" if time.monotonic() >= until else None
    try:
        return _metrics(conn, current, pickclient.make_scorer(root, timeout_s=SCORE_S), ended, human=human,
                        start=start, end=end, data_dir=data_dir)
    except Stopped as exc:
        log("turing_picker_stopped", reason=str(exc))
        return {}


def _metrics(conn, current: dict, scorer, ended, *, human: int, start: float, end: float,
             data_dir: Path) -> dict[str, Metric]:
    reader = Reader(conn, human=human, cut=float(current["gate"]["cut"]), data_dir=data_dir, ended=ended)
    controls, sent = reader.controls(start=start, end=end), reader.sent(start=start, end=end)
    marked, skipped = reader.blind_set()
    if skipped:
        log("turing_picker_blind_skipped", n=skipped)
    judged = [compared(c.his, c.other) for c in controls]
    of = scores(scorer, [some for pair in judged for some in pair] + [(s,) for *_, s in marked or ()]
                + [(s,) for s in sent], ended)
    if of is None:
        log("turing_picker_no_client", kind=scorer.kind)
        return {}
    j1 = pickergate.j1_reading((c.kind, tuple(x for some in pair for x in of[some]))
                               for c, pair in zip(controls, judged))
    out = {f"picker.{k}": Metric(j1[k], j1[n]) for k, n in (
        ("pair_auc", "pair_n"), ("neg_caught", "neg_n"), ("pos_rate", "pos_n"))}
    if marked:
        his, hers = ([of[s,][0] for _, human_line, s in marked if human_line is side] for side in (True, False))
        out["picker.blind_auc"] = Metric(pickergate.auc(his, hers) if his and hers else None, len(marked))
    out["picker.sent_score_median"] = Metric(statistics.median(of[s,][0] for s in sent) if sent else None, len(sent))
    return out
