"""`realm brc-rounds`: the registered rounds on a new Blackrock Caverns build, before its sets (PM, 2026-12-25). A round is
a diagnosis' tries (brc_diag) with registered seeds and a registered end, so which seeds run and when a round is over is
one table here (PLANS), and nothing of it can be typed but the plan's name, which every new start needs:

  r4, the first build's
    romogg-readings   from the entrance, seeds 1-5: all five, no verdict
    romogg            the same start, seeds 32-41: all ten. 8 or more wins: the sets may start; 4 to 7: improve first; 3
                      or fewer: question the approach
    corla, beauty     their later starts, seeds 1-5 and 42-46: three wins or three losses
    full              one run from the entrance to its end, seed 47: no verdict

  r5, the next one's, after a repair at Rom'ogg and one that keeps members from sinking through the floor, as two did
  in Beauty's room on r4 and as they could in Corla's. No answer of r4 carries over (PM, 2026-12-31)
    romogg-again      from the entrance, seeds 48-52: all five. 4 or 5 wins: the sets may start; 3: the next round; 2 or
                      fewer: stop, to the PM
    romogg-more       the same start, seeds 53-57, only where those five are settled at exactly 3 wins: all five. 8 or
                      more wins of the ten: the sets may start; else to the PM
    corla-again       as corla, seeds 77-81
    beauty-again      as beauty, seeds 72-76
    full-again        as full, seed 58

  r5-rows, for r5's build once the world has other rows, which change Obsidius most (PM, 2026-12-31). It starts only when
  everything due in plan r5 is over on that build
    obsidius-rows     his later start, seeds 82-86: all five. 4 or 5 wins: the full run; else stop, to the PM
    full-rows         as full, seed 59, only where those five say so

A folder plays one plan, and whatever is asked of its rounds is asked of that plan's alone. A round that isn't due is
"not needed", by the rulings as they are when it is read. If it has run all the same, the PM reads it.

Every party is at level 82, item level 245. A try is read by the diagnosis' own rules: the boss's first pull decides, and
whatever is not shown to be a win or a loss waits for a person's ruling (rulings.json). It still spends its seed. What is
stricter, or new, here:

    Beauty        a puppy alive as she was engaged: a win says nothing, a loss stays a loss, and both count towards the
                  two disturbed tries that stop her. dungeon-clear 0039's room pulls tell of it, in the run's record;
                  where the harness's own count says otherwise, a person reads a win
    a stop        an early stop (two disturbed tries, two harness faults in a row, the same fault 1 twice) ends its boss
                  alone, over all his rounds in the order his tries were launched in, and he goes to the PM
    a torn line   a try waits for a person, won or lost, and the full run has no usable result (PM, 2026-12-30)
    one world     a call starts one world at most. Whatever took it down, going on needs --resume and --reason
    a seed once   a round does not start while another folder of the same build, whatever its name, has played one of its
                  seeds from the same start, or can't be read. The same commits under another configuration or binary
                  need a --reason that names what changed, and then the answer is never "yes" but "to the PM"

The full run is played as a set's run is, and read by the sets' own judge (`brc.judge`). The report says for each bar
whether the judge could read it, never what it says. Its folder is `<data>/runs/<stamp>-brc-rounds-<id>`, whose name and
kind are neither the sets' nor a stimulus's, so `realm sets` never takes the run for one of its own.

The report's first line answers whether the sets may start. "Yes" needs every round of the plan played that is due, the
wins its table asks for, no early stop, no try that waits for a person, no crash or hang under one, and a full run that
cleared the dungeon as a set counts it (PM, 2026-12-30): Karsh has no round of his own, and Obsidius only in r5-rows."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

from . import brc, brc_diag, gates, rest, sets
from .brc_diag import Part, Try, early_stop
from .layout import LayoutError

NOTICE = "These are the rounds before a build's sets, not a gate: no gate may read them."
KIND = "dojo-brc-rounds"
SCOPE = "This covers the rounds only: Karsh and Obsidius have none of their own in this plan."
SCOPES = {"r5-rows": "This covers Obsidius and one full run on new rows: Rom'ogg, Corla and Beauty had their rounds in plan "
                     "r5, and Karsh has none."}

ALL, THREE = "all its seeds", "three wins or three losses"
ENOUGH = 3  # THREE's wins or losses
MAY_START, IMPROVE_FIRST, QUESTION = "the sets may start", "improve first", "question the approach"
PLAY_ON, STOP = "play the next round", "stop, to the PM"
TO_ASK = "to the PM"  # with seeds played again the rounds never say yes by themselves either (PM, 2026-12-30)
WINS, LOSSES = "three wins", "three losses"
NOT_FROM_RUN = ("G8", "G9", "G10", "C8")  # the bars that read the stimuli
LABELS = {part.boss: part.label for part in brc_diag.PARTS}
# The lines that hold a try open where one can't be read (gates.torn): the judge's, and those with counts that a try shows.
# Beside the judge's fields each has the last one that is read of it, without which the line was cut.
LINES = {**brc.LINES, **{name: f"{brc.LINES.get(name, '')} {last}" for name, last in dict(
    dojo_brc_end="raz", dojo_brc_death="alive", dojo_brc_trash="reason", dojo_brc_beam="feared", dojo_brc_romogg="danger_yd",
    dojo_brc_chain="cut_by", dojo_brc_beauty="runty_hit", dojo_brc_obsidius="veil_max_d",
    dojo_brc_mech="karsh_plans").items()}}

FOLDER = re.compile(r"-brc-(?:diag|rounds)-")  # a folder of either, by its name
CHANGED = dict(worldserver_sha256="the worldserver", layout_sha256="the layout", rows_sha256="the world's rows",
               judge="the judge's commit")  # a configuration file by its name
ROOM_PULL = re.compile(r"meant=(?:none|\d+) in=(?:none|\d+(?:,\d+)*) boss=([01]) left=(na|\d+)")  # DcRoomPull::Text
# dungeon-clear's own lines (DcPullActions, DungeonClearRoomTrashValue, DcFirstContact); it has no record field for these
GIVEN_UP = re.compile(r"\badvanced-pull: .*(?:-> normal engage|handing to normal engage)")
ROOM_LEFT = re.compile(r"\broom-trash Rom'ogg Bonecrusher: kept=(\d+) ")
ROOM_GIVEN_UP = "room-clear gave up on Rom'ogg"
HE_CAME = (r"\[DC:{}\] first contact: Rom'ogg Bonecrusher \[OBJECTIVE\] "
           r".*\bparty already fighting: (\d+) \| pull phase (\d+)\b")


@dataclass(frozen=True)
class Round(Part):
    called: str  # as the report names it
    seeds: tuple[int, ...]
    ends: str
    answers: tuple[tuple[int, str], ...] = ()  # what its wins say: the fewest that give each answer, the most first
    after: Round | None = None  # it is due only where that round says PLAY_ON, and its answer counts both rounds' wins


ROUNDS = (Round("romogg-readings", "brc", "romogg", "Rom'ogg", "Rom'ogg, readings", tuple(range(1, 6)), ALL),
          Round("romogg", "brc", "romogg", "Rom'ogg", "Rom'ogg", tuple(range(32, 42)), ALL,
                ((8, MAY_START), (4, IMPROVE_FIRST), (0, QUESTION))),
          Round("corla", "brc-corla", "corla", "Corla", "Corla", tuple(range(1, 6)), THREE),
          Round("beauty", "brc-beauty", "beauty", "Beauty", "Beauty", tuple(range(42, 47)), THREE),
          Round("full", "brc", "", "The full run", "The full run", (47,), ALL))
AGAIN = Round("romogg-again", "brc", "romogg", "Rom'ogg", "Rom'ogg, again", tuple(range(48, 53)), ALL,
              ((4, MAY_START), (3, PLAY_ON), (0, STOP)))
NEW_ROWS = Round("obsidius-rows", "brc-obsidius", "obsidius", "Obsidius", "Obsidius, new rows", tuple(range(82, 87)), ALL,
                 ((4, PLAY_ON), (0, STOP)))
PLANS = dict(r4=ROUNDS, r5=(
    AGAIN,
    Round("romogg-more", "brc", "romogg", "Rom'ogg", "Rom'ogg, five more", tuple(range(53, 58)), ALL,
          ((8, MAY_START), (0, TO_ASK)), AGAIN),
    Round("corla-again", "brc-corla", "corla", "Corla", "Corla, again", tuple(range(77, 82)), THREE),
    Round("beauty-again", "brc-beauty", "beauty", "Beauty", "Beauty, again", tuple(range(72, 77)), THREE),
    Round("full-again", "brc", "", "The full run", "The full run", (58,), ALL)))
PLANS["r5-rows"] = (NEW_ROWS, Round("full-rows", "brc", "", "The full run", "The full run", (59,), ALL, (), NEW_ROWS))
FOLLOWS = {"r5-rows": "r5"}  # it starts only once that plan is over on the same build, on other rows than that one's
FIRST_PLAN = "r4"  # of a folder from before there were two, which names none
BY_NAME = {part.name: part for plan in PLANS.values() for part in plan}
NAMES = tuple(BY_NAME)


# The rules, over one round's tries


def ended(part: Round, tries) -> str | None:
    """Why no more seeds of the round run, or None. The tries come in the order they were launched in."""
    if part.boss and (why := early_stop(tries)):
        return why
    wins, losses = brc_diag.counts(tries)
    if part.ends == THREE and max(wins, losses) >= ENOUGH:
        return WINS if wins >= ENOUGH else LOSSES
    return None if set(part.seeds) - {t.seed for t in tries} else "all its seeds have run"


def _counting(part: Round, tries: dict[str, list[Try]]) -> list[Try]:
    """The tries that the round's answer counts."""
    return [*(tries[part.after.name] if part.after else ()), *tries[part.name]]


