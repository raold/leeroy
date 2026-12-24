"""The Throne of the Tides gate's judge: the pre-registered bars (tot-creatures-plan.md "Gates": G1-G12, C1-C7; G2, C1,
C3 and G9 as re-registered 2026-12-21) over two sets of dungeon-clear test runs (ten at level 82, five at 80), the
stimulus runs and the boot log. Shared parts and field types: gates.py.

Inputs per run: its dc_testruns.jsonl record and the Server.log lines written while it ran: mod-leeroy's
`tott_encounter` and the dojo observer's lines. A boss is nazjar, ulthok, ghursha or ozumat (Ozumat's engage is
Neptulon's gossip).

    tott_encounter boss=<boss> event=engage|wipe|done ms=<count> alive=<count> deaths=<count>
        one engage per pull, one wipe per lost pull, at most one done per boss
    dojo_tott_open instance=<count>
        one per run, at its first player in: it and the mech line bound the run's span and name its instance, which the
        runner pairs with the dc record; the judge reads neither
    dojo_tott_fight boss=<boss> pull=<count1> result=kill|wipe ms=<count> tank_loss_pct_s=<rate>
        one per boss pull; exactly one kill line for each boss with a done line, none for any other
    dojo_tott_neptulon pull=<count1> result=kill|wipe min_pct=<count>
        one per Ozumat pull, with that fight line's pull and result: Neptulon's lowest health in it
    dojo_tott_mech instance=<count> <every MECH field>
        exactly once per run, at its close. A "kill pull" field starts afresh at that boss's engage and is kept at its
        kill; the others cover the whole run.
            done_mask             the instance's boss states at close, bit i set when boss i is DONE (G2, G3)
            nazjar_shields        kill pull: Waterspout Shield phases
            geyser_hits           kill pull: players hit by Geyser Eruption (75700)
            shock_interrupts      kill pull: Shock Blast (76008) interrupted
            fissure_streak_s_max  kill pull: most seconds in a row one player took Dark Fissure damage: the larger of
                                  one fissure's ticks and the whole seconds his hits from any fissure span, plus one
            erunak_release_pct    kill pull: Erunak's health % on the first second after his hold (76616) ended; 0 never
            erunak_friendly       at Ghur'sha's done, Erunak friendly
            absorb_heal_pct       kill pull: Absorb Magic's heals (76308) in % of Ghur'sha's maximum health
            enslave_ms_max, enslave_update_ms   the longest Enslave (76207) on a player, and Ghur'sha's update
                                  interval when it ended: the script ends it at his first update 20 s in
            agony_interrupts      kill pull: hits on Ghur'sha by a spell with an interrupt-cast effect while he has
                                  Unrelenting Agony (76339), as his script counts them; it must equal the script's
                                  tott_agony_interrupted lines in that pull
            neptulon_alive, sappers_killed, surge_all   Neptulon alive and Tidal Surge (76155) on every living member at
                                  the last second before Ozumat's beaten blow (the blow strips the surge from every
                                  player, and his done follows 3 s later), and Faceless Sappers killed in the kill pull
            p3_ms                 kill pull: phase 3, to his beaten blow (the 3 s after it are his outro), read
                                  long: from the second before he is seen attackable to the first second the blow
                                  is seen
            p3_dealers, p3_dealers_hit   the damage dealers alive at the last second before his beaten blow, and
                                  those of them who damaged Ozumat in the kill pull
            ozumat_reach          his combat reach seen in phase 3
            door1_samples, door1_shut   samples of door 1 (204338) from the first event progress to Ulthok's engage and
                                  after his done, and those that found it shut
            defense_used          the defense system (203199) used
            ulthok_summoned, ulthok_after_defense_ms, stalls_before_ulthok   Ulthok summoned after its use, how long
                                  after (read long: from the second before the use is seen), and dc stalls between
                                  them
            sentry4_dead          the fourth Tainted Sentry (40925) died
            door4_opened, door4_after_ms   door 4 (204341) opened, and how long after the fourth sentry's death
            corruptions_read      both corruption readings taken: the run lasted 120 s past door 4's opening
            corruptions_65s, corruptions_120s, corruptions_new   Unstable Corruptions alive 65 s and 120 s after door 4
                                  opened, and corruption lives begun after it (alive, and not at the second before)
            charm_after_ms_max    the longest a player stayed charmed after Ghur'sha's death, a wipe or an evade,
                                  read long: from his death (a wipe or an evade: the second before it is seen) to the
                                  first second the player is seen free, or to the run's close
    dojo_tott_flat spell=<count> amount=<int>
        each flat amount seen applied
    dojo_tott_stim name=wipe gossip_back_ms=<count> phase2=<flag>            S1
    dojo_tott_stim name=restart ulthok_summoned=<flag> engaged=<flag>        S2
    dojo_tott_stim name=quickkill boss=<boss> kill_ms=<count> auras_left=<count>   S3 (QUICK_KILL_AURAS, one second
                                  after the kill, kill_ms after the pull; Ozumat's: after phase 3 began)
    dojo_tott_stim name=sentries door4_open=<flag> corruptions=<count>       S4
    dojo_tott_stim name=xp level=81 gained=<count> needed=<count1>           S5, from the runs' spans
    dojo_tott_stim name=elevator members=<count1> reached=<count> slowest_ms=<count>   S6

The record needs `bossesKilled` and `durationS` (non-negative integers) and `deaths` (a list, or a count). A clear is
the instance's own four boss states DONE (the mech line's done_mask), never dc's `bossesKilled`, which counts objectives
(#682 review r1 I2). An "every kill" bar reads the runs that killed its boss; an "n of 10" bar counts all ten runs,
a run without the kill counting against it, as BRC's do. C1, C2 and C3 are registered for every run: a run with no
door 1 sample, lost before the defense system was used or before the fourth sentry died, or closed before the
corruptions' 120 s reading after door 4 opened, has no reading, and makes the bar no data, never a pass (PM,
2026-12-21). A run whose lines a bar needs are unusable is unread the same way: G7 and G12 need the fight lines, since
every kill-pull reading is written with its kill line. A known fail beats no data (PM, 2026-12-21, #686 review r1): a
count the unread runs could not rescue, a read run failing an every-run bar, or one part of a bar failing while another
has no data, fails it; a median bar (G4-G6) cannot know that and stays no data. A run's done_mask must name exactly the
bosses with done lines, and Ozumat needs one fight line for each engage. Verdicts carry ids and counts only."""

