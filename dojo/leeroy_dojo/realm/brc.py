"""The Blackrock Caverns gate's judge: the pre-registered bars (G1-G10, C1-C9) over two sets of dungeon-clear test
runs (ten at level 82, five at 80), the stimulus runs and the boot log.

Inputs per run: its dc_testruns.jsonl record and the Server.log lines written while it ran. Those carry mod-leeroy's
`brc_encounter` and the dojo observer's lines. Every field is `key=value`; the types are:

    count   a non-negative decimal integer          flag    0 or 1
    int     a decimal integer, maybe negative       rate    a non-negative decimal number (digits, optional fraction)
    boss    romogg, corla, karsh, beauty, obsidius   ids     comma-separated counts, maybe empty

    brc_encounter boss=<boss> event=engage|wipe|done ms=<count> alive=<count> deaths=<count>
        one engage per pull, one wipe per lost pull, at most one done per boss
    dojo_brc_fight boss=<boss> pull=<count, >= 1> result=kill|wipe ms=<count> tank_loss_pct_s=<rate>
        one per boss pull; exactly one kill line for each boss with a done line, none for any other
    dojo_brc_mech instance=<count> <every MECH_COUNTERS field>
        exactly once per run; FLAGS are flags, the rest counts (the *_s_max fields in whole seconds); a run with
        beam_left = 0 never tested Corla's beams, so C4 reads no data
    dojo_brc_pool instance=<count> pool=<count> spawned=<count> limit=<count, >= 1> entries=<ids, one per spawned>
        at least one per run, one per pool, at instance creation; every run reports the same pools
        instance (pool and mech lines only) names the map 645 instance. A run's span is its first pool line through its
        mech line, both naming one instance; the runner pairs it with the dc record of that instanceId. The judge does
        not read the field.
    dojo_brc_flat spell=<count> amount=<int>
        each flat amount seen applied
    dojo_brc_stim name=wipe|restart obsidius_attackable=<flag> engaged=<flag>
    dojo_brc_stim name=quickkill boss=<boss> auras_left=<count>
    dojo_brc_stim name=puppy beauty_out=<flag> pulls=<count>
    dojo_brc_stim name=xp level=81 gained=<count> needed=<count, >= 1>
        every stimulus line names its own stimulus

The record needs `bossesKilled` and `durationS` (non-negative integers) and `deaths` (a list, or a non-negative
integer). A crashed run without a record is evidence of a failed run, not missing data. A run the runner could not
assemble (`Run.no_lines`, see brc_runs) has no lines to read: every gate that reads lines is no data with that reason,
while its record still counts.

Fail closed: a set of the wrong size, a run missing or duplicating a line it must carry, a malformed field or an
empty population makes its gates "no data", never a pass. Every stimulus line is judged. Verdicts carry ids and counts
only, never a log line's text or a raw value."""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

BOSSES = ("romogg", "corla", "karsh", "beauty", "obsidius")
WINDOWS_MS = {"romogg": (40000, 100000), "corla": (40000, 100000), "karsh": (45000, 120000),
              "beauty": (40000, 100000), "obsidius": (40000, 100000)}
MIN_KILL_MS = 30000
CLEAR_LIMIT_S = 2700
SET_82, SET_80 = 10, 5
CLEARS_82, CLEARS_80 = 9, 3
XP_LEVEL = 81
LOAD_COUNTS = {"entries": 33, "guids": 211, "spells": 103}
FLAT_SPELLS = (76478, 76512, 77568, 76561)
FLAGS = ("chain_up", "chain_first", "raz_area2")
MECH_COUNTERS = ("chain_up", "chain_first", "skull_casts", "skull_hits", "zealots_evolved", "mind_controlled",
                 "karsh_armour", "karsh_stacks_max", "obsidius_69", "obsidius_34", "dark_command_interrupts",
                 "raz_area2", "raz_stall_near", "wardens_dead_at_engage", "beam_left", "beam_return_s_max",
                 "zealot_unbeamed_s_max", "flicker_max_10s", "beam_on_player", "tank_released")
ORDER = ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10",
         "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9")

