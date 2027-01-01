"""`realm diag`: the Blackrock Caverns diagnosis. Its rules and its readings are tested on tries and lines alone, its
session on a fake realm behind the seams `realm sets` uses (test_sets). No server, database or model runs."""

import argparse
import ast
import contextlib
import dataclasses
import io
import itertools
import json
import re
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import brc_diag, cli, gear, rest, sets
from leeroy_dojo.realm.brc_diag import Try
from leeroy_dojo.realm.layout import LayoutError
from test_realm import running_worlds

# Verbatim lines. The first six kinds are #772's modules/mod-dojo/tests/fixtures/brc_diag_lines.jsonl at 992f3b1c, the
# mech line its brc_lines.jsonl, and the chain, romogg, beauty, obsidius and karsh lines its tests/TestBrc.cpp.
STAGE = "dojo_brc_stage instance=77 from=brc-karsh"
STATE = ("dojo_brc_state instance=77 pull=2 boss=romogg ms=33000 at=cast boss_pct=83.25 trash=39978:2,39980:1 "
         "m=1001/t/95.00/na/3.46/191.20/1/chain;1002/h/0.00/12.50/20.00/191.30/0/none;"
         "1003/d/50.00/7.00/18.00/190.00/0/trash")
EMPTY_STATE = "dojo_brc_state instance=9 pull=1 boss=karsh ms=0 at=end boss_pct=na trash=none m=none"
END = "dojo_brc_end instance=77 pull=1 boss=obsidius result=kill ms=66123 boss_pct=1.50 alive=5 raz=2"
WIPE = "dojo_brc_end instance=77 pull=1 boss=corla result=wipe ms=9000 boss_pct=41.50 alive=0 raz=1"
LOST = "dojo_brc_end instance=77 pull=3 boss=beauty result=lost ms=2000 boss_pct=77.00 alive=3 raz=1"
UNKNOWN = "dojo_brc_end instance=77 pull=4 boss=karsh result=unknown ms=4000 boss_pct=na alive=na raz=0"
JOINED = "dojo_brc_trash instance=77 pull=1 boss=romogg ms=8000 event=join entry=39982 spawn=1645012 reason=hit"
WALK_IN = "dojo_brc_trash instance=77 pull=2 boss=corla ms=0 event=join entry=39978 spawn=1645010 reason=fighting"
CALLED = ("dojo_brc_trash instance=77 pull=1 boss=romogg ms=20000 event=died entry=39980 spawn=1645011 "
          "reason=call_for_help")
WALKING = "dojo_brc_follow instance=77 ms=4000 yd=12.34 moved=6.50 past=1 alive=1 result=walking"
PASS = "dojo_brc_follow instance=77 ms=5000 yd=9.00 moved=6.50 past=1 alive=1 result=pass"
TELEPORTED = "dojo_brc_follow instance=77 ms=5000 yd=60.00 moved=16.00 past=0 alive=1 result=teleported"
LATE = "dojo_brc_follow instance=77 ms=60001 yd=30.00 moved=0.00 past=0 alive=1 result=late"
DIED = "dojo_brc_follow instance=77 ms=8000 yd=30.00 moved=0.00 past=0 alive=0 result=died"
MECH = ("dojo_brc_mech instance=7 chain_up=1 chain_first=1 skull_casts=6 skull_hits=0 zealots_evolved=2 "
        "mind_controlled=0 karsh_armour=1 karsh_stacks_max=14 obsidius_69=1 obsidius_34=1 dark_command_interrupts=3 "
        "raz_area2=1 raz_stall_near=0 wardens_dead_at_engage=7 beam_left=4 beam_return_s_max=12 "
        "zealot_unbeamed_s_max=9 flicker_max_10s=2 beam_on_player=0 tank_released=1 post_turns=3 beam_left_other=1 "
        "beam_return_other_s_max=22 beam_plans=5 karsh_plans=2")
CHAIN = ("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=30000 end_ms=38000 killed=0 end=channel anchor=aura "
         "dps_alive=3 dps_hit=1 tank_hit=1 heal_hit=0 dmg_d=1800 dmg_t=400 dmg_h=0 end_cause=interrupted "
         "first_d_ms=1000 first_t_ms=2500 first_h_ms=-1 on_chain=4 melee_far=1 no_los=0 heal_breaks=1 "
         "ranged_on_chain=2 burst_on_chain=2 pet_dmg=0 channel_end_ms=-1 cut_by=none")
ROMOGG = ("dojo_brc_romogg instance=77 pull=2 result=wipe ms=41057 clock=cfh helpers=3 helpers_fighting=1 chains=2 "
          "chains_killed=1 skull_begun=2 skull_landed=1 skull_hits=5 chain_bots=3 run_bots=1 stuck_bots=2 "
          "danger_yd=13")
BEAUTY = ("dojo_brc_beauty instance=77 pull=1 splash_hits=2 roar_fears=2 roar_fears_t=1 charge_t=0 charge_h=1 "
          "charge_d=2 breath_tank_raw=5100 pups_at_engage=3 pups_joined=2 pup_deaths_ms=12000,18500 runty_hit=1")
UNBEAMED = "dojo_brc_unbeamed instance=77 pull=1 zealot=9001 x=585.03 y=982.90 from_ms=0 to_ms=31100 ended=died"
ROAR = "dojo_brc_roar instance=77 pull=1 ms=36012 tank=1 heal=0"
OBSIDIUS = ("dojo_brc_obsidius instance=77 pull=1 twitchy_t=1 twitchy_h=0 twitchy_d=4 veil_max_t=4 veil_max_h=0 "
            "veil_max_d=2 shadow_melee=4 shadows_engage=h,- shadows_t1=d,- shadows_t2=none")
KARSH = "dojo_brc_karsh instance=77 pull=1 heatwave_hits=3 heatwave_nontank=2 reheat_stacks=3,5 cleave_nontank=0"
# From the fixtures of the mod-dojo change that adds the line, at 1441934f.
BEAM = ("dojo_brc_beam instance=7 pull=1 member=12 post=1 stacks=83 left_ms=36400 back_ms=21300 ended=back died=0 "
        "feared=1")
OVER = ("dojo_brc_beam instance=7 pull=2 member=13 post=0 stacks=70 left_ms=51000 back_ms=-1 ended=over died=1 "
        "feared=0")
# From a recorded set run's Server.log (round 2).
DEATH = ("dojo_brc_death instance=1 pull=1 boss=romogg at_ms=38356 player=103 role=t killer=39980 blow=melee "
         "blow_dmg=526 overkill=287 taken5=39982/melee=6220,39980/melee=5543,39978/melee=2877,39980/dot:76497=1796,other=4703 "
         "heal5=8640 alive=4")
# dungeon-clear's own words for how a run ended, from round 2's records.
NO_PATH = ("stalled for over 120s: Can't path to Karsh Steelbender: path didn't make forward progress. I'll try to "
           "clear intervening mobs; if that doesn't help, 'dc skip' to move on.")
DEAD_END = ("stalled for over 120s: Can't reach Karsh Steelbender: the route dead-ends short of it (likely on a ledge "
            "or across a gap the navmesh doesn't span). Use 'dc skip' to move to the next boss.")
REBUILT = "[DC:Tank] path rebuilt -> Karsh Steelbender (async): segs=16 firstSegPts=9 complete=true"
OPENED = "[DC] steep pass map=645 polys=7 opened"
# dungeon-clear's four ways to say that the landing stayed shut (the landing's patch at 8118e0b0).
SHUT = ("[DC] steep pass map=645 expected=7 found=6 too_steep=1: the navmesh changed, nothing was opened",
        "[DC] steep pass map=645: the navmesh refused a tag, not every polygon was opened",
        "[DC] steep pass map=645: its navmesh tile is not loaded, nothing was opened",
        "[DC] steep pass map=645: its navmesh tile changed since the first instance, restart the server to open it")

PARTS = {part.name: part for part in brc_diag.PARTS}
FIVE = {"romogg": "brc", "corla": "brc-corla", "karsh": "brc-karsh", "beauty": "brc-beauty",
        "obsidius": "brc-obsidius"}
OWN = {"romogg": ROMOGG, "beauty": BEAUTY, "obsidius": OBSIDIUS, "karsh": KARSH}
BOSS_AT = {token: boss for boss, token in FIVE.items()}
SPOT = (493.33, 821.60, 116.45, 450.0)  # the design's section 2a
OTHER_SPOT = (470.0, 830.0, 126.5, 466.0)

# The design's "Disturbed tries", word for word: its table of the mobs that disturb a try, and its line on Beauty's
# others.
PAGE = """| `brc-corla` | Twilight Flame Callers 39708, spawns 5400017 and 5400018 | 7 yd | 42 s |
| `brc-karsh` | Evolved Twilight Zealot 39987, spawn 5400093 | 2 yd | 9 s |
| `brc-beauty` | Conflagration 39994, spawn 5400120 | 3 yd | 9 s |
| `brc-beauty` | Conflagration 39994, spawn 5400121 | 10 yd | 35 s |
| `brc-obsidius` | none | | |
- **Beauty only, and unlikely:** the Bellows Slaves 40084, spawns 5400188 to 5400190, count as named too."""
NO_KILL = ("lost", "disturbed", "none")  # the rulings on an open try that shows no kill


def page_mobs():
    """PAGE as {start: {spawn: entry}}."""
    found = {}
    for line in PAGE.splitlines():
        start = re.search(r"`(brc-\w+)`", line)
        mobs = found.setdefault(start.group(1) if start else "brc-beauty", {})
        spawns = [int(n) for n in re.findall(r"\b54\d{5}\b", line)]
        if re.search(r"54\d{5} to 54\d{5}", line):
            spawns = range(spawns[0], spawns[1] + 1)
        mobs.update({spawn: int(re.search(r"\b\d{5}\b", line).group()) for spawn in spawns})
    return found


MOBS = [(start, spawn, entry) for start, mobs in page_mobs().items() for spawn, entry in mobs.items()]


def made(line, **fields):
    """A verbatim line with other values in its own fields."""
    for name, value in fields.items():
        line, n = re.subn(rf"(?<=\s){name}=\S*", lambda _: f"{name}={value}", line, count=1)
        assert n == 1, name
    return line


def party(yd=20.0, hp=100.0, size=5, **other):
    """A state line's members; `other` maps m1..m5 to their own fields after the role."""
    return ";".join(f"100{i}/{'thddd'[i - 1]}/" + other.get(f"m{i}", f"{hp:.2f}/50.00/{yd:.2f}") + "/113.00/0/boss"
                    for i in range(1, size + 1))


def state_line(boss, ms, at="tick", i=77, number=1, m=None):
    return made(STATE, instance=i, pull=number, boss=boss, ms=ms, at=at, trash="none", m=m or party())


def joined(boss, spawn, entry, ms=12000, reason="hit", **fields):
    """A mob's line as it joins his first pull."""
    return made(JOINED, **{**dict(pull=1, boss=boss, ms=ms, entry=entry, spawn=spawn, reason=reason), **fields})


def pull_lines(boss, i, result="kill", ms=90000, number=1, **end):
    """A pull's lines: its states every 5 s, the boss gone at the last, then what the observer writes as it ends."""
    lines = [state_line(boss, t, "tick" if t else "engage", i, number) for t in range(0, ms, 5000)]
    lines += [state_line(boss, ms, "end", i, number, party().replace("/20.00/", "/invalid/")),
              made(DEATH, instance=i, pull=number, boss=boss, at_ms=45000)]
    if boss == "romogg":
        lines.append(made(CHAIN, instance=i, pull=number))
    if boss in OWN:
        lines.append(made(OWN[boss], instance=i, pull=number))
    raz = 2 if boss == "obsidius" else 1
    return lines + [made(END, instance=i, pull=number, boss=boss, result=result, ms=ms,
                         **{"raz": raz, "alive": 0 if result == "wipe" else 4, **end})]


def without(lines, *tags):
    return [line for line in lines if not line.startswith(tags)]


def record(plan="tp-1", instance=77, seed=1, **fields):
    return {**dict(runId=f"tr-{plan}", planId=plan, instanceId=instance, level=82, gearIlvl=245, gearQuality=4,
                   compSeed=seed, bossesKilled=0, bossesTotal=1, durationS=300, deaths=[], comp=[], result="wipe",
                   failReason="party wiped on him", stallAtEnd="", watchdog=dict(pauseGraceS=60),
                   statusTimeline=[dict(t=1, state="moving"), dict(t=9, state="resting", detail="Waiting.")]),
            **fields}


def entry(part="karsh", rec=None, seed=1, **fields):
    return {**dict(set=part, seed=seed, session="s1", plan="tp-1", run="tr-tp-1", record=rec, manual=False, gone=False,
                   errors_from=0), **fields}


KILLED = record(bossesKilled=1, result="success", failReason="")


def read(boss="karsh", lines=None, rec=KILLED, errors=(), stage=None, mech=None, **fields):
    """read_try on one run in instance 77: a kill unless told otherwise, its stage line first at a later start."""
    part = PARTS[boss]
    if stage is None:
        stage = [made(STAGE, **{"from": part.key})] if boss != "romogg" else []
    server = [*stage, *(pull_lines(boss, 77) if lines is None else lines),
              *([made(MECH, instance=77)] if mech is None else mech)]
    dc = ["2026-12-24 12:00:00 TESTRUN tr-tp-1 running: instance 77 with 1 bosses/objectives"]
    return brc_diag.read_try(part, entry(boss, rec, **fields), server, dc, errors)


MOB = dict(entry=39987, spawn=5400093, ms=0, event="join", reason="fighting")


def tries(text, seeds=range(1, 11)):
    """Tries by letter: K a kill, L a lost pull, k and l one to look at, P no path, S a stall, N never fought, H a
    harness fault in a kill, h one without an end line, I one the runner died in, C a crash, T and t a party that died
    on its way, of two causes, D and d a loss and a kill with a named mob in the pull, U and u a loss and a kill where
    nobody can tell."""
    kinds = dict(K=dict(pull="kill"), L=dict(pull="lost"), k=dict(pull="kill", look=["x"]),
                 l=dict(pull="lost", look=["x"]), P=dict(fault1="no path"), S=dict(fault1="stall"),
                 N=dict(fault1="boss never fought"), H=dict(pull="kill", harness=["x"]),
                 h=dict(harness=["x"]), I=dict(harness=["cut off"], cut=True),
                 C=dict(pull="lost", fault5="the server went down"), T=dict(died="Mad Prisoner"),
                 t=dict(died="Crazed Mage"), D=dict(pull="lost", named=[MOB]), d=dict(pull="kill", named=[MOB]),
                 U=dict(pull="lost", doubt="x"), u=dict(pull="kill", doubt="x"))
    return [Try(seed=i, **{k: list(v) if isinstance(v, list) else v for k, v in kinds[c].items()})
            for i, c in zip(seeds, text)]


def swap(lines, tag, **fields):
    """The lines, with other values in the fields of those that carry `tag`."""
    return [made(line, **fields) if tag in line else line for line in lines]


def odd_runs():
    """Runs that ended in anything but a plain kill or a plain loss, as they are read: at least one for each thing the
    runner's code can find."""
    kill, wipe = pull_lines("karsh", 77), pull_lines("karsh", 77, "wipe")
    setup = record(result="setup_failed", failReason="login timed out")
    blamed = record(failReason="party wiped on Karsh Steelbender (last standing: Tank)")
    end = made(END, boss="karsh", raz=1)

    def mech(boss, result="wipe", **fields):
        return read(boss, pull_lines(boss, 77, result), KILLED if result == "kill" else record(),
                    mech=[made(MECH, instance=77, **fields)])
    return [
        # the harness's
        read(lines=kill[:-1], rec=None), read(lines=[], rec=None), read(lines=kill[:-1], rec=None, cut=True),
        read(lines=[], rec=None, cut=True), read(lines=[], rec=dict(setup, setupStage="spawning_bots", instanceId=0)),
        read(lines=[], rec=dict(setup, setupStage="starting")), read(rec=dict(setup, setupStage="starting")),
        read(rec=record(instance=78)), read(lines=[], rec=record(), stage=[], mech=[]), read(mismatch="compSeed 9"),
        read(rec=record(watchdog=dict(pauseGraceS=300))),
        brc_diag.read_try(PARTS["karsh"], entry("karsh", record(instance=0)), [STAGE, *kill], [], []),
        read(lines=[], rec=record(result="aborted"), manual=True),
        read(lines=[], rec=record(result="aborted", failReason="leader gone")), read(stage=[]),
        read(stage=[made(STAGE, **{"from": "brc-corla"})]), read("romogg", stage=[STAGE]), read(lines=kill[:-1]),
        read(lines=[], rec=blamed), read(lines=[]), read(stage=[STAGE + " from=x"]), read(lines=[made(end, ms="soon")]),
        read(lines=wipe + kill), read(lines=pull_lines("karsh", 77, number=2)),
        read("obsidius", pull_lines("obsidius", 77, raz=1)),
        # the dungeon's or the build's
        *(read(lines=[], rec=record(result=result, failReason=reason)) for result, reason in (
            ("stalled_timeout", NO_PATH), ("no_progress", "no progress for 600s"), ("overall_timeout", "too long"),
            ("wipe", "party wiped to trash: Mad Prisoner"))),
        read(gone=True), read(lines=[], rec=None, gone=True), read(errors=[(9, "Script: `x`")]),
        read(gone=True, errors=[(9, "Script: `x`")]), read(unsaved="nobody can read it"),
        # a person's to judge
        read(errors=[(9, SHUT[1])]), read(errors=None), read(rec=None), read(rec=None, cut=True),
        read(lines=wipe, rec=None), read(rec=record(bossesKilled=0)), read(rec=record(bossesKilled=None)),
        read(lines=wipe), read("romogg", rec=record(failReason="party wiped on Rom'ogg Bonecrusher")),
        *(read(lines=pull_lines("karsh", 77, result, alive=alive), rec=record(bossesKilled=int(result == "kill")))
          for result, alive in (("reset", 1), ("reset", "na"), ("lost", 3), ("unknown", "na"), ("kill", 0),
                                ("kill", "na"), ("wipe", 1), ("wipe", "na"))),
        read(lines=[made(end, result="reset", ms=4000)]), read(lines=[made(end, ms=16000)]),
        read("romogg", swap(pull_lines("romogg", 77), "dojo_brc_romogg", chains=0)),
        read("romogg", swap(pull_lines("romogg", 77), "dojo_brc_romogg", skull_begun=0)),
        read(lines=swap(kill, "dojo_brc_karsh", reheat_stacks="none")),
        read("beauty", swap(pull_lines("beauty", 77), "dojo_brc_beauty", charge_t=0, charge_h=0, charge_d=0)),
        read("beauty", swap(pull_lines("beauty", 77), "dojo_brc_beauty", roar_fears=0)),
        mech("corla", beam_plans=0), mech("karsh", karsh_plans=0), mech("obsidius", "kill", obsidius_69=0),
        mech("obsidius", "kill", obsidius_34=0)]


FINDINGS = ("harness", "look", "fault1", "fault5", "died")


def finding_texts():
    """(field, text) of all that the runner's own code can find in a try, read from that code: what it adds to one of
    these fields or sets there, what _run_faults returns, and the mechanics it asks for. "{}" stands for a value."""
    def texts(node, names):
        if isinstance(node, ast.Constant):
            return [node.value] if isinstance(node.value, str) else []
        if isinstance(node, (ast.JoinedStr, ast.BinOp)):
            parts = node.values if isinstance(node, ast.JoinedStr) else (node.left, node.right)
            return ["".join(found) for found in itertools.product(*(texts(part, names) for part in parts))]
        if isinstance(node, ast.IfExp):
            return texts(node.body, names) + texts(node.orelse, names)
        if isinstance(node, (ast.BoolOp, ast.List, ast.Tuple)):
            return [text for part in getattr(node, "values", None) or node.elts for text in texts(part, names)]
        if isinstance(node, ast.Name) and node.id in names:  # a value named in the function first
            rest = {name: values for name, values in names.items() if name != node.id}
            return [text for value in names[node.id] for text in texts(value, rest)]
        known = getattr(brc_diag, node.id, None) if isinstance(node, ast.Name) else None
        return [known] if isinstance(known, str) else ["{}"]

    found = [("look", what + " in {} s") for *_, what in brc_diag.EXPECTED]
    found += [("look", what) for *_, what in brc_diag.KILL_EXPECTED]
    code = ast.parse(Path(brc_diag.__file__).read_text(encoding="utf-8"))
    for function in [node for node in ast.walk(code) if isinstance(node, ast.FunctionDef)]:
        names, into = {}, []
        for node in ast.walk(function):
            if isinstance(node, ast.Return) and function.name == "_run_faults":
                into.append(("harness", node.value))
            elif isinstance(node, ast.Call):
                if getattr(node.func, "attr", None) in ("append", "extend"):
                    into.append((getattr(node.func.value, "attr", None), node.args[0]))
                elif getattr(node.func, "id", None) == "Try":
                    into += [(word.arg, word.value) for word in node.keywords]
            elif isinstance(node, (ast.Assign, ast.AugAssign, ast.NamedExpr)):
                for target in getattr(node, "targets", None) or [node.target]:
                    into.append((getattr(target, "attr", None), node.value))
                    if isinstance(target, ast.Name):
                        names.setdefault(target.id, []).append(node.value)
        found += [(name, text) for name, value in into if name in FINDINGS for text in texts(value, names)]
    return sorted({(name, text) for name, text in found if text.strip("{}")})


def ruled(text, rulings):
    """Tries by letter with a person's rulings on them: 3 = "lost" is seed 3's."""
    found = tries(text)
    for seed, ruling in rulings.items():
        found[seed - 1].ruling = dict(ruling=ruling, reason="x", by="x")
    return found


class PauseLimitTest(unittest.TestCase):
    def test_a_try_whose_record_does_not_say_60_counts_as_neither(self):
        """A patrol scenario gives its runs 300 s, and `realm diag` has no gate that would notice one."""
        self.assertEqual((read().harness, read().shown.get("pause_s")), ([], 60))
        for watchdog in (dict(pauseGraceS=300), dict(pauseGraceS="60"), {}, None):
            with self.subTest(watchdog=watchdog):
                found = read(rec=KILLED | dict(watchdog=watchdog))
                self.assertIn("pause limit", " ".join(found.harness))
                self.assertIsNone(brc_diag.settled(found))