from __future__ import annotations

from dataclasses import dataclass, field

from . import gates as g
from .gates import Boot, Gate, LoadIds, Malformed, Run  # noqa: F401

MAP = 643
LABEL = "Throne of the Tides"
BOSSES = ("nazjar", "ulthok", "ghursha", "ozumat")
WINDOWS_MS = {"nazjar": (120000, 240000), "ulthok": (50000, 120000), "ghursha": (70000, 170000),
              "ozumat": (140000, 300000)}
MIN_KILL_MS = 30000
FLOORS_MS = {"ozumat": 110000}  # his first phase is fixed at 96 s
CLEAR_LIMIT_S = 3000
ALL_DONE = 0b1111
SET_82, SET_80 = 10, 5
CLEARS_82, CLEARS_80 = 9, 3
TOUGH, TOUGH_NEED = ("nazjar", "ulthok", "ghursha"), 2
XP_LEVEL = 81
# G1: both slugs' staged rows as ids.load_ids reads their --sql-out files (tot-creatures-plan.md setup notes):
# creature_template 39 + gameobject_template 14 entries, creature 171 + gameobject 13 guids (177 numbers, 7 in
# both), spell_dbc 129.
LOAD_COUNTS = {"entries": 53, "guids": 177, "spells": 129}
FLAT_SPELLS = (76155,)
QUICK_KILL_AURAS = (80564, 75992, 76026, 76094, 76207, 76213, 76230, 76155, 83561, 83608)
QUICK_KILL_MS = 5000  # S3: within 5 s of the pull (Ozumat's: of phase 3)
ERUNAK_RELEASE_PCT = (45, 50)  # the script holds him at ceil(max/2); the observer reads the next 1 s tick (PM)
ENSLAVE_MS = 20000
ENSLAVE_UPDATE_CAP_MS = 500  # the script's backstop ends Enslave at Ghur'sha's update; allowed past 20 s (PM)
NEPTULON_FLOOR_PCT = 30
P3_LIMIT_MS = 90000
O2_AT = 3
ORDER = tuple(f"G{i}" for i in range(1, 13)) + tuple(f"C{i}" for i in range(1, 8))