ENCOUNTER = {"boss": "boss", "event": ("engage", "wipe", "done"), "ms": "count", "alive": "count", "deaths": "count"}
FIGHT = {"boss": "boss", "pull": "count1", "result": ("kill", "wipe"), "ms": "count", "tank_loss_pct_s": "rate"}
MECH = {name: "flag" if name in FLAGS else "count" for name in MECH_COUNTERS}
POOL = {"pool": "count", "spawned": "count", "limit": "count", "entries": "ids"}
FLAT = {"spell": "count", "amount": "int"}
STIM = {"wipe": {"obsidius_attackable": "flag", "engaged": "flag"},
        "restart": {"obsidius_attackable": "flag", "engaged": "flag"},
        "quickkill": {"boss": "boss", "auras_left": "count"},
        "puppy": {"beauty_out": "flag", "pulls": "count"},
        "xp": {"level": "count", "gained": "count", "needed": "count1"}}

FIELD = re.compile(r"(\w+)=(\S*)")
COUNT, INT = re.compile(r"\d+"), re.compile(r"-?\d+")
RATE, IDS = re.compile(r"\d+(?:\.\d+)?"), re.compile(r"(?:\d+(?:,\d+)*)?")
NUMBER = re.compile(r"\b\d+\b")
WORLD_READY = re.compile(r"WORLD: World Initialized In \d+ Minutes \d+ Seconds")
MAP_LINE = re.compile(r"\bmap(?:\W|_){0,3}(?:id(?:\W|_){0,3})?645\b", re.IGNORECASE)


class Malformed(ValueError):
    """A line or record that does not meet the contract. Its message names only contract fields."""


@dataclass
class Run:
    record: dict | None
    lines: list[str]
    manual: bool = False
    crashed: bool = False
    no_lines: str | None = None  # why the runner could not assemble its lines (brc_runs), ids and counts only


@dataclass(frozen=True)
class LoadIds:
    entries: frozenset[int]
    guids: frozenset[int]
    spells: frozenset[int]
    scripts: frozenset[str]


@dataclass(frozen=True)
class Boot:
    lines: tuple[str, ...]   # the boot log from the world's start to the first run
    errors: tuple[str, ...]  # its error and warning lines


@dataclass
class Gate:
    name: str
    verdict: str  # pass, fail, no data, report
    detail: str


def _raw(lines, tag: str) -> list[dict[str, str]]:
    """The key=value fields after `tag`, one dict per line that carries it; a key twice on a line is malformed."""
    marker = re.compile(rf"(?:^|\s){re.escape(tag)}(?:\s|$)")
    out = []
    for line in lines:
        m = marker.search(line)
        if not m:
            continue
        pairs = FIELD.findall(line[m.end():])
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise Malformed(f"{tag}: a field twice")
        out.append(fields)
    return out


def _typed(raw: dict[str, str], schema: dict, tag: str) -> dict:
    out = {}
    for name, kind in schema.items():
        if name not in raw:
            raise Malformed(f"{tag}: no {name}")
        v = raw[name]
        if kind in ("count", "count1") and COUNT.fullmatch(v) and (kind == "count" or int(v) >= 1):
            out[name] = int(v)
        elif kind == "int" and INT.fullmatch(v):
            out[name] = int(v)
        elif kind == "flag" and v in ("0", "1"):
            out[name] = int(v)
        elif kind == "rate" and RATE.fullmatch(v):
            out[name] = float(v)
        elif kind == "ids" and IDS.fullmatch(v):
            out[name] = tuple(int(x) for x in v.split(",")) if v else ()
        elif kind == "boss" and v in BOSSES:
            out[name] = v
        elif isinstance(kind, tuple) and v in kind:
            out[name] = v
        else:
            raise Malformed(f"{tag}: bad {name}")
    return out


def _rows(lines, tag: str, schema: dict) -> list[dict]:
    return [_typed(raw, schema, tag) for raw in _raw(lines, tag)]