class RulesTest(unittest.TestCase):
    """The design's sections 0, 4 and 5, over tries alone."""

    def test_only_a_kill_or_a_loss_with_nothing_beside_it_is_settled(self):
        """Whatever else was found leaves the try open, also under a name or in a field that nobody has thought of."""
        later = dataclasses.make_dataclass("Try", [("odd", str, None)], bases=(Try,))
        values = {field.name: ["x"] if field.default is dataclasses.MISSING else True if field.default is False else "x"
                  for field in dataclasses.fields(later)
                  if field.name not in ("seed", "pull", "named", "doubt", "spoiled", "ruling", "shown")}
        self.assertLessEqual({*FINDINGS, "cut", "entrance_stage", "odd"}, set(values))
        with patch.object(brc_diag, "Try", later):
            for pull in ("kill", "lost"):
                t = later(1, pull=pull, shown=dict(ms=1))
                self.assertEqual((t.open, t.counted, brc_diag.verdict(t)),
                                 (False, pull, dict(kill="kill", lost="lost pull")[pull]))
                for name, value in values.items():
                    if (pull, name) == ("lost", "unproven"):  # the test after this one
                        continue
                    with self.subTest(pull=pull, name=name):
                        t = later(1, pull=pull, **{name: value})
                        self.assertEqual((t.open, t.counted), (True, None))
                        self.assertIn("to look at", brc_diag.verdict(t))
                        self.assertEqual("kill" in brc_diag.rulable(t), (pull, name) == ("kill", "look"))
            for pull in (None, "draw"):
                t = later(1, pull=pull)
                self.assertEqual((t.open, t.counted), (True, None))
                t = later(1, pull=pull, named=[MOB])
                self.assertEqual((t.open, t.counted), (True, None))

    def test_a_loss_with_its_record_is_settled_beside_the_world_s_end_alone(self):
        """PM, 2026-12-30: it stays a loss, whether anybody can read what its group wore or not, and the crash or the
        hang is still named as something to mend."""
        kept = dict(shown=dict(dc=dict(result="wipe")))
        for down in (None, "the server went down", "the server stopped answering"):
            for more in (dict(kept, fault5=down), dict(kept, fault5=down, unproven="x")):
                with self.subTest(**more):
                    t = Try(1, pull="lost", **more)
                    self.assertEqual((t.open, t.counted, brc_diag.verdict(t)),
                                     (False, "lost", f"lost pull; fault 5: {down}" if down else "lost pull"))
                    t = Try(1, pull="lost", named=[MOB], **more)
                    self.assertEqual((t.open, t.counted, t.disturbed), (False, None, True))
                for name, value in dict(harness=["x"], look=["x"], fault1="x", fault5="x", died="x", cut=True,
                                        doubt="x", entrance_stage=True).items():
                    with self.subTest(name=name, **more):
                        t = Try(1, pull="lost", **{**more, name: value})
                        self.assertEqual((t.open, t.counted), (True, None))
            for shown in (dict(), dict(dc=dict(result=None))):  # without its record the end may have cut it off
                with self.subTest(down=down, shown=shown):
                    self.assertEqual(Try(1, pull="lost", fault5=down, shown=shown).open, down is not None)
            self.assertEqual(brc_diag.sets_wait([Try(n, pull="lost", fault5=down, **kept) for n in (1, 2, 3)]), True)

    def test_a_disturbed_loss_counts_as_neither_and_a_win_stays_a_win(self):
        for letter, is_open, counted, disturbed, reads, rulable in (
                ("D", False, None, True, "disturbed", None), ("d", False, "kill", True, "kill, disturbed", None),
                ("U", True, None, False, "to look at", NO_KILL), ("u", False, "kill", False, "kill", None),
                ("T", True, None, True, "no pull: the party died on its way (Mad Prisoner), disturbed, to look at",
                 ("disturbed",))):
            with self.subTest(letter=letter):
                [t] = tries(letter)
                self.assertEqual((t.open, t.counted, t.disturbed, brc_diag.verdict(t)),
                                 (is_open, counted, disturbed, reads))
                if rulable:
                    self.assertEqual(brc_diag.rulable(t), rulable)
        self.assertEqual(brc_diag.counts(tries("KLDdT")), (2, 1))

    def test_once_a_mob_is_named_no_doubt_about_the_others_changes_the_reading(self):
        lost, won = (Try(1, pull=pull, named=[MOB], doubt="x") for pull in ("lost", "kill"))
        self.assertEqual((lost.open, lost.counted, lost.disturbed, brc_diag.verdict(lost)),
                         (False, None, True, "disturbed"))
        self.assertEqual((won.open, won.counted, won.disturbed, brc_diag.verdict(won)),
                         (False, "kill", True, "kill, disturbed"))
        self.assertIn("seeds 1, 1", brc_diag.early_stop([lost, won]) or "")

    def test_where_a_mob_is_named_or_the_party_died_on_its_way_no_ruling_makes_it_undisturbed(self):
        for name, t, want in (
                ("a mark beside a loss", Try(1, pull="lost", named=[MOB], look=["x"]), ("disturbed",)),
                ("a mark beside a kill", Try(1, pull="kill", named=[MOB], look=["x"]), ("kill", "disturbed")),
                ("a fault", Try(1, pull="lost", named=[MOB], fault5="x"), ("disturbed",)),
                ("a harness fault", Try(1, pull="lost", named=[MOB], harness=["x"]), ("disturbed",)),
                ("a harness fault in a kill", Try(1, pull="kill", named=[MOB], harness=["x"]), ("disturbed",)),
                ("a harness fault on the way", Try(1, died="Mad Prisoner", harness=["x"]), ("disturbed",)),
                ("died on its way", Try(1, died="Mad Prisoner"), ("disturbed",))):
            with self.subTest(name=name):
                self.assertEqual((t.open, brc_diag.rulable(t)), (True, want))

    def test_a_fault_or_a_mark_goes_before_a_disturbed_loss(self):
        for name, value in (("look", ["x"]), ("fault5", "x"), ("harness", ["x"]), ("cut", True)):
            with self.subTest(name=name):
                t = Try(1, pull="lost", named=[MOB], **{name: value})
                self.assertEqual((t.open, t.counted), (True, None))
                self.assertIn("to look at", brc_diag.verdict(t))
                self.assertNotIn("lost", brc_diag.rulable(t))
        marked = Try(1, pull="kill", named=[MOB], look=["x"])
        self.assertEqual((marked.disturbed, brc_diag.rulable(marked)), (True, ("kill", "disturbed")))
        marked.ruling = dict(ruling="kill", reason="x", by="x")
        self.assertEqual((marked.disturbed, marked.counted, brc_diag.verdict(marked)),
                         (True, "kill", "ruled kill; disturbed"))

    def test_two_disturbed_tries_stop_the_boss_wherever_they_come(self):
        """Won or lost, over the extra seeds too. A harness fault is no try, and what nobody can tell is not one yet."""
        for text, seeds in (("DD", "1, 2"), ("dKd", "1, 3"), ("DKLd", "1, 4"), ("TT", "1, 2"), ("Tt", "1, 2"),
                            ("TKT", "1, 3"), ("TKD", "1, 3"), ("DKKLLCd", "1, 7"), ("KKKdd", "4, 5"), ("D", None),
                            ("dKLLT", "1, 5"), ("KLd", None), ("DU", None), ("dKu", None), ("UU", None)):
            with self.subTest(text=text):
                found = tries(text)
                why = brc_diag.early_stop(found) or ""
                self.assertEqual("two disturbed tries" in why, bool(seeds), why)
                if seeds:
                    self.assertIn(f"seeds {seeds}", why)
                    self.assertIn("to the PM", why)
                    self.assertIsNone(brc_diag.next_seed(found))
                    self.assertIn(f"stopped early, {why}", brc_diag.unsettled(found))
        self.assertIn("5400093", brc_diag.early_stop(tries("DD")) or "")
        self.assertIn("Mad Prisoner", brc_diag.early_stop(tries("TD")) or "")
        noted = tries("DD")
        noted[1].harness.append("x")
        self.assertIsNone(brc_diag.early_stop(noted))

    def test_a_disturbed_loss_is_none_of_the_three_lost_pulls(self):
        self.assertEqual(brc_diag.next_seed(tries("KKLLD")), 6)
        self.assertEqual(brc_diag.next_seed(tries("LLDKK")), 6)
        self.assertIsNone(brc_diag.sets_wait(tries("LLD")))
        self.assertEqual(brc_diag.kills_range(tries("KKLLD")), (2, 2, 4))
        self.assertEqual(brc_diag.boss_report(PARTS["karsh"], tries("KKKLD"))["sets_wait"], "no")

    def test_a_person_can_rule_a_try_disturbed_and_it_counts_for_the_stop(self):
        found = ruled("DU", {2: "disturbed"})
        self.assertEqual((found[1].open, found[1].counted, found[1].disturbed, brc_diag.verdict(found[1])),
                         (False, None, True, "ruled disturbed"))
        self.assertIn("seeds 1, 2", brc_diag.early_stop(found) or "")
        self.assertIsNone(brc_diag.early_stop(ruled("DU", {2: "lost"})))
        self.assertIn("seeds 1, 2", brc_diag.early_stop(ruled("TT", {1: "disturbed", 2: "disturbed"})) or "")

    def test_a_win_that_may_be_a_second_disturbed_try_keeps_the_answer_open(self):
        for text, want in (("KKKLu", "no"), ("KKKdu", "undecided"), ("KKKuu", "undecided"), ("KKKLd", "no")):
            with self.subTest(text=text):
                report = brc_diag.boss_report(PARTS["karsh"], tries(text))
                self.assertEqual(report["sets_wait"], want)
                self.assertEqual("nobody can tell" in " ".join(report["open"]), want != "no")
                self.assertIsNone(brc_diag.early_stop(tries(text)))

    def test_a_real_pull_is_a_fight_with_no_fault_and_no_harness_fault(self):
        for text, want in (("KLK", (2, 1)), ("KHCPSNT", (1, 0)), ("kl", (0, 0)), ("", (0, 0))):
            with self.subTest(text=text):
                self.assertEqual(brc_diag.counts(tries(text)), want)

    def test_the_first_five_seeds_run_whatever_the_first_ones_did(self):
        for text, want in (("", 1), ("K", 2), ("KKK", 4), ("LLLL", 5), ("KKKK", 5)):
            with self.subTest(text=text):
                self.assertEqual(brc_diag.next_seed(tries(text)), want)

    def test_extra_seeds_go_on_until_three_kills_or_three_lost_pulls(self):
        for text, want in (("KKKLL", None), ("LLLKK", None), ("KKLLT", 6), ("KKLLTK", None), ("KKLLTL", None),
                           ("KCCCC", 6), ("KCCCCCCCC", 10), ("KCCCCCCCCC", None), ("KKLLC", 6), ("KKLLk", 6)):
            with self.subTest(text=text):
                self.assertEqual(brc_diag.next_seed(tries(text)), want)

    def test_a_void_try_s_seed_runs_again_in_its_place(self):
        for text, seeds, want in (("KKKK", (1, 3, 4, 5), 2), ("KKLLT", (1, 2, 3, 4, 6), 5),
                                  ("KKLLT", (1, 2, 3, 4, 5), 6), ("KKLLTC", (1, 2, 3, 4, 5, 7), 6),
                                  ("KKKLLT", (1, 2, 3, 4, 5, 7), None),
                                  ("KKLLTL", (1, 2, 3, 4, 5, 7), 6),  # seed 7's loss does not stand for seed 6
                                  ("KCCCCCCCC", (1, 2, 3, 4, 5, 6, 8, 9, 10), 7)):
            with self.subTest(text=text, seeds=seeds):
                self.assertEqual(brc_diag.next_seed(tries(text, seeds)), want)

    def test_seeds_that_run_out_first_leave_the_boss_undecided(self):
        self.assertIn("undecided", str(brc_diag.stopped(tries("KCCCCCCCCC"))))
        self.assertIsNone(brc_diag.sets_wait(tries("KCCCCCCCCC")))
        self.assertEqual(brc_diag.stopped(tries("KKKLL")), "3 kills")
        self.assertEqual(brc_diag.stopped(tries("KLLLK")), "3 lost pulls")
        self.assertIsNone(brc_diag.stopped(tries("KKK")))

    def test_the_first_two_real_tries_in_the_same_fault_1_stop_the_boss(self):
        """A party that died on its way was no try at him, and neither was a harness fault."""
        for text, stops in (("PP", True), ("SS", True), ("NN", True), ("PS", False), ("P", False), ("KPP", False),
                            ("CC", False), ("PPK", True), ("TPP", True), ("PTP", True), ("HPP", True), ("IPP", True),
                            ("TKPP", False), ("CPP", False)):
            with self.subTest(text=text):
                self.assertEqual(brc_diag.early_stop(tries(text)) is not None, stops)
        self.assertIn("no path", str(brc_diag.early_stop(tries("PP"))))
        self.assertIsNone(brc_diag.next_seed(tries("PP")))

    def test_a_harness_fault_is_never_the_dungeon_s_fault_1(self):
        both = tries("PP")
        both[1].harness.append("no stage line")
        self.assertIsNone(brc_diag.early_stop(both))

    def test_two_harness_faults_in_a_row_stop_the_boss_wherever_they_come(self):
        for text, seeds in (("HH", "1 and 2"), ("KLHH", "3 and 4"), ("KLCCCHH", "6 and 7"), ("HKH", None),
                            ("H", None), ("II", None), ("HI", None), ("HIH", "1 and 3")):  # I: not the harness's
            with self.subTest(text=text):
                why = brc_diag.early_stop(tries(text))
                self.assertIn(seeds, why or "") if seeds else self.assertIsNone(why)

    def test_the_sets_wait_at_two_or_fewer_kills_in_the_first_five_real_pulls(self):
        for text, want in (("KKLLL", True), ("KKKLL", False), ("LLLLL", True), ("KKKKK", False),
                           ("LLL", True), ("KKK", False),  # five pulls could not change it any more
                           ("KKLL", None), ("KL", None), ("", None),
                           ("LLKKTLKKK", True),  # the fifth real pull is seed 6: what comes after does not count
                           ("HLLKKPK", None)):  # seeds 1 and 6 may be lost pulls
            with self.subTest(text=text):
                self.assertIs(brc_diag.sets_wait(tries(text)), want)

    def test_a_seed_left_to_run_can_still_change_the_answer(self):
        """A paused try's seed runs again before the later ones that ran already."""
        for text, seeds, want in (("KLKLL", (1, 3, 4, 5, 6), None), ("KKLK", (1, 3, 4, 5), False),
                                  ("LLLKK", (1, 2, 3, 4, 6), True),  # three losses alone decide it
                                  ("LLKKK", (2, 3, 4, 5, 6), None)):  # a loss at seed 1 leaves two kills in five
            with self.subTest(text=text, seeds=seeds):
                self.assertIs(brc_diag.sets_wait(tries(text, seeds)), want)

    def test_whatever_is_no_kill_and_no_loss_waits_for_a_person(self):
        """He may have wiped the party in it. A person can find a lost pull or nothing, never a kill."""
        for letter in "HhIPSNC":
            with self.subTest(letter=letter):
                found = tries(letter + "LLKKK")
                self.assertEqual((found[0].open, found[0].counted, brc_diag.rulable(found[0])),
                                 (True, None, NO_KILL))
                self.assertIsNone(brc_diag.sets_wait(found))
                for ruling, counted, wait in (("lost", (3, 3), True), ("none", (3, 2), False)):
                    found = ruled(letter + "LLKKK", {1: ruling})
                    self.assertEqual((brc_diag.counts(found), brc_diag.sets_wait(found)), (counted, wait))

    def test_no_ruling_lifts_an_early_stop_or_makes_one(self):
        for text, stops in (("hh", True), ("HH", True), ("KLhH", True), ("hPP", True), ("HPP", True), ("PP", True),
                            ("TT", True), ("Ktt", True), ("hK", False), ("hKh", False), ("KPP", False), ("Tt", True)):
            before = brc_diag.early_stop(tries(text))
            self.assertEqual(before is not None, stops, text)
            marks = [t.seed for t in tries(text) if t.pull is None or t.harness]
            for rulings in itertools.product(("lost", "none"), repeat=len(marks)):
                with self.subTest(text=text, rulings=rulings):
                    found = ruled(text, dict(zip(marks, rulings)))
                    self.assertEqual((brc_diag.early_stop(found), brc_diag.next_seed(found) is None), (before, stops))
                    self.assertEqual("stopped early" in " ".join(brc_diag.unsettled(found)), stops)

    def test_what_is_not_settled_for_a_boss_is_listed(self):
        for text, seeds, want in (
                ("KKKLL", range(1, 6), []), ("KKK", range(1, 4), ["no try at seeds 4, 5"]),
                ("KKLLT", range(1, 6), ["no try at seed 6", "1 to rule on (seed 5)"]), ("KKKLL", (1, 2, 3, 4, 4), [
                    "no try at seed 5", "more than one try at seed 4"]),
                ("KKKlh", range(1, 6), ["2 to rule on (seeds 4, 5)"]),
                ("LLLll", range(1, 6), ["2 to rule on (seeds 4, 5); no ruling makes it a no"]),
                ("KKKHH", range(1, 6), ["2 to rule on (seeds 4, 5)",
                                        "stopped early, two harness faults in a row (seeds 4 and 5)"])):
            with self.subTest(text=text, seeds=seeds):
                self.assertEqual(brc_diag.unsettled(tries(text, seeds)), want)
        self.assertEqual(brc_diag.unsettled(ruled("KCCCCCCCCC", {seed: "none" for seed in range(2, 11)})),
                         ["the seeds ran out before his pulls decided it"])

    def test_a_boss_needs_not_wait_only_when_he_is_settled_and_has_no_fault(self):
        for text, want in (("KKKLL", "no"), ("KKKLC", "undecided"), ("KKKLP", "undecided"), ("KKKLk", "undecided"),
                           ("KKKLh", "undecided"), ("KKKLH", "undecided"), ("KKKLT", "undecided"),
                           ("LLLkC", "yes"), ("LLL", "yes")):
            with self.subTest(text=text):
                self.assertEqual(brc_diag.boss_report(PARTS["karsh"], tries(text))["sets_wait"], want)

    def test_a_try_to_look_at_counts_neither_way_until_a_person_rules(self):
        self.assertIsNone(brc_diag.sets_wait(tries("KKLLl")))
        self.assertIsNone(brc_diag.sets_wait(tries("KKLLk")))
        self.assertIs(brc_diag.sets_wait(tries("KKKll")), False)  # no ruling changes it
        self.assertIs(brc_diag.sets_wait(tries("LLLkk")), True)
        self.assertIs(brc_diag.sets_wait(tries("kkLLL")), True)
        self.assertIsNone(brc_diag.sets_wait(tries("KkkLL")))
        self.assertEqual(brc_diag.next_seed(tries("KKLLl")), 6)

    def test_open_marks_give_a_range_of_kills_and_a_loss_never_becomes_one(self):
        for text, want in (("KkkLL", (1, 3, 5)), ("KKLLl", (2, 2, 5)), ("KKKLL", (3, 3, 5)), ("llllllllll", (0, 0, 5)),
                           ("KkLLLLL", (1, 2, 5)), ("", (0, 0, 0)), ("KHTCP", (1, 1, 4)), ("KDTCP", (1, 1, 3))):
            with self.subTest(text=text):
                self.assertEqual(brc_diag.kills_range(tries(text)), want)

    def test_a_ruling_decides_what_a_try_counts_as(self):
        for text, rulings, counted, wait in (
                ("KKLLk", {5: "kill"}, (3, 2), False), ("KKLLk", {5: "lost"}, (2, 3), True),
                ("KKLLk", {5: "none"}, (2, 2), None), ("KKLLl", {5: "lost"}, (2, 3), True),
                ("KKlLl", {3: "lost"}, (2, 2), None)):
            with self.subTest(text=text, rulings=rulings):
                found = ruled(text, rulings)
                self.assertEqual((brc_diag.counts(found), brc_diag.sets_wait(found)), (counted, wait))
        self.assertIsNone(brc_diag.next_seed(ruled("KKLLk", {5: "kill"})))


class ReadTest(unittest.TestCase):
    """One run's record and lines, read into a try."""

    def test_a_kill_shows_the_table_s_readings(self):
        t = read("karsh")
        self.assertEqual((t.pull, t.fault1, t.fault5, t.harness, t.look), ("kill", None, None, [], []))
        self.assertEqual(t.counted, "kill")
        shown = {k: t.shown.get(k) for k in ("result", "ms", "boss_pct", "alive", "raz", "avoidable", "counted")}
        self.assertEqual(shown, dict(result="kill", ms=90000, boss_pct=1.5, alive=4, raz=1,
                                     avoidable=dict(cleave_nontank=0), counted=dict(reheat_stacks="3,5")))
        self.assertEqual(t.shown.get("first_death"),
                         dict(ms=45000, role="t", killer="39980", blow="melee", alive=4))

    def test_each_boss_shows_its_own_avoidable_hits(self):
        for boss, want in (("beauty", dict(splash_hits=2)), ("corla", {}), ("romogg", {}),
                           ("obsidius", dict(twitchy_h=0, twitchy_d=4, veil_max_h=0, veil_max_d=2))):
            with self.subTest(boss=boss):
                self.assertEqual(read(boss).shown.get("avoidable"), want)
        self.assertEqual(read("beauty").shown.get("counted"),
                         dict(roar_fears=2, charge_t=0, charge_h=1, charge_d=2, pups_at_engage=3, pups_joined=2,
                              pup_deaths_ms="12000,18500", runty_hit=1))

    def test_her_puppies_are_no_data_where_nobody_read_them_and_in_older_lines(self):
        """They are shown and judge nothing: neither value makes the try a fault or one to look at."""
        pups = ("pups_at_engage", "pups_joined", "pup_deaths_ms", "runty_hit")
        unread = {name: "na" for name in pups}
        older = [re.sub(r" pups_at_engage=.*", "", line) for line in pull_lines("beauty", 77)]
        for case, lines in (("na", swap(pull_lines("beauty", 77), "dojo_brc_beauty", **unread)), ("older", older)):
            with self.subTest(case=case):
                t = read("beauty", lines)
                self.assertEqual({k: t.shown["counted"].get(k, 0) for k in pups}, dict.fromkeys(pups))
                self.assertEqual((t.pull, t.harness, t.look), ("kill", [], []))

    def test_the_zone_rom_ogg_s_bots_were_counted_in_is_shown_and_two_zones_are_never_compared(self):
        def told(*found):
            boss = brc_diag.boss_report(PARTS["romogg"], list(found))
            return brc_diag.text(dict(diagnosis="d", out="o", finished=True, left=[], sets_wait="no", waits_for=[],
                                      open=[], voids=[], faults_first=[], follower=None, follower_before=[],
                                      bosses=[boss]))

        now = read("romogg")
        before = read("romogg", [line.replace(" danger_yd=13", "") for line in pull_lines("romogg", 77)], seed=2)
        unread = read("romogg", [line for line in pull_lines("romogg", 77) if "dojo_brc_romogg" not in line], seed=3)
        self.assertEqual([t.shown["counted"].get("danger_yd", "-") for t in (now, before)], [13, None])
        self.assertIn("run_bots 1, stuck_bots 2, danger_yd 13", told(now))
        self.assertIn("  run_bots and stuck_bots count the bots in his danger zone, and that differs: 13 yd in seed 1, "
                      "not on the line in seed 2 (17 yd, or 16 in rounds 0 and 1). They compare only where it is the "
                      "same.\n", told(now, before))
        for found in ((now,), (before,), (now, unread)):
            with self.subTest(seeds=[t.seed for t in found]):
                self.assertNotIn("danger zone", told(*found))

    def test_a_normal_wipe_is_a_lost_pull_and_never_a_fault(self):
        for boss in FIVE:
            with self.subTest(boss=boss):
                t = read(boss, pull_lines(boss, 77, "wipe"), record())
                self.assertEqual((t.pull, t.fault1, t.fault5, t.harness, t.look), ("lost", None, None, [], []))
                self.assertEqual(brc_diag.verdict(t), "lost pull")

    def test_na_is_no_reading_and_never_0(self):
        lines = [made(CHAIN, heal_breaks="na"), made(ROMOGG, pull=1, chain_bots="na", run_bots="na", stuck_bots="na"),
                 made(UNKNOWN, pull=1, boss="romogg")]
        t = read("romogg", lines, record())
        self.assertEqual((t.shown.get("boss_pct", 0), t.shown.get("alive", 0)), (None, None))
        self.assertEqual({k: t.shown.get("counted", {}).get(k, 0) for k in ("chain_bots", "run_bots", "stuck_bots")},
                         dict(chain_bots=None, run_bots=None, stuck_bots=None))
        self.assertEqual([c["heal_breaks"] for c in t.shown.get("chains", [])], [None])

    def test_a_missing_line_or_field_is_no_reading(self):
        t = read("karsh", [line for line in pull_lines("karsh", 77) if "dojo_brc_karsh" not in line])
        self.assertEqual(t.shown.get("avoidable"), dict(cleave_nontank=None))
        t = read("karsh", [line.replace(" cleave_nontank=0", "") for line in pull_lines("karsh", 77)])
        self.assertEqual(t.shown.get("avoidable"), dict(cleave_nontank=None))

    def test_a_channel_cut_by_none_is_never_said_to_have_run_out(self):
        for logged, want in (("none", "not known: it ran out, or no hook could tell"), ("stun:853", "stun:853"),
                             ("lockout", "lockout"), ("na", None)):
            with self.subTest(logged=logged):
                lines = [made(CHAIN, cut_by=logged), *without(pull_lines("romogg", 77), "dojo_brc_chain")]
                self.assertEqual([c["cut_by"] for c in read("romogg", lines).shown.get("chains", [])], [want])

    def test_the_chain_window_s_lines_change_no_reading_and_tell_of_no_pull(self):
        """PM, 2026-12-25: nobody reads them. A line with his name in a boss field would count as one of his fight's."""
        window = ["dojo_brc_window instance=77 pull=1 ms=33500 chains=1 casting=1 camp_yd=27.13 "
                  "m=1003/d/14.40/230.50/912.25/190.00/0/1/8/0/54785/boss/250",
                  "dojo_brc_spill instance=77 pull=1 chain=1 ms=8400 total=5200 early=2100 pets=0 "
                  "by=1003/d/0/dot:47843/5200/2100"]
        self.assertEqual(brc_diag._of_his_pulls(window, "romogg"), [])
        for result, rec in (("kill", KILLED), ("wipe", record())):
            with self.subTest(result=result):
                plain = pull_lines("romogg", 77, result)
                among = [line for one in plain for line in (one, *window)]
                self.assertEqual(read("romogg", among, rec), read("romogg", plain, rec))

    def test_only_lines_with_the_run_s_instance_are_read(self):
        others = [line for i in (7, 770) for line in pull_lines("karsh", i, "wipe")]
        t = read("karsh", [*others, "dojo_brc_fight boss=karsh pull=1 result=wipe ms=1 tank_loss_pct_s=0.00",
                           *pull_lines("karsh", 77), *others])
        self.assertEqual((t.pull, t.shown.get("later_pulls")), ("kill", []))

    def test_the_boss_s_first_pull_is_the_try_and_later_ones_are_only_shown(self):
        t = read("karsh", pull_lines("karsh", 77, "wipe") + pull_lines("karsh", 77, "kill", number=2))
        self.assertEqual((t.pull, t.shown.get("later_pulls")),
                         ("lost", [dict(pull=2, result="kill", ms=90000, boss_pct=1.5, alive=4)]))

    def test_a_first_end_line_that_is_not_pull_1_s_leaves_the_try_to_a_person(self):
        """Pulls are numbered by boss, so pull 1's end line is lost, and nobody knows how it ended."""
        one = pull_lines("karsh", 77, "wipe")
        for name, lines, said in (("no line of pull 1", pull_lines("karsh", 77, number=2), "pull 2"),
                                  ("pull 1 has no end", one[:-1] + pull_lines("karsh", 77, number=2), "pull 2"),
                                  ("pull 1 ended twice", one + pull_lines("karsh", 77), "two end lines")):
            with self.subTest(name=name):
                t = read("karsh", pull_lines("corla", 77, "wipe") + lines)
                self.assertEqual((t.counted, t.open, brc_diag.rulable(t)), (None, True, NO_KILL))
                self.assertIn(said, " ".join(t.harness))
                self.assertEqual([end["result"] for end in t.shown["later_pulls"]][-1:], ["kill"])

    def test_a_pull_that_ended_with_members_alive_is_to_look_at_and_never_decided(self):
        lines = pull_lines("karsh", 77, "reset", ms=20000, alive=1)
        lines[3] = state_line("karsh", 15000, m=party(hp=0, m1="35.00/na/62.40"))  # the boss is gone by the last line
        t = read("karsh", lines, record())
        self.assertEqual((t.pull, t.fault1, t.fault5, t.harness, len(t.look)), ("lost", None, None, [], 1))
        self.assertIn("1 alive, last read at 62 yd from him", " ".join(t.look))
        self.assertEqual(brc_diag.verdict(t), "to look at")
        for line in (LOST, UNKNOWN):
            with self.subTest(line=line):
                t = read("karsh", [made(line, pull=1, boss="karsh")], record())
                self.assertEqual((t.counted, t.open, len(t.look)), (None, True, 1))

    def test_a_kill_with_nobody_left_alive_is_to_look_at(self):
        """And so is one where nobody read who was."""
        for alive, marks in ((0, 1), (1, 0), ("na", 1)):
            with self.subTest(alive=alive):
                t = read("karsh", pull_lines("karsh", 77, "kill", alive=alive))
                self.assertEqual((t.pull, len(t.look), t.counted), ("kill", marks, None if marks else "kill"))

    def test_a_gap_in_a_pull_s_state_lines_is_to_look_at(self):
        """They come every 5 s: a longer gap without a note of the guard is a world that may have stood still."""
        def ticks(*at, ms):
            lines = [state_line("karsh", t) for t in at]
            return read("karsh", [*lines, *without(pull_lines("karsh", 77, "wipe", ms=ms), "dojo_brc_state")],
                        record()).look
        self.assertEqual(ticks(0, 5000, 20000, ms=30000), [])
        self.assertIn("for 16 s", " ".join(ticks(0, 5000, 21000, ms=30000)))
        self.assertIn("for 20 s", " ".join(ticks(0, 5000, ms=25000)))
        self.assertIn("for 25 s", " ".join(ticks(ms=25000)))

    def test_the_mobs_that_fought_already_as_the_pull_began_are_named(self):
        at = dict(pull=1, boss="karsh")
        lines = [made(WALK_IN, entry=39987, spawn=1645040, **at), made(WALK_IN, **at), made(JOINED, **at),
                 made(CALLED, **at), made(CALLED, reason="fighting", **at), made(WALK_IN, boss="karsh"),
                 made(WALK_IN, instance=7, **at)]
        t = read("karsh", [*lines, *pull_lines("karsh", 77)])
        self.assertEqual(t.shown.get("walk_ins"), [dict(entry=39987, spawn=1645040), dict(entry=39978, spawn=1645010)])
        self.assertEqual(t.counted, "kill")  # it changes nothing in what the try counts as
        self.assertEqual(read("karsh").shown.get("walk_ins"), [])

    def test_a_dead_boss_the_record_does_not_count_is_to_look_at(self):
        self.assertIn("counts no boss", " ".join(read("karsh", rec=record(bossesKilled=0)).look))
        self.assertEqual(read("romogg", rec=record(result="aborted")).counted, "kill")  # the runner stopped it

    def test_a_wipe_beside_a_record_that_counts_a_kill_is_to_look_at(self):
        """He is the first boss of the run, so a kill that it counts needs an end line of his that says so."""
        def pulls(*results):
            return [line for n, result in enumerate(results, 1)
                    for line in pull_lines("karsh", 77, result, ms=20000, number=n)]
        for results, killed, counted in ((["wipe"], 1, None), (["wipe", "wipe"], 1, None), (["wipe"], 0, "lost"),
                                         (["wipe", "kill"], 1, "lost")):
            with self.subTest(results=results, killed=killed):
                t = read("karsh", pulls(*results), record(bossesKilled=killed))
                self.assertEqual((t.pull, t.counted, t.open, t.harness, len(t.look)),
                                 ("lost", counted, counted is None, [], int(counted is None)))
                self.assertEqual(brc_diag.rulable(t), NO_KILL)

    def test_a_kill_beside_a_record_that_blames_him_for_a_wipe_is_to_look_at(self):
        """Rom'ogg's run is stopped at his end line, so his record need not count him; but it blames him for nothing."""
        for result, reason, counted in (
                ("wipe", "party wiped on Rom'ogg Bonecrusher (last standing: Tank)", None),
                ("disabled", "run disabled: The party wiped \u2014 killed by Rom'ogg Bonecrusher", None),
                ("aborted", "aborted", "kill"),
                ("wipe", "party wiped to trash: Mad Prisoner (last standing: Tank)", "kill")):  # after he had died
            with self.subTest(reason=reason):
                t = read("romogg", rec=record(result=result, failReason=reason))
                self.assertEqual((t.pull, t.counted, t.open, t.harness, len(t.look)),
                                 ("kill", counted, counted is None, [], int(counted is None)))
                self.assertIn("kill", brc_diag.rulable(t))

    def test_a_mechanic_that_never_came_in_a_long_enough_pull_is_to_look_at(self):
        def karsh(ms, stacks):
            lines = [made(line, reheat_stacks=stacks) if "dojo_brc_karsh" in line else line
                     for line in pull_lines("karsh", 77, "wipe", ms=ms)]
            return read("karsh", lines, record()).look
        self.assertIn("heated", " ".join(karsh(61000, "none")))
        self.assertEqual(karsh(59000, "none"), [])  # its moment had not come
        self.assertEqual(karsh(61000, "4"), [])
        self.assertEqual(karsh(61000, "na"), [])  # no reading is no evidence
        chainless = [*(state_line("romogg", t) for t in range(0, 60000, 5000)),
                     made(ROMOGG, pull=1, chains=0, skull_begun=0), made(WIPE, boss="romogg", ms=60000)]
        self.assertEqual(len(read("romogg", chainless, record()).look), 2)

    def test_obsidius_transformations_are_read_from_a_kill_alone(self):
        for result, looks in (("kill", 1), ("wipe", 0)):
            with self.subTest(result=result):
                t = brc_diag.read_try(PARTS["obsidius"], entry("obsidius", record(bossesKilled=looks)),
                                      [made(STAGE, **{"from": "brc-obsidius"}), *pull_lines("obsidius", 77, result),
                                       made(MECH, instance=77, obsidius_34=0)], [], [])
                self.assertEqual((t.pull, len(t.look)), ("kill" if looks else "lost", looks), t)

    def test_every_finding_of_the_runner_s_code_leaves_the_try_open(self):
        """The findings are read from the code, so a new one fails here until a run below has it, and is open."""
        runs = odd_runs()
        for n, t in enumerate(runs):
            with self.subTest(run=n, verdict=brc_diag.verdict(t)):
                self.assertEqual((t.open, t.counted), (True, None))
                self.assertIn("to look at", brc_diag.verdict(t))
        texts = finding_texts()
        self.assertGreater(len(texts), 40)
        for name, text in texts:
            said = re.compile(".*".join(map(re.escape, text.split("{}"))), re.DOTALL)
            with self.subTest(field=name, text=text):
                self.assertTrue([t for t in runs for value in [getattr(t, name)]
                                 if any(map(said.fullmatch, value if isinstance(value, list) else [value or ""]))],
                                "no run of odd_runs has it")

    def test_a_later_start_without_its_stage_line_is_a_harness_fault(self):
        for stage in ([], [made(STAGE, **{"from": "brc-corla"})], [STAGE, STAGE],
                      [made(STAGE, **{"from": "brc-karhs"})], [made(STAGE, instance=7)]):
            with self.subTest(stage=stage):
                t = read("karsh", stage=stage)
                self.assertEqual((len(t.harness), t.counted, brc_diag.verdict(t)),
                                 (1, None, "harness fault, to look at"))
        self.assertEqual(read("karsh").harness, [])

    def test_a_stage_line_in_a_run_from_the_entrance_is_reported(self):
        t = read("romogg", stage=[STAGE])
        self.assertEqual((t.entrance_stage, t.counted, brc_diag.verdict(t)), (True, None, "harness fault, to look at"))
        self.assertFalse(read("romogg").entrance_stage)
        self.assertFalse(read("karsh").entrance_stage)

    def test_an_obsidius_pull_that_began_without_raz_is_a_harness_fault(self):
        for raz, ok in ((2, True), (1, False), (0, False)):
            with self.subTest(raz=raz):
                t = read("obsidius", pull_lines("obsidius", 77, raz=raz))
                self.assertEqual((t.harness == [], t.counted), (ok, "kill" if ok else None))
        self.assertEqual(read("karsh", pull_lines("karsh", 77, raz=0)).counted, "kill")

    def test_fault_1_is_named_from_the_record(self):
        for result, reason, want in (("stalled_timeout", NO_PATH, "no path"), ("stalled_timeout", DEAD_END, "no path"),
                                     ("stalled_timeout", "stalled for over 120s: (no reason)", "stall"),
                                     ("no_progress", "no boss/objective progress for 600s", "stall"),
                                     ("paused_timeout", "paused for over 120s: the healer died", "stall"),
                                     ("disabled", "run disabled: the leader is gone", "boss never fought"),
                                     ("overall_timeout", "exceeded the overall time limit (1800s)",
                                      "boss never fought")):
            with self.subTest(reason=reason):
                t = read("karsh", [], record(result=result, failReason=reason))
                self.assertEqual((t.pull, t.fault1, t.harness), (None, want, []))
                self.assertEqual(t.shown.get("dc"), dict(result=result, reason=reason, last_status="resting: Waiting."))

    def test_a_party_that_died_on_its_way_is_no_pull_and_no_fault(self):
        """The cause is what dungeon-clear blames, without the member it names: only then can two runs share one."""
        nobody = "nothing dungeon-clear names"
        for result, reason, cause in (
                ("wipe", "party wiped to trash: Mad Prisoner (last standing: Tank)", "Mad Prisoner"),
                ("wipe", "party wiped on Corla, Herald of Twilight (last standing: Healer)",
                 "Corla, Herald of Twilight"),
                ("wipe", "party wiped out of combat (last standing: Tank)", nobody),
                ("disabled", "run disabled: Tank died and no one left alive can resurrect", nobody),
                ("disabled", "run disabled: Tank died and no one left alive can resurrect \u2014 killed by trash: Mad "
                             "Prisoner", "Mad Prisoner"),
                ("disabled", "run disabled: The party wiped \u2014 killed by Rom'ogg Bonecrusher",
                 "Rom'ogg Bonecrusher")):
            with self.subTest(reason=reason):
                t = read("karsh", [], record(result=result, failReason=reason))
                self.assertEqual((t.pull, t.fault1, t.fault5, t.harness, t.look), (None, None, None, [], []))
                self.assertEqual((t.died, brc_diag.verdict(t)),
                                 (cause, f"no pull: the party died on its way ({cause}), disturbed, to look at"))

    def test_a_server_that_went_down_is_fault_5_and_never_a_harness_fault(self):
        for lines, rec in ((pull_lines("karsh", 77)[:2], None), ([], None),
                           ([], record(result="setup_failed", setupStage="starting"))):
            with self.subTest(lines=len(lines), record=rec is not None):
                part = PARTS["karsh"]
                server = [STAGE, *lines] if lines else []
                dc = ["TESTRUN tr-tp-1 running: instance 77 with 1 bosses/objectives"]
                t = brc_diag.read_try(part, entry("karsh", rec, gone=True), server, dc, [])
                self.assertEqual((t.fault5, t.fault1, t.harness), ("the server went down", None, []))
        self.assertEqual(read(rec=None, gone=True).look, [])  # and it explains why there is no record

    def test_a_crash_hides_no_script_s_error_and_a_loss_beside_both_is_a_person_s(self):
        script = (69, "Script: `spell_karsh_quicksilver_armor` Spell: `75854` AuraScript::GetTarget called in a hook")
        for errors, settled in (([], "lost"), ([script], None), ([(70, SHUT[1])], None), (None, None)):
            for more in (dict(), dict(unsaved="nobody can read it")):
                with self.subTest(errors=errors, **more):
                    t = brc_diag.read_try(PARTS["karsh"], entry("karsh", record(), gone=True, **more),
                                          [STAGE, *pull_lines("karsh", 77, "wipe")], [], errors)
                    self.assertEqual((t.pull, t.harness, brc_diag.settled(t)), ("lost", [], settled))
                    self.assertIn("the server went down", t.fault5)
                    self.assertEqual("Errors.log line 69" in t.fault5, errors == [script])

    def test_only_a_loss_with_its_record_is_settled_beside_a_crash_or_a_hang(self):
        lost, stalled = pull_lines("karsh", 77, "wipe"), record(result="stalled_timeout", failReason="no path")
        for more in (dict(unsaved="nobody can read it"), dict(gone=True), dict(gone=True, hung=True),
                     dict(gone=True, unsaved="nobody can read it"),
                     dict(gone=True, hung=True, unsaved="nobody can read it")):
            for lines, rec, read_as in ((lost, record(), "lost"), (pull_lines("karsh", 77), KILLED, None),
                                        ([], stalled, None), *[(lost, None, None)] * ("unsaved" not in more)):
                with self.subTest(more=more, read_as=read_as, lines=len(lines), record=rec is not None):
                    t = brc_diag.read_try(PARTS["karsh"], entry("karsh", rec, **more), [STAGE, *lines], [], [])
                    self.assertEqual(brc_diag.settled(t), read_as)
                    self.assertNotIn("kill", brc_diag.rulable(t))
                    self.assertEqual(t.fault5, None if "gone" not in more else "the server stopped answering"
                                     if "hung" in more else "the server went down")

    def test_beside_a_crash_a_named_mob_still_disturbs_a_loss_and_a_wrong_rest_setting_still_rules_it_out(self):
        for more in (dict(gone=True), dict(gone=True, hung=True)):
            with self.subTest(**more):
                t = read("beauty", [joined("beauty", 5400120, 39994), *pull_lines("beauty", 77, "wipe")], record(),
                         **more)
                self.assertEqual((brc_diag.settled(t), t.open, t.disturbed), ("disturbed", False, True))
                t = read("karsh", pull_lines("karsh", 77, "wipe"), record(), rest_fault="restManaPct 0, not 65", **more)
                self.assertEqual((brc_diag.settled(t), t.harness), (None, ["restManaPct 0, not 65"]))

    def test_a_script_s_error_is_fault_5_and_any_other_error_is_to_look_at(self):
        script = (69, "Script: `spell_karsh_quicksilver_armor` Spell: `75854` AuraScript::GetTarget called in a hook")
        t = read("karsh", errors=[script])
        self.assertIn("Errors.log line 69", t.fault5 or "")
        self.assertIsNone(t.counted)
        t = read("karsh", errors=[(70, SHUT[1])])
        self.assertEqual((t.fault5, len(t.look)), (None, 1))
        lost = read("karsh", stage=[], errors=[script])  # a harness fault hides no fault of the build
        self.assertEqual((len(lost.harness), brc_diag.boss_report(PARTS["karsh"], [lost])["faults"]),
                         (1, ["seed 1: fault 5: a script logged an error (Errors.log line 69)"]))
        self.assertEqual(read("karsh", errors=[(71, "Server shutdown in 1 second(s)."), (72, "")]).counted, "kill")
        self.assertEqual(len(read("karsh", errors=None).look), 1)  # the log was not kept: nothing is ruled out

    def test_runs_the_harness_lost_are_harness_faults(self):
        kill = pull_lines("karsh", 77)
        setup = record(result="setup_failed", failReason="login timed out")
        blamed = record(failReason="party wiped on Karsh Steelbender (last standing: Tank)")
        nowhere = brc_diag.read_try(PARTS["karsh"], entry("karsh", record(instance=0)), [STAGE, *kill], [], [])
        for why, t in (
                ("ended without a record", read("karsh", kill[:-1], None)),
                ("ended without a record", read("karsh", [], None)),
                ("cut off before its result", read("karsh", kill[:-1], None, cut=True)),
                ("cut off before its result", read("karsh", [], None, cut=True)),  # it may have stalled
                ("setup failed (stage spawning_bots: login timed out)",
                 read("karsh", [], dict(setup, setupStage="spawning_bots", instanceId=0))),
                # the party stood in the instance, and nobody raises for it: only the result says so
                ("setup failed (stage starting: login timed out)",
                 read("karsh", [], dict(setup, setupStage="starting"))),
                ("two instances", read("karsh", kill, record(instance=78))),
                ("no instance id", nowhere),
                ("none of its lines", read("karsh", [], record(), stage=[], mech=[])),
                ("not the seed's run: compSeed 9", read("karsh", kill, mismatch="compSeed 9")),
                ("the runner's own limit of 3600 s",
                 read("karsh", [], record(result="aborted"), manual=True)),
                ("aborted the run", read("karsh", [], record(result="aborted", failReason="leader gone"))),
                ("no stage line", read("karsh", kill, stage=[])),
                ("no end line", read("karsh", kill[:-1])),
                ("no end line", read("karsh", without(kill, "dojo_brc_state", "dojo_brc_end"), record())),
                ("no end line", read("karsh", [made(KARSH)], record())),
                ("no end line", read("corla", [UNBEAMED], record())),
                ("no end line", read("beauty", [ROAR], record())),
                ("record tells of a fight with him", read("karsh", [], blamed)),
                ("record tells of a fight with him", read("karsh", [])),  # it counts a kill
                ("an unreadable line", read("karsh", stage=[STAGE + " from=x"])),
                ("an unreadable line", read("karsh", [made(END, boss="karsh", ms="soon")])),
                ("an unreadable line", read("karsh", [*kill[:-1], made(kill[-1], alive="x")]))):
            with self.subTest(why=why):
                self.assertEqual((len(t.harness), t.fault1, t.counted, t.open), (1, None, None, True), t.harness)
                self.assertIn(why, t.harness[0])
                self.assertEqual(brc_diag.rulable(t), NO_KILL)

    def test_an_end_line_with_a_field_twice_ends_no_session(self):
        line = pull_lines("karsh", 77)[-1] + " ms=1"
        for rec in (None, KILLED):
            with self.subTest(record=rec is not None):
                try:
                    t = read("karsh", [line], rec)
                except ValueError as error:
                    self.fail(f"it is raised: {error}")
                self.assertEqual((t.open, t.harness), (True, ["an unreadable line (dojo_brc_end: a field twice)"]))

    def test_any_mark_is_open_also_where_he_was_not_fought(self):
        """An error nobody has read may be a fault of the build, whatever became of the run."""
        for name, t, rulable in (
                ("died on its way", read("karsh", [], record(failReason="party wiped to trash: Mad Prisoner"),
                                         errors=[(70, SHUT[1])]), ("disturbed",)),
                ("a harness fault", read("obsidius", pull_lines("obsidius", 77, raz=1), errors=[(70, SHUT[1])]),
                 NO_KILL)):
            with self.subTest(name=name):
                self.assertEqual((t.open, t.counted, brc_diag.rulable(t)), (True, None, rulable))
                self.assertIn(", to look at", brc_diag.verdict(t))

    def test_a_pull_without_a_record_of_its_run_is_to_look_at(self):
        """Its end line alone settles nothing, but a person can rule it what the line says."""
        for result, rulable in (("wipe", NO_KILL), ("kill", ("kill", *NO_KILL))):
            for cut in (True, False):
                with self.subTest(result=result, cut=cut):
                    t = read("karsh", pull_lines("karsh", 77, result), None, cut=cut)
                    self.assertEqual((t.harness, t.look, t.cut, t.open, brc_diag.rulable(t)),
                                     ([], ["the run has no record of its own"], False, True, rulable))
        t = read("karsh", pull_lines("karsh", 77)[:-1], None, cut=True)
        self.assertEqual((len(t.harness), t.cut, t.open), (1, True, True))

    def test_a_kill_without_a_death_s_line_had_none_only_where_it_is_settled(self):
        lines = without(pull_lines("karsh", 77), "dojo_brc_death")
        for rec, died in ((KILLED, "none"), (None, "no data")):
            with self.subTest(died=died):
                [row] = brc_diag.boss_report(PARTS["karsh"], [read(lines=lines, rec=rec)])["tries"]
                self.assertEqual(brc_diag._cells(row, "karsh")[5], died)

    def test_a_wipe_with_somebody_alive_is_to_look_at(self):
        for alive, marks in ((0, []), (2, ["a wipe with 2 alive"]), ("na", ["a wipe with no data alive"])):
            with self.subTest(alive=alive):
                t = read("karsh", pull_lines("karsh", 77, "wipe", alive=alive), record())
                self.assertEqual((t.look, t.counted), (marks, None if marks else "lost"))

    def test_a_pull_that_ended_before_the_runner_s_limit_still_counts(self):
        self.assertEqual(read("karsh", rec=record(result="aborted", bossesKilled=1), manual=True).counted, "kill")