ENCOUNTER = {"boss": "boss", "event": ("engage", "wipe", "done"), "ms": "count", "alive": "count", "deaths": "count"}
FIGHT = {"boss": "boss", "pull": "count1", "result": ("kill", "wipe"), "ms": "count", "tank_loss_pct_s": "rate"}
NEPTULON = {"pull": "count1", "result": ("kill", "wipe"), "min_pct": "count"}
OPEN_TAG = "dojo_tott_open"
OPEN = {"instance": "count"}
AGONY = {"spell": "count"}
MECH_FIELDS = (
    ("done_mask", "count"), ("nazjar_shields", "count"), ("geyser_hits", "count"), ("shock_interrupts", "count"),
    ("fissure_streak_s_max", "count"), ("erunak_release_pct", "count"), ("erunak_friendly", "flag"),
    ("absorb_heal_pct", "rate"), ("enslave_ms_max", "count"), ("enslave_update_ms", "count"),
    ("agony_interrupts", "count"),
    ("neptulon_alive", "flag"), ("sappers_killed", "count"), ("surge_all", "flag"), ("p3_ms", "count"),
    ("p3_dealers", "count"), ("p3_dealers_hit", "count"), ("ozumat_reach", "rate"), ("door1_samples", "count"),
    ("door1_shut", "count"), ("defense_used", "flag"), ("ulthok_summoned", "flag"),
    ("ulthok_after_defense_ms", "count"), ("stalls_before_ulthok", "count"), ("sentry4_dead", "flag"),
    ("door4_opened", "flag"), ("door4_after_ms", "count"), ("corruptions_read", "flag"), ("corruptions_65s", "count"),
    ("corruptions_120s", "count"), ("corruptions_new", "count"), ("charm_after_ms_max", "count"))
MECH = dict(MECH_FIELDS)
PARTY_ENSLAVE = {}
FLAT = {"spell": "count", "amount": "int"}
STIM_TAG = "dojo_tott_stim"
STIM = {"wipe": {"gossip_back_ms": "count", "phase2": "flag"},
        "restart": {"ulthok_summoned": "flag", "engaged": "flag"},
        "quickkill": {"boss": "boss", "kill_ms": "count", "auras_left": "count"},
        "sentries": {"door4_open": "flag", "corruptions": "count"},
        "xp": {"level": "count", "gained": "count", "needed": "count1"},
        "elevator": {"members": "count1", "reached": "count", "slowest_ms": "count"}}


def _rows(lines, tag: str, schema: dict) -> list[dict]:
    return g.rows(lines, tag, schema, BOSSES)


