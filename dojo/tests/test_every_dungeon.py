"""Faults that came back in one ported dungeon after another, looked for in every dungeon on disk. A new dungeon falls
under each test by itself: its judge, its scripts and its policy are found on disk. What is entered here is only ever a
reason, or a fault that is open on main, with its date (OPEN_FAULTS)."""

import ast
import dataclasses
import functools
import importlib
import inspect
import json
import re
import textwrap
import types
import unittest
from pathlib import Path
from unittest import mock

from leeroy_dojo.realm import gates, ids

REALM = Path(gates.__file__).parent
DUNGEONS = Path(__file__).resolve().parents[2] / "modules" / "mod-leeroy" / "src" / "Dungeons"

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


# Event loops with several casts and no look at the cast in progress between two events, each with why no two of its
# casts can fall due together, or why the second one isn't refused.
LOOPS_ALLOWED = {
    "BlackrockCaverns/Corla.cpp boss_corla_herald_of_twilight":
        "Drain Essence and Evolution belong to the phase before the fight, 17 s apart; in it she has only Dark Command",
    "Stonecore/Azil.cpp npc_azil_gravity_well": "both auras of the well are instant casts",
    "Stonecore/Trash.cpp npc_sc_millhouse_manastorm":
        "both looks are there; the one spell they let through, 86838, is an instant aura and never in progress",
    "TempleOfTheJadeSerpent/Liu.cpp boss_yu_lon_tjs":
        "Beaten stops her cast and empties her events, Jade Fire's too, before her breath is scheduled",
    "TempleOfTheJadeSerpent/Lorewalker.cpp boss_lorewalker_stonestep":
        "one Meditation ends each story, and one pull tells one story",
    "TempleOfTheJadeSerpent/ShaOfDoubt.cpp npc_figment_of_doubt": "every spell of FigmentSpells is an instant cast",
    "TempleOfTheJadeSerpent/WiseMari.cpp boss_wise_mari":
        "Call Water waits until the Hydrolance volley is over (hydroVolley), and a Hydrolance due during Call Water's "
        "cast comes again in 8-12 s (hydro_rearm)",
    "ThroneOfTheTides/Ozumat.cpp boss_ozumat": "the globe's impact and his blight are instant casts",
    "ThroneOfTheTides/Ozumat.cpp npc_ozumat_neptulonAI":
        "each of his casts is scheduled by the event before it, for after that event's own cast",
    "ThroneOfTheTides/Ozumat.cpp npc_ozumat_unyielding_behemoth":
        "one Shadow Blast, and Blight Spray only after he has landed from it",
}
# Creatures that draw an event outside a while loop, each with why no cast can be lost there.
SINGLE_DRAWS = {
    "BlackrockCaverns/Trash.cpp npc_fire_cyclone": "its one event, and the aura it puts on is triggered",
    "Stonecore/Azil.cpp boss_high_priestess_azil":
        "the grip's own event map: its one event squeezes during her channel, and that cast is triggered",
    "TempleOfTheJadeSerpent/Lorewalker.cpp npc_haunting_sha": "its one event, after a look at the cast in progress",
    "TempleOfTheJadeSerpent/Lorewalker.cpp npc_strife_peril": "its one event, after a look at the cast in progress",
    "TempleOfTheJadeSerpent/Lorewalker.cpp npc_sun": "its one event, and Sunfire Rays is triggered",
}
# Loops that do lose casts on main, by file and creature, with the date they were found and what is lost. This is no
# allow-list: an entry goes with the fix of its loop, and the test fails until it does.
OPEN_FAULTS: dict[str, str] = {}
CASTING = r"me->(?:HasUnitState\(UNIT_STATE_CASTING\)|IsActionPreventedByCasting\(\))"
CAST = re.compile(r"(?:(?<![\w>.])|\bthis->)(DoCast\w*|me->Cast\w*Spell)\s*\(")
# Its own argument says whether a cast is triggered: the last one, but for these two.
TRIGGERED_AT = {"DoCastRandomTarget": 4, "DoCastMaxThreat": 4}
DRAW = re.compile(r"\bExecuteEvent\s*\(\s*\)")
FUNCTION = re.compile(r"\b([A-Za-z_]\w*)\s*\([^;{}]*\)\s*(?:const\s*)?(?:override\s*)?(?:final\s*)?\{")
CLASS = re.compile(r"\b(?:struct|class)\s+(\w+)([^;{}]*)\{")
# What follows it, to the end of its block, is one event's.
ONE_ALONE = re.compile(r"\bif\s*\(\s*eventId\s*!=\s*\w+\s*\)\s*(?:(?:return|continue|break)\s*;|"
                       r"\{\s*(?:return|continue|break)\s*;\s*\})")


def code(text: str) -> str:
    """C++ without its comments and strings, on the same lines."""
    return re.sub(r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"", lambda m: re.sub(r"[^\n]", " ", m.group()), text,
                  flags=re.S)


def closed(text: str, at: int) -> int:
    """Just past the bracket that closes the one at `at`."""
    depth = 0
    for i in range(at, len(text)):
        depth += (text[i] in "({[") - (text[i] in ")}]")
        if not depth:
            return i + 1
    raise ValueError(f"no end for {text[at:at + 60]!r}")