class DisturbedTest(unittest.TestCase):
    """The design's "Disturbed tries" and "Which pull decides a try", read from one run's lines."""

    def fight(self, start, *trash, result="wipe", states=None, death=None, rec=None, **kw):
        """A fight at the start's boss, with these trash lines before the rest."""
        boss = BOSS_AT[start]
        lines = pull_lines(boss, 77, result)
        lines = swap(lines, "dojo_brc_state", trash=states) if states else lines
        lines = swap(lines, "dojo_brc_death", **death) if death else lines
        return read(boss, [*trash, *lines], rec or (KILLED if result == "kill" else record()), **kw)

    def told(self, t, boss="beauty"):
        """What the report says of a try."""
        [row] = brc_diag.boss_report(PARTS[boss], [t])["tries"]
        return "\n".join(brc_diag._notes(row))

    def test_the_table_is_the_design_s(self):
        self.assertEqual(brc_diag.NAMED, page_mobs())
        self.assertEqual((len(MOBS), brc_diag.NAMED.get("brc-obsidius")), (8, {}))

    def test_each_named_mob_in_the_first_pull_disturbs_the_tries_of_its_own_start(self):
        for start, spawn, entry in MOBS:
            for ms, reason, when in ((0, "fighting", "fought already as his pull began"),
                                     (12000, "hit", "joined his pull at 12.0 s"),
                                     (61500, "unknown", "joined his pull at 61.5 s")):
                line = joined(BOSS_AT[start], spawn, entry, ms, reason)
                with self.subTest(start=start, spawn=spawn, reason=reason):
                    lost, won = self.fight(start, line), self.fight(start, line, result="kill")
                    self.assertEqual((lost.open, lost.counted, lost.disturbed, brc_diag.verdict(lost)),
                                     (False, None, True, "disturbed"))
                    self.assertEqual((won.open, won.counted, won.disturbed, brc_diag.verdict(won)),
                                     (False, "kill", True, "kill, disturbed"))
                    for t in (lost, won):
                        self.assertIn(f"seed 1, disturbed: {entry} (spawn {spawn}) {when}",
                                      self.told(t, BOSS_AT[start]))

    def test_a_mob_that_died_or_joined_again_is_told_once_by_its_first_joining(self):
        mob = joined("beauty", 5400120, 39994)
        t = self.fight("brc-beauty", mob, made(mob, event="died", ms=30000), made(mob, ms=45000))
        self.assertEqual((t.disturbed, len(t.named), t.doubt), (True, 1, None))
        self.assertIn("39994 (spawn 5400120) joined his pull at 12.0 s", self.told(t))

    def test_the_same_mob_at_another_start_changes_nothing(self):
        for (start, spawn, entry), other in itertools.product(MOBS, FIVE.values()):
            if other != start:
                with self.subTest(start=start, spawn=spawn, other=other):
                    t = self.fight(other, joined(BOSS_AT[other], spawn, entry))
                    self.assertEqual((t.counted, t.disturbed, t.named), ("lost", False, []))

    def test_another_mob_of_a_named_kind_changes_nothing(self):
        for start, _, entry in MOBS:
            with self.subTest(start=start, entry=entry):
                t = self.fight(start, joined(BOSS_AT[start], 5400999, entry), states=f"{entry}:1")
                self.assertEqual((t.open, t.disturbed), (True, False))  # it stands in a state before it joined
                t = self.fight(start, joined(BOSS_AT[start], 5400999, entry, 0), states=f"{entry}:1")
                self.assertEqual((t.counted, t.disturbed, t.named), ("lost", False, []))

    def test_only_the_first_pull_is_read(self):
        mob = joined("beauty", 5400120, 39994)
        for name, lines, counted, disturbed in (
                ("in the second", [*pull_lines("beauty", 77, "wipe"), made(mob, pull=2),
                                   *pull_lines("beauty", 77, "wipe", number=2)], "lost", False),
                ("its line there is damaged", [*pull_lines("beauty", 77, "wipe"), made(mob, pull=2, spawn="x"),
                                               *pull_lines("beauty", 77, "wipe", number=2)], "lost", False),
                ("in the first of another boss", [made(mob, boss="karsh"), *pull_lines("beauty", 77, "wipe")], "lost",
                 False),
                ("in the first", [mob, *pull_lines("beauty", 77, "wipe"),
                                  *pull_lines("beauty", 77, "wipe", number=2)], None, True)):
            with self.subTest(name=name):
                t = read("beauty", lines, record())
                self.assertEqual((t.open, t.counted, t.disturbed), (False, counted, disturbed))
        t = read("beauty", [mob, *pull_lines("beauty", 77, number=2)])  # pull 1's end is lost
        self.assertEqual((len(t.harness), t.open, t.disturbed), (1, True, False))

    def test_trash_that_the_lines_account_for_is_a_safe_reading(self):
        a, b = joined("beauty", 1645012, 39982, 4000), joined("beauty", 1645013, 39982, 31000)
        lines = [a, b, made(a, event="died", ms=52000)]
        for at, line in enumerate(fight := pull_lines("beauty", 77, "wipe")):
            if "dojo_brc_state" in line:
                ms = int(re.search(r" ms=(\d+)", line).group(1))
                n = (4000 <= ms) + (31000 <= ms) - (52000 <= ms)
                fight[at] = made(line, trash=f"39982:{n}" if n else "none")
        t = read("beauty", [*lines, *fight], record())
        self.assertEqual((t.counted, t.look, t.doubt), ("lost", [], None))
        for lost in range(3):
            with self.subTest(lost=lost):
                t = read("beauty", [*(line for i, line in enumerate(lines) if i != lost), *fight], record())
                # a death that no line shows leaves fewer in the states than the lines say, as one that ran away does
                self.assertEqual((t.open, t.counted), (lost != 2, "lost" if lost == 2 else None))

    def test_where_the_trash_lines_can_not_all_be_read_a_loss_waits_for_a_person_and_a_win_stays_one(self):
        mob, other = joined("beauty", 5400120, 39994), joined("beauty", 1645013, 39994, 0)
        cases = {
            "its line is lost": dict(states="39994:1"),
            "its line is lost, and another of its kind is dead": dict(trash=[other, made(other, event="died")],
                                                                      states="39994:1"),
            "cut in the spawn": dict(trash=[mob.split(" reason")[0][:-3]]),
            "cut before the spawn": dict(trash=[mob.split(" spawn")[0]]),
            "no spawn to read": dict(trash=[made(mob, spawn="54x")]),
            "no pull to read": dict(trash=[made(mob, pull="x")]), "no such boss": dict(trash=[made(mob, boss="beaut")]),
            "an unknown event": dict(trash=[made(mob, event="joi")]),
            "another instance": dict(trash=[made(mob, instance=7)]),
            "cut after its name": dict(trash=["dojo_brc_trash"]), "cut in its name": dict(trash=["12:00 dojo_brc_tra"]),
            "cut before its name can tell": dict(trash=["12:00 dojo_brc_"]), "cut sooner": dict(trash=["12:00 dojo_b"]),
            "a garbled name": dict(trash=[mob.replace("dojo_brc", "dojo_xrc")]),
            "a field twice": dict(trash=[mob + " ms=1"]), "another entry": dict(trash=[made(mob, entry=3999)]),
            "a state's trash": dict(states="39994"), "a state's trash, no count": dict(states="39994:x"),
            "it killed a member": dict(death=dict(killer=39994)),
            "it hit a member": dict(death=dict(taken5="39982/melee=6220,39994/melee=5543,other=4703"))}
        for name, case in cases.items():
            trash, case = case.get("trash", []), {k: v for k, v in case.items() if k != "trash"}
            with self.subTest(name=name):
                t = self.fight("brc-beauty", *trash, **case)
                self.assertEqual((t.harness, t.look, t.open, t.counted, t.disturbed, brc_diag.rulable(t)),
                                 ([], [], True, None, False, NO_KILL))
                self.assertEqual(brc_diag.verdict(t), "to look at")
                self.assertIn("(plan tp-1), to look at: nobody can tell whether it was disturbed: ", self.told(t))
                t = self.fight("brc-beauty", *trash, result="kill", **case)
                self.assertEqual((t.harness, t.open, t.counted), ([], False, "kill"))
                self.assertIn("seed 1, nobody can tell whether it was disturbed: ", self.told(t))

    def test_once_a_line_names_the_mob_no_damage_to_the_others_changes_the_reading(self):
        """The review's I1: two such losses read as open, and a person could rule them lost pulls."""
        mob = joined("beauty", 5400120, 39994)
        cases = {
            "one of two is lost": dict(trash=[made(mob, ms=0)], states="39994:2"),
            "another of its kind is torn": dict(trash=[mob, joined("beauty", 5400121, 39994)[:-20]]),
            "a line of no kind to tell": dict(trash=["12:00 dojo_brc_tra", mob]),
            "a mob died that never joined": dict(trash=[mob, joined("beauty", 1645013, 39982, event="died")]),
            "another named kind hurt a member": dict(trash=[mob], death=dict(killer=40084)),
            "a state's trash": dict(trash=[mob], states="39994"),
            "a mob more in the states": dict(trash=[mob], states="39978:1")}
        for name, case in cases.items():
            trash, case = case["trash"], {k: v for k, v in case.items() if k != "trash"}
            with self.subTest(name=name):
                t = self.fight("brc-beauty", *trash, **case)
                self.assertEqual((t.harness, t.look, t.open, t.counted, t.disturbed, brc_diag.verdict(t)),
                                 ([], [], False, None, True, "disturbed"))
                self.assertIn("seed 1, disturbed: 39994 (spawn 5400120) ", self.told(t))
                self.assertNotIn("nobody can tell", self.told(t))
                t = self.fight("brc-beauty", *trash, result="kill", **case)
                self.assertEqual((t.open, t.counted, t.disturbed, brc_diag.verdict(t)),
                                 (False, "kill", True, "kill, disturbed"))
                self.assertNotIn("nobody can tell", self.told(t))

    def test_where_only_the_mob_s_death_line_is_left_the_try_is_disturbed(self):
        died = made(joined("beauty", 5400120, 39994), event="died")
        for result, counted, reads in (("kill", "kill", "kill, disturbed"), ("wipe", None, "disturbed")):
            with self.subTest(result=result):
                t = self.fight("brc-beauty", died, result=result)
                self.assertEqual((t.open, t.counted, t.disturbed, brc_diag.verdict(t)), (False, counted, True, reads))
                self.assertIn("seed 1, disturbed: 39994 (spawn 5400120) died in his pull at 12.0 s", self.told(t))

    def test_a_named_mob_beside_a_line_that_ends_in_a_harness_fault_is_never_a_lost_pull(self):
        for result in ("wipe", "kill"):
            with self.subTest(result=result):
                t = self.fight("brc-beauty", joined("beauty", 5400120, 39994), result=result, death=dict(at_ms="x"))
                self.assertEqual((t.harness, t.open), (["an unreadable line (dojo_brc_death: bad at_ms)"], True))
                self.assertEqual(brc_diag.rulable(t), ("disturbed",))

    def test_a_named_mob_is_told_where_his_pull_can_not_be_read_and_it_is_no_lost_pull(self):
        """The second look's R1: such a run stopped being read before its trash lines, so it could be ruled a loss."""
        def spoiled(lines, tag, **fields):  # the first line with the tag, or without fields its loss
            at = next(i for i, line in enumerate(lines) if tag in line)
            return lines[:at] + ([made(lines[at], **fields)] if fields else []) + lines[at + 1:]
        mob = joined("beauty", 5400120, 39994)
        for name, tag, fields, why in (
                ("a damaged state line", "dojo_brc_state", dict(ms="x"), "an unreadable line (dojo_brc_state: bad ms)"),
                ("a damaged end line", "dojo_brc_end", dict(alive="x"), "an unreadable line (dojo_brc_end: bad alive)"),
                ("a lost end line", "dojo_brc_end", {}, "his pull has no end line")):
            for result, rec in (("wipe", record()), ("kill", KILLED)):
                with self.subTest(name=name, result=result):
                    lines = spoiled(pull_lines("beauty", 77, result), tag, **fields)
                    t = read("beauty", [mob, *lines], rec)
                    self.assertEqual((t.harness, t.open, t.disturbed), ([why], True, False))
                    self.assertEqual(brc_diag.rulable(t), ("disturbed",))
                    self.assertIn("seed 1, a named mob: 39994 (spawn 5400120) joined his pull at 12.0 s", self.told(t))
                    # a mob in a later pull changes nothing, and neither does another start's
                    for other in (made(mob, pull=2), joined("beauty", 5400093, 39987)):
                        t = read("beauty", [other, *lines], rec)
                        self.assertEqual((t.named, brc_diag.rulable(t)), ([], NO_KILL))
        t = read("beauty", [mob, *pull_lines("beauty", 77)[:-1]], None)  # nor does a fault found sooner hide it
        self.assertEqual((len(t.harness), len(t.named), brc_diag.rulable(t)), (1, 1, ("disturbed",)))

    def test_a_server_that_went_down_in_a_pull_with_a_named_mob_leaves_a_disturbed_try(self):
        t = read("beauty", [joined("beauty", 5400120, 39994), *pull_lines("beauty", 77)[:5]], None, gone=True, mech=[])
        self.assertEqual((t.harness, t.open, t.disturbed, brc_diag.rulable(t), brc_diag.verdict(t)),
                         ([], True, True, ("disturbed",), "fault 5: the server went down, disturbed, to look at"))

    def test_a_damage_or_a_spell_with_a_named_entry_s_number_is_no_mob(self):
        t = self.fight("brc-beauty", death=dict(taken5="39982/melee=39994,39980/dot:39994=1796,other=39994"))
        self.assertEqual((t.counted, t.doubt), ("lost", None))

    def test_where_no_mob_is_named_no_trash_line_can_change_the_reading(self):
        for start in ("brc", "brc-obsidius"):
            with self.subTest(start=start):
                t = self.fight(start, "dojo_brc_tra", states="39978:2")
                self.assertEqual((t.counted, t.doubt), ("lost", None))

    def test_a_fault_and_a_reset_go_before_a_disturbed_loss(self):
        mob = joined("beauty", 5400120, 39994)
        for name, kw, reads, rulable in (
                ("a script's error", dict(errors=[(9, "Script: `x`")]), "fault 5: a script logged an error "
                 "(Errors.log line 9), disturbed, to look at", ("disturbed",)),
                ("a reset", dict(result="reset"), "disturbed, to look at", ("disturbed",))):
            with self.subTest(name=name):
                t = self.fight("brc-beauty", mob, **kw)
                self.assertEqual((t.open, t.counted, t.disturbed, brc_diag.verdict(t), brc_diag.rulable(t)),
                                 (True, None, True, reads, rulable))