@dataclass
class _Parsed:
    run: Run
    number: int = 0  # the run's place in its set, from 1, for details
    bad: dict[str, str] = field(default_factory=dict)
    killed: int | None = None
    duration: int | None = None
    deaths: int | None = None
    done: dict[str, dict] = field(default_factory=dict)
    engaged: set[str] = field(default_factory=set)
    engages: dict[str, int] = field(default_factory=dict)
    wiped: set[str] = field(default_factory=set)
    kills: dict[str, dict] = field(default_factory=dict)
    ozumat: set[tuple[int, str]] = field(default_factory=set)  # his fight lines' pulls and results
    neptulon: list[dict] = field(default_factory=list)
    mech: dict = field(default_factory=dict)
    flats: list[dict] = field(default_factory=list)

    @classmethod
    def of(cls, run: Run, number: int = 0) -> "_Parsed":
        p = cls(run, number)
        for kind, step in (("record", p._record), ("encounter", p._encounter), ("fight", p._fight),
                           ("neptulon", p._neptulon), ("mech", p._mech), ("agony", p._agony), ("flat", p._flat)):
            if run.no_lines is not None and kind != "record":
                p.bad[kind] = run.no_lines
                continue
            try:
                step()
            except Malformed as e:
                p.bad[kind] = str(e)
        if "mech" not in p.bad and "encounter" not in p.bad:
            mask = p.mech["done_mask"]
            if mask > ALL_DONE or {b for i, b in enumerate(BOSSES) if mask >> i & 1} != set(p.done):
                p.bad["mech"] = "dojo_tott_mech: done_mask does not match the done lines"
        return p

    def _record(self):
        got = g.read_record(self.run)
        if got is not None:
            self.killed, self.duration, self.deaths = got

    def _encounter(self):
        rows = _rows(self.run.lines, "tott_encounter", ENCOUNTER)
        if not rows:
            raise Malformed("tott_encounter: missing")
        for r in rows:
            boss, event = r["boss"], r["event"]
            if event == "done":
                if boss in self.done:
                    raise Malformed("tott_encounter: done twice")
                self.done[boss] = r
            (self.engaged if event == "engage" else self.wiped if event == "wipe" else set()).add(boss)
            if event == "engage":
                self.engages[boss] = self.engages.get(boss, 0) + 1

    def _fight(self):
        if "encounter" in self.bad:
            raise Malformed("dojo_tott_fight: tott_encounter unusable")
        seen = set()
        for r in _rows(self.run.lines, "dojo_tott_fight", FIGHT):
            key = (r["boss"], r["pull"])
            if key in seen or (r["result"] == "kill" and r["boss"] in self.kills):
                raise Malformed("dojo_tott_fight: twice")
            seen.add(key)
            if r["boss"] == "ozumat":
                self.ozumat.add((r["pull"], r["result"]))
            if r["result"] == "kill":
                self.kills[r["boss"]] = r
        if set(self.kills) != set(self.done):
            raise Malformed("dojo_tott_fight: kill lines do not match the done lines")
        if len(self.ozumat) != self.engages.get("ozumat", 0):
            raise Malformed("dojo_tott_fight: not one Ozumat fight line for each engage")

    def _neptulon(self):
        if "fight" in self.bad:
            raise Malformed("dojo_tott_neptulon: dojo_tott_fight unusable")
        rows = _rows(self.run.lines, "dojo_tott_neptulon", NEPTULON)
        if len({r["pull"] for r in rows}) != len(rows):
            raise Malformed("dojo_tott_neptulon: twice")
        if {(r["pull"], r["result"]) for r in rows} != self.ozumat:
            raise Malformed("dojo_tott_neptulon: not one reading for each Ozumat pull")
        self.neptulon = rows

    def _mech(self):
        rows = _rows(self.run.lines, "dojo_tott_mech", MECH)
        if len(rows) != 1:
            raise Malformed("dojo_tott_mech: missing" if not rows else "dojo_tott_mech: twice")
        self.mech = rows[0]

    def _agony(self):
        """The script's tott_agony_interrupted lines in Ghur'sha's kill pull, against the observer's count."""
        if "encounter" in self.bad or "mech" in self.bad:
            raise Malformed("tott_agony_interrupted: tott_encounter or dojo_tott_mech unusable")
        engage = done = None
        pull = kill_pull = 0
        for line in self.run.lines:
            if g.raw([line], "tott_agony_interrupted"):
                _rows([line], "tott_agony_interrupted", AGONY)
                if not engage:
                    raise Malformed("tott_agony_interrupted: outside a Ghur'sha pull")
                pull += 1
                continue
            for r in _rows([line], "tott_encounter", ENCOUNTER):
                if r["boss"] != "ghursha":
                    continue
                engage = r["event"] == "engage"
                if r["event"] == "done":
                    done, kill_pull = True, pull
                pull = 0 if engage else pull
        if done and kill_pull != self.mech["agony_interrupts"]:
            raise Malformed("tott_agony_interrupted: not the kill pull's agony_interrupts")

    def _flat(self):
        self.flats = _rows(self.run.lines, "dojo_tott_flat", FLAT)

    def cleared(self) -> bool | None:
        """True or False for a judged run, None when its record or its mech line is unusable."""
        if self.run.crashed or self.run.manual:
            return False
        if "record" in self.bad or "mech" in self.bad:
            return None
        return self.mech["done_mask"] == ALL_DONE and self.duration <= CLEAR_LIMIT_S

    def clear_problem(self) -> str:
        return self.bad.get("record") or self.bad["mech"]