def _asked(part: Round) -> int:
    """How many seeds that answer is about."""
    return len(part.seeds) + (_asked(part.after) if part.after else 0)


def _said(part: Round, wins: int) -> str:
    """What so many wins say."""
    return next(said for least, said in part.answers if wins >= least)


def answer(part: Round, tries) -> str | None:
    """The round's answer by `_counting`'s tries, or None: it gives none, or those that are not settled could still
    change it. Rom'ogg's wins lie between those there are and those plus every seed that is neither a win nor a loss."""
    wins, losses = brc_diag.counts(tries)
    if part.ends == THREE:
        return WINS if wins >= ENOUGH else LOSSES if losses >= ENOUGH else None
    if not part.answers:
        return None
    found = {_said(part, n) for n in range(wins, _asked(part) - losses + 1)}
    return found.pop() if len(found) == 1 else None


def _not_due(part: Round, tries: dict[str, list[Try]]) -> str | None:
    """Why the round isn't needed, by the rulings as they are now, or None."""
    if part.after is None or answer(part.after, _counting(part.after, tries)) == PLAY_ON:
        return None
    first = tries[part.after.name]
    wins, losses = brc_diag.counts(first)
    beside = {"to rule on": [t.seed for t in first if t.open],
              "counted as neither": [t.seed for t in first if not t.open and t.counted is None],
              "not played": sorted(set(part.after.seeds) - {t.seed for t in first})}
    due = [str(n) for n in range(_asked(part.after) + 1) if _said(part.after, n) == PLAY_ON]
    return (f"it plays only where {part.after.called} is settled at exactly {' or '.join(due)} wins, and that has "
            f"{wins} wins, {losses} losses"
            + "".join(f", {why}: {brc_diag._seeds(seeds)}" for why, seeds in beside.items() if seeds))