class BeamTest(unittest.TestCase):
    """The leaves of Corla's beams, and the question registered for them (round 3's plan, fifth pre-data entry). The
    runner prints the answers and decides nothing from them."""
    LEAVE = dict(member=12, post=1, stacks=83, left_ms=36400, back_ms=21300, ended="back", died=0, feared=1)

    @staticmethod
    def corla(*beams, ms=90000, seed=1, mech=None, lines=None, **kw):
        """A Corla try; its mech line reads as a fight whose hand-offs worked, but for `mech`."""
        clean = dict(zealots_evolved=0, mind_controlled=0, zealot_unbeamed_s_max=15)
        return read("corla", [*(lines or pull_lines("corla", 77, ms=ms)), *(made(line, instance=77) for line in beams)],
                    mech=[made(MECH, instance=77, **(clean | (mech or {})))], seed=seed, **kw)

    @staticmethod
    def told(*found):
        """Corla's part of the report's text."""
        boss = brc_diag.boss_report(PARTS["corla"], list(found))
        report = dict(diagnosis="d", out="o", finished=True, left=[], sets_wait="no", waits_for=[], open=[], voids=[],
                      faults_first=[], follower=None, follower_before=[], bosses=[boss])
        return brc_diag.text(report)

    def last(self, *found):
        """The last line: what it says over all fights, and over those of 80 s or more with working hand-offs."""
        line = next((line for line in self.told(*found).splitlines() if line.startswith("  All fights")), "")
        over_all, _, long = line.partition(" Of these, ")
        return over_all, long

    def two(self, *lines, first=85000, second=90000, mech=None, end=True, **kw):
        """A Corla run whose first pull ended in a reset, and a second one, whose end line is lost at `end=False`."""
        clean = dict(zealots_evolved=0, mind_controlled=0, zealot_unbeamed_s_max=15)
        pulls = [*pull_lines("corla", 77, "reset", ms=first), *pull_lines("corla", 77, ms=second, number=2)]
        return read("corla", [*(pulls if end else pulls[:-1]), *(made(line, instance=77) for line in lines)],
                    mech=[made(MECH, instance=77, **(clean | (mech or {})))], **kw)

    def test_the_leaves_come_by_pull_in_the_order_they_left(self):
        t = self.two(made(BEAM, left_ms=60000), made(OVER, pull=1), BEAM, OVER)
        found = t.shown.get("beams") or {}
        over = dict(member=13, post=0, stacks=70, left_ms=51000, back_ms=-1, ended="over", died=1, feared=0)
        self.assertEqual([(f["pull"], f["result"], f["ms"], f["leaves"]) for f in found.get("fights", [])],
                         [(1, "reset", 85000, [self.LEAVE, over, dict(self.LEAVE, left_ms=60000)]),
                          (2, "kill", 90000, [over])])
        self.assertEqual(found.get("unreadable"), [])

    def test_each_pull_s_leaves_stand_under_its_own_length(self):
        t = self.two(made(BEAM, pull=2))
        t.ruling = dict(ruling="lost", reason="x", by="x")  # she left the first fight with members alive
        self.assertRegex(self.told(t), r"(?m)^  seed 1, pull 1, the fight lasted 85\.0 s\. The leaves of her beams: "
                                       r"none in this fight, though others have some\n"
                                       r"    hand-offs worked: yes .*; a post holder left at 70 or more: no\n"
                                       r"  seed 1, pull 2, the fight lasted 90\.0 s\. The leaves of her beams:\n"
                                       r"    member .*\n    12 +\| yes +\| 83 .*\n"
                                       r"    hand-offs worked: yes .*; a post holder left at 70 or more: yes$")
        over_all, long = self.last(t, self.corla(made(BEAM, stacks=57), seed=2))
        self.assertIn("3 (seeds 1 pull 1, 1 pull 2, 2)", over_all)
        self.assertTrue(long.startswith("80 s or more with working hand-offs: 3 (seeds 1 pull 1, 1 pull 2, 2); a post "
                                        "holder left at 70 or more in 1 (seed 1 pull 2). "), long)

    def test_a_long_fight_whose_leaves_are_not_known_is_never_a_no(self):
        """A no would let 50 replace 70: the last line says "not known" until every such fight is read."""
        fine, late = made(BEAM, stacks=57), made(BEAM, stacks="x")
        ended = pull_lines("corla", 77)
        for name, t, which in (
                ("a leave that can't be read", self.corla(fine, late), "seed 1"),
                ("in the second pull", self.two(fine, made(late, pull=2)), "seeds 1 pull 1, 1 pull 2"),
                ("the second pull has no end line", self.two(fine, end=False), "seed 1 pull 2"),
                ("a pull known by a leave alone", self.corla(fine, made(fine, pull=2)), "seed 1 pull 2"),
                ("no line of the first pull", self.corla(made(fine, pull=2), lines=pull_lines("corla", 77, number=2)),
                 "seed 1 pull 1"),
                ("an end line that can't be read", self.corla(fine, lines=[*ended[:-1], made(ended[-1], ms="x")]),
                 "seed 1"),
                ("two end lines of one pull", self.corla(fine, lines=[*ended, ended[-1]]), "seed 1"),
                ("an end line of a pull it doesn't tell", self.corla(fine, lines=[*ended, made(ended[-1], pull="x")]),
                 "seed 1 pull not known"),
                ("a pull between two that no line names", self.corla(fine, made(fine, pull=3)),
                 "seeds 1 pull 3, 1 pull not known"),
                ("a build without the line", self.corla(), "seed 1"),
                ("a late leave, and no reading of the hand-offs", self.corla(BEAM, mech=dict(mind_controlled="na")),
                 "seed 1"),
                ("a late leave in one of two pulls, and one evolved", self.two(BEAM, mech=dict(zealots_evolved=1)),
                 "seed 1 pull 1"),
                ("a late leave, and no stage line", self.corla(BEAM, stage=[]), "seed 1")):
            with self.subTest(name=name):
                _, long = self.last(t)
                self.assertIn(f"a post holder left at 70 or more not known in {which.count(',') + 1} ({which}). ", long)
                self.assertNotRegex(long, r"\bin 0\b|\bno\b")

    def test_a_short_fight_whose_leaves_are_not_known_leaves_the_question_alone(self):
        over_all, long = self.last(self.corla(made(BEAM, stacks="x"), ms=79000), self.corla(BEAM, seed=2))
        self.assertIn("a post holder left at 70 or more in 1 (seed 2), not known in 1 (seed 1).", over_all)
        self.assertTrue(long.startswith("80 s or more with working hand-offs: 1 (seed 2); a post holder left at 70 or "
                                        "more in 1 (seed 2). "), long)
        self.assertTrue(self.last(self.corla(BEAM, ms=79000))[1].startswith(
            "80 s or more with working hand-offs: 0. The runner"))

    def test_a_run_that_may_hide_a_fight_with_her_leaves_the_answer_not_known(self):
        lost = read("corla", [], None, mech=[], seed=2)  # no record, and no line of a pull
        told = self.told(self.corla(made(BEAM, stacks=57)), lost)
        self.assertIn("  seed 2, no line tells whether she was fought. The leaves of her beams: none that can be "
                      "read\n", told)
        self.assertRegex(told, r"with working hand-offs: 1 \(seed 1\), not known in 1 \(seed 2\); a post holder left "
                               r"at 70 or more not known in 1 \(seed 2\)\. ")
        died = read("corla", [], record(failReason="party wiped to trash: Mad Prisoner"), mech=[], seed=2)
        self.assertIn("not known in 1 (seed 2)", self.last(self.corla(BEAM), died)[1])
        died.ruling = dict(ruling="disturbed", reason="x", by="x")
        self.assertNotIn("not known", self.last(self.corla(BEAM), died)[1])
        stalled = read("corla", [], record(result="stalled_timeout", failReason=NO_PATH), seed=2)  # a fault to fix
        self.assertNotIn("seed 2, no line tells", self.told(self.corla(BEAM), stalled))

    def test_a_try_to_look_at_is_not_known_until_it_is_ruled_on(self):
        t = self.corla(BEAM, lines=pull_lines("corla", 77, "reset"))
        self.assertIn("hand-offs worked in 0, not known in 1 (seed 1); a post holder left at 70 or more not known in 1 "
                      "(seed 1)", self.last(t)[0])
        t.ruling = dict(ruling="none", reason="x", by="x")  # her leaves were read all the same
        self.assertIn("hand-offs worked in 1 (seed 1); a post holder left at 70 or more in 1 (seed 1)", self.last(t)[0])

    def test_a_ruling_takes_a_try_without_a_line_into_the_fights_or_out_of_them(self):
        late = "; a post holder left at 70 or more in 1 (seed 1)"
        for ruling, fights, long in (("lost", "1 (seed 1)", "1 (seed 1)" + late), ("none", "0", "0")):
            with self.subTest(ruling=ruling):
                t = self.corla(BEAM, stage=[])
                t.ruling = dict(ruling=ruling, reason="x", by="x")
                told = self.last(t)
                self.assertIn(f"All fights without a fault, {fights}: ", told[0])
                self.assertTrue(told[1].startswith(f"80 s or more with working hand-offs: {long}. "), told[1])

    def test_a_line_that_cannot_be_read_is_named_and_changes_nothing_in_the_try(self):
        for line, why in ((made(BEAM, stacks="EVIL"), "bad stacks"), (made(BEAM, pull="x"), "bad pull"),
                          (BEAM.replace(" feared=1", ""), "no feared"), (BEAM + " post=0", "a field twice"),
                          (made(BEAM, back_ms=-1), "ended and back_ms disagree"),
                          (made(BEAM, ended="over"), "ended and back_ms disagree")):
            with self.subTest(line=line):
                t = self.corla(BEAM, line)
                found = t.shown.get("beams") or {}
                self.assertEqual(([f["leaves"] for f in found.get("fights", [])], found.get("unreadable")),
                                 ([[self.LEAVE]], [f"line 2 of the run's: dojo_brc_beam: {why}"]))
                self.assertEqual((t.counted, t.harness, t.look), ("kill", [], []))
                self.assertIn(f"can't be read: line 2 of the run's: dojo_brc_beam: {why}", self.told(t))
                self.assertNotIn("EVIL", self.told(t))

    def test_the_hand_offs_worked_when_no_zealot_and_no_member_was_lost_to_a_beam(self):
        for mech, answer in (
                ({}, "yes (no zealot unbeamed over 15 s, none evolved, no member charmed)"),
                (dict(zealot_unbeamed_s_max=16), "no (a zealot unbeamed for 16 s)"),
                (dict(zealots_evolved=1, mind_controlled=2), "no (1 evolved, 2 charmed)"),
                (dict(mind_controlled=1), "no (1 charmed)"),
                (dict(zealot_unbeamed_s_max="na"), "no data (no reading of zealot_unbeamed_s_max)"),
                (dict(zealot_unbeamed_s_max="na", zealots_evolved=1), "no (1 evolved)")):
            with self.subTest(mech=mech):
                self.assertIn(f"hand-offs worked: {answer}; a post holder", self.told(self.corla(BEAM, mech=mech)))
        for mech in ([], [made(MECH, instance=77) + " chain_up=1"]):  # no such line, and one that can't be read
            with self.subTest(mech=len(mech)):
                t = read("corla", pull_lines("corla", 77, ms=20000), mech=mech)
                self.assertEqual((t.harness, "hand-offs worked: no data" in self.told(t)), ([], True))

    def test_a_post_holder_s_leave_at_70_or_more_is_told(self):
        for lines, answer in (([made(BEAM, stacks=70)], "yes"), ([made(BEAM, stacks=69)], "no"),
                              ([made(BEAM, post=0)], "no"), ([made(BEAM, stacks=57), made(BEAM, died=1)], "yes"),
                              ([made(BEAM, stacks=57), made(BEAM, stacks="x")], "not known"),
                              ([BEAM, made(BEAM, stacks="x")], "yes")):
            with self.subTest(lines=lines):
                self.assertIn(f"a post holder left at 70 or more: {answer}\n", self.told(self.corla(*lines)))

    def test_a_build_without_the_line_reads_not_reported(self):
        told = self.told(self.corla(), self.corla(seed=2))
        self.assertIn("seed 1, the fight lasted 90.0 s. The leaves of her beams: not reported\n", told)
        self.assertIn("a post holder left at 70 or more: not reported\n", told)
        self.assertNotRegex(told, "none in this fight|no leave")
        told = self.told(self.corla(), self.corla(BEAM, seed=2))  # this build writes it: seed 1 has none
        self.assertRegex(told, r"seed 1, the fight lasted 90\.0 s\. The leaves of her beams: none in this fight, "
                               r"though others have some\n.*a post holder left at 70 or more: no\n")

    def test_the_text_shows_each_fight_and_one_line_over_all(self):
        nothing = [self.corla(BEAM, seed=5, stage=[STAGE]), read("corla", [], record(failReason=""), seed=6)]
        for t in nothing:
            t.ruling = dict(ruling="none", reason="x", by="x")
        told = self.told(self.corla(BEAM, made(OVER, pull=1)), self.corla(made(BEAM, stacks=38), ms=79000, seed=2),
                         self.corla(made(BEAM, stacks=57), ms=80000, seed=3),
                         self.corla(BEAM, seed=4, mech=dict(zealots_evolved=1)), *nothing,
                         self.corla(BEAM, seed=7, errors=[(1, "Script: x")]))
        self.assertRegex(told, r"(?m)^  1 +\| kill .*\| - +\| kill$")  # no hits of hers are counted
        self.assertRegex(told, r"(?m)^  seed 1, the fight lasted 90\.0 s\. The leaves of her beams:\n"
                               r"    member \| held a post \| stacks \| left at \| back after +\| died \| feared\n"
                               r"    12 +\| yes +\| 83 +\| 36\.4 s +\| 21\.3 s +\| no +\| yes\n"
                               r"    13 +\| no +\| 70 +\| 51\.0 s +\| the fight ended \| yes +\| no\n"
                               r"    hand-offs worked: yes .*; a post holder left at 70 or more: yes$")
        self.assertIn("  All fights without a fault, 4 (seeds 1, 2, 3, 4): hand-offs worked in 3 (seeds 1, 2, 3); a "
                      "post holder left at 70 or more in 2 (seeds 1, 4). Of these, 80 s or more with working "
                      "hand-offs: 2 (seeds 1, 3); a post holder left at 70 or more in 1 (seed 1). The runner decides "
                      "nothing from this.\n", told)
        self.assertNotIn("seed 6, the fight", told)

    def test_hand_offs_that_failed_in_one_of_two_pulls_are_not_known_for_either(self):
        """The counts are the whole run's. Where they are clean, both fights were."""
        told = self.told(self.two(BEAM, mech=dict(zealots_evolved=2)))
        self.assertEqual(told.count("hand-offs worked: not known (2 evolved; counted over the run's 2 pulls)"), 2)
        self.assertIn("hand-offs worked in 0, not known in 2 (seeds 1 pull 1, 1 pull 2);", told)
        clean = ("hand-offs worked: yes (no zealot unbeamed over 15 s, none evolved, no member charmed; counted over "
                 "the run's 2 pulls)")
        self.assertEqual(self.told(self.two(BEAM)).count(clean), 2)

    def test_no_other_boss_s_try_has_them(self):
        t = read("karsh", [*pull_lines("karsh", 77), made(BEAM, instance=77)])
        self.assertNotIn("beams", t.shown)
        self.assertNotIn("beams", brc_diag.boss_report(PARTS["karsh"], [t]))


class VoidsTest(unittest.TestCase):
    """guard-void.json, as the machine's guard writes it and `sets.voids` reads it, against the run's own state."""
    TRY = dict(plan="tp-2", set="karsh", seed=2, state="launched")

    def read(self, data, name="guard-void.json"):
        with tempfile.TemporaryDirectory() as out:
            if data is not None:
                (Path(out) / name).write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
            try:
                found = brc_diag._paused(Path(out), dict(runs=[self.TRY], faults=[]))
            except sets.VoidsUnread as error:
                return str(error)
            return {plan: {k: v[k] for k in ("set", "seed", "state", "void")} for plan, v in found.items()}

    def test_each_try_is_named_by_its_plan_with_the_holds_reasons(self):
        self.assertEqual(self.read(None), {})
        self.assertEqual(self.read(dict(rule="r", void=[], unreadable=[])), {})
        other = dict(plan="tp-3", set=None, seed=2, state="plan started, not in state.json")
        found = self.read(dict(rule="r", unreadable=[], void=[
            dict(hold=1.5, instance="x", reason="game", at="t", tries=[self.TRY]),
            dict(hold=2.5, instance="x", tries=[self.TRY, other])]))
        self.assertEqual(found, {"tp-2": dict(set="karsh", seed=2, state="launched",
                                              void="game; no reason given"),
                                 "tp-3": dict(set=None, seed=2, state=other["state"], void="no reason given")})

    def test_a_file_that_leaves_a_try_open_is_an_error_by_name(self):
        def tries(*found):
            return dict(void=[dict(reason="game", tries=list(found))])
        for name, data in (("no JSON", "{"), ("empty", ""), ("a list", []), ("no holds", {}),
                           ("no tries", dict(void=[{}])),
                           ("a hold that is none", dict(void=[3])), ("holds that are none", dict(void=3)),
                           ("holds as an object", dict(void={})), ("holds as text", dict(void="")),
                           ("tries as an object", dict(void=[dict(reason="game", tries={})])),
                           ("tries as text", dict(void=[dict(reason="game", tries="")])),
                           ("the guard's own word", dict(tries(self.TRY), unreadable=["x"])),
                           ("no plan", tries(dict(self.TRY, plan=None, state="unknown: x"))),
                           ("an empty plan", tries(dict(self.TRY, plan=""))),
                           ("no seed at all", tries({k: v for k, v in self.TRY.items() if k != "seed"})),
                           ("a seed as text", tries(dict(self.TRY, seed="2"))),
                           ("a set as a number", tries(dict(self.TRY, set=2))), ("a try that is none", tries(3))):
            with self.subTest(name=name):
                self.assertIn("/guard-void.json: ", str(self.read(data)))

    def test_an_older_guard_s_notes_of_a_void_leave_every_try_open_too(self):
        for notes, stops in ((dict(void=[], unreadable=[]), False), (dict(void=[dict(seeds=[2])]), True), ("{", True)):
            with self.subTest(notes=notes):
                self.assertEqual("guard-notes.json" in str(self.read(notes, "guard-notes.json")), stops)


class NearTest(unittest.TestCase):
    """Karsh's third reading: every living member within 100 yd of him at some moment in the first 30 s."""

    @staticmethod
    def near(*readings):
        return brc_diag.near_early([dict(ms=ms, members=brc_diag.members(m)) for ms, m in readings])

    def test_the_members_of_a_state_line_are_read(self):
        got = brc_diag.members(STATE.split(" m=")[1])
        self.assertEqual([(m["guid"], m["role"], m["hp"], m["mana"], m["yd"]) for m in got],
                         [("1001", "t", 95.0, None, 3.46), ("1002", "h", 0.0, 12.5, 20.0),
                          ("1003", "d", 50.0, 7.0, 18.0)])
        self.assertEqual(brc_diag.members(EMPTY_STATE.split(" m=")[1]), [])

    def test_a_state_line_reads_with_and_without_the_later_fields(self):
        """PM, 2026-12-25: a target is its entry now, where older logs say "trash", and `xy` and `zealots` are fields of
        their own: a ninth part in `m` would make every line of the build unreadable to an older driver."""
        fixture = Path(__file__).resolve().parents[2] / "modules/mod-dojo/tests/fixtures/brc_diag_lines.jsonl"
        cases = [json.loads(line) for line in fixture.read_text(encoding="utf-8").splitlines()]
        lines = [c["line"] for c in cases if c["kind"] == "state"]
        self.assertEqual(len(lines), 6)
        self.assertTrue(all(" xy=" in line for line in lines))
        read = brc_diag.states(lines, "romogg", 2) + brc_diag.states(lines, "corla", 1)
        self.assertEqual([[m["on"] for m in s["members"]] for s in read],
                         [["chain", "none", "39980"], ["50284", "none"]])
        self.assertEqual([s["trash"] for s in read], [{39978: 2, 39980: 1}, {39990: 1}])
        old, = brc_diag.states([STATE], "romogg", 2)
        self.assertEqual([m["on"] for m in old["members"]], ["chain", "none", "trash"])
        drop = [{k: v for k, v in m.items() if k != "on"} for m in old["members"]]
        self.assertEqual(drop, [{k: v for k, v in m.items() if k != "on"} for m in read[0]["members"]])

    def test_all_near_at_some_moment(self):
        self.assertIs(self.near((0, party(m5="100.00/50.00/140.00")), (5000, party())), True)
        self.assertIs(self.near((0, party(yd=100.0))), True)

    def test_one_never_near(self):
        self.assertIs(self.near((0, party(m5="100.00/50.00/140.00")), (30000, party(m5="90.00/50.00/100.01"))), False)
        self.assertIs(self.near((0, party(m5="100.00/50.00/140.00")), (35000, party())), False)  # too late

    def test_a_dead_member_shows_0_health_and_is_not_asked(self):
        self.assertIs(self.near((0, party(m5="0.00/50.00/140.00"))), True)

    def test_what_was_not_read_is_no_data(self):
        self.assertIsNone(self.near())
        self.assertIsNone(self.near((0, party(m5="100.00/50.00/invalid"))))
        self.assertIsNone(self.near((0, party(size=4))))

    def test_karsh_s_tries_show_it_and_no_other_boss_s(self):
        self.assertIs(read("karsh").shown.get("near_30s"), True)
        self.assertNotIn("near_30s", read("beauty").shown)


class CooledTest(unittest.TestCase):
    """PM, 2026-12-31, with playerbots patch 0125, which lets Karsh's armour run out: when it did, for how long, and
    whom he was fighting then. It is only told: no try counts as anything else for it."""

    @staticmethod
    def karsh(ended=None, cold=None, victims=(), seed=1):
        """A kill of 90 s. `victims`: whom he attacks by the state line of each ms; the others say the tank."""
        on = dict(victims)
        lines = [f"{line} victim={on.get(int(re.search(r' ms=(\d+)', line)[1]), 1001)}"
                 if "dojo_brc_state" in line and ended else line for line in pull_lines("karsh", 77)]
        return read("karsh", [f"{line} armour_ended_ms={ended} cold_ms={cold}" if "dojo_brc_karsh" in line and ended
                              else line for line in lines], seed=seed)

    @staticmethod
    def told(*found):
        boss = brc_diag.boss_report(PARTS["karsh"], list(found))
        return [line for line in brc_diag.text(dict(
            diagnosis="d", out="o", finished=True, left=[], sets_wait="no", waits_for=[], open=[], voids=[],
            faults_first=[], follower=None, follower_before=[], bosses=[boss])).splitlines() if "armour" in line]

    def test_each_time_is_told_with_whom_he_was_fighting(self):
        t = self.karsh("28000,71000", "12600,3000", {30000: 1004, 35000: 1004, 40000: "other/24207"})
        self.assertEqual(t.shown.get("cooled"), [dict(at_ms=28000, ms=12600, on=["d", "other/24207"]),
                                                 dict(at_ms=71000, ms=3000, on=[])])
        self.assertEqual(self.told(t), ["  seed 1: his armour ran out at 28.0 s for 12.6 s (he was on d, other/24207), "
                                        "at 71.0 s for 3.0 s (no state line says whom he was on)"])
        nobody = self.karsh("28000", "5000", {30000: "none"})
        self.assertEqual(nobody.shown["cooled"], [dict(at_ms=28000, ms=5000, on=["none"])])
        stranger = self.karsh("28000", "5000", {30000: 4711})  # no member of that state line
        self.assertEqual(stranger.shown["cooled"], [dict(at_ms=28000, ms=5000, on=["4711"])])

    def test_an_armour_that_held_is_told_as_such(self):
        t = self.karsh("none", "none")
        self.assertEqual(t.shown.get("cooled"), [])
        self.assertEqual(self.told(t), ["  seed 1: his armour never ran out"])

    def test_an_older_log_says_nothing_of_it_and_reads_as_before(self):
        t = self.karsh()
        self.assertIsNone(t.shown.get("cooled", 0))
        self.assertEqual(self.told(t), [])
        self.assertEqual([t.shown[k] for k in ("avoidable", "counted")],
                         [dict(cleave_nontank=0), dict(reheat_stacks="3,5")])

    def test_fields_that_cannot_be_read_are_named_and_change_nothing_in_the_try(self):
        good = self.karsh("28000", "5000")
        for ended, cold in (("28000", "none"), ("28000,71000", "5000"), ("28000", "5000,"), ("na", "na"), ("-1", "4"),
                            ("none", "5000")):
            with self.subTest(ended=ended, cold=cold):
                t = self.karsh(ended, cold)
                self.assertEqual(t.shown.get("cooled"), "unreadable")
                self.assertEqual(self.told(t), ["  seed 1: when his armour ran out can't be read"])
                self.assertEqual((t.pull, t.harness, t.look, brc_diag.verdict(t)),
                                 (good.pull, good.harness, good.look, brc_diag.verdict(good)))

    def test_only_karsh_s_tries_have_it(self):
        self.assertNotIn("cooled", read("beauty").shown)


class FollowTest(unittest.TestCase):
    """The design's section 6: three checks, read from the one run."""

    def follow(self, *walk, dc=None, server=(), errors=(), stage=(STAGE,), shut=None, path="true",
               rec=record(result="aborted"), **fields):
        if dc is None:
            dc = [f"2026-12-24 12:00:05 {OPENED}", "2026-12-24 12:30:00 TESTPLAN tp-1 launched tr-tp-1 brc-karsh (1/1)",
                  "2026-12-24 12:30:09 TESTRUN tr-tp-1 running: instance 77 with 1 bosses/objectives",
                  f"2026-12-24 12:30:10 {REBUILT.replace('true', path)}",
                  "2026-12-24 12:40:00 TESTRUN END tr-tp-1 result=aborted"]
        found = brc_diag.read_follow(entry("follow", rec, **{"follow": "done", **fields}),
                                     [*([shut] if shut else []), *stage, *walk, *server], dc, errors,
                                     "2026-12-24 12:00:00")
        return found["verdict"], {name: check["ok"] for name, check in found["checks"].items()}

    def test_it_passes_when_the_follower_walked_the_path_was_whole_and_the_landing_was_opened(self):
        self.assertEqual(self.follow(WALKING, PASS), ("passed", dict(walked=True, path=True, opened=True)))

    def test_a_teleport_a_late_or_a_dead_follower_does_not_pass(self):
        for line in (TELEPORTED, LATE, DIED):
            with self.subTest(line=line):
                self.assertEqual(self.follow(WALKING, line), ("not passed", dict(walked=False, path=True, opened=True)))

    def test_a_pass_whose_own_numbers_disagree_is_no_data(self):
        for line in (made(PASS, yd="10.01"), made(PASS, past=0), made(PASS, moved="15.01"), made(PASS, ms=60001),
                     made(PASS, yd="invalid")):
            with self.subTest(line=line):
                self.assertEqual(self.follow(WALKING, line), ("no data", dict(walked=None, path=True, opened=True)))
        self.assertEqual(self.follow(WALKING, made(PASS, ms=6500, moved="30.00"))[0], "passed")  # over 2.5 s

    def test_no_result_is_no_data(self):
        self.assertEqual(self.follow(WALKING)[0], "no data")
        self.assertEqual(self.follow(follow="failed tank_not_past")[0], "no data")
        self.assertEqual(self.follow(made(WALKING, instance=7), made(PASS, instance=7))[0], "no data")

    def test_only_the_run_s_first_path_to_karsh_counts(self):
        before = f"2026-12-24 12:00:06 {REBUILT}"
        launched = "2026-12-24 12:30:00 TESTPLAN tp-1 launched tr-tp-1 brc-karsh (1/1)"
        whole, cut = f"2026-12-24 12:30:20 {REBUILT}", f"2026-12-24 12:30:10 {REBUILT.replace('true', 'false')}"
        opened, other = f"2026-12-24 12:00:05 {OPENED}", f"2026-12-24 12:30:05 {REBUILT.replace('Karsh', 'Kash')}"
        running = "2026-12-24 12:30:09 TESTRUN tr-tp-1 running: instance 77 with 1 bosses/objectives"
        end = "2026-12-24 12:40:00 TESTRUN END tr-tp-1 result=aborted"
        for lines, want in (([cut, whole], ("not passed", False)), ([whole, cut], ("passed", True)),
                            ([other], ("no data", None)), ([end, whole], ("no data", None))):
            with self.subTest(lines=lines):
                verdict, checks = self.follow(PASS, dc=[opened, before, launched, running, *lines])
                self.assertEqual((verdict, checks["path"]), want)

    def test_the_opened_line_is_read_from_the_log_since_the_world_s_start(self):
        rest = ["2026-12-24 12:30:00 TESTPLAN tp-1 launched tr-tp-1 brc-karsh (1/1)", f"2026-12-24 12:30:10 {REBUILT}"]
        for stamp, want in (("2026-12-24 12:00:00", True), ("2026-12-24 11:59:59", None)):  # another world's
            with self.subTest(stamp=stamp):
                self.assertIs(self.follow(PASS, dc=[f"{stamp} {OPENED}", *rest])[1]["opened"], want)

    def test_a_landing_that_stayed_shut_does_not_pass_whatever_was_opened_before(self):
        for line in SHUT:
            with self.subTest(line=line):
                self.assertEqual(self.follow(PASS, shut=line),
                                 ("not passed", dict(walked=True, path=True, opened=False)))
        self.assertEqual(self.follow(PASS, server=[SHUT[3]])[0], "passed")  # after the run: a later instance's

    def test_the_spot_it_was_tried_at_is_shown(self):
        for at, registered in ((SPOT, True), (OTHER_SPOT, False)):
            with self.subTest(at=at):
                found = brc_diag.read_follow(entry("follow", record(), follow="done"), [STAGE, PASS], [], [],
                                             "2026-12-24 12:00:00", list(at))
                self.assertEqual((found.get("spot"), found.get("registered")), (list(at), registered))

    def test_a_no_does_not_pass_whatever_else_is_wrong_with_the_run(self):
        """No data may run once more, and a second run could pass: so a no is never hidden behind it."""
        wrong = dict(no_stage_line=dict(stage=()), no_record=dict(rec=None), a_crash=dict(gone=True),
                     cut_off=dict(rec=None, cut=True), two_instances=dict(rec=record(instance=78)),
                     another_run=dict(mismatch="compSeed 9"), a_script_s_error=dict(errors=[(1, "Script: x")]),
                     setup_failed=dict(rec=record(result="setup_failed")),
                     a_garbled_line=dict(server=[made(WALKING, ms="x")]))
        for name, fields in wrong.items():
            for lines, no, answer in (([WALKING, PASS], {}, None), ([WALKING, TELEPORTED], {}, "walked"),
                                      ([WALKING, LATE], {}, "walked"), ([WALKING, DIED], {}, "walked"),
                                      ([WALKING, PASS], dict(path="false"), "path"),
                                      ([WALKING, PASS], dict(shut=SHUT[0]), "opened")):
                with self.subTest(wrong=name, no=answer, lines=lines):
                    verdict, checks = self.follow(*lines, **fields, **no)
                    self.assertEqual((verdict, [check for check, ok in checks.items() if ok is False]),
                                     ("not passed", [answer]) if answer else ("no data", []))

    def test_a_line_glued_to_another_tells_of_his_pull(self):
        for boss, line in (("corla", "dojo_brc_end instance=77 pull=1 boss=corla result=wipe ms=40000"),
                           ("corla", "dojo_brc_beam instance=77 pull=1 member=12 post=1"),
                           ("romogg", "dojo_brc_skull_hit instance=77 pull=1 cast=1")):
            for other in ("x hp=9", "dojo_brc_flat spell=76478 amount="):
                with self.subTest(line=line, other=other):
                    self.assertEqual(brc_diag._of_his_pulls([other + line, "dojo_brc_end boss=karsh"], boss),
                                     [other + line])

    def test_an_end_line_glued_to_another_leaves_corla_s_pull_without_a_result(self):
        for number, pull in (("pull=2 ", 2), ("", None)):
            with self.subTest(pull=pull):
                line = f"x hp=9dojo_brc_end instance=77 {number}boss=corla result=wipe ms=40000"
                self.assertEqual([(f["pull"], f["result"], f["ms"]) for f in brc_diag.beams([line])["fights"]],
                                 [(1, None, None), (pull, None, None)])

    def test_a_result_that_is_none_is_a_no_also_in_a_line_that_cannot_be_read(self):
        for line in (made(TELEPORTED, ms="x"), LATE + " ms=1", DIED.replace(" past=0", "")):
            with self.subTest(line=line):
                self.assertEqual(self.follow(WALKING, line), ("not passed", dict(walked=False, path=True, opened=True)))
        self.assertEqual(self.follow(WALKING, PASS, "x hp=9" + TELEPORTED),
                         ("not passed", dict(walked=False, path=True, opened=True)))
        self.assertEqual(self.follow(WALKING, made(PASS, ms="x"))[1]["walked"], None)
        found = brc_diag.read_follow(entry("follow", record(), follow="done"), [STAGE, PASS, TELEPORTED], [], [], "")
        self.assertRegex(found["checks"]["walked"]["detail"], "^teleported at 5.0 s")


class Clock:
    """Older than the files the tests write, so each world's logs read as written since it began."""

    def __init__(self):
        self.now, self.on_sleep = 1_700_000_000.0, lambda: None

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, seconds):
        self.now += seconds
        self.on_sleep()

    def localtime(self, at):
        return time.localtime(at)

    def strftime(self, form, at=None):
        return time.strftime(form, at or time.localtime(self.now))