def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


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
    mech: dict = field(default_factory=dict)
    pools: dict[int, dict] = field(default_factory=dict)
    flats: list[dict] = field(default_factory=list)

    @classmethod
    def of(cls, run: Run) -> "_Parsed":
        p = cls(run)
        for kind, step in (("record", p._record), ("encounter", p._encounter), ("fight", p._fight),
                           ("mech", p._mech), ("pool", p._pool), ("flat", p._flat)):
            if run.no_lines is not None and kind != "record":
                p.bad[kind] = run.no_lines
                continue
            try:
                step()
            except Malformed as e:
                p.bad[kind] = str(e)
        return p

    def _record(self):
        rec = self.run.record
        if rec is None and self.run.crashed:
            return
        if not isinstance(rec, dict):
            raise Malformed("record: missing")
        killed, duration, deaths = rec.get("bossesKilled"), rec.get("durationS"), rec.get("deaths")
        if not _whole(killed) or not _whole(duration):
            raise Malformed("record: bad bossesKilled or durationS")
        if isinstance(deaths, list):
            deaths = len(deaths)
        if not _whole(deaths):
            raise Malformed("record: bad deaths")
        self.killed, self.duration, self.deaths = killed, duration, deaths

    def _encounter(self):
        rows = _rows(self.run.lines, "brc_encounter", ENCOUNTER)
        if not rows:
            raise Malformed("brc_encounter: missing")
        for r in rows:
            boss, event = r["boss"], r["event"]
            if event == "done":
                if boss in self.done:
                    raise Malformed("brc_encounter: done twice")
                self.done[boss] = r
            (self.engaged if event == "engage" else self.wiped if event == "wipe" else set()).add(boss)

    def _fight(self):
        if "encounter" in self.bad:
            raise Malformed("dojo_brc_fight: brc_encounter unusable")
        seen = set()
        for r in _rows(self.run.lines, "dojo_brc_fight", FIGHT):
            key = (r["boss"], r["pull"])
            if key in seen or (r["result"] == "kill" and r["boss"] in self.kills):
                raise Malformed("dojo_brc_fight: twice")
            seen.add(key)
            if r["result"] == "kill":
                self.kills[r["boss"]] = r
        if set(self.kills) != set(self.done):
            raise Malformed("dojo_brc_fight: kill lines do not match the done lines")

    def _mech(self):
        rows = _rows(self.run.lines, "dojo_brc_mech", MECH)
        if len(rows) != 1:
            raise Malformed("dojo_brc_mech: missing" if not rows else "dojo_brc_mech: twice")
        self.mech = rows[0]

    def _pool(self):
        rows = _rows(self.run.lines, "dojo_brc_pool", POOL)
        if not rows:
            raise Malformed("dojo_brc_pool: missing")
        for r in rows:
            if r["pool"] in self.pools:
                raise Malformed("dojo_brc_pool: twice")
            if r["limit"] == 0 or len(r["entries"]) != r["spawned"]:
                raise Malformed("dojo_brc_pool: entries do not match spawned, or no limit")
            self.pools[r["pool"]] = r

    def _flat(self):
        self.flats = _rows(self.run.lines, "dojo_brc_flat", FLAT)

    def cleared(self) -> bool | None:
        """True or False for a judged run, None when its record is unusable."""
        if self.run.crashed or self.run.manual:
            return False
        if "record" in self.bad:
            return None
        return self.killed == 5 and self.duration <= CLEAR_LIMIT_S


def _problem(runs: list[_Parsed], size: int, kinds: tuple[str, ...]) -> str | None:
    if len(runs) != size:
        return f"{len(runs)} runs; the bar needs {size}"
    for i, p in enumerate(runs, 1):
        for kind in kinds:
            if kind in p.bad:
                return f"run {i}: {p.bad[kind]}"
    return None


def _ratio(runs: list[_Parsed], ok, need: int, label: str):
    good = sum(1 for p in runs if ok(p))
    return good >= need, f"{label} {good}/{len(runs)} (needs {need})"


def _every(population: list[_Parsed], ok, label: str):
    if not population:
        return None, f"{label}: no runs to judge"
    bad = sum(1 for p in population if not ok(p))
    return bad == 0, f"{label} {len(population) - bad}/{len(population)}"


def _gate(name: str, parts: list) -> Gate:
    detail = "; ".join(d for _, d in parts)
    if any(ok is None for ok, _ in parts):
        return Gate(name, "no data", detail)
    return Gate(name, "pass" if all(ok for ok, _ in parts) else "fail", detail)


def _set_gate(name: str, runs: list[_Parsed], kinds: tuple[str, ...], parts_of) -> Gate:
    problem = _problem(runs, SET_82, kinds)
    if problem:
        return Gate(name, "no data", problem)
    return _gate(name, parts_of(runs))


