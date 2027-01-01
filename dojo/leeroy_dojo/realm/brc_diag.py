"""`realm diag`: the Blackrock Caverns diagnosis, a few tries at each boss on a stopped dojo realm. It is never a gate.

The session, in order (PARTS), every party at level 82, ilvl 245:

    romogg    `brc` from the entrance, each run ended at Rom'ogg's first dojo_brc_end line
    follow    one `brc-karsh` run, seed 1, outside the tries: does a follower set down above the landing walk back?
    corla, karsh, beauty, obsidius    dungeon-clear's later starts brc-corla, brc-karsh, brc-beauty, brc-obsidius

Each try is a one-run plan of `realm sets`' run_one, one party at a time, behind the sets' own checks and boots. The
rules of a boss are plain functions over its tries (Try), in seed order:

    settled      a try is settled as a kill or a loss at this boss, read from the lines of his first pull that ended and
                 the run's own record with nothing else found. Everything else is open, whatever its name, until a
                 person rules
    disturbed    a mob that the design names for this start (NAMED) was in that pull, or the party died before it. Such
                 a loss counts as neither, a win stays a win. A loss without such a mob whose trash lines can't all be
                 read is left open
    real pull    a try that is settled, or that a person ruled a kill or lost
    next_seed    seeds 1-5, then 6-10 in order until 3 kills or 3 lost pulls; seeds that run out first are undecided
    early_stop   the first two tries at him end in the same fault 1, two harness faults come in a row, or two of his
                 tries were disturbed, won or lost and at any seed: then he goes to the PM. No ruling lifts it
    sets_wait    the sets wait when a boss is killed in 2 or fewer of its first 5 real pulls

"The sets wait: yes" is printed as soon as the lost pulls alone decide it. "No" needs a proof (`first_answer`): every
registered seed of every boss has one try, settled or ruled on, and no early stop; the follower check passed at the
registered spot without a mark; no fault to fix, and the last session ended without an error or a pause. What is not
shown to be settled is listed as open, whatever the reason.

Nothing is run again but a plan that never launched, a follower check that read "no data" (once, and by --follow-again
alone) and a try the machine's guard paused (`sets.voids`): that one is neither a kill, a loss nor a fault, and its seed
runs again; after MAX_VOIDS paused tries of one seed the session stops. The runner names fault 1 (no path, a stall, a
boss never fought) and fault 5 (the server went down, a script's error). Faults 2 to 4 need a person: it lists what
speaks for one. Every try that is not settled is "to look at" and counts neither way until a person rules on it in the
run's rulings.json (`read_rulings`). It still spends its seed.

A run's lines are those with its instance id. `na` and `invalid` are no reading (None, shown as "no data"), never 0. A
later start must show its own dojo_brc_stage line, or the try is a harness fault; a run from the entrance that shows one
stops the session.

The run's directory is `<data>/runs/<stamp>-brc-diag-<id>`: state.json, each session's logs, diag-report.json and
diag-report.txt. It holds no report.json and no gates, and its name and kind are neither the sets' nor a stimulus's.
`reread` writes the report again from that directory alone. state.json names each try's part as `set`, as the guard
reads it.

What a session plays, and what its report says of it, is a Diagnosis. `realm brc-rounds` (brc_rounds) plays another one by
the same rules for a try and in the same session."""

from __future__ import annotations

import json
import math
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import brc, gates, gear, mysql, presence, rest, runs, sets, world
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
# The design's section 2a, registered before any run: a spot on the ramp above the landing, and the x past it.
FOLLOW_AT = (493.33, 821.60, 116.45, 450.0)
GAP_MS = 15000  # the state lines come every 5 s
MAX_VOIDS = 3  # tries of one seed
RULINGS = "rulings.json"

NO_PATH, STALL, NEVER_FOUGHT = "no path", "stall", "boss never fought"  # fault 1's kinds
STALLS = ("stalled_timeout", "no_progress", "paused_timeout")  # dungeon-clear's results of a party that stood still
PATHLESS = re.compile(r"can't (?:path to|reach)|dead-ends|no path|UNREACHABLE", re.IGNORECASE)
UNRAISED = re.compile(r"\bdied\b|\bresurrect|\bwiped\b")  # dungeon-clear's reasons to disable a run of the dead
BLAMED = re.compile(r"(?:party wiped (?:on|to trash:)|killed by(?: trash:)?) (.+?)(?: \(last standing: .*\))?$")
SCRIPT_ERROR = re.compile(r"script|SmartAI|CreatureAI|InstanceData", re.IGNORECASE)
WENT_DOWN = "the server went down"  # fault 5, as is a hang (sets.HUNG), unless a script logged an error
SHUTDOWN = re.compile(r"Server (?:shutdown|restart)")
STAMP = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")
OPENED = re.compile(r"\[DC\] steep pass map=645 polys=(\d+) opened")
NOT_OPENED = re.compile(r"\[DC\] steep pass map=645(?:: | expected=)")  # its four ways to fail
REBUILT = re.compile(r"path rebuilt -> Karsh Steelbender\b.*\bcomplete=(true|false)")
NOT_WALKED = re.compile(r"brc_follow .*\bresult=(teleported|late|died)(?!\S)")
FOLLOW_STATUS = re.compile(r"dojo brcfollow: state=(\w+) failure=(\w+)")

END = dict(pull="count1", boss="boss", result=("kill", "wipe", "reset", "lost", "unknown"), ms="count",
           boss_pct="rate|na", alive="count|na", raz="count")
STATE = dict(pull="count1", boss="boss", ms="count", at=("engage", "tick", "cast", "blow", "end"), boss_pct="rate|na")
TRASH = dict(pull="count1", boss="boss", ms="count", event=("join", "died"), entry="count1", spawn="count1",
             reason=("fighting", "call_for_help", "hit", "unknown"))
# A trash line, also where its name is garbled or the line is cut in it.
TORN = re.compile(r"\bdojo_brc_tr|\bevent=(?:join|died) entry=|\bdojo(?:_(?:b(?:r(?:c(?:_t?)?)?)?)?)?$")
DEATH = dict(at_ms="int", role=("t", "h", "d"), alive="count")
FOLLOW = dict(ms="count", yd="rate|na", moved="rate|na", past="flag", alive="flag",
              result=("walking", "pass", "teleported", "late", "died"))
# Corla's beams, for the question registered in round 3's plan (fifth pre-data entry). The report prints the answers for
# a person, and the runner decides nothing from them. A line for each leave: `left_ms` counts from her engage, `back_ms`
# from the end of the aura, -1 when the fight ended first.
BEAM = dict(pull="count1", member="count", post="flag", stacks="count", left_ms="count", back_ms="int",
            ended=("back", "over"), died="flag", feared="flag")
HANDOFFS = (("zealot_unbeamed_s_max", 15, "a zealot unbeamed for {} s"), ("zealots_evolved", 0, "{} evolved"),
            ("mind_controlled", 0, "{} charmed"))  # of the mech line: the most each reads where the hand-offs worked
LATE_STACKS, LONG_FIGHT_MS = 70, 80000
OWN_LINES = dict(  # of his pulls, without his name
    romogg=("dojo_brc_romogg", "dojo_brc_chain", r"dojo_brc_skull\w*"), corla=("dojo_brc_beam", "dojo_brc_unbeamed"),
    karsh=("dojo_brc_karsh",), beauty=("dojo_brc_beauty", "dojo_brc_roar"), obsidius=("dojo_brc_obsidius",))
