"""`realm brc-live`: the readings between Blackrock Caverns' sets and its release, on the judged build (PM, 2026-12-30).
Which seeds, which realm and what each is read for was registered before any data and is one table here:

    corla-human   seeds 61-65, the sets' realm: Corla with four bots and one character without a bot's AI, five fresh
                  groups from her later start. Three losses or more: the release waits
    like-live     seeds 66-68, `like-live`: three full runs with live's own rest settings and mod-leeroy on. Read for
                  mana and rest alone; the character in them is a bot, so they say nothing about mod-leeroy's rules
    clash         seeds 69 and 70, `like-live`: two full runs with that character as mod-leeroy's owner and the four
                  bots in its guild. Read for whether its rules and the dungeon's own get in each other's way alone

A reading is no gate. Its folder is `<data>/runs/<stamp>-brc-live-<reading>-<id>`, whose kind is neither the sets', a
stimulus's nor the rounds'. One call plays one reading, since each has a realm of its own, and no seed runs twice on a
build: also a try that was cut off has spent its seed once its group was in the dungeon, and the report shows it. A seed
that the machine's guard held runs again. All three come after a finished run of the sets on the same build.

An answer holds for what was read alone. The report's first line names the bosses that were read and those that nobody
met; a run without a readable boss pull says nothing, and one that says nothing leaves the answer to the PM. Only a run
with its proof gives an answer: for `clash` mod-leeroy's own line on each of the four bots, for `like-live` a record
that shows the group dressed and rested as asked. What another one shows is named beside the answer (PM, 2026-12-31).

The runs with a person are dungeon-clear's lab's (`dojo/lab`). It keeps a group for the next run and does not look at
the seed as it does, so the lab is stopped after every try, and a try in the instance of an older one says nothing."""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import basis, brc, brc_diag, gates, gear, ids, lent, mysql, presence, provision, rest, sets, trace, world
from .conf import LIKE_LIVE, LIVE_KEYS, render
from .layout import LayoutError, read_conf
from .lent import CONF
from .ra import RaError

KIND, LABEL = "dojo-brc-live", "BRC readings"
NOTICE = "These are readings, not a gate: no gate may read them."
DUNGEON = "Blackrock Caverns"
LAB = Path(__file__).resolve().parents[2] / "lab"
GUILD = "Dojo Acceptance"
FILLED = {"Leeroy.HumanGuid": "fixture-owner", "Leeroy.GuildId": "fixture-guild"}
POLL_S, PROOF_WAIT_S, STOP_WAIT_S = 5, 60, 60
MINUTE_S = 60  # what one hazards_minute line sums up
BOTS = brc_diag.PARTY - 1
LOGIN_TRIES, LOGIN_WAIT_S = 5, 5


@dataclass(frozen=True)
class Reading:
    name: str
    overlay: str
    seeds: tuple[int, ...]
    about: str
    scenario: str | None = None  # the lab's; without one a seed is a plan, as a set's
    limit_s: int = 0  # past it the lab is stopped: its scenario's own limit, the login and the staging
    owner: bool = False  # whether the character without a bot's AI is mod-leeroy's owner


READINGS = {r.name: r for r in (
    Reading("corla-human", "dungeon-gate-lab", (61, 62, 63, 64, 65),
            "Corla with four bots and one character without a bot's AI", "brc/corla-human", 1500),
    Reading("like-live", LIKE_LIVE, (66, 67, 68),
            "Full runs with live's settings, read for mana and rest alone: they say nothing about mod-leeroy, whose "
            "rules act in its owner's group only"),
    Reading("clash", LIKE_LIVE, (69, 70),
            "Full runs with mod-leeroy's owner in the group, read for clashes alone", "brc/full-human", 3300, True))}

WAITS, GOES_ON = "the release waits", "the release goes on, with a note on the beams for the owner"
TO_PM = "two disturbed tries, for the PM"
LOSSES = 3
SHORT_OF_MANA, MANA_HELD = "lost with too little mana", "no pull was lost with too little mana"
LOW_MANA = "Playerbots.LowMana"  # the percentage from which on the bots themselves call a member's mana low
CLASH, NO_CLASH = "places to read for a clash", "no line of a clash"
EMPTY = "empty: no proof that mod-leeroy's rules were on for all four bots"
CAME_TO = dict(kill="won", wipe="lost", reset="lost", lost="lost")

# Registered before the first run (PM, 2026-12-30). mod-leeroy adds its strategy to each bot of its owner's group: one
# line a bot is the proof that its rules were on. In a boss's pull each of ACTS is a place to read: a rule gave way,
# came back or did something of its own; and a minute in which its danger zones moved somebody or cut a cast (MOVED).
PROOF = re.compile(r"\bhazard_avoid_on guid=(\d+)(?!\S)")
ACTS = re.compile(r"\b(hazard_avoid_off|hazard_avoid_readded|hazard_exit_yield|group_rez_\w+|level_follow_\w+)\b"
                  r"(?:.*?\bguid=(\d+))?")
MOVED = re.compile(r"\b(?:exit|escape|interrupt|wake)_members=[1-9]")
RULES = re.compile(r"\b(brc_\w+) (?:.*? )?instance=(\d+)(?!\S)")  # the dungeon's own rules
# mod-leeroy's lines on its danger zones, and each of them whole (HazardJob.cpp). A line of any family that is cut in
# its name ends there. Of group_rez and level_follow a cut line with its name is a place to read like a whole one.
HAZARD = re.compile(r"\bhazard(?:_(?!samples=)|s)")
WHOLE = re.compile(r"(?:(?!\bhazard).)*\b(?:hazard_avoid_on guid=\d+|hazard_avoid_off guid=\d+ reason=\w+|"
                   r"hazard_avoid_readded guid=\d+ readds=\d+|hazard_exit_yield guid=\d+ zones=\d+|"
                   r"hazards_minute aware=\d+ zones=\d+ spot_members=\d+ detour_members=\d+ exit_members=\d+ "
                   r"escape_members=\d+ interrupt_members=\d+ wake_members=\d+ offline=\d+)")
CUT_NAME = re.compile(r"\b(?:haz\w*|group_(?:r(?:e(?:z_?)?)?)?|level_(?:f(?:o(?:l(?:l(?:o(?:w_?)?)?)?)?)?)?)$")
PROVISIONED = re.compile(r"\bTESTRUN \S+ provisioned (\S+) \(")
ATTACHED = re.compile(r"\bLAB \S+ puppet (\S+) attached\b")
STAGED = re.compile(r"\bLAB \S+ staged .*\b(\d+) hidden\b")
STARTED = re.compile(r"\bLAB \S+ start ")
REQUEUED = re.compile(r"\bLAB \S+ re-queued\b")
QUEUED = re.compile(r"Lab batch (\S+): 1 run\(s\) of 1 scenario")
# What the lab says in a fresh world until its driver is in it (DcTestDriver.cpp): these three pass by themselves. The
# one about a driver that can't be made ends with the same words and stays, so the whole answer has to match. The dash
# between the words arrives garbled.
LOGGING_IN = re.compile(r"(?:created the test driver character '[^']+' \S+ it is logging in|test driver '[^']+' "
                        r"(?:is logging in|was just created and is still being written to the database)) \S+ "
                        r"retry in a few seconds")
