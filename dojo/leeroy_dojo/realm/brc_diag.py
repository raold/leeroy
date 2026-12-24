"""`realm diag`: the Blackrock Caverns diagnosis, a few tries at each boss on a stopped dojo realm. It is never a gate.

The session, in order (PARTS), every party at level 82, ilvl 245:

    romogg    `brc` from the entrance, each run ended at Rom'ogg's first dojo_brc_end line
    follow    one `brc-karsh` run, seed 1, outside the tries: does a follower set down above the landing walk back?
    corla, karsh, beauty, obsidius    dungeon-clear's later starts brc-corla, brc-karsh, brc-beauty, brc-obsidius

Each try is a one-run plan of `realm sets`' run_one, one party at a time, behind the sets' own checks and boots. The
rules of a boss are plain functions over its tries (Try):

    real pull    the party fought the boss, and the try has no fault and no harness fault
    next_seed    seeds 1-5, then 6-10 in order until 3 kills or 3 lost pulls; seeds that run out first are undecided
    early_stop   the first two tries end in the same fault 1, or two harness faults come in a row
    sets_wait    the sets wait when a boss is killed in 2 or fewer of its first 5 real pulls

Nothing is run again but a plan that never launched. The runner names fault 1 (no path, a stall, a boss never fought)
and fault 5 (the server went down, a script's error). Faults 2 to 4 need a person: it lists what speaks for one and
marks the try "to look at". Such a try counts neither way until it is ruled on: the extra seeds go on without it, and
the sets' wait is undecided where the ruling could change it.

A run's lines are those with its instance id. `na` and `invalid` are no reading (None, shown as "no data"), never 0. A
later start must show its own dojo_brc_stage line, or the try is a harness fault; a run from the entrance that shows one
stops the session.

The run's directory is `<data>/runs/<stamp>-brc-diag-<id>`: state.json, each session's logs, diag-report.json and
diag-report.txt. It holds no report.json and no gates, and its name and kind are neither the sets' nor a stimulus's."""

from __future__ import annotations

import json
import math
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field, replace
from itertools import product
from pathlib import Path

from . import brc, gates, mysql, presence, sets, world
from .layout import LayoutError
from .ra import RaError

NOTICE = "This is a diagnosis, not a gate: no gate may read it."
KIND = "dojo-brc-diag"
LABEL = "BRC diagnosis"
TABLE = replace(sets.BRC, label=LABEL)  # the sets' overlay and --sql-out files; its key is each part's
LEVEL, ILVL = 82, 245
ERRORS = ("error", "shutdown_error", "read_error")  # the report's keys for what went wrong

FIRST_SEEDS, LAST_SEED = 5, 10
ENOUGH = 3  # kills, or lost pulls, that end the extra seeds
REAL_PULLS, WAIT_KILLS = 5, 2  # the sets wait at WAIT_KILLS or fewer kills in the first REAL_PULLS real pulls
RAZ_AT_OBSIDIUS = 2
NEAR_MS, NEAR_YD, PARTY = 30000, 100.0, 5
FOLLOW_YD, FOLLOW_JUMP_YD, FOLLOW_MS = 10.0, 15.0, 60000
FOLLOW_AT = (0.0, 0.0, 0.0, 0.0)

NO_PATH, STALL, NEVER_FOUGHT = "no path", "stall", "boss never fought"  # fault 1's kinds
PATHLESS = re.compile(r"can't (?:path to|reach)|dead-ends|no path|UNREACHABLE", re.IGNORECASE)
UNRAISED = re.compile(r"\bdied\b|\bresurrect")  # dungeon-clear's reasons to disable a run whose dead nobody raised
SCRIPT_ERROR = re.compile(r"script|SmartAI|CreatureAI|InstanceData", re.IGNORECASE)
SHUTDOWN = re.compile(r"Server (?:shutdown|restart)")
STAMP = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")
OPENED = re.compile(r"\[DC\] steep pass map=645 polys=(\d+) opened")
NOT_OPENED = re.compile(r"\[DC\] steep pass map=645 ")
REBUILT = re.compile(r"path rebuilt -> Karsh Steelbender\b.*\bcomplete=(true|false)")
FOLLOW_STATUS = re.compile(r"dojo brcfollow: state=(\w+) failure=(\w+)")

END = dict(pull="count1", boss="boss", result=("kill", "wipe", "reset", "lost", "unknown"), ms="count",
           boss_pct="rate|na", alive="count|na", raz="count")
STATE = dict(pull="count1", boss="boss", ms="count", at=("engage", "tick", "cast", "blow", "end"), boss_pct="rate|na")
DEATH = dict(at_ms="int", role=("t", "h", "d"), alive="count")
FOLLOW = dict(ms="count", yd="rate|na", moved="rate|na", past="flag", alive="flag",
              result=("walking", "pass", "teleported", "late", "died"))
# Each boss's own line: its hits that could have been avoided, and what is only counted (the design's section 4).
COUNTERS = {
    "romogg": ("dojo_brc_romogg", (), ("helpers", "chains", "chains_killed", "skull_begun", "skull_landed",
                                       "skull_hits", "chain_bots", "run_bots", "stuck_bots")),
    "karsh": ("dojo_brc_karsh", ("cleave_nontank",), ("reheat_stacks",)),
    "beauty": ("dojo_brc_beauty", ("splash_hits",), ("roar_fears", "charge_t", "charge_h", "charge_d")),
    "obsidius": ("dojo_brc_obsidius", ("twitchy_h", "twitchy_d", "veil_max_h", "veil_max_d"), ())}