class FakeRealm:
    """dungeon-clear and the dojo's observer over RA. `plays[(token, seed)]` says what a plan does, a kill by default:
    a pull's result, or stall, trash (dead on the way), crash, setup, hang, nostage, stage (an entrance run that shows
    one), noraz, abort (dungeon-clear ends it before a pull), norecord (its stop leaves no record), noend (a wipe whose
    end line is lost), badend (one whose end line can't be read), badstate (one with a state line that can't), script
    (an error in Errors.log), starting (a setup that fails in the instance), setupgone (setup, and the world goes down
    with it), setupcrash (the world goes down in a setup
    that failed), diestop (it goes down at the runner's stop), early (it goes down before the plan launches), unread (it
    goes down as the plan starts, so nobody reads its name), fall (a kill, and the world goes down with its record),
    never (the plan starts and launches nothing). `refuse[(token, seed)]` plans end
    with no launch, and `lost[text]` commands that start so get no answer. A plan's END line comes a poll late."""

    def __init__(self, test):
        self.test, self.plays, self.refuse, self.lost = test, {}, {}, {}
        self.sent, self.plans, self.instance, self.worlds = [], {}, 0, 0
        self.overlaps = []  # plans started before the last one's END line
        self.follow, self.follow_failure, self.follow_reply, self.stop_reply = "idle", "none", "started", "stopped"
        self.follow_waits = False  # the tank never comes past the landing
        self.follow_line = PASS  # how the follower's walk ends
        self.pinned = False  # the check ends with its party
        self.rested = {}  # a plan's record fields when its run rested otherwise than registered
        self.patrols = {}  # (token, seed): a named mob joins his first pull, "joins", its line is "torn", or "both"

    def boot(self):
        self.worlds += 1
        self.instance, self.follow, self.follow_failure = 0, "idle", "none"
        for plan in self.plans.values():
            plan["over"], plan["ending"] = True, False

    def dc(self, text):
        self.test.log("DungeonClear.log", self.test.clock.strftime("%Y-%m-%d %H:%M:%S ") + text)

    def command(self, text):
        self.sent.append(text)
        reply = self.answer(text)
        for lost in [start for start, n in self.lost.items() if n and text.startswith(start)]:
            self.lost[lost] -= 1
            raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
        return reply

    def answer(self, text):
        if text.startswith(".dc test plan start "):
            self.overlaps += [plan for plan, p in self.plans.items() if p["ending"]]
            token = text.split()[4]
            fields = dict(word.split("=") for word in text.split()[5:])
            seed, plan = int(fields["seed"]), f"tp-{len(self.plans) + 1}"
            self.plans[plan] = p = dict(token=token, seed=seed, polls=0, over=False, instance=None, ending=False,
                                        play=self.plays.get((token, seed), "kill"))
            if self.refuse.get((token, seed), 0):
                self.refuse[(token, seed)] -= 1
                p["over"] = p["refused"] = True
                self.dc(f"TESTPLAN END {plan} result=aborted runs=0/1 ok=0 fail=0 duration=0s")
            elif p["play"] in ("early", "unread"):
                p["over"], self.test.running = True, False
                if p["play"] == "unread":
                    raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
            elif p["play"] != "never":
                self.launch(plan, p)
            return f"Test plan started: {plan} {token} total=1 concurrent=1 gear=ilvl245 seedBase={seed}"
        if text.startswith(".dc test plan stop "):
            plan = text.split()[-1]
            if self.plans[plan]["play"] == "diestop":
                self.test.running = False
                raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
            if not self.plans[plan]["over"]:
                self.end(plan, result="aborted", failReason="aborted")
            return f"stopping {plan}"
        if text.startswith("dojo brcfollow start "):
            if self.follow == "waiting":
                return "dojo brcfollow: busy"
            self.follow, self.follow_failure = "waiting" if self.follow_reply == "started" else "idle", "none"
            return f"dojo brcfollow: {self.follow_reply}"
        if text == "dojo brcfollow status":
            return f"dojo brcfollow: state={self.follow} failure={self.follow_failure}"
        if text == "dojo brcfollow stop" and self.stop_reply == "dies":
            self.test.running = False
            raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
        if text == "dojo brcfollow stop" and self.stop_reply == "stopped":
            if self.follow == "waiting":
                self.follow, self.follow_failure = "failed", "stopped"
            return "dojo brcfollow: stopped"
        return "There is no such command"

    def launch(self, plan, p):
        self.dc(f"TESTPLAN {plan} launched tr-{plan} {p['token']} (1/1)")
        if p["play"] in ("setup", "setupgone"):
            self.end(plan, result="setup_failed", failReason="login timed out", instanceId=0,
                     setupStage="spawning_bots")
            self.test.running = p["play"] == "setup"
            return
        self.instance += 1
        p["instance"] = i = self.instance
        if i == 1:
            self.dc(OPENED)
        self.dc(f"TESTRUN tr-{plan} running: instance {i} with 1 bosses/objectives")
        if (p["token"] != "brc" and p["play"] != "nostage") or p["play"] == "stage":
            self.test.log("Server.log", made(STAGE, instance=i, **{"from": "brc-karsh" if p["token"] == "brc"
                                                                   else p["token"]}))
        if p["token"] == "brc-karsh":
            self.dc(REBUILT)
        if p["play"] in ("starting", "setupcrash"):
            self.end(plan, result="setup_failed", failReason="a bot died", setupStage="starting")
            self.test.running = p["play"] == "starting"

    def tick(self):
        for plan, p in self.plans.items():
            if p["ending"] and self.test.running:
                p["ending"] = False
                self.dc(f"TESTPLAN END {plan} result=completed runs=1/1 ok=1 fail=0 duration=60s")
            if p["over"] or p["play"] in ("hang", "never"):
                continue
            p["polls"] += 1
            i, play = p["instance"], p["play"]
            if self.follow == "waiting" and not self.follow_waits:  # the follower check runs in this plan
                if p["polls"] < 3:
                    continue
                self.test.log("Server.log", made(WALKING, instance=i), made(self.follow_line, instance=i))
                self.follow, p["held"] = "done", True
                continue
            if p["polls"] < 2 or p.get("held"):
                continue
            if play == "crash":
                p["over"], self.test.running = True, False
                continue
            if play == "stall":
                self.end(plan, result="stalled_timeout", failReason=NO_PATH)
            elif play == "abort":
                self.end(plan, result="aborted", failReason="the leader is gone")
            elif play == "trash":
                self.end(plan, result="wipe", failReason="party wiped to trash: Mad Prisoner")
            elif p["polls"] == 2:
                boss = next(boss for boss, token in FIVE.items() if token == p["token"])
                if play == "script":
                    self.test.log("Errors.log", "Script: `boss_x` Spell: `1` AuraScript::GetTarget called in a hook")
                result = (play if play in ("wipe", "reset") else
                          "wipe" if play in ("noend", "badend", "badstate", "wipefall") else "kill")
                lines = pull_lines(boss, i, result, **({"raz": 1} if play == "noraz" else {}))
                if play in ("noend", "badend"):
                    lines[-1:] = [made(lines[-1], alive="x")] if play == "badend" else []
                if play == "badstate":
                    lines[1] = made(lines[1], ms="x")
                if seen := self.patrols.get((p["token"], p["seed"])):
                    spawn, entry = next(iter(page_mobs()[p["token"]].items()))
                    line = joined(boss, spawn, entry, instance=i)
                    lines[1:1] = dict(joins=[line], torn=[line[:-20]], both=[line, line[:-20]])[seen]
                self.test.log("Server.log", *lines)
                p["killed"] = result == "kill"
                if p["token"] != "brc":  # a run from the entrance goes on to the next boss until it is stopped
                    self.end(plan, result="success" if p["killed"] else "wipe")
                    self.test.running = play not in ("fall", "wipefall")

    def end(self, plan, **fields):
        p = self.plans[plan]
        p["over"] = True
        if p["instance"]:
            self.test.log("Server.log", made(MECH, instance=p["instance"]))
        found = record(plan, **{"instance": p["instance"], "seed": p["seed"], "failReason": "",
                                "bossesKilled": int(p.get("killed", False)),
                                "settings": dict(restManaPct=65, restHealthPct=0, smartRest=False),
                                "watchdog": dict(pauseGraceS=60), **fields, **self.rested.get(plan, {})})
        with (self.test.runtime / "dc_testruns.jsonl").open("a", encoding="utf-8") as f:
            f.write((json.dumps(found) + "\n") * (p["play"] != "norecord"))
        self.dc(f"TESTRUN END tr-{plan} result={fields['result']}")
        p["ending"] = True
        if self.follow == "waiting" and self.pinned:
            self.follow, self.follow_failure = "failed", "party_gone"


class Killed(BaseException):
    """A hard kill of the runner: nothing after it is the runner's own doing."""


class SessionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name)
        for name in ("build", "data/sql", "data/runs", "logs", "runtime", "configs/modules"):
            (root / name).mkdir(parents=True)
        self.runtime, self.logs = root / "runtime", root / "logs"
        (root / "configs/modules/mod_leeroy.conf").write_text("Leeroy.Enable = 0\n", encoding="utf-8")
        (root / "configs/modules/mod_dungeon_clear.conf").write_text("DungeonClear.TestRun.PauseGraceS = 60\n",
                                                                     encoding="utf-8")
        (root / "configs/modules/playerbots.conf").write_text("Playerbots.Enabled = 1\n", encoding="utf-8")
        (root / "configs/worldserver.conf").write_text("MaxPlayerLevel = 90\n", encoding="utf-8")
        for slug in sets.BRC.slugs:
            (root / "data/sql" / f"{slug}.sql").write_text(
                "INSERT INTO `creature` (`guid`, `id1`) VALUES (1, 39665);\n", encoding="utf-8")
        self.layout = SimpleNamespace(rules_overlay="dungeon-gate", configs=root / "configs", data=root / "data",
                                      logs=self.logs, runtime=self.runtime, roots=dict(build=str(root / "build")),
                                      run_dir=root / "run", server=SimpleNamespace(root_cnf="x"), schemas={})
        self.running, self.starts, self.source = False, 0, dict(source="abc")
        self.rows = dict(creature="1", spell_dbc="2")  # each table's checksum
        self.shut = None  # dungeon-clear's line for a landing it did not open
        self.stuck = False  # the world does not stop
        self.owner, self.asked = [], 0  # the live realm's answers, in order: None (offline) once they run out
        self.pool = {c: 3 for c in sets.CLASSES}
        self.wear = {}  # a plan's (average, lowest member); else what real groups wear
        self.clock, self.realm = Clock(), FakeRealm(self)
        self.clock.on_sleep = self.realm.tick
        for target, name, stub in (
                (sets.world, "running", lambda _: self.running), (sets.world, "preflight", lambda _: {"ok": True}),
                (sets.world, "start", self.start), (sets.world, "stop", self.stop), (sets.world, "ra", self.ra),
                (sets.mysql, "verify_identity", lambda *_: None), (sets.mysql, "Client", lambda *_: None),
                (sets.basis, "read", lambda _: (dict(self.source, rows_sha256=sets.basis.digest(self.rows)),
                                                dict(self.rows))),
                (sets.basis, "rows", lambda _: dict(self.rows)),
                (sets.offline, "retain_runtime_logs", self.keep_logs),
                (sets.presence, "owner_offline", self.owner_offline),
                (sets.provision, "ensure_accounts", lambda *_, **__: {}), (sets, "pool_counts", lambda _: self.pool),
                (sets, "refuse_unloaded", lambda *_: None), (gear, "worn", self.worn)):
            patch.object(target, name, side_effect=stub).start()
        patch.object(sets, "time", self.clock).start()
        patch.object(brc_diag, "time", self.clock).start()
        self.addCleanup(patch.stopall)

    def log(self, name, *lines):
        with (self.logs / name).open("a", encoding="utf-8") as f:
            f.writelines(line + "\n" for line in lines)

    def start(self, layout, log=print):
        self.running, self.starts = True, self.starts + 1
        self.realm.boot()
        for name in ("Server.log", "Errors.log"):  # DungeonClear.log is appended across worlds
            (self.logs / name).write_text("", encoding="utf-8")
        self.log("Server.log", "WORLD: World Initialized In 0 Minutes 41 Seconds", *filter(None, [self.shut]))
        self.log("Errors.log", "Script named 'boss_corborus' is not assigned in the database.")

    def stop(self, layout, log=print):
        if self.stuck:
            raise RuntimeError("the world does not stop")
        if self.running:
            self.log("Errors.log", "Server shutdown in 1 second(s).")
        self.running = False

    def worn(self, layout, record, cap):
        found = self.wear.get(record["planId"], (238.0, 236.0))
        if callable(found):
            found = found()
        average, lowest = found
        return dict(average=average, lowest=lowest, looted=0, above=0, members=[])

    def owner_offline(self, layout, log=print, label=None):
        self.asked += 1
        return self.owner.pop(0) if self.owner else None

    def keep_logs(self, layout, out, started_at):
        for name in ("Server.log", "DungeonClear.log"):
            (Path(out) / name).write_bytes((self.logs / name).read_bytes())
        return {"Server.log": "sha", "DungeonClear.log": "sha"}

    @contextlib.contextmanager
    def ra(self, layout):
        if not self.running:
            raise ConnectionRefusedError(10061, "No connection could be made")
        yield self.realm

    def diag(self, **kw):
        report = brc_diag.run(self.layout, log=lambda _: None, **kw)
        self.assertIn("out", report)
        return report

    def pause(self, *plans, reason="game", broken=None):
        """The machine's guard: as each plan is first polled it notes the open try, then pauses the world. It finds the
        try in state.json, by the keys the sets' state has."""
        left = list(plans)

        def poll():
            for plan in [name for name in left if (p := self.realm.plans.get(name)) and (p["polls"] == 1
                                                                                        or p.get("refused"))]:
                left.remove(plan)
                [out] = [p for p in (self.root / "data/runs").iterdir() if (p / "state.json").is_file()]
                state = json.loads((out / "state.json").read_text(encoding="utf-8"))
                runs = [run for run in [*state["runs"], state["inflight"]] if run and (
                    run.get("pending") or run is state["inflight"])]
                found = [dict({k: run.get(k) for k in ("plan", "set", "seed")}, state="open") for run in runs]
                path = out / "guard-void.json"
                held = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else (
                    dict(rule="r", void=[], unreadable=[]))
                held["void"].append(dict(hold=1.0, instance="x", reason=reason, at="12:00:05", tries=found))
                path.write_text(broken or json.dumps(held), encoding="utf-8")
            self.realm.tick()
        self.clock.on_sleep = poll

    def write(self, report, name, data):
        (Path(report["out"]) / name).write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def rule(self, report, boss, **rulings):
        """A person's rulings on a boss's tries, by seed: s1="lost"."""
        plans = {t["seed"]: t.get("plan") for t in self.boss(report, boss)["tries"]}
        self.write(report, "rulings.json", [dict(plan=plans[int(s[1:])], seed=int(s[1:]), ruling=ruling, reason="read",
                                                 by="PM") for s, ruling in rulings.items()])

    def ran(self):
        """Each plan started, as (token, seed)."""
        return [(text.split()[4], int(text.rsplit("seed=", 1)[1])) for text in self.realm.sent
                if text.startswith(".dc test plan start ")]

    @staticmethod
    def boss(report, name):
        return next((boss for boss in report.get("bosses", []) if boss["boss"] == name),
                    dict(kills=None, tries=[], stopped=None, sets_wait=None, harness_faults=None, faults=None))

    def verdicts(self, report, name):
        return [t["verdict"] for t in self.boss(report, name)["tries"]]

    def test_a_running_world_is_refused_and_said_to_be_one_with_settings_of_its_own(self):
        self.running = True
        for refusal in running_worlds(self.layout):
            with self.subTest(refusal), self.assertRaisesRegex(sets.world.WorldError, refusal):
                self.diag()
        self.assertEqual((self.starts, self.realm.sent), (0, []))

    # The order, the commands, and where a run ends

    def test_the_session_runs_its_parts_in_order_each_seed_as_its_own_plan(self):
        report = self.diag()
        five = range(1, 6)
        self.assertEqual(self.ran(), [("brc", s) for s in five] + [("brc-karsh", 1)]
                         + [(f"brc-{b}", s) for b in ("corla", "karsh", "beauty", "obsidius") for s in five])
        self.assertEqual(self.realm.sent[0],
                         ".dc test plan start brc total=1 concurrent=1 level=82 ilvl=245 quality=epic seed=1")
        self.assertEqual((self.starts, report["finished"], report["left"], report["sets_wait"]), (1, True, [], "no"))
        self.assertEqual((report.get("open"), self.realm.overlaps), ([], []))  # each plan's END before the next start
        self.assertEqual(self.boss(report, "karsh")["kills"], 5)  # the follower's run is outside the tries
        self.assertEqual(report["follower"]["verdict"], "passed")

    def test_only_rom_ogg_s_runs_and_the_follower_s_are_ended_by_the_runner(self):
        self.diag()
        stops = [text.split()[-1] for text in self.realm.sent if text.startswith(".dc test plan stop ")]
        self.assertEqual(stops, [f"tp-{n}" for n in range(1, 7)])
        self.assertEqual([self.realm.plans[plan]["token"] for plan in stops], ["brc"] * 5 + ["brc-karsh"])

    def test_rom_ogg_s_run_ends_at_his_first_end_line_and_no_other_boss_s(self):
        lines = pull_lines("corla", 1)
        self.realm.plays[("brc", 1)] = "hang"
        polls = []

        def poll():
            self.realm.tick()
            polls.append(1)
            if len(polls) == 2:
                self.log("Server.log", *lines, *pull_lines("romogg", 9))  # another boss, and another instance
            if len(polls) == 4:
                self.assertFalse([t for t in self.realm.sent if " stop " in t])
                self.log("Server.log", *pull_lines("romogg", 1, "wipe"))
        self.clock.on_sleep = poll
        report = self.diag(only=("romogg",))
        self.assertEqual(self.verdicts(report, "romogg")[:1], ["lost pull"])
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertIs(state["runs"][0]["manual"], False)  # that stop is no cut at the time limit

    def test_the_follower_check_is_started_once_and_asked_until_it_is_over(self):
        report = self.diag(only=("follow",))
        self.assertEqual([text for text in self.realm.sent if "brcfollow" in text],
                         ["dojo brcfollow start 493.33 821.60 116.45 450.00", *["dojo brcfollow status"] * 2])
        self.assertEqual(self.ran(), [("brc-karsh", 1)])
        self.assertRegex(brc_diag.text(report), r"set down at 493\.33 821\.60 116\.45 once the tank is past x 450\.00, "
                                                "the registered spot")

    def test_another_spot_is_said_to_be_not_the_registered_one(self):
        report = self.diag(only=("follow",), follow=OTHER_SPOT)
        self.assertIn("dojo brcfollow start 470.00 830.00 126.50 466.00", self.realm.sent)
        self.assertIn("NOT the registered spot", brc_diag.text(report))
        with self.assertRaisesRegex(LayoutError, "another spot"):
            self.diag(resume=Path(report["out"]), follow=SPOT)
        self.assertEqual(self.diag(resume=Path(report["out"]), only=("corla",))["follower"]["spot"], list(OTHER_SPOT))

    def test_a_follower_check_that_does_not_start_is_no_data(self):
        self.realm.follow_reply = "busy"
        report = self.diag(only=("follow",))
        self.assertEqual((report["follower"] or {}).get("verdict"), "no data")
        self.assertIn("busy", json.dumps(report["follower"]))

    def test_a_follower_check_still_waiting_is_stopped_before_the_next_try(self):
        """The dojo could set the next party's follower down. A new world only where the stop does not work."""
        self.realm.follow_waits = True
        for name, fields, plays, worlds, asked, why in (
                ("stopped", {}, "trash", 1, ["start", "status", "stop"], "waiting"),
                ("no answer", dict(lost={"dojo brcfollow stop": 1}), "trash", 2, ["start", "status", "stop"],
                 "waiting"),
                ("refused", dict(stop_reply="?"), "trash", 2, ["start", "status", "stop"], "waiting"),
                ("its party gone", dict(pinned=True), "trash", 1, ["start", "status", "stop"], "party_gone"),
                ("never begun", {}, "setup", 1, [], "none of them a result")):
            with self.subTest(name=name):
                self.starts, self.realm.plays = 0, {("brc-karsh", 1): plays}
                self.realm.sent.clear()
                with patch.multiple(self.realm, **(dict(lost={}, stop_reply="stopped", pinned=False) | fields)):
                    report = self.diag(only=("follow", "corla"))
                self.assertEqual([t.split()[2] for t in self.realm.sent if "brcfollow" in t], asked)
                self.assertEqual((self.starts, (report["follower"] or {}).get("verdict")), (worlds, "no data"))
                self.assertIn(why, report["follower"]["checks"]["walked"]["detail"])
                self.assertEqual(self.boss(report, "corla")["kills"], 5)

    def test_one_console_call_of_the_follower_check_may_fail(self):
        for name, lost, ends in (("a status", {"dojo brcfollow status": 1}, None),
                                 ("the start's answer", {"dojo brcfollow start": 1}, None),
                                 ("two in a row", {"dojo brcfollow status": 2}, "10054")):
            with self.subTest(name=name):
                self.realm.lost = lost
                report = self.diag(only=("follow",))
                self.assertEqual((report["follower"] or {}).get("verdict"), "no data" if ends else "passed")
                self.assertIn(ends, report.get("error", "")) if ends else self.assertNotIn("error", report)

    def no_data(self):
        """A diagnosis whose one follower check read "no data": the party died on its way."""
        self.realm.follow_waits, self.realm.plays = True, {("brc-karsh", 1): "trash"}
        report = self.diag(only=("follow",))
        self.assertEqual(report["follower"]["verdict"], "no data")
        self.realm.follow_waits, self.realm.plays = False, {}
        return report

    def test_a_check_that_read_no_data_runs_once_more_by_command_alone(self):
        report = self.no_data()
        out = Path(report["out"])
        self.assertIn("reads no data; --resume with --follow-again runs it once more", " ".join(report["open"]))
        self.assertEqual(self.diag(resume=out, only=("follow",))["follower"]["verdict"], "no data")
        self.assertEqual(len(self.ran()), 1)  # never by itself
        self.diag(resume=out, only=("follow",), follow_again=True)
        self.assertEqual(self.ran(), [("brc-karsh", 1)] * 2)
        report = brc_diag.reread(out)
        self.assertEqual((report["follower"]["verdict"], [c["verdict"] for c in report.get("follower_before", [])]),
                         ("passed", ["no data"]))
        self.assertRegex(brc_diag.text(report), r"(?s)\nThe follower check \(brc-karsh, seed 1\): no data\n.*"
                                                r"\nThe follower check, once more \(brc-karsh, seed 1\): passed\n")
        report = self.diag(resume=out)
        self.assertEqual((report["sets_wait"], report["open"], len(self.ran())), ("no", [], 27))

    def test_a_second_no_data_stays_open_and_there_is_no_third(self):
        out = Path(self.no_data()["out"])
        self.realm.follow_waits, self.realm.plays = True, {("brc-karsh", 1): "trash"}
        report = self.diag(resume=out, only=("follow",), follow_again=True)
        self.assertEqual((report["follower"]["verdict"], len(report.get("follower_before", [])), len(self.ran())),
                         ("no data", 1, 2))
        self.assertIn("the follower check reads no data, its second time", report["open"])
        with self.assertRaisesRegex(LayoutError, "--follow-again: .*has run twice"):
            self.diag(resume=out, follow_again=True)

    def test_a_second_check_the_guard_paused_runs_again(self):
        out = Path(self.no_data()["out"])
        self.pause("tp-2")
        report = self.diag(resume=out, only=("follow",), follow_again=True)
        self.assertEqual((len(self.ran()), report["follower"]["verdict"], len(report.get("follower_before", []))),
                         (3, "passed", 1))

    def test_no_other_check_runs_again(self):
        for name, shut, only, again, why in (
                ("it passed", None, ("follow",), {}, "passed, which is final"),
                ("it failed", SHUT[0], ("follow",), {}, "not passed, which is final"),
                ("it has not run", None, ("corla",), {}, "has not run"),
                ("another part", None, ("follow",), dict(only=("corla",)), "--only"),
                ("a new diagnosis", None, None, dict(resume=None), "needs --resume")):
            with self.subTest(name=name):
                self.shut = shut
                kw = dict(resume=Path(self.diag(only=only)["out"])) if only else {}
                starts, runs = self.starts, len(list((self.root / "data/runs").iterdir()))
                with self.assertRaisesRegex(LayoutError, f"--follow-again.*{why}"):
                    self.diag(**(kw | again), follow_again=True)
                self.assertEqual((self.starts, len(list((self.root / "data/runs").iterdir()))), (starts, runs))

    def test_a_check_with_a_no_never_runs_again_also_where_its_run_left_no_record(self):
        for line, shut, failed in ((TELEPORTED, None, "walked"), (PASS, SHUT[0], "opened")):
            with self.subTest(failed=failed):
                self.realm.plays, self.realm.follow_line, self.shut = {("brc-karsh", 1): "norecord"}, line, shut
                report = self.diag(only=("follow",))
                self.assertEqual((report["follower"]["verdict"], report["follower"]["harness"]),
                                 ("not passed", ["its plan ended without a record"]))
                self.assertEqual(report["faults_first"], [f"The follower check did not pass ({failed})"])
                starts = self.starts
                with self.assertRaisesRegex(LayoutError, "--follow-again: .*not passed, which is final"):
                    self.diag(resume=Path(report["out"]), follow_again=True)
                self.write(report, "guard-void.json", "{")  # which could hide it too
                self.assertEqual(brc_diag.reread(report["out"])["follower"]["verdict"], "not passed")
                self.assertEqual(self.starts, starts)

    def test_a_second_check_that_did_not_start_is_left_to_run(self):
        out = self.no_data()["out"]
        self.owner = ["the owner is online"]
        with patch.object(cli, "load", return_value=self.layout), contextlib.redirect_stdout(io.StringIO()) as printed:
            code = cli.run(CliTest.parse("--resume", out, "--only", "follow", "--follow-again"))
        self.assertEqual((code, len(self.ran())), (1, 1))
        for name, report in (("the session's", json.loads((Path(out) / "diag-report.json").read_text("utf-8"))),
                             ("the report alone", brc_diag.reread(out))):
            with self.subTest(name=name):
                self.assertEqual((report["finished"], report["paused"], "follow" in report["left"]),
                                 (False, "the owner is online", True))
        self.assertIn("Left to run: romogg, follow, corla", printed.getvalue())
        report = self.diag(resume=Path(out), only=("follow",))  # the command was that session's: never by itself
        self.assertEqual(("follow" in report["left"], len(self.ran())), (False, 1))
        report = self.diag(resume=Path(out), only=("follow",), follow_again=True)
        self.assertEqual((report["follower"]["verdict"], "follow" in report["left"], len(self.ran())),
                         ("passed", False, 2))

    def test_a_spot_that_is_none_is_refused_before_anything_starts(self):
        for spot in ((1.0, 2.0, 3.0), (1.0, 2.0, 3.0, float("nan"))):
            with self.subTest(spot=spot), self.assertRaisesRegex(LayoutError, "--follow"):
                brc_diag.run(self.layout, log=lambda _: None, follow=spot)
        self.assertEqual((self.starts, list((self.root / "data/runs").iterdir())), (0, []))

    # Extra seeds, early stops and what is never run again

    def test_extra_seeds_and_an_early_stop_run_as_the_rules_say(self):
        self.realm.plays = {("brc-corla", 1): "stall", ("brc-corla", 2): "stall",
                            **{("brc-karsh", s): "wipe" for s in (1, 2, 6)}, ("brc-karsh", 3): "trash"}
        report = self.diag(only=("corla", "karsh"))
        self.assertEqual(self.ran(), [("brc-corla", 1), ("brc-corla", 2)] + [("brc-karsh", s) for s in range(1, 7)])
        corla, karsh = self.boss(report, "corla"), self.boss(report, "karsh")
        self.assertIn("same fault 1", corla["stopped"])
        self.assertEqual((karsh["kills"], karsh["lost_pulls"], karsh["stopped"], karsh["sets_wait"]),
                         (2, 3, "3 lost pulls", "yes"))
        self.assertEqual((report["sets_wait"], len(report["faults_first"])), ("yes", 2))

    def test_two_harness_faults_in_a_row_go_on_with_the_next_boss(self):
        self.realm.plays = {("brc-obsidius", 1): "noraz", ("brc-obsidius", 2): "noraz", ("brc-beauty", 3): "nostage",
                            ("brc-beauty", 5): "nostage"}
        report = self.diag(only=("beauty", "obsidius"))
        self.assertEqual(self.ran(), [("brc-beauty", s) for s in range(1, 6)] + [("brc-obsidius", s) for s in (1, 2)])
        self.assertEqual(self.boss(report, "beauty")["harness_faults"], [3, 5])
        self.assertIn("two harness faults", self.boss(report, "obsidius")["stopped"])

    def test_only_a_plan_that_never_launched_runs_again(self):
        self.realm.refuse = {("brc-karsh", 2): 1}
        self.realm.plays = {("brc-karsh", 3): "starting", ("brc-karsh", 5): "setup"}
        report = self.diag(only=("karsh",))
        self.assertEqual([s for _, s in self.ran()], [1, 2, 2, 3, 4, 5])
        self.assertEqual(self.verdicts(report, "karsh"), ["kill", "kill", "harness fault, to look at", "kill",
                                                           "harness fault, to look at"])
        self.assertEqual([t["harness"] for t in self.boss(report, "karsh")["tries"] if t["harness"]],
                         [["the run's setup failed (stage starting: a bot died)"],
                          ["the run's setup failed (stage spawning_bots: login timed out)"]])
        self.assertEqual(report["never_launched"], 1)

    def test_two_plans_in_a_row_that_never_launch_stop_the_session(self):
        self.realm.refuse = {("brc-karsh", 1): 2}
        report = self.diag(only=("karsh",))
        self.assertIn("never launched", report.get("error", ""))
        self.assertEqual((report["finished"], len(self.ran())), (False, 2))
        self.assertEqual(self.verdicts(self.diag(resume=Path(report["out"]), only=("karsh",)), "karsh"), ["kill"] * 5)

    # A world that ends by itself: a person says why before anything more runs

    def went_on(self, report, when, only=("karsh",)):
        """The session stopped as its world ended by itself, and only a resume that says why goes on. That report."""
        out, starts, ran = Path(report["out"]), self.starts, self.ran()
        said = f"the world ended by itself {when}; its last log: "
        self.assertIn(said, report.get("error", ""))
        self.assertEqual(report["error"].count("its last log"), 1)
        self.assertEqual((report["finished"], report["paused"], self.running), (False, None, False))
        [end] = report["world_ended"]
        self.assertEqual((end["when"], "reason" in end), (when, False))
        self.assertTrue(Path(end["log"]).is_file(), end["log"])
        self.assertIn(f"The world ended by itself {when}: no reason yet ({end['log']})\n", brc_diag.text(report))
        for reason in (None, " "):
            with self.assertRaisesRegex(LayoutError, f"{re.escape(said)}.*--reason"):
                self.diag(resume=out, only=only, reason=reason)
        self.assertEqual((self.starts, self.ran()), (starts, ran))  # nothing started for a refusal
        again = self.diag(resume=out, only=only, reason="a stack overflow")
        self.assertEqual([(e["when"], e.get("reason")) for e in again["world_ended"]], [(when, "a stack overflow")])
        self.assertNotIn("error", again)
        return again

    def test_a_crash_is_fault_5_and_the_next_seed_runs_only_once_a_person_said_why(self):
        self.realm.plays = {("brc-karsh", 2): "crash"}
        report = self.diag(only=("karsh",))
        self.assertEqual(([s for _, s in self.ran()], self.starts), ([1, 2], 1))
        self.assertEqual(self.asked, 1 + 1)  # before the world, and after the run whose world still stood
        report = self.went_on(report, "under Karsh seed 2")
        self.assertEqual([s for _, s in self.ran()], [1, 2, 3, 4, 5])
        self.assertEqual(self.starts, 2)
        self.assertEqual(self.verdicts(report, "karsh")[1:3], ["fault 5: the server went down, to look at", "kill"])
        self.assertEqual(report["faults_first"], ["Karsh seed 2: fault 5: the server went down"])
        self.assertEqual(self.asked, 2 + 4)  # before each world, and after each run whose world still stands
        self.assertEqual(report["sets_wait"], "undecided")

    def test_a_world_that_goes_down_in_a_setup_that_failed_is_fault_5(self):
        self.realm.plays = {("brc-karsh", 2): "setupcrash"}
        report = self.went_on(self.diag(only=("karsh",)), "after Karsh seed 2")
        self.assertEqual((self.verdicts(report, "karsh")[1], self.starts),
                         ("fault 5: the server went down, to look at", 2))

    def test_a_world_gone_with_a_party_that_never_got_in_ended_with_that_try(self):
        self.realm.plays = {("brc-karsh", 2): "setupgone"}
        report = self.went_on(self.diag(only=("karsh",)), "after Karsh seed 2")
        self.assertEqual(([s for _, s in self.ran()], report["never_launched"]), ([1, 2, 3, 4, 5], 0))

    def test_a_world_that_goes_down_under_a_command_is_fault_5_and_the_error_is_told(self):
        self.realm.plays = {("brc", 2): "diestop"}
        report = self.diag(only=("romogg",))
        self.assertEqual(self.verdicts(report, "romogg"), ["kill", "fault 5: the server went down, to look at"])
        self.assertIn("10054", report.get("error", ""))
        again = self.went_on(report, "at Rom'ogg seed 2", only=("romogg",))
        self.assertEqual(self.verdicts(again, "romogg"),
                         ["kill", "fault 5: the server went down, to look at", *["kill"] * 3])

    def test_a_world_gone_before_a_launch_stops_the_session_and_the_seed_runs_again(self):
        self.realm.plays = {("brc-karsh", 2): "early"}
        report = self.diag(only=("karsh",))
        self.realm.plays = {}
        report = self.went_on(report, "before Karsh seed 2 launched")
        self.assertEqual(([s for _, s in self.ran()], report["never_launched"]), ([1, 2, 2, 3, 4, 5], 1))
        self.assertEqual(self.verdicts(report, "karsh"), ["kill"] * 5)

    def dies_as_asked(self, seeds, answer=None):
        """The world goes down as the live realm is asked after the run of that many seeds."""
        def asked(*_, **__):
            if len(self.ran()) == seeds and self.running:
                self.running = False
                return answer
        patch.object(sets.presence, "owner_offline", side_effect=asked).start()

    def test_a_world_gone_between_two_tries_stops_the_session(self):
        self.dies_as_asked(2)
        report = self.diag(only=("karsh",))
        self.assertEqual(self.verdicts(report, "karsh"), ["kill", "kill"])
        report = self.went_on(report, "after Karsh seed 2")
        self.assertEqual(([s for _, s in self.ran()], self.verdicts(report, "karsh")), ([1, 2, 3, 4, 5], ["kill"] * 5))

    def test_a_world_gone_when_the_owner_comes_online_is_no_mere_pause(self):
        self.dies_as_asked(2, "the owner is online")
        self.went_on(self.diag(only=("karsh",)), "after Karsh seed 2")

    def test_a_world_that_goes_down_as_the_follower_check_is_stopped_ended_by_itself(self):
        self.realm.follow_waits, self.realm.stop_reply = True, "dies"
        self.realm.plays = {("brc-karsh", 1): "trash"}
        report = self.diag(only=("follow", "corla"))
        self.assertEqual((self.starts, self.boss(report, "corla")["tries"]), (1, []))
        report = self.went_on(report, "after The follower check seed 1", only=("follow", "corla"))
        self.assertEqual((self.starts, self.boss(report, "corla")["kills"], report["follower"]["verdict"]),
                         (2, 5, "no data"))

    def test_a_world_that_ended_after_the_last_try_leaves_the_diagnosis_open(self):
        """Nothing is left to run, yet somebody has to look. The resume that says why starts no world."""
        self.dies_as_asked(5)
        report = self.diag(only=("karsh",))
        self.assertEqual(self.verdicts(report, "karsh"), ["kill"] * 5)
        self.went_on(report, "after Karsh seed 5")
        self.assertEqual((self.starts, len(self.ran())), (1, 5))

    @staticmethod
    def ends(report):
        """Each end of a world as (when, why)."""
        return [(end["when"], end.get("reason")) for end in report.get("world_ended", [])]

    def ended_in_the_wait(self, stop, under=False):
        """The whole diagnosis, every part of it run. Then the world ends by itself, after the last try or `under` it,
        and the runner is stopped as it waits for the guard's word. The run's folder, and its state.json as it was at
        that moment."""
        self.diag()
        if under:
            self.realm.plays = {self.ran()[-1]: "crash"}
        else:
            self.dies_as_asked(2 * len(self.ran()))
        kept = []

        def sleep(seconds, after=self.clock.sleep):
            after(seconds)
            if not self.running and seconds == sets.GUARD_WAIT_S and not kept:
                [path] = [path for path in (self.root / "data/runs").glob("*/state.json")
                          if "world_ended" in json.loads(path.read_text(encoding="utf-8"))]
                kept.append((path, path.read_bytes()))
                raise stop
        with patch.object(self.clock, "sleep", sleep), self.assertRaises(stop):
            self.diag()
        [(path, state)] = kept
        return path.parent, state

    def not_finished(self, report):
        self.assertEqual((report["left"], report["finished"], report["sets_wait"]), ([], False, "undecided"))
        self.assertRegex(report.get("error", ""), "^the world ended by itself after .* seed .*; its last log: ")
        self.assertIn(f"the session stopped on an error: {report['error']}", report["open"])
        self.assertIn(": no reason yet (", brc_diag.text(report))

    def test_ctrl_c_in_the_wait_leaves_a_diagnosis_with_every_part_run_unfinished(self):
        """No part is left, and the runner had no time to write an error of its own."""
        out, _ = self.ended_in_the_wait(KeyboardInterrupt)
        self.not_finished(json.loads((out / "diag-report.json").read_text(encoding="utf-8")))
        self.not_finished(brc_diag.reread(out))
        starts = self.starts
        report = self.diag(resume=out, reason="a stack overflow")
        self.assertEqual((report["finished"], report.get("error"), self.starts), (True, None, starts))
        self.assertEqual((brc_diag.reread(out)["finished"], report["sets_wait"]), (True, "no"))

    def test_a_runner_killed_in_the_wait_leaves_a_diagnosis_with_every_part_run_unfinished(self):
        out, state = self.ended_in_the_wait(Killed)
        (out / "state.json").write_bytes(state)  # a real kill leaves no time to write more
        with self.assertRaisesRegex(LayoutError, "the world ended by itself after .*--reason"):
            self.diag(resume=out)
        self.not_finished(brc_diag.reread(out))

    def test_an_end_under_a_try_the_guard_names_by_now_is_explained_and_one_after_it_is_not(self):
        for under in (True, False):
            with self.subTest(under=under):
                self.setUp()
                out, _ = self.ended_in_the_wait(KeyboardInterrupt, under)
                before = (out / "state.json").read_bytes()
                last = json.loads(before)["runs"][-1]
                (out / sets.VOID_FILE).write_text(json.dumps(dict(void=[dict(reason="game", tries=[
                    dict(plan=last["plan"], set=last["set"], seed=last["seed"], state="done")])])), encoding="utf-8")
                report = brc_diag.reread(out)
                self.assertEqual([void["plan"] for void in report["voids"]], [last["plan"]])
                [(when, why)] = self.ends(report)
                self.assertEqual((when.split()[0], why, "error" in report), (
                    ("under", "held by the guard (game)", False) if under else ("after", None, True)))
                self.assertEqual((out / "state.json").read_bytes(), before)  # a report changes nothing

    def test_a_world_that_dies_while_its_bot_pool_is_counted_ended_by_itself(self):
        def dies(_):
            self.running = False
            return {1: 0}
        with patch.object(sets, "pool_counts", side_effect=dies):
            report = self.diag(only=("karsh",))
        self.assertRegex(report.get("error", ""), "the world ended by itself at Karsh seed 1; .*add-class pool")
        self.assertEqual((len(report["world_ended"]), self.ran()), (1, []))

    def test_each_world_that_ends_by_itself_needs_a_reason_of_its_own(self):
        self.realm.plays = {("brc-karsh", 2): "crash", ("brc-karsh", 4): "crash"}
        out = Path(self.diag(only=("karsh",))["out"])
        report = self.diag(resume=out, only=("karsh",), reason="first")
        self.assertRegex(report.get("error", ""), r"by itself under Karsh seed 4; its last log: .*s2")
        with self.assertRaisesRegex(LayoutError, "under Karsh seed 4.*--reason"):
            self.diag(resume=out, only=("karsh",))
        report = self.diag(resume=out, only=("karsh",), reason="second")
        self.assertEqual([(e["seed"], e["reason"]) for e in report["world_ended"]], [(2, "first"), (4, "second")])

    def test_a_reason_without_such_an_end_is_refused(self):
        with self.assertRaisesRegex(LayoutError, "no world of this run ended by itself"):
            self.diag(only=("karsh",), reason="why not")
        self.assertEqual((self.starts, list((self.root / "data/runs").iterdir())), (0, []))
        out = Path(self.diag(only=("karsh",))["out"])
        with self.assertRaisesRegex(LayoutError, "no world of this run ended by itself"):
            self.diag(resume=out, only=("karsh",), reason="why not")

    def test_the_report_written_again_keeps_the_end_and_its_reason(self):
        self.realm.plays = {("brc-karsh", 2): "crash"}
        out = Path(self.diag(only=("karsh",))["out"])
        told = brc_diag.reread(out)
        self.assertEqual((told["finished"], len(told.get("world_ended", []))), (False, 1))
        self.assertIn("The world ended by itself under Karsh seed 2: no reason yet", brc_diag.text(told))
        self.diag(resume=out, only=("karsh",), reason="a stack overflow")
        self.assertIn("The world ended by itself under Karsh seed 2: a stack overflow (",
                      brc_diag.text(brc_diag.reread(out)))

    def named_late(self, plan, seed, written=None, state="launched"):
        """The guard names an attempt while the runner waits, its world gone."""
        def sleep(seconds, after=self.clock.sleep):
            after(seconds)
            if not self.running and seconds == sets.GUARD_WAIT_S:
                [out] = (self.root / "data/runs").iterdir()
                (out / sets.VOID_FILE).write_text(written or json.dumps(dict(void=[dict(reason="game", tries=[
                    dict(plan=plan, set="karsh", seed=seed, state=state)])])), encoding="utf-8")
        patch.object(self.clock, "sleep", sleep).start()

    def test_a_world_the_guard_held_is_no_crash_even_if_it_says_so_a_moment_later(self):
        for play in ("crash", "early"):
            with self.subTest(play):
                self.setUp()
                self.realm.plays = {("brc-karsh", 2): play}
                self.named_late("tp-2", 2)
                boot = self.realm.boot

                def second(boot=boot):
                    boot()
                    if self.starts == 2:
                        self.realm.plays = {}
                self.realm.boot = second
                report = self.diag(only=("karsh",))
                self.assertNotIn("error", report)
                self.assertEqual(self.ends(report), [("under Karsh seed 2" if play == "crash" else
                                                      "before Karsh seed 2 launched", "held by the guard (game)")])
                self.assertEqual(([s for _, s in self.ran()], self.starts), ([1, 2, 2, 3, 4, 5], 2))
                self.assertEqual(self.verdicts(report, "karsh"), ["kill"] * 5)

    def test_a_hold_of_a_plan_the_runner_never_read_excuses_its_world_s_end(self):
        """The world went away under the command that starts the plan; the guard read the plan in the world's log."""
        self.realm.plays = {("brc-karsh", 2): "unread"}
        self.named_late("tp-2", 2, state=sets.VOID_NOT_NOTED)
        report = self.diag(only=("karsh",))
        self.assertIn("10054", report["error"])
        self.assertNotIn("by itself", report["error"])
        self.assertEqual(self.ends(report), [("at Karsh seed 2", "held by the guard (game)")])
        # the same again, and the guard names nobody new: what it said of the world before excuses nothing
        again = self.diag(resume=Path(report["out"]), only=("karsh",))
        self.assertIn("the world ended by itself at Karsh seed 2", again["error"])
        self.assertEqual(self.ends(again)[1:], [("at Karsh seed 2", None)])
        self.realm.plays = {}
        report = self.diag(resume=Path(report["out"]), only=("karsh",), reason="read its log")
        self.assertEqual(self.verdicts(report, "karsh"), ["kill"] * 5)

    def test_an_earlier_hold_does_not_excuse_the_end_of_a_world_whose_plan_nobody_read(self):
        self.realm.plays = {("brc-karsh", 2): "unread"}
        self.pause("tp-1")
        report = self.diag(only=("karsh",))
        self.assertEqual([v["plan"] for v in report["voids"]], ["tp-1"])
        self.assertIn("the world ended by itself at Karsh seed 2", report["error"])

    def test_a_late_void_of_another_attempt_excuses_no_end(self):
        self.realm.plays = {("brc-karsh", 2): "crash"}
        self.named_late("tp-1", 1)
        report = self.diag(only=("karsh",))
        self.assertIn("the world ended by itself under Karsh seed 2", report.get("error", ""))
        self.assertEqual([s for _, s in self.ran()], [1, 2])

    def test_a_guard_file_nobody_can_read_leaves_the_end_to_be_explained(self):
        self.realm.plays = {("brc-karsh", 2): "crash"}
        self.named_late("tp-2", 2, written="{")
        report = self.diag(only=("karsh",))
        self.assertRegex(report.get("error", ""),
                         r"^the world ended by itself under Karsh seed 2; .*Server\.log \(.*unreadable")
        out = Path(report["out"])
        self.assertEqual(len(brc_diag._state(out)["world_ended"]), 1)
        (out / sets.VOID_FILE).unlink()
        with self.assertRaisesRegex(LayoutError, "the world ended by itself under Karsh seed 2.*--reason"):
            self.diag(resume=out, only=("karsh",))
        self.write(report, sets.VOID_FILE, dict(void=[dict(reason="game", tries=[
            dict(plan="tp-2", set="karsh", seed=2, state="launched")])]))
        self.realm.plays = {}
        report = self.diag(resume=out, only=("karsh",))  # held, as the mended file says: no reason to give
        self.assertEqual(self.ends(report), [("under Karsh seed 2", "held by the guard (game)")])
        self.assertEqual(([s for _, s in self.ran()], report["left"]), ([1, 2, 2, 3, 4, 5], self.others("karsh")))

    def test_a_world_that_dies_under_a_command_is_told_beside_a_guard_file_nobody_can_read(self):
        self.realm.plays = {("brc", 2): "diestop"}
        self.named_late("tp-2", 2, written="{")
        report = self.diag(only=("romogg",))
        self.assertRegex(report["error"], "^the world ended by itself at Rom'ogg seed 2; .*10054.*unreadable")
        self.assertEqual(self.ends(report), [("at Rom'ogg seed 2", None)])

    def test_a_guard_file_that_breaks_with_the_world_leaves_the_end_to_be_explained(self):
        self.realm.plays = {("brc-karsh", 2): "early"}
        answer = self.realm.answer

        def broken(text):
            reply = answer(text)
            if not self.running:
                [out] = (self.root / "data/runs").iterdir()
                (out / sets.VOID_FILE).write_text("{", encoding="utf-8")
            return reply
        self.realm.answer = broken
        report = self.diag(only=("karsh",))
        self.assertRegex(report["error"], "^the world ended by itself at Karsh seed 2; .*unreadable")
        self.assertEqual(self.ends(report), [("at Karsh seed 2", None)])

    # What a hold excuses: the end of the attempt it names, and nothing once that attempt is over (PM, 2026-12-25)

    def test_a_crash_inside_a_held_try_is_listed_with_the_hold(self):
        self.realm.plays = {("brc-karsh", 2): "crash"}
        self.pause("tp-2")
        boot = self.realm.boot

        def second():
            boot()
            if self.starts == 2:
                self.realm.plays = {}
        self.realm.boot = second
        report = self.diag(only=("karsh",))
        self.assertNotIn("error", report)
        self.assertEqual(self.ends(report), [("under Karsh seed 2", "held by the guard (game)")])
        self.assertIn("The world ended by itself under Karsh seed 2: held by the guard (game) (", brc_diag.text(report))
        self.assertEqual(([s for _, s in self.ran()], self.starts), ([1, 2, 2, 3, 4, 5], 2))

    def test_a_crash_after_a_held_try_is_over_stops_the_session(self):
        self.pause("tp-2")
        self.dies_as_asked(2)
        report = self.diag(only=("karsh",))
        self.assertEqual(([v["plan"] for v in report["voids"]], self.starts), (["tp-2"], 1))
        report = self.went_on(report, "after Karsh seed 2")
        self.assertEqual(([s for _, s in self.ran()], self.starts), ([1, 2, 2, 3, 4, 5], 2))

    def test_a_world_that_dies_under_a_command_between_two_tries_ended_after_the_first(self):
        """Its plan is drained before the next one starts; a hold of it excuses nothing any more."""
        self.pause("tp-1")

        def drained(*_):
            self.running = False
            raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
        with patch.object(sets, "_drain", drained):
            report = self.diag(only=("karsh",))
        self.assertRegex(report["error"], "^the world ended by itself after Karsh seed 1; .*10054")
        self.assertEqual((self.ends(report), len(self.ran())), ([("after Karsh seed 1", None)], 1))

    def test_a_hold_excuses_no_end_that_came_with_the_try_s_record(self):
        """The try was over by then, also where the runner finds both in one look (PM, 2026-12-30)."""
        self.realm.plays = {("brc-karsh", 2): "fall"}
        self.named_late("tp-2", 2)
        report = self.diag(only=("karsh",))
        self.assertEqual([(end["when"], end["plan"], end.get("reason")) for end in report.get("world_ended", [])],
                         [("after Karsh seed 2", None, None)])
        self.assertIn("the world ended by itself after Karsh seed 2", report.get("error", ""))

    def test_a_hold_excuses_no_end_after_a_try_that_left_no_record(self):
        self.realm.plays = {("brc-karsh", 2): "norecord"}
        self.dies_as_asked(2)
        self.named_late("tp-2", 2)
        report = self.diag(only=("karsh",))
        self.assertEqual([(end["when"], end["plan"], end.get("reason")) for end in report["world_ended"]],
                         [("after Karsh seed 2", None, None)])

    def test_a_hold_excuses_no_end_of_a_plan_with_a_record_whose_launch_nobody_saw(self):
        """The runner knows the plan by name, but it is among neither its runs nor its faults yet."""
        def stopped(*_, on_start, **__):
            on_start("tp-9")
            with (self.runtime / "dc_testruns.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(record("tp-9", instance=1)) + "\n")
            self.running = False
            raise sets.world.WorldError("no answer")
        self.named_late("tp-9", 1)
        with patch.object(sets, "run_one", side_effect=stopped):
            report = self.diag(only=("karsh",))
        self.assertEqual([(end["when"], end["plan"], end.get("reason")) for end in report["world_ended"]],
                         [("after Karsh seed 1", None, None)])
        self.assertRegex(report["error"], "^the world ended by itself after Karsh seed 1; .*no answer")

    def cut_off(self, plans, error=KeyboardInterrupt, gone=True, polls=1):
        """The runner is cut off in its wait under that many plans, the first or a later one, its world gone by then or
        not. Its folder, and the report it leaves."""
        waits = []

        def sleep(seconds, after=self.clock.sleep):
            after(seconds)
            waits.extend([seconds] * (len(self.realm.plans) == plans))
            if len(waits) == polls:
                self.running = self.running and not gone
                raise error
        with patch.object(self.clock, "sleep", sleep), self.assertRaises(error):
            self.diag(only=("karsh",))
        [out] = (self.root / "data/runs").iterdir()
        return out, json.loads((out / "diag-report.json").read_text(encoding="utf-8"))

    def test_ctrl_c_or_an_unlisted_error_after_a_crash_hides_no_end(self):
        """The world has a process group of its own, so Ctrl+C never takes it along (PM, 2026-12-30)."""
        for error in (KeyboardInterrupt, KeyError):
            with self.subTest(error):
                self.setUp()
                self.realm.plays = {("brc-karsh", 2): "hang"}
                out, report = self.cut_off(2, error)
                self.assertEqual(self.ends(report), [("at Karsh seed 2", None)])
                self.assertIn("the world ended by itself at Karsh seed 2", report["error"])
                with self.assertRaisesRegex(LayoutError, "at Karsh seed 2.*--reason"):
                    self.diag(resume=out, only=("karsh",))
                self.realm.plays = {}
                report = self.diag(resume=out, only=("karsh",), reason="read its log")
                self.assertEqual((report.get("error"), [s for _, s in self.ran()]), (None, [1, 2, 3, 4, 5]))

    def test_a_try_whose_world_went_down_says_so_after_ctrl_c_too(self):
        """PM, 2026-12-30: it read "cut off before its result", a harness fault."""
        for error in (KeyboardInterrupt, KeyError):
            with self.subTest(error):
                self.setUp()
                self.realm.plays = {("brc-karsh", 2): "hang"}
                out, report = self.cut_off(2, error)
                self.assertEqual(self.verdicts(report, "karsh"), ["kill", "fault 5: the server went down, to look at"])
                self.assertEqual(self.boss(report, "karsh")["tries"][1]["harness"], [])
                report = self.diag(resume=out, only=("karsh",), reason="read its log")
                self.assertEqual(self.verdicts(report, "karsh")[1], "fault 5: the server went down, to look at")

    def test_a_world_s_end_is_written_down_though_the_records_cannot_be_read_then(self):
        """M1 of #826's third review: whether the try was over is asked first, and that error hid the end."""
        find, self.realm.plays = sets.find_record, {("brc-karsh", 2): "crash"}

        def locked(layout, plan):
            if not self.running:
                raise PermissionError(13, "Permission denied")
            return find(layout, plan)
        with patch.object(sets, "find_record", side_effect=locked):
            try:
                report = self.diag(only=("karsh",))
            except OSError as error:
                self.fail(f"a raw {type(error).__name__}")
        self.assertEqual(self.ends(report), [("after Karsh seed 2", None)])
        self.assertIn("the world ended by itself after Karsh seed 2", report["error"])
        self.realm.plays = {}
        with self.assertRaisesRegex(LayoutError, "after Karsh seed 2.*--reason"):
            self.diag(resume=Path(report["out"]), only=("karsh",))
        report = self.diag(resume=Path(report["out"]), only=("karsh",), reason="read its log")
        self.assertEqual(([s for _, s in self.ran()], self.verdicts(report, "karsh")[1]),
                         ([1, 2, 3, 4, 5], "fault 5: the server went down, to look at"))

    def test_a_try_cut_off_in_a_world_that_runs_is_still_a_harness_fault(self):
        """Also where an earlier session's world had ended by itself."""
        self.realm.plays = {("brc-karsh", 1): "crash", ("brc-karsh", 2): "hang"}
        out, _ = self.cut_off(1)

        def stopped(seconds, after=self.clock.sleep):
            after(seconds)
            if len(self.realm.plans) == 2:
                raise KeyboardInterrupt
        with patch.object(self.clock, "sleep", stopped), self.assertRaises(KeyboardInterrupt):
            self.diag(resume=out, only=("karsh",), reason="read its log")
        report = json.loads((out / "diag-report.json").read_text(encoding="utf-8"))
        self.assertEqual([(t["harness"], t["faults"]) for t in self.boss(report, "karsh")["tries"]],
                         [([], ["fault 5: the server went down"]), (["cut off before its result"], [])])

    UNSAVED = gear.Unread("1 of its 5 characters still online")

    def never_saved(self, how, play, worn=None, **rested):
        """Karsh's seed 2 has its record, and nobody can read what its group wore: its world dies then (`dies`), Ctrl+C
        comes on top (`stopped`), the runner is killed hard (`killed`), or the world hangs and ends by a person's hand
        (`hangs`). The report of the resume, which reads what they had `worn` if the saves landed after all."""
        self.realm.plays, self.realm.rested = {("brc-karsh", 2): play}, rested
        folders, kept, reason = self.root / "data/runs", {}, None if how == "killed" else "read its log"

        def reads():
            [out] = folders.iterdir()
            kept.setdefault("state", (out / "state.json").read_bytes())
            self.running = how == "hangs"
            if how in ("stopped", "killed"):
                raise KeyboardInterrupt if how == "stopped" else Killed()
            raise self.UNSAVED
        self.wear = {"tp-2": reads}
        hangs = sets.world.WorldError("worldserver pid 1 still running 180 s after shutdown")
        if how in ("stopped", "killed"):
            with self.assertRaises((KeyboardInterrupt, Killed)):
                self.diag(only=("karsh",))
        else:
            with patch.object(sets.world, "stop", side_effect=hangs if how == "hangs" else self.stop):
                self.assertIn("still online", self.diag(only=("karsh",))["error"])
        [out] = folders.iterdir()
        if how == "killed":
            (out / "state.json").write_bytes(kept["state"])  # a real kill leaves no time to write more

        def unread():
            raise self.UNSAVED
        self.running, self.wear, self.realm.plays = False, {"tp-2": worn or unread}, {}
        if how == "hangs":
            self.assert_hung(out, "after Karsh seed 2")
        return self.diag(resume=out, only=("karsh",), reason=reason)

    def assert_hung(self, out, when, **kw):
        """Every report names the server that stopped answering, and no plain resume goes on (PM, 2026-12-30)."""
        said = f"the server stopped answering {when}; its last log: "
        for report in (json.loads((Path(out) / "diag-report.json").read_text(encoding="utf-8")), brc_diag.reread(out)):
            self.assertIn(said, report.get("error", ""))
            self.assertEqual((report["sets_wait"], report["paused"], self.ends(report)),
                             ("undecided", None, [(when, None)]))
            self.assertIn(f"The server stopped answering {when}: no reason yet (", brc_diag.text(report))
        starts = self.starts
        with self.assertRaisesRegex(LayoutError, f"{re.escape(said)}.*--reason"):
            self.diag(resume=Path(out), **{"only": ("karsh",), **kw})
        self.assertEqual(self.starts, starts)

    HANGS = sets.world.WorldError("worldserver pid 1 still running 180 s after shutdown")

    def test_a_loss_whose_world_hung_after_it_holds_the_sets_like_a_crash(self):
        """M1 of #847's second review: after a plain resume this said "The sets wait: no", and nothing named the hang."""
        def reads():
            raise self.UNSAVED
        self.realm.plays, self.wear = {("brc-karsh", 2): "wipe"}, {"tp-13": reads}  # after 5 + 1 + 5 others
        with patch.object(sets.world, "stop", side_effect=self.HANGS):
            report = self.diag()
        self.assertIn("still online", report["error"])
        self.running = False
        self.assert_hung(report["out"], "after Karsh seed 2", only=None)
        for n in range(2):  # also after one more resume, which needs no reason of its own
            report = self.diag(resume=Path(report["out"]), reason=None if n else "a deadlock in the map update")
            self.assertEqual((self.verdicts(report, "karsh")[1], report["sets_wait"], report["faults_first"]),
                             ("lost pull; fault 5: the server stopped answering", "undecided",
                              ["Karsh seed 2: fault 5: the server stopped answering"]))
            self.assertIn("The server stopped answering after Karsh seed 2: a deadlock in the map update (",
                          brc_diag.text(report))
        self.assertEqual(self.ran().count(("brc-karsh", 2)), 1)

    def test_a_try_the_server_hung_under_is_fault_5_and_no_harness_fault(self):
        self.realm.plays = {("brc-karsh", 2): "hang"}
        with patch.object(sets.world, "stop", side_effect=self.HANGS):
            out, report = self.cut_off(2, gone=False)
        self.running = False
        self.assertEqual([(t["harness"], t["faults"]) for t in self.boss(report, "karsh")["tries"]],
                         [([], []), ([], ["fault 5: the server stopped answering"])])
        self.assert_hung(out, "at Karsh seed 2")

    def test_a_server_that_hangs_between_two_tries_is_named_too(self):
        self.realm.follow_waits, self.realm.stop_reply = True, "no answer"
        self.realm.plays = {("brc-karsh", 1): "trash"}
        with patch.object(sets.world, "stop", side_effect=self.HANGS):
            report = self.diag(only=("follow", "karsh"))
        self.running = False
        self.assert_hung(report["out"], "after The follower check seed 1", only=("follow", "karsh"))

    def test_the_runner_s_own_ctrl_c_and_a_world_that_never_came_up_are_no_hang(self):
        def never_up(layout, log=print, start=self.start):
            start(layout, log)
            (self.logs / "DungeonClear.log").touch()
            raise sets.world.WorldError("not ready after 600 s")
        for name, change in (("ctrl+c", dict(stop=KeyboardInterrupt())),
                             ("never up", dict(stop=self.HANGS, start=never_up)), ("gone", dict(stop=self.falls))):
            with self.subTest(name=name):
                self.setUp()
                with contextlib.ExitStack() as stack:
                    for what, effect in change.items():
                        stack.enter_context(patch.object(sets.world, what, side_effect=effect))
                    try:
                        self.diag(only=("karsh",))
                    except KeyboardInterrupt:
                        self.assertEqual(name, "ctrl+c")
                [out] = (self.root / "data/runs").iterdir()
                self.running = False
                self.assertNotIn("world_ended", json.loads((out / "state.json").read_text(encoding="utf-8")))
                self.assertNotIn("error", self.diag(resume=out, only=("karsh",)))

    def falls(self, layout, log=print):
        """The stop's own error, with the world gone by then."""
        self.running = False
        raise sets.world.WorldError("its pid record can't be retired")

    def test_a_loss_whose_world_fell_in_the_same_look_counts_and_takes_no_ruling(self):
        """M2 of #847's second review: the best proven loss was the only one that a person could rule away."""
        self.realm.plays = {("brc-karsh", 2): "wipefall"}
        report = self.diag(only=("karsh",))
        self.assertIn("the world ended by itself after Karsh seed 2", report["error"])
        report = self.diag(resume=Path(report["out"]), only=("karsh",), reason="read its log")
        boss = self.boss(report, "karsh")
        self.assertEqual((boss["tries"][1]["verdict"], boss["lost_pulls"], boss["to_look_at"], report["sets_wait"]),
                         ("lost pull; fault 5: the server went down", 1, [], "undecided"))
        for ruling in ("none", "disturbed", "lost", "kill"):
            with self.subTest(ruling=ruling):
                self.rule(report, "karsh", s2=ruling)
                with self.assertRaisesRegex(LayoutError, "is not to look at: it reads 'lost pull; fault 5"):
                    brc_diag.reread(report["out"])

    def test_a_win_whose_group_was_never_saved_says_nothing_and_a_loss_stays_one(self):
        """PM, 2026-12-30: nobody knows what they wore. Its seed never runs again."""
        for how in ("dies", "stopped", "killed", "hangs"):
            down = dict(killed=[], hangs=["fault 5: the server stopped answering"]).get(
                how, ["fault 5: the server went down"])
            for play in ("kill", "wipe"):
                with self.subTest(how=how, play=play):
                    self.setUp()
                    report = self.never_saved(how, play)
                    self.assertEqual([s for _, s in self.ran()], [1, 2, 3, 4, 5])
                    boss, shown = self.boss(report, "karsh"), self.boss(report, "karsh")["tries"][1]
                    self.assertEqual((shown["result"], shown["faults"], boss["kills"]), (play, down, 4))
                    self.assertEqual(boss["lost_pulls"], int(play == "wipe"))
                    if play == "wipe":
                        self.assertEqual((shown["verdict"], shown["harness"], shown["open"]),
                                         ("; ".join(["lost pull", *down]), [], False))
                    else:
                        [why] = shown["harness"]
                        self.assertRegex(why, "^a win, and what its group wore can't be read: .*still online$")
                        self.assertEqual(shown["verdict"], "; ".join(["harness fault", *down]) + ", to look at")
                    self.assertEqual(boss["to_look_at"], [2] * (play == "kill"))
                    self.assertRegex(brc_diag.text(report), "seed 2.*what its group wore can't be read: .*still online")
                    self.assertEqual("which only a win would need" in brc_diag.text(report), play == "wipe")

    def test_a_group_nobody_can_read_in_a_world_the_runner_closed_is_a_harness_fault_as_before(self):
        for play in ("kill", "wipe"):
            with self.subTest(play):
                self.setUp()

                def unread():
                    raise self.UNSAVED
                self.realm.plays, self.wear = {("brc-karsh", 2): play}, {"tp-2": unread}
                report = self.diag(only=("karsh",))
                self.assertEqual(self.verdicts(report, "karsh")[1], "harness fault, to look at")

    def test_a_group_read_after_all_counts_as_any_other_and_one_in_blue_is_a_harness_fault(self):
        for worn, verdict in (((238.0, 236.0), "lost pull"), ((196.0, 193.0), "harness fault, to look at")):
            with self.subTest(worn=worn):
                self.setUp()
                report = self.never_saved("killed", "wipe", worn)
                self.assertEqual(self.verdicts(report, "karsh")[1], verdict)
                self.assertNotIn("can't be read", brc_diag.text(report))

    def test_a_loss_never_saved_under_other_rest_settings_is_a_harness_fault(self):
        for how in ("dies", "killed"):
            for settings, harness in ((dict(restManaPct=0, restHealthPct=0, smartRest=False), 1), (None, 0)):
                with self.subTest(how=how, settings=settings):
                    self.setUp()
                    report = self.never_saved(how, "wipe", **{"tp-2": dict(settings=settings)})
                    said = self.boss(report, "karsh")["tries"][1]["harness"]
                    self.assertEqual(["restManaPct 0, not 65" in why for why in said][-1:], [True] * harness)

    def test_a_follower_check_whose_group_was_never_saved_is_no_data_though_it_passed(self):
        def reads():
            self.running = False
            raise self.UNSAVED
        self.wear = {"tp-1": reads}
        report = self.diag(only=("follow",))
        self.assertEqual({check["ok"] for check in report["follower"]["checks"].values()}, {True})
        self.assertEqual((report["follower"]["verdict"], len(report["follower"]["harness"])), ("no data", 1))

    def test_ctrl_c_in_a_world_that_runs_is_no_crash(self):
        self.realm.plays = {("brc-karsh", 2): "hang"}
        out, report = self.cut_off(2, gone=False)
        self.assertEqual((self.ends(report), report.get("error")), ([], None))
        self.realm.plays = {}
        self.assertNotIn("error", self.diag(resume=out, only=("karsh",)))

    def test_a_late_hold_of_the_try_before_excuses_no_end_whose_plan_nobody_read(self):
        self.realm.plays = {("brc-karsh", 2): "unread"}
        self.named_late("tp-1", 1, state="done")
        report = self.diag(only=("karsh",))
        self.assertIn("the world ended by itself at Karsh seed 2", report["error"])
        self.assertEqual(self.ends(report), [("at Karsh seed 2", None)])

    def test_one_end_is_kept_once_though_the_state_could_not_be_written(self):
        self.realm.plays = {("brc-karsh", 2): "crash"}
        save, failed = sets._save, []

        def once(out, state):
            if state.get("world_ended") and not failed:
                failed.append(True)
                raise PermissionError(13, "in use")
            save(out, state)
        with patch.object(sets, "_save", once):
            report = self.diag(only=("karsh",))
        self.assertEqual((failed, self.ends(report)), ([True], [("under Karsh seed 2", None)]))

    def test_a_world_that_exits_while_it_starts_is_listed_and_no_reason_is_asked(self):
        def exits(*_, **__):
            for name in ("Server.log", "Errors.log", "DungeonClear.log"):
                self.log(name, "Could not connect to the world database.")
            raise sets.world.StartExited("worldserver exited during start")
        with patch.object(sets.world, "start", exits):
            report = self.diag(only=("karsh",))
        self.assertEqual(report["error"], "worldserver exited during start")
        self.assertEqual(self.ends(report),
                         [("while it started for Karsh seed 1", "it never came up; no reason asked")])
        report = self.diag(resume=Path(report["out"]), only=("karsh",))
        self.assertEqual((self.verdicts(report, "karsh"), len(self.ends(report))), (["kill"] * 5, 1))

    # Plans in a row that never launch: a crash before the launch is one, and its reason doesn't begin the count again

    def test_a_plan_cut_off_by_a_crash_still_counts_after_the_resume(self):
        self.realm.plays = {("brc-karsh", 2): "early"}
        report = self.diag(only=("karsh",))
        self.assertIn("the world ended by itself before Karsh seed 2 launched", report["error"])
        out, self.realm.plays, self.realm.refuse = Path(report["out"]), {}, {("brc-karsh", 2): 1}
        report = self.diag(resume=out, only=("karsh",), reason="a stack overflow")
        self.assertIn("2 plans in a row never launched", report.get("error", ""))
        self.realm.refuse = {("brc-karsh", 2): 1}  # a plain resume begins the count again
        report = self.diag(resume=out, only=("karsh",))
        self.assertEqual((report.get("error"), self.verdicts(report, "karsh")), (None, ["kill"] * 5))

    def test_a_plan_cut_off_by_a_hang_still_counts_after_the_resume(self):
        self.realm.refuse, self.realm.plays = {("brc-karsh", 2): 1}, {("brc-karsh", 2): "never"}
        with patch.object(sets.world, "stop", side_effect=self.HANGS):
            out, report = self.cut_off(3, gone=False)
        self.running = False
        self.assertEqual(self.ends(report), [("at Karsh seed 2", None)])
        self.realm.refuse, self.realm.plays = {("brc-karsh", 2): 1}, {}
        report = self.diag(resume=out, only=("karsh",), reason="a deadlock")
        self.assertIn("2 plans in a row never launched", report.get("error", ""))

    def test_a_launch_ends_the_count_a_crash_left(self):
        self.realm.plays = {("brc-karsh", 2): "early"}
        out = Path(self.diag(only=("karsh",))["out"])
        self.realm.plays, self.realm.refuse = {("brc-karsh", 3): "crash"}, {}
        self.diag(resume=out, only=("karsh",), reason="first")
        self.realm.plays, self.realm.refuse = {}, {("brc-karsh", 4): 1}
        report = self.diag(resume=out, only=("karsh",), reason="second")
        self.assertEqual((report.get("error"), [s for _, s in self.ran()]), (None, [1, 2, 2, 3, 4, 4, 5]))

    def test_a_crash_before_the_launch_counts_also_for_a_runner_killed_right_after(self):
        self.realm.plays = {("brc-karsh", 2): "early"}
        kept = {}

        def sleep(seconds, after=self.clock.sleep):
            after(seconds)
            if not self.running and seconds == sets.GUARD_WAIT_S:
                [out] = (self.root / "data/runs").iterdir()
                kept[out] = (out / "state.json").read_bytes()
                raise Killed
        with patch.object(self.clock, "sleep", sleep), self.assertRaises(Killed):
            self.diag(only=("karsh",))
        [(out, state)] = kept.items()
        (out / "state.json").write_bytes(state)  # a real kill leaves no time to write more
        self.realm.plays, self.realm.refuse = {}, {("brc-karsh", 2): 1}
        report = self.diag(resume=out, only=("karsh",), reason="read its log")
        self.assertIn("2 plans in a row never launched", report.get("error") or "")
        self.assertEqual([s for _, s in self.ran()], [1, 2, 2])

    def test_a_crash_before_the_launch_is_the_second_plan_in_a_row(self):
        self.realm.plays, self.realm.refuse = {("brc-karsh", 2): "early"}, {("brc-karsh", 2): 1}
        report = self.diag(only=("karsh",))
        self.assertRegex(report["error"],
                         "^the world ended by itself at Karsh seed 2; .*2 plans in a row never launched")
        self.assertEqual((len(self.ran()), self.ends(report)), (3, [("at Karsh seed 2", None)]))

    def test_the_count_survives_ctrl_c_and_a_guard_file_nobody_can_read(self):
        for how in ("ctrl c", "unreadable"):
            with self.subTest(how):
                self.setUp()
                self.realm.refuse = {("brc-karsh", 2): 1}  # tp-2 is the first such plan, and the world dies under tp-3
                self.realm.plays = {("brc-karsh", 2): "never" if how == "ctrl c" else "early"}
                if how == "ctrl c":
                    out, _ = self.cut_off(3)
                else:
                    answer = self.realm.answer

                    def broken(text, answer=answer):
                        reply = answer(text)
                        if not self.running:
                            [out] = (self.root / "data/runs").iterdir()
                            (out / sets.VOID_FILE).write_text("{", encoding="utf-8")
                        return reply
                    self.realm.answer = broken
                    out = Path(self.diag(only=("karsh",))["out"])
                    (out / sets.VOID_FILE).unlink()
                self.assertEqual(self.ends(brc_diag._state(out)), [("at Karsh seed 2", None)])
                self.realm.plays, self.realm.refuse = {}, {("brc-karsh", 2): 1}
                report = self.diag(resume=out, only=("karsh",), reason="read its log")
                self.assertIn("2 plans in a row never launched", report.get("error", ""))

    def test_a_launched_try_ends_the_count_though_the_runner_is_cut_off_in_it(self):
        for polls in (1, 2):  # before it read of the launch, and after
            with self.subTest(polls=polls):
                self.setUp()
                self.realm.refuse, self.realm.plays = {("brc-karsh", 2): 1}, {("brc-karsh", 2): "hang"}
                out, _ = self.cut_off(3, polls=polls)
                self.realm.refuse, self.realm.plays = {("brc-karsh", 3): 1}, {}
                report = self.diag(resume=out, only=("karsh",), reason="read its log")
                self.assertEqual((report.get("error"), [s for _, s in self.ran()]), (None, [1, 2, 2, 3, 3, 4, 5]))

    def test_a_plan_the_guard_held_is_none_of_them_though_it_names_it_late(self):
        self.realm.plays = {("brc-karsh", 2): "early"}
        self.named_late("tp-2", 2)
        boot = self.realm.boot

        def second():
            boot()
            if self.starts == 2:
                self.realm.plays, self.realm.refuse = {}, {("brc-karsh", 2): 1}
        self.realm.boot = second
        report = self.diag(only=("karsh",))
        self.assertEqual((report.get("error"), self.verdicts(report, "karsh")), (None, ["kill"] * 5))

    @staticmethod
    def others(*names):
        return [name for name in brc_diag.NAMES if name not in names]

    def test_a_runner_killed_right_after_the_world_s_end_leaves_it_to_be_explained(self):
        self.realm.plays = {("brc-karsh", 2): "crash"}
        kept = {}

        def sleep(seconds, after=self.clock.sleep):
            after(seconds)
            if not self.running and seconds == sets.GUARD_WAIT_S:
                [out] = (self.root / "data/runs").iterdir()
                kept[out / "state.json"] = (out / "state.json").read_bytes()
                raise Killed
        with patch.object(self.clock, "sleep", sleep), self.assertRaises(Killed):
            self.diag(only=("karsh",))
        [(path, state)] = kept.items()
        path.write_bytes(state)  # a real kill leaves no time to write more, and keeps no logs
        for log in (path.parent / "s1").iterdir():
            log.unlink()
        with self.assertRaisesRegex(LayoutError, "the world ended by itself under Karsh seed 2.*--reason") as refused:
            self.diag(resume=path.parent, only=("karsh",))
        log = Path(re.search(r"its last log: (.*?Server\.log)", str(refused.exception))[1])
        self.assertTrue(log.is_file(), log)  # whoever has to say why needs it now
        report = self.diag(resume=path.parent, only=("karsh",), reason="read its log")
        self.assertEqual((report["left"], report["world_ended"][0]["reason"]), (self.others("karsh"), "read its log"))

    def test_the_runner_s_own_stops_and_a_world_that_never_came_up_are_no_crash(self):
        report = self.diag()  # the session's end
        self.assertNotIn("world_ended", report)
        self.realm.follow_waits, self.realm.stop_reply = True, "no answer"  # the check hangs, so a new world
        self.realm.plays = {("brc-karsh", 1): "trash"}
        report = self.diag(only=("follow", "corla"))
        self.assertEqual((self.starts, self.boss(report, "corla")["kills"]), (3, 5))
        self.assertNotIn("world_ended", report)
        self.assertNotIn("by itself", str(report.get("error")))
        with patch.object(sets.world, "start", side_effect=sets.world.WorldError("it did not start")):
            report = self.diag(only=("karsh",))
        self.assertEqual((report["error"], report.get("world_ended")), ("it did not start", None))

    def test_ctrl_c_before_a_plan_is_known_hides_no_end(self):
        """This turns round what stood here until 2026-12-30, that Ctrl+C beside a dead world is no crash."""
        def stopped(*_, **__):
            self.running = False
            raise KeyboardInterrupt
        with patch.object(sets, "run_one", side_effect=stopped), self.assertRaises(KeyboardInterrupt):
            self.diag(only=("karsh",))
        [out] = (self.root / "data/runs").iterdir()
        self.assertEqual(self.ends(brc_diag._state(out)), [("at Karsh seed 1", None)])

    def test_a_command_that_fails_ends_the_session_with_its_error(self):
        self.realm.lost = {".dc test plan start brc-karsh": 1}
        report = self.diag(only=("karsh",))
        self.assertIn("10054", report.get("error", ""))
        self.assertEqual((report["finished"], len(self.ran()), self.running), (False, 1, False))
        self.assertIn("stopped on an error", brc_diag.text(report))

    def test_a_script_s_error_is_the_try_s_it_came_in(self):
        self.realm.plays = {("brc-karsh", 3): "script"}
        report = self.diag(only=("karsh",))
        self.assertEqual([v.startswith("fault 5") for v in self.verdicts(report, "karsh")],
                         [False, False, True, False, False])

    def test_a_run_past_the_runner_s_limit_is_stopped_as_a_harness_fault(self):
        self.realm.plays = {("brc-karsh", 1): "hang"}
        first = self.boss(self.diag(only=("karsh",)), "karsh")["tries"][0]
        self.assertEqual(first["harness"], ["stopped at the runner's own limit of 3600 s before a pull"])

    def test_a_stage_line_in_a_run_from_the_entrance_stops_the_session_for_good(self):
        self.realm.plays = {("brc", 2): "stage"}
        report = self.diag()
        self.assertEqual(self.ran(), [("brc", 1), ("brc", 2)])
        self.assertIn("seed 2 began at the entrance", report.get("error", ""))
        again = self.diag(resume=Path(report["out"]))
        self.assertIn("seed 2 began at the entrance", again.get("error", ""))
        self.assertEqual((self.starts, len(self.ran())), (1, 2))

    def test_two_parties_dead_on_their_way_stop_the_boss_for_the_pm(self):
        self.realm.plays = {("brc-karsh", 2): "trash", ("brc-karsh", 4): "trash"}
        report = self.diag(only=("karsh", "beauty"))
        self.assertEqual(self.ran(), [("brc-karsh", s) for s in range(1, 5)] + [("brc-beauty", s) for s in range(1, 6)])
        karsh = self.boss(report, "karsh")
        self.assertRegex(karsh["stopped"], r"two disturbed tries \(seeds 2, 4: .*Mad Prisoner.*to the PM")
        self.assertEqual((karsh["disturbed"], karsh["sets_wait"]), ([2, 4], "undecided"))

    def test_two_tries_with_a_named_mob_stop_the_boss_and_the_next_one_starts(self):
        self.realm.plays = {("brc-beauty", 1): "wipe"}
        self.realm.patrols = {("brc-beauty", s): "joins" for s in (1, 3)}
        report = self.diag(only=("beauty", "obsidius"))
        ran = [("brc-beauty", s) for s in (1, 2, 3)] + [("brc-obsidius", s) for s in range(1, 6)]
        self.assertEqual(self.ran(), ran)
        beauty = self.boss(report, "beauty")
        self.assertEqual((beauty["kills"], beauty["lost_pulls"], beauty["disturbed"], beauty["to_look_at"]),
                         (2, 0, [1, 3], []))
        self.assertEqual(self.verdicts(report, "beauty"), ["disturbed", "kill", "kill, disturbed"])
        self.assertRegex(beauty["stopped"], r"two disturbed tries \(seeds 1, 3: .*5400120.*to the PM")
        told = brc_diag.text(report)
        self.assertIn("Beauty (brc-beauty): kills 2, lost pulls 0, disturbed 2 (seeds 1, 3), faults 0", told)
        self.assertIn("seed 1, disturbed: 39994 (spawn 5400120) joined his pull at 12.0 s", told)
        self.diag(resume=Path(report["out"]), only=("beauty", "obsidius"))
        self.assertEqual(self.ran(), ran)

    def test_two_losses_with_a_named_mob_and_a_torn_line_beside_it_stop_the_boss_and_take_no_ruling(self):
        """The review's I1, in a session: three kills after them, and Beauty read as a "no"."""
        self.realm.plays = {("brc-beauty", s): "wipe" for s in (1, 2)}
        self.realm.patrols = {("brc-beauty", s): "both" for s in (1, 2)}
        report = self.diag(only=("beauty",))
        self.assertEqual(self.ran(), [("brc-beauty", 1), ("brc-beauty", 2)])
        beauty = self.boss(report, "beauty")
        self.assertEqual((beauty["lost_pulls"], beauty["disturbed"], beauty["to_look_at"], beauty["sets_wait"]),
                         (0, [1, 2], [], "undecided"))
        self.assertRegex(beauty["stopped"], r"two disturbed tries \(seeds 1, 2: .*5400120.*to the PM")
        for ruling in ("lost", "none"):
            with self.subTest(ruling=ruling):
                self.rule(report, "beauty", s1=ruling)
                with self.assertRaisesRegex(LayoutError, "is not to look at: it reads 'disturbed'"):
                    brc_diag.reread(report["out"])

    def test_one_disturbed_loss_is_none_of_the_lost_pulls_and_needs_no_ruling(self):
        self.realm.plays = {("brc-corla", s): "wipe" for s in (1, 2, 3)}
        self.realm.patrols = {("brc-corla", 3): "joins"}
        report = self.diag()
        self.assertEqual([seed for token, seed in self.ran() if token == "brc-corla"], [1, 2, 3, 4, 5, 6])
        corla = self.boss(report, "corla")
        self.assertEqual((corla["kills"], corla["lost_pulls"], corla["disturbed"], corla["stopped"]),
                         (3, 2, [3], "3 kills"))
        self.assertEqual((report["sets_wait"], report["open"]), ("no", []))

    def test_the_extra_seeds_count_for_the_two_as_well(self):
        self.realm.plays = {**{("brc-karsh", s): "wipe" for s in (1, 2, 3)}, ("brc-karsh", 6): "starting"}
        self.realm.patrols = {("brc-karsh", 2): "joins", ("brc-karsh", 7): "joins"}
        report = self.diag(only=("karsh",))
        self.assertEqual([seed for _, seed in self.ran()], [1, 2, 3, 4, 5, 6, 7])
        self.assertIn("two disturbed tries (seeds 2, 7", self.boss(report, "karsh")["stopped"])

    def test_a_loss_with_a_torn_line_is_left_to_a_person_who_can_find_it_disturbed(self):
        self.realm.plays = {("brc-karsh", s): "wipe" for s in (1, 2)}
        self.realm.patrols = {("brc-karsh", 1): "torn", ("brc-karsh", 2): "joins"}
        report = self.diag(only=("karsh",))
        karsh = self.boss(report, "karsh")
        self.assertEqual((karsh["kills"], karsh["lost_pulls"], karsh["disturbed"], karsh["to_look_at"]),
                         (3, 0, [2], [1]))
        self.assertIn("seed 1 (plan tp-1), to look at: nobody can tell whether it was disturbed", brc_diag.text(report))
        for ruling, disturbed, lost in (("lost", [2], 1), ("none", [2], 0), ("disturbed", [1, 2], 0)):
            with self.subTest(ruling=ruling):
                self.rule(report, "karsh", s1=ruling)
                karsh = self.boss(brc_diag.reread(report["out"]), "karsh")
                self.assertEqual((karsh["disturbed"], karsh["lost_pulls"], "two disturbed" in str(karsh["stopped"])),
                                 (disturbed, lost, len(disturbed) == 2))

    def test_a_disturbed_loss_can_not_be_ruled_a_lost_pull_or_none(self):
        self.realm.plays = {("brc-karsh", 1): "reset", ("brc-karsh", 2): "trash"}
        self.realm.patrols = {("brc-karsh", 1): "joins"}
        report = self.diag(only=("karsh",))
        for seed, ruling in itertools.product(("s1", "s2"), ("lost", "none")):
            with self.subTest(seed=seed, ruling=ruling):
                self.rule(report, "karsh", **{seed: ruling})
                with self.assertRaisesRegex(LayoutError, f"is disturbed, so it can't be ruled {ruling}"):
                    brc_diag.reread(report["out"])

    def test_a_named_mob_in_a_pull_that_can_not_be_read_takes_no_ruling_but_disturbed(self):
        """The second look's R1, in a session: ruled lost or none, Beauty read as a "no"."""
        self.realm.plays = {("brc-beauty", 1): "noend", ("brc-beauty", 3): "badstate"}
        self.realm.patrols = {("brc-beauty", s): "joins" for s in (1, 3)}
        report = self.diag(only=("beauty",))
        self.assertEqual([seed for _, seed in self.ran()], [1, 2, 3, 4, 5])
        told = brc_diag.text(report)
        self.assertIn("a paused run gives up after, by the records: 60 s", told)
        for seed, ruling in itertools.product((1, 3), ("lost", "none")):
            with self.subTest(seed=seed, ruling=ruling):
                self.assertIn(f"seed {seed}, a named mob: 39994 (spawn 5400120) joined his pull at 12.0 s", told)
                self.rule(report, "beauty", **{f"s{seed}": ruling})
                with self.assertRaisesRegex(LayoutError, f"is disturbed, so it can't be ruled {ruling}"):
                    brc_diag.reread(report["out"])
        self.rule(report, "beauty", s1="disturbed", s3="disturbed")
        beauty = self.boss(brc_diag.reread(report["out"]), "beauty")
        self.assertRegex(beauty["stopped"], r"two disturbed tries \(seeds 1, 3: .*to the PM")
        self.assertEqual((beauty["disturbed"], beauty["sets_wait"]), ([1, 3], "undecided"))

    def test_an_early_stop_is_never_ruled_away(self):
        self.realm.plays = {("brc-obsidius", s): "noend" for s in (1, 2)}
        report = self.diag(only=("obsidius",))
        for rulings in (dict(s1="lost", s2="none"), dict(s1="lost", s2="lost"), dict(s1="none", s2="none")):
            with self.subTest(rulings=rulings):
                self.rule(report, "obsidius", **rulings)
                again = self.diag(resume=Path(report["out"]), only=("obsidius",))
                self.assertEqual((len(self.ran()), again["sets_wait"]), (2, "undecided"))
                self.assertIn("stopped early, two harness faults in a row (seeds 1 and 2)", " ".join(again["open"]))

    # The machine's guard, which pauses the world under a try

    def test_a_try_the_guard_paused_counts_as_nothing_and_its_seed_runs_again(self):
        self.realm.plays = {("brc-karsh", 2): "stall", ("brc-karsh", 4): "wipe"}
        self.pause("tp-2")

        def poll(after=self.clock.on_sleep):
            after()
            if "tp-2" in self.realm.plans and self.realm.plans["tp-2"]["over"]:
                self.realm.plays.pop(("brc-karsh", 2), None)
        self.clock.on_sleep = poll
        report = self.diag(only=("karsh",))
        self.assertEqual([s for _, s in self.ran()], [1, 2, 2, 3, 4, 5])
        self.assertEqual([(t["seed"], t["verdict"]) for t in self.boss(report, "karsh")["tries"]],
                         [(1, "kill"), (2, "kill"), (3, "kill"), (4, "lost pull"), (5, "kill")])
        self.assertEqual((report["voids"], report["faults_first"]),
                         ([dict(plan="tp-2", set="karsh", seed=2, void="game")], []))
        self.assertIn("karsh seed 2 (plan tp-2, game)", brc_diag.text(report))

    def test_a_note_that_comes_after_the_session_voids_its_try_too(self):
        report = self.diag(only=("karsh",))
        self.write(report, "guard-void.json", dict(void=[dict(reason="x", tries=[
            dict(plan="tp-3", set=None, seed=3, state="plan started, not in state.json")])]))
        told = brc_diag.reread(report["out"])
        self.assertEqual((self.boss(told, "karsh")["kills"], told["voids"]),
                         (4, [dict(plan="tp-3", set="karsh", seed=3, void="x")]))  # the run knows whose plan it was
        again = self.boss(self.diag(resume=Path(report["out"]), only=("karsh",)), "karsh")
        self.assertEqual((again["kills"], [t["seed"] for t in again["tries"]]), (5, [1, 2, 3, 4, 5]))
        self.assertEqual([s for _, s in self.ran()], [1, 2, 3, 4, 5, 3])

    def test_the_follower_s_run_runs_again_when_the_guard_paused_it(self):
        self.realm.follow_waits = True
        self.realm.plays = {("brc-karsh", 1): "trash"}
        self.pause("tp-1")

        def poll(after=self.clock.on_sleep):
            after()
            self.realm.follow_waits = not self.realm.plans["tp-1"]["over"]
        self.clock.on_sleep = poll
        report = self.diag(only=("follow",))
        self.assertEqual((len(self.ran()), (report["follower"] or {}).get("verdict")), (2, "passed"))
        self.assertEqual([v["set"] for v in report["voids"]], ["follow"])

    def test_a_seed_the_guard_paused_three_times_does_not_run_again(self):
        self.pause("tp-2", "tp-3", "tp-4")
        report = self.diag(only=("karsh",))
        self.assertEqual([s for _, s in self.ran()], [1, 2, 2, 2])
        self.assertRegex(report.get("error", ""), "Karsh seed 2 was paused by the machine's guard 3 times")
        again = self.diag(resume=Path(report["out"]), only=("karsh",))
        self.assertIn("3 times", again.get("error", ""))
        self.assertEqual((self.starts, len(self.ran())), (1, 4))  # nothing boots for it
        self.assertEqual(self.boss(self.diag(resume=Path(report["out"]), only=("corla",)), "corla")["kills"], 5)

    def test_a_plan_the_guard_kept_from_launching_is_no_fault_of_the_harness(self):
        """Two plans in a row that never launch stop the session, but a paused world launches nothing."""
        self.realm.refuse = {("brc-karsh", 1): 2}
        self.pause("tp-1")
        report = self.diag(only=("karsh",))
        self.assertNotIn("error", report)
        self.assertEqual(([s for _, s in self.ran()], report["never_launched"]), ([1, 1, 1, 2, 3, 4, 5], 1))
        self.assertEqual(self.boss(report, "karsh")["kills"], 5)

    def test_a_note_about_no_try_of_the_run_leaves_everything_open(self):
        """But a plan the guard read in the world's log alone may never have come into state.json."""
        report = self.diag(only=("karsh",))
        for fields, state, kills in ((dict(plan="tp-9"), "launched", 0), (dict(seed=4), "launched", 0),
                                     (dict(set="corla"), "launched", 0), ({}, "launched", 4),
                                     (dict(plan="tp-9"), "plan started, not in state.json", 5)):
            with self.subTest(fields=fields, state=state):
                tried = dict(plan="tp-3", set="karsh", seed=3, state=state) | fields
                self.write(report, "guard-void.json", dict(void=[dict(reason="x", tries=[tried])]))
                again = brc_diag.reread(report["out"])
                self.assertEqual((self.boss(again, "karsh")["kills"], len(again["voids"])), (kills, int(kills > 0)))
                self.assertEqual("is no try of this run" in " ".join(again["open"]), not kills)

    def test_a_guard_s_file_that_cannot_be_used_decides_nothing_and_stops_the_session(self):
        """Nobody knows then which tries were paused: none is a kill, a loss or a fault 1, and no plan starts."""
        self.realm.plays = {("brc-karsh", 1): "stall"}
        self.pause("tp-2", broken="{")
        report = self.diag(only=("follow", "karsh"))
        self.assertRegex(report.get("error", ""), r"/guard-void\.json: unreadable \(JSONDecodeError\)")
        self.assertEqual((len(self.ran()), (report["follower"] or {}).get("verdict")), (2, "no data"))
        karsh = self.boss(report, "karsh")
        self.assertEqual((karsh["kills"], karsh["lost_pulls"], karsh["faults"], karsh["sets_wait"]),
                         (0, 0, [], "undecided"))
        self.assertIn("guard-void.json", " ".join(report["open"]))
        starts = self.starts
        self.assertIn("guard-void.json", self.diag(resume=Path(report["out"]), only=("karsh",)).get("error", ""))
        self.assertEqual(self.starts, starts)
        (Path(report["out"]) / "guard-void.json").unlink()
        self.assertEqual(brc_diag.reread(report["out"])["follower"]["verdict"], "passed")

    def test_a_guard_s_file_that_cannot_be_used_leaves_corla_s_fights_not_known(self):
        with patch.dict(globals(), MECH=made(MECH, zealots_evolved=0)):
            report = self.diag(only=("corla",))
        for said, long, unknown in ((None, ["1", "2", "3", "4", "5"], []), ("{", [], ["1", "2", "3", "4", "5"])):
            with self.subTest(file=said):
                if said:
                    self.write(report, "guard-void.json", said)
                beams = self.boss(brc_diag.reread(report["out"]), "corla")["beams"]
                self.assertEqual((beams["long"], beams["long_unknown"]), (long, unknown))

    # A person's rulings

    def test_a_ruling_is_read_by_the_report_and_by_a_resume(self):
        self.realm.plays = {**{("brc-karsh", s): "wipe" for s in (1, 2)}, ("brc-karsh", 3): "reset"}
        self.owner = [None] * 5 + ["the owner is online"]
        report = self.diag(only=("karsh",))
        karsh = self.boss(report, "karsh")
        self.assertEqual((karsh.get("kills_range"), karsh["sets_wait"]), ([2, 2, 5], "undecided"))
        self.assertRegex(brc_diag.text(report), r"to look at 1 \(kills 2 of 5, by how they are ruled\)")
        state = (Path(report["out"]) / "state.json").read_bytes()
        self.rule(report, "karsh", s3="lost")
        starts = self.starts
        again = brc_diag.reread(report["out"])
        karsh = self.boss(again, "karsh")
        self.assertEqual((karsh["kills"], karsh["lost_pulls"], karsh["stopped"], karsh["sets_wait"]),
                         (2, 3, "3 lost pulls", "yes"))
        self.assertEqual(again["sets_wait"], "yes")
        self.assertEqual((self.starts, (Path(report["out"]) / "state.json").read_bytes()), (starts, state))
        for name, said in (("diag-report.txt", "seed 3 (plan tp-3), ruled lost by PM: read"),
                           ("diag-report.json", '"ruling": "lost"')):
            with self.subTest(name=name):
                self.assertIn(said, (Path(report["out"]) / name).read_text(encoding="utf-8"))
        self.assertIn("seed 3 (plan tp-3), to look at: he left the fight", brc_diag.text(again))  # beside the ruling
        ran = len(self.ran())
        self.assertEqual(self.boss(self.diag(resume=Path(report["out"]), only=("karsh",)), "karsh")["sets_wait"], "yes")
        self.assertEqual(len(self.ran()), ran)

    def test_a_ruling_that_fits_nothing_is_refused_by_name(self):
        self.realm.plays = {("brc-karsh", 1): "reset", ("brc-karsh", 2): "wipe"}
        report = self.diag(only=("follow", "karsh"))
        good = dict(plan="tp-2", seed=1, ruling="lost", reason="read", by="PM")
        for name, data, why in (
                ("no JSON", "[", "can't be read"), ("no list", dict(good), "no list"), ("no object", ["x"], "no list"),
                ("a key more", [dict(good, note="x")], "ruling 1: unknown key note"),
                ("a key less", [{k: v for k, v in good.items() if k != "by"}], "ruling 1: no usable by"),
                ("no reason", [dict(good, reason=" ")], "no usable reason"),
                ("a seed as text", [dict(good, seed="1")], "no usable seed"),
                ("another word", [dict(good, ruling="won")], "unknown ruling 'won'"),
                ("twice", [good, good], "ruling 2: plan tp-2 is ruled on twice"),
                ("no such plan", [dict(good, plan="tp-99")], "plan tp-99 is no run"),
                ("another seed", [dict(good, seed=2)], "plan tp-2 is seed 1, not 2"),
                ("no open mark", [dict(good, plan="tp-3", seed=2)], "is not to look at: it reads 'lost pull'"),
                ("the follower's", [dict(good, plan="tp-1")], "nothing to rule on"),
                ("a loss as a kill", [dict(good, ruling="kill")], "can't be ruled one")):
            with self.subTest(name=name):
                self.write(report, "rulings.json", data)
                starts = self.starts
                with self.assertRaisesRegex(LayoutError, re.escape(why)):
                    brc_diag.reread(report["out"])
                with self.assertRaisesRegex(LayoutError, re.escape(why)):
                    self.diag(resume=Path(report["out"]))
                self.assertEqual(self.starts, starts)

    def test_marks_that_can_never_make_it_a_no_are_said_to(self):
        """Ten losses to look at: a person can only find that the sets wait, or that nobody knows."""
        for plays, never in (({("brc-karsh", s): "reset" for s in range(1, 11)}, True),
                             ({("brc-karsh", s): "reset" for s in (1, 2, 3)}, False)):
            with self.subTest(never=never):
                self.realm.plays = plays
                report = self.diag(only=("karsh",))
                self.assertEqual(self.boss(report, "karsh")["sets_wait"], "undecided")
                self.assertEqual("no ruling makes it a no" in " ".join(report["open"]), never)

    def test_a_ruling_on_a_try_the_guard_paused_is_refused(self):
        self.realm.plays = {("brc-karsh", 1): "reset"}
        report = self.diag(only=("karsh",))
        self.rule(report, "karsh", s1="lost")
        self.write(report, "guard-void.json", dict(void=[dict(tries=[dict(plan="tp-1", set="karsh", seed=1)])]))
        with self.assertRaisesRegex(LayoutError, "plan tp-1 is void"):
            brc_diag.reread(report["out"])

    def test_the_sets_need_not_wait_only_when_nothing_is_open(self):
        """Every try of every boss settled, the follower check passed, and no fault to fix."""
        self.realm.plays = {("brc-karsh", 5): "reset"}
        report = self.diag()  # 4 kills: no ruling could change the answer, and one is still needed
        self.assertEqual((report["sets_wait"], report["open"]),
                         ("undecided", ["Karsh, kills 4 of 5 real pulls so far: 1 to rule on (seed 5)"]))
        self.assertIn("(kills 4 of 5, by how they are ruled); stopped by: 4 kills; undecided", brc_diag.text(report))
        self.rule(report, "karsh", s5="lost")
        report = brc_diag.reread(report["out"])
        self.assertEqual((report["sets_wait"], report["open"]), ("no", []))
        for name, change, said in (
                ("no follower check", dict(only=FIVE), "the follower check has not run"),
                ("one boss left", dict(only=[n for n in PARTS if n != "beauty"]),
                 "Beauty, kills 0 of 0 real pulls so far: no try at seeds 1, 2, 3, 4, 5"),
                ("a fault", dict(plays={("brc-beauty", 5): "crash"}), "faults to fix first: 1"),
                ("a check that failed", dict(shut=SHUT[0]), "the follower check reads not passed"),
                ("two that died on their way", dict(plays={("brc-beauty", s): "trash" for s in (4, 5)}),
                 "Beauty, kills 3 of 3 real pulls so far: 2 to rule on (seeds 4, 5); stopped early, two disturbed "
                 "tries (seeds 4, 5"),
                ("marks that could change it", dict(plays={("brc-karsh", s): "reset" for s in (2, 3, 4)}),
                 "Karsh, kills 2 to 3 of 5 real pulls so far: 3 to rule on (seeds 2, 3, 4)")):
            with self.subTest(name=name):
                self.realm.plays, self.shut = change.get("plays", {}), change.get("shut")
                report = self.diag(only=change.get("only"))
                self.assertEqual(report["sets_wait"], "undecided")
                self.assertIn(said, " ".join(report["open"]))
                self.assertEqual("The follower check did not pass (opened)" in report["faults_first"], bool(self.shut))
                self.assertIn(f"  open: {report['open'][0]}\n", brc_diag.text(report))

    def test_a_try_that_is_neither_a_kill_nor_a_loss_waits_for_a_person(self):
        """It spends its seed. What a person made of it is shown as ruled, with the reason."""
        for play, reads in (("starting", "harness fault"), ("setup", "harness fault"), ("hang", "harness fault"),
                            ("noraz", "harness fault"), ("abort", "harness fault")):
            with self.subTest(play=play):
                self.realm.plays = {**{("brc-obsidius", s): "wipe" for s in (1, 2)}, ("brc-obsidius", 3): play}
                self.realm.sent.clear()
                report = self.diag()
                self.assertEqual([seed for token, seed in self.ran() if token == "brc-obsidius"], [1, 2, 3, 4, 5, 6])
                self.assertEqual((report["sets_wait"], report["open"]), (
                    "undecided", ["Obsidius, kills 2 to 3 of 5 real pulls so far: 1 to rule on (seed 3)"]))
                found = self.boss(report, "obsidius")["tries"][2]
                self.assertEqual(found["verdict"], f"{reads}, to look at")
                self.assertIn(f"seed 3 (plan {found['plan']})", brc_diag.text(report))
                for ruling, answer in (("lost", "yes"), ("none", "no")):
                    self.rule(report, "obsidius", s3=ruling)
                    again = brc_diag.reread(report["out"])
                    self.assertEqual((again["sets_wait"], again["open"]), (answer, []))
                    self.assertEqual(self.verdicts(again, "obsidius")[2], f"ruled {ruling}")
                    told = brc_diag.text(again)
                    self.assertIn(f"seed 3 (plan {found['plan']}), ruled {ruling} by PM: read\n", told)
                    self.assertNotIn("to look at:", told)

    def test_a_party_that_died_on_its_way_waits_for_a_person_and_never_becomes_a_lost_pull(self):
        self.realm.plays = {("brc-obsidius", 3): "trash"}
        report = self.diag()
        self.assertEqual((report["sets_wait"], report["open"]), (
            "undecided", ["Obsidius, kills 4 of 4 real pulls so far: 1 to rule on (seed 3)"]))
        self.assertEqual(self.verdicts(report, "obsidius")[2],
                         "no pull: the party died on its way (Mad Prisoner), disturbed, to look at")
        self.rule(report, "obsidius", s3="disturbed")
        again = brc_diag.reread(report["out"])
        self.assertEqual((again["sets_wait"], again["open"], self.verdicts(again, "obsidius")[2]),
                         ("no", [], "ruled disturbed"))

    def test_a_fault_stays_to_be_fixed_when_its_try_is_ruled_on(self):
        self.realm.plays = {("brc-karsh", 5): "stall"}
        report = self.diag()
        plan = self.boss(report, "karsh")["tries"][4]["plan"]
        self.assertIn(f"seed 5 (plan {plan}): fault 1: no path, to look at\n", brc_diag.text(report))
        self.rule(report, "karsh", s5="none")
        again = brc_diag.reread(report["out"])
        self.assertEqual((again["sets_wait"], again["open"], self.verdicts(again, "karsh")[4]),
                         ("undecided", ["faults to fix first: 1"], "ruled none; fault 1: no path"))

    def test_a_lost_end_line_never_turns_a_yes_into_a_no(self):
        """Karsh wipes the party at seeds 1 to 3 and dies at 4 to 6, so the sets wait; but seed 2's end is lost."""
        for play, why in (("noend", "his pull has no end line"),
                          ("badend", "an unreadable line (dojo_brc_end: bad alive)")):
            with self.subTest(play=play):
                self.realm.plays = {**{("brc-karsh", s): "wipe" for s in (1, 3)}, ("brc-karsh", 2): play}
                report = self.diag()
                self.assertEqual((report["sets_wait"], report["open"]), (
                    "undecided", ["Karsh, kills 2 to 3 of 5 real pulls so far: 1 to rule on (seed 2)"]))
                told = brc_diag.text(report)
                plan = self.boss(report, "karsh")["tries"][1]["plan"]
                self.assertIn(f"seed 2 (plan {plan}), harness fault, to look at: {why}\n", told)
                self.assertRegex(told, r"(?m)^  2 +\| no data +\| no data +\| no data .*\| harness fault, to look at$")
                for ruling, answer, still in (("lost", "yes", []), ("none", "no", [])):
                    self.rule(report, "karsh", s2=ruling)
                    again = brc_diag.reread(report["out"])
                    self.assertEqual((again["sets_wait"], again["open"]), (answer, still))

    def test_whatever_else_is_open_keeps_the_answer_from_being_a_no(self):
        """All of these printed "no" and named nothing."""
        def warn():
            if self.realm.follow == "waiting" and "Something" not in (self.logs / "Errors.log").read_text("utf-8"):
                self.log("Errors.log", "Something nobody has read")
            self.realm.tick()
        start = ".dc test plan start brc-obsidius total=1 concurrent=1 level=82 ilvl=245 quality=epic seed=4"
        left = "Obsidius, kills 3 of 3 real pulls so far: no try at seeds 4, 5"
        for name, change, said, resumed in (
                ("an error", dict(lost={start: 1}), ("the session stopped on an error: ", left), "no"),
                ("a pause", dict(owner=[None] * 24 + ["the owner is online"]),
                 ("the session is paused: the owner is online", left), "no"),
                ("a world that did not stop", dict(stuck=True), ("RuntimeError: the world does not stop",), "no"),
                ("another spot", dict(follow=OTHER_SPOT),
                 ("the follower check ran at another spot than the registered one",), "undecided"),
                ("the follower's own mark", dict(poll=warn), ("the follower check has 1 mark to look at",),
                 "undecided")):
            with self.subTest(name=name):
                self.running, self.realm.lost, self.owner = False, change.get("lost", {}), change.get("owner", [])
                self.stuck, self.clock.on_sleep = change.get("stuck", False), change.get("poll", self.realm.tick)
                report = self.diag(follow=change.get("follow"))
                self.assertEqual((report["follower"]["verdict"], report["sets_wait"]), ("passed", "undecided"))
                for words in said:
                    self.assertIn(words, "\n".join(report["open"]))
                self.assertEqual(brc_diag.reread(report["out"])["open"], report["open"])
                self.stuck = self.running = False
                if change.get("stuck"):  # and a person has to say why
                    self.assert_hung(report["out"], "after Obsidius seed 5", only=None)
                again = self.diag(resume=Path(report["out"]), reason="a deadlock" if change.get("stuck") else None)
                self.assertEqual((again["sets_wait"], again["open"] == []), (resumed, resumed == "no"))

    def test_a_try_paused_after_the_session_is_open_until_its_seed_ran_again(self):
        report = self.diag()
        plan = self.boss(report, "karsh")["tries"][2]["plan"]
        tried = dict(plan=plan, set="karsh", seed=3)
        self.write(report, "guard-void.json", dict(void=[dict(reason="x", tries=[tried])]))
        again = brc_diag.reread(report["out"])
        self.assertEqual((again["sets_wait"], again["open"]),
                         ("undecided", ["Karsh, kills 4 of 4 real pulls so far: no try at seed 3"]))
        again = self.diag(resume=Path(report["out"]))
        self.assertEqual((again["sets_wait"], again["open"]), ("no", []))

    def test_a_yes_is_printed_beside_what_is_open(self):
        self.realm.plays = {("brc-karsh", s): "wipe" for s in (1, 2, 3)}
        self.owner = [None] * 4 + ["the owner is online"]
        report = self.diag(only=("follow", "karsh"))
        self.assertEqual((report["sets_wait"], report["waits_for"]), ("yes", ["Karsh, kills 0 of 3 real pulls"]))
        self.assertIn("Karsh, kills 0 of 3 real pulls so far: no try at seeds 4, 5", report["open"])
        self.assertIn("the session is paused: the owner is online", report["open"])

    # One part alone, and a session that goes on

    def test_one_part_alone_leaves_the_rest_for_a_resume(self):
        report = self.diag(only=("beauty",))
        self.assertEqual(self.ran(), [("brc-beauty", s) for s in range(1, 6)])
        self.assertEqual((report["finished"], report["left"]),
                         (False, ["romogg", "follow", "corla", "karsh", "obsidius"]))
        self.realm.sent.clear()
        again = self.diag(resume=Path(report["out"]))
        self.assertEqual((again["out"], again["finished"], len(self.ran())), (report["out"], True, 21))
        self.assertNotIn("brc-beauty", [token for token, _ in self.ran()])

    def test_the_owner_coming_online_pauses_the_session_and_a_resume_runs_what_is_left(self):
        self.owner = [None, None, "the owner is online"]
        report = self.diag()
        self.assertEqual((report["paused"], self.ran(), self.running), ("the owner is online", [("brc", 1), ("brc", 2)],
                                                                        False))
        self.assertIn("paused: the owner is online", brc_diag.text(brc_diag.reread(report["out"])))
        again = self.diag(resume=Path(report["out"]))
        self.assertEqual((again["finished"], len(self.ran())), (True, 26))
        self.assertEqual(len(set(self.ran())), 25)  # brc-karsh seed 1 twice: the follower's run and the try

    def test_an_owner_online_from_the_start_boots_nothing(self):
        self.owner = ["the owner is online"]
        report = self.diag()
        self.assertEqual((report["paused"], self.starts, self.ran()), ("the owner is online", 0, []))

    def killed(self, when, **kw):
        """Run until `when()` holds after a poll, then die as a hard kill does: state.json as it stood, no log kept."""
        snap = {}

        def poll():
            self.realm.tick()
            if when():
                [out] = (self.root / "data/runs").iterdir()
                snap.update(out=out, state=(out / "state.json").read_bytes())
                raise Killed()
        self.clock.on_sleep = poll
        with self.assertRaises(Killed):
            brc_diag.run(self.layout, log=lambda _: None, **kw)
        self.clock.on_sleep = self.realm.tick
        (snap["out"] / "state.json").write_bytes(snap["state"])
        for kept in snap["out"].rglob("*"):
            if kept.is_file() and kept.name != "state.json" and not kept.name.startswith("boot-"):
                kept.unlink()
        return snap["out"]

    def test_a_run_the_runner_died_in_never_runs_again(self):
        out = self.killed(lambda: self.realm.plans.get("tp-2", {}).get("polls") == 1, only=("karsh",))
        report = self.diag(resume=out, only=("karsh",))
        self.assertEqual([s for _, s in self.ran()], [1, 2, 3, 4, 5])
        self.assertEqual(self.verdicts(report, "karsh"),
                         ["kill", "harness fault, to look at", "kill", "kill", "kill"])
        self.assertEqual(self.boss(report, "karsh")["tries"][1]["harness"], ["cut off before its result"])

    def test_a_pull_that_ended_before_the_runner_died_is_read(self):
        """Rom'ogg's run has no record before the runner stops it, so a person says whether the line stands."""
        out = self.killed(lambda: self.realm.plans.get("tp-2", {}).get("killed"), only=("romogg",))
        report = self.diag(resume=out, only=("romogg",))
        self.assertEqual([s for _, s in self.ran()], [1, 2, 3, 4, 5])
        self.assertEqual(self.verdicts(report, "romogg"), ["kill", "to look at", *["kill"] * 3])
        self.rule(report, "romogg", s2="kill")
        self.assertEqual(self.boss(brc_diag.reread(out), "romogg")["kills"], 5)

    def test_the_report_alone_refuses_a_run_that_is_not_settled(self):
        out = self.killed(lambda: self.realm.plans.get("tp-2", {}).get("polls") == 1, only=("karsh",))
        with self.assertRaisesRegex(LayoutError, "not settled.*world-stop.*--resume"):
            brc_diag.reread(out)
        path = Path(self.diag(only=("karsh",))["out"]) / "state.json"
        settled = json.loads(path.read_text(encoding="utf-8"))
        for name, change in (("a plan not launched", dict(inflight=settled["runs"][0])),
                             ("a run without its result", dict(runs=[dict(settled["runs"][0], pending=True)])),
                             ("a session whose logs are not kept", dict(sessions=[
                                 {k: v for k, v in settled["sessions"][0].items() if k != "native_logs"}]))):
            with self.subTest(name=name), self.assertRaisesRegex(LayoutError, "not settled"):
                path.write_text(json.dumps(settled | change), encoding="utf-8")
                brc_diag.reread(path.parent)

    def test_the_report_alone_reads_another_build_s_diagnosis_and_nothing_else(self):
        report = self.diag(only=("karsh",))
        self.source = dict(source="other")
        self.assertEqual(self.boss(brc_diag.reread(Path(report["out"])), "karsh")["kills"], 5)
        other = self.root / "data/runs/x-brc-sets-1"
        other.mkdir()
        for data in (dict(kind="dojo-brc-sets"), None):
            with self.subTest(data=data), self.assertRaisesRegex(LayoutError, "x-brc-sets-1"):
                if data:
                    (other / "state.json").write_text(json.dumps(data), encoding="utf-8")
                else:
                    (other / "state.json").unlink()
                brc_diag.reread(other)

    def test_a_run_whose_record_came_before_the_runner_died_is_read(self):
        out = self.killed(lambda: self.realm.plans.get("tp-2", {}).get("over"), only=("karsh",))
        self.assertEqual(self.verdicts(self.diag(resume=out, only=("karsh",)), "karsh"), ["kill"] * 5)
        self.assertEqual([s for _, s in self.ran()], [1, 2, 3, 4, 5])

    def test_a_group_dressed_otherwise_stops_the_diagnosis_as_a_harness_fault(self):
        """PM 2026-12-25: every group until then wore blue gear, item level 196."""
        self.wear = {"tp-2": (196.0, 193.0)}
        report = self.diag(only=("karsh",))
        self.assertIn("average 196.0, more than 15 below the 245", report.get("error", ""))
        self.assertEqual([s for _, s in self.ran()], [1, 2])
        self.assertEqual(self.verdicts(report, "karsh"), ["kill", "harness fault, to look at"])
        shown = self.boss(report, "karsh")["tries"][1]
        self.assertRegex(str(shown.get("harness")), "average 196.0")
        self.assertEqual(shown["result"], "kill")  # ruled out whatever its end, which the report names

    def test_every_try_keeps_what_its_group_wore(self):
        self.wear = {"tp-2": (240.0, 233.0)}
        report = self.diag(only=("karsh",))
        state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([(r.get("gear") or {}).get("average") for r in state["runs"]],
                         [238.0, 240.0, 238.0, 238.0, 238.0])

    def test_a_try_under_other_rest_settings_stops_the_diagnosis_as_a_harness_fault(self):
        """PM 2026-12-25 03:08: from the next build on every group drinks up to 65 % mana."""
        self.realm.rested = {"tp-2": dict(settings=dict(restManaPct=0, restHealthPct=0, smartRest=False))}
        report = self.diag(only=("karsh",))
        self.assertIn("restManaPct 0, not 65", report.get("error", ""))
        self.assertEqual([s for _, s in self.ran()], [1, 2])
        self.assertEqual(self.verdicts(report, "karsh"), ["kill", "harness fault, to look at"])
        shown = self.boss(report, "karsh")["tries"][1]
        self.assertRegex(str(shown.get("harness")), "restManaPct 0, not 65")
        self.assertEqual(shown["result"], "kill")

    def test_gear_and_settings_that_are_both_wrong_are_named_together(self):
        self.wear = {"tp-2": (196.0, 193.0)}
        self.realm.rested = {"tp-2": dict(settings=dict(restManaPct=0, restHealthPct=0, smartRest=False))}
        report = self.diag(only=("karsh",))
        for said in (report.get("error", ""), str(self.boss(report, "karsh")["tries"][1].get("harness"))):
            self.assertIn("average 196.0", said)
            self.assertIn("restManaPct 0, not 65", said)

    def test_the_report_names_the_rest_settings_its_tries_had(self):
        report = self.diag(only=("karsh",))
        self.assertEqual(report.get("settings"), rest.GATE)
        self.assertIn("Rest settings: restManaPct 65, restHealthPct 0, smartRest False, pauseGraceS 60\n",
                      brc_diag.text(report))

    def test_a_diagnosis_begun_before_the_settings_were_measured_takes_no_new_try_and_is_still_read(self):
        out = Path(self.diag(only=("karsh",))["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state.pop("settings", None), rest.GATE)
        for run in state["runs"]:
            run["record"].pop("settings", None)
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        report = brc_diag.reread(out)
        self.assertEqual(self.verdicts(report, "karsh"), ["kill"] * 5)
        self.assertEqual(report.get("settings"), "not measured")
        self.assertIn("Rest settings: not measured\n", brc_diag.text(report))
        with self.assertRaisesRegex(LayoutError, "rest settings"):
            self.diag(resume=out)

    def test_a_diagnosis_begun_in_blue_gear_takes_no_new_try_and_is_still_read(self):
        out = Path(self.diag(only=("karsh",))["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        state.pop("quality", None)
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.assertEqual(self.verdicts(brc_diag.reread(out), "karsh"), ["kill"] * 5)
        with self.assertRaisesRegex(LayoutError, "quality"):
            self.diag(resume=out)

    def test_a_resume_refuses_another_build_another_cap_and_another_kind_of_run(self):
        report = self.diag(only=("karsh",))
        out = Path(report["out"])
        for other in (dict(source="other"), dict(source="abc", judge="c" * 40)):
            self.source = other
            with self.assertRaisesRegex(LayoutError, "another build's or another commit's"):
                brc_diag.run(self.layout, resume=out, log=lambda _: None)
        self.source = dict(source="abc")
        (self.root / "configs/worldserver.conf").write_text("MaxPlayerLevel = 80\n", encoding="utf-8")
        with self.assertRaisesRegex(LayoutError, "cap"):
            brc_diag.run(self.layout, resume=out, log=lambda _: None)
        other = self.root / "data/runs/x-brc-sets-1"
        other.mkdir()
        (other / "state.json").write_text(json.dumps(dict(kind="dojo-brc-sets", source=self.source)), encoding="utf-8")
        with self.assertRaisesRegex(LayoutError, "no diagnosis"):
            brc_diag.run(self.layout, resume=other, log=lambda _: None)

    def test_the_report_has_each_table_s_checksum_and_a_resume_on_other_rows_is_refused_before_a_boot(self):
        report = self.diag(only=("karsh",))
        self.assertEqual(report.get("rows"), self.rows)
        self.assertEqual(brc_diag.reread(Path(report["out"])).get("rows"), self.rows)
        boots, self.rows["creature"] = self.starts, "9"
        with self.assertRaisesRegex(LayoutError, "its rows changed"):
            brc_diag.run(self.layout, resume=Path(report["out"]), only=("corla",), log=lambda _: None)
        self.assertEqual(self.starts, boots)

    def test_a_second_boot_on_other_rows_is_refused_by_the_table_s_name(self):
        self.pause("tp-1")  # a held try is the one end of a world that boots the next in the same call
        self.realm.plays[("brc-karsh", 1)] = "crash"
        boot = self.realm.boot

        def changed():
            boot()
            self.rows["creature"] = "9"  # by a person, while the first world runs
        self.realm.boot = changed
        report = self.diag(only=("karsh",))
        self.assertEqual(self.starts, 1)
        self.assertIn("rows of the dojo world changed since the run began: creature", report["error"])

    # What it refuses

    def test_any_number_but_one_at_once_is_refused_with_the_reason(self):
        for n in (0, 2, 4):
            with self.subTest(n=n), self.assertRaisesRegex(LayoutError, "N = 1.*name no instance"):
                brc_diag.run(self.layout, at_once=n, log=lambda _: None)
        self.assertEqual((self.starts, list((self.root / "data/runs").iterdir())), (0, []))

    def test_a_pool_that_cannot_fill_a_party_is_refused_before_any_plan(self):
        self.pool = {**self.pool, 11: 1}
        report = self.diag()
        self.assertIn("class 11: 1", report.get("error", ""))
        self.assertEqual((self.ran(), self.running), ([], False))

    def test_the_sets_own_checks_come_first(self):
        self.running = True
        with self.assertRaisesRegex(Exception, "stopped dedicated dojo realm"):
            brc_diag.run(self.layout, log=lambda _: None)
        self.running, self.layout.rules_overlay = False, "stock"
        with self.assertRaisesRegex(LayoutError, "overlay"):
            brc_diag.run(self.layout, log=lambda _: None)

    # The report, and who may never read it

    def test_both_forms_say_on_their_first_line_that_no_gate_may_read_them(self):
        out = Path(self.diag(only=("karsh",))["out"])
        for name in ("diag-report.json", "diag-report.txt"):
            with self.subTest(name=name):
                self.assertTrue((out / name).is_file())
                first = (out / name).read_text(encoding="utf-8").splitlines()[0]
                self.assertRegex(first, "diagnosis.*no gate may read it")
        self.assertEqual(json.loads((out / "diag-report.json").read_text(encoding="utf-8"))["kind"], "dojo-brc-diag")

    def test_the_text_shows_each_try_and_no_data_for_no_reading(self):
        self.realm.plays = {("brc-karsh", 1): "reset", ("brc-karsh", 2): "stall"}
        report = self.diag(only=("karsh",))
        text = brc_diag.text(report)
        self.assertRegex(text, r"Karsh \(brc-karsh\): kills 3, lost pulls 0, disturbed 0, faults 1, harness faults 0, "
                               r"to look at 2 \(kills 3 of 5, by how they are ruled\); stopped by: 3 kills; undecided")
        self.assertRegex(text, r"(?m)^  3 +\| kill +\| 90\.0 s \| 1\.5% +\| 4 +\| 45\.0 s t by 39980 \(melee\) +\| "
                               r"cleave_nontank 0, reheat_stacks 3,5 \| yes +\| kill$")
        self.assertRegex(text, r"seed 1 \(plan tp-1\), to look at: he left the fight with 4 alive")
        self.assertRegex(text, r"seed 2, dungeon-clear: result stalled_timeout, reason stalled for over 120s: Can't")
        self.realm.plays = {}
        with patch.dict(OWN, karsh=made(KARSH, cleave_nontank="na")):
            text = brc_diag.text(self.diag(only=("karsh",)))
        self.assertIn("cleave_nontank no data", text)
        self.assertIn("stopped by: 5 kills; for him the sets need not wait\n", text)

    def test_no_judge_and_no_set_ever_picks_the_diagnosis_up(self):
        out = Path(self.diag()["out"])
        report = json.loads((out / "diag-report.json").read_text(encoding="utf-8")) if out.is_dir() else {}
        self.assertEqual(len(report.get("bosses", [])), 5)
        self.assertFalse({"gates", "ok", "stimuli"} & set(report))
        self.assertFalse((out / "report.json").exists())
        self.assertIsNone(sets.stim_report(self.layout, sets.BRC, self.source))
        self.assertEqual(sets.attempts(self.layout, sets.BRC, self.root / "data/runs/none", self.source), [])
        for table in sets.TABLES.values():
            with self.subTest(table=table.key), self.assertRaisesRegex(LayoutError, "no .* sets"):
                sets.rejudge(self.layout, table, out)
        with self.assertRaisesRegex(LayoutError, "another dungeon's"):
            sets.run(self.layout, sets.BRC, resume=out, log=lambda _: None)


class CliTest(unittest.TestCase):
    @staticmethod
    def parse(*argv):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        return parser.parse_args(["realm", "--layout", "L", "diag", *argv])

    def call(self, *argv, **report):
        report = dict(diagnosis=brc_diag.NOTICE, out="o", finished=True, left=[], sets_wait="no", waits_for=[], open=[],
                      voids=[], faults_first=[], follower=None, follower_before=[], bosses=[], paused=None) | report
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(brc_diag, "run", return_value=report) as run, \
                patch.object(brc_diag, "reread", return_value=report) as self.reread, \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            code = cli.run(self.parse(*argv))
        return run, code, printed.getvalue()

    def test_it_runs_the_whole_session_or_the_parts_named(self):
        run, code, printed = self.call("--follow", "470", "-830.5", "126.5", "466")
        run.assert_called_once_with("layout", only=None, resume=None, follow=[470.0, -830.5, 126.5, 466.0],
                                    follow_again=False, at_once=1, reason=None)
        self.assertEqual((code, printed.splitlines()[:1]), (0, [brc_diag.NOTICE]))
        run, _, _ = self.call("--only", "karsh", "--resume", "D", "--at-once", "3")
        run.assert_called_once_with("layout", only=("karsh",), resume=Path("D"), follow=None, follow_again=False,
                                    at_once=3, reason=None)
        run, _, _ = self.call("--resume", "D", "--follow-again")
        run.assert_called_once_with("layout", only=None, resume=Path("D"), follow=None, follow_again=True, at_once=1,
                                    reason=None)

    def test_a_reason_goes_with_a_resume_alone(self):
        run, _, printed = self.call("--resume", "D", "--reason", "a stack overflow", world_ended=[
            dict(when="under Karsh seed 2", log="s1/Server.log", reason="a stack overflow")])
        run.assert_called_once_with("layout", only=None, resume=Path("D"), follow=None, follow_again=False, at_once=1,
                                    reason="a stack overflow")
        self.assertIn("The world ended by itself under Karsh seed 2: a stack overflow (s1/Server.log)\n", printed)
        for more in ((), ("--report", "D")):  # a report runs nothing, so it would drop the reason unread
            with self.subTest(more=more), contextlib.redirect_stderr(io.StringIO()) as told:
                run, code, _ = self.call("--reason", "why", *more)
                self.assertEqual((run.called, self.reread.called, code), (False, False, 1))
                self.assertIn("--reason", told.getvalue())

    def test_a_session_with_something_left_or_an_error_returns_1(self):
        self.assertEqual(self.call(finished=False, left=["karsh"])[1], 1)
        self.assertEqual(self.call("--only", "karsh", finished=False, left=["corla"])[1], 0)
        self.assertEqual(self.call("--only", "karsh", finished=False, left=["corla"], error="x")[1], 1)

    def test_an_unknown_part_is_refused_by_the_parser(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.parse("--only", "raz")

    def test_the_report_alone_runs_nothing_and_takes_no_part(self):
        run, code, printed = self.call("--report", "D")
        self.reread.assert_called_once_with(Path("D"))
        self.assertEqual((run.called, code, printed.splitlines()[:1]), (False, 0, [brc_diag.NOTICE]))
        for more in (("--only", "karsh"), ("--follow", "1", "2", "3", "4"), ("--follow-again",)):
            with self.subTest(more=more), contextlib.redirect_stderr(io.StringIO()) as told:
                run, code, _ = self.call("--report", "D", *more)
                self.assertEqual((run.called, self.reread.called, code), (False, False, 1))
                self.assertIn("--report", told.getvalue())
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.parse("--report", "D", "--resume", "D")

    def test_the_help_names_the_registered_spot_and_how_to_end_a_world_left_running(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()) as told:
            self.parse("--help")
        said = " ".join(told.getvalue().split())
        self.assertIn("493.33 821.6 116.45 450", said)
        self.assertRegex(said, "killed leaves its world running: `realm world-stop` ends it")


if __name__ == "__main__":
    unittest.main()
