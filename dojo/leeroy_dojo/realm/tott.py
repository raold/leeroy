"""The Throne of the Tides gate's judge: the pre-registered bars (tot-creatures-plan.md "Gates": G1-G12, C1-C7; G2, C1,
C3 and G9 as re-registered 2026-12-21) over two sets of dungeon-clear test runs (ten at level 82, five at 80), the
stimulus runs and the boot log. Shared parts and field types: gates.py.

Inputs per run: its dc_testruns.jsonl record and the Server.log lines written while it ran: mod-leeroy's
`tott_encounter` and the dojo observer's lines. A boss is nazjar, ulthok, ghursha or ozumat (Ozumat's engage is
Neptulon's gossip).

    tott_encounter boss=<boss> event=engage|wipe|done ms=<count> alive=<count> deaths=<count>
        one engage per pull, one wipe per lost pull, at most one done per boss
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
            fissure_streak_s_max  kill pull: most seconds in a row one player took Dark Fissure damage
            erunak_release_pct    kill pull: Erunak's health % on the first second after his hold (76616) ended; 0 never
            erunak_friendly       at Ghur'sha's done, Erunak friendly
            absorb_heal_pct       kill pull: Absorb Magic's heals (76308) in % of Ghur'sha's maximum health
            enslave_ms_max        the longest Enslave (76207) on a player
            agony_interrupts      kill pull: Unrelenting Agony (76339) interrupted
            neptulon_alive, sappers_killed, surge_all   Neptulon alive and Tidal Surge (76155) on every living member at
                                  the last second before Ozumat's done (his Complete clears the surge and despawns
                                  Neptulon as it sets done), and Faceless Sappers killed in the kill pull
            p3_ms                 kill pull: Ozumat attackable until done
            p3_dealers, p3_dealers_hit   the damage dealers alive at phase 3's last second, and those of them who
                                  damaged Ozumat in the kill pull
            ozumat_reach          his combat reach seen in phase 3
            door1_samples, door1_shut   samples of door 1 (204338) from the first event progress to Ulthok's engage and
                                  after his done, and those that found it shut
            defense_used          the defense system (203199) used
            ulthok_summoned, ulthok_after_defense_ms, stalls_before_ulthok   Ulthok summoned after its use, how long
                                  after, and dc stalls between them
            sentry4_dead          the fourth Tainted Sentry (40925) died
            door4_opened, door4_after_ms   door 4 (204341) opened, and how long after the fourth sentry's death
            corruptions_read      both corruption readings taken: the run lasted 120 s past door 4's opening
            corruptions_65s, corruptions_120s, corruptions_new   Unstable Corruptions alive 65 s and 120 s after door 4
                                  opened, and corruption lives begun after it (alive, and not at the second before)
            charm_after_ms_max    the longest a player stayed charmed after Ghur'sha's death, a wipe or an evade
    dojo_tott_flat spell=<count> amount=<int>
        each flat amount seen applied
    dojo_tott_stim name=wipe gossip_back_ms=<count> phase2=<flag>            S1
    dojo_tott_stim name=restart ulthok_summoned=<flag> engaged=<flag>        S2
    dojo_tott_stim name=quickkill boss=<boss> auras_left=<count>             S3 (QUICK_KILL_AURAS, one second after)
    dojo_tott_stim name=sentries door4_open=<flag> corruptions=<count>       S4
    dojo_tott_stim name=xp level=81 gained=<count> needed=<count1>           S5, from the runs' spans
    dojo_tott_stim name=elevator members=<count1> reached=<count> slowest_ms=<count>   S6

The record needs `bossesKilled` and `durationS` (non-negative integers) and `deaths` (a list, or a count). A clear is
the instance's own four boss states DONE (the mech line's done_mask), never dc's `bossesKilled`, which counts objectives
(#682 review r1 I2). An "every kill" bar reads the runs that killed its boss; an "n of 10" bar counts all ten runs,
a run without the kill counting against it, as BRC's do. C1, C2 and C3 are registered for every run: a run with no
door 1 sample, lost before the defense system was used or before the fourth sentry died, or closed before the
corruptions' 120 s reading after door 4 opened, has no reading, and makes the bar no data, never a pass (PM,
2026-12-21). Verdicts carry ids and counts only."""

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
FLAT_SPELLS = (76155,)
QUICK_KILL_AURAS = (80564, 75992, 76026, 76094, 76207, 76213, 76230, 76155, 83561, 83608)
NEPTULON_FLOOR_PCT = 30
P3_LIMIT_MS = 90000
O2_AT = 3
ORDER = tuple(f"G{i}" for i in range(1, 13)) + tuple(f"C{i}" for i in range(1, 8))