def _launched_so(tries) -> list[Try]:
    """The tries in the order they were launched in: `--only` can play a later round first, and a seed whose first attempt
    turned out to be void comes after the ones played since."""
    return sorted(tries, key=lambda t: t.shown["launched"])


def _stop(part: Round, tries: dict[str, list[Try]]) -> str | None:
    """Why the round's boss stops, over all his rounds or in one of them, in the order his tries were launched in (PM,
    2026-12-30)."""
    his = [some for name, some in tries.items() if part.boss and BY_NAME[name].boss == part.boss]
    return next(filter(None, (early_stop(_launched_so(some)) for some in ([t for mine in his for t in mine], *his))), None)


def _over(part: Round, tries: dict[str, list[Try]]) -> str | None:
    """`ended`, or that another round of his stopped him, or that it isn't due."""
    return (_stop(part, tries) or ("not needed" if _not_due(part, tries) else None)
            or ended(part, _launched_so(tries[part.name])))


# Reading a run


def _room(record: dict | None) -> dict:
    """What dungeon-clear 0039 left in the run's record of the pulls in Beauty's room."""
    extras = (record or {}).get("extras")
    return {k: v for k, v in extras.items() if re.match("roomPull|roomClear", k)} if isinstance(extras, dict) else {}


def _puppies(room: dict) -> tuple[int | None, str | None]:
    """How many of Beauty's puppies were alive as she came into her first pull, or why nobody can tell."""
    pulls = {key: value for key, value in room.items() if re.fullmatch(r"roomPull\d+", key)}
    count = str(room.get("roomPulls", ""))
    if not re.fullmatch(r"[1-9]\d*", count):
        return None, "the run's record counts no room pulls"
    if set(pulls) != {f"roomPull{n}" for n in range(1, int(count) + 1)}:
        return None, f"the run's record counts {count} room pulls and holds {len(pulls)}"
    told = [ROOM_PULL.fullmatch(str(pulls[f"roomPull{n}"])) for n in range(1, int(count) + 1)]
    if bad := [n for n, m in enumerate(told, 1) if m is None or (m.group(1) == "1") == (m.group(2) == "na")]:
        return None, f"room pull {bad[0]} can't be read"
    left = next((int(m.group(2)) for m in told if m.group(1) == "1"), None)
    return left, None if left is not None else "no room pull has her in it"


def _alive(left: int) -> str:
    return (f"{left} of her puppies {'was' if left == 1 else 'were'} alive as she was engaged" if left else
            "every puppy was dead as she was engaged")


def _given_up(dc, run: str) -> dict | None:
    """How often the tank gave up a pull in a run at Rom'ogg, and whether he was named after one (PM, 2026-12-30): the
    tank's own first contact, nobody fighting yet and no pull of the tank's under way, mobs left in his room and the
    room not given up. `joined`: with what he came after one instead, which proves nothing. None if the log doesn't hold
    the run."""
    begun, ended, he_came = False, f"TESTRUN END {run} ", None
    tank = re.compile(rf"TESTRUN {re.escape(run)} provisioned (\S+) \(.* tank, ")
    times, waiting, left, named, joined = 0, False, 0, False, None
    for line in dc:
        if not begun:
            begun = f"TESTRUN START {run} " in line
        elif ended in line or "TESTPLAN START " in line:  # a crashed run has no end of its own
            break
        elif found := tank.search(line):
            he_came = re.compile(HE_CAME.format(re.escape(found.group(1))))
        elif GIVEN_UP.search(line):
            times, waiting = times + 1, True
        elif found := ROOM_LEFT.search(line):
            left = int(found.group(1))
        elif ROOM_GIVEN_UP in line:
            waiting = False
        elif waiting and he_came and (found := he_came.search(line)):
            waiting, (fighting, phase) = False, map(int, found.groups())
            busy = f"{fighting} already fighting" if fighting else f"the tank in pull phase {phase}" if phase else None
            joined, named = busy or joined, named or not busy and left > 0
    return dict(times=times, named=named, joined=joined) if begun else None