def _load(boot, ids: LoadIds) -> Gate:
    sizes = {"entries": len(ids.entries), "guids": len(ids.guids), "spells": len(ids.spells)}
    if sizes != LOAD_COUNTS or not ids.scripts:
        return Gate("G1", "no data", "Blackrock Caverns ids " + " ".join(f"{k}={v}/{LOAD_COUNTS[k]}"
                                                                       for k, v in sizes.items())
                    + f" scripts={len(ids.scripts)}")
    if boot is None:
        return Gate("G1", "no data", "no boot log")
    if not any(WORLD_READY.search(line) for line in boot.lines):
        return Gate("G1", "no data", f"the boot log ({len(boot.lines)} lines) never reached World Initialized")
    numbered = ids.entries | ids.guids | ids.spells
    named: set[str] = set()
    hits = 0
    for line in boot.errors:
        line_ids = {str(n) for n in {int(x) for x in NUMBER.findall(line)} & numbered}
        if MAP_LINE.search(line):
            line_ids.add("map 645")
        line_ids |= {f"script {i}" for i, s in enumerate(sorted(ids.scripts)) if s in line}
        if line_ids:
            hits += 1
            named |= line_ids
    if hits:
        return Gate("G1", "fail", f"{hits} boot lines name Blackrock Caverns ids: {', '.join(sorted(named))}")
    return Gate("G1", "pass", f"{len(boot.errors)} error and warning lines, none names a Blackrock Caverns id")


def _clears(name: str, runs: list[_Parsed], size: int, need: int) -> Gate:
    if len(runs) != size:
        return Gate(name, "no data", f"{len(runs)} runs; the bar needs {size}")
    states = [p.cleared() for p in runs]
    if None in states:
        return Gate(name, "no data", f"run {states.index(None) + 1}: {runs[states.index(None)].bad['record']}")
    cleared = sum(states)
    crashed = sum(1 for p in runs if p.run.crashed)
    manual = sum(1 for p in runs if p.run.manual)
    return Gate(name, "pass" if cleared >= need else "fail",
                f"{cleared}/{size} cleared (needs {need}); crashed {crashed}, manual {manual}")


def _fight_length(runs: list[_Parsed]):
    parts = []
    for boss in BOSSES:
        kills = [p.done[boss]["ms"] for p in runs if boss in p.done]
        if not kills:
            parts.append((None, f"{boss}: no kills"))
            continue
        lo, hi = WINDOWS_MS[boss]
        median, fastest = statistics.median(kills), min(kills)
        parts.append((lo <= median <= hi and fastest >= MIN_KILL_MS,
                      f"{boss} median {median / 1000:.3f} s ({lo // 1000}-{hi // 1000}), fastest "
                      f"{fastest / 1000:.3f} s, kills {len(kills)}"))
    return parts


def _deaths(runs: list[_Parsed]):
    cleared = [p.deaths for p in runs if p.cleared()]
    parts = [(statistics.median(cleared) <= 2, f"median deaths a clear {statistics.median(cleared):g} (max 2)")
             if cleared else (None, "deaths a clear: no cleared run")]
    for boss in BOSSES:
        kill_deaths = [p.done[boss]["deaths"] for p in runs if boss in p.done]
        parts.append((statistics.median(kill_deaths) <= 1,
                      f"{boss} kill-pull deaths median {statistics.median(kill_deaths):g} (max 1)")
                     if kill_deaths else (None, f"{boss}: no kills"))
        wipes = sum(1 for p in runs if boss in p.wiped)
        parts.append((wipes <= 2, f"{boss} wiped in {wipes}/{len(runs)} runs (max 2)"))
    return parts


def _not_trivial(runs: list[_Parsed]):
    medians = {}
    for boss in BOSSES:
        rates = [p.kills[boss]["tank_loss_pct_s"] for p in runs if boss in p.kills]
        if not rates:
            return [(None, f"{boss}: no kill lines")]
        medians[boss] = statistics.median(rates)
    hard = [b for b, m in medians.items() if m >= 2.0]
    return [(len(hard) >= 3, f"{len(hard)} bosses at 2%/s or more (needs 3): "
                             + " ".join(f"{b}={m:.2f}" for b, m in medians.items()))]


def _mechanics(runs: list[_Parsed]):
    def kills(boss):
        return [p for p in runs if boss in p.done]

    m = lambda p, k: p.mech[k]  # noqa: E731
    return [
        _every([p for p in kills("romogg") if m(p, "chain_up") == 1], lambda p: m(p, "chain_first") == 1,
               "chains killed first in Rom'ogg kills with a chain up"),
        _ratio(runs, lambda p: "romogg" in p.done and m(p, "skull_casts") >= 1 and m(p, "skull_hits") == 0, 8,
               "Skullcracker cast, nobody hit"),
        _ratio(runs, lambda p: "corla" in p.done and m(p, "zealots_evolved") == 0, 8, "no zealot evolved"),
        _ratio(runs, lambda p: "corla" in p.done and m(p, "mind_controlled") == 0, 9, "nobody mind-controlled"),
        _every(kills("karsh"), lambda p: m(p, "karsh_armour") >= 1, "Karsh's armour broken"),
        _every(kills("obsidius"), lambda p: m(p, "obsidius_69") >= 1 and m(p, "obsidius_34") >= 1,
               "both Obsidius transformations"),
        _ratio(runs, lambda p: "corla" in p.done and m(p, "dark_command_interrupts") >= 1, 8,
               "Dark Command interrupted"),
    ]