ENCOUNTER = {"boss": "boss", "event": ("engage", "wipe", "done"), "ms": "count", "alive": "count", "deaths": "count"}
FIGHT = {"boss": "boss", "pull": "count1", "result": ("kill", "wipe"), "ms": "count", "tank_loss_pct_s": "rate"}
NEPTULON = {"pull": "count1", "result": ("kill", "wipe"), "min_pct": "count"}
MECH_FIELDS = (
    ("done_mask", "count"), ("nazjar_shields", "count"), ("geyser_hits", "count"), ("shock_interrupts", "count"),
    ("fissure_streak_s_max", "count"), ("erunak_release_pct", "count"), ("erunak_friendly", "flag"),
    ("absorb_heal_pct", "rate"), ("enslave_ms_max", "count"), ("agony_interrupts", "count"),
    ("neptulon_alive", "flag"), ("sappers_killed", "count"), ("surge_all", "flag"), ("p3_ms", "count"),
    ("p3_dealers", "count"), ("p3_dealers_hit", "count"), ("ozumat_reach", "rate"), ("door1_samples", "count"),
    ("door1_shut", "count"), ("defense_used", "flag"), ("ulthok_summoned", "flag"),
    ("ulthok_after_defense_ms", "count"), ("stalls_before_ulthok", "count"), ("sentry4_dead", "flag"),
    ("door4_opened", "flag"), ("door4_after_ms", "count"), ("corruptions_read", "flag"), ("corruptions_65s", "count"),
    ("corruptions_120s", "count"), ("corruptions_new", "count"), ("charm_after_ms_max", "count"))
MECH = dict(MECH_FIELDS)
FLAT = {"spell": "count", "amount": "int"}
STIM_TAG = "dojo_tott_stim"
STIM = {"wipe": {"gossip_back_ms": "count", "phase2": "flag"},
        "restart": {"ulthok_summoned": "flag", "engaged": "flag"},
        "quickkill": {"boss": "boss", "auras_left": "count"},
        "sentries": {"door4_open": "flag", "corruptions": "count"},
        "xp": {"level": "count", "gained": "count", "needed": "count1"},
        "elevator": {"members": "count1", "reached": "count", "slowest_ms": "count"}}


def _rows(lines, tag: str, schema: dict) -> list[dict]:
    return g.rows(lines, tag, schema, BOSSES)


@dataclass
class _Parsed:
    run: Run
    bad: dict[str, str] = field(default_factory=dict)
    killed: int | None = None
    duration: int | None = None
    deaths: int | None = None
    done: dict[str, dict] = field(default_factory=dict)
    engaged: set[str] = field(default_factory=set)
    wiped: set[str] = field(default_factory=set)
    kills: dict[str, dict] = field(default_factory=dict)
    ozumat: set[tuple[int, str]] = field(default_factory=set)  # his fight lines' pulls and results
    neptulon: list[dict] = field(default_factory=list)
    mech: dict = field(default_factory=dict)
    flats: list[dict] = field(default_factory=list)

    @classmethod
    def of(cls, run: Run) -> "_Parsed":
        p = cls(run)
        for kind, step in (("record", p._record), ("encounter", p._encounter), ("fight", p._fight),
                           ("neptulon", p._neptulon), ("mech", p._mech), ("flat", p._flat)):
            if run.no_lines is not None and kind != "record":
                p.bad[kind] = run.no_lines
                continue
            try:
                step()
            except Malformed as e:
                p.bad[kind] = str(e)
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


def _set_gate(name: str, runs: list[_Parsed], kinds: tuple[str, ...], parts_of) -> Gate:
    return g.set_gate(name, runs, SET_82, kinds, parts_of)


def _m(p: _Parsed, key: str):
    return p.mech[key]


def _killed(runs: list[_Parsed], boss: str) -> list[_Parsed]:
    return [p for p in runs if boss in p.done]