# (boss, seconds, line, fields, what): fields that are all 0 or none though the pull lasted that long. The bosses'
# timers in mod-leeroy's BlackrockCaverns scripts, and a margin; the lava and plan times are the runner's own.
EXPECTED = (
    ("romogg", 45, "dojo_brc_romogg", ("chains",), "no Chains of Woe came"),
    ("romogg", 50, "dojo_brc_romogg", ("skull_begun",), "no Skullcracker came"),
    ("corla", 30, "dojo_brc_mech", ("beam_plans",), "no bot planned for her beams"),
    ("karsh", 30, "dojo_brc_mech", ("karsh_plans",), "the tank never planned his way to the lava"),
    ("karsh", 60, "dojo_brc_karsh", ("reheat_stacks",), "his armour was never heated in the lava"),
    ("beauty", 30, "dojo_brc_beauty", ("charge_t", "charge_h", "charge_d"), "no Berserker Charge hit"),
    ("beauty", 50, "dojo_brc_beauty", ("roar_fears",), "no Terrifying Roar landed"))
KILL_EXPECTED = (  # counted in a kill's pull alone
    ("obsidius", "dojo_brc_mech", ("obsidius_69",), "no Transformation at 69%"),
    ("obsidius", "dojo_brc_mech", ("obsidius_34",), "no Transformation at 34%"))


@dataclass(frozen=True)
class Part:
    name: str  # as --only names it
    key: str  # dungeon-clear's token; "brc" starts at the entrance
    boss: str  # as the dojo's lines name him
    label: str

    @property
    def later(self) -> bool:
        return self.key != "brc"


FOLLOWER = Part("follow", "brc-karsh", "karsh", "The follower check")
PARTS = (Part("romogg", "brc", "romogg", "Rom'ogg"), FOLLOWER, Part("corla", "brc-corla", "corla", "Corla"),
         Part("karsh", "brc-karsh", "karsh", "Karsh"), Part("beauty", "brc-beauty", "beauty", "Beauty"),
         Part("obsidius", "brc-obsidius", "obsidius", "Obsidius"))
NAMES = tuple(part.name for part in PARTS)


# The rules, over one boss's tries in seed order


@dataclass
class Try:
    seed: int
    pull: str | None = None  # "kill" or "lost", as the boss's first pull ended; None when the party never fought him
    fault1: str | None = None  # NO_PATH, STALL or NEVER_FOUGHT
    fault5: str | None = None  # the server went down, or a script logged an error
    harness: list[str] = field(default_factory=list)
    look: list[str] = field(default_factory=list)  # what speaks for a fault 2, 3 or 4: a person rules on it
    ruling: dict | None = None
    died: str | None = None
    cut: bool = False
    entrance_stage: bool = False  # a run from the entrance that shows a later start's line
    shown: dict = field(default_factory=dict)  # the table's other readings

    @property
    def clean(self) -> bool:
        return self.pull is not None and not (self.fault1 or self.fault5 or self.harness)

    @property
    def real(self) -> bool:
        return self.clean and not self.look

    @property
    def open(self) -> bool:
        return self.clean and bool(self.look)


def counts(tries) -> tuple[int, int]:
    """The real pulls' kills and lost pulls."""
    real = [t.pull for t in tries if t.real]
    return real.count("kill"), real.count("lost")


def kills_range(tries) -> tuple[int, int, int] | None:
    return None


def early_stop(tries) -> str | None:
    """Why a hopeless boss stops, or None."""
    first = [None if t.harness else t.fault1 for t in tries[:2]]
    if len(first) == 2 and first[0] and first[0] == first[1]:
        return f"its first two tries ended in the same fault 1 ({first[0]})"
    for a, b in zip(tries, tries[1:]):
        if a.harness and b.harness:
            return f"two harness faults in a row (seeds {a.seed} and {b.seed})"
    return None


def stopped(tries) -> str | None:
    """Why no more seeds of the boss run, or None."""
    if why := early_stop(tries):
        return why
    if len(tries) < FIRST_SEEDS:
        return None
    kills, lost = counts(tries)
    if kills >= ENOUGH:
        return f"{kills} kills"
    if lost >= ENOUGH:
        return f"{lost} lost pulls"
    return "the seeds ran out: undecided" if len(tries) >= LAST_SEED else None


def next_seed(tries) -> int | None:
    return None if stopped(tries) else len(tries) + 1


def sets_wait(tries) -> bool | None:
    """Whether the sets wait for this boss; None while his real pulls, or a ruling on a try to look at, could still
    decide it either way."""
    unruled = [t for t in tries if t.open]
    answers = set()
    for ruled in product((True, False), repeat=len(unruled)):
        real = {id(t) for t, counted in zip(unruled, ruled) if counted}
        first = [t.pull for t in tries if t.real or id(t) in real][:REAL_PULLS]
        kills = first.count("kill")
        answers.add(False if kills > WAIT_KILLS else True if len(first) - kills >= REAL_PULLS - WAIT_KILLS else None)
    return answers.pop() if len(answers) == 1 else None


# Reading a run


def own_lines(lines, instance: int | None) -> list[str]:
    mine = re.compile(rf"\binstance={instance}(?!\S)")
    return [] if instance is None else [line for line in lines if mine.search(line)]


def running_instance(dc_lines, run: str) -> int | None:
    """The instance dungeon-clear's log names for a run, once its party stands in it."""
    named = re.compile(rf"TESTRUN {re.escape(run)} running: instance (\d+) ")
    return next((int(m.group(1)) for line in dc_lines if (m := named.search(line))), None)


def _typed(fields: dict, schema: dict, tag: str) -> dict:
    return gates.typed({k: "na" if v == "invalid" else v for k, v in fields.items()}, schema, tag, brc.BOSSES)


def _pull_lines(lines, tag: str, boss: str, pull: int) -> list[dict]:
    return [f for f in gates.raw(lines, tag) if f.get("boss", boss) == boss and f.get("pull") == str(pull)]