def cleared(run: Run) -> bool | None:
    """A clear as G2 and G3 count it: all four bosses done within the clear limit, never a crashed or manual run; None
    when the record or the mech line is unusable."""
    return _Parsed.of(run).cleared()


def _set_gate(name: str, runs: list[_Parsed], kinds: tuple[str, ...], parts_of, unread_aware: bool = False) -> Gate:
    """A bar over set A. A run missing one of its kinds is unread: the bar is no data, never a pass. An unread-aware
    bar (parts_of(read runs, unread count)) still fails when the read runs fail it whatever the unread ones hold; the
    others (medians) cannot know that and stay no data. Across parts, a fail beats no data (PM 2026-12-21)."""
    if len(runs) != SET_82:
        return Gate(name, "no data", f"{len(runs)} runs; the bar needs {SET_82}")
    unread = [p for p in runs if any(k in p.bad for k in kinds)]
    if not unread:
        return g.gate(name, parts_of(runs, 0) if unread_aware else parts_of(runs), fail_first=True)
    first = unread[0]
    why = (None, f"run {first.number}: {next(first.bad[k] for k in kinds if k in first.bad)}")
    if not unread_aware:
        return Gate(name, "no data", why[1])
    blank = {id(p) for p in unread}
    return g.gate(name, parts_of([p for p in runs if id(p) not in blank], len(unread)) + [why], fail_first=True)


def _m(p: _Parsed, key: str):
    return p.mech[key]


def _enslave_over(p: _Parsed) -> bool:
    return _m(p, "enslave_ms_max") <= ENSLAVE_MS + min(_m(p, "enslave_update_ms"), ENSLAVE_UPDATE_CAP_MS)


def _killed(runs: list[_Parsed], boss: str) -> list[_Parsed]:
    return [p for p in runs if boss in p.done]


def _mechanics(runs: list[_Parsed], unread: int):
    def did(boss, ok):
        return lambda p: boss in p.done and ok(p)

    lo, hi = ERUNAK_RELEASE_PCT
    return [
        g.every(_killed(runs, "nazjar"), lambda p: _m(p, "nazjar_shields") >= 2, "both shield phases in Naz'jar kills",
                unread),
        g.ratio(runs, did("nazjar", lambda p: _m(p, "geyser_hits") == 0), 8, "nobody hit by a Geyser eruption",
                unread),
        g.ratio(runs, did("nazjar", lambda p: _m(p, "shock_interrupts") >= 1), 8, "Shock Blast interrupted", unread),
        g.ratio(runs, did("ulthok", lambda p: _m(p, "fissure_streak_s_max") < 3), 8,
                "nobody in Dark Fissure 3 s in a row", unread),
        g.every(_killed(runs, "ghursha"),
                lambda p: lo <= _m(p, "erunak_release_pct") <= hi and _m(p, "erunak_friendly") == 1,
                f"Erunak let go at {lo}-{hi}%, then friendly", unread),
        g.ratio(runs, did("ghursha", lambda p: _m(p, "absorb_heal_pct") < 5), 8, "Absorb Magic healed under 5%",
                unread),
        g.every(runs, _enslave_over, "every Enslave over in 20 s", unread),
        g.ratio(runs, did("ghursha", lambda p: _m(p, "agony_interrupts") >= 1), 8, "Unrelenting Agony interrupted",
                unread),
        g.every(_killed(runs, "ozumat"),
                lambda p: _m(p, "neptulon_alive") == 1 and _m(p, "sappers_killed") >= 3 and _m(p, "surge_all") == 1,
                "Neptulon alive, three sappers dead, Tidal Surge on everyone", unread),
    ]