def _mechanics(runs: list[_Parsed]):
    def did(boss, ok):
        return lambda p: boss in p.done and ok(p)

    return [
        g.every(_killed(runs, "nazjar"), lambda p: _m(p, "nazjar_shields") >= 2, "both shield phases in Naz'jar kills"),
        g.ratio(runs, did("nazjar", lambda p: _m(p, "geyser_hits") == 0), 8, "nobody hit by a Geyser eruption"),
        g.ratio(runs, did("nazjar", lambda p: _m(p, "shock_interrupts") >= 1), 8, "Shock Blast interrupted"),
        g.ratio(runs, did("ulthok", lambda p: _m(p, "fissure_streak_s_max") < 3), 8,
                "nobody in Dark Fissure 3 s in a row"),
        g.every(_killed(runs, "ghursha"),
                lambda p: 0 < _m(p, "erunak_release_pct") <= 50 and _m(p, "erunak_friendly") == 1,
                "Erunak let go at 50%, then friendly"),
        g.ratio(runs, did("ghursha", lambda p: _m(p, "absorb_heal_pct") < 5), 8, "Absorb Magic healed under 5%"),
        g.every(_killed(runs, "ghursha"), lambda p: _m(p, "enslave_ms_max") <= 20000, "every Enslave over in 20 s"),
        g.ratio(runs, did("ghursha", lambda p: _m(p, "agony_interrupts") >= 1), 8, "Unrelenting Agony interrupted"),
        g.every(_killed(runs, "ozumat"),
                lambda p: _m(p, "neptulon_alive") == 1 and _m(p, "sappers_killed") >= 3 and _m(p, "surge_all") == 1,
                "Neptulon alive, three sappers dead, Tidal Surge on everyone"),
    ]


def _reach(runs: list[_Parsed]):
    kills = _killed(runs, "ozumat")
    if not kills:
        return [(None, "no Ozumat kill")]

    def reached(p):
        return (_m(p, "p3_dealers") >= 1 and _m(p, "p3_dealers_hit") == _m(p, "p3_dealers")
                and _m(p, "p3_ms") <= P3_LIMIT_MS)
    misses = sum(1 for p in kills if not reached(p))
    detail = (f"{len(kills) - misses}/{len(kills)} Ozumat kills with every dealer on him in phase 3 within "
              f"{P3_LIMIT_MS // 1000} s")
    if misses >= O2_AT:
        detail += f"; {misses} misses: O1 out, build O2"
    return [(misses == 0, detail)]


def _unread(runs: list[_Parsed], *checks):
    """A bar registered for every run needs every run's reading: the first run without one makes it no data, never a
    pass. Each check is (missing(run), why)."""
    for i, p in enumerate(runs, 1):
        for missing, why in checks:
            if missing(p):
                return [(None, f"run {i}: {why}, no reading")]
    return None


def _never(key: str):
    return lambda p: _m(p, key) == 0


def _door1(runs: list[_Parsed]):
    return _unread(runs, (_never("door1_samples"), "no door 1 sample")) or [
        g.every(runs, lambda p: _m(p, "door1_shut") == 0, "door 1 open at every sample")]


def _ulthok(runs: list[_Parsed]):
    def ok(p):
        return (_m(p, "ulthok_summoned") == 1 and _m(p, "ulthok_after_defense_ms") <= 60000
                and _m(p, "stalls_before_ulthok") == 0)
    return _unread(runs, (_never("defense_used"), "the defense system never used")) or [
        g.every(runs, ok, "Ulthok summoned within 60 s of the defense system, no dc stall between")]


def _door4(stimuli: dict):
    def parts(runs: list[_Parsed]):
        def ok(p):
            return (_m(p, "door4_opened") == 1 and _m(p, "door4_after_ms") <= 2000 and _m(p, "corruptions_65s") == 0
                    and _m(p, "corruptions_120s") == 0 and _m(p, "corruptions_new") == 0)
        runs_part = _unread(
            runs, (_never("sentry4_dead"), "the fourth sentry never died"),
            (lambda p: _m(p, "door4_opened") == 1 and _m(p, "corruptions_read") == 0,
             "closed before the corruptions' 120 s reading")) or [
            g.every(runs, ok, "door 4 open on the fourth sentry, no corruption left or new")]
        return runs_part + [_sentries(stimuli)]
    return parts


def _sentries(stimuli: dict):
    rows, why = _stim(stimuli, "sentries")
    if rows is None:
        return None, why
    good = sum(1 for s in rows if s["door4_open"] == 1 and s["corruptions"] == 0)
    return good == len(rows), f"S4: door 4 open and no corruption after the restart in {good}/{len(rows)}"