def _ends(lines, boss: str) -> list[dict]:
    ends = gates.raw(lines, "dojo_brc_end")
    if any(f.get("boss") not in brc.BOSSES for f in ends):
        raise gates.Malformed("dojo_brc_end: bad boss")
    return [_typed(f, END, "dojo_brc_end") for f in ends if f["boss"] == boss]


def _number(text: str) -> float | None:
    if text in ("na", "invalid"):
        return None
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", text):
        raise gates.Malformed("dojo_brc_state: bad m")
    return float(text)


def members(text: str) -> list[dict]:
    """A state line's `m`: guid/role/health/mana/yards/z/rooted/target of each member. A dead one shows 0 health."""
    out = []
    for member in [] if text == "none" else text.split(";"):
        fields = member.split("/")
        if len(fields) != 8 or fields[1] not in ("t", "h", "d"):
            raise gates.Malformed("dojo_brc_state: bad m")
        out.append(dict(guid=fields[0], role=fields[1], hp=_number(fields[2]), mana=_number(fields[3]),
                        yd=_number(fields[4]), z=_number(fields[5]), rooted=fields[6] == "1", on=fields[7]))
    return out


def states(lines, boss: str, pull: int) -> list[dict]:
    return [dict(_typed(f, STATE, "dojo_brc_state"), members=members(f.get("m", "")))
            for f in _pull_lines(lines, "dojo_brc_state", boss, pull)]


def near_early(readings) -> bool | None:
    """Whether each living member was within NEAR_YD of the boss at some moment of his pull's first NEAR_MS; None when a
    member's readings do not say."""
    near, far, unread, seen = set(), set(), set(), set()
    for m in (m for s in readings if s["ms"] <= NEAR_MS for m in s["members"]):
        seen.add(m["guid"])
        if m["hp"] == 0:
            continue
        kind = unread if m["hp"] is None or m["yd"] is None else near if m["yd"] <= NEAR_YD else far
        kind.add(m["guid"])
    if far - near - unread:
        return False
    return None if unread - near or len(seen) < PARTY else True


def first_death(lines, boss: str, pull: int) -> dict | None:
    for f in _pull_lines(lines, "dojo_brc_death", boss, pull):
        read = _typed(f, DEATH, "dojo_brc_death")
        return dict(ms=read["at_ms"] if read["at_ms"] >= 0 else None, role=read["role"], killer=f.get("killer"),
                    blow=f.get("blow"), alive=read["alive"])
    return None


def _value(text: str | None):
    """A counter as the report shows it: a number, a list as written, or None for no reading."""
    if text is None or text in ("na", "invalid", ""):
        return None
    return int(text) if gates.COUNT.fullmatch(text) else text


def _counters(lines, tag: str, names, boss: str, pull: int) -> dict:
    """The named counters of the pull's line, or of the run's one mech line; None for each without a reading."""
    if not names:
        return {}
    found = gates.raw(lines, tag) if tag == "dojo_brc_mech" else _pull_lines(lines, tag, boss, pull)
    fields = found[0] if len(found) == 1 else {}
    return {name: _value(fields.get(name)) for name in names}


def chains(lines, pull: int) -> list[dict]:
    """How each of the pull's Chains of Woe ended. `cut_by=none` is a channel that ran out or one no hook could tell of,
    so it is never written as run out."""
    out = []
    for f in _pull_lines(lines, "dojo_brc_chain", "romogg", pull):
        cut = f.get("cut_by")
        out.append(dict(chain=_value(f.get("chain")), end=f.get("end_cause"),
                        cut_by="not known: it ran out, or no hook could tell" if cut == "none" else _value(cut),
                        heal_breaks=_value(f.get("heal_breaks"))))
    return out


def missing_mechanics(lines, boss: str, end: dict) -> list[str]:
    """What should have shown in a pull this long and did not. No reading is no evidence."""
    asked = [(tag, names, f"{what} in {end['ms'] / 1000:.0f} s") for who, after, tag, names, what in EXPECTED
             if who == boss and end["ms"] >= after * 1000]
    if end["result"] == "kill":
        asked += [(tag, names, what) for who, tag, names, what in KILL_EXPECTED if who == boss]
    return [what for tag, names, what in asked
            if all(v in (0, "none") for v in _counters(lines, tag, names, boss, end["pull"]).values())]


def _run_faults(part: Part, entry: dict, instance: int | None, named: set, mine: list[str]) -> list[str]:
    """The harness faults that need no pull to be seen. A server that went down explains a missing line or record."""
    if entry.get("setup_failed"):
        return ["the run's setup failed"]
    if entry.get("mismatch"):
        return [f"its record is not the seed's run: {entry['mismatch']}"]
    if entry.get("gone") and not mine:
        return []
    if entry["record"] is None and not entry.get("gone"):
        return ["it has no record: it was cut off, or its plan ended without one"]
    if len(named) > 1:
        return ["its record and dungeon-clear's log name two instances"]
    if instance is None:
        return ["no instance id"]
    if not mine:
        return ["none of its lines is in the log"]
    stages = [f.get("from") for f in gates.raw(mine, "dojo_brc_stage")]
    if part.later and stages != [part.key]:
        return ["no stage line" if not stages else f"its stage lines name {', '.join(map(str, stages))}"]
    if stages and not part.later:
        return ["a stage line in a run from the entrance"]
    return []