MINUTE, COUNTS = re.compile(r"\bhazards_minute\b"), re.compile(r"\bdojo_brc_mech\b")
TOLD = re.compile(r"\bdojo_brc_(state|end|death)\b")  # what the pulls are read from
CUT = re.compile(r"\bdojo(?:_(?:b(?:r(?:c(?:_\w*)?)?)?)?)?$")  # a line of the observer's that ends in its name
NO_LINE = "no line of it is left"
STAGE = "brc-corla"  # Corla's later start, by dungeon-clear's token
ZEALOTS = 2  # that kneel in her room on normal
SETS_ON = {"binary": "on another binary", "rows": "on other rows", sets.ROWS_UNKNOWN: "on rows nobody knows"}


# Reading a run's lines


@dataclass
class Pull:
    """A boss pull by its own lines. `torn`: why a line of it can't be read."""
    boss: str
    number: int
    states: list = field(default_factory=list)
    ends: list = field(default_factory=list)
    deaths: list = field(default_factory=list)
    torn: list = field(default_factory=list)

    def add(self, kind: str, line: str) -> None:
        if kind == "cut":
            self.torn.append("dojo_brc: cut in its name")
            return
        try:
            read = (brc_diag.states([line], self.boss, self.number) if kind == "state" else
                    [end for end in brc_diag._ends([line],
                                                   self.boss) if end["pull"] == self.number] if kind == "end" else
                    list(filter(None, [brc_diag.first_death([line], self.boss, self.number)])))
        except gates.Malformed as error:  # its message names fields alone
            read, why = [], str(error)
        else:
            why = f"dojo_brc_{kind}: no boss or pull"
        if not read:
            self.torn.append(why)
        dict(state=self.states, end=self.ends, death=self.deaths)[kind].extend(read or [None])

    @property
    def end(self) -> dict | None:
        """How it ended, where one line tells and can be read."""
        return self.ends[0] if len(self.ends) == 1 else None

    @property
    def readings(self) -> list[dict]:
        return [s for s in self.states if s]


def _whose(line: str) -> tuple[str, int] | None:
    """The boss and the pull that a line names, where both can be read."""
    boss, number = re.search(r"\bboss=(\w+)(?!\S)", line), re.search(r"\bpull=([1-9]\d*)(?!\S)", line)
    return (boss[1], int(number[1])) if boss and number and boss[1] in brc.BOSSES else None


def _on_the_trash(line: str) -> bool:
    """Whether a whole line tells of a death outside every boss's pull."""
    try:
        return any((f.get("pull"), f.get("boss")) == ("0", "none") and bool(brc_diag._typed(f, brc_diag.DEATH, "death"))
                   for f in gates.raw([line], "dojo_brc_death"))
    except gates.Malformed:
        return False


def pulls(lines) -> list[Pull]:
    """The boss pulls that a run's lines tell of, each line read by itself. One without a boss or a number that can be
    read belongs to the pull it stands in, else to the next one, and after the last to that one; a death on the trash
    belongs to none. A pull that is missing in a boss's numbers comes last, without a line."""
    found, now, waiting = {}, None, []
    for line in lines:
        m = TOLD.search(line) or CUT.search(line)
        if not m or _on_the_trash(line):
            continue
        kind, key = m[1] if m.re is TOLD else "cut", _whose(line) or now
        waiting.append((kind, line))
        if key is None:
            continue
        for told in waiting:
            found.setdefault(key, Pull(*key)).add(*told)
        now, waiting = None if kind == "end" else key, []
    if waiting and not found:
        raise gates.Malformed(f"dojo_brc_{waiting[0][0]}: no boss or pull")
    for told in waiting:
        [*found.values()][-1].add(*told)
    return [*found.values(), *(Pull(boss, n, torn=[NO_LINE]) for boss in brc.BOSSES
                               for n in range(1, max((n for b, n in found if b == boss), default=0))
                               if (boss, n) not in found)]


def corla(lines, server) -> dict:
    """How a try at Corla ended by her first pull's end line, and what became of her zealots. `came_to` is None where
    nobody can tell, and for a win that a person has to `look` at first, as the diagnosis asks one; a loss needs none
    (PM, 2026-12-31). A loss with one of the diagnosis' named mobs in the pull is "disturbed" by its own function; where
    nobody can tell whether one was (`doubt`), it stays a loss. `server` holds the lines of the run's whole span."""
    first = brc_diag._fights(lines)[0]
    ended = first if first["pull"] == 1 else dict(result=None, ms=None)
    try:
        counts = brc_diag._counters(lines, "dojo_brc_mech", ("zealots_evolved", "zealot_unbeamed_s_max", "beam_plans"),
                                    "corla", 1)
    except gates.Malformed:
        counts = {}
    found = dict(came_to=CAME_TO.get(ended["result"]), result=ended["result"], ms=ended["ms"], look=[], named=[],
                 doubt=None,
                 evolved=counts.get("zealots_evolved"), unbeamed_s=counts.get("zealot_unbeamed_s_max"))
    if found["came_to"] is None:
        return found
    pull = next(p for p in pulls(lines) if (p.boss, p.number) == ("corla", 1))
    trash, wrong = brc_diag.trash_lines(server, lines, "corla", 1)
    try:
        deaths = brc_diag._pull_lines(lines, "dojo_brc_death", "corla", 1)
    except gates.Malformed:
        deaths = []
    found["named"], found["doubt"] = brc_diag.disturbance(brc_diag.NAMED[STAGE], trash, wrong, pull.readings, deaths)
    if found["came_to"] == "lost":
        found["came_to"] = "disturbed" if found["named"] else "lost"
        return found
    if {f.get("from") for line in lines for f in _fields(line, "dojo_brc_stage")} != {STAGE}:
        found["look"].append("no stage line of her later start")
    alive = pull.end["alive"] if pull.end else None
    if not alive:
        found["look"].append("nobody read who was alive" if alive is None else "nobody was left alive")
    times = [0, *(s["ms"] for s in pull.readings), ended["ms"]]
    if (gap := max(b - a for a, b in zip(times, times[1:]))) > brc_diag.GAP_MS:
        found["look"].append(f"no state line for {gap / 1000:.0f} s of the pull")
    if pull.torn:
        found["look"].append(f"an unreadable line ({pull.torn[0]})")
    seen = [f.get("zealots", "none") for line in lines for f in _fields(line, "dojo_brc_state") if f.get("pull") == "1"]
    if (most := max((0 if told == "none" else told.count(";") + 1 for told in seen), default=0)) < ZEALOTS:
        found["look"].append(f"no line shows more than {most} of her {ZEALOTS} zealots")
    if counts.get("beam_plans") is None:
        found["look"].append("no count of the bots' plans for her beams")
    else:
        found["look"] += brc_diag.missing_mechanics(lines, "corla", dict(ended, pull=1))
    if found["look"]:
        found["came_to"] = None
    return found


def _fields(line: str, tag: str) -> list[dict]:
    try:
        return gates.raw([line], tag)
    except gates.Malformed:
        return []


def corla_answer(results, disturbed: int = 0) -> str | None:
    """What the tries say of the release, or None while the open and the missing ones could still change it. `disturbed`
    counts the tries with a named mob in her pull, won or lost: a loss among them counts neither way, and two of them
    are the PM's, as in the diagnosis."""
    lost = results.count("lost")
    left = len(READINGS["corla-human"].seeds) - sum(came_to is not None for came_to in results)
    if lost >= LOSSES:
        return WAITS
    return TO_PM if disturbed >= brc_diag.MAX_DISTURBED else GOES_ON if lost + left < LOSSES else None


def _healer(reading: dict) -> float | None:
    return next((m["mana"] for m in reading["members"] if m["role"] == "h" and m["hp"]), None)