# Each boss's own line: its hits that could have been avoided, and what is only counted (the design's section 4).
COUNTERS = {
    "romogg": ("dojo_brc_romogg", (), ("helpers", "chains", "chains_killed", "skull_begun", "skull_landed",
                                       "skull_hits", "chain_bots", "run_bots", "stuck_bots", "danger_yd")),
    "karsh": ("dojo_brc_karsh", ("cleave_nontank",), ("reheat_stacks",)),
    "beauty": ("dojo_brc_beauty", ("splash_hits",), ("roar_fears", "charge_t", "charge_h", "charge_d", "pups_at_engage",
                                                     "pups_joined", "pup_deaths_ms", "runty_hit")),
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
# The design's "Disturbed tries", registered before any run: at each start, the spawn and the entry of the mobs that
# disturb a try when they are in the boss's first pull. The entrance has none.
NAMED = {
    "brc-corla": {5400017: 39708, 5400018: 39708},  # Twilight Flame Callers
    "brc-karsh": {5400093: 39987},  # an Evolved Twilight Zealot
    "brc-beauty": {5400120: 39994, 5400121: 39994,  # Conflagrations
                   5400188: 40084, 5400189: 40084, 5400190: 40084},  # Bellows Slaves
    "brc-obsidius": {}}
MAX_DISTURBED = 2  # tries of one boss, over all his seeds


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
    pull: str | None = None  # "kill" or "lost", as the boss's first pull ended; None when no line shows an end of it
    fault1: str | None = None  # NO_PATH, STALL or NEVER_FOUGHT
    fault5: str | None = None  # the server went down, or a script logged an error
    harness: list[str] = field(default_factory=list)
    look: list[str] = field(default_factory=list)  # what speaks for a fault 2, 3 or 4, or against the pull's reading
    died: str | None = None  # what killed the party on its way to him: no try at the boss
    named: list[dict] = field(default_factory=list)  # the mobs of NAMED in the boss's first pull
    doubt: str | None = None  # why nobody can tell whether one of them was in it
    spoiled: str | None = None  # what makes a win say nothing and leaves a loss one (`realm brc-rounds`)
    cut: bool = False  # the runner died or was stopped in it, and no pull of it had ended
    unproven: str | None = None  # why nobody can tell what its group wore: its runner never closed its world
    entrance_stage: bool = False  # a run from the entrance that shows a later start's line
    ruling: dict | None = None  # a person's: ruling (kill, lost, disturbed or none), reason, by
    shown: dict = field(default_factory=dict)  # the table's other readings

    @property
    def open(self) -> bool:
        """A person has to rule on it."""
        return self.ruling is None and settled(self) is None

    @property
    def disturbed(self) -> bool:
        """One of the boss's disturbed tries, won or lost: a mob of NAMED was in his first pull, whatever else about
        the trash can't be read, the party died before it, or it is `spoiled`. A harness fault is no try, and one where
        nobody can tell is disturbed only if a person says so."""
        if self.ruling and self.ruling["ruling"] == "disturbed":
            return True
        return not self.harness and bool(self.died or self.named or self.spoiled)

    @property
    def counted(self) -> str | None:
        """What it counts as: "kill", "lost", or None for neither."""
        found = self.ruling["ruling"] if self.ruling else settled(self)
        return found if found in ("kill", "lost") else None


def settled(t: Try) -> str | None:
    """What a try is settled as: "kill" or "lost", where its own lines and its own record show that end of the boss's
    first pull (`_fought`), "disturbed" for such a loss with a mob of NAMED in the pull, and None for everything else.
    Nothing else decides it. The try is compared whole, so whatever was found beside the pull leaves it open, also under
    a name or in a field that is new. Where nobody can tell whether the try was disturbed, only a kill stands; once a
    mob is named, it was. A loss with its record is over, so it stays one whatever became of its world then: a crash or
    a hang stands beside it, and so does a group that was never saved (PM, 2026-12-30). A spoiled try is the other way
    round than one with a named mob: its kill is "disturbed" and its loss stays one."""
    lost = t.pull == "lost" and t.shown.get("dc", {}).get("result") is not None  # and its record is there
    plain = Try(t.seed, pull=t.pull, named=t.named, doubt=t.doubt if t.named or t.pull == "kill" else None,
                spoiled=t.spoiled, ruling=t.ruling, shown=t.shown, unproven=t.unproven if lost else None,
                fault5=t.fault5 if lost and t.fault5 in (WENT_DOWN, sets.HUNG) else None)
    if t.pull not in ("kill", "lost") or t != plain:
        return None
    if t.pull == "kill" and t.spoiled:
        return "disturbed"
    return "disturbed" if t.pull == "lost" and t.named else t.pull


def rulable(t: Try) -> tuple[str, ...]:
    """The rulings a person can give an open try. A loss never becomes a kill, and neither does a fault of any kind:
    only a mark may stand beside one. Where a mob is named, the party died on its way or a kill is spoiled, also beside a
    harness fault, no ruling makes the try a lost pull or undisturbed."""
    disturbed = t.named or t.died or t.spoiled and t.pull == "kill"
    return (("kill",) * (settled(replace(t, look=[])) == "kill")
            + (("disturbed",) if disturbed else ("lost", "disturbed", "none")))


def counts(tries) -> tuple[int, int]:
    """The real pulls' kills and lost pulls."""
    real = [t.counted for t in tries]
    return real.count("kill"), real.count("lost")


def outcomes(tries) -> set[tuple[int, int]]:
    """(kills, real pulls) of the first REAL_PULLS real pulls, under every ruling the open tries could get. None is a
    seed still to run, which can end in anything."""
    found = {(0, 0)}
    for t in tries:
        ways = ("kill", "lost", "none") if t is None else rulable(t) if t.open else (t.counted,)
        found = {(kills + (way == "kill"), pulls + 1) if way in ("kill", "lost") and pulls < REAL_PULLS
                 else (kills, pulls) for kills, pulls in found for way in ways}
    return found


def kills_range(tries) -> tuple[int, int, int]:
    """The fewest and the most kills of the first real pulls, and how many pulls those can be."""
    found = outcomes(tries)
    return min(k for k, _ in found), max(k for k, _ in found), max(n for _, n in found)


def early_stop(tries) -> str | None:
    """Why a boss stops before his seeds are through, or None: from what was found, so no ruling lifts it. A harness
    fault and a party that died on its way are no try at him, but the latter is a disturbed one."""
    first = [t.fault1 for t in tries if not t.harness and (t.pull or t.fault1 or t.fault5)][:2]
    if len(first) == 2 and first[0] and first[0] == first[1]:
        return f"its first two tries ended in the same fault 1 ({first[0]})"
    whole = [t for t in tries if not t.cut]  # a runner that died says nothing about the harness
    for a, b in zip(whole, whole[1:]):
        if a.harness and b.harness:
            return f"two harness faults in a row (seeds {a.seed} and {b.seed})"
    disturbed = [t for t in tries if t.disturbed]
    if len(disturbed) >= MAX_DISTURBED:
        return (f"two disturbed tries ({_seeds([t.seed for t in disturbed])}: "
                f"{'; '.join(map(_disturbance, disturbed))}), to the PM")
    return None


def _disturbance(t: Try) -> str:
    """What disturbed a try."""
    if t.died:
        return f"the party died on its way, {t.died}"
    return ", ".join([*(f"{m['entry']} (spawn {m['spawn']})" for m in t.named), *filter(None, [t.spoiled])]
                     ) or "as a person ruled"


def stopped(tries) -> str | None:
    """Why no more seeds of the boss run, or None. The extra seeds come in order, so one that is still to run comes
    before whatever a later one says."""
    if why := early_stop(tries):
        return why
    for last in range(FIRST_SEEDS, LAST_SEED + 1):
        if set(range(1, last + 1)) - {t.seed for t in tries}:
            return None
        kills, lost = counts(t for t in tries if t.seed <= last)
        if kills >= ENOUGH:
            return f"{kills} kills"
        if lost >= ENOUGH:
            return f"{lost} lost pulls"
    return "the seeds ran out: undecided"


def next_seed(tries) -> int | None:
    return None if stopped(tries) else min(set(range(1, LAST_SEED + 1)) - {t.seed for t in tries})


def sets_wait(tries) -> bool | None:
    """Whether the sets wait for this boss; None while his real pulls, a ruling on an open try, or a seed that runs
    again before the later ones could still decide it either way."""
    ran = {t.seed: t for t in tries}
    whole = [ran.get(seed) for seed in range(1, max(ran, default=0) + 1)]
    answers = {False if kills > WAIT_KILLS else True if pulls - kills >= REAL_PULLS - WAIT_KILLS else None
               for kills, pulls in outcomes(whole)}
    return answers.pop() if len(answers) == 1 else None


def unsettled(tries) -> list[str]:
    """What is not shown to be settled for a boss; empty only when each of his registered seeds has its one try, no try
    is open, and his real pulls give the answer."""
    ran = [t.seed for t in tries]
    marks = [t.seed for t in tries if t.open]
    out = []
    if missing := sorted((set(range(1, max([FIRST_SEEDS, *ran]) + 1)) | {next_seed(tries) or 1}) - set(ran)):
        out.append(f"no try at {_seeds(missing)}")
    if twice := sorted({seed for seed in ran if ran.count(seed) > 1}):
        out.append(f"more than one try at {_seeds(twice)}")
    if marks:
        never = stopped(tries) and not any(kills > WAIT_KILLS for kills, _ in outcomes(tries))
        out.append(f"{len(marks)} to rule on ({_seeds(marks)})" + ("; no ruling makes it a no" if never else ""))
    if why := early_stop(tries):
        out.append(f"stopped early, {why}")
    maybe = [t.seed for t in tries if t.pull == "kill" and t.doubt and not t.harness and not t.disturbed]
    if maybe and len(maybe) + sum(t.disturbed for t in tries) >= MAX_DISTURBED:
        out.append(f"nobody can tell whether {_seeds(maybe)} was disturbed, and {MAX_DISTURBED} such tries go to the "
                   "PM")
    if sets_wait(tries) is None and not out:
        out.append("the seeds ran out before his pulls decided it")
    return out


def _seeds(names) -> str:
    return f"seed{'s' * (len(names) > 1)} {', '.join(map(str, names))}"


# What the guard and a person wrote beside the run


def _paused(out: Path, state: dict) -> dict[str, dict]:
    """The run's void attempts (`sets.voids`), each with its own entry's part. A plan that the guard saw before the
    runner noted it may have no entry; any other that has none, or another seed's, leaves open which try was meant."""
    entries = {e["plan"]: e for e in [*state["runs"], *state["faults"]]}
    found = sets.voids(out)
    for plan, v in found.items():
        if (entry := entries.get(plan)) is None and v["state"] == sets.VOID_NOT_NOTED:
            continue
        if entry is None or v["seed"] != entry["seed"] or v["set"] not in (entry["set"], None):
            raise sets.VoidsUnread(f"{Path(out).name}/{sets.VOID_FILE}: plan {plan}, {v['set']} seed {v['seed']}, is "
                                   "no try of this run")
        v["set"] = entry["set"]
    return found


RULING = dict(plan=str, seed=int, ruling=str, reason=str, by=str)


def read_rulings(out: Path) -> dict[str, dict]:
    """A person's rulings on tries to look at, by plan, from the run's rulings.json: a list of objects, each with the
    keys of RULING. Anything else is refused by name."""
    path, found = Path(out) / RULINGS, {}
    if not path.exists():
        return found
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LayoutError(f"{RULINGS} can't be read ({type(error).__name__})") from error
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise LayoutError(f"{RULINGS} is no list of rulings")
    for n, e in enumerate(entries, 1):
        at = f"{RULINGS}, ruling {n}"
        if unknown := sorted(set(e) - set(RULING)):
            raise LayoutError(f"{at}: unknown key {', '.join(unknown)}")
        if bad := [k for k, kind in RULING.items() if type(e.get(k)) is not kind or not str(e[k]).strip()]:
            raise LayoutError(f"{at}: no usable {', '.join(bad)}")
        if e["ruling"] not in ("kill", "lost", "disturbed", "none"):
            raise LayoutError(f"{at}: unknown ruling {e['ruling']!r}; it is kill, lost, disturbed or none")
        if e["plan"] in found:
            raise LayoutError(f"{at}: plan {e['plan']} is ruled on twice")
        found[e["plan"]] = e
    return found


def _rule(rulings: dict, runs: dict) -> None:
    """Give each ruling to its try. `runs` holds each run's try by its plan: None for a void one and the follower's."""
    for plan, e in rulings.items():
        at = f"{RULINGS}: plan {plan}"
        if plan not in runs:
            raise LayoutError(f"{at} is no run of this diagnosis")
        t = runs[plan]
        if t is None:
            raise LayoutError(f"{at} is void, the follower check or the full run: nothing to rule on")
        if t.seed != e["seed"]:
            raise LayoutError(f"{at} is seed {t.seed}, not {e['seed']}")
        if not t.open:
            raise LayoutError(f"{at} (seed {t.seed}) is not to look at: it reads {verdict(t)!r}")
        if e["ruling"] not in rulable(t):
            raise LayoutError(f"{at} (seed {t.seed}) " + (
                "shows no kill without a fault, so it can't be ruled one" if e["ruling"] == "kill"
                else f"is disturbed, so it can't be ruled {e['ruling']}: "
                + (t.spoiled or "a named mob was in his first pull, or the party died before it")))
        t.ruling = {k: e[k] for k in ("ruling", "reason", "by")}


# Reading a run


def own_lines(lines, *instances: int | None) -> list[str]:
    named = [str(i) for i in instances if i is not None]
    mine = re.compile(rf"\binstance=(?:{'|'.join(named)})(?!\S)")
    return [line for line in lines if mine.search(line)] if named else []


def span(server, mine) -> list[str]:
    """What stands between the run's first line and its last. One party plays at a time, so it is the run's own, whatever
    instance a line names."""
    return server[server.index(mine[0]):len(server) - server[::-1].index(mine[-1])] if mine else []


def running_instance(dc_lines, run: str) -> int | None:
    """The instance dungeon-clear's log names for a run, once its party stands in it."""
    named = re.compile(rf"TESTRUN {re.escape(run)} running: instance (\d+) ")
    return next((int(m.group(1)) for line in dc_lines if (m := named.search(line))), None)


def _typed(fields: dict, schema: dict, tag: str) -> dict:
    return gates.typed({k: "na" if v == "invalid" else v for k, v in fields.items()}, schema, tag, brc.BOSSES)


def _pull_lines(lines, tag: str, boss: str, pull: int) -> list[dict]:
    return [f for f in gates.raw(lines, tag) if f.get("boss", boss) == boss and f.get("pull") == str(pull)]


def _of_his_pulls(lines, boss: str) -> list[str]:
    """The lines that tell of a fight with him, whether or not they can be read, glued to other text too.

    A full run names no boss."""
    if not boss:
        return []
    his = re.compile(rf"brc_\w+ .*\bboss={boss}(?!\S)|(?:{'|'.join(OWN_LINES[boss])}) ")
    return [line for line in lines if his.search(line)]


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
    """A state line's `m`: guid/role/health/mana/yards/z/rooted/target of each member. A dead one shows 0 health. The
    target is `boss`, `chain`, `none` or a mob's entry, for which a log from before 2026-12-25 says `trash`."""
    out = []
    for member in [] if text == "none" else text.split(";"):
        fields = member.split("/")
        if len(fields) != 8 or fields[1] not in ("t", "h", "d"):
            raise gates.Malformed("dojo_brc_state: bad m")
        out.append(dict(guid=fields[0], role=fields[1], hp=_number(fields[2]), mana=_number(fields[3]),
                        yd=_number(fields[4]), z=_number(fields[5]), rooted=fields[6] == "1", on=fields[7]))
    return out


def states(lines, boss: str, pull: int) -> list[dict]:
    return [dict(_typed(f, STATE, "dojo_brc_state"), members=members(f.get("m", "")), trash=_living(f.get("trash", "")))
            for f in _pull_lines(lines, "dojo_brc_state", boss, pull)]


def coolings(lines, pull: int) -> list[dict] | str | None:
    """Each time Karsh's armour ran out in his pull: when, for how long (to the fight's end where it was not heated
    again) and whom the state lines in that time say he was on: a member's role, `other/` and the entry of a pet or a
    guardian, `none` or a guid that is no member's. None: the log is from before 2026-12-31 and doesn't tell.
    `unreadable`: it tells nothing that can be read, which changes nothing in what the try counts as."""
    found = _pull_lines(lines, "dojo_brc_karsh", "karsh", pull)
    if len(found) != 1 or not {"armour_ended_ms", "cold_ms"} & found[0].keys():
        return None
    ended, cold = (found[0].get(name, "") for name in ("armour_ended_ms", "cold_ms"))
    if ended == cold == "none":
        return []
    if not all(re.fullmatch(r"\d+(?:,\d+)*", text) for text in (ended, cold)) or ended.count(",") != cold.count(","):
        return "unreadable"
    seen = [(int(f["ms"]), {m["guid"]: m["role"] for m in members(f.get("m", ""))}.get(f["victim"], f["victim"]))
            for f in _pull_lines(lines, "dojo_brc_state", "karsh", pull) if "victim" in f]
    return [dict(at_ms=at, ms=ms, on=list(dict.fromkeys(who for when, who in seen if at <= when <= at + ms)))
            for at, ms in zip(map(int, ended.split(",")), map(int, cold.split(",")))]


def _living(text: str) -> dict[int, int] | None:
    """A state line's `trash`, the living in the fight by entry; None where it can't be read."""
    if text == "none":
        return {}
    if not re.fullmatch(r"\d+:\d+(?:,\d+:\d+)*", text):
        return None
    return {int(entry): int(count) for entry, count in (mob.split(":") for mob in text.split(","))}


def trash_lines(server, mine, boss: str, pull: int) -> tuple[list[dict], str | None]:
    """The pull's trash lines, and what is wrong with the first one in the run's span that can't be read though it may be
    the pull's. A line of a later pull changes nothing."""
    read, wrong, own = [], None, set(mine)
    for line in span(server, mine):
        if not TORN.search(line):
            continue
        try:
            fields = next(iter(gates.raw([line], "dojo_brc_trash")), {})
            number = fields.get("pull", "")
            if gates.COUNT.fullmatch(number) and int(number) > pull:
                continue
            found = _typed(fields, TRASH, "dojo_brc_trash")
            if line not in own:
                raise gates.Malformed("dojo_brc_trash: another instance")
        except gates.Malformed as error:  # its message names fields alone
            wrong = wrong or f"an unreadable line ({error})"
        else:
            read += [found] if (found["boss"], found["pull"]) == (boss, pull) else []
    return read, wrong


def _lost_trash(read: list[dict], readings: list[dict], deaths: list[dict], named: dict[int, int]) -> str | None:
    """What shows that a trash line of the pull is lost, or None: a mob that died and never joined, more living mobs in
    a state line than the lines account for, or a member hurt by a kind that is named and never joined."""
    events = sorted(read, key=lambda t: t["ms"])  # a mob's joining stands before its death
    joined: set[int] = set()
    for t in events:
        if t["event"] == "died" and t["spawn"] not in joined:
            return f"{t['entry']} (spawn {t['spawn']}) died, and no line shows it joining"
        joined.add(t["spawn"])
    for s in readings:
        if s["trash"] is None:
            return f"the trash in the state line at {s['ms'] / 1000:.1f} s can't be read"
        now = {t["spawn"]: t for t in events if t["ms"] <= s["ms"]}  # each mob's last line by then
        for entry, count in s["trash"].items():
            known = sum(t["event"] == "join" and t["entry"] == entry for t in now.values())
            if count > known:
                return (f"the state line at {s['ms'] / 1000:.1f} s has {count} of {entry} in the fight, the trash "
                        f"lines {known}")
    for entry in sorted(set(named.values()) - {t["entry"] for t in read}):
        # `killer` is an entry, and `taken5` lists <entry>/<blow>=<damage>
        if any(f.get("killer") == str(entry) or re.search(rf"(?:^|,){entry}/", f.get("taken5", "")) for f in deaths):
            return f"{entry} hurt a member, and no line shows it joining"
    return None


def disturbance(named: dict[int, int], read: list[dict], wrong: str | None, readings: list[dict],
                deaths: list[dict]) -> tuple[list[dict], str | None]:
    """The named mobs in the pull, each with its first line there, and why nobody can tell whether there were more. A
    start without any needs no trash line to be read."""
    if not named:
        return [], None
    seen: dict[int, dict] = {}
    for t in read:
        if t["spawn"] in named and t["entry"] != named[t["spawn"]]:
            wrong = wrong or f"spawn {t['spawn']} is not {t['entry']}"
        elif t["spawn"] in named:
            seen.setdefault(t["spawn"], {k: t[k] for k in ("entry", "spawn", "ms", "event", "reason")})
    return list(seen.values()), wrong or _lost_trash(read, readings, deaths, named)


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


def _fights(lines) -> list[dict]:
    """Corla's pulls, in order, with the result and the length that each one's end line gives: None where that is
    missing or can't be read. A pull that must have been there, and that no line numbers, comes last without one."""
    ends, seen, lost = {}, {1}, False
    for line in _of_his_pulls(lines, "corla"):
        number = re.search(r"\bpull=([1-9]\d*)(?!\S)", line)
        pull = int(number.group(1)) if number else None
        if pull is not None:
            seen.add(pull)
        if "dojo_brc_end" in line:
            lost |= pull is None
            try:
                [end] = _ends([line], "corla") or [None]  # none where its name is glued to other text
            except gates.Malformed:
                end = None
            ends[pull] = None if pull in ends else end
    fights = [dict(pull=pull, **{k: ends[pull][k] if ends.get(pull) else None for k in ("result", "ms")})
              for pull in sorted(seen)]
    return fights + [dict(pull=None, result=None, ms=None)] * (lost or max(seen) > len(seen))


def beams(lines) -> dict:
    """Each of Corla's pulls (`_fights`) with the leaves of her beams, in the order they left, and whether the hand-offs
    worked in it. A line that can't be read is named, and changes nothing in what the try counts as."""
    told = [line for line in lines if "dojo_brc_beam" in line]
    leaves, unreadable = [], []
    for n, line in enumerate(told, 1):
        try:
            leave = _typed((gates.raw([line], "dojo_brc_beam") or [{}])[0], BEAM, "dojo_brc_beam")
            if leave["back_ms"] != -1 if leave["ended"] == "over" else leave["back_ms"] < 0:
                raise gates.Malformed("dojo_brc_beam: ended and back_ms disagree")
        except gates.Malformed as error:  # its message names fields alone
            unreadable.append(f"line {n} of the run's: {error}")
        else:
            leaves.append(leave)
    try:
        read = _counters(lines, "dojo_brc_mech", [name for name, _, _ in HANDOFFS], "corla", 1)
    except gates.Malformed:
        read = {}
    read = {name: read.get(name) if isinstance(read.get(name), int) else None for name, _, _ in HANDOFFS}
    broken = [words.format(read[name]) for name, most, words in HANDOFFS if (read[name] or 0) > most]
    unread = [name for name, value in read.items() if value is None]
    why = (", ".join(broken) if broken else f"no reading of {', '.join(unread)}" if unread
           else "no zealot unbeamed over 15 s, none evolved, no member charmed")
    fights = _fights(lines)
    many = len(fights) > 1  # the counts are the run's: what failed in one of its pulls may have worked in another
    for fight in fights:
        fight.update(leaves=sorted(({k: v for k, v in leave.items() if k != "pull"} for leave in leaves
                                    if leave["pull"] == fight["pull"]), key=lambda leave: leave["left_ms"]),
                     handoffs=("not known" if many else "no") if broken else "no data" if unread else "yes",
                     handoffs_why=why + (f"; counted over the run's {len(fights)} pulls" if many else ""))
    return dict(lines=len(told), unreadable=unreadable, fights=fights)


def missing_mechanics(lines, boss: str, end: dict) -> list[str]:
    """What should have shown in a pull this long and did not. No reading is no evidence."""
    asked = [(tag, names, f"{what} in {end['ms'] / 1000:.0f} s") for who, after, tag, names, what in EXPECTED
             if who == boss and end["ms"] >= after * 1000]
    if end["result"] == "kill":
        asked += [(tag, names, what) for who, tag, names, what in KILL_EXPECTED if who == boss]
    return [what for tag, names, what in asked
            if all(v in (0, "none") for v in _counters(lines, tag, names, boss, end["pull"]).values())]


def _pause_s(record: dict) -> int | None:
    """After how many seconds a paused run gives up in the world that ran it."""
    limit = (record.get("watchdog") or {}).get("pauseGraceS")
    return limit if type(limit) is int else None


def _run_faults(part: Part, entry: dict, instance: int | None, named: set, mine: list[str]) -> list[str]:
    """The harness faults that need no pull to be seen. A server that went down explains a missing line or record, and
    is the finding."""
    record = entry["record"] or {}
    if entry.get("mismatch"):
        return [f"its record is not the seed's run: {entry['mismatch']}"]
    if wrong := [entry[key] for key in ("gear_fault", "rest_fault") if entry.get(key)]:
        return wrong
    if entry.get("gone"):
        return []
    if record.get("result") == sets.SETUP_FAILED:  # at any stage: nobody pulled, whoever died there
        stage, reason = _say(record.get("setupStage")), _say(record.get("failReason"))
        return [f"the run's setup failed (stage {stage}: {reason})"]
    if not record and not any(f.get("boss") == part.boss for f in gates.raw(mine, "dojo_brc_end")):
        return [("cut off before its result" if entry.get("cut") else "its plan ended without a record")
                + (", and his pull has no end line" if _of_his_pulls(mine, part.boss) else "")]
    if record and _pause_s(record) != runs.PAUSE_GRACE_S:  # a patrol scenario gives its runs a longer one
        return [f"its record names a pause limit of {_pause_s(record)} s, not {runs.PAUSE_GRACE_S}"]
    if len(named) > 1:
        return ["its record and dungeon-clear's log name two instances"]
    if instance is None:
        return ["no instance id"]
    if not mine:
        return ["none of its lines is in the log"]
    stages = [f.get("from") for f in gates.raw(mine, "dojo_brc_stage")]
    if part.later and stages != [part.key]:
        return ["no stage line" if not stages else f"its stage lines name {', '.join(map(str, stages))}"]
    return ["a stage line in a run from the entrance"] if stages and not part.later else []


def down(entry: dict) -> str | None:
    """Fault 5 of a try whose world ended by itself or hung."""
    return None if not entry.get("gone") else sets.HUNG if entry.get("hung") else WENT_DOWN


def _open_run(part: Part, entry: dict, server, dc) -> tuple[Try, set[int], list[str]]:
    """A run's try as far as no pull is needed, the instances that its record and dungeon-clear's log name, and its own
    lines: none where those are two."""
    record = entry["record"] or {}
    named = {n for n in (record.get("instanceId"), running_instance(dc, entry["run"])) if n}
    instance = next(iter(named)) if len(named) == 1 else None
    mine = own_lines(server, instance)
    try:
        faults = _run_faults(part, entry, instance, named, mine)
    except gates.Malformed as error:  # its message names fields alone
        faults = [f"an unreadable line ({error})"]
    found = Try(seed=entry["seed"], harness=faults, cut=bool(entry.get("cut") and faults),
                fault5=down(entry), unproven=entry.get("unsaved"),
                entrance_stage=not part.later and any("dojo_brc_stage" in line for line in mine))
    last = (record.get("statusTimeline") or [{}])[-1]
    found.shown = dict(plan=entry["plan"], session=entry["session"], instance=instance, result=None, ms=None,
                       boss_pct=None, alive=None, raz=None, first_death=None, avoidable={}, counted={}, pause_s=_pause_s(record),
                       later_pulls=[], walk_ins=[], began=bool(_of_his_pulls(mine, part.boss)),
                       dc=dict(result=record.get("result"), reason=record.get("failReason") or None,
                               last_status=": ".join(str(last[k]) for k in ("state", "detail") if last.get(k)) or None))
    return found, named, mine


def _errors(found: Try, errors) -> None:
    """A script's error is fault 5; any other error or warning is a person's to read. `errors` holds the run's (line
    number, text) of Errors.log, None when the log was not kept."""
    if errors is None:
        found.look.append("Errors.log was not kept, so no script error can be ruled out")
        return
    told = [(n, bool(SCRIPT_ERROR.search(text))) for n, text in errors if text.strip() and not SHUTDOWN.search(text)]
    if scripts := [n for n, script in told if script]:
        said = f"a script logged an error (Errors.log line {', '.join(map(str, scripts))})"
        found.fault5 = f"{found.fault5}; {said}" if found.fault5 else said
    if others := [n for n, script in told if not script]:
        found.look.append(f"an error or warning that names no script (Errors.log line {', '.join(map(str, others))})")


def _ended(end: dict) -> dict:
    return {k: end[k] for k in ("pull", "result", "ms", "boss_pct", "alive")}


def _fought(part: Part, entry: dict, found: Try, server, mine: list[str], ends: list[dict]) -> None:
    """The try's pull is the boss's first; later ones are only shown. Pulls are numbered by boss, so where the first end
    line is not pull 1's, that one is lost. The run's own record has to be there, and to count a boss that died."""
    end, record = ends[0], entry["record"] or {}
    pull = end["pull"]
    if pull != 1 or [e["pull"] for e in ends].count(1) > 1:
        found.harness.append("two end lines of his first pull" if pull == 1 else
                             f"his first end line is pull {pull}'s, so pull 1 has none")
        found.shown.update(later_pulls=[_ended(e) for e in ends])
        return
    found.pull = "kill" if end["result"] == "kill" else "lost"
    tag, avoidable, counted = COUNTERS.get(part.boss, ("", (), ()))
    found.shown.update(_ended(end), raz=end["raz"], later_pulls=[_ended(e) for e in ends[1:]])
    readings = states(mine, part.boss, pull)
    trash, wrong = trash_lines(server, mine, part.boss, pull)
    found.named, found.doubt = disturbance(NAMED.get(part.key, {}), trash, wrong, readings,
                                           _pull_lines(mine, "dojo_brc_death", part.boss, pull))
    # the mobs that were fighting already as his pull began: every other reason is a mob that came later
    found.shown.update(first_death=first_death(mine, part.boss, pull),
                       walk_ins=[dict(entry=t["entry"], spawn=t["spawn"]) for t in trash
                                 if (t["event"], t["reason"]) == ("join", "fighting")],
                       avoidable=_counters(mine, tag, avoidable, part.boss, pull),
                       counted=_counters(mine, tag, counted, part.boss, pull))
    if part.boss == "karsh":
        found.shown.update(near_30s=near_early(readings), cooled=coolings(mine, pull))
    if part.boss == "romogg":
        found.shown["chains"] = chains(mine, pull)
    if part.boss == "obsidius" and end["raz"] != RAZ_AT_OBSIDIUS:
        found.harness.append(f"the pull began without Raz (raz={end['raz']}, not {RAZ_AT_OBSIDIUS})")
    if end["result"] == "reset":
        # a boss who evades is gone, so the pull's last line often holds no yards
        yards = next((near for s in reversed(readings)
                      if (near := [f"{m['yd']:.0f} yd" for m in s["members"] if m["hp"] != 0 and m["yd"] is not None])),
                     None)
        found.look.append(f"he left the fight with {_say(end['alive'])} alive"
                          + (f", last read at {', '.join(yards)} from him" if yards else ""))
    elif end["result"] == "lost":
        found.look.append(f"the party left the fight with {_say(end['alive'])} alive")
    elif end["result"] == "kill":
        if not end["alive"]:
            found.look.append("he died, and nobody read who was alive" if end["alive"] is None
                              else "he died with nobody left alive, so a full run would be lost here")
        # Rom'ogg's run is stopped at his end line, before dungeon-clear need have counted him
        if record and part.later and not record.get("bossesKilled"):
            found.look.append("he died, and dungeon-clear's record counts no boss killed")
        elif record.get("result") in ("wipe", "disabled") and part.label in cause(record.get("failReason") or ""):
            found.look.append("he died, and dungeon-clear's record blames him for the party's death")
    elif end["result"] != "wipe":
        found.look.append("nobody read who was alive as the pull ended")
    elif end["alive"] != 0:
        found.look.append(f"a wipe with {_say(end['alive'])} alive")
    if record.get("bossesKilled") and not any(e["result"] == "kill" for e in ends):
        found.look.append("dungeon-clear's record counts a boss killed, and no line says that he died")
    if not record and not entry.get("gone"):
        found.look.append("the run has no record of its own")
    times = [0, *(s["ms"] for s in readings), end["ms"]]
    if (gap := max(b - a for a, b in zip(times, times[1:]))) > GAP_MS:
        found.look.append(f"no state line for {gap / 1000:.0f} s of the pull, and no note of the guard: did the world "
                          "stand still?")
    found.look += missing_mechanics(mine, part.boss, end)


def cause(reason: str) -> str:
    """What dungeon-clear blames for a party's death, without its members' names."""
    found = BLAMED.search(reason)
    return found.group(1) if found else "nothing dungeon-clear names"


def _not_fought(part: Part, entry: dict, found: Try) -> None:
    """A run without an end line that nothing else explains: fault 1, a party that died on its way, or a harness fault.
    Where a line or the record tells of a fight, its end is lost."""
    dc = found.shown["dc"]
    reason = dc["reason"] or ""
    died = dc["result"] == "wipe" or (dc["result"] == "disabled" and bool(UNRAISED.search(reason)))
    if found.shown["began"]:
        found.harness.append("his pull has no end line")
    elif dc["result"] == "success" or entry["record"].get("bossesKilled") or died and part.label in cause(reason):
        found.harness.append("dungeon-clear's record tells of a fight with him, and no line does")
    elif entry.get("manual"):
        found.harness.append(f"stopped at the runner's own limit of {sets.HARD_CAP_S} s before a pull")
    elif dc["result"] == "aborted":
        found.harness.append("dungeon-clear aborted the run before a pull")
    elif died:
        found.died = cause(reason)
    elif PATHLESS.search(reason):
        found.fault1 = NO_PATH
    else:
        found.fault1 = STALL if dc["result"] in STALLS else NEVER_FOUGHT


def read_try(part: Part, entry: dict, server, dc, errors) -> Try:
    """One try, from its state entry, its session's Server.log and DungeonClear.log and its own Errors.log lines."""
    found, _, mine = _open_run(part, entry, server, dc)
    _errors(found, errors)
    # named before anything else of his first pull is read: a line that ends the reading below leaves them known
    found.named = disturbance(NAMED.get(part.key, {}), trash_lines(server, mine, part.boss, 1)[0], None, [], [])[0]
    try:
        if ends := _ends(mine, part.boss):
            _fought(part, entry, found, server, mine, ends)
        elif not (found.harness or entry.get("gone")):
            _not_fought(part, entry, found)
    except gates.Malformed as error:  # its message names fields alone
        if (why := f"an unreadable line ({error})") not in found.harness:
            found.harness.append(why)
    if found.unproven and found.pull == "kill":
        found.harness.append(f"a win, and {found.unproven}")
    if part.boss == "corla" and (found.shown["began"] or not _faults(found) and settled(found) is None):
        found.shown["beams"] = beams(mine)  # an open run may hide a fight
    return found


def _since(lines, stamp: str) -> list[str]:
    """DungeonClear.log is appended across worlds: the lines from this world's start on."""
    return [line for line in lines if (m := STAMP.match(line)) and m.group() >= stamp]


def _walked(lines: list[str]) -> tuple[bool | None, str]:
    """Whether the follower walked back, and what says so. Any result but a pass is a no, whatever else is garbled."""
    read, garbled = [], None
    for line in lines:
        try:
            read += [_typed(f, FOLLOW, "dojo_brc_follow") for f in gates.raw([line], "dojo_brc_follow")]
        except gates.Malformed as error:
            garbled = garbled or f"an unreadable line ({error})"
    ended = [f for f in read if f["result"] != "walking"]
    failed = next((f for f in ended if f["result"] != "pass"), None)
    if failed is None and (words := next((m.group(1) for line in lines if (m := NOT_WALKED.search(line))), None)):
        return False, f"{words}; {garbled or 'a line glued to other text'}"
    if garbled and failed is None:
        return None, garbled
    if not ended:
        return None, f"{len(read)} readings, none of them a result"
    last = failed or ended[0]
    at = (f"{last['result']} at {last['ms'] / 1000:.1f} s, {_say(last['yd'], '{:.1f} yd')} from the tank, "
          + ("past" if last["past"] else "not past") + " the landing")
    if failed:
        return False, at
    if last["yd"] is None or any(f["moved"] is None for f in read):
        return None, f"{at}; a reading is missing"
    # a late reading's yards are over all its seconds, as the dojo counts them
    jumped = any(f["moved"] > FOLLOW_JUMP_YD * max(1.0, (f["ms"] - before) / 1000)
                 for f, before in zip(read, [read[0]["ms"] - 1000] + [f["ms"] for f in read]))
    agrees = last["yd"] <= FOLLOW_YD and last["past"] and last["alive"] and last["ms"] <= FOLLOW_MS and not jumped
    return (True, at) if agrees else (None, f"{at}; its own numbers do not agree")


def _refused(server, mine: list[str]) -> bool:
    """Whether dungeon-clear failed to open the landing, in this world up to the run's own last line."""
    last = server.index(mine[-1]) if mine else len(server)
    return any(NOT_OPENED.search(line) for line in server[:last])


def read_follow(entry: dict, server, dc, errors, since: str, at=FOLLOW_AT) -> dict:
    """The follower check: the follower walked back, the run's first path to Karsh was complete, and dungeon-clear
    opened the landing in this world. A no to one of them is final, whatever else is wrong with the run; without one, a
    harness fault or a missing answer is no data."""
    found, named, mine = _open_run(FOLLOWER, entry, server, dc)
    _errors(found, errors)
    mine = mine or own_lines(server, *named)  # a no in either of two instances is one too
    walked, walk = _walked(mine)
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
    refused = _refused(server, mine)
    checks = dict(walked=dict(ok=walked, detail=walk),
                  path=dict(ok=None if first is None else first == "true",
                            detail="no such line" if first is None else f"the first one says complete={first}"),
                  opened=dict(ok=False if refused else True if opened else None,
                              detail="it failed, see the steep pass line in Server.log" if refused
                              else f"{opened} polygons" if opened else "no such line since the world's start"))
    answers = [check["ok"] for check in checks.values()]
    verdict = ("not passed" if False in answers
               else "passed" if all(answers) and not found.harness and not found.fault5 else "no data")
    return dict(verdict=verdict, start=FOLLOWER.key, seed=entry["seed"], spot=list(at),
                registered=tuple(at) == FOLLOW_AT, harness=found.harness,
                faults=_faults(found), look=found.look, checks=checks, session=entry["session"],
                instance=found.shown["instance"], dc=found.shown["dc"])


# The report


def _say(value, form: str = "{}") -> str:
    return "no data" if value is None else form.format(value)


def _yes(value: bool | None, unknown: str = "no data") -> str:
    return unknown if value is None else "yes" if value else "no"


def _faults(t: Try) -> list[str]:
    """A crash or a script's error is a finding even in a harness fault."""
    return [f"fault {n}: {why}" for n, why in ((1, None if t.harness else t.fault1), (5, t.fault5)) if why]


def verdict(t: Try) -> str:
    """What the table reads a try as. A ruled one says so, and is never shown as read."""
    if t.ruling:
        also = ["disturbed"] * (t.disturbed and t.ruling["ruling"] != "disturbed")
        return "; ".join([f"ruled {t.ruling['ruling']}", *_faults(t), *also])
    if read := settled(t):
        read = {"lost": "lost pull"}.get(read, read) + ", disturbed" * (t.disturbed and read != "disturbed")
        return "; ".join([read, *_faults(t)])
    found = (["harness fault"] if t.harness else []) + _faults(t)
    if not found and t.pull is None:
        found = [f"no pull: the party died on its way ({t.died})" if t.died else "no pull"]
    return ", ".join([*filter(None, ["; ".join(found)]), *["disturbed"] * t.disturbed, "to look at"])


def _left_late(fight: dict, found: dict, reported: bool) -> str:
    """Whether a post holder left at LATE_STACKS or more in the fight. Where its end line is lost, or one of the run's
    beam lines can't be read, more may have left than the lines show. A build without the line says nothing about it."""
    if any(leave["post"] and leave["stacks"] >= LATE_STACKS for leave in fight["leaves"]):
        return "yes"
    if not reported:
        return "not reported"
    return "not known" if found["unreadable"] or fight["ms"] is None else "no"


def beam_summary(rows: list[dict]) -> dict:
    """Corla's fights together, each named by its seed, and by its pull where the run had more: gives each one its
    `left_late`, and leaves out a try with a fault, and one without a fight to read that a person ruled none or
    disturbed. What an open try shows counts as not known."""
    told = [row for row in rows if "beams" in row]
    reported = any(row["beams"]["lines"] for row in told)
    fights = []
    for row in told:
        for fight in row["beams"]["fights"]:
            fight["left_late"] = _left_late(fight, row["beams"], reported)
        ruling = (row["ruling"] or {}).get("ruling")
        if row["faults"] or ruling in ("disturbed", "none") and (row["harness"] or row["result"] is None):
            continue
        many = len(row["beams"]["fights"]) > 1
        fights += [(f"{row['seed']}" + (f" pull {fight['pull'] or 'not known'}" if many else ""), fight,
                    not row["open"]) for fight in row["beams"]["fights"]]

    def split(among, answer):
        """The names of the fights that answer yes, and of those whose answer is not known."""
        yes = [name for name, fight, sure in among if sure and answer(fight) == "yes"]
        return yes, [name for name, fight, _ in among if answer(fight) != "no" and name not in yes]

    def is_long(fight):
        if fight["ms"] is not None and fight["ms"] < LONG_FIGHT_MS or fight["handoffs"] == "no":
            return "no"
        return "yes" if fight["ms"] is not None and fight["handoffs"] == "yes" else "not known"

    worked, worked_unknown = split(fights, lambda fight: fight["handoffs"])
    late, late_unknown = split(fights, lambda fight: fight["left_late"])
    long, long_unknown = split(fights, is_long)
    long_late, long_late_unknown = split(
        [(name, fight, name in long) for name, fight, _ in fights if name in long + long_unknown],
        lambda fight: fight["left_late"])
    return dict(reported=reported, fights=[name for name, _, _ in fights], worked=worked, worked_unknown=worked_unknown,
                late=late, late_unknown=late_unknown, long=long, long_unknown=long_unknown, long_late=long_late,
                long_late_unknown=long_late_unknown)


def rows(tries) -> list[dict]:
    """The report's row of each try."""
    return [dict(seed=t.seed, verdict=verdict(t), faults=_faults(t), harness=t.harness, look=t.look, settled=settled(t),
                 open=t.open, ruling=t.ruling, disturbed=t.disturbed, named=t.named, doubt=t.doubt, spoiled=t.spoiled,
                 unproven=t.unproven, **t.shown) for t in tries]


def boss_report(part: Part, tries) -> dict:
    kills, lost = counts(tries)
    faults = [f"seed {t.seed}: {why}" for t in tries for why in _faults(t)]
    left, waits = unsettled(tries), sets_wait(tries)
    report = dict(boss=part.boss, label=part.label, start=part.key, kills=kills, lost_pulls=lost,
                  disturbed=[t.seed for t in tries if t.disturbed],
                  kills_range=list(kills_range(tries)), faults=faults,
                  harness_faults=[t.seed for t in tries if t.harness], to_look_at=[t.seed for t in tries if t.open],
                  stopped=stopped(tries), open=left,
                  sets_wait="yes" if waits else "no" if waits is False and not left and not faults else "undecided",
                  tries=rows(tries))
    if part.boss == "corla":
        report["beams"] = beam_summary(report["tries"])
    return report


def _follower_open(checks: list[dict]) -> list[str]:
    """What keeps the follower check from being settled; empty only when its last run passed at the registered spot and
    none of its runs has a mark."""
    if not checks:
        return ["the follower check has not run"]
    last, out = checks[-1], []
    if last["verdict"] != "passed":
        again = "" if last["verdict"] != "no data" else (
            ", its second time" if len(checks) > 1 else "; --resume with --follow-again runs it once more")
        out.append(f"the follower check reads {last['verdict']}{again}")
    if not last["registered"]:
        out.append("the follower check ran at another spot than the registered one")
    if marks := sum(len(check["look"]) for check in checks):
        out.append(f"the follower check has {marks} mark{'s' * (marks > 1)} to look at")
    return out


def first_answer(bosses: list[dict], checks: list[dict], faults: list[str], ended: list[str]) -> dict:
    """Whether the sets wait. "yes" for one boss that says so. "no" only when each boss is shown to say no, the follower
    check is settled, no fault is left to fix and nothing went wrong (`ended`); what is not shown is listed as open."""
    def of(boss):
        return f"{boss['label']}, {_range(boss)} real pulls"

    why = [of(boss) for boss in bosses if boss["sets_wait"] == "yes"]
    still = [*ended, *(f"{of(boss)} so far: {'; '.join(boss['open'])}" for boss in bosses if boss["open"]),
             *_follower_open(checks), *([f"faults to fix first: {len(faults)}"] if faults else [])]
    shown = [boss["boss"] for boss in bosses if boss["sets_wait"] == "no"]
    if missing := [part.label for part in PARTS if part is not FOLLOWER and part.boss not in shown]:
        still = still or ([] if why else [f"not shown to be settled: {', '.join(missing)}"])
    return dict(sets_wait="yes" if why else "undecided" if still else "no", waits_for=why, open=still)


def _range(boss: dict) -> str:
    low, high, pulls = boss["kills_range"]
    return (f"kills {low}" if low == high else f"kills {low} to {high}") + f" of {pulls}"


def _cells(row: dict, boss: str) -> list[str]:
    fought = row["result"] is not None
    blank = "no data" if row["began"] else "-"  # a fight whose end no line shows, or none
    death = row["first_death"]
    if death is not None:
        at = _say(death["ms"] and death["ms"] / 1000, "{:.1f} s")
        died = f"{at} {death['role']} by {_say(death['killer'])} ({_say(death['blow'])})"
    else:
        died = blank if not fought else "none" if row["settled"] == "kill" else "no data"
    cells = [str(row["seed"]), row["result"] or ("no data" if row["began"] else "no pull"),
             _say(row["ms"] / 1000, "{:.1f} s") if fought else blank,
             _say(row["boss_pct"], "{:.1f}%") if fought else blank, _say(row["alive"]) if fought else blank, died,
             ", ".join(f"{k} {_say(v)}" for k, v in {**row["avoidable"], **row["counted"]}.items())
             or (blank if boss in COUNTERS else "-")]
    if boss == "karsh":
        cells.append(_yes(row.get("near_30s")) if fought else blank)
    return cells + [row["verdict"]]


def _notes(row: dict) -> list[str]:
    at = f"seed {row['seed']}"
    notes = [f"{at} (plan {row['plan']}), harness fault{', to look at' * row['open']}: {why}" for why in row["harness"]]
    notes += [f"{at} (plan {row['plan']}), to look at: {why}" for why in row["look"]]
    if row["doubt"] and not row["named"]:
        waits = f" (plan {row['plan']}), to look at:" if row["result"] != "kill" and row["ruling"] is None else ","
        notes.append(f"{at}{waits} nobody can tell whether it was disturbed: {row['doubt']}")
    if row["open"] and not notes:
        notes = [f"{at} (plan {row['plan']}): {row['verdict']}"]
    if row["unproven"] and row["result"] != "kill":
        notes.append(f"{at} (plan {row['plan']}): {row['unproven']}, which only a win would need")
    if (ruling := row["ruling"]) is not None:
        notes.append(f"{at} (plan {row['plan']}), ruled {ruling['ruling']} by {ruling['by']}: {ruling['reason']}")
    if notes or row["faults"] or row["result"] is None:
        dc = row["dc"]
        notes.append(f"{at}, dungeon-clear: result {_say(dc['result'])}, reason {_say(dc['reason'])}, last status "
                     f"{_say(dc['last_status'])} ({row['session']}, instance {_say(row['instance'])})")
    notes += [f"{at}, {'disturbed' if row['disturbed'] else 'a named mob'}: {m['entry']} (spawn {m['spawn']}) "
              + ("fought already as his pull began" if m["reason"] == "fighting" and m["event"] == "join" else
                 f"{'joined his pull' if m['event'] == 'join' else 'died in his pull'} at {m['ms'] / 1000:.1f} s")
              for m in row["named"]]
    if row["walk_ins"]:
        notes.append(f"{at}, others were fighting already as the pull began: "
                     + ", ".join(f"{_say(m['entry'])} (spawn {_say(m['spawn'])})" for m in row["walk_ins"]))
    notes += [f"{at}, a later pull: {end['result']} after {end['ms'] / 1000:.1f} s, boss health "
              f"{_say(end['boss_pct'], '{:.1f}%')}, {_say(end['alive'])} alive" for end in row["later_pulls"]]
    notes += [f"{at}, chain {_say(c['chain'])}: {_say(c['end'])}"
              + ("" if c["end"] == "killed" else f", cut by {_say(c['cut_by'])}")
              + f", healer breaks {_say(c['heal_breaks'])}" for c in row.get("chains", ())]
    return notes


def _table(rows: list[list[str]], indent: str) -> list[str]:
    wide = [max(len(cells[i]) for cells in rows) for i in range(len(rows[0]))]
    return [indent + " | ".join(cell.ljust(w) for cell, w in zip(cells, wide)).rstrip() for cells in rows]


def _zone_note(boss: dict) -> list[str]:
    """Rom'ogg's `run_bots` and `stuck_bots` count to the edge of the bots' danger zone, which has moved twice."""
    zones = {}
    for row in boss["tries"]:
        if boss["boss"] == "romogg" and any(value is not None for value in row["counted"].values()):
            zones.setdefault(row["counted"]["danger_yd"], []).append(row["seed"])
    if len(zones) < 2:
        return []
    said = [f"{zone} yd in {_seeds(zones[zone])}" for zone in sorted(zone for zone in zones if zone is not None)]
    if None in zones:
        said.append(f"not on the line in {_seeds(zones[None])} (17 yd, or 16 in rounds 0 and 1)")
    return [f"  run_bots and stuck_bots count the bots in his danger zone, and that differs: {', '.join(said)}. They "
            "compare only where it is the same."]


def _beam_notes(boss: dict) -> list[str]:
    """Each of Corla's fights with its leaves and the two answers, then one line over them all."""
    out, total = [], boss["beams"]
    for row in boss["tries"]:
        if (found := row.get("beams")) is None:
            continue
        for fight in found["fights"]:
            said = ("" if fight["leaves"] else " not reported" if not total["reported"]
                    else " none that can be read" if fight["left_late"] == "not known"
                    else " none in this fight, though others have some")
            pull = f", pull {fight['pull'] or 'not known'}" if len(found["fights"]) > 1 else ""
            lasted = (f"the fight lasted {fight['ms'] / 1000:.1f} s" if fight["ms"] is not None
                      else "nobody read how long the fight lasted" if row["began"]
                      else "no line tells whether she was fought")
            out.append(f"  seed {row['seed']}{pull}, {lasted}. The leaves of her beams:{said}")
            if fight["leaves"]:
                out += _table([["member", "held a post", "stacks", "left at", "back after", "died", "feared"]] + [
                    [str(leave["member"]), _yes(bool(leave["post"])), str(leave["stacks"]),
                     f"{leave['left_ms'] / 1000:.1f} s",
                     "the fight ended" if leave["ended"] == "over" else f"{leave['back_ms'] / 1000:.1f} s",
                     _yes(bool(leave["died"])), _yes(bool(leave["feared"]))] for leave in fight["leaves"]], "    ")
            out.append(f"    hand-offs worked: {fight['handoffs']} ({fight['handoffs_why']}); a post holder left at "
                       f"{LATE_STACKS} or more: {fight['left_late']}")
        out += [f"    can't be read: {why}" for why in found["unreadable"]]

    def of(names):
        return f"{len(names)}" + (f" ({_seeds(names)})" if names else "")

    def unknown(key):
        return f", not known in {of(total[key])}" if total[key] else ""

    def late(key):
        """Never "in 0" while the leaves of one fight are not known."""
        said = f", in {of(total[key])}" if total[key] or not total[f"{key}_unknown"] else ""
        return f"; a post holder left at {LATE_STACKS} or more" + (said + unknown(f"{key}_unknown")).removeprefix(",")
    if out:
        out.append(f"  All fights without a fault, {of(total['fights'])}: hand-offs worked in {of(total['worked'])}"
                   f"{unknown('worked_unknown')}{late('late')}. Of these, {LONG_FIGHT_MS // 1000} s or more with "
                   f"working hand-offs: {of(total['long'])}{unknown('long_unknown')}"
                   + (late("long_late") if total["long"] or total["long_unknown"] else "")
                   + ". The runner decides nothing from this.")
    return out


def _session_text(report: dict, label: str) -> list[str]:
    """How the session went, what its runs rested by, and what is left."""
    errors = [report[k] for k in ERRORS if k in report]
    state = (f"stopped on an error: {'; '.join(errors)}" if errors else
             f"paused: {report['paused']}" if report.get("paused") else
             "finished" if report["finished"] else "not finished")
    out = [f"{label}: {state} ({report['out']})"]
    rested = report.get("settings", "not measured")
    out.append("Rest settings: " + (rested if isinstance(rested, str) else ", ".join(f"{k} {v}" for k, v in rested.items())))
    if "shutdown_error" in report:
        out.append("Its world may still run: `realm world-stop` ends it")
    out += [f"T{sets.how_ended(end)[1:]} {end['when']}: {end.get('reason', 'no reason yet')} ({end['log']})"
            for end in report.get("world_ended", [])]
    if report["left"]:
        out.append(f"Left to run: {', '.join(report['left'])}")
    return out


def _voids_text(report: dict) -> list[str]:
    return ["Paused by the machine's guard, so void; the seed runs again: " + "; ".join(
        f"{v['set']} seed {v['seed']} (plan {v['plan']}, {v['void']}{', read as: ' + v['read'] if 'read' in v else ''})"
        for v in report["voids"])] * bool(report["voids"])


def _cooled_note(row: dict) -> list[str]:
    """When Karsh's armour ran out in a try; nothing for an older log, which doesn't tell."""
    if (cooled := row.get("cooled")) is None:
        return []
    if cooled == "unreadable":
        return [f"seed {row['seed']}: when his armour ran out can't be read"]
    times = ", ".join(f"at {c['at_ms'] / 1000:.1f} s for {c['ms'] / 1000:.1f} s ("
                      + (f"he was on {', '.join(c['on'])}" if c["on"] else "no state line says whom he was on") + ")"
                      for c in cooled)
    return [f"seed {row['seed']}: his armour " + (f"ran out {times}" if times else "never ran out")]


def _tries_text(boss: dict) -> list[str]:
    """A boss's table and its notes."""
    head = ["seed", "end", "time", "boss health", "alive", "first death", "hits",
            *(["all within 100 yd by 30 s"] if boss["boss"] == "karsh" else []), "reads as"]
    out = _table([head] + [_cells(row, boss["boss"]) for row in boss["tries"]], "  ")
    limits = sorted({str(row.get("pause_s")) for row in boss["tries"]})
    out.append(f"  a paused run gives up after, by the records: {', '.join(limits)} s")
    out += _zone_note(boss)
    out += [f"  {note}" for row in boss["tries"] for note in _cooled_note(row) + _notes(row)]
    return out + (_beam_notes(boss) if "beams" in boss else [])


def text(report: dict) -> str:
    """The report for a reader. Its first line says what it is."""
    out = [report["diagnosis"], "", *_session_text(report, LABEL), f"The sets wait: {report['sets_wait']}"]
    out += [f"  because: {why}" for why in report["waits_for"]] + [f"  open: {why}" for why in report["open"]]
    if report["faults_first"]:
        out.append("Faults to fix before the sets run: " + "; ".join(report["faults_first"]))
    out += _voids_text(report)
    for n, check in enumerate([*report["follower_before"], *filter(None, [report["follower"]])]):
        x, y, z, past = check["spot"]
        out += ["", f"{FOLLOWER.label}{', once more' if n else ''} ({check['start']}, seed {check['seed']}): "
                    f"{check['verdict']}",
                f"  set down at {x:.2f} {y:.2f} {z:.2f} once the tank is past x {past:.2f}, "
                + ("the registered spot" if check["registered"] else "NOT the registered spot")]
        out += [f"  {words}: {_yes(check['checks'][name]['ok'])} ({check['checks'][name]['detail']})" for name, words in
                (("walked", "the follower walked back to the tank"), ("path", "the first path to Karsh was complete"),
                 ("opened", "the landing was opened in this world"))]
        out += [f"  {why}" for why in [f"harness fault: {h}" for h in check["harness"]] + check["faults"]
                + [f"to look at: {look}" for look in check["look"]]]
    words = dict(yes="for him the sets wait", no="for him the sets need not wait", undecided="undecided")
    for boss in report["bosses"]:
        if not boss["tries"]:
            continue
        marks = f" ({_range(boss)}, by how they are ruled)" if boss["to_look_at"] else ""
        disturbed = f"{len(boss['disturbed'])}" + (f" ({_seeds(boss['disturbed'])})" if boss["disturbed"] else "")
        out += ["", f"{boss['label']} ({boss['start']}): kills {boss['kills']}, lost pulls {boss['lost_pulls']}, "
                    f"disturbed {disturbed}, faults {len(boss['faults'])}, "
                    f"harness faults {len(boss['harness_faults'])}, to look at "
                    f"{len(boss['to_look_at'])}{marks}; stopped by: {boss['stopped'] or 'nothing yet'}; "
                    f"{words[boss['sets_wait']]}", *_tries_text(boss)]
    if any(boss["tries"] for boss in report["bosses"]):
        out += ["", "Mobs that fought already as a pull began are named above. A group that was dead by then leaves no "
                    "line, so nobody can name it."]
    return "\n".join(out) + "\n"


def _write(out: Path, report: dict, game: Diagnosis) -> None:
    """Both forms. The JSON's first line holds the notice too, so that nobody reads it as a gate's report."""
    body = json.dumps(report, indent=2).replace("{\n  ", "{", 1)
    (out / f"{game.file}.json").write_text(body, encoding="utf-8")
    (out / f"{game.file}.txt").write_text(game.text(report), encoding="utf-8")


# The session


def _keep_errors(layout, out: Path, session: dict) -> None:
    path = Path(layout.logs) / "Errors.log"
    if path.is_file() and path.stat().st_mtime >= session["started_at"]:
        shutil.copyfile(path, out / session["name"] / "Errors.log")


class Sessions(sets.Sessions):
    """The sets' sessions, which also keep Errors.log whole: some script errors are written nowhere else."""

    def end(self, where) -> None:
        session = self.live
        try:
            super().end(where)
        finally:
            if session is not None:
                _keep_errors(self.layout, self.out, session)


@dataclass
class Found:
    """The run's directory, read: what it holds that counts, and what the guard paused."""
    tries: dict[str, list[Try]]  # each boss's in seed order, without the void ones
    checks: list[dict]  # the follower check's runs, without the void ones: one, or two where the first read "no data"
    voids: dict[str, dict]
    unread: str | None  # why the guard's file can't be used
    held: dict[str, Try] = field(default_factory=dict)  # by plan, how a void try reads: it counts for nothing


class Diagnosis:
    """What a session plays and what its report says: here `realm diag`'s."""
    kind, label, noun, no_part = KIND, LABEL, "diagnosis", "the diagnosis holds no part"
    folder, file = "brc-diag", "diag-report"
    parts, one_world = PARTS, False  # whether a call starts one world at most
    sessions = Sessions

    def begin(self, checked: sets.Checked) -> dict:
        """What a new run's state.json holds beside the session's own."""
        return {}

    def admit(self, layout, out: Path, state: dict, parts, reason: str | None, resumed: bool) -> None:
        """Refuse a call that must not run, before anything starts; `state` takes the reason."""
        sets._explain(out if resumed else None, state if resumed else {}, reason)

    def world_lines(self, dc: list[str], since: str) -> list[str]:
        """What of a session's DungeonClear.log its tries are read from: all of it, the worlds before its own too."""
        return dc

    def read_try(self, part: Part, entry: dict, server, dc, errors) -> Try:
        return read_try(part, entry, server, dc, errors)

    def jobs(self, parts, found: Found, again: bool) -> list[tuple[Part, int]]:
        return _jobs(parts, found, again)

    def notice(self) -> dict:
        """The report's first key: what it is."""
        return dict(diagnosis=NOTICE)

    def held(self, out: Path, state: dict, t: Try | None) -> dict:
        """What the report says of a void try beside its plan and why it is void."""
        return {}

    def findings(self, out: Path, state: dict, found: Found, ended: list[str], left: list[str]) -> dict:
        """The report's own part. `ended`: how the last session went wrong; `left`: the parts with something to run."""
        bosses = [boss_report(part, found.tries[part.name]) for part in PARTS if part is not FOLLOWER]
        faults = [f"{boss['label']} {why}" for boss in bosses for why in boss["faults"]]
        for check in found.checks:
            faults += [f"{FOLLOWER.label}: {why}" for why in check["faults"]]
            if check["verdict"] == "not passed":
                failed = [name for name, asked in check["checks"].items() if asked["ok"] is False]
                faults.append(f"{FOLLOWER.label} did not pass ({', '.join(failed)})")
        return dict(faults_first=faults, follower=found.checks[-1] if found.checks else None,
                    follower_before=found.checks[:-1], bosses=bosses,
                    **first_answer(bosses, found.checks, faults, ended))

    def unread(self, why: str | None = None) -> dict:
        """`findings` where nothing was read, or where the folder can't be."""
        return dict(sets_wait="undecided", waits_for=[], open=[why] if why else [], faults_first=[], follower=None,
                    follower_before=[], bosses=[])

    def text(self, report: dict) -> str:
        return text(report)


DIAGNOSIS = Diagnosis()


def _read(out: Path, state: dict, rulings: dict, live: tuple[str, Path] | None = None,
          game: Diagnosis = DIAGNOSIS) -> Found:
    """From the kept logs; for the session `live` names, from the realm's own."""
    logs = {}
    for session in state["sessions"]:
        folder = live[1] if live is not None and session["name"] == live[0] else out / session["name"]
        errors = folder / "Errors.log"
        since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(session["started_at"])))
        logs[session["name"]] = dict(server=sets._lines(folder / "Server.log"),
                                     dc=game.world_lines(sets._lines(folder / "DungeonClear.log"), since), since=since,
                                     errors=sets._lines(errors) if errors.is_file() else None)
    found = Found({part.name: [] for part in game.parts if part is not FOLLOWER}, [], {}, None)
    try:
        found.voids = _paused(out, state)
    except sets.VoidsUnread as error:
        found.unread = str(error)
    runs: dict[str, Try | None] = {}
    for i, entry in enumerate(state["runs"]):
        runs[entry["plan"]] = None
        log = logs[entry["session"]]
        part = next(part for part in game.parts if part.name == entry["set"])
        if void := entry["plan"] in found.voids:
            if part is FOLLOWER:
                continue
        after = next((e["errors_from"] for e in state["runs"][i + 1:] if e["session"] == entry["session"]), None)
        errors = None if log["errors"] is None else list(enumerate(log["errors"], 1))[entry["errors_from"]:after]
        if part is FOLLOWER:
            check = read_follow(entry, log["server"], log["dc"], errors, log["since"], state["follow_at"])
            if found.unread:
                check["verdict"] = "no data" if check["verdict"] == "passed" else check["verdict"]
                check["look"].append(found.unread)
            found.checks.append(check)
            continue
        t = game.read_try(part, entry, log["server"], log["dc"], errors)
        t.shown["launched"] = i + 1  # its place among the folder's runs, as they were launched
        if void:
            found.held[entry["plan"]] = t
            continue
        runs[entry["plan"]] = t if part.boss else None  # a full run is no try at a boss
        if found.unread:  # it may have been paused: no fault 1, not disturbed, no kill or loss until a person rules
            t.fault1, t.named, t.died, t.spoiled = None, [], None, None
            t.look.append(found.unread)
        found.tries[part.name].append(t)
    for tries in found.tries.values():
        tries.sort(key=lambda t: t.seed)
    _rule(rulings, runs)
    return found