def _open_run(part: Part, entry: dict, server, dc) -> tuple[Try, int | None, list[str]]:
    """A run's try as far as no pull is needed, its instance and its own lines."""
    record = entry["record"] or {}
    named = {n for n in (record.get("instanceId"), running_instance(dc, entry["run"])) if n}
    instance = next(iter(named)) if len(named) == 1 else None
    mine = own_lines(server, instance)
    found = Try(seed=entry["seed"], harness=_run_faults(part, entry, instance, named, mine),
                fault5="the server went down" if entry.get("gone") else None,
                entrance_stage=not part.later and bool(gates.raw(mine, "dojo_brc_stage")))
    last = (record.get("statusTimeline") or [{}])[-1]
    found.shown = dict(session=entry["session"], instance=instance, result=None, ms=None, boss_pct=None, alive=None,
                       raz=None, first_death=None, avoidable={}, counted={},
                       dc=dict(result=record.get("result"), reason=record.get("failReason") or None,
                               last_status=": ".join(str(last[k]) for k in ("state", "detail") if last.get(k)) or None))
    return found, instance, mine


def _errors(found: Try, errors) -> None:
    """A script's error is fault 5; any other error or warning is a person's to read. `errors` holds the run's (line
    number, text) of Errors.log, None when the log was not kept."""
    if errors is None:
        found.look.append("Errors.log was not kept, so no script error can be ruled out")
        return
    told = [(n, bool(SCRIPT_ERROR.search(text))) for n, text in errors if text.strip() and not SHUTDOWN.search(text)]
    if scripts := [n for n, script in told if script]:
        found.fault5 = found.fault5 or f"a script logged an error (Errors.log line {', '.join(map(str, scripts))})"
    if others := [n for n, script in told if not script]:
        found.look.append(f"an error or warning that names no script (Errors.log line {', '.join(map(str, others))})")


def _fought(part: Part, entry: dict, found: Try, mine: list[str], ends: list[dict]) -> None:
    """The try's pull is the boss's first; later ones are only counted."""
    end, record = ends[0], entry["record"] or {}
    pull = end["pull"]
    found.pull = "kill" if end["result"] == "kill" else "lost"
    tag, avoidable, counted = COUNTERS.get(part.boss, ("", (), ()))
    found.shown.update(result=end["result"], ms=end["ms"], boss_pct=end["boss_pct"], alive=end["alive"], raz=end["raz"],
                       pull=pull, later_pulls=len(ends) - 1)
    readings = states(mine, part.boss, pull)
    found.shown.update(first_death=first_death(mine, part.boss, pull),
                       avoidable=_counters(mine, tag, avoidable, part.boss, pull),
                       counted=_counters(mine, tag, counted, part.boss, pull))
    if part.boss == "karsh":
        found.shown["near_30s"] = near_early(readings)
    if part.boss == "romogg":
        found.shown["chains"] = chains(mine, pull)
    if part.boss == "obsidius" and end["raz"] != RAZ_AT_OBSIDIUS:
        found.harness.append(f"the pull began without Raz (raz={end['raz']}, not {RAZ_AT_OBSIDIUS})")
    if end["result"] == "reset":
        last = [s for s in readings if s["at"] == "end"][-1:]
        yards = ", ".join("no data" if m["yd"] is None else f"{m['yd']:.0f} yd"
                          for s in last for m in s["members"] if m["hp"] != 0)
        found.look.append(f"he left the fight with {_say(end['alive'])} alive"
                          + (f", at {yards} from him" if yards else ""))
    elif end["result"] == "lost":
        found.look.append(f"the party left the fight with {_say(end['alive'])} alive")
    elif end["result"] == "unknown":
        found.look.append("nobody read who was alive as the pull ended")
    # Rom'ogg's run is stopped at his end line, before dungeon-clear need have counted him
    if end["result"] == "kill" and part.later and record.get("bossesKilled") == 0:
        found.look.append("he died, and dungeon-clear's record counts no boss killed")
    found.look += missing_mechanics(mine, part.boss, end)


def _not_fought(part: Part, entry: dict, found: Try, mine: list[str]) -> None:
    """A run without a pull that nothing else explains: fault 1, or a party that died on its way."""
    if any(f.get("boss") == part.boss for tag in ("dojo_brc_state", "dojo_brc_death") for f in gates.raw(mine, tag)):
        found.harness.append("his pull has no end line")
        return
    if entry.get("manual"):
        found.harness.append(f"stopped at the runner's own limit of {sets.HARD_CAP_S} s before a pull")
        return
    dc = found.shown["dc"]
    reason = dc["reason"] or ""
    if dc["result"] == "aborted":
        found.harness.append("dungeon-clear aborted the run before a pull")
    elif dc["result"] == "wipe" or (dc["result"] == "disabled" and UNRAISED.search(reason)):
        found.shown["died_on_the_way"] = True
    elif PATHLESS.search(reason):
        found.fault1 = NO_PATH
    else:
        found.fault1 = STALL if str(dc["result"]).startswith("stalled") else NEVER_FOUGHT


def read_try(part: Part, entry: dict, server, dc, errors) -> Try:
    """One try, from its state entry, its session's Server.log and DungeonClear.log and its own Errors.log lines."""
    found, _, mine = _open_run(part, entry, server, dc)
    _errors(found, errors)
    try:
        if ends := _ends(mine, part.boss):
            _fought(part, entry, found, mine, ends)
        elif not found.harness and not entry.get("gone"):
            _not_fought(part, entry, found, mine)
    except gates.Malformed as error:  # its message names fields alone
        found.harness.append(f"an unreadable line ({error})")
    return found


def _since(lines, stamp: str) -> list[str]:
    """DungeonClear.log is appended across worlds: the lines from this world's start on."""
    return [line for line in lines if (m := STAMP.match(line)) and m.group() >= stamp]