def read_try(part: Part, entry: dict, server, dc, errors) -> Try:
    """The diagnosis' reading of a try, Beauty's rule, and that a line nobody can read leaves it to a person (PM,
    2026-12-30): the readers skip one whose name they don't find. A full run is only opened: `full_report` reads it."""
    if not part.boss:
        found = brc_diag._open_run(part, entry, server, dc)[0]
        brc_diag._errors(found, errors)
        return found
    found = brc_diag.read_try(part, entry, server, dc, errors)
    if gates.torn(brc_diag.span(server, brc_diag.own_lines(server, found.shown["instance"])), "brc", brc.BOSSES, LINES):
        found.look.append(gates.TORN)
    if part.boss == "romogg":
        found.shown["given_up"] = _given_up(dc, entry["run"])
    if part.boss == "beauty":
        room = _room(entry["record"])
        left, why = _puppies(room)
        counted = found.shown["counted"].get("pups_at_engage")  # the harness' own, of the living
        differs = None if None in (left, counted) or bool(left) == bool(counted) else counted
        found.shown["puppies"] = dict(alive=left, why=why, room=room, differs=differs)
        if differs is not None:  # either may be wrong, so a person reads a win (PM, 2026-12-30)
            if found.pull == "kill":
                found.look.append(f"by the run's record {_alive(left)}, and the harness counts {differs}")
        elif left:
            found.spoiled = _alive(left)
        elif why and found.pull == "kill":
            found.look.append(f"nobody can tell whether a puppy was alive as she was engaged: {why}")
    return found


# The report


def _round_report(part: Round, tries: dict[str, list[Try]]) -> dict:
    mine = tries[part.name]
    wins, losses = brc_diag.counts(mine)
    rows, not_due = brc_diag.rows(mine), _not_due(part, tries)
    report = dict(round=part.name, boss=part.boss, label=part.called, start=part.key, seeds=list(part.seeds), ends=part.ends,
                  wins=wins, losses=losses, settled=wins + losses,
                  answer=None if not_due else answer(part, _counting(part, tries)), ended=_over(part, tries),
                  stopped=_stop(part, tries), to_look_at=[t.seed for t in mine if t.open],
                  disturbed=[t.seed for t in mine if t.disturbed], harness_faults=[t.seed for t in mine if t.harness],
                  faults=[f"seed {t.seed}: {why}" for t in mine for why in brc_diag._faults(t)], tries=rows)
    if part.boss == "corla":
        report["beams"] = brc_diag.beam_summary(rows)
    if part.after:
        wins, losses = brc_diag.counts(_counting(part, tries))
        report.update(not_needed=not_due,
                      both=dict(label=part.after.called, wins=wins, losses=losses, seeds=_asked(part)))
    return report


def _held(part: Round, tries: dict[str, list[Try]], left: list[str]) -> str | None:
    """Why this round keeps the sets from starting, or None. A try that waits for a person always does (PM, 2026-12-30)."""
    mine = tries[part.name]
    if why := _stop(part, tries):  # his other round says the same
        return f"{part.label} stopped: {why}{'' if why.endswith('to the PM') else ', to the PM'}"
    if part.name in left:
        return f"{part.called}: not played to the end"
    open_ = [t.seed for t in mine if t.open]
    rule = f"to rule on: {brc_diag._seeds(open_)}" if open_ else ""
    if not part.answers and part.ends != THREE:
        return f"{part.called}: {rule}" if rule else None
    rule = rule and f", {rule}"
    if _not_due(part, tries):  # a ruling that changed after it ran must not lift what it showed
        return (f"{part.called}: played, and as the folder reads now it was not needed, to the PM{rule}" if mine else
                None)
    counting = _counting(part, tries)
    wins, losses = brc_diag.counts(counting)
    count = f"{wins} wins, {losses} losses{' of both fives' if part.after else ''}"
    if (found := answer(part, counting)) is None:
        return f"{part.called} is undecided: {count}{rule}"
    if found not in (MAY_START, WINS, PLAY_ON):  # after PLAY_ON the round after it has the answer
        return f"{part.called}: {count}, {found}{rule}"
    return f"{part.called}: {found}{rule}" if rule else None


def _went_down(part: Round, tries) -> list[str]:
    """Each try of a boss that the server went down or hung under. It goes to the PM whatever came after or was ruled
    (PM, 2026-12-30); the full run says so itself."""
    return [f"{part.called} seed {t.seed}: {why}, to the PM" for t in tries if part.boss
            for why in (brc_diag.WENT_DOWN, sets.HUNG) if (t.fault5 or "").startswith(why)]


def _other_faults(tries: dict[str, list[Try]]) -> list[str]:
    """The faults that hold nothing back, for the first line; `faults_first` has their words."""
    found = []
    for kind, has in (("fault 1", lambda t: t.fault1 and not t.harness),
                      ("a script's error", lambda t: "a script logged an error" in (t.fault5 or ""))):
        for part in map(BY_NAME.get, tries):
            if seeds := [t.seed for t in tries[part.name] if has(t)]:
                found.append(f"{kind}: {part.called if part.boss else 'the full run'}, {brc_diag._seeds(seeds)}")
    return found


def _outside(state: dict) -> list[str]:
    """How often a world ended by itself or hung under no try. A person has read why, or nothing could have gone on, so
    it holds nothing. A try that one ended under tells of it itself, and what the guard took is no such end."""
    under = {entry["session"] for entry in state["runs"] if entry.get("gone")}
    ends = sum(end["session"] not in under and not end.get("reason", "").startswith("held by the guard")
               for end in state.get("world_ended", []))
    return [f"the world ended or hung {'once' if ends == 1 else f'{ends} times'} outside a try, see below"] * bool(ends)