def mana(lines, low: int) -> list[dict]:
    """The healer's mana in each boss pull, as it began and the lowest before the first death. `short`: a loss before
    whose first death it had fallen below `low` %, which one line shows whatever else is lost. None, with why in
    `unread`, where nobody can tell: a line of the pull can't be read, or every one is lost; nobody knows how it ended
    or when the first of them died; or for longer than the diagnosis' 15 s before that no line shows the mana (PM,
    2026-12-31). A pull reads by its own lines alone."""
    return [_mana(pull, low) for pull in pulls(lines)]


def _mana(pull: Pull, low: int) -> dict:
    result, ms = (pull.end["result"], pull.end["ms"]) if pull.end else (None, None)
    if pull.deaths:
        until = pull.deaths[0] and pull.deaths[0]["ms"]
    else:
        until = None if result == "wipe" else ms  # nobody died before the end, but a wipe has a first death
    told = [(s["ms"], s["at"], left) for s in pull.readings
            if (until is None or s["ms"] <= until) and (left := _healer(s)) is not None]
    engage = next((left for _, at, left in told if at == "engage"), None)
    lowest = min((left for _, _, left in told), default=None)
    short, unread = False, None
    if CAME_TO.get(result) != "won":
        times = [0, *(at for at, _, _ in told), until or 0]
        if NO_LINE in pull.torn:
            unread = NO_LINE
        elif CAME_TO.get(result) is None:
            unread = "no end line tells how it ended"
        elif until is None:
            unread = "no line tells when the first of them died"
        elif lowest is not None and lowest < low:
            short = True
        elif pull.torn:
            unread = f"an unreadable line ({pull.torn[0]})"
        elif not told or (gap := max(b - a for a, b in zip(times, times[1:]))) > brc_diag.GAP_MS:
            unread = (f"no line shows the healer's mana for {(gap if told else until) / 1000:.0f} s before "
                      + ("the first death" if pull.deaths else "the end"))
    return dict(boss=pull.boss, pull=pull.number, result=result, ms=ms, engage=engage, lowest=lowest,
                short=None if unread else short, unread=unread)


def _step(marks, column: int, at: int) -> int:
    """Between which two polls a log had grown past `at`."""
    return next((n for n, mark in enumerate(marks) if mark[column] > at), len(marks))


def _when(marks, step: int) -> tuple[float, float]:
    """The seconds between which a line of that step was written, a second wider each way: the polls are rounded."""
    return (marks[step - 1][0] - 1 if step else 0), (marks[step][0] + 1 if step < len(marks) else math.inf)


def _cut(text: str) -> bool:
    """Whether a line of mod-leeroy's on its rules is cut."""
    return bool(CUT_NAME.search(text) or HAZARD.search(text) and not WHOLE.fullmatch(text))


def clashes(server: bytes, bots: bytes, marks, instance: int, members: set[int], span=(0, None)) -> dict:
    """What a run's logs hold of mod-leeroy's rules: the bots without a line of proof; each boss pull; and each place
    where they acted in a pull. Two things make a pull no reading (PM, 2026-12-31). `off`: the bots whose last word
    before it was not that their rules were on. `cut`: why its lines don't tell all of it, which is one of the
    observer's that can't be read, a pull without one, or one of mod-leeroy's that is cut, in the pull or before it.

    Neither log has times, so `marks` holds both logs' sizes at each poll ([seconds, Server.log, Playerbots.log]).
    mod-leeroy writes its minute line after the minute that it sums up, so one, cut or not, belongs to every pull that
    may have been open in the 60 s before it (PM, 2026-12-31), and `outside` says that it may also cover time outside
    the pull. `beside` counts the dungeon's own rules: of that whole minute, or within a poll of any other line. `span`
    is the run's own part of Server.log: the next group is often the same characters, and one run's proof is none for
    another."""
    rules, at = [], 0
    for line in bots.splitlines(keepends=True):
        text = line.decode("utf-8", errors="replace")
        if (m := RULES.search(text)) and int(m.group(2)) == instance:
            rules.append((_step(marks, 2, at), m.group(1)))
        at += len(line)
    on, last, fought, now, acts, minutes, at = set(), set(), {}, None, [], [], span[0]
    lost, mine = None, []
    for line in server[slice(*span)].splitlines(keepends=True):
        text, step = line.decode("utf-8", errors="replace").strip(), _step(marks, 1, at)
        at += len(line)
        if (named := re.search(r"\binstance=(\d+)(?!\S)", text)) is None or int(named.group(1)) == instance:
            mine.append(text)
        if _cut(text):
            lost = "a line of mod-leeroy's is cut: in the pull, before it or in the minute behind it"
            minutes.append((step, None))
        if m := PROOF.search(text):
            on.add(int(m.group(1)))
            last.add(int(m.group(1)))
        elif m := re.search(rf"\bdojo_brc_(state|end|beam) instance={instance}(?!\S)", text):
            if m.group(1) == "beam":
                rules.append((step, "dojo_brc_beam"))
            elif key := _whose(text):  # a cut one closes no pull; `pulls` says whose it was
                if now and now != key:
                    fought[now]["end"] = step  # its end line is lost
                if key not in fought:
                    fought[key] = dict(boss=key[0], pull=key[1], off=sorted(members - last), cut=lost, begin=step,
                                       end=None)
                if m.group(1) == "end":
                    fought[key]["end"] = step
                now = key if m.group(1) == "state" else None
        elif m := ACTS.search(text):
            guid = int(m.group(2)) if m.group(2) else None
            if m.group(1) == "hazard_avoid_off":
                last.discard(guid)
            elif m.group(1) == "hazard_avoid_readded":
                last.add(guid)
            if now:
                acts.append((step, dict(boss=now[0], pull=now[1], line=m.group(1), guid=guid, outside=False,
                                        text=text)))
        elif "hazards_minute" in text and MOVED.search(text):
            minutes.append((step, text))
    found = []
    for step, one in acts:
        found.append(dict(one, beside=dict(Counter(name for n, name in rules if abs(n - step) <= 1))))
    for step, text in minutes:
        since, until = _when(marks, step)
        since -= MINUTE_S
        beside = dict(Counter(name for n, name in rules if _when(marks, n)[0] < until and _when(marks, n)[1] > since))
        for pull in fought.values():
            begin, end = _when(marks, pull["begin"]), (math.inf,
                                                       math.inf) if pull["end"] is None else _when(marks, pull["end"])
            if begin[0] < until and end[1] > since and text is None:
                pull["cut"] = lost
            elif begin[0] < until and end[1] > since:
                found.append(dict(boss=pull["boss"], pull=pull["pull"], line="hazards_minute", guid=None,
                                  outside=not (begin[1] <= since and end[0] >= until), text=text, beside=beside))
    with contextlib.suppress(gates.Malformed):  # cut lines alone and no pull: then there is none to read
        for told in pulls(mine):
            pull = fought.setdefault((told.boss, told.number), dict(boss=told.boss, pull=told.number, off=[], cut=None))
            if told.torn:
                pull["cut"] = told.torn[0] if NO_LINE in told.torn else f"an unreadable line ({told.torn[0]})"
            elif not told.readings:
                pull["cut"] = "no line tells of its course"
    return dict(unproven=sorted(members - on),
                pulls=[{k: p[k] for k in ("boss", "pull", "off", "cut")} for p in fought.values()],
                found=found)