def statement(text: str, at: int) -> str:
    """The block or the one statement that starts at `at`, or after the spaces there."""
    at += len(text[at:]) - len(text[at:].lstrip())
    return text[at:closed(text, at) if text[at] == "{" else text.index(";", at) + 1]


def cast_calls(text: str) -> int:
    """How many calls cast by the creature itself, untriggered: during another cast the core refuses a DoCast, and lets
    a CastSpell cut the other one short."""
    found = 0
    for m in CAST.finditer(text):
        given, depth = [""], 0
        for c in text[m.end():closed(text, m.end() - 1) - 1]:
            depth += (c in "({[") - (c in ")}]")
            given = given + [""] if c == "," and not depth else given[:-1] + [given[-1] + c]
        at = TRIGGERED_AT.get(m[1], len(given) - 1)
        found += not re.search(r"\btrue\b|TRIGGERED_(?!NONE\b)", "".join(given[at:at + 1]))
    return found


def functions(text: str, of: str | None = None) -> dict[str, str]:
    """The bodies of the functions defined in `text`, those of one name together: all of them, or one class's."""
    out: dict[str, str] = {}
    for m in FUNCTION.finditer(text):
        if m[1] not in ("if", "while", "for", "switch", "catch") and of in (None, creature(text, m.end())):
            out[m[1]] = out.get(m[1], "") + text[m.end() - 1:closed(text, m.end() - 1)]
    return out


@functools.cache
def classes(text: str) -> dict[str, tuple[int, int, tuple[str, ...]]]:
    """The classes and structs of the file: where each begins and ends, and the earlier ones it derives from."""
    found: dict[str, tuple[int, int, tuple[str, ...]]] = {}
    for m in CLASS.finditer(text):
        bases = tuple(name for name in found if name in re.findall(r"\w+", m[2]))
        found[m[1]] = m.start(), closed(text, m.end() - 1), bases
    return found


def creature(text: str, at: int) -> str:
    """The class or struct around `at`; without one, that of the function around `at` that is defined outside it."""
    if around := [(start, name) for name, (start, end, _) in classes(text).items() if start < at < end]:
        return max(around)[1]
    return next((m[1] for m in re.finditer(r"\b(\w+)::(?=~?\w+\s*\()", text[:at])
                 if (f := FUNCTION.match(text, m.end())) and at < closed(text, f.end() - 1)), "")


@functools.cache
def runs_as(text: str, name: str) -> list[dict[str, str]]:
    """The functions of each creature that runs a loop of the class `name`: of itself and of every one derived from it
    in the file. Each has all of the file's, those of one name together, but for its own: they stand in the place of the
    others of their name, and with the inherited one that they call. So what isn't known of a creature, a base in a
    header for one, can only name too much."""
    def line(of):
        return [base for up in classes(text).get(of, (0, 0, ()))[2] for base in line(up)] + [of]

    def its_own(has, one):
        return has | {name: body + has.get(name, "") * bool(re.search(rf"\b\w+::{name}\s*\(", body))
                      for name, body in functions(text, one).items()}
    return [functools.reduce(its_own, line(of), functions(text))
            for of in classes(text) if name in line(of)] or [its_own(functions(text), name)]


def casting_events(body: str, own: dict[str, str]) -> int:
    """How many of a loop's events cast. An event handed on to one of the creature's functions is followed there; a
    cast that stands under no event of its own is any event's, so it counts as two."""
    body = re.sub(r"\b(\w+)\s*\(\s*eventId\s*\)", lambda m: own.get(m[1], m[0]), body)

    def casts(text):
        return cast_calls(text) or any(cast_calls(own[n]) for n in re.findall(r"\b(\w+)\s*\(", text) if n in own)
    events = []
    while alone := ONE_ALONE.search(body):
        depth, end = 0, alone.end()
        while end < len(body) and depth >= 0:
            depth += (body[end] == "{") - (body[end] == "}")
            end += 1
        events.append(body[alone.end():end])
        body = body[:alone.start()] + body[end - (depth < 0):]
    while alone := re.search(r"\bif\s*\(\s*eventId\s*==\s*\w+\s*\)", body):
        events.append(statement(body, alone.end()))
        body = body[:alone.start()] + body[alone.end():].replace(events[-1], "", 1)
    head, *cases = re.split(r"(?=\bcase\s+\w+\s*:)", body)
    return sum(1 for event in events + cases if casts(event)) + 2 * bool(casts(head))


# In squeezed text, and under no condition of its own.
LOOK = rf"(?:^|[;{{}}])if\({CASTING}\)(?:return|break);"


def squeezed(text: str) -> str:
    """Without spaces and without the blocks closed in it, but for one that only leaves."""
    text = re.sub(r"\{((?:return|break);)\}", r"\1", re.sub(r"\s", "", text))
    while (less := re.sub(r"\{[^{}]*\}", ";", text)) != text:
        text = less
    return text