def _jobs(parts, found: Found, again: bool = False) -> list[tuple[Part, int]]:
    """The next seed of every part with something left to run, in the session's order. The follower check runs once, and
    once more only by --follow-again (`again`)."""
    checks = found.checks
    follow = 1 if not checks or again and _final(found) is None else None
    ahead = [(part, follow if part is FOLLOWER else next_seed(found.tries[part.name])) for part in parts]
    return [(part, seed) for part, seed in ahead if seed is not None]


def _final(found: Found) -> str | None:
    """Why the follower check does not run once more, or None: only after one run that read "no data"."""
    if not found.checks:
        return "the follower check has not run; --resume alone runs it"
    if found.unread:
        return found.unread
    if len(found.checks) > 1:
        return "the follower check has run twice"
    read = found.checks[0]["verdict"]
    return None if read == "no data" else f"the follower check reads {read}, which is final"


def _refusal(found: Found, jobs) -> str | None:
    """Why no more runs start, whatever is left."""
    if seeds := [str(t.seed) for tries in found.tries.values() for t in tries if t.entrance_stage]:
        return (f"seed {', '.join(seeds)} began at the entrance and logged a later start's dojo_brc_stage line: the "
                "harness changes ordinary runs, so nothing more runs")
    if found.unread:
        return f"{found.unread}; nobody knows which tries were paused, so nothing more runs until it is mended"
    for part, seed in jobs[:1]:
        paused = [v["void"] for v in found.voids.values() if (v["set"], v["seed"]) == (part.name, seed)]
        if len(paused) >= MAX_VOIDS:
            return (f"{part.label} seed {seed} was paused by the machine's guard {len(paused)} times "
                    f"({'; '.join(paused)}), so it does not run again until a person has looked")
    return None