def _stim(stimuli: dict, name: str) -> tuple[list[dict] | None, str]:
    """Every line given for one stimulus, typed; a line naming another stimulus (or none), or an xp line at any level
    but XP_LEVEL, is malformed."""
    try:
        rows = []
        for raw in _raw(stimuli.get(name, []), "dojo_brc_stim"):
            if raw.get("name") != name:
                raise Malformed(f"stimulus {name}: a line of another stimulus")
            rows.append(_typed(raw, STIM[name], f"stimulus {name}"))
            if name == "xp" and rows[-1]["level"] != XP_LEVEL:
                raise Malformed(f"stimulus xp: level {rows[-1]['level']}, not {XP_LEVEL}")
    except Malformed as e:
        return None, str(e)
    return (rows, "") if rows else (None, f"no {name} stimulus")


def _wipe_restart(stimuli: dict) -> Gate:
    parts = []
    for name in ("wipe", "restart"):
        rows, why = _stim(stimuli, name)
        if rows is None:
            return Gate("G8", "no data", why)
        good = sum(1 for s in rows if s["obsidius_attackable"] == 1 and s["engaged"] == 1)
        parts.append((good == len(rows), f"{name}: attackable and engaged in {good}/{len(rows)}"))
    return _gate("G8", parts)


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
    rows, why = _stim(stimuli, "xp")
    if rows is None:
        return Gate("G10", "no data", why)
    inside = [30 * s["needed"] <= 100 * s["gained"] <= 36 * s["needed"] for s in rows]
    shares = " ".join(f"{100 * s['gained'] / s['needed']:.3f}%" for s in rows)
    return Gate("G10", "pass" if all(inside) else "fail", f"{sum(inside)}/{len(rows)} inside 30-36%: {shares}")


def _puppy(stimuli: dict) -> Gate:
    rows, why = _stim(stimuli, "puppy")
    if rows is None:
        return Gate("C8", "no data", why)
    good = sum(1 for s in rows if s["beauty_out"] == 1 and s["pulls"] == 2)
    return Gate("C8", "pass" if good == len(rows) else "fail", f"Beauty out after both pulls in {good}/{len(rows)}")


def stimulus_gates(stimuli: dict[str, list[str]]) -> list[Gate]:
    """G8, G9, G10 and C8 from the stimuli's lines alone, as judge() has them: the stimulus runner's verdicts."""
    return [_wipe_restart(stimuli), _quick_kill(stimuli), _xp(stimuli), _puppy(stimuli)]


def xp_lines(runs: list[Run], cap: int) -> tuple[list[str], str]:
    """S5's xp lines for judge()'s stimuli["xp"], from the runs' spans (the observer writes one for each player who
    entered at XP_LEVEL, before the mech line), and why there are none. Below cap XP_LEVEL + 1 a clear at XP_LEVEL gains
    nothing to judge: no lines, so G10 is no data, never a fail. A line the contract refuses is kept, so the judge
    refuses it in turn."""
    if cap <= XP_LEVEL:
        return [], f"cap {cap}: S5 needs a cap of {XP_LEVEL + 1} or more"
    out = []
    for run in runs:
        for line in run.lines:
            try:
                raw = _raw([line], "dojo_brc_stim")
            except Malformed:
                out.append(line)
                continue
            if raw and raw[0].get("name") == "xp":
                out.append(line)
    return out, ""