def bosses(reading: Reading, tries: list[dict]) -> dict:
    """The bosses the tries read, those they met without a reading and those nobody met."""
    def reads(t, pull):
        return t["proven"] and (not (pull["off"] or pull["cut"]) if reading.owner else pull["short"] is not None)
    met = {boss: [reads(t, p) for t in tries for p in t["pulls"] if p["boss"] == boss] for boss in brc.BOSSES}
    return dict(read=[b for b in met if any(met[b])], unread=[b for b in met if met[b] and not any(met[b])],
                never=[b for b in met if not met[b]])


def lab_log(lines) -> dict:
    """What dungeon-clear's log says of a lab run: who was made for it, who leads it without a bot's AI, how many
    creatures the lab hid, and how it lost a first party, after which it plays the run again with a second one."""
    def first(pattern):
        return next((m.group(1) for line in lines if (m := pattern.search(line))), None)
    hidden, lost = first(STAGED), next((n for n, line in enumerate(lines) if REQUEUED.search(line)), None)
    names = [m.group(1) for line in lines if (m := PROVISIONED.search(line))]
    again = "more than one party was made for it" if len(names) > brc_diag.PARTY else None
    if lost is not None:
        ran = any(STARTED.search(line) for line in lines[:lost])
        again = (("its first party went away in the run" if ran else "its first party never stood in the dungeon")
                 + ", and a second one played it")
    return dict(names=names, hidden=None if hidden is None else int(hidden), attached=first(ATTACHED), again=again)


# The checks before the first boot


def settings(layout) -> dict[str, str]:
    """What the realm runs of the keys that `like-live` takes from live, by its own configs."""
    found = {}
    for name, keys in LIVE_KEYS.items():
        values = read_conf(layout.configs / name)
        found.update({key: values.get(key, "not set").strip('"') for key in sorted(keys)})
    return found


def low_mana(layout) -> int:
    value = read_conf(layout.configs / "modules/playerbots.conf").get(LOW_MANA, "")
    if not value.isdigit():
        raise LayoutError(f"the realm's playerbots.conf gives {LOW_MANA} no number, and the reading goes by it")
    return int(value)


def table(layout, reading: Reading) -> sets.Sets:
    """The sets' own table for a plan under the reading's overlay: its groups must have rested as the realm says."""
    if reading.overlay != LIKE_LIVE:
        return replace(sets.BRC, overlay=reading.overlay)
    live = settings(layout)
    try:
        asked = dict(restManaPct=int(live["DungeonClear.RestManaPct"]),
                     restHealthPct=int(live["DungeonClear.RestHealthPct"]),
                     smartRest=live["DungeonClear.SmartRest"].lower() in sets.SWITCH_ON)
    except ValueError:
        raise LayoutError("the realm's rest settings are no numbers; provision it again") from None
    return replace(sets.BRC, overlay=reading.overlay, rest={**rest.GATE, **asked})


def check(layout, reading: Reading) -> sets.Checked:
    """The sets' checks (`sets.check`), but for the overlay and whether mod-leeroy is on: `sets` refuses both here."""
    if redirected := [name for name in os.environ if name in sets.LEDGERS or name.startswith("DC_LAB")]:
        raise LayoutError(f"{', '.join(redirected)} would send dungeon-clear's records elsewhere; unset it")
    if (overlay := getattr(layout, "rules_overlay", None)) != reading.overlay:
        raise LayoutError(f"{reading.name} runs under the {reading.overlay} overlay; the layout names "
                          f"{overlay or 'none'}")
    if why := trace.refusal(layout):
        raise LayoutError(why)
    path = layout.configs / CONF
    on = (read_conf(path) if path.is_file() else {}).get("Leeroy.Enable", "1").lower() in sets.SWITCH_ON
    if on != (reading.overlay == LIKE_LIVE):
        raise LayoutError(f"{CONF} leaves mod-leeroy {'on' if on
                                                      else 'off'}, and {reading.overlay} doesn't; provision again")
    if world.running(layout):
        raise world.WorldError(f"the readings require a stopped dedicated dojo realm{world.given_text(layout)}")
    if missing := [slug for slug in sets.BRC.slugs if not sets.sql_path(layout, slug).is_file()]:
        raise LayoutError(f"no --sql-out file for {', '.join(missing)} under {Path(layout.data) / 'sql'}")
    paths, layers = sets._paths(layout, sets.BRC)
    try:
        load_ids = ids.load_ids(paths, layers=layers)
    except ids.SqlOutError as error:
        raise LayoutError(str(error)) from None
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    if on:
        identity = provision.fixture_identity(layout)
        provision.refuse_live_identity(layout, identity)
        filled = read_conf(path)
        if any(filled.get(key) != identity[marker] for key, marker in FILLED.items()):
            raise LayoutError(f"{CONF} doesn't name the synthetic guild's own human and guild; provision again")
    source, rows = basis.read(layout)
    after_sets(layout, source)
    if gaps := sets.missing_rows(layout, ids.by_source(paths, layers=layers)):
        raise LayoutError("the dojo world lacks rows of the BRC --sql-out files: "
                          + ", ".join(f"{k} {v}" for k, v in sorted(gaps.items())) + "; sql-load them first")
    return sets.Checked(load_ids, preflight, source, ids.fingerprints(paths + layers), sets._cap(layout), rows)


def _verdict(folder: Path) -> str:
    """What a run of the sets came to by its own report: "not judged" where that has no gates, or one that judged
    nothing and none that failed."""
    try:
        report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        ok, told = report["ok"], {gate["verdict"] for gate in report["gates"]}
    except (OSError, ValueError, KeyError, TypeError):
        return "not judged"
    if told and told <= {"pass", "report"}:
        return "passed" if ok is True else "failed"
    return "failed" if "fail" in told else "not judged"


def after_sets(layout, source) -> list[dict]:
    """The readings come after the sets (PM, 2026-12-31): the runs of theirs on this build in which every seed of A and
    B was played and none of those is void, or a refusal. Whether one passed is no condition, nor whether it ran on this
    reading's binary and rows, but the report says it (`other`)."""
    asked = {(spec.name, seed) for spec in sets.BRC.specs if spec.name in ("A", "B") for seed in spec.seeds()}
    found = []
    for folder in sorted((Path(layout.data) / "runs").glob("*-brc-sets-*")):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError, sets.VoidsUnread):  # shows no finished run
            state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
            held = sets.voids(folder)
            if (state["kind"] == "dojo-brc-sets" and sets._same_build(state["source"], source)
                    and asked <= {(r["set"], r["seed"]) for r in state["runs"] if r["plan"] not in held}):
                other = [SETS_ON[name] for name in sets._differs(state["source"], source) if name in SETS_ON]
                found.append(dict(run=folder.name, verdict=_verdict(folder), other=other))
    if not found:
        raise LayoutError("the readings come after the sets, and no run of them on this build has played every seed of "
                          "A and B")
    return found


def guids(layout, names) -> dict[str, int]:
    """The characters' numbers by name (SELECT only, on the dojo's own schema)."""
    client = mysql.Client(layout, layout.server.root_cnf)
    listed = ", ".join(mysql.sql_literal(name) for name in names)
    return {name: int(guid) for name,
            guid in client.query(f"SELECT name, guid FROM characters WHERE name IN ({listed});",
                                                           layout.schemas["characters"])}


def _refuse_played(layout, reading: Reading, source) -> None:
    for folder in sorted((Path(layout.data) / "runs").glob("*-brc-live-*")):
        try:
            state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
            played = (state["reading"] == reading.name and sets._same_build(state["source"], source)
                      and (state["runs"] or state["inflight"]))
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise LayoutError(f"{folder.name} can't be read ({type(error).__name__}), so nobody knows which seeds this "
                              "build has played") from error
        if played:
            raise LayoutError(f"this build has played {reading.name} in {folder.name}: go on there with --resume and "
                              "--reason")