def _ask(client, text: str) -> str:
    return (client.command(f"dojo brcfollow {text}") or "").strip()


def _status(entry: dict, reply: str) -> bool:
    """Keep the check's own state; True once it is over."""
    if (found := FOLLOW_STATUS.fullmatch(reply)) is None:
        entry["follow"] = f"an unexpected answer ({len(reply)} chars)"
        return False
    entry["follow"] = found.group(1) + ("" if found.group(2) == "none" else f" {found.group(2)}")
    entry["armed"] = found.group(1) not in ("idle", "done", "failed")
    return found.group(1) in ("done", "failed")


def _follow_step(layout, entry: dict, at) -> str | None:
    """One poll of the follower check: its start, then its state; a reason once the run is no longer needed. A call that
    fails is made again at the next poll, and two in a row end the session."""
    begun = "follow" in entry
    entry.setdefault("armed", True)
    try:
        with world.ra(layout) as client:
            reply = _ask(client, "status" if begun else "start " + " ".join(f"{v:.2f}" for v in at))
    except (RaError, OSError):
        if not world.running(layout):
            return None  # the next poll sees it
        entry["unanswered"] = entry.get("unanswered", 0) + 1
        if entry["unanswered"] > 1:
            raise
        return None
    failed = entry.pop("unanswered", 0)
    if begun:
        return f"the follower check is over: {entry['follow']}" if _status(entry, reply) else None
    # busy after a call that failed: that call did start it
    if reply == "dojo brcfollow: started" or (failed and reply == "dojo brcfollow: busy"):
        entry["follow"] = "started"
        return None
    entry["follow"] = "busy" if reply == "dojo brcfollow: busy" else f"an unexpected answer ({len(reply)} chars)"
    entry["refused"] = True
    return f"the follower check did not start: {entry['follow']}"