def _walked(mine: list[str]) -> tuple[bool | None, str]:
    read = [_typed(f, FOLLOW, "dojo_brc_follow") for f in gates.raw(mine, "dojo_brc_follow")]
    last = next((f for f in read if f["result"] != "walking"), None)
    if last is None:
        return None, f"{len(read)} readings, none of them a result"
    at = (f"{last['result']} at {last['ms'] / 1000:.1f} s, {_say(last['yd'], '{:.1f} yd')} from the tank, "
          + ("past" if last["past"] else "not past") + " the landing")
    if last["result"] != "pass":
        return False, at
    if last["yd"] is None or any(f["moved"] is None for f in read):
        return None, f"{at}; a reading is missing"
    # a late reading's yards are over all its seconds, as the dojo counts them
    jumped = any(f["moved"] > FOLLOW_JUMP_YD * max(1.0, (f["ms"] - before) / 1000)
                 for f, before in zip(read, [read[0]["ms"] - 1000] + [f["ms"] for f in read]))
    agrees = last["yd"] <= FOLLOW_YD and last["past"] and last["alive"] and last["ms"] <= FOLLOW_MS and not jumped
    return (True, at) if agrees else (None, f"{at}; its own numbers do not agree")


def read_follow(entry: dict, server, dc, errors, since: str, at=FOLLOW_AT) -> dict:
    """The follower check: the follower walked back, the run's first path to Karsh was complete, and dungeon-clear
    opened the landing in this world. All three pass, or it has not passed."""
    found, _, mine = _open_run(FOLLOWER, entry, server, dc)
    _errors(found, errors)
    try:
        walked, walk = _walked(mine)
    except gates.Malformed as error:
        walked, walk = None, f"an unreadable line ({error})"
    if walked is None and (ended := entry.get("follow")) not in (None, "done"):
        walk += f"; the command: {ended}"
    launched, span = re.compile(rf"TESTPLAN {re.escape(entry['plan'])} launched "), None
    ended = re.compile(rf"TESTRUN END {re.escape(entry['run'])} |TESTPLAN END {re.escape(entry['plan'])} ")
    for line in dc:
        if span is None:
            span = [] if launched.search(line) else None
        elif ended.search(line):
            break
        else:
            span.append(line)
    first = next((m.group(1) for line in span or () if (m := REBUILT.search(line))), None)
    opened = next((m.group(1) for line in _since(dc, since) if (m := OPENED.search(line))), None)
    refused = opened is None and any(NOT_OPENED.search(line) for line in server)
    checks = dict(walked=dict(ok=walked, detail=walk),
                  path=dict(ok=None if first is None else first == "true",
                            detail="no such line" if first is None else f"the first one says complete={first}"),
                  opened=dict(ok=True if opened else False if refused else None,
                              detail=f"{opened} polygons" if opened else "refused, see Server.log" if refused
                              else "no such line since the world's start"))
    answers = [check["ok"] for check in checks.values()]
    verdict = ("no data" if found.harness or found.fault5 else "not passed" if False in answers
               else "no data" if None in answers else "passed")
    return dict(verdict=verdict, start=FOLLOWER.key, seed=entry["seed"], harness=found.harness,
                faults=_faults(found), look=found.look, checks=checks, session=entry["session"],
                instance=found.shown["instance"], dc=found.shown["dc"])


# The report


def _say(value, form: str = "{}") -> str:
    return "no data" if value is None else form.format(value)


def _yes(value: bool | None, unknown: str = "no data") -> str:
    return unknown if value is None else "yes" if value else "no"


def _faults(t: Try) -> list[str]:
    return [f"fault {n}: {why}" for n, why in ((1, t.fault1), (5, t.fault5)) if why]


def verdict(t: Try) -> str:
    if t.harness:
        return "harness fault"
    if faults := _faults(t):
        return "; ".join(faults)
    if t.pull is None:
        return "no pull: the party died on its way" if t.shown.get("died_on_the_way") else "no pull"
    return "to look at" if t.look else "kill" if t.pull == "kill" else "lost pull"


def boss_report(part: Part, tries) -> dict:
    kills, lost = counts(tries)
    return dict(boss=part.boss, label=part.label, start=part.key, kills=kills, lost_pulls=lost,
                faults=[f"seed {t.seed}: {why}" for t in tries if not t.harness for why in _faults(t)],
                harness_faults=[t.seed for t in tries if t.harness], to_look_at=[t.seed for t in tries if t.look],
                stopped=stopped(tries), sets_wait=_yes(sets_wait(tries), "undecided"),
                tries=[dict(seed=t.seed, verdict=verdict(t), faults=_faults(t), harness=t.harness, look=t.look,
                            **t.shown) for t in tries])


def _cells(row: dict, boss: str) -> list[str]:
    fought = row["result"] is not None
    death = row["first_death"]
    if death is not None:
        at = _say(death["ms"] and death["ms"] / 1000, "{:.1f} s")
        died = f"{at} {death['role']} by {_say(death['killer'])} ({_say(death['blow'])})"
    else:
        died = "-" if not fought else "none" if row["result"] == "kill" else "no data"
    cells = [str(row["seed"]), row["result"] or "no pull", _say(row["ms"] / 1000, "{:.1f} s") if fought else "-",
             _say(row["boss_pct"], "{:.1f}%") if fought else "-", died,
             ", ".join(f"{k} {_say(v)}" for k, v in {**row["avoidable"], **row["counted"]}.items()) or "-"]
    if boss == "karsh":
        cells.append(_yes(row.get("near_30s")) if fought else "-")
    return cells + [row["verdict"]]