def full_report(out: Path, state: dict, t: Try) -> dict:
    """The full run, by the sets' own judge: for each bar whether it can be read. The judge gets the run as often as each
    set needs one, and the boot log of its session."""
    entry = next(e for e in state["runs"] if e["plan"] == t.shown["plan"])
    record, session = entry["record"] or {}, out / entry["session"]
    run = next(run for e, run in sets._paired(out, state, brc_diag.TABLE) if e is entry)
    report = dict(seed=t.seed, plan=entry["plan"], session=entry["session"], instance=t.shown["instance"], killed=None,
                  seconds=None, deaths=None, lost=None, lost_at=None, bars={}, unreadable={}, mech={}, fights=[],
                  gear=entry.get("gear"), rest=rest.measured(record), dc=t.shown["dc"], look=t.look,
                  faults=brc_diag._faults(t), problem=None)
    if wrong := [*t.harness, *filter(None, [t.unproven]), *([down] if (down := brc_diag.down(entry)) else
                                          [f"stopped at the runner's own limit of {sets.HARD_CAP_S} s"]
                                          if entry.get("manual") else
                                          ["dungeon-clear aborted the run"] if record.get("result") == "aborted" else
                                          [run.no_lines] if run.no_lines and not t.harness else [])]:
        report["problem"] = "; ".join(wrong)
        return report
    parsed = brc._Parsed.of(run)
    boot = gates.Boot(lines=tuple(sets._lines(session / "boot-Server.log")),
                      errors=tuple(sets._lines(session / "boot-Errors.log")))
    ids = gates.LoadIds(**{name: frozenset(state["load_ids"][name]) for name in ("entries", "guids", "spells", "scripts")})
    for bar in brc.judge([run] * brc.SET_82, [run] * brc.SET_80, {}, (boot,), ids):
        report["bars"][bar.name] = ("not from this run" if bar.name in NOT_FROM_RUN else "readable"
                                    if bar.verdict != "no data" else re.sub(r"^(?:run|boot) 1(?: of 1)?: ", "", bar.detail))
    report.update(killed=parsed.killed, seconds=parsed.duration, deaths=parsed.deaths, unreadable=parsed.bad,
                  mech=parsed.mech)
    if "fight" not in parsed.bad:
        report["fights"] = brc._rows(run.lines, "dojo_brc_fight", brc.FIGHT)
    if "record" in parsed.bad:
        report["problem"] = f"its record can't be read ({parsed.bad['record']})"
    elif "encounter" in parsed.bad:  # whatever the record counts (PM, 2026-12-30)
        report["problem"] = f"its encounter lines can't be read ({parsed.bad['encounter']})"
    elif parsed.torn:  # the readers skip a line whose name they don't find, so no count shows it
        report["problem"] = gates.TORN
    elif len(parsed.done) != parsed.killed:
        report["problem"] = f"its record counts {parsed.killed} bosses dead, its lines {len(parsed.done)}"
    elif parsed.killed < len(brc.BOSSES):
        boss = next(boss for boss in brc.BOSSES if boss not in parsed.done)
        report.update(lost_at=boss, lost=f"{'at' if boss in parsed.engaged else 'on the way to'} {LABELS[boss]}")
    elif gates.has_regrouped(run):
        report["problem"] = "all five died, but the party had regrouped, and such a run is no clear"
    elif not parsed.cleared():  # the runner lets a run go on for longer than a set's clear may take
        report["problem"] = (f"all five died, but it took {parsed.duration} s, and a clear takes {brc.CLEAR_LIMIT_S} s "
                             "at most")
    return report


def _full_held(full: dict | None, not_due: str | None) -> str | None:
    """Why the full run keeps the sets from starting, or None."""
    if full is None:
        return "the full run: not played" + (f", since {not_due}" if not_due else "")
    if full["problem"]:
        return f"the full run has no usable result: {full['problem']}, to the PM"
    if full["lost"]:  # wherever: nobody has seen what comes after it on this build (PM, 2026-12-30)
        return f"the full run was lost {full['lost']}, to the PM before the first judged run"
    return None


def _given_up_text(told: dict | None) -> str:
    if told is None:
        return "dungeon-clear's log doesn't hold this run, so nobody can tell whether a pull was given up"
    said = f"{told['times']} pull{'s' * (told['times'] != 1)} given up"
    if told["times"]:
        said += (f", Rom'ogg was named after {'it' if told['times'] == 1 else 'one of them'}" if told["named"] else
                 ", Rom'ogg was not named")
    return said + (f", but he came with {told['joined']}" if told["joined"] else "")


def _puppies_text(told: dict) -> str:
    if told["alive"] is None:
        return f"nobody can tell whether a puppy was alive as she was engaged ({told['why']})"
    return _alive(told["alive"]) + (f", but the harness counts {told['differs']}" if told["differs"] is not None else "")


def _beside(full: dict | None, rounds: list[dict]) -> list[str]:
    """What the first line names beside its answer. A bar of a boss that a lost run never killed has nothing to read, so
    there only the lines that can't be read are named."""
    seeds = [row["seed"] for boss in rounds for row in boss["tries"] if (row.get("given_up") or {}).get("named")]
    named = [f"Rom'ogg was named after a given-up pull in {brc_diag._seeds(seeds)}, for the PM"] * bool(seeds)
    if full is None or full["problem"]:
        return named
    unread = (list(full["unreadable"]) if full["lost"] else
              [name for name, said in full["bars"].items() if said not in ("readable", "not from this run")])
    return (named + [f"the judge could not read {', '.join(unread)} from the full run"] * bool(unread)
            + ["the full run has something to look at"] * bool(full["look"]))