def _disarm(layout, entry: dict) -> bool:
    """End a check that its run left waiting: it could set down a follower of a later party. Its state is asked first,
    which is why it never finished. False when only a new world ends it."""
    try:
        with world.ra(layout) as client:
            reply = _ask(client, "status")
            if not entry.get("refused"):  # one that never started keeps that as its reason
                _status(entry, reply)
            return _ask(client, "stop") == "dojo brcfollow: stopped"
    except (RaError, OSError):
        return False
    finally:
        entry["armed"] = False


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
    plan cut off before its launch runs again. Where the session's world ended by itself or hung, that is the finding.
    A record whose group nobody can read, since the runner never closed that world, is `unsaved`: a win says nothing, a
    loss stays one (PM, 2026-12-30), but for a record that names another rest setting."""
    if (cut := state["inflight"]) is not None:
        launch, _ = sets.plan_events(sets._dc_log(layout) + (out / cut["session"] / "DungeonClear.log",), cut["plan"])
        record = sets.find_record(layout, cut["plan"])
        if launch or record is not None:
            state["runs"].append(dict(cut, run=launch or record.get("runId") or "?", record=None, manual=False,
                                      pending=True))
        else:
            state["faults"].append(dict(cut, why="cut off before its launch"))
        state["inflight"] = None
    ended = {end["session"]: end for end in state.get("world_ended", [])}
    for entry in state["runs"]:
        if entry.pop("pending", False):
            state.pop("faults_in_row", None)  # it launched, also where the runner stopped before it read so
            if (end := ended.get(entry["session"])) is not None:  # under it, or before the runner was done with it
                entry.update(gone=True, hung=bool(end.get("hung")))
            entry["record"] = record = sets.find_record(layout, entry["plan"])
            if record is None:
                entry["cut"] = not entry.get("gone")
            elif record.get("result") != sets.SETUP_FAILED:
                spec = _spec(entry["set"])
                if why := sets.mismatch(record, TABLE, spec, entry["seed"]):
                    entry["mismatch"] = why
                else:
                    entry["gear"], why = sets.dressed(layout, spec, record)
                    if (why and entry["gear"] is None and entry["set"] != FOLLOWER.name
                            and sets.never_closed(state, entry["session"])
                            and not rest.names_another(record, TABLE.rest)):
                        entry["unsaved"] = why
                        continue
                    if why:
                        entry["gear_fault"] = why
                    if why := sets.rested(TABLE, record):
                        entry["rest_fault"] = why


def _spec(name: str) -> sets.SetSpec:
    return sets.SetSpec(name, LEVEL, ILVL, 1, FIRST_SEEDS)


def _state(out: Path, game: Diagnosis = DIAGNOSIS) -> dict:
    try:
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LayoutError(f"{out.name} holds no readable state.json ({type(error).__name__})") from error
    if not isinstance(state, dict) or state.get("kind") != game.kind:
        raise LayoutError(f"{out.name} is no {game.noun}")
    return state


def _resumed(layout, out: Path, checked: sets.Checked, parts, reason: str | None, game: Diagnosis) -> dict:
    state = _state(out, game)
    if state.get("source") != checked.source:
        raise LayoutError(f"the {game.noun} to resume is another build's or another commit's, or its rows changed; "
                          "start a new one (--report still reads it)")
    now = dict(sql=checked.sql, cap=checked.cap, overlay=layout.rules_overlay)
    if changed := [name for name, value in now.items() if state.get(name) != value]:
        raise LayoutError(f"the realm's {', '.join(changed)} changed since the run began; start a new one")
    if why := gear.refuse_older(state) or rest.refuse_older(state, TABLE.rest):
        raise LayoutError(f"the {game.noun} can't be resumed: {why}")
    died = [session for session in state["sessions"][-1:] if "native_logs" not in session]
    sets._recover_logs(layout, out, state)
    for session in died:  # its runner died before it kept the logs; none are kept of another world's
        if session["native_logs"]:
            _keep_errors(layout, out, session)
    sets._save(out, state)
    game.admit(layout, out, state, parts, reason, True)  # a refusal names a log that is there
    _settle(layout, out, state)
    return state


def _follow_at(state: dict, at) -> None:
    """Keep the follower check's spot with the run: the registered one unless told otherwise."""
    if at is None:
        state.setdefault("follow_at", list(FOLLOW_AT))
        return
    at = [float(v) for v in at]
    if len(at) != 4 or not all(map(math.isfinite, at)):
        raise LayoutError("--follow takes four numbers: X Y Z of the spot above the landing, and the x past it")
    if any(entry["set"] == FOLLOWER.name for entry in state["runs"]) and at != state["follow_at"]:
        raise LayoutError("the follower check has run at another spot; resume without --follow")
    state["follow_at"] = at