def _checklist(runs: list[_Parsed]) -> dict[str, Gate]:
    m = lambda p, k: p.mech[k]  # noqa: E731
    gates = {}
    gates["C1"] = _set_gate("C1", runs, ("record", "mech"), lambda rs: [
        _every([p for p in rs if p.cleared()], lambda p: m(p, "raz_area2") == 1, "Raz in area 2 before Obsidius"),
        _every([p for p in rs if p.cleared()], lambda p: m(p, "raz_stall_near") == 0, "no stall beside Raz")])
    gates["C2"] = _set_gate("C2", runs, ("encounter", "mech"), lambda rs: [
        _ratio(rs, lambda p: "karsh" in p.done and m(p, "karsh_stacks_max") >= 5, 8, "5 stacks of 75846"),
        (True, f"tank released for no free spot {sum(m(p, 'tank_released') for p in rs)} times")])

    def wardens(rs):
        without = [i for i, p in enumerate(rs, 1) if "obsidius" not in p.engaged]
        if without:
            return [(None, f"run {without[0]}: no Obsidius engage")]
        return [_every(rs, lambda p: m(p, "wardens_dead_at_engage") >= 7, "seven wardens dead before Obsidius")]
    gates["C3"] = _set_gate("C3", runs, ("encounter", "mech"), wardens)

    def beams(rs):
        unbeamed = [i for i, p in enumerate(rs, 1) if m(p, "beam_left") == 0]
        if unbeamed:
            return [(None, f"run {unbeamed[0]}: nobody left a beam at 70 stacks")]
        slow = sum(1 for p in rs if m(p, "zealot_unbeamed_s_max") > 15)
        return [_every(rs, lambda p: m(p, "beam_return_s_max") <= 20, "back at the post within 20 s"),
                (slow <= 2, f"a zealot unbeamed over 15 s in {slow}/{len(rs)} runs (max 2)")]
    gates["C4"] = _set_gate("C4", runs, ("mech",), beams)
    gates["C5"] = _set_gate("C5", runs, ("mech",), lambda rs: [
        _every(rs, lambda p: m(p, "flicker_max_10s") <= 3, "at most 3 Go/Stuck changes in 10 s")])

    problem = _problem(runs, SET_82, ("flat",))
    if problem:
        gates["C6"] = Gate("C6", "no data", problem)
    else:
        seen: dict[int, set[int]] = {s: set() for s in FLAT_SPELLS}
        for p in runs:
            for f in p.flats:
                if f["spell"] in seen:
                    seen[f["spell"]].add(f["amount"])
        gates["C6"] = Gate("C6", "report", " ".join(
            f"{s}=" + (",".join(str(a) for a in sorted(v)) if v else "none") for s, v in seen.items()))

    def pools(rs):
        if len({frozenset(p.pools) for p in rs}) != 1:
            return [(None, "runs report different pools")]
        short = sum(1 for p in rs if any(x["spawned"] != x["limit"] for x in p.pools.values()))
        rolls: dict[int, list] = {}
        for p in rs:
            for pool, x in p.pools.items():
                rolls.setdefault(pool, []).append(x["entries"])
        repeats = sum(len(v) - len(set(v)) for v in rolls.values())
        return [(short == 0, f"{len(rs) - short}/{len(rs)} runs spawn every pool's limit; {len(rolls)} pools, "
                             f"repeats across runs {repeats}")]
    gates["C7"] = _set_gate("C7", runs, ("pool",), pools)
    gates["C9"] = _set_gate("C9", runs, ("encounter", "mech"), lambda rs: [
        _every([p for p in rs if "corla" in p.done], lambda p: m(p, "beam_on_player") >= 1,
               "the beam on a player in it")])
    return gates


def judge(set_82: list[Run], set_80: list[Run], stimuli: dict[str, list[str]], boot: Boot | None,
          ids: LoadIds) -> list[Gate]:
    """Every gate, in ORDER. Set A (level 82) judges everything but G3; set B (level 80) judges G3 only. `boot` is the
    boot log from the world's start to the first run and its error and warning lines (None when there is no boot
    log); a log that never reached World Initialized is no data."""
    a = [_Parsed.of(r) for r in set_82]
    b = [_Parsed.of(r) for r in set_80]
    gates = {"G1": _load(boot, ids), "G2": _clears("G2", a, SET_82, CLEARS_82),
             "G3": _clears("G3", b, SET_80, CLEARS_80),
             "G4": _set_gate("G4", a, ("encounter",), _fight_length),
             "G5": _set_gate("G5", a, ("record", "encounter"), _deaths),
             "G6": _set_gate("G6", a, ("encounter", "fight"), _not_trivial),
             "G7": _set_gate("G7", a, ("encounter", "mech"), _mechanics),
             "G8": _wipe_restart(stimuli), "G9": _quick_kill(stimuli), "G10": _xp(stimuli), "C8": _puppy(stimuli)}
    gates.update(_checklist(a))
    return [gates[n] for n in ORDER]


def summary(gates: list[Gate]) -> str:
    return "\n".join(f"{g.name} {g.verdict}: {g.detail}" for g in gates)