def _in_dungeon(entry: dict) -> bool:
    """Only a try whose group was in the dungeon has spent its seed."""
    return bool(entry.get("run") or entry.get("person"))


def _tries_of(state: dict) -> list[dict]:
    """The runs, and the one that the last call ended under: its seed is spent too, and the report shows it."""
    cut = state["inflight"]
    return [*state["runs"], *([dict(cut, cut=cut.get("cut") or True)] if cut and _in_dungeon(cut) else [])]


def _from_logs(layout, reading: Reading, out: Path, entry: dict) -> None:
    """What a killed runner had no time to write of its last try: whether the group got into the dungeon."""
    lines = sets._lines(out / entry["session"] / "DungeonClear.log")
    if reading.scenario is None:
        run, _ = sets.plan_events([out / entry["session"] / "DungeonClear.log"], entry["plan"])
        if run:
            entry["run"] = run
        return
    begin = next((n for n, line in enumerate(lines) if f"LAB BATCH {entry['plan']} queued" in line), len(lines))
    told = lab_log(lines[begin:])
    if told["attached"]:
        entry.update(person=told["attached"], names=told["names"], hidden=told["hidden"], again=told["again"])
        entry["guids"] = entry.get("guids") or guids(layout, told["names"])


def _state_of(out: Path, reading: Reading) -> dict:
    try:
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LayoutError(f"{out.name} can't be read ({type(error).__name__})") from error
    if (state.get("kind"), state.get("reading")) != (KIND, reading.name):
        raise LayoutError(f"{out.name} holds no {reading.name} reading")
    return state


# mod-leeroy's config, lent to the lab's character for a run (`lent`)


def _put(path: Path, data: bytes) -> None:
    """The file whole or as it was, and on the disk before anything goes on."""
    temp = path.with_name(path.name + ".tmp")
    with temp.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    sets._patiently(lambda: os.replace(temp, path))


def _lend(layout, out: Path, state: dict, owner: int) -> None:
    """The owner's place in the dojo's own config, once the original is safe in the run's folder and the state names
    it."""
    path = layout.configs / CONF
    original = path.read_bytes()
    text = render(original.decode("utf-8"), {"Leeroy.HumanGuid": str(owner)})
    ours = (text.replace("\n", "\r\n") if b"\r\n" in original else text).encode("utf-8")
    _put(out / lent.COPY, original)
    state["lent"] = dict(copy=lent.COPY, original=hashlib.sha256(original).hexdigest(),
                         ours=hashlib.sha256(ours).hexdigest())
    sets._save(out, state)
    _put(path, ours)


def _give_back(layout, out: Path, state: dict) -> None:
    """The original back in its place, byte for byte, and only then out of the state. A file that is neither the
    original nor what `_lend` wrote is somebody's own since: it stays (PM, 2026-12-31)."""
    if (told := state.get("lent")) is None:
        return
    path, copy = layout.configs / CONF, out / told["copy"]
    if (now := lent.digest(path)) != told["original"]:
        if now != told["ours"]:
            raise LayoutError(f"somebody has changed {path} since {out.name} wrote it, so nothing was put back: look "
                              f"at it beside the original, {copy}, or provision again")
        if lent.digest(copy) != told["original"]:
            raise LayoutError(f"the original of {path} is missing or not whole in {copy}, so nothing was put back: "
                              "provision again")
        _put(path, copy.read_bytes())
    state["lent"] = None
    sets._save(out, state)


def _after_a_kill(layout, out: Path, reading: Reading, log) -> None:
    """The config that a killed runner left lent goes back before the checks, which would refuse it."""
    state = _state_of(out, reading)
    if state.get("lent") is None:
        return
    if world.running(layout):
        raise world.WorldError(f"the readings require a stopped dedicated dojo realm{world.given_text(layout)}")
    _give_back(layout, out, state)
    log(f"{CONF} is as it was before {out.name} made the lab's character mod-leeroy's owner")


def _resumed(layout, out: Path, reading: Reading, checked: sets.Checked, live: dict, low: int | None,
             reason: str | None) -> dict:
    state = _state_of(out, reading)
    if (state["source"], state["sql"], state["live"], state["low_mana"]) != (checked.source, checked.sql, live, low):
        raise LayoutError(f"the build, its rows or its settings changed since {out.name} began")
    if not (reason := (reason or "").strip()):
        raise LayoutError("a reading goes on only with --reason \"...\": why the last call ended, in a person's words")
    if sets._unexplained(out, state):
        sets._explain(out, state, reason)
    sets._recover_logs(layout, out, state)  # before the next world writes over them
    if cut := state["inflight"]:
        _from_logs(layout, reading, out, cut)
        state["runs" if _in_dungeon(cut) else "faults"].append(dict(cut, cut=cut.get("cut") or True))
        state["inflight"] = None
    state["resumed"].append(dict(at=time.strftime("%Y-%m-%d %H:%M"), reason=reason))
    return state


# Playing a seed


@contextlib.contextmanager
def _lab_files(out: Path):
    """The lab's scenarios from here, never from the module's checkout, and what it writes into the run's folder."""
    files = dict(DC_LAB_DIR=LAB, DC_LAB_TRACE_DIR=out / "lab", DC_LABRUNS_FILE=out / "lab" / "labruns.jsonl",
                 DC_LAB_LIVE_FILE=out / "lab" / "live.json", DC_LAB_HEATMAP_DIR=out / "lab")
    (out / "lab").mkdir(exist_ok=True)
    os.environ.update({name: str(path) for name, path in files.items()})
    try:
        yield
    finally:
        for name in files:
            os.environ.pop(name, None)


def _size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else 0


def _tail(path: Path, at: int) -> list[str]:
    if not path.is_file():
        return []
    with path.open("rb") as f:
        f.seek(at)
        return f.read().decode("utf-8", errors="replace").splitlines()