def loops(text: str) -> tuple[list[tuple[int, str, str]], list[int]]:
    """The while loops that draw their events one at a time, each as its place, its head and its body, and the places of
    the events drawn in any other way: no such loop around it, or a second one drawn in the same turn of it."""
    whiles, drawing, outside = [], [], []
    for m in re.finditer(r"\bwhile\s*\(", text):
        end = closed(text, m.end() - 1)
        if (body := statement(text, end)) != ";":  # that is the end of a do
            whiles.append((m.start(), text[m.end():end - 1], body, text.index(body, end) + len(body)))
    for draw in DRAW.finditer(text):
        inner = max((loop for loop in whiles if loop[0] < draw.start() < loop[3]), default=None)
        if inner is None or inner in drawing:
            outside.append(draw.start())
        else:
            drawing.append(inner)
    return [loop[:3] for loop in drawing], outside


def turn(body: str) -> str:
    """A loop's body without the loops inside it, whose continue is their own."""
    while m := re.search(r"\b(?:for|while)\s*\(", body):
        end = closed(body, m.end() - 1)
        body = body[:m.start()] + body[end:].replace(statement(body, end), "", 1)
    return body


def run_on(source: str) -> list[str]:
    """The creatures with an event loop that can start a cast during another: one of the two casts is lost, and its
    event is spent all the same. Such a loop needs a look at the cast in progress twice: ahead of it, for one begun in
    an earlier update, and after each event. The core's own loop (BossAI) has both. A look with an exception or in a
    branch is none, and neither is one at the end that a continue passes by. A loop is read once for each creature of
    the file that runs it. Not seen: `me` cast through a pointer of another name, and what a creature inherits from
    another file."""
    text, out = code(source), []
    for start, head, body in loops(text)[0]:
        if re.search(rf"!{CASTING}", DRAW.split(head)[0]) and "||" not in head:
            continue
        around = [f.end() for f in FUNCTION.finditer(text, 0, start) if closed(text, f.end() - 1) > start]
        ahead = re.search(LOOK, squeezed(text[around[-1]:start]))
        after = re.search(LOOK + "$", squeezed(body[1:-1])) and not re.search(r"\bcontinue\b", turn(body))
        name = creature(text, start)
        if not (ahead and after) and any(casting_events(body, own) > 1 for own in runs_as(text, name)):
            out.append(name)
    return out


def drawn_outside(source: str) -> list[str]:
    """The creatures that draw an event where run_on doesn't read: not in a while loop, one at a time."""
    text = code(source)
    return [creature(text, at) for at in loops(text)[1]]


class EventLoopTest(unittest.TestCase):
    """The Stonecore's EventsWaitForACast, over every dungeon."""

    def test_no_event_is_spent_while_a_cast_is_in_progress(self):
        found = [f"{path.parent.name}/{path.name} {creature}" for path in sorted(DUNGEONS.glob("*/*"))
                 for creature in run_on(path.read_text(encoding="utf-8"))]
        self.assertEqual([name for name in found if name not in LOOPS_ALLOWED and name not in OPEN_FAULTS], [])
        self.assertEqual(sorted(found), sorted(set(found)), "one entry can't speak for two loops")
        self.assertEqual(set(LOOPS_ALLOWED) - set(found), set(), "needs no entry here")
        self.assertEqual(set(OPEN_FAULTS) - set(found), set(), "fixed, or gone: take the entry out")
        self.assertEqual(set(OPEN_FAULTS) & set(LOOPS_ALLOWED), set())
        for lost in OPEN_FAULTS.values():
            self.assertRegex(lost, r"^20\d\d-\d\d-\d\d: \w")

    def test_an_event_is_drawn_outside_a_while_loop_only_for_a_reason(self):
        """run_on reads while loops alone. Whatever draws events another way may lose a cast without being seen."""
        found = [f"{path.parent.name}/{path.name} {creature}" for path in sorted(DUNGEONS.glob("*/*"))
                 for creature in drawn_outside(path.read_text(encoding="utf-8"))]
        self.assertEqual(len(found), len(set(found)), "one entry can't speak for two draws: make them one loop")
        self.assertEqual(sorted(found), sorted(SINGLE_DRAWS), "each needs a reason, and nothing else has one")

    def test_no_file_has_two_classes_of_one_name(self):
        """classes() keeps the last one alone."""
        for path in sorted(DUNGEONS.glob("*/*")):
            names = [m[1] for m in CLASS.finditer(code(path.read_text(encoding="utf-8")))]
            self.assertEqual(sorted(names), sorted(set(names)), path.name)

    def test_every_dungeon_has_event_loops_to_read(self):
        folders = [path for path in DUNGEONS.iterdir() if path.is_dir()]
        self.assertGreaterEqual(len(folders), 4)
        for folder in folders:
            self.assertTrue(any("ExecuteEvent()" in code(f.read_text(encoding="utf-8")) for f in folder.glob("*.cpp")),
                            folder.name)


