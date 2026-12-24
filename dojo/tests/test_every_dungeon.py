"""Faults that came back in one ported dungeon after another, looked for in every dungeon on disk. A new dungeon falls
under each test by itself: its judge is found by its file. What is entered here is only ever a reason."""

import ast
import dataclasses
import functools
import importlib
import inspect
import re
import textwrap
import types
import unittest
from pathlib import Path
from unittest import mock

from leeroy_dojo.realm import gates

REALM = Path(gates.__file__).parent

# Bars on the clear itself, which an emptied clear keeps (its record, engage, wipe, done and fight lines), or on the
# boot log. A bar of that name is one of them only while its detail reads like it.
CLEAR_BARS = {
    "G1": r"error and warning lines, none names",
    "G2": r"^\d+/\d+ cleared \(needs",
    "G3": r"^\d+/\d+ cleared \(needs",
    "G4": r"median \d+\.\d+ s \(",
    "G5": r"^median deaths a clear \d",
    "G6": r"at 2%/s or more \(needs",
}
AURAS_LANDED = ("the runner writes no quick-kill line unless every listed aura was on the fixture at the kill "
                "(DojoDungeon.h, KillFailure: aura_not_landed), so a line that shows none left is a reading")
# The other bars that may pass on a clear in which nothing was seen, each with why. An entry nothing needs fails too.
ALLOWED = {
    "brc": {"G9": AURAS_LANDED},
    "tjs": {"G9": AURAS_LANDED},
    "stonecore": {
        "G9": AURAS_LANDED,
        "C3": "its reading is the door lines, and a clear without them is refused: the walls' times are na, which no "
              "Slabhide kill may be",
        "C9": "it asks that Azil never evaded, over her kills, and a kill is part of the clear",
    },
}

NUMBERS = re.compile(r"-?\d+(\.\d+)?(,\d+)*")
CLEAR_EVENTS = {"engage", "wipe", "done"}