def _reach(runs: list[_Parsed], unread: int):
    """A kill with no damage dealer alive at the last second before the beaten blow has no reach reading and is no
    miss toward O2; its phase 3 time is still read (PM 2026-12-21)."""
    kills = _killed(runs, "ozumat")
    if not kills:
        return [(None, "no Ozumat kill")]
    read = [p for p in kills if _m(p, "p3_dealers") >= 1]
    blind = [p for p in kills if _m(p, "p3_dealers") == 0]
    misses = sum(1 for p in read if _m(p, "p3_dealers_hit") != _m(p, "p3_dealers") or _m(p, "p3_ms") > P3_LIMIT_MS)
    slow = sum(1 for p in blind if _m(p, "p3_ms") > P3_LIMIT_MS)
    detail = (f"{len(read) - misses}/{len(read)} Ozumat kills with every dealer on him in phase 3 within "
              f"{P3_LIMIT_MS // 1000} s")
    if blind:
        detail += f"; {len(blind)} with no dealer left, no reach reading ({slow} past {P3_LIMIT_MS // 1000} s)"
    if misses >= O2_AT:
        detail += f"; {misses} misses: O1 out, build O2"
    if misses or slow:
        return [(False, detail)]
    return [(None if blind or unread else True, detail)]


def _every_read(runs: list[_Parsed], unread: int, checks, ok, label: str):
    """A bar registered for every run needs every run's reading. A run without one (each check is (missing(run), why))
    makes it no data, never a pass, unless a read run already fails it."""
    missing = [(p, why) for p in runs for absent, why in checks if absent(p)]
    blank = {id(p) for p, _ in missing}
    verdict, detail = g.every([p for p in runs if id(p) not in blank], ok, label, unread + len(blank))
    if missing:
        p, why = missing[0]
        detail += f"; run {p.number}: {why}, no reading"
    return [(verdict, detail)]


def _never(key: str):
    return lambda p: _m(p, key) == 0


def _door1(runs: list[_Parsed], unread: int):
    return _every_read(runs, unread, ((_never("door1_samples"), "no door 1 sample"),),
                       lambda p: _m(p, "door1_shut") == 0, "door 1 open at every sample")


def _ulthok(runs: list[_Parsed], unread: int):
    def ok(p):
        return (_m(p, "ulthok_summoned") == 1 and _m(p, "ulthok_after_defense_ms") <= 60000
                and _m(p, "stalls_before_ulthok") == 0)
    return _every_read(runs, unread, ((_never("defense_used"), "the defense system never used"),), ok,
                       "Ulthok summoned within 60 s of the defense system, no dc stall between")


def _door4(stimuli: dict):
    def parts(runs: list[_Parsed], unread: int):
        def ok(p):
            return (_m(p, "door4_opened") == 1 and _m(p, "door4_after_ms") <= 2000 and _m(p, "corruptions_65s") == 0
                    and _m(p, "corruptions_120s") == 0 and _m(p, "corruptions_new") == 0)
        checks = ((_never("sentry4_dead"), "the fourth sentry never died"),
                  (lambda p: _m(p, "door4_opened") == 1 and _m(p, "corruptions_read") == 0,
                   "closed before the corruptions' 120 s reading"))
        return _every_read(runs, unread, checks, ok, "door 4 open on the fourth sentry, no corruption left or new") + [
            _sentries(stimuli)]
    return parts


def _sentries(stimuli: dict):
    rows, why = _stim(stimuli, "sentries")
    if rows is None:
        return None, why
    good = sum(1 for s in rows if s["door4_open"] == 1 and s["corruptions"] == 0)
    return good == len(rows), f"S4: door 4 open and no corruption after the restart in {good}/{len(rows)}"