def _conclude(out: Path, state: dict, parts, rulings: dict, report: dict, game: Diagnosis) -> None:
    """The report's findings, from the run's directory alone."""
    found, again = _read(out, state, rulings, game=game), state.get("follow_again", False)
    if not game.jobs(parts, found, again):
        report["paused"] = None  # nothing asked for is left to pause
    if (end := sets._no_reason_yet(state)) is not None:
        if (void := found.voids.get(end["plan"])) is not None:  # the guard's file names its try by now
            sets._guard_held(state, end, void)
        else:  # an error, also if the runner had no time to say so
            report.setdefault("error", sets._ended_text(end))
    if state.get("world_ended"):
        report["world_ended"] = state["world_ended"]
    left = [part.name for part, _ in game.jobs(game.parts, found, again)]
    ended = [f"the session stopped on an error: {report[k]}" for k in ERRORS if report.get(k)]
    ended += [f"the session is paused: {report['paused']}"] if report.get("paused") else []
    ended += [found.unread] if found.unread else []
    report.update(finished=not left and not any(k in report for k in ERRORS), left=left,
                  never_launched=sum(fault["plan"] not in found.voids for fault in state["faults"]),
                  voids=[dict(plan=plan, set=v["set"], seed=v["seed"], void=v["void"],
                              **game.held(out, state, found.held.get(plan))) for plan, v in found.voids.items()],
                  **game.findings(out, state, found, ended, left))