def _full_text(full: dict) -> list[str]:
    out = [f"The full run (seed {full['seed']}, plan {full['plan']}, {full['session']}, instance "
           f"{brc_diag._say(full['instance'])}): no verdict"]
    if full["problem"]:
        out.append(f"  no usable result: {full['problem']}")
    else:
        out.append(f"  {full['killed']} bosses dead, {full['seconds']} s, {full['deaths']} deaths"
                   + (f"; lost {full['lost']}" if full["lost"] else ""))
    dc = full["dc"]
    out.append(f"  dungeon-clear: result {brc_diag._say(dc['result'])}, reason {brc_diag._say(dc['reason'])}, last status "
               f"{brc_diag._say(dc['last_status'])}")
    out += [f"  {why}" for why in full["faults"]] + [f"  to look at: {why}" for why in full["look"]]
    if gear := full["gear"]:
        out.append(f"  gear: average {gear['average']}, lowest {gear['lowest']}")
    out.append("  rest settings: " + (", ".join(f"{k} {v}" for k, v in full["rest"].items()) or "not in the record"))
    out += [f"  {f['boss']}: pull {f['pull']} {f['result']} in {f['ms'] / 1000:.1f} s, tank loss "
            f"{f['tank_loss_pct_s']:.2f} %/s" for f in full["fights"]]
    if full["mech"]:
        out.append("  " + ", ".join(f"{k} {brc_diag._say(v)}" for k, v in full["mech"].items()))
    if full["bars"]:
        out.append("  What the sets' judge could read, given this one run for each of a set's:")
        out += [f"    {name}: {said}" for name, said in full["bars"].items()]
        out += [f"    unreadable, whatever the bars say: {kind} ({why})" for kind, why in full["unreadable"].items()]
    return out


def text(report: dict) -> str:
    """The report for a reader. Its first line says whether the sets may start."""
    first = f"May the sets start? {report['may_start']}" + (f": {'; '.join(report['because'])}" if report["because"] else "")
    beside = f" ({'; '.join(report['beside'])})" if report["beside"] else ""
    out = [f"{first}{beside}. {SCOPES.get(report['plan'], SCOPE)}", report["notice"], "",
           *brc_diag._session_text(report, GAMES[report["plan"]].label)]
    out += [f"Went on {r['at']}: {r['reason']}" for r in report["resumed"]]
    for before in report["played_before"]:
        out += [f"Played before on this build under another configuration or binary, {before['folder']}: "
                f"{before['what']}. What differs: {', '.join(before['changed'])}. Played again {before['at']}: {before['reason']}",
                *(f"  seed {t['seed']}: {t['verdict']}" for t in before["tries"])]
    if report["faults_first"]:
        out.append("Faults: " + "; ".join(report["faults_first"]))
    out += brc_diag._voids_text(report)
    for boss in report["rounds"]:
        not_needed = boss.get("not_needed")
        said = ("not needed" if not_needed else "no verdict" if boss["round"] == "romogg-readings" else
                boss["answer"] or "no answer yet")
        out += ["", f"{boss['label']} ({boss['start']}, {brc_diag._seeds(boss['seeds'])}; ends after {boss['ends']}): "
                    f"{said}"]
        if not_needed:
            out.append(f"  {not_needed}")
            if not boss["tries"]:
                continue
        out.append(f"  {boss['wins']} wins, {boss['losses']} losses, {boss['settled']} of {len(boss['seeds'])} settled, "
                   f"to look at {len(boss['to_look_at'])}, disturbed {len(boss['disturbed'])}, harness faults "
                   f"{len(boss['harness_faults'])}; ended by: {boss['ended'] or 'nothing yet'}")
        if both := boss.get("both"):
            out.append(f"  with {both['label']}: {both['wins']} wins, {both['losses']} losses of {both['seeds']}")
        if boss["tries"]:
            out += brc_diag._tries_text(boss)
        for row in boss["tries"]:
            if "given_up" in row:
                out.append(f"  seed {row['seed']}: {_given_up_text(row['given_up'])}")
            if told := row.get("puppies"):
                out.append(f"  seed {row['seed']}: {_puppies_text(told)}")
                if told["room"]:
                    out.append(f"  seed {row['seed']}, her room: " + ", ".join(f"{k} {v}" for k, v in told["room"].items()))
    if report["full"]:
        out += ["", *_full_text(report["full"])]
    return "\n".join(out) + "\n"


# The session


@dataclass
class Older:
    """Seeds of a round that another folder of this build has played."""
    folder: Path
    state: dict
    part: Round
    seeds: list[int]

    @property
    def what(self) -> str:
        return f"{self.part.called}, {brc_diag._seeds(self.seeds)}"

    def changed(self, state: dict) -> list[str]:
        """What differs from that run by the fingerprints, so that a person's reason can be held against it."""
        old, new = ({**run["source"], **run["source"]["configs"], "configs": None} for run in (self.state, state))
        return [CHANGED.get(name, name) for name in {**old, **new} if old.get(name) != new.get(name)]

    def named(self, state: dict, reason: str) -> bool:
        """Whether a reason names one of the things that changed: a configuration file without its folder will do."""
        return any(name.removeprefix("the ").rsplit("/", 1)[-1].lower() in reason.lower() for name in self.changed(state))

    def tries(self) -> list[dict]:
        """How its runs of these seeds read now, by the rulings and the guard's notes in it. It is kept with the seeds
        played again, so that no report of these leaves out how they ended before."""
        game = _game(self.state)
        try:
            found = brc_diag._read(self.folder, self.state, brc_diag.read_rulings(self.folder), game=game)
            read = {t.seed: t for part in game.parts if part.key == self.part.key
                    for t in found.tries.get(part.name, ())}
            return [dict(seed=seed, counted=t and t.counted,
                         verdict="no try: held by the guard or cut off" if t is None else
                         _result(self.part, self.folder, self.state, t))
                    for seed in self.seeds for t in (read.get(seed),)]
        except (LayoutError, OSError, ValueError, LookupError, TypeError) as error:
            return [dict(seed=seed, counted=None, verdict=f"can't be read ({error})") for seed in self.seeds]


