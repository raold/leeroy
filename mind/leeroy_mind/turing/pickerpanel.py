"""The installed picker as a judge, every night on the CPU: unit `picker` of the panel stage
(panel.py). Nothing while no picker is installed (pickergate.install).

- picker.pair_auc, picker.neg_caught, picker.pos_rate: the pairs the night judge judged in the window
  (turing_pair), scored by the picker: his line above hers, his above a raw draft, and the designated
  one of two of his;
- picker.blind_auc: the latest blind set (blind.py), when there is one, each line without its context
  as its judges read it;
- picker.sent_score_median: the members' lines in the window. A diagnostic only: best-of-n selects on
  the picker, so this rises with it whether or not the lines got better.

Only lines said after the training cut count in the first two, on either side. `Reader` gives a line
the way the dataset does, for the baseline's scores file too (picker_cli.py). Read only on mind.db;
nothing here logs or prints text."""
import json
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from leeroy_mind.logs import log

from . import blind, corpus, pairs, pickerbase, pickergate
from .panel import Metric
from .pickertext import CONTEXT_LINES, Masker, channel_tag, prepared

EVER = float("inf")
_LINE = re.compile(r"^L(\d+) \(\w+\): (.*)$", re.M)
_KEY = re.compile(r"^\| (\d+) \| (HUMAN|AI) \| (\w+) \| (\S+) \|$", re.M)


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

    def __init__(self, conn, *, human: int, cut: float, data_dir: Path):
        self.conn, self.cut, self.data_dir = conn, cut, Path(data_dir)
        self.masker = Masker(conn, human=human, data_dir=data_dir)
        self.convs: dict[str, list[corpus.Line]] = defaultdict(list)
        self.place: dict[str, tuple[corpus.Line, int]] = {}
        for x in corpus.read_lines(conn, human=human, start=0.0, end=EVER):
            self.place[x.ref] = x, len(self.convs[x.conv])
            self.convs[x.conv].append(x)
        self._clean: dict[str, str] = {}

    def clean(self, text: str) -> str:
        if text not in self._clean:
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
            ref = json.loads(row[0])[0]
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

    def blind_set(self) -> tuple[str, list[tuple[str, bool, Said]]] | None:
        """The latest finished blind set: its name and (id, whether it is his, the line)."""
        done = [d for d in (self.data_dir / blind.BLIND_DIR).glob("*")
                if (d / "manifest.json").is_file() and (d / "blind-key.md").is_file()]
        if not done:
            return None
        until = {d: json.loads((d / "manifest.json").read_text(encoding="utf-8"))["until"] for d in done}
        last = max(done, key=lambda d: (until[d], d.name))
        text = dict(_LINE.findall((last / "blind-lines.md").read_text(encoding="utf-8")))
        key = (last / "blind-key.md").read_text(encoding="utf-8").partition("## blind-convos.md")[0]
        return last.name, [(f"{last.name}:{n}", truth == "HUMAN", Said((), channel_tag(channel), said))
                           for n, truth, channel, ref in _KEY.findall(key)
                           if self.late(ref) and (said := self.clean(text[n]))]

    def sent(self, *, start: float, end: float) -> list[Said]:
        """The members' lines from `start` to `end`."""
        return [said for ref, (x, _) in self.place.items()
                if not x.human and start <= x.ts < end and (said := self.said(ref))]


def scorer(current: dict) -> Callable[[Said], float] | None:
    """The installed picker's score, higher for more human; None for an ONNX one, which nothing in
    the mind runs yet. ValueError when its file is not the one installed."""
    if current["kind"] != "baseline":
        log("turing_picker_no_client", kind=current["kind"])
        return None
    if pickergate.sha256(current["path"]) != current["sha256"]:
        raise ValueError("the installed picker's file has changed")
    model = pickerbase.load(current["path"])
    return lambda s: pickerbase.score(model, s.context, s.channel, s.text)


def picker_panel(conn, *, human: int, start: float, end: float, data_dir: Path) -> dict[str, Metric]:
    current = pickergate.installed(Path(data_dir).parent)
    score = scorer(current) if current else None
    if score is None:
        return {}
    reader = Reader(conn, human=human, cut=float(current["gate"]["cut"]), data_dir=data_dir)
    j1 = pickergate.j1_reading((c.kind, (score(c.his), score(c.other)))
                               for c in reader.controls(start=start, end=end))
    out = {f"picker.{k}": Metric(j1[k], j1[n]) for k, n in (
        ("pair_auc", "pair_n"), ("neg_caught", "neg_n"), ("pos_rate", "pos_n"))}
    found = reader.blind_set()
    if found:
        his, hers = ([score(s) for _, human_line, s in found[1] if human_line is side] for side in (True, False))
        out["picker.blind_auc"] = Metric(pickergate.auc(his, hers) if his and hers else None, len(his) + len(hers))
    sent = [score(s) for s in reader.sent(start=start, end=end)]
    out["picker.sent_score_median"] = Metric(statistics.median(sent) if sent else None, len(sent))
    return out