def _blank(state: dict, out: Path, game: Diagnosis) -> dict:
    return dict(**game.notice(), kind=game.kind, format=1, out=str(out), source=state["source"], sql=state["sql"],
                overlay=state["overlay"], rows=state.get("rows"), settings=state.get("settings", "not measured"),
                paused=None)


def still_held(state: dict) -> bool:
    """Whether a run's runner still holds it, or was killed: its last try or its last session's logs aren't kept."""
    return (state["inflight"] is not None or any("pending" in entry for entry in state["runs"])
            or any("native_logs" not in session for session in state["sessions"][-1:]))


def reread(out, game: Diagnosis = DIAGNOSIS) -> dict:
    """The report again from the run's directory alone, with the rulings and the guard's notes as they are now. Nothing
    starts, no realm is asked, and state.json stays as it is."""
    out = Path(out)
    state = _state(out, game)
    if still_held(state):
        raise LayoutError(f"the {game.noun} is not settled: its runner still holds it, or was killed. Then `realm "
                          "world-stop` ends its world, and --resume goes on")
    report = dict(_blank(state, out, game), sessions=len(state["sessions"]), **state.get("ended", {}))
    _conclude(out, state, game.parts, read_rulings(out), report, game)
    _write(out, report, game)
    return report


def run(layout, only=None, resume=None, follow=None, follow_again=False, at_once: int = 1, reason=None,
        log=print, game: Diagnosis = DIAGNOSIS) -> dict:
    if at_once != 1:
        raise LayoutError(f"realm diag runs one party at a time (N = 1), not {at_once}: the bots' plan reports name no "
                          "instance, so with two parties at once nobody can tell whose they are")
    if only and (unknown := [name for name in only if name not in [part.name for part in game.parts]]):
        raise LayoutError(f"{game.no_part} {', '.join(unknown)}")
    parts = [part for part in game.parts if not only or part.name in only]
    if follow_again and not resume:
        raise LayoutError("--follow-again runs the check of an earlier diagnosis once more, so it needs --resume")
    if follow_again and FOLLOWER not in parts:
        raise LayoutError("--follow-again runs the follower check, and --only leaves it out")
    checked = sets.check(layout, TABLE)
    if resume:
        out = Path(resume)
        state = _resumed(layout, out, checked, parts, reason, game)
    else:
        out = Path(layout.data) / "runs" / f"{time.strftime('%Y%m%d_%H%M%S')}-{game.folder}-{uuid.uuid4().hex[:8]}"
        state = dict(kind=game.kind, format=1, source=checked.source, sql=checked.sql, cap=checked.cap, rows=checked.rows,
                     overlay=layout.rules_overlay, quality=gear.QUALITY, settings=dict(TABLE.rest), sessions=[],
                     runs=[], faults=[], inflight=None, **game.begin(checked))
        game.admit(layout, out, state, parts, reason, False)
    if FOLLOWER in game.parts:
        _follow_at(state, follow)
    rulings = read_rulings(out)
    found = _read(out, state, rulings, game=game)  # a ruling that fits no try is refused before anything starts
    if follow_again and (why := _final(found)):
        raise LayoutError(f"--follow-again: {why}")
    if FOLLOWER in game.parts:
        state["follow_again"] = follow_again  # as this session was asked: until it ran, the check is left to run
    out.mkdir(parents=True, exist_ok=bool(resume))
    sets._save(out, state)
    report = dict(_blank(state, out, game), preflight=checked.preflight)
    sessions, begun = game.sessions(layout, out, state, game.label, log), len(state["sessions"])

    def where(when: str) -> tuple[dict, bool]:
        """Where the run is, and whether its try is under way: its record ends it, as in the sets."""
        under_way = attempt and (plan is None or not sets.over(layout, plan))
        return dict(when=(when if under_way else "after {}").format(f"{part.label} seed {seed}"), set=part.name,
                    seed=seed, plan=plan if under_way else None), under_way

    def keep_count() -> None:
        if 0 < faults_in_row < sets.FAULTS_IN_ROW:  # a reason is no word on them: a resume counts on
            state["faults_in_row"] = faults_in_row

    def at_its_end() -> dict:
        """Where the run is as its world is found gone or hung, for `note_end`."""
        keep_count()
        return where("at {}")[0]

    def by_itself(when: str) -> None:
        """The world is gone, and the runner did not stop it: the sets' own rule."""
        log(f"{game.label}: the world went down")
        keep_count()
        sessions.by_itself(*where(when))

    def keep_not_noted() -> None:
        """A plan the guard held before the runner noted goes to the faults, as in the sets. Known by name, it excuses
        no later end of a world whose plan nobody read."""
        known = {entry["plan"] for entry in [*state["runs"], *state["faults"]]}
        if new := [dict(set=void["set"], seed=void["seed"], session=None, plan=name,
                        why="held before the runner noted its plan")
                   for name, void in found.voids.items() if name not in known]:
            state["faults"] += new
            sets._save(out, state)

    faults_in_row = state.get("faults_in_row", 0)
    part = seed = plan = None  # the last try; its plan once the runner knows it
    attempt = False  # it is not over yet
    try:
        while True:
            if sessions.last_plan is not None:
                sets._drain(layout, sessions.last_plan)
            for entry in state["runs"]:
                if (sessions.live is not None and entry["session"] == sessions.live["name"] and entry.get("armed")
                        and world.running(layout)):
                    if not _disarm(layout, entry) and world.running(layout):
                        log(f"{game.label}: the follower check does not stop, so the next run gets a new world")
                        sessions.end(at_its_end)
                    sets._save(out, state)
            if sessions.up and not world.running(layout):  # since the last try, or under the commands above
                by_itself("after {}")
            found = _read(out, state, rulings, sessions.live and (sessions.live["name"], Path(layout.logs)), game)
            keep_not_noted()
            jobs = game.jobs(parts, found, follow_again)
            if why := _refusal(found, jobs):
                raise world.WorldError(why)
            if not jobs:
                break
            if game.one_world and sessions.live is None and len(state["sessions"]) > begun:
                raise world.WorldError(f"one call starts one world, and this one's is gone; {jobs[0][0].label} seed "
                                       f"{jobs[0][1]} is next, with --resume and --reason \"...\"")
            (part, seed), plan, attempt = jobs[0], None, True
            if sessions.live is None and (why := sessions.boot()):
                report["paused"] = why
                break
            entry: dict = {}

            def started(its_plan, part=part, seed=seed):
                nonlocal plan
                plan = its_plan
                state["inflight"] = dict(set=part.name, seed=seed, session=sessions.live["name"], plan=plan,
                                         errors_from=len(sets._lines(Path(layout.logs) / "Errors.log")))
                sets._save(out, state)

            def launched(plan, run, entry=entry):
                entry.update(state["inflight"], run=run, record=None, manual=False, pending=True)
                state["inflight"] = None
                state["runs"].append(entry)
                state.pop("faults_in_row", None)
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
                    entry.update(record=sets.find_record(layout, entry["plan"]), gone=not world.running(layout))
                    entry.pop("pending")
                    faults_in_row = 0
                else:
                    cut = state["inflight"] or dict(set=part.name, seed=seed, session=sessions.live["name"], plan=None)
                    state["faults"].append(dict(cut, why=str(fault)))
                state["inflight"] = None
                sets._save(out, state)
                before = faults_in_row
                if not entry:
                    faults_in_row += cut["plan"] not in sets.voids(out)  # a paused world launches nothing
                log(f"{fault}; " + ("a harness fault" if entry else "the plan never launched, so the seed runs again"))
                if faults_in_row >= sets.FAULTS_IN_ROW:
                    if state.pop("faults_in_row", None):  # a person's to lift, and the count begins again
                        sets._save(out, state)
                    raise world.WorldError(f"{faults_in_row} plans in a row never launched a run; the last: {fault}")
                if not world.running(layout):
                    by_itself("under {}" if entry else "before {} launched")
                    faults_in_row = before  # the guard held it after all
                    continue
            else:
                faults_in_row = 0
                sessions.last_plan = result["plan"]
                entry.update(record=result["record"], gear=result["gear"], manual=result["manual"],
                             gone=result["world_gone"])
                entry.pop("pending")
                sets._save(out, state)
                if result["world_gone"]:
                    by_itself("under {}")
                    continue
            attempt = False
            if world.running(layout) and (why := presence.owner_offline(layout, log, label=game.label)):
                report["paused"] = why
                break
        if sessions.up and not world.running(layout):  # a pause is no answer to that
            by_itself("after {}")
    except sets.WorldEnded as error:
        report.update(error=str(error), paused=None)  # a plain resume would be refused
    except sets.VoidsUnread as error:
        report.update(error=str(error), paused=None)
        if sessions.up and not world.running(layout):  # the file says nothing of that
            end = sessions.note_end(where("at {}")[0])
            report["error"] = f"{sets._ended_text(end)} ({error})"
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError) as error:
        report["error"] = world.ra_error_text(error)
        if isinstance(error, world.StartExited):  # no try was in it
            sessions.note_end(where("while it started for {}")[0], reason="it never came up; no reason asked")
        if sessions.up and not world.running(layout):  # it died under one of the runner's commands
            try:
                by_itself("at {}")
            except sets.WorldEnded as ended:
                report["error"] = f"{ended} ({report['error']})"
            except sets.VoidsUnread as unread:
                report["error"] = f"{sets._ended_text(sets._no_reason_yet(state))} ({report['error']}; {unread})"
    finally:
        try:
            try:
                # Ctrl+C never takes the world along (it is in a process group of its own), and an error may be named
                # nowhere above: look once more, or its end is hidden.
                if sessions.up and not world.running(layout):
                    sessions.note_end(at_its_end())
            finally:
                sessions.end(at_its_end)
        except Exception as error:  # the report is always written
            report["shutdown_error"] = f"{type(error).__name__}: {world.ra_error_text(error)}"
        sets.say_hung(state, report)
        report.update(finished=False, left=[part.name for part in parts], sessions=len(state["sessions"]), voids=[],
                      **game.unread())
        if state.get("world_ended"):  # also in the report of a run that can't be read
            report["world_ended"] = state["world_ended"]
        try:
            _settle(layout, out, state)
            state["ended"] = {k: report[k] for k in ("paused", *ERRORS) if report.get(k)}
            sets._save(out, state)
            _conclude(out, state, parts, rulings, report, game)
        except Exception as error:
            report["read_error"] = f"{type(error).__name__}: {error}"
            report.update(game.unread(f"the run's folder could not be read: {report['read_error']}"))
        _write(out, report, game)
    return report