def _result(part: Part, folder: Path, state: dict, t: Try) -> str:
    """How a run reads, in a few words."""
    if part.boss:
        return brc_diag.verdict(t)
    full = full_report(folder, state, t)
    return full["problem"] or (f"lost {full['lost']}" if full["lost"] else "all five killed")


def _game(state: dict) -> brc_diag.Diagnosis:
    """Whose state this is: the diagnosis', or the rounds' by the folder's plan."""
    return brc_diag.DIAGNOSIS if state["kind"] == brc_diag.DIAGNOSIS.kind else GAMES[state.get("plan", FIRST_PLAN)]


def _launched(folder: Path) -> tuple[object, dict, list[tuple[str, int]]] | None:
    """Another folder's source and state, and the start and the seed of each run that it launched, the void ones too. What
    a folder is stands in its state.json, whatever it is called now; None for anything but a diagnosis or the rounds. One
    that looks like either and can't be read is refused."""
    files = {game.kind: game.file for game in (brc_diag.DIAGNOSIS, *GAMES.values())}
    looks = FOLDER.search(folder.name) or any((folder / f"{file}.json").exists() for file in files.values())
    try:
        text = (folder / "state.json").read_bytes().decode("utf-8", errors="replace")
        looks = looks or any(kind in text for kind in files)
        state = json.loads(text)
        if isinstance(state, dict) and state.get("kind") not in (None, *files):
            return None  # another tool's
        keys = {part.name: part.key for part in _game(state).parts}
        cut = [state["inflight"]] if state["inflight"] else []
        return state["source"], state, [(keys[run["set"]], run["seed"]) for run in [*state["runs"], *cut]]
    except (OSError, ValueError, KeyError, TypeError) as error:
        if not looks:
            return None
        raise LayoutError(f"{folder.name} can't be read ({type(error).__name__}), so nobody knows which seeds this build "
                          "has played") from error


def _played(layout, out: Path, state: dict, parts) -> tuple[list[Older], list[Older]]:
    """What other folders have played of the seeds left: on the same build and configuration, and on the same commits
    under another configuration or binary, but for what this run has a reason for already."""
    mine = {(run["set"], run["seed"]) for run in state["runs"]}
    known = {(before["folder"], before["round"], seed) for before in state["played_before"] for seed in before["seeds"]}
    same, other = [], []
    for folder in sorted((Path(layout.data) / "runs").glob("*")):
        if not folder.is_dir() or folder.resolve() == out.resolve() or (found := _launched(folder)) is None:
            continue
        source, older, launched = found
        if not sets._same_build(source, state["source"]):
            continue
        again = source == state["source"]
        for part in parts:
            if seeds := [s for s in part.seeds if (part.key, s) in launched and (part.name, s) not in mine
                         and (folder.name, part.name, s) not in known]:
                (same if again else other).append(Older(folder, older, part, seeds))
    return same, other


def _not_over(layout, plan: str, source: dict) -> str | None:
    """Why the plan that another one follows isn't over on this build, or None (PM, 2026-12-31). Its newest folder decides,
    by its own report as it reads now; nothing is written there. What its rounds said is a person's to weigh. But none may
    still be due, or become it by a ruling: on other rows nobody can play it any more. And on the same rows the fresh seeds
    would be spent for nothing."""
    game, newest = GAMES[plan], None
    for folder in sorted((Path(layout.data) / "runs").glob("*")):
        if folder.is_dir() and (found := _launched(folder)) is not None and _game(found[1]) is game:
            newest = (folder, found[1]) if sets._same_build(found[0], source) else newest
    if newest is None:
        return "no folder of that plan is there"
    folder, state = newest
    if brc_diag.still_held(state):
        return f"{folder.name} is not settled: its runner still holds it, or was killed"
    report = dict(state.get("ended", {}))
    brc_diag._conclude(folder, state, game.parts, brc_diag.read_rulings(folder), report, game)
    if not report["finished"]:
        return f"{folder.name} isn't finished: {'; '.join(report['because'])}"
    rounds = {told["round"]: told for told in report["rounds"]}
    for part in game.parts:
        first = rounds[part.after.name] if part.after else None
        if first and first["answer"] is None and first["to_look_at"] and not first["stopped"]:
            return (f"in {folder.name} a ruling on {first['label']}, {brc_diag._seeds(first['to_look_at'])} decides whether "
                    f"{part.called} is due")
    if state["source"].get("rows_sha256") == source.get("rows_sha256"):
        return f"the world's rows are still those of {folder.name}"
    return None