class LoopReaderTest(unittest.TestCase):
    TWO = """case EVENT_A: DoCastVictim(SPELL_A); break;
             case EVENT_B: DoCast(target, SPELL_B); events.Repeat(2s); break;"""

    LOOKS = ("if (me->HasUnitState(UNIT_STATE_CASTING)) return;",
             "if (me->HasUnitState(UNIT_STATE_CASTING)) { break; }",
             "if (me->IsActionPreventedByCasting()) { return; }")

    def loop(self, events, ahead="", last="", head="uint32 eventId = events.ExecuteEvent()", more=""):
        return (f"struct npc_one : public ScriptedAI {{ void UpdateAI(uint32 diff) override {{ {ahead} while ({head}) "
                f"{{ switch (eventId) {{ {events} }} {last} }} }} {more} }};")

    def test_two_events_that_cast_need_a_look_ahead_of_the_loop_and_after_each_event(self):
        for look in self.LOOKS:
            self.assertEqual(run_on(self.loop(self.TWO, look, look)), [])
            self.assertEqual(run_on(self.loop(self.TWO, ahead=look)), ["npc_one"])
            self.assertEqual(run_on(self.loop(self.TWO, last=look)), ["npc_one"])
        self.assertEqual(run_on(self.loop(self.TWO)), ["npc_one"])
        condition = "!me->HasUnitState(UNIT_STATE_CASTING) && (eventId = events.ExecuteEvent())"
        self.assertEqual(run_on(self.loop(self.TWO, head=condition)), [])
        self.assertEqual(run_on(self.loop(self.TWO, head=condition[1:])), ["npc_one"])

    def test_a_loop_inside_another_is_read_by_itself(self):
        look = self.LOOKS[0]
        cases = ("", look, look, []), ("", look, "", ["npc_one"]), (look, "", look, ["npc_one"])
        for outer, ahead, last, found in cases:
            events = f"while (uint32 eventId = events.ExecuteEvent()) {{ switch (eventId) {{ {self.TWO} }} {last} }}"
            source = f"void UpdateAI(uint32) {{ {outer} while (Busy()) {{ {ahead} {events} Go(); }} }}"
            self.assertEqual(run_on(f"struct npc_one {{ {source} }};"), found)

    def test_a_look_in_a_comment_inside_one_event_or_in_another_function_is_none(self):
        look = self.LOOKS[0]
        self.assertEqual(run_on(self.loop(self.TWO, look, f"// {look}\n")), ["npc_one"])
        self.assertEqual(run_on(self.loop("case EVENT_C: " + look + self.TWO, look)), ["npc_one"])
        elsewhere = self.loop(self.TWO, last=look).replace("void UpdateAI", f"void Reset() {{ {look} }} void UpdateAI")
        self.assertEqual(run_on(elsewhere), ["npc_one"])

    def test_a_look_with_an_exception_is_none(self):
        """What it lets through is for a reason in LOOPS_ALLOWED to say."""
        some = "if (me->HasUnitState(UNIT_STATE_CASTING) && !me->FindCurrentSpellBySpellId(SPELL_C)) return;"
        self.assertEqual(run_on(self.loop(self.TWO, self.LOOKS[0], some)), ["npc_one"])
        self.assertEqual(run_on(self.loop(self.TWO, some, self.LOOKS[0])), ["npc_one"])
        either = "phase == 2 || !me->HasUnitState(UNIT_STATE_CASTING) && (eventId = events.ExecuteEvent())"
        self.assertEqual(run_on(self.loop(self.TWO, head=either)), ["npc_one"])

    def test_an_event_that_continues_passes_the_look_at_the_end_by(self):
        look, passed = self.LOOKS[0], self.TWO.replace("break;", "continue;", 1)
        self.assertEqual(run_on(self.loop(passed, look, look)), ["npc_one"])
        inner = self.TWO.replace("break;", "for (auto& one : all) { if (!one) continue; one.Go(); } break;", 1)
        self.assertEqual(run_on(self.loop(inner, look, look)), [])

    def test_every_way_to_cast_counts(self):
        for cast in ("DoCastRandomTarget(SPELL_A)", "DoCastRandomTarget(SPELL_A, 0, 40.0f, true)",
                     "DoCastMaxThreat(SPELL_A, 1, 0.0f, true, false)", "me->CastSpell(me, SPELL_A, TRIGGERED_NONE)",
                     "this->DoCastAOE(SPELL_A)",
                     "me->CastCustomSpell(SPELL_A, SPELLVALUE_BASE_POINT0, 5, target)"):
            self.assertEqual(run_on(self.loop(self.TWO.replace("DoCastVictim(SPELL_A)", cast))), ["npc_one"], cast)
        for cast in ("DoCastRandomTarget(SPELL_A, 0, 40.0f, true, true)",
                     "me->CastSpell(me, SPELL_A, TRIGGERED_FULL_MASK)",
                     "instance->DoCastSpellOnPlayers(SPELL_A)"):
            self.assertEqual(run_on(self.loop(self.TWO.replace("DoCastVictim(SPELL_A)", cast))), [], cast)

    def test_an_event_drawn_outside_a_while_loop_is_named(self):
        inside = self.loop(self.TWO)
        self.assertEqual(drawn_outside(inside), [])
        self.assertEqual(drawn_outside(inside.replace("ExecuteEvent()", "ExecuteEvent ( )")), [])
        self.assertEqual(run_on(inside.replace("ExecuteEvent()", "ExecuteEvent ( )")), ["npc_one"])
        handler = "struct npc_b : public BossAI { void ExecuteEvent(uint32 eventId) override { } };"
        self.assertEqual(drawn_outside(handler), [])
        for body in ("for (uint32 id; (id = events.ExecuteEvent()); ) DoCastSelf(id);",
                     "uint32 id; do { DoCastSelf(1); } while ((id = events.ExecuteEvent()));",
                     "if (events.ExecuteEvent() == EVENT_A) DoCastSelf(1);",
                     "while (uint32 id = Next()) DoCastSelf(id); } uint32 Next() { return events.ExecuteEvent();",
                     "while (uint32 id = events.ExecuteEvent()) { DoCastSelf(id); id = events.ExecuteEvent(); }"):
            source = f"struct npc_a {{ }}; struct npc_one {{ void UpdateAI(uint32) {{ {body} }} }};"
            self.assertEqual(drawn_outside(source), ["npc_one"], body)

    def test_one_cast_or_triggered_ones_need_none(self):
        self.assertEqual(run_on(self.loop("case EVENT_A: DoCastSelf(SPELL_A); break; case EVENT_B: Talk(1);")), [])
        self.assertEqual(run_on(self.loop(self.TWO.replace("SPELL_A)", "SPELL_A, true)"))), [])
        self.assertEqual(run_on(self.loop(self.TWO.replace("DoCast(target", "other->CastSpell(target"))), [])

    def test_casts_in_the_files_own_functions_count(self):
        events = "case EVENT_A: DoCastSelf(SPELL_A); break; case EVENT_B: Strike(); break;"
        for triggered, found in (("false", ["npc_one"]), ("true", [])):
            strike = f"void Strike() {{ me->CastSpell(me, SPELL_B, {triggered}); }}"
            self.assertEqual(run_on(self.loop(events, more=strike)), found)
        handed = self.loop("", more=f"void OnTimer(uint32 eventId) {{ switch (eventId) {{ {self.TWO} }} }}")
        self.assertEqual(run_on(handed.replace("switch (eventId) {  }", "OnTimer(eventId);", 1)), ["npc_one"])

    def test_a_loop_s_events_are_its_own_creature_s(self):
        """Two creatures of one file may each hand their events on to a function of the same name."""
        look = self.LOOKS[0]
        hand = "while (uint32 eventId = events.ExecuteEvent()) OnTimer(eventId);"
        one = f"struct npc_one {{ void UpdateAI(uint32) {{ {hand} }} void OnTimer(uint32 eventId) {{ %s }} }};"
        looked = look + hand.replace("OnTimer(eventId);", f"{{ OnTimer(eventId); {look} }}")
        two = (f"struct npc_two {{ void UpdateAI(uint32) {{ {looked} }} "
               f"void OnTimer(uint32 eventId) {{ switch (eventId) {{ {self.TWO} }} }} }};")
        self.assertEqual(run_on(one % "Talk(eventId);" + two), [])
        self.assertEqual(run_on(one % f"switch (eventId) {{ {self.TWO} }}" + two), ["npc_one"])
        apart = "struct npc_one { void UpdateAI(uint32); void OnTimer(uint32); }; " + two
        apart += f"void npc_one::UpdateAI(uint32) {{ {hand} }} void npc_one::OnTimer(uint32 eventId) {{ %s }}"
        self.assertEqual(run_on(apart % "Talk(eventId);"), [])
        self.assertEqual(run_on(apart % f"switch (eventId) {{ {self.TWO} }}"), ["npc_one"])

    def test_a_loop_is_read_for_each_creature_that_inherits_it(self):
        """What a creature overrides counts for itself alone, and what the base casts counts for each."""
        hand = "while (uint32 eventId = events.ExecuteEvent()) OnTimer(eventId);"
        base = (f"struct BaseAI : public ScriptedAI {{ void UpdateAI(uint32) override {{ {hand} }} "
                "virtual void OnTimer(uint32) { } };")
        heir = "struct npc_%s : public BaseAI { void OnTimer(uint32 eventId) override { switch (eventId) { %s } } };"
        first, second = (f"case EVENT_{part}" for part in self.TWO.split("case EVENT_")[1:])
        self.assertEqual(run_on(base + heir % ("a", first) + heir % ("b", second)), [])
        self.assertEqual(run_on(base + heir % ("a", first) + heir % ("b", self.TWO)), ["BaseAI"])
        own = base.replace(hand, hand.replace("OnTimer(eventId);", "{ if (eventId == EVENT_C) DoCastSelf(SPELL_C); "
                                              "else OnTimer(eventId); }"))
        self.assertEqual(run_on(own + heir % ("a", first)), ["BaseAI"])
        self.assertEqual(run_on(own), [])

    def test_an_heir_that_hands_the_rest_on_to_its_base_casts_what_the_base_casts(self):
        base = ("struct BaseAI : public ScriptedAI { void UpdateAI(uint32) override { while (uint32 eventId = "
                "events.ExecuteEvent()) OnTimer(eventId); } virtual void OnTimer(uint32 eventId) { if (eventId == "
                "EVENT_C) DoCastSelf(SPELL_C); } };")
        heir = ("struct npc_a : public BaseAI { void OnTimer(uint32 eventId) override { switch (eventId) { "
                "case EVENT_A: DoCastVictim(SPELL_A); break; default: %s } } };")
        self.assertEqual(run_on(base + heir % "break;"), [])
        self.assertEqual(run_on(base + heir % "BaseAI::OnTimer(eventId); break;"), ["BaseAI"])

    def test_a_loop_of_a_class_declared_in_a_header_is_read(self):
        source = "void npc_%s::UpdateAI(uint32) { while (uint32 eventId = events.ExecuteEvent()) OnTimer(eventId); } "
        source += "void npc_%s::OnTimer(uint32 eventId) { switch (eventId) { %s } } "
        self.assertEqual(run_on(source % ("one", "one", self.TWO)), ["npc_one"])
        self.assertEqual(run_on(source % ("one", "one", "") + source % ("two", "two", self.TWO)), ["npc_two"])

    def test_a_loop_under_a_condition_that_names_another_class_is_its_own_creature_s(self):
        loop = "if (Rules::Due(diff)) { while (uint32 eventId = events.ExecuteEvent()) OnTimer(eventId); }"
        timer = f"OnTimer(uint32 eventId) {{ switch (eventId) {{ {self.TWO} }} }}"
        inside = f"struct npc_one {{ void UpdateAI(uint32 diff) {{ {loop} }} void {timer} }};"
        self.assertEqual(run_on(inside), ["npc_one"])
        outside = f"void npc_one::UpdateAI(uint32 diff) {{ {loop} }} void npc_one::{timer}"
        self.assertEqual(run_on("struct npc_one { void UpdateAI(uint32); void OnTimer(uint32); }; " + outside),
                         ["npc_one"])

    def test_a_handler_asked_in_a_condition_is_followed(self):
        events = "case EVENT_A: Strike(); return true; case EVENT_B: Strike(); return true;"
        source = ("struct npc_one { void UpdateAI(uint32) { while (uint32 eventId = events.ExecuteEvent()) { "
                  "if (OnTimer(eventId)) return; } } "
                  f"bool OnTimer(uint32 eventId) {{ switch (eventId) {{ {events} }} }} "
                  "void Strike() { DoCastSelf(SPELL_A); } };")
        self.assertEqual(run_on(source), ["npc_one"])

    def test_a_look_in_a_branch_or_after_the_draw_is_none(self):
        look = self.LOOKS[0]
        for ahead in (f"if (_phase == 7) {{ {look} }}", f"if (_phase == 7) {look}",
                      f"if (_flying) Land(); else {look}"):
            self.assertEqual(run_on(self.loop(self.TWO, ahead, look)), ["npc_one"], ahead)
        self.assertEqual(run_on(self.loop(self.TWO, f"if (_phase == 7) {{ Land(); }} {look}", look)), [])
        self.assertEqual(run_on(self.loop(self.TWO, look, f"if (_phase == 7) {look}")), ["npc_one"])
        spent = "(eventId = events.ExecuteEvent()) && !me->HasUnitState(UNIT_STATE_CASTING)"
        self.assertEqual(run_on(self.loop(self.TWO, head=spent)), ["npc_one"])

    def test_a_cast_under_no_event_of_its_own_is_every_events(self):
        source = """struct npc_two { void UpdateAI(uint32) { while (uint32 eventId = events.ExecuteEvent())
                    me->CastSpell(me, spells[eventId], false); } };"""
        self.assertEqual(run_on(source), ["npc_two"])
        one = "if (eventId == EVENT_A) { DoCastSelf(SPELL_A); continue; } "
        self.assertEqual(run_on(self.loop("").replace("switch (eventId) {  }", one)), [])
        self.assertEqual(run_on(self.loop("").replace("switch (eventId) {  }", one + "DoCastSelf(spells[eventId]);")),
                         ["npc_one"])
        rest = "DoCastSelf(SPELL_A); events.Repeat(2s);"
        for leave, found in (("return;", []), ("{ continue; }", []), ("Talk(1);", ["npc_one"])):
            guarded = f"if (eventId != EVENT_A) {leave} {rest}"
            self.assertEqual(run_on(self.loop("").replace("switch (eventId) {  }", guarded)), found, leave)