def _notes(row: dict) -> list[str]:
    at = f"seed {row['seed']}"
    notes = [f"{at}, harness fault: {why}" for why in row["harness"]]
    notes += [f"{at}, to look at: {why}" for why in row["look"]]
    if notes or row["faults"] or row["result"] is None:
        dc = row["dc"]
        notes.append(f"{at}, dungeon-clear: result {_say(dc['result'])}, reason {_say(dc['reason'])}, last status "
                     f"{_say(dc['last_status'])} ({row['session']}, instance {_say(row['instance'])})")
    notes += [f"{at}, chain {_say(c['chain'])}: {_say(c['end'])}"
              + ("" if c["end"] == "killed" else f", cut by {_say(c['cut_by'])}")
              + f", healer breaks {_say(c['heal_breaks'])}" for c in row.get("chains", ())]
    return notes


def text(report: dict) -> str:
    """The report for a reader. Its first line says what it is."""
    errors = [report[k] for k in ERRORS if k in report]
    state = (f"stopped on an error: {'; '.join(errors)}" if errors else
             f"paused: {report['paused']}" if report.get("paused") else
             "finished" if report["finished"] else "not finished")
    out = [report["diagnosis"], "", f"{LABEL}: {state} ({report['out']})"]
    if report["left"]:
        out.append(f"Left to run: {', '.join(report['left'])}")
    out.append(f"The sets wait: {report['sets_wait']}")
    if report["faults_first"]:
        out.append("Faults to fix before the sets run: " + "; ".join(report["faults_first"]))
    if (check := report["follower"]) is not None:
        out += ["", f"{FOLLOWER.label} ({check['start']}, seed {check['seed']}): {check['verdict']}"]
        out += [f"  {words}: {_yes(check['checks'][name]['ok'])} ({check['checks'][name]['detail']})" for name, words in
                (("walked", "the follower walked back to the tank"), ("path", "the first path to Karsh was complete"),
                 ("opened", "the landing was opened in this world"))]
        out += [f"  {why}" for why in [f"harness fault: {h}" for h in check["harness"]] + check["faults"]
                + [f"to look at: {look}" for look in check["look"]]]
    for boss in report["bosses"]:
        if not boss["tries"]:
            continue
        out += ["", f"{boss['label']} ({boss['start']}): kills {boss['kills']}, lost pulls {boss['lost_pulls']}, "
                    f"faults {len(boss['faults'])}, harness faults {len(boss['harness_faults'])}, to look at "
                    f"{len(boss['to_look_at'])}; stopped by: {boss['stopped'] or 'nothing yet'}; the sets wait: "
                    f"{boss['sets_wait']}"]
        head = ["seed", "end", "time", "boss health", "first death", "hits",
                *(["all within 100 yd by 30 s"] if boss["boss"] == "karsh" else []), "reads as"]
        table = [head] + [_cells(row, boss["boss"]) for row in boss["tries"]]
        wide = [max(len(cells[i]) for cells in table) for i in range(len(head))]
        out += ["  " + " | ".join(cell.ljust(w) for cell, w in zip(cells, wide)).rstrip() for cells in table]
        out += [f"  {note}" for row in boss["tries"] for note in _notes(row)]
    return "\n".join(out) + "\n"


def _write(out: Path, report: dict) -> None:
    """Both forms. The JSON's first line holds the notice too, so that nobody reads it as a gate's report."""
    body = json.dumps(report, indent=2).replace("{\n  ", "{", 1)
    (out / "diag-report.json").write_text(body, encoding="utf-8")
    (out / "diag-report.txt").write_text(text(report), encoding="utf-8")


# The session


def _keep_errors(layout, out: Path, session: dict) -> None:
    path = Path(layout.logs) / "Errors.log"
    if path.is_file() and path.stat().st_mtime >= session["started_at"]:
        shutil.copyfile(path, out / session["name"] / "Errors.log")


class Sessions(sets.Sessions):
    """The sets' sessions, which also keep Errors.log whole: some script errors are written nowhere else."""

    def end(self) -> None:
        session = self.live
        try:
            super().end()
        finally:
            if session is not None:
                _keep_errors(self.layout, self.out, session)


def _read(layout, out: Path, state: dict, live: str | None = None) -> tuple[dict[str, list[Try]], dict | None]:
    """Each boss's tries in seed order and the follower check, from the kept logs, and from the realm's own for the
    session `live`."""
    logs = {}
    for session in state["sessions"]:
        folder = Path(layout.logs) if session["name"] == live else out / session["name"]
        errors = folder / "Errors.log"
        since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(session["started_at"])))
        logs[session["name"]] = dict(server=sets._lines(folder / "Server.log"),
                                     dc=sets._lines(folder / "DungeonClear.log"), since=since,
                                     errors=sets._lines(errors) if errors.is_file() else None)
    tries, follower = {part.name: [] for part in PARTS if part is not FOLLOWER}, None
    for i, entry in enumerate(state["runs"]):
        log = logs[entry["session"]]
        part = next(part for part in PARTS if part.name == entry["part"])
        after = next((e["errors_from"] for e in state["runs"][i + 1:] if e["session"] == entry["session"]), None)
        errors = None if log["errors"] is None else list(enumerate(log["errors"], 1))[entry["errors_from"]:after]
        if part is FOLLOWER:
            follower = read_follow(entry, log["server"], log["dc"], errors, log["since"])
        else:
            tries[part.name].append(read_try(part, entry, log["server"], log["dc"], errors))
    return tries, follower


def _jobs(parts, tries: dict, follower) -> list[tuple[Part, int]]:
    """The next seed of every part with something left to run, in the session's order."""
    ahead = [(part, (1 if follower is None else None) if part is FOLLOWER else next_seed(tries[part.name]))
             for part in parts]
    return [(part, seed) for part, seed in ahead if seed is not None]


def _entrance_stage(tries: dict) -> str | None:
    seeds = [str(t.seed) for t in tries["romogg"] if t.entrance_stage]
    return (f"seed {', '.join(seeds)} began at the entrance and logged a later start's dojo_brc_stage line: the "
            "harness changes ordinary runs, so nothing more runs") if seeds else None