class Rounds(brc_diag.Diagnosis):
    """One plan's rounds."""
    kind, noun = KIND, "folder of the rounds"
    folder, file, one_world = "brc-rounds", "rounds-report", True

    def __init__(self, plan: str):
        self.plan, self.parts = plan, PLANS[plan]
        self.label, self.no_part = f"BRC rounds, plan {plan}", f"plan {plan} has no round"

    def begin(self, checked: sets.Checked) -> dict:
        ids = checked.load_ids  # the judge's, kept so that the report can be written again from the folder alone
        return dict(plan=self.plan, load_ids={name: sorted(getattr(ids, name)) for name in
                                              ("entries", "guids", "spells", "scripts")}, resumed=[], played_before=[])

    def admit(self, layout, out: Path, state: dict, parts, reason: str | None, resumed: bool) -> None:
        reason = (reason or "").strip()
        if resumed and sets._unexplained(out, state):
            sets._explain(out, state, reason)
        if resumed and not reason:
            raise LayoutError("one call starts one world, so the rounds go on only with --reason \"...\": why the last call "
                              "ended, in a person's words")
        if not resumed and (first := FOLLOWS.get(self.plan)) and (why := _not_over(layout, first, state["source"])):
            raise LayoutError(f"plan {self.plan} starts only once plan {first} is over on this build, on other rows: {why}")
        same, other = _played(layout, out, state, parts)
        if same:
            raise LayoutError("this build has played these seeds: " + "; ".join(f"{o.what} in {o.folder.name}" for o in same)
                              + ". Go on in that folder with --resume and --reason, or leave the round out with --only")
        if not all(o.named(state, reason) for o in other):
            raise LayoutError("this build has played these seeds under another configuration or binary: "
                              + "; ".join(f"{o.what} in {o.folder.name}" for o in other)
                              + ". They are played again only with --reason \"...\", which names what changed: "
                              + ", ".join(dict.fromkeys(name for o in other for name in o.changed(state))))
        if reason and not resumed and not other:
            raise LayoutError("--reason says why the rounds go on, or why seeds are played again, and this is neither")
        now = time.strftime("%Y-%m-%d %H:%M")
        if resumed:
            state["resumed"].append(dict(at=now, reason=reason))
        state["played_before"] += [dict(folder=o.folder.name, round=o.part.name, seeds=o.seeds, what=o.what, at=now,
                                        reason=reason, changed=o.changed(state), tries=o.tries()) for o in other]

    def read_try(self, part: Part, entry: dict, server, dc, errors) -> Try:
        return read_try(part, entry, server, dc, errors)

    def jobs(self, parts, found: brc_diag.Found, again: bool) -> list[tuple[Part, int]]:
        return [(part, min(set(part.seeds) - {t.seed for t in found.tries[part.name]}))
                for part in parts if _over(part, found.tries) is None]

    def notice(self) -> dict:
        return dict(notice=NOTICE, plan=self.plan)

    def held(self, out: Path, state: dict, t: Try | None) -> dict:
        """How a void try read: a loss that the guard held is played again, and the report still tells of it."""
        if t is None:
            return {}
        part = next(part for part in self.parts for run in state["runs"]
                    if (run["plan"], run["set"]) == (t.shown["plan"], part.name))
        return dict(read=_result(part, out, state, t))

    def findings(self, out: Path, state: dict, found: brc_diag.Found, ended: list[str], left: list[str]) -> dict:
        rounds = [_round_report(part, found.tries) for part in self.parts if part.boss]
        whole = next(part for part in self.parts if not part.boss)
        ran = found.tries[whole.name]
        full = full_report(out, state, ran[-1]) if ran else None
        if full is not None and found.unread:
            full["problem"] = found.unread
        held = [_held(part, found.tries, left) for part in self.parts if part.boss]
        because = [*ended, *dict.fromkeys(filter(None, held)),
                   *(why for part in self.parts for why in _went_down(part, found.tries[part.name])),
                   *filter(None, [_full_held(full, _not_due(whole, found.tries))])]
        again = [f"{before['what']} had been played before on this build under another configuration or binary "
                 f"({before['folder']})" for before in state["played_before"]]
        faults = [f"{boss['label']} {why}" for boss in rounds for why in boss["faults"]]
        return dict(may_start="no" if because else TO_ASK if again else "yes", because=because + again,
                    beside=_beside(full, rounds) + _other_faults(found.tries) + _outside(state),
                    faults_first=faults + [f"the full run: {why}" for why in (full["faults"] if full else [])],
                    resumed=state["resumed"], played_before=state["played_before"], rounds=rounds, full=full)

    def unread(self, why: str | None = None) -> dict:
        return dict(may_start="no", because=[why or "nothing was read"], beside=[], faults_first=[], resumed=[],
                    played_before=[], rounds=[], full=None)

    def text(self, report: dict) -> str:
        return text(report)


GAMES = {plan: Rounds(plan) for plan in PLANS}


def _planned(out) -> Rounds:
    """The rounds of a folder's own plan."""
    out = Path(out)
    plan = brc_diag._state(out, GAMES[FIRST_PLAN]).get("plan", FIRST_PLAN)
    if not isinstance(plan, str) or plan not in GAMES:
        raise LayoutError(f"{out.name}: its state.json names no plan of the rounds ({plan!r})")
    return GAMES[plan]


def run(layout, plan=None, only=None, resume=None, reason=None, log=print) -> dict:
    """A new start types its plan, so that no old one starts by itself; a resume takes it from the folder."""
    if resume:
        game = _planned(resume)
        if plan not in (None, game.plan):
            raise LayoutError(f"{Path(resume).name} plays plan {game.plan}, not {plan}: a resume takes it from the "
                              "folder")
    elif plan in GAMES:
        game = GAMES[plan]
    else:
        raise LayoutError("a new start names its plan: " + " or ".join(
            f"--plan {name} ({', '.join(part.name for part in parts)})" for name, parts in PLANS.items()))
    return brc_diag.run(layout, only=only, resume=resume, reason=reason, log=log, game=game)


def reread(out) -> dict:
    """The report again from the folder alone, with the rulings as they are now. Nothing starts."""
    return brc_diag.reread(out, _planned(out))