class Player:
    """One call's tries. A try is an entry of the state from its start on, as the sets' runs are: the machine's guard
    finds it there by its plan, which is the lab's batch in a run with a person."""

    def __init__(self, layout, reading: Reading, out: Path, state: dict, sessions: sets.Sessions, log):
        self.layout, self.reading, self.out, self.state = layout, reading, out, state
        self.sessions, self.log = sessions, log

    def save(self) -> None:
        sets._save(self.out, self.state)

    def ask(self, text: str) -> str:
        with world.ra(self.layout) as client:
            return (client.command(text) or "").strip()

    def start(self, seed: int, plan: str, **more) -> dict:
        self.state["inflight"] = entry = dict(set=self.reading.name, seed=seed, session=self.sessions.live["name"],
                                              plan=plan, record=None, **more)
        self.save()
        return entry

    def done(self, entry: dict) -> None:
        self.state["runs"].append(entry)
        self.state["inflight"] = None
        self.save()

    def play(self, seed: int) -> dict:
        return self.lab(seed) if self.reading.scenario else self.plan(seed)

    def plan(self, seed: int) -> dict:
        entry: dict = {}

        def started(plan):
            entry.update(self.start(seed, plan))
            self.state["inflight"] = entry

        def launched(plan, run):
            entry["run"] = run
            self.save()

        def stopping(plan):
            entry["manual"] = True

        table_ = table(self.layout, self.reading)
        spec = next(spec for spec in table_.specs if spec.name == "A")
        found = sets.run_one(lambda: world.ra(self.layout), self.layout, table_, spec, seed, self.log, on_start=started,
                             on_launch=launched, on_stop=stopping)
        entry.update(record=found["record"], gear=found["gear"], manual=found["manual"], gone=found["world_gone"])
        self.done(entry)
        if not found["world_gone"]:
            sets._drain(self.layout, entry["plan"])
        return entry

    def queue(self, seed: int) -> str:
        """The lab's batch for the seed. In a fresh world the first command only logs the lab's driver in."""
        for left in reversed(range(LOGIN_TRIES)):
            reply = self.ask(f".dc lab run {self.reading.scenario} seed={seed}")
            if left == 0 or LOGGING_IN.fullmatch(reply) is None:
                break
            time.sleep(LOGIN_WAIT_S)
        if (queued := QUEUED.search(reply)) is None:
            raise world.WorldError(f"{self.reading.name} seed {seed}: the lab started nothing: {reply}")
        return queued.group(1)

    def lab(self, seed: int) -> dict:
        logs = {name: Path(self.layout.logs) / f"{name}.log" for name in ("DungeonClear", "Server", "Playerbots")}
        dc_from, server_from = _size(logs["DungeonClear"]), _size(logs["Server"])
        batch, begun = self.queue(seed), time.monotonic()
        entry = self.start(seed, batch, names=[], person=None, hidden=None, again=None, marks=[], manual=False,
                           span=[server_from, None])  # the run's own part of Server.log
        self.log(f"{self.reading.name} seed {seed}: batch {entry['plan']}")

        def poll():
            time.sleep(POLL_S)
            entry["marks"].append([round(time.monotonic() - begun), _size(logs["Server"]), _size(logs["Playerbots"])])
            entry["gone"] = not world.running(self.layout)

        def until(told, seconds):
            """Polls until a line of the server's from now on, or of the run's, matches."""
            begin = _size(logs["Server"]) if told is MINUTE else server_from
            for _ in range(seconds // POLL_S):
                if entry["gone"] or any(told.search(line) for line in _tail(logs["Server"], begin)):
                    break
                poll()

        with contextlib.ExitStack() as after:
            while True:
                poll()
                entry["record"] = self.record(entry["plan"])
                told = lab_log(_tail(logs["DungeonClear"], dc_from))
                entry.update({name: told[name] for name in ("names", "hidden", "again")})
                if told["attached"] and entry["person"] is None:
                    entry["person"] = told["attached"]  # from here on the seed is spent
                    entry["guids"] = guids(self.layout, entry["names"])
                    if self.reading.owner and not entry["gone"]:
                        after.enter_context(self.owned(entry))
                self.save()
                if entry["gone"] or entry["record"] is not None:
                    break
                if time.monotonic() - begun >= self.reading.limit_s:
                    entry["manual"] = True
                    break
                if "unowned_at" in entry and time.monotonic() >= entry["unowned_at"] and not self.proven(entry, logs):
                    entry["manual"] = True  # an hour of it would say nothing
                    break
            if self.reading.owner and self.proven(entry, logs):
                until(MINUTE, MINUTE_S + POLL_S)  # the line of the run's last minute comes up to a minute later
            if not entry["gone"]:
                self.log(self.ask(".dc lab stop"))
                for _ in range(STOP_WAIT_S // POLL_S if entry["record"] is None else 0):
                    if (record := self.record(entry["plan"])) is not None:
                        entry["record"] = record
                        break
                    time.sleep(POLL_S)
                if not self.reading.owner:  # the observer counts up her fight as the last member leaves the instance
                    until(COUNTS, STOP_WAIT_S)
            if not entry["gone"]:
                entry["gear"], entry["gear_fault"] = self.dressed(entry)
                entry["span"][1] = _size(logs["Server"])
                entry["marks"].append([round(time.monotonic() - begun), entry["span"][1], _size(logs["Playerbots"])])
        entry.pop("unowned_at", None)
        self.done(entry)
        return entry

    def record(self, batch: str) -> dict | None:
        for line in _tail(self.out / "lab" / "labruns.jsonl", 0):
            with contextlib.suppress(ValueError):
                if isinstance(found := json.loads(line), dict) and found.get("batchId") == batch:
                    return found
        return None

    def dressed(self, entry: dict) -> tuple[dict | None, str | None]:
        """What the group wore, read as a set's group is once it has logged out."""
        spec = next(spec for spec in sets.BRC.specs if spec.name == "A")
        record = dict(comp=[dict(guid=guid) for guid in entry.get("guids", {}).values()],
                      endedAtMs=int((entry["record"] or {}).get("endedAt") or time.time() * 1000))
        return gear.checked(self.layout, record, spec.ilvl, spec.ilvl)

    # mod-leeroy's owner and guild

    def proven(self, entry: dict, logs: dict) -> bool:
        told = {int(m.group(1)) for line in _tail(logs["Server"], entry["span"][0])
                if (m := PROOF.search(line))}
        return _all_told(self.members(entry), told)

    @staticmethod
    def members(entry: dict) -> set[int]:
        return {guid for name, guid in entry.get("guids", {}).items() if name != entry["person"]}

    @contextlib.contextmanager
    def owned(self, entry: dict):
        """The person as mod-leeroy's owner and the four bots in the synthetic guild, for this try alone."""
        path = self.layout.configs / CONF
        if (owner := entry["guids"].get(entry["person"])) is None:
            raise world.WorldError("the database has no number for the character without a bot's AI")
        try:
            provision.refuse_live_identity(self.layout, {"fixture-owner": str(owner),
                                                         "fixture-guild": read_conf(path)["Leeroy.GuildId"]})
        except LayoutError as error:
            raise LayoutError(f"the lab's character can't be mod-leeroy's owner here: {error}") from None
        self.state["guests"] = bots = [name for name in entry["names"] if name != entry["person"]]
        self.save()
        try:
            for name in bots:
                self.ask(f'guild invite {name} "{GUILD}"')
            _lend(self.layout, self.out, self.state, owner)
            self.ask(".reload config")
            entry["unowned_at"] = time.monotonic() + PROOF_WAIT_S
            yield
        finally:
            _give_back(self.layout, self.out, self.state)
            if world.running(self.layout):
                self.ask(".reload config")
                self.clear_guild()

    def clear_guild(self) -> None:
        """Whoever an earlier try left in the guild leaves it: also in the next world, where this one went down."""
        for name in self.state.get("guests", []):
            self.ask(f"guild uninvite {name}")
        self.state["guests"] = []
        self.save()


def _left(reading: Reading, out: Path, state: dict) -> list[int]:
    held = sets.voids(out)
    return [seed for seed in reading.seeds
            if seed not in {r["seed"] for r in _tries_of(state) if r["plan"] not in held}]


def run(layout, name: str, resume=None, reason: str | None = None, log=print) -> dict:
    reading = READINGS[name]
    if resume:
        _after_a_kill(layout, Path(resume), reading, log)
    checked = check(layout, reading)
    live = settings(layout) if reading.overlay == LIKE_LIVE else {}
    low = low_mana(layout) if live else None
    if resume:
        out = Path(resume)
        state = _resumed(layout, out, reading, checked, live, low, reason)
    else:
        if reason:
            raise LayoutError("--reason says why a reading goes on, and this one begins")
        _refuse_played(layout, reading, checked.source)
        out = Path(layout.data) / "runs" / f"{time.strftime('%Y%m%d_%H%M%S')}-brc-live-{name}-{uuid.uuid4().hex[:8]}"
        out.mkdir(parents=True)
        state = dict(kind=KIND, format=1, reading=name, source=checked.source, sql=checked.sql, overlay=reading.overlay,
                     rows=checked.rows, live=live, low_mana=low, sessions=[], runs=[], faults=[], inflight=None,
                     resumed=[], guests=[], lent=None)
    state["sets"] = after_sets(layout, checked.source)
    sets._save(out, state)
    log(_sets_text(state["sets"]))
    sessions = sets.Sessions(layout, out, state, LABEL, log)
    player = Player(layout, reading, out, state, sessions, log)
    seed, ended = None, {}

    def where() -> dict:
        plan = (state["inflight"] or {}).get("plan")
        return dict(when=f"{'at' if plan else 'after'} {name} seed {seed}", set=name, seed=seed, plan=plan)

    with _lab_files(out) if reading.scenario else contextlib.nullcontext():
        try:
            while left := _left(reading, out, state):
                seed = left[0]
                if sum(v["seed"] == seed for v in sets.voids(out).values()) >= sets.VOIDS_PER_SEED:
                    raise world.WorldError(f"seed {seed}: {sets.VOIDS_PER_SEED} void attempts, for the PM")
                if sessions.live is None:
                    if why := sessions.boot():
                        ended["paused"] = why
                        break
                    player.clear_guild()
                entry = player.play(seed)
                if entry["gone"] or not world.running(layout):
                    sessions.by_itself(dict(where(), when=f"under {name} seed {seed}", plan=entry["plan"]), True)
                elif why := (_disturbed(reading, out, state, (entry["session"], Path(layout.logs)))
                             or presence.owner_offline(layout, log, label=LABEL)):
                    ended["paused"] = why
                    break
        except (world.WorldError, sets.VoidsUnread, RaError, OSError, ValueError, LayoutError,
                mysql.MysqlError) as error:
            ended["error"] = world.ra_error_text(error)
            if state["inflight"]:
                state["inflight"]["cut"] = ended["error"]
        finally:
            try:
                if sessions.up and not world.running(layout):
                    sessions.note_end(where())
                sessions.end(where)
            except Exception as error:  # the report is always written
                ended["shutdown_error"] = f"{type(error).__name__}: {world.ra_error_text(error)}"
            state["ended"] = ended
            sets._save(out, state)
            report = write(out)  # after Ctrl+C too
    return report


# The report


def _all_told(members: set[int], told: set[int]) -> bool:
    """Whether each of the four bots has its line. A bot without a number has none."""
    return len(members) == BOTS and members <= told


def _instance(reading: Reading, entry: dict, folder: Path, server: list[str]) -> int | None:
    """The run's instance by its record. Without one, a plan's is in dungeon-clear's log, and a lab run's is the one
    that the observer's lines in its span name, if it is one alone: the lab's log never names it."""
    found = (entry.get("record") or {}).get("instance" if reading.scenario else "instanceId")
    if found is not None:
        return found
    if reading.scenario is None:
        return brc_diag.running_instance(sets._lines(folder / "DungeonClear.log"), entry.get("run") or "")
    named = {int(m.group(1)) for line in server if (m := re.search(r"\bdojo_brc_\w+ instance=(\d+)(?!\S)", line))}
    return named.pop() if len(named) == 1 else None


def _try(reading: Reading, folder: Path, state: dict, entry: dict, older: set) -> dict:
    record, cut, span = entry.get("record") or {}, entry.get("cut"), entry.get("span", (0, None))
    server, bots = ((folder / log).read_bytes() if (folder / log).is_file() else b""
                    for log in ("Server.log", "Playerbots.log"))
    lines = server[slice(*span)].decode("utf-8", errors="replace").splitlines()
    found = dict(seed=entry["seed"], plan=entry["plan"], session=entry["session"], gear=entry.get("gear"), came_to=None,
                 instance=_instance(reading, entry, folder, lines), end=record.get("end", record.get("result")))
    why = ["the server went down or hung under it"] * bool(entry.get("gone"))
    why += [f"cut off: {cut}" if isinstance(cut, str) else "cut off"] * bool(cut)
    if reading.scenario:
        why += ["no character without a bot's AI was in the group"] * (entry.get("person") is None)
        why += [entry["again"]] if entry.get("again") else []
        why += ["no line says whether the lab hid anybody"] * (entry.get("hidden") is None)
        why += [f"the lab hid {entry['hidden']} creature(s)"] * bool(entry.get("hidden"))
        why += list(filter(None, [entry.get("gear_fault")]))
        why += ["it was in an older try's instance"] * ((entry["session"], found["instance"]) in older)
        older.update([(entry["session"], found["instance"])] * (found["instance"] is not None))
    why += ["stopped at the runner's own limit"] * bool(entry.get("manual"))
    why += ["it left no record"] * (not record and not why)
    mine = brc_diag.own_lines(lines, found["instance"])
    try:
        if reading.owner:
            members = Player.members(entry)
            found.update(clashes(server, bots, entry.get("marks", []), found["instance"] or 0, members, span))
            found["told"] = len(members) - len(found["unproven"])
            found["proven"] = _all_told(members, members - set(found["unproven"]))
            nothing = found["proven"] and all(pull["off"] or pull["cut"] for pull in found["pulls"])
        elif reading.scenario:
            fight = corla(mine, lines)
            found.update(fight, came_to=None if why else fight["came_to"], disturbed=bool(fight["named"]) and not why)
            why += ["a win for a person to look at: " + ", ".join(fight["look"])] * bool(fight["look"])
            why += ["no end line tells how her first pull ended"] * (fight["result"] not in CAME_TO and not why)
            nothing = False
        else:
            found["proven"] = entry.get("record") is not None  # `run_one` gives none that shows other gear or rest
            found["pulls"] = mana(mine, state["low_mana"])
            nothing = all(pull["short"] is None for pull in found["pulls"])
        why += ["no boss pull that can be read"] * (nothing and not why)
    except gates.Malformed as error:  # its message names fields alone
        why.append(f"an unreadable line ({error})")
        found.update(dict(pulls=[]) if reading.scenario is None else dict(disturbed=False))
    return dict(found, why="; ".join(why) or None)


def _tries(reading: Reading, out: Path, state: dict, live: tuple[str, Path] | None = None) -> list[dict]:
    """The tries that no hold of the machine's guard covers. `live`: the session that still plays, and where its logs
    are."""
    held, older = sets.voids(out), set()
    return [_try(reading, live[1] if live and live[0] == entry["session"] else out / entry["session"], state, entry,
                 older)
            for entry in _tries_of(state) if entry["plan"] not in held]


def _disturbed(reading: Reading, out: Path, state: dict, live: tuple[str, Path]) -> str | None:
    """The call stops at the second disturbed try, as the diagnosis does; one that goes on by hand stops at the next."""
    if reading.name != "corla-human":
        return None
    tries = _tries(reading, out, state, live)
    return TO_PM if tries and tries[-1]["disturbed"] and _count(tries) >= brc_diag.MAX_DISTURBED else None


def _count(tries: list[dict]) -> int:
    return sum(t["disturbed"] for t in tries)


def _names(slugs) -> str:
    said = [part.label for slug in slugs for part in brc_diag.PARTS if part.name == slug]
    return " and ".join(filter(None, [", ".join(said[:-1]), *said[-1:]]))


def _answer(reading: Reading, tries: list[dict], left: list[int]) -> str | None:
    """An answer holds for the bosses that were read alone, in runs with their proof (`_aside` names what the others
    show). While a seed is left or a run says nothing there is none, but for a loss through mana and a place to read:
    one is enough."""
    if reading.name == "corla-human":
        return corla_answer([t["came_to"] for t in tries], _count(tries))
    read = bosses(reading, tries)["read"]

    def beside(unread) -> str:
        """The pulls that nobody can read, which count neither way (PM, 2026-12-30)."""
        names = ", ".join(f"seed {t['seed']} {p['boss']} pull {p['pull']}" for t, p in unread)
        return f" (not known for {names}, for the PM)" if names else ""
    if reading.owner:
        unread = beside((t, p) for t in tries if t["proven"] for p in t["pulls"] if p["off"] or p["cut"])
        if places := sum(len(t["found"]) for t in tries if t["proven"]):
            return f"{places} {CLASH}{unread}"
        if not left and not all(t["proven"] for t in tries):
            return EMPTY
        return None if left or not read or any(t["why"] for t in tries) else f"{NO_CLASH} at {_names(read)}{unread}"
    unread = beside((t, p) for t in tries for p in t["pulls"] if p["short"] is None)
    if short := ", ".join(f"seed {t['seed']} {p['boss']} pull {p['pull']}" for t in tries if t["proven"]
                          for p in t["pulls"] if p["short"]):
        return f"{SHORT_OF_MANA}: {short}, so live gets the judged rest settings at the release{unread}"
    return None if left or not read or any(t["why"] for t in tries) else f"{MANA_HELD} at {_names(read)}{unread}"


def _aside(reading: Reading, tries: list[dict]) -> str | None:
    """What the runs without their proof show, whatever the answer is: it is none, and nobody may miss it."""
    if reading.overlay != LIKE_LIVE:
        return None
    seen = sum(len(t["found"]) if reading.owner else sum(p["short"] is True for p in t["pulls"])
               for t in tries if not t["proven"])
    what = CLASH if reading.owner else SHORT_OF_MANA
    return f"also {seen} {what} in runs without proof, for the PM" if seen else None


def write(out) -> dict:
    """The report from the folder alone; nothing starts."""
    out = Path(out)
    state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    if state.get("kind") != KIND:
        raise LayoutError(f"{out.name} holds no reading")
    reading, held = READINGS[state["reading"]], sets.voids(out)
    tries, left = _tries(reading, out, state), _left(reading, out, state)
    report = dict(kind=KIND, format=1, notice=NOTICE, reading=reading.name, about=reading.about, dungeon=DUNGEON,
                  out=str(out),
                  source=state["source"], rows=state["rows"], overlay=state["overlay"], live=state["live"],
                  low_mana=state["low_mana"],
                  sets=state["sets"], tries=tries, left=left,
                  answer=_answer(reading, tries, left), aside=_aside(reading, tries),
                  bosses=bosses(reading, tries) if reading.overlay == LIKE_LIVE else None,
                  held=[v["seed"] for v in held.values()], resumed=state["resumed"],
                  guests=state["guests"], lent=state.get("lent") is not None,
                  world_ended=state.get("world_ended", []), paused=None)
    report.update(state.get("ended", {}))
    (out / "live-report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    (out / "live-report.txt").write_text(text(report), encoding="utf-8")
    return report


def _say(value, unit="") -> str:
    return "not known" if value is None else f"{value:g}{unit}"


def _try_text(t: dict) -> list[str]:
    out = [f"{DUNGEON} seed {t['seed']} ({t['plan']}, {t['session']}, instance {_say(t['instance'])}): "
           + (t["came_to"] or f"ended by {t['end'] or 'nothing known'}") + (f"; says nothing: {t['why']}" if t["why"]
                                                                            else "")]
    if "evolved" in t:
        out.append(f"  Corla's first pull: {t['result']
                                            or 'not known'} in {_say(t['ms'] and t['ms'] / 1000, ' s')}, zealots "
                   f"evolved {_say(t['evolved'])}, longest without a beam held {_say(t['unbeamed_s'], ' s')}")
        if t["named"]:
            out.append("  in the fight with her, which disturbs a try: "
                       + ", ".join(f"{m['entry']} (spawn {m['spawn']})" for m in t["named"]))
        if t["doubt"]:
            out.append(f"  nobody can tell whether another mob disturbed it: {t['doubt']}")
    if "told" not in t:
        out += ["  no record proves its gear and its rest settings"] * (not t.get("proven", True))
        out += [_mana_text(p) for p in t.get("pulls", [])]
        return out
    out.append("  mod-leeroy's rules were on for all four bots" if t["proven"] else
               f"  no proof that mod-leeroy's rules were on for all four bots ({t['told']} have their line)")
    out += [f"  {p['boss']} pull {p['pull']} is no reading: "
            + (p["cut"] or f"{len(p['off'])} bot(s) without the rules as it began")
            for p in t["pulls"] if t["proven"] and (p["off"] or p["cut"])]
    out += [f"  {f['boss']} pull {f['pull']}: {f['text']}"
            + (" | this minute also covers time outside the pull" if f["outside"] else "") + " | beside it: "
            + (", ".join(f"{k} {v}" for k,
                         v in f["beside"].items()) or "none of the dungeon's own rules") for f in t["found"]]
    return out


def _mana_text(p: dict) -> str:
    length = "" if p["ms"] is None else f" in {p['ms'] / 1000:.0f} s"
    return (f"  {p['boss']} pull {p['pull']}: {p['result'] or 'no end known'}{length}, healer's mana "
            f"{_say(p['engage'], ' %')} as it began, lowest before the first death {_say(p['lowest'], ' %')}"
            + (f", {SHORT_OF_MANA}" if p["short"] else "") + (f"; not known: {p['unread']}" if p["unread"] else ""))


def _covers(found: dict) -> str:
    """Which bosses an answer holds for, for the report's first line."""
    return "; ".join([f"Read at {_names(found['read']) or 'no boss'}",
                      *([f"met but not readable: {_names(found['unread'])}"] if found["unread"] else []),
                      *([f"never met, for the PM: {_names(found['never'])}"] if found["never"] else [])])


def _sets_text(found: list[dict]) -> str:
    return "After the sets of this build: " + "; ".join(
        ", ".join([f"{s['run']} {s['verdict']}", *s["other"]]) for s in found)


def text(report: dict) -> str:
    answer = report["answer"] or ("No answer yet" if report["left"] else "No answer, for the PM")
    out = [f"{report['reading']}: {report['about']}. {'; '.join(filter(None, [answer, report['aside']]))}."
           + (f" {_covers(report['bosses'])}." if report["bosses"] else ""), _sets_text(report["sets"]),
           report["notice"], report["out"]]
    if report["live"]:
        out.append("Like live meant, that day: " + "; ".join(f"{k} = {v}" for k, v in report["live"].items()))
        out.append(f"A healer's mana is low below {LOW_MANA} = {report['low_mana']} %, by the realm's own config")
    out += [f"Stopped: {report[k]}" for k in ("error", "paused", "shutdown_error") if report.get(k)]
    out += [f"Went on {r['at']}: {r['reason']}" for r in report["resumed"]]
    if report["guests"]:
        out.append(f"{', '.join(report['guests'])} are still in the guild" + (
            "; the next world of this reading takes them out" if report["left"] else
            ", and no seed is left whose world would take them out: `guild uninvite` does, in the dojo's next world"))
    if report["lent"]:
        out.append(f"{CONF} was not put back: it may still name the lab's character as mod-leeroy's owner, and "
                   "--resume puts the original back")
    if report["held"]:
        out.append(f"Held by the machine's guard, so played again: {brc_diag._seeds(report['held'])}")
    if report["left"]:
        out.append(f"Left: {brc_diag._seeds(report['left'])}")
    return "\n".join([*out, "", *(line for t in report["tries"] for line in _try_text(t))]) + "\n"