def _follow_step(layout, entry: dict, at) -> str | None:
    """One poll of the follower check: its start, then its state; a reason once the run is no longer needed."""
    try:
        with world.ra(layout) as client:
            if "follow" not in entry:
                reply = (client.command("dojo brcfollow start " + " ".join(f"{v:.2f}" for v in at)) or "").strip()
                known = reply in ("dojo brcfollow: started", "dojo brcfollow: busy")
                entry["follow"] = reply.split()[-1] if known else f"an unexpected answer ({len(reply)} chars)"
                return None if entry["follow"] == "started" else f"the follower check did not start: {entry['follow']}"
            reply = (client.command("dojo brcfollow status") or "").strip()
    except (RaError, OSError):
        if world.running(layout):
            raise
        return None  # the world went down: the next poll sees it
    if (found := FOLLOW_STATUS.fullmatch(reply)) is None:
        entry["follow"] = f"an unexpected answer ({len(reply)} chars)"
    else:
        entry["follow"] = found.group(1) + ("" if found.group(2) == "none" else f" {found.group(2)}")
        if found.group(1) not in ("done", "failed"):
            return None
    return f"the follower check is over: {entry['follow']}"


def _still_following(entry: dict) -> bool:
    """The dojo's check outlives its run, and would set down a follower of the next party: only a new world ends it."""
    return "follow" in entry and entry["follow"].split()[0] not in ("done", "failed")


def _until(layout, part: Part, entry: dict, at):
    """What ends a run before dungeon-clear does: Rom'ogg's first pull, and the follower check's result."""
    def until(plan, run) -> str | None:
        if part is FOLLOWER:
            return _follow_step(layout, entry, at)
        if part.later:
            return None
        mine = own_lines(sets._lines(Path(layout.logs) / "Server.log"),
                         running_instance(sets._lines(Path(layout.logs) / "DungeonClear.log"), run))
        if gates.raw(mine, "dojo_brc_stage"):
            return "a stage line in a run from the entrance"
        if any(f.get("boss") == part.boss for f in gates.raw(mine, "dojo_brc_end")):
            return "Rom'ogg's first pull is over"
        return None
    return until


def _settle(layout, out: Path, state: dict) -> None:
    """A run cut off before its result: its record if one came, a harness fault otherwise, and it never runs again. A
    plan cut off before its launch runs again."""
    if (cut := state["inflight"]) is not None:
        launch, _ = sets.plan_events(sets._dc_log(layout) + (out / cut["session"] / "DungeonClear.log",), cut["plan"])
        record = sets.find_record(layout, cut["plan"])
        if launch or record is not None:
            state["runs"].append(dict(cut, run=launch or record.get("runId") or "?", record=None, manual=False,
                                      pending=True))
        else:
            state["faults"].append(dict(cut, why="cut off before its launch"))
        state["inflight"] = None
    for entry in state["runs"]:
        if entry.pop("pending", False):
            entry["record"] = record = sets.find_record(layout, entry["plan"])
            if record is None:
                continue
            if sets.setup_failure(record):
                entry["setup_failed"] = True
            elif why := sets.mismatch(record, TABLE, _spec(entry["part"]), entry["seed"]):
                entry["mismatch"] = why


def _spec(name: str) -> sets.SetSpec:
    return sets.SetSpec(name, LEVEL, ILVL, 1, FIRST_SEEDS)


def _resumed(layout, out: Path, checked: sets.Checked) -> dict:
    state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    if state.get("kind") != KIND or state.get("source") != checked.source:
        raise LayoutError("the run to resume is no diagnosis, or another build's; start a new one")
    now = dict(sql=checked.sql, cap=checked.cap, overlay=layout.rules_overlay)
    if changed := [name for name, value in now.items() if state.get(name) != value]:
        raise LayoutError(f"the realm's {', '.join(changed)} changed since the run began; start a new one")
    died = [session for session in state["sessions"][-1:] if "native_logs" not in session]
    sets._recover_logs(layout, out, state)
    for session in died:  # its runner died before it kept the logs; none are kept of another world's
        if session["native_logs"]:
            _keep_errors(layout, out, session)
    _settle(layout, out, state)
    return state


def _follow_at(state: dict, at, wanted: bool) -> None:
    """The follower check's coordinates, kept with the run; the check never starts without them."""
    if at is not None:
        at = [float(v) for v in at]
        if len(at) != 4 or not all(map(math.isfinite, at)):
            raise LayoutError("--follow takes four numbers: X Y Z of the spot above the landing, and the x past it")
        if any(entry["part"] == FOLLOWER.name for entry in state["runs"]) and at != state.get("follow_at"):
            raise LayoutError("the follower check has run at other coordinates; resume without --follow")
        state["follow_at"] = at
    if wanted and not state.get("follow_at"):
        raise LayoutError("the follower check needs --follow X Y Z PAST_X (a spot above the landing, and the x that "
                          "the way to Karsh goes below once past it); or choose other parts with --only")


def _conclude(layout, out: Path, state: dict, parts, report: dict) -> None:
    """The report's findings, from the run's directory alone."""
    tries, follower = _read(layout, out, state)
    bosses = [boss_report(part, tries[part.name]) for part in PARTS if part is not FOLLOWER]
    waits = [boss["sets_wait"] for boss in bosses]
    if not _jobs(parts, tries, follower):
        report["paused"] = None  # nothing asked for is left to pause
    left = [part.name for part, _ in _jobs(PARTS, tries, follower)]
    report.update(finished=not left and not any(k in report for k in ERRORS), left=left,
                  never_launched=len(state["faults"]),
                  sets_wait="yes" if "yes" in waits else "undecided" if "undecided" in waits else "no",
                  faults_first=[f"{boss['label']} {why}" for boss in bosses for why in boss["faults"]],
                  follower=follower, bosses=bosses)