def _neptulon(runs: list[_Parsed], unread: int):
    kills = [r["min_pct"] for p in runs for r in p.neptulon if r["result"] == "kill"]
    wipes = [r["min_pct"] for p in runs for r in p.neptulon if r["result"] == "wipe"]
    if not kills:
        return [(None, "no Ozumat kill")]
    above = min(kills) >= NEPTULON_FLOOR_PCT
    return [(above if not above or not unread else None,
             f"Neptulon's lowest in a kill {min(kills)}% (fails under {NEPTULON_FLOOR_PCT}: then R14), "
             f"kills {len(kills)}"),
            (True, f"lowest in a wipe {min(wipes)}%, wipes {len(wipes)}" if wipes else "no wipe")]


def _charm(runs: list[_Parsed], unread: int):
    if not unread and not any("ghursha" in p.engaged for p in runs):
        return [(None, "no run reached Ghur'sha")]
    return [g.every(runs, lambda p: _m(p, "charm_after_ms_max") <= 2000,
                    "nobody charmed 2 s after Ghur'sha's death, a wipe or an evade", unread)]


def _flat(runs: list[_Parsed]) -> Gate:
    why = g.problem(runs, SET_82, ("flat",))
    if why:
        return Gate("C6", "no data", why)
    seen: dict[int, set[int]] = {s: set() for s in FLAT_SPELLS}
    for p in runs:
        for f in p.flats:
            if f["spell"] in seen:
                seen[f["spell"]].add(f["amount"])
    return Gate("C6", "report", " ".join(f"{s}=" + (",".join(str(a) for a in sorted(v)) if v else "none")
                                         for s, v in seen.items()))


def _reach_seen(runs: list[_Parsed]) -> Gate:
    why = g.problem(runs, SET_82, ("encounter", "mech"))
    if why:
        return Gate("C7", "no data", why)
    seen = sorted({_m(p, "ozumat_reach") for p in _killed(runs, "ozumat")})
    return Gate("C7", "report", "Ozumat's reach in phase 3: " + (", ".join(f"{r:.2f}" for r in seen) or "no kill"))


def _stim(stimuli: dict, name: str) -> tuple[list[dict] | None, str]:
    return g.stim(stimuli, name, STIM_TAG, STIM, XP_LEVEL, BOSSES)


def _wipe_restart(stimuli: dict) -> Gate:
    parts = []
    wipes, why = _stim(stimuli, "wipe")
    if wipes is None:
        parts.append((None, why))
    else:
        good = sum(1 for s in wipes if s["gossip_back_ms"] <= 60000 and s["phase2"] == 1)
        parts.append((good == len(wipes), f"S1: gossip back in 60 s and phase 2 again in {good}/{len(wipes)}"))
    restarts, why = _stim(stimuli, "restart")
    if restarts is None:
        parts.append((None, why))
    else:
        good = sum(1 for s in restarts if s["ulthok_summoned"] == 1 and s["engaged"] == 1)
        parts.append((good == len(restarts), f"S2: Ulthok summoned and engaged in {good}/{len(restarts)}"))
    return g.gate("G8", parts, fail_first=True)


def _quick_kill(stimuli: dict) -> Gate:
    """S3 is one quick kill of each boss (PM 2026-12-21: four runs). A kill past QUICK_KILL_MS is no quick kill and
    reads nothing; a quick kill that left an aura fails the bar whatever else is missing."""
    rows, why = _stim(stimuli, "quickkill")
    if rows is None:
        return Gate("G9", "no data", why)
    quick = [s for s in rows if s["kill_ms"] <= QUICK_KILL_MS]
    left = {b: max((s["auras_left"] for s in quick if s["boss"] == b), default=0) for b in BOSSES}
    detail = (f"{len(quick)} of {len(rows)} kills within {QUICK_KILL_MS // 1000} s, most auras left: "
              + " ".join(f"{b}={n}" for b, n in left.items()))
    if any(left.values()):
        return Gate("G9", "fail", detail)
    if sorted(s["boss"] for s in quick) != sorted(BOSSES) or len(rows) != len(BOSSES):
        missing = [b for b in BOSSES if b not in {s["boss"] for s in quick}]
        return Gate("G9", "no data", f"S3 needs one quick kill of each boss, {len(BOSSES)} in all"
                                     + (f"; none of {', '.join(missing)}" if missing else "") + f"; {detail}")
    return Gate("G9", "pass", detail)