def _neptulon(runs: list[_Parsed]):
    kills = [r["min_pct"] for p in runs for r in p.neptulon if r["result"] == "kill"]
    wipes = [r["min_pct"] for p in runs for r in p.neptulon if r["result"] == "wipe"]
    if not kills:
        return [(None, "no Ozumat kill")]
    return [(min(kills) >= NEPTULON_FLOOR_PCT,
             f"Neptulon's lowest in a kill {min(kills)}% (fails under {NEPTULON_FLOOR_PCT}: then R14), "
             f"kills {len(kills)}"),
            (True, f"lowest in a wipe {min(wipes)}%, wipes {len(wipes)}" if wipes else "no wipe")]


def _charm(runs: list[_Parsed]):
    return [g.every(runs, lambda p: _m(p, "charm_after_ms_max") <= 2000,
                    "nobody charmed 2 s after Ghur'sha's death, a wipe or an evade")]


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
        return Gate("G8", "no data", why)
    good = sum(1 for s in wipes if s["gossip_back_ms"] <= 60000 and s["phase2"] == 1)
    parts.append((good == len(wipes), f"S1: gossip back in 60 s and phase 2 again in {good}/{len(wipes)}"))
    restarts, why = _stim(stimuli, "restart")
    if restarts is None:
        return Gate("G8", "no data", why)
    good = sum(1 for s in restarts if s["ulthok_summoned"] == 1 and s["engaged"] == 1)
    parts.append((good == len(restarts), f"S2: Ulthok summoned and engaged in {good}/{len(restarts)}"))
    return g.gate("G8", parts)


def _quick_kill(stimuli: dict) -> Gate:
    rows, why = _stim(stimuli, "quickkill")
    if rows is None:
        return Gate("G9", "no data", why)
    missing = [b for b in BOSSES if b not in {s["boss"] for s in rows}]
    if missing:
        return Gate("G9", "no data", f"no quick kill of {', '.join(missing)}")
    left = {b: max(s["auras_left"] for s in rows if s["boss"] == b) for b in BOSSES}
    return Gate("G9", "fail" if any(left.values()) else "pass",
                f"{len(rows)} quick kills, most auras left: " + " ".join(f"{b}={n}" for b, n in left.items()))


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


def judge(set_82: list[Run], set_80: list[Run], stimuli: dict[str, list[str]], boot: Boot | None, ids: LoadIds,
          counts: dict[str, int] | None = None) -> list[Gate]:
    """Every gate, in ORDER. Set A (level 82) judges everything but G3; set B (level 80) judges G3 only. `counts` are
    the installed rows' sizes the dry run printed (G1)."""
    a = [_Parsed.of(r) for r in set_82]
    b = [_Parsed.of(r) for r in set_80]
    gates = {
        "G1": g.load(boot, ids, counts, MAP, LABEL),
        "G2": g.clears("G2", a, SET_82, CLEARS_82), "G3": g.clears("G3", b, SET_80, CLEARS_80),
        "G4": _set_gate("G4", a, ("encounter",),
                        lambda rs: g.fight_length(rs, BOSSES, WINDOWS_MS, MIN_KILL_MS, FLOORS_MS)),
        "G5": _set_gate("G5", a, ("record", "encounter", "mech"), lambda rs: g.deaths(rs, BOSSES)),
        "G6": _set_gate("G6", a, ("encounter", "fight"), lambda rs: g.not_trivial(rs, TOUGH, TOUGH_NEED)),
        "G7": _set_gate("G7", a, ("encounter", "mech"), _mechanics),
        "G8": _wipe_restart(stimuli), "G9": _quick_kill(stimuli), "G10": _xp(stimuli), "G11": _elevator(stimuli),
        "G12": _set_gate("G12", a, ("encounter", "mech"), _reach),
        "C1": _set_gate("C1", a, ("mech",), _door1),
        "C2": _set_gate("C2", a, ("encounter", "mech"), _ulthok),
        "C3": _set_gate("C3", a, ("encounter", "mech"), _door4(stimuli)),
        "C4": _set_gate("C4", a, ("encounter", "fight", "neptulon"), _neptulon),
        "C5": _set_gate("C5", a, ("mech",), _charm),
        "C6": _flat(a), "C7": _reach_seen(a),
    }
    return [gates[n] for n in ORDER]