def reread(out) -> dict:
    return dict(diagnosis=NOTICE, out=str(out), finished=False, left=[], sets_wait="undecided", waits_for=[], open=[],
                voids=[], faults_first=[], follower=None, bosses=[], paused=None)


def run(layout, only=None, resume=None, follow=None, at_once: int = 1, log=print) -> dict:
    if at_once != 1:
        raise LayoutError(f"realm diag runs one party at a time (N = 1), not {at_once}: the bots' plan reports name no "
                          "instance, so with two parties at once nobody can tell whose they are")
    if only and (unknown := [name for name in only if name not in NAMES]):
        raise LayoutError(f"the diagnosis holds no part {', '.join(unknown)}")
    parts = [part for part in PARTS if not only or part.name in only]
    checked = sets.check(layout, TABLE)
    if resume:
        out = Path(resume)
        state = _resumed(layout, out, checked)
    else:
        out = Path(layout.data) / "runs" / (time.strftime("%Y%m%d_%H%M%S") + "-brc-diag-" + uuid.uuid4().hex[:8])
        state = dict(kind=KIND, format=1, source=checked.source, sql=checked.sql, cap=checked.cap,
                     overlay=layout.rules_overlay, sessions=[], runs=[], faults=[], inflight=None)
    if follow is None and not resume:
        follow = FOLLOW_AT
    _follow_at(state, follow, FOLLOWER in parts and not any(e["part"] == FOLLOWER.name for e in state["runs"]))
    out.mkdir(parents=True, exist_ok=bool(resume))
    sets._save(out, state)
    report = dict(diagnosis=NOTICE, kind=KIND, format=1, out=str(out), source=checked.source, sql=checked.sql,
                  overlay=state["overlay"], preflight=checked.preflight, paused=None)
    sessions = Sessions(layout, out, state, LABEL, log)
    faults_in_row = 0
    try:
        while True:
            if sessions.live is not None and not world.running(layout):
                log(f"{LABEL}: the world went down")
                sessions.end()
            if sessions.last_plan is not None:
                sets._drain(layout, sessions.last_plan)
            if sessions.live is not None and any(entry["session"] == sessions.live["name"] and _still_following(entry)
                                                 for entry in state["runs"]):
                log(f"{LABEL}: the follower check is still waiting, so the next run gets a new world")
                sessions.end()
            tries, follower = _read(layout, out, state, sessions.live and sessions.live["name"])
            if why := _entrance_stage(tries):
                raise world.WorldError(why)
            jobs = _jobs(parts, tries, follower)
            if not jobs:
                break
            if sessions.live is None and (why := sessions.boot()):
                report["paused"] = why
                break
            part, seed = jobs[0]
            entry: dict = {}

            def started(plan, part=part, seed=seed):
                state["inflight"] = dict(part=part.name, seed=seed, session=sessions.live["name"], plan=plan,
                                         errors_from=len(sets._lines(Path(layout.logs) / "Errors.log")))
                sets._save(out, state)

            def launched(plan, run, entry=entry):
                entry.update(state["inflight"], run=run, record=None, manual=False, pending=True)
                state["inflight"] = None
                state["runs"].append(entry)
                sets._save(out, state)

            def stopping(plan, entry=entry):
                if entry:
                    entry["manual"] = True
                    sets._save(out, state)

            try:
                result = sets.run_one(lambda: world.ra(layout), layout, replace(TABLE, key=part.key), _spec(part.name),
                                      seed, log, on_start=started, on_launch=launched, on_stop=stopping,
                                      until=_until(layout, part, entry, state.get("follow_at")))
            except sets.PreLaunch as fault:
                sessions.last_plan = entry.get("plan") or (state["inflight"] or {}).get("plan")
                if entry:  # it launched, so it never runs again
                    entry.update(record=sets.find_record(layout, entry["plan"]), setup_failed=True,
                                 gone=not world.running(layout))
                    entry.pop("pending")
                    faults_in_row = 0
                else:
                    cut = state["inflight"] or dict(part=part.name, seed=seed, session=sessions.live["name"], plan=None)
                    state["faults"].append(dict(cut, why=str(fault)))
                    faults_in_row += 1
                state["inflight"] = None
                sets._save(out, state)
                log(f"{fault}; " + ("a harness fault" if entry else "the plan never launched, so the seed runs again"))
                if faults_in_row >= sets.FAULTS_IN_ROW:
                    raise world.WorldError(f"{faults_in_row} plans in a row never launched a run; the last: {fault}")
            else:
                faults_in_row = 0
                sessions.last_plan = result["plan"]
                entry.update(record=result["record"], manual=result["manual"], gone=result["world_gone"])
                entry.pop("pending")
                sets._save(out, state)
            if world.running(layout) and (why := presence.owner_offline(layout, log, label=LABEL)):
                report["paused"] = why
                break
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError) as error:
        report["error"] = world.ra_error_text(error)
        if state["runs"] and state["runs"][-1].get("pending") and not world.running(layout):
            state["runs"][-1]["gone"] = True
    finally:
        try:
            sessions.end()
        except Exception as error:  # the report is always written
            report["shutdown_error"] = f"{type(error).__name__}: {world.ra_error_text(error)}"
        report.update(finished=False, left=[part.name for part in parts], sessions=len(state["sessions"]),
                      sets_wait="undecided", waits_for=[], open=[], voids=[], faults_first=[], follower=None, bosses=[])
        try:
            _settle(layout, out, state)
            sets._save(out, state)
            _conclude(layout, out, state, parts, report)
        except Exception as error:
            report["read_error"] = f"{type(error).__name__}: {error}"
        _write(out, report)
    return report