# Judges that read nothing after a run's last kill, each with why. Any other judge's map has to be one on which
# dungeon-clear holds a test run's end (kTestHoldMaps, its patch 0020 and later): the run ends on that kill, and what
# the harness would read 5 s after it is lost.
NOTHING_AFTER = {
    "brc": "its fields on Obsidius are read up to his kill, and nothing of his is looked for afterwards",
    "tjs": "its doors open on Mari's and Lorewalker's kills, before the Sha's, and loot is read in the kill's own hook",
    "tott": "Ozumat's fields end with his kill, and the charm it times after a kill is Ghur'sha's",
}
CLEAR_PATCHES = Path(__file__).resolve().parents[2] / "patches" / "mod-dungeon-clear"


def held_maps(patches) -> set[int]:
    """The maps in dungeon-clear's kTestHoldMaps, as the last of the patches that sets the list leaves it."""
    added = re.compile(r"^\+.*\bkTestHoldMaps\[\]\s*=\s*\{([^}]*)\}", re.M)
    lists = [found for text in patches for found in added.findall(text)]
    return {int(n) for n in re.findall(r"\d+", lists[-1])} if lists else set()


def late_reads(source: str, boss: str) -> list[str]:
    """The fields of a judge that are read some seconds after this boss's kill, by their names."""
    name = rf"(?:{boss}|\{{\w+\}})"
    return re.findall(rf"\b\w+_\d+s_{name}(?!\w)|(?<!\w){name}_(?:\w+_)?\d+s\b", source)