def on_disk() -> set[str]:
    """Every realm module that is a dungeon's judge: it has its own judge() and the ORDER of its bars."""
    found = set()
    for path in REALM.glob("*.py"):
        body = ast.parse(path.read_text(encoding="utf-8")).body
        names = {n.name for n in body if isinstance(n, ast.FunctionDef)}
        names |= {t.id for n in body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        if {"judge", "ORDER"} <= names:
            found.add(path.stem)
    return found


def registered() -> dict[str, str]:
    """gates.judge()'s own table: dungeon -> module."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(gates.judge)))
    return {key.value: value.value.id for table in ast.walk(tree) if isinstance(table, ast.Dict)
            for key, value in zip(table.keys, table.values)}


@functools.cache
def fields(line: str) -> dict[str, str]:
    return dict(word.split("=", 1) for word in line.split() if "=" in word)


@functools.cache
def kind(line: str) -> tuple[str, str]:
    return line.split()[0], fields(line).get("event", "")


@functools.cache
def of_the_clear(line: str) -> bool:
    """A boss's engage, wipe or done line, or its fight line."""
    f = fields(line)
    return {"boss", "ms"} <= set(f) and (f.get("event") in CLEAR_EVENTS or "result" in f)


def nothing(value: str | None) -> bool:
    return value in (None, "", "na") or bool(re.fullmatch(r"0+(\.0+)?", value))


@dataclasses.dataclass(frozen=True)
class Edit:
    """Drops one kind of line, or puts `value` in some of its numeric fields. The clear's own lines stay."""
    kind: tuple[str, str]
    names: tuple[str, ...] = ()
    value: str = ""

    def on(self, lines) -> list[str]:
        mine = [kind(line) == self.kind and not of_the_clear(line) for line in lines]
        if not self.names:
            return [line for line, m in zip(lines, mine) if not m]
        number = re.compile(rf"(?<=\s)({'|'.join(self.names)})=({NUMBERS.pattern}|na|)(?=\s|$)")
        return [number.sub(rf"\1={self.value}", line) if m else line for line, m in zip(lines, mine)]


def applied(lines, edits) -> list[str]:
    for edit in edits:
        lines = edit.on(lines)
    return list(lines)


def counts(lines) -> dict[tuple[str, str], tuple[str, ...]]:
    """The numeric fields of each kind of line outside the clear's own."""
    out: dict[tuple[str, str], dict[str, None]] = {}
    for line in dict.fromkeys(lines):
        if not of_the_clear(line):
            out.setdefault(kind(line), {}).update(
                (n, None) for n, v in fields(line).items() if v in ("", "na") or NUMBERS.fullmatch(v))
    return {k: tuple(names) for k, names in out.items()}


def named_in(why: str, lines) -> list[Edit]:
    """The edits a complaint points at: the fields it names, together and alone, and the kinds of line."""
    words, out = set(re.findall(r"\w+", why)), []
    for k, names in counts(lines).items():
        named = tuple(n for n in names if n in words)
        groups = dict.fromkeys(((named,) if named else ()) + tuple((n,) for n in named))
        out += [Edit(k, group, value) for group in groups for value in ("na", "0", "")]
        if words & {*k, k[0].rsplit("_", 1)[-1]}:
            out.append(Edit(k))
    return out


def together(lines, edit: Edit, unread, before: list[Edit], depth: int = 3) -> list[Edit]:
    """The edit with whatever it has to take along to stay readable; nothing when that isn't found."""
    own = {(edit.kind, name) for name in edit.names}

    def attempt(edits, left):
        if not (why := " ".join(unread(before + edits))):
            return edits
        here = applied(lines, before + edits)
        for more in named_in(why, here) if left else ():
            if own & {(more.kind, name) for name in more.names} or applied(here, [more]) == here:
                continue
            if got := attempt(edits + [more], left - 1):
                return got
        return []
    return attempt([edit], depth)


def halved(lines, unread, done: list[Edit], k, names, value) -> list[Edit]:
    """`value` in all the names at once, or in each half of them, down to the ones that can't have it."""
    whole = Edit(k, names, value)
    if not names or applied(lines, done + [whole]) == applied(lines, done):
        return done
    if not unread(done + [whole]):
        return done + [whole]
    half = len(names) // 2
    return halved(lines, unread, halved(lines, unread, done, k, names[:half], value), k, names[half:],
                  value) if half else done


def empty(lines, unread) -> list[Edit]:
    """Edits that leave nothing seen in the lines: first every kind of line dropped that can be, then every field."""
    done: list[Edit] = []
    for k in counts(lines):
        if any(kind(line) == k for line in applied(lines, done)):
            done += together(lines, Edit(k), unread, done)
    for k, names in counts(applied(lines, done)).items():
        done = halved(lines, unread, done, k, names, "0")
        for name in names:
            for value in ("", "na", "0"):
                if any(kind(line) == k and not nothing(fields(line).get(name)) for line in applied(lines, done)):
                    done += together(lines, Edit(k, (name,), value), unread, done)
    return done


def unknown(lines, unread, edits: list[Edit]) -> list[Edit]:
    """The same edits, and na for every count that may be na instead of 0."""
    for k, names in counts(applied(lines, edits)).items():
        edits = halved(lines, unread, edits, k, names, "na")
    return edits


def is_set(arg) -> bool:
    return isinstance(arg, list) and bool(arg) and isinstance(arg[0], gates.Run)


def is_stimuli(arg) -> bool:
    return isinstance(arg, dict) and bool(arg) and all(isinstance(v, list) for v in arg.values())


class Judge:
    """One dungeon's judge, with the input on which its own tests have every bar pass."""

    def __init__(self, module, tests):
        self.module = module
        self.of = module._Parsed.__dict__["of"].__func__
        self.good = self._good(tests)

    def _good(self, tests):
        judge, found, looking, result = self.module.judge, [], [], unittest.TestResult()

        def listening(*args):
            got = judge(*args)
            if not found and not looking and {g.verdict for g in got} <= {"pass", "report"}:
                looking.append(True)
                if not self.complaints(self.parsing(args, judge)):
                    found.append(args)
                    result.stop()
                looking.pop()
            return got
        with mock.patch.object(self.module, "judge", listening):
            unittest.defaultTestLoader.loadTestsFromModule(tests).run(result)
        return found[0] if found else None

    def parsing(self, args, judge=None) -> list[tuple]:
        """The sets' runs with what else the judge parses them with, each different run once."""
        calls = {}

        def watching(cls, run, *a, **k):
            calls.setdefault((tuple(run.lines), a, tuple(k.items())), (run, a, k))
            return self.of(cls, run, *a, **k)
        with mock.patch.object(self.module._Parsed, "of", classmethod(watching)):
            (judge or self.module.judge)(*args)
        return list(calls.values())

    def complaints(self, runs) -> list[str]:
        """What the judge can't read in the runs, and the runs it doesn't count as clears."""
        parsed = [self.of(self.module._Parsed, run, *a, **k) for run, a, k in runs]
        return [why for p in parsed for why in p.bad.values()] + ["not a clear" for p in parsed if not p.cleared()]

    @functools.cached_property
    def emptied(self) -> list[list]:
        """The good input with nothing seen, twice: with every count at 0, and with na where the judge reads na too."""
        args = [[dataclasses.replace(r, dc_lines=r.dc_lines and (), bot_lines=r.bot_lines and ()) for r in a]
                if is_set(a) else a for a in self.good]
        runs = self.parsing(args)

        def unread(edits):
            return self.complaints([(dataclasses.replace(r, lines=applied(r.lines, edits)), a, k) for r, a, k in runs])
        lines = [line for run, _, _ in runs for line in run.lines]
        zero = empty(lines, unread)
        out = []
        for last, edits in ((None, zero), (unknown, unknown(lines, unread, zero))):
            out.append([[dataclasses.replace(r, lines=applied(r.lines, edits)) for r in a] if is_set(a)
                        else self._stimuli(a, last) if is_stimuli(a) else a for a in args])
        return out

    def _stimuli(self, stimuli, last) -> dict[str, list[str]]:
        out = dict(stimuli)
        for name, lines in stimuli.items():
            def unread(edits):
                rows, why = self.module._stim({**stimuli, name: applied(lines, edits)}, name)
                return [why] if rows is None else []
            if lines and not unread([]):
                edits = empty(lines, unread)
                out[name] = applied(lines, last(lines, unread, edits) if last else edits)
        return out


@functools.cache
def judges() -> dict[str, Judge]:
    return {dungeon: Judge(importlib.import_module(f"leeroy_dojo.realm.{name}"),
                           importlib.import_module(f"test_{name}_judge")) for dungeon, name in registered().items()}


def passes_on_nothing(judge: Judge) -> dict[str, str]:
    """The bars, those on the clear itself aside, that pass on either emptied clear, with their details."""
    return {g.name: g.detail for args in judge.emptied for g in judge.module.judge(*args)
            if g.verdict == "pass" and not re.search(CLEAR_BARS.get(g.name, r"(?!)"), g.detail)}


class NothingSeenTest(unittest.TestCase):
    """No bar may pass on a clear in which nothing it could judge was seen: that is no data (gate-rules, rules A and
    E). Each judge gets the input its own tests have every bar pass on, with every line and count taken out that the
    judge can read a clear without."""

    def test_every_judge_on_disk_is_registered(self):
        self.assertEqual(sorted(registered().values()), sorted(on_disk()))

    def test_every_judge_has_an_input_on_which_every_bar_passes(self):
        self.assertEqual([d for d, judge in judges().items() if judge.good is None], [],
                         "its test_<module>_judge.py never judges clean, readable clears on which every bar passes")

    def test_the_emptied_clears_are_clears_with_nothing_seen(self):
        for dungeon, judge in judges().items():
            for args in judge.emptied:
                with self.subTest(dungeon):
                    runs = judge.parsing(args)
                    self.assertEqual(judge.complaints(runs), [])
                    left = {n for run, _, _ in runs for line in run.lines if set(fields(line)) == set(judge.module.MECH)
                            for n, v in fields(line).items() if NUMBERS.fullmatch(v) and not nothing(v)}
                    self.assertLessEqual(left, {"done_mask"})

    def test_no_bar_passes_on_nothing_without_a_reason(self):
        for dungeon, judge in judges().items():
            with self.subTest(dungeon):
                got = passes_on_nothing(judge)
                self.assertEqual({n: d for n, d in got.items() if n not in ALLOWED.get(dungeon, {})}, {},
                                 "passes though nothing was seen")
                self.assertEqual(set(ALLOWED.get(dungeon, {})) - set(got), set(), "needs no entry here")

    def test_every_reason_is_a_registered_dungeons(self):
        self.assertLessEqual(set(ALLOWED), set(registered()))
        for dungeon, bars in ALLOWED.items():
            for bar, why in bars.items():
                self.assertGreater(len(why.split()), 5, f"{dungeon} {bar}")


def made_up():
    """A dungeon's judge with two bars that pass on nothing (C1, C3) and one that doesn't (C2), and its tests. The door
    lines are tied to the mech line's count of them, so neither can go alone."""
    module, tests = types.ModuleType("made_up"), types.ModuleType("test_made_up_judge")

    class Parsed:
        def __init__(self, run):
            self.bad, self.doors, self.mech = {}, [f for f in map(fields, run.lines) if "guid" in f], {}
            rows = [f for f in map(fields, run.lines) if "casts" in f]
            if len(rows) != 1 or not all(v.isdigit() for v in rows[0].values()):
                self.bad["mech"] = "x_mech: missing or malformed"
            else:
                self.mech = {n: int(v) for n, v in rows[0].items()}
                if self.mech["doors"] != len(self.doors):
                    self.bad["mech"] = "x_mech: doors does not match the x_door lines"
            self.done = any(kind(line)[1] == "done" for line in run.lines)

        @classmethod
        def of(cls, run):
            return cls(run)

        def cleared(self):
            return self.done

    def judge(runs, stimuli):
        parsed = [Parsed.of(r) for r in runs]
        m = parsed[0].mech
        return [gates.Gate(name, "pass" if ok else "no data", "") for name, ok in (
            ("C1", m["hits"] == 0), ("C2", m["casts"] >= 1 and m["hits"] == 0),
            ("C3", all(int(d["ms"]) <= 500 for d in parsed[0].doors)))]
    module._Parsed, module.judge, module.MECH = Parsed, judge, {"casts": "count", "hits": "count", "doors": "count"}
    module._stim = lambda stimuli, name: ([], "")

    class GoodRunTest(unittest.TestCase):
        def test_every_bar(self):
            lines = ["x_encounter boss=a event=done ms=60000 alive=5 deaths=0", "x_door guid=1 ms=300",
                     "x_mech casts=3 hits=0 doors=1"]
            module.judge([gates.Run(None, lines)], {"wipe": ["x_stim name=wipe back=1"]})
    tests.GoodRunTest = GoodRunTest
    return module, tests


class FinderTest(unittest.TestCase):
    def test_a_made_up_dungeons_bars_that_pass_on_nothing_are_found(self):
        judge = Judge(*made_up())
        self.assertIsNotNone(judge.good)
        for args in judge.emptied:
            self.assertEqual(args[0][0].lines, ["x_encounter boss=a event=done ms=60000 alive=5 deaths=0",
                                                "x_mech casts=0 hits=0 doors=0"])
        self.assertEqual(set(passes_on_nothing(judge)), {"C1", "C3"})