def _xp(stimuli: dict) -> Gate:
    return g.xp(*_stim(stimuli, "xp"), "G10")


def _elevator(stimuli: dict) -> Gate:
    rows, why = _stim(stimuli, "elevator")
    if rows is None:
        return Gate("G11", "no data", why)
    good = sum(1 for s in rows if s["reached"] == s["members"] and s["slowest_ms"] <= 30000)
    return Gate("G11", "pass" if good == len(rows) else "fail",
                f"every member upstairs within 30 s of the leader in {good}/{len(rows)}")


def stimulus_gates(stimuli: dict[str, list[str]]) -> list[Gate]:
    """G8, G9, G10, G11 and C3's S4 half (C3-S4) from the stimuli's lines alone: the stimulus runner's verdicts."""
    ok, why = _sentries(stimuli)
    s4 = Gate("C3-S4", "no data" if ok is None else "pass" if ok else "fail", why)
    return [_wipe_restart(stimuli), _quick_kill(stimuli), _xp(stimuli), _elevator(stimuli), s4]


def xp_lines(runs: list[Run], cap: int) -> tuple[list[str], str]:
    """S5's xp lines for judge()'s stimuli["xp"], from the runs' spans (gates.xp_lines)."""
    return g.xp_lines(runs, cap, STIM_TAG, XP_LEVEL)


def judge(set_82: list[Run], set_80: list[Run], stimuli: dict[str, list[str]], boot: Boot | tuple[Boot, ...] | None,
          ids: LoadIds, counts: dict[str, int] | None = None) -> list[Gate]:
    """Every gate, in ORDER. Set A (level 82) judges everything but G3; set B (level 80) judges G3 only. `counts` are
    the installed rows' sizes the dry run printed (G1)."""
    a = [_Parsed.of(r, i) for i, r in enumerate(set_82, 1)]
    b = [_Parsed.of(r, i) for i, r in enumerate(set_80, 1)]
    gates = {
        "G1": g.load(boot, ids, counts, MAP, LABEL),
        "G2": g.clears("G2", a, SET_82, CLEARS_82, True), "G3": g.clears("G3", b, SET_80, CLEARS_80, True),
        "G4": _set_gate("G4", a, ("encounter",),
                        lambda rs: g.fight_length(rs, BOSSES, WINDOWS_MS, MIN_KILL_MS, FLOORS_MS)),
        "G5": _set_gate("G5", a, ("record", "encounter", "mech"), lambda rs: g.deaths(rs, BOSSES)),
        "G6": _set_gate("G6", a, ("encounter", "fight"), lambda rs: g.not_trivial(rs, TOUGH, TOUGH_NEED)),
        "G7": _set_gate("G7", a, ("encounter", "fight", "mech", "agony"), _mechanics, True),
        "G8": _wipe_restart(stimuli), "G9": _quick_kill(stimuli), "G10": _xp(stimuli), "G11": _elevator(stimuli),
        "G12": _set_gate("G12", a, ("encounter", "fight", "mech"), _reach, True),
        "C1": _set_gate("C1", a, ("mech",), _door1, True),
        "C2": _set_gate("C2", a, ("encounter", "mech"), _ulthok, True),
        "C3": _set_gate("C3", a, ("encounter", "mech"), _door4(stimuli), True),
        "C4": _set_gate("C4", a, ("encounter", "fight", "neptulon"), _neptulon, True),
        "C5": _set_gate("C5", a, ("encounter", "mech"), _charm, True),
        "C6": _flat(a), "C7": _reach_seen(a),
    }
    return [gates[n] for n in ORDER]