class LastKillTest(unittest.TestCase):
    def test_a_judge_that_reads_after_the_last_kill_has_its_map_held(self):
        held = held_maps(path.read_text(encoding="utf-8") for path in sorted(CLEAR_PATCHES.glob("*.patch")))
        self.assertTrue(held, "no patch sets kTestHoldMaps")
        for name in sorted(on_disk()):
            with self.subTest(name):
                module = importlib.import_module(f"leeroy_dojo.realm.{name}")
                source = (REALM / f"{name}.py").read_text(encoding="utf-8")
                late = late_reads(source, module.BOSSES[-1])
                if name in NOTHING_AFTER:
                    self.assertEqual(late, [], "read seconds after the last boss's kill")
                    self.assertNotIn(getattr(module, "MAP", None), held, "needs no entry here")
                else:
                    self.assertIn(module.MAP, held, "dungeon-clear ends its runs on the last kill")
        self.assertEqual(set(NOTHING_AFTER) - on_disk(), set(), "no such judge")
        for reason in NOTHING_AFTER.values():
            self.assertGreater(len(reason.split()), 5)

    def test_a_late_reading_is_known_however_its_name_is_written(self):
        for name in ('"summons_alive_5s_sha"', 'f"summons_alive_5s_{b}"', '"sha_alive_5s"', 'f"{boss}_alive_10s"'):
            self.assertEqual(len(late_reads(f"key = {name}", "sha")), 1, name)
        for name in ('"summons_alive_5s_mari"', '"mari_alive_5s"', '"sha_kill_ms"', '"sharp_alive_5s"'):
            self.assertEqual(late_reads(f"key = {name}", "sha"), [], name)

    def test_the_last_patch_that_sets_the_list_counts(self):
        first = "+    inline constexpr std::uint32_t kTestHoldMaps[] = { 725 };\n"
        later = "-    inline constexpr std::uint32_t kTestHoldMaps[] = { 725 };\n" + first.replace("725", "725, 657")
        self.assertEqual(held_maps(["", first]), {725})
        self.assertEqual(held_maps([first, later, "+for (auto held : kTestHoldMaps)"]), {725, 657})
        self.assertEqual(held_maps([" " + first[1:]]), set())


# Bosses whose list of auras a quick kill is checked for (PlayerAuras) is empty: the policy, the boss's place, and why.
EMPTY_LISTS = {
    "Brc 2": "Karsh: his fight leaves no aura on a player",
    "Brc 5": "no boss of the instance: what any other number reads",
    "Stonecore 1": "Slabhide: his spells strike a player, and the eruption's own aura stays on its fissure",
    "Tjs 1": "Lorewalker Stonestep: none of his stories' auras reaches a player",
}
# Listed auras the boss's own AddAura doesn't simply put on a member, each with how its quick kill does.
ODD_AURAS = {
    75732: "Blackrock's runner puts it on in the tick of the kill, where the charm changes nothing (DojoBrcStimulus)",
    76628: "a ground aura: Beauty's puppy casts it at the engage and the member stands in it (DojoBrcStimulus, Drool)",
    76207: "the Throne's runner puts it on in the tick of the kill, where the charm changes nothing (DojoTottStimulus)",
    76230: "the fog's own area aura: the member stands by a summoned Mind Fog (DojoTottStimulus, MindFogAura)",
    106653: "a ground aura: the member walks into Mari's residue (DojoTjsStimulus, OnlyFromPool)",
}
LIB = DUNGEONS.parent / "Lib"
CHARMS = {2: "possesses", 6: "charms", 177: "charms"}
STAGED = next((up / "client-patches" for up in Path(__file__).resolve().parents if (up / "client-patches").is_dir()),
              None)


def aura_lists(policy: str) -> list[list[int]]:
    """The auras of each boss, in the order of the policy's PlayerAuras. A list that names one another way is refused:
    left out, it would go unchecked and move every later boss up by one."""
    lists = re.findall(r"\{([^{};]*)\}", functions(code(policy)).get("PlayerAuras", ""))
    if named := [group.strip() for group in lists if not re.fullmatch(r"[\d\s,]*", group)]:
        raise ValueError(f"PlayerAuras holds more than numbers: {named}")
    return [[int(n) for n in re.findall(r"\d+", group)] for group in lists]


def policies() -> dict[str, tuple[str, list[list[int]]]]:
    """Every dungeon's folder with its own policy's short name and aura lists. Its scripts may include another dungeon's
    policy for a helper, so its own is the one the fewest folders include; without one, "" and no list."""
    included = {}
    for folder in sorted(path for path in DUNGEONS.iterdir() if path.is_dir()):
        names = {name for file in folder.iterdir()
                 for name in re.findall(r'#include "Leeroy(\w+)Policy\.h"', file.read_text(encoding="utf-8"))}
        lists = {name: aura_lists((LIB / f"Leeroy{name}Policy.cpp").read_text(encoding="utf-8")) for name in names}
        included[folder.name] = {name: found for name, found in lists.items() if found}
    shared = [name for names in included.values() for name in names]
    return {folder: min(lists.items(), key=lambda item: shared.count(item[0]), default=("", []))
            for folder, lists in included.items()}


def odd(row: dict) -> str | None:
    """Why a boss's AddAura doesn't simply put this spell on a member, or None. AddAura applies a spell's own auras only
    (effect 6): not the ground's (27), not a caster's area aura, and a spell that only removes (164) has none."""
    effects = [(int(row[f"Effect_{i}"]), int(row[f"EffectAura_{i}"])) for i in (1, 2, 3)]
    own = [aura for effect, aura in effects if effect == 6 and aura]
    if not own:
        return "no aura of its own: effects " + ", ".join(str(effect) for effect, _ in effects if effect)
    return next((f"{CHARMS[aura]} whoever has it" for aura in own if aura in CHARMS), None)


def staged_spells() -> dict[int, dict]:
    """The spell rows of every dungeon staged on this machine. They are never committed, so CI has none."""
    found: dict[int, dict] = {}
    for path in sorted(STAGED.glob("*/*/install/*.rows.json")) if STAGED else ():
        for row in json.loads(path.read_text(encoding="utf-8"))["tables"].get("spell_dbc", {}).get("rows", ()):
            found[int(row["ID"])] = row
    for path in sorted(STAGED.glob("*/*/install/*-spells.sql")) if STAGED else ():
        for _, row in ids.rows(path, tables={"spell_dbc"}):
            found[int(row["ID"])] = row
    return found


class QuickKillAuraTest(unittest.TestCase):
    def test_every_dungeon_lists_its_bosses_auras_and_an_empty_list_has_a_reason(self):
        empty, listed, used = set(), set(), set()
        for folder, (name, found) in policies().items():
            with self.subTest(folder):
                self.assertNotIn(name, used | {""}, "no PlayerAuras of its own")
                used.add(name)
                empty |= {f"{name} {i}" for i, auras in enumerate(found) if not auras}
                listed |= {aura for auras in found for aura in auras}
                module = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", name).lower()
                if module in on_disk():
                    bosses = importlib.import_module(f"leeroy_dojo.realm.{module}").BOSSES
                    self.assertGreaterEqual(len(found), len(bosses), "a list for every boss")
        self.assertEqual(empty, set(EMPTY_LISTS), "each empty list needs a reason, and nothing else has one")
        self.assertEqual(set(ODD_AURAS) - listed, set(), "no boss lists it")
        for reason in (*EMPTY_LISTS.values(), *ODD_AURAS.values()):
            self.assertGreater(len(reason.split()), 5)

    def test_every_listed_aura_can_be_put_on_a_member(self):
        rows, seen = staged_spells(), set()
        if not rows:
            self.skipTest("no staged spell rows on this machine")
        for folder, (_, found) in policies().items():
            for aura in (aura for auras in found for aura in auras):
                with self.subTest(folder, aura=aura):
                    if aura not in rows:
                        self.skipTest("its row isn't staged here")
                    why = odd(rows[aura])
                    seen |= {aura} if why else set()
                    self.assertTrue(why is None or aura in ODD_AURAS, why)
        self.assertEqual(set(ODD_AURAS) & set(rows) - seen, set(), "needs no entry here")

    def test_a_list_with_anything_but_numbers_is_refused(self):
        policy = "L const& PlayerAuras(uint32 boss) {{ static A const all = {{ {{ {} }}, {{}} }}; return all[boss]; }}"
        self.assertEqual(aura_lists(policy.format("80800, 80801, // both\n")), [[80800, 80801], []])
        for auras in ("SPELL_X", "80800, SPELL_Y", "80800, Aura(80801)"):
            with self.subTest(auras), self.assertRaisesRegex(ValueError, "PlayerAuras"):
                aura_lists(policy.format(auras))

    def test_the_rule_for_an_aura_that_cannot_simply_be_put_on(self):
        def row(*effects):
            effects += ((0, 0),) * (3 - len(effects))
            return {f"{key}_{i}": pair[k] for i, pair in enumerate(effects, 1)
                    for k, key in enumerate(("Effect", "EffectAura"))}
        self.assertIsNone(odd(row((2, 0), (6, 3))))
        self.assertIsNone(odd(row((6, 4), (164, 0))))
        for effects in (((27, 3),), ((3, 0), (27, 3)), ((129, 3),), ((164, 0),), ((2, 0),)):
            self.assertIn("no aura of its own", odd(row(*effects)))
        for aura in (2, 6, 177):
            self.assertIn("whoever has it", odd(row((6, 56), (6, aura))))

    def test_the_lists_are_read_as_the_policies_write_them(self):
        table = """std::vector<int> const& PlayerAuras(int boss) {
            static std::array<std::vector<int>, 3> const auras = { {
                { 11, 12 }, // the first: 99
                {}, std::vector<int>{ 13 } } };
            return auras[boss]; }"""
        self.assertEqual(aura_lists(table), [[11, 12], [], [13]])
        switch = """std::vector<int> const& PlayerAuras(int boss) { static std::vector<int> const one = { 11 };
            static std::vector<int> const none; switch (boss) { case 0: return one; default: return none; } }"""
        self.assertEqual(aura_lists(switch), [[11]])
        self.assertEqual(aura_lists("int Other() { return 1; }"), [])
