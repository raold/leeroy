"""The dungeon gates' shared judge: the `key=value` line contract, the runs and the boot log, and the bars every dungeon
words the same way (load, clears, fight length, deaths, not trivial, stimuli, XP). Each dungeon's module (brc, tott)
holds its own contracts, bars and verdict order and judges through these.

Field types:

    count   a non-negative decimal integer          flag    0 or 1
    count1  a count of at least 1                    int     a decimal integer, maybe negative
    rate    a non-negative decimal number (digits, optional fraction)
    ids     comma-separated counts, maybe empty      boss    one of the dungeon's boss names
    <kind>|na   that kind, or na, read as None: a field nothing wrote (TJS's kill fields in a run without the kill)

Fail closed: a set of the wrong size, a missing or malformed line or an empty population makes a gate "no data", never a
pass. Verdicts carry ids and counts only, never a log line's text or a raw value."""

from __future__ import annotations

import copy
import re
import statistics
from dataclasses import dataclass

FIELD = re.compile(r"(\w+)=(\S*)")
COUNT, INT = re.compile(r"\d+"), re.compile(r"-?\d+")
RATE, IDS = re.compile(r"\d+(?:\.\d+)?"), re.compile(r"(?:\d+(?:,\d+)*)?")
NUMBER = re.compile(r"\b\d+\b")
WORLD_READY = re.compile(r"WORLD: World Initialized In \d+ Minutes \d+ Seconds")
REGROUP_SCHEMA = 15  # the first dungeon-clear record that says whether the party regrouped (its patch 0028)


def map_line(map_id: int) -> re.Pattern:
    """A log line naming the map: "map 645", "map id: 645", "MapId 645"."""
    return re.compile(rf"\bmap(?:\W|_){{0,3}}(?:id(?:\W|_){{0,3}})?{map_id}\b", re.IGNORECASE)


class Malformed(ValueError):
    """A line or record that does not meet the contract. Its message names only contract fields."""


@dataclass
class Run:
    record: dict | None
    lines: list[str]
    manual: bool = False
    crashed: bool = False
    no_lines: str | None = None  # why the runner could not assemble its lines, ids and counts only
    dc_lines: tuple[str, ...] | None = None  # the run's DungeonClear.log span, for its hook lines (stonecore R11);
    #                                          None when the runner did not collect it
    bot_lines: tuple[str, ...] | None = None  # its Playerbots.log span, for vortex_pinnacle's watch report; likewise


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
    verdict: str  # pass, fail, no data, report; partial: every gate of a --seeds run (sets.py), never judged
    detail: str


def raw(lines, tag: str) -> list[dict[str, str]]:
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


def typed(fields: dict[str, str], schema: dict, tag: str, bosses: tuple[str, ...] = ()) -> dict:
    out = {}
    for name, kind in schema.items():
        if name not in fields:
            raise Malformed(f"{tag}: no {name}")
        v = fields[name]
        if isinstance(kind, str) and kind.endswith("|na"):
            if v == "na":
                out[name] = None
                continue
            kind = kind[:-3]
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
        elif kind == "boss" and v in bosses:
            out[name] = v
        elif isinstance(kind, tuple) and v in kind:
            out[name] = v
        else:
            raise Malformed(f"{tag}: bad {name}")
    return out


def rows(lines, tag: str, schema: dict, bosses: tuple[str, ...] = ()) -> list[dict]:
    return [typed(fields, schema, tag, bosses) for fields in raw(lines, tag)]


def whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def read_record(run: Run) -> tuple[int, int, int] | None:
    """The dc record's bossesKilled, durationS and deaths (a list, or a count); None for a crashed run without one,
    which is evidence of a failed run, not missing data."""
    rec = run.record
    if rec is None and run.crashed:
        return None
    if not isinstance(rec, dict):
        raise Malformed("record: missing")
    killed, duration, died = rec.get("bossesKilled"), rec.get("durationS"), rec.get("deaths")
    if not whole(killed) or not whole(duration):
        raise Malformed("record: bad bossesKilled or durationS")
    if isinstance(died, list):
        died = len(died)
    if not whole(died):
        raise Malformed("record: bad deaths")
    regroups(run)
    return killed, duration, died


def regroups(run: Run) -> list[tuple[int, int]]:
    """When the party gave up raising its dead in place and started again at the entrance, and at which boss's disc, as
    (second of the run, creature entry) in order. From REGROUP_SCHEMA on a record without the field is unknown, so
    malformed, never "none"; an older build could not regroup. A crashed run without a record has none to show."""
    rec = run.record
    if not isinstance(rec, dict):
        return []
    if "regroups" not in rec:
        if whole(rec.get("schema")) and rec["schema"] >= REGROUP_SCHEMA:
            raise Malformed("record: no regroups")
        return []
    found = rec["regroups"]
    if not isinstance(found, list) or not all(isinstance(r, dict) and whole(r.get("t")) and whole(r.get("entry"))
                                              for r in found):
        raise Malformed("record: bad regroups")
    return sorted((r["t"], r["entry"]) for r in found)


def late_kills(run: Run, done, entries: dict[str, int]) -> set[str]:
    """The bosses of `done` killed in the second of the run's first regroup or after it, by the record's own clock
    (`entries`: each boss's creature entry there). One whose kill the record doesn't time counts as late."""
    found = regroups(run)
    if not found:
        return set()
    at: dict[int, int] = {}
    for kill in run.record.get("bossTimeline") or []:
        if isinstance(kill, dict) and whole(kill.get("t")) and whole(kill.get("entry")):
            at[kill["entry"]] = max(kill["t"], at.get(kill["entry"], 0))
    return {boss for boss in done if at.get(entries[boss], found[0][0]) >= found[0][0]}


def clean_clear(run: Run, cleared: bool | None) -> bool | None:
    """A clear in a run whose party regrouped isn't a clean one; an unknown record leaves it open."""
    if not cleared:
        return cleared
    try:
        return not regroups(run)
    except Malformed:
        return None


def after_regroups(gates_of, sets: tuple[list, ...], entries: dict[str, int]) -> dict[str, Gate]:
    """The bars over the judge's parsed runs, `gates_of(*sets)`, read twice when any run regrouped: as they are, and
    without what came after a regroup. The worse verdict stands. So a late kill or clear never helps a bar and is never
    one of the needed ones, and a late line that breaks a bar still fails the set (PM 2026-12-24). An unknown record
    counts for no kill at all. What was left out is printed beside every bar it changes."""
    full = gates_of(*sets)
    counted, left_out = [], []
    for letter, runs in zip("ABCDEFGH", sets):
        read = [_counted(p, entries) for p in runs]
        counted.append([p for p, _ in read])
        left_out += [f"{letter}{i} ({what})" for i, (_, what) in enumerate(read, 1) if what]
    if not left_out:
        return full
    clean, note = gates_of(*counted), "not counted, after a regroup: " + ", ".join(left_out)
    return {name: _worse(gate, clean[name], note) for name, gate in full.items()}


def _counted(p, entries: dict[str, int]):
    """A parsed run as the bars may count it, and what that leaves out; the run itself and "" without a regroup."""
    try:
        if not regroups(p.run):
            return p, ""
        late, unknown = late_kills(p.run, p.done, entries), False
    except Malformed:
        late, unknown = set(p.done), True
    q = copy.copy(p)
    q.done = {boss: row for boss, row in p.done.items() if boss not in late}
    q.kills = {boss: row for boss, row in p.kills.items() if boss not in late}
    if not unknown:  # its record is malformed, so cleared() says None or False by itself
        q.cleared = lambda: False
    return q, "unknown" if unknown else " ".join(b for b in entries if b in late) or "no kill"


def _worse(full: Gate, clean: Gate, note: str) -> Gate:
    if full == clean:
        return full
    rank = {"fail": 0, "no data": 1, "pass": 2}
    if full.verdict not in rank or clean.verdict not in rank:
        return Gate(full.name, full.verdict, f"{full.detail}; {note}")
    if rank[full.verdict] < rank[clean.verdict]:
        return Gate(full.name, full.verdict, f"{full.detail}; a line after a regroup counts against the bar; {note}; "
                                             f"without them: {clean.verdict}")
    more = f"; with them: {full.verdict}" if full.verdict != clean.verdict else ""
    return Gate(clean.name, clean.verdict, f"{clean.detail}; {note}{more}")


def problem(runs: list, size: int, kinds: tuple[str, ...]) -> str | None:
    if len(runs) != size:
        return f"{len(runs)} runs; the bar needs {size}"
    for i, p in enumerate(runs, 1):
        for kind in kinds:
            if kind in p.bad:
                return f"run {i}: {p.bad[kind]}"
    return None


def ratio(runs: list, ok, need: int, label: str, unread: int = 0):
    """`need` of the runs, and `unread` more without a reading: a fail they could not rescue is known, anything else
    with one unread is no data."""
    good = sum(1 for p in runs if ok(p))
    detail = f"{label} {good}/{len(runs)} (needs {need})"
    if not unread:
        return good >= need, detail
    return (False if good + unread < need else None), f"{detail}, {unread} unread"


def every(population: list, ok, label: str, unread: int = 0):
    """Every run of the population, and `unread` more without a reading: one that fails is a known fail."""
    bad = sum(1 for p in population if not ok(p))
    more = f", {unread} unread" if unread else ""
    if not population:
        return None, f"{label}: no runs to judge{more}"
    detail = f"{label} {len(population) - bad}/{len(population)}{more}"
    return (bad == 0 if bad or not unread else None), detail


def gate(name: str, parts: list, fail_first: bool = False) -> Gate:
    """With fail_first, a part that fails makes the bar fail whatever another part could not read."""
    detail = "; ".join(d for _, d in parts)
    if fail_first and any(ok is False for ok, _ in parts):
        return Gate(name, "fail", detail)
    if any(ok is None for ok, _ in parts):
        return Gate(name, "no data", detail)
    return Gate(name, "pass" if all(ok for ok, _ in parts) else "fail", detail)


def set_gate(name: str, runs: list, size: int, kinds: tuple[str, ...], parts_of) -> Gate:
    why = problem(runs, size, kinds)
    if why:
        return Gate(name, "no data", why)
    return gate(name, parts_of(runs))


def load(boot: Boot | tuple[Boot, ...] | None, ids: LoadIds, counts: dict[str, int] | None, map_id: int,
         label: str) -> Gate:
    """G1: no error or warning line of the boot log names the map, an entry, guid or spell of the dungeon's installed
    rows, or one of its script names. `counts` are the sizes the dry run printed; ids of other sizes were read from the
    wrong rows, and no counts at all is no data. `boot` may be every boot of the sets (brc-dojo-gate 2c, G1 on every
    boot): an id named in any initialised boot fails, and otherwise any boot that never reached World Initialized is
    no data, so it never hides behind one that did."""
    sizes = {"entries": len(ids.entries), "guids": len(ids.guids), "spells": len(ids.spells)}
    if not counts or sizes != counts or not ids.scripts:
        return Gate("G1", "no data", f"{label} ids " + " ".join(f"{k}={v}/{(counts or {}).get(k, '?')}"
                                                              for k, v in sizes.items())
                    + f" scripts={len(ids.scripts)}")
    if boot is None or boot == ():
        return Gate("G1", "no data", "no boot log")
    if isinstance(boot, Boot):
        return _load_one(boot, ids, map_id, label)
    judged = [_load_one(b, ids, map_id, label) for b in boot]
    for verdict in ("fail", "no data"):
        bad = [i for i, gate in enumerate(judged, 1) if gate.verdict == verdict]
        if bad:
            return Gate("G1", verdict, "; ".join(f"boot {i} of {len(judged)}: {judged[i - 1].detail}" for i in bad))
    errors = sum(len(b.errors) for b in boot)
    return Gate("G1", "pass", f"{len(judged)} boots, {errors} error and warning lines, none names a {label} id")


def _load_one(boot: Boot, ids: LoadIds, map_id: int, label: str) -> Gate:
    if not any(WORLD_READY.search(line) for line in boot.lines):
        return Gate("G1", "no data", f"the boot log ({len(boot.lines)} lines) never reached World Initialized")
    on_map = map_line(map_id)
    numbered = ids.entries | ids.guids | ids.spells
    named: set[str] = set()
    hits = 0
    for line in boot.errors:
        line_ids = {str(n) for n in {int(x) for x in NUMBER.findall(line)} & numbered}
        if on_map.search(line):
            line_ids.add(f"map {map_id}")
        line_ids |= {f"script {i}" for i, s in enumerate(sorted(ids.scripts)) if s in line}
        if line_ids:
            hits += 1
            named |= line_ids
    if hits:
        return Gate("G1", "fail", f"{hits} boot lines name {label} ids: {', '.join(sorted(named))}")
    return Gate("G1", "pass", f"{len(boot.errors)} error and warning lines, none names a {label} id")


def clears(name: str, runs: list, size: int, need: int, fail_first: bool = False) -> Gate:
    """`need` of `size` runs cleared, each run's cleared() deciding; one it cannot judge is no data, with its reason.
    With fail_first, too few clears for the unjudged runs to rescue is a fail."""
    if len(runs) != size:
        return Gate(name, "no data", f"{len(runs)} runs; the bar needs {size}")
    states = [p.cleared() for p in runs]
    if None in states:
        i = states.index(None)
        why = f"run {i + 1}: {runs[i].clear_problem()}"
        if fail_first and states.count(True) + states.count(None) < need:
            return Gate(name, "fail", f"{states.count(True)}/{size} cleared (needs {need}), "
                                      f"{states.count(None)} unread; {why}")
        return Gate(name, "no data", why)
    cleared = sum(states)
    crashed = sum(1 for p in runs if p.run.crashed)
    manual = sum(1 for p in runs if p.run.manual)
    return Gate(name, "pass" if cleared >= need else "fail",
                f"{cleared}/{size} cleared (needs {need}); crashed {crashed}, manual {manual}")


def fight_length(runs: list, bosses: tuple[str, ...], windows_ms: dict[str, tuple[int, int]], min_kill_ms: int,
                 floors_ms: dict[str, int] | None = None):
    """Each boss's median kill (its done line's ms) inside its window, and no kill under the minimum or the boss's own
    floor."""
    parts = []
    for boss in bosses:
        kills = [p.done[boss]["ms"] for p in runs if boss in p.done]
        if not kills:
            parts.append((None, f"{boss}: no kills"))
            continue
        lo, hi = windows_ms[boss]
        floor = max(min_kill_ms, (floors_ms or {}).get(boss, 0))
        median, fastest = statistics.median(kills), min(kills)
        parts.append((lo <= median <= hi and fastest >= floor,
                      f"{boss} median {median / 1000:.3f} s ({lo // 1000}-{hi // 1000}), fastest "
                      f"{fastest / 1000:.3f} s, kills {len(kills)}"))
    return parts


def deaths(runs: list, bosses: tuple[str, ...]):
    cleared = [p.deaths for p in runs if p.cleared()]
    parts = [(statistics.median(cleared) <= 2, f"median deaths a clear {statistics.median(cleared):g} (max 2)")
             if cleared else (None, "deaths a clear: no cleared run")]
    for boss in bosses:
        kill_deaths = [p.done[boss]["deaths"] for p in runs if boss in p.done]
        parts.append((statistics.median(kill_deaths) <= 1,
                      f"{boss} kill-pull deaths median {statistics.median(kill_deaths):g} (max 1)")
                     if kill_deaths else (None, f"{boss}: no kills"))
        wipes = sum(1 for p in runs if boss in p.wiped)
        parts.append((wipes <= 2, f"{boss} wiped in {wipes}/{len(runs)} runs (max 2)"))
    return parts


def not_trivial(runs: list, bosses: tuple[str, ...], need: int):
    """At least `need` of the bosses with the tank's median loss at 2% of its maximum health a second or more."""
    medians = {}
    for boss in bosses:
        rates = [p.kills[boss]["tank_loss_pct_s"] for p in runs if boss in p.kills]
        if not rates:
            return [(None, f"{boss}: no kill lines")]
        medians[boss] = statistics.median(rates)
    hard = [b for b, m in medians.items() if m >= 2.0]
    return [(len(hard) >= need, f"{len(hard)} bosses at 2%/s or more (needs {need}): "
                                + " ".join(f"{b}={m:.2f}" for b, m in medians.items()))]


def stim(stimuli: dict, name: str, tag: str, schemas: dict, xp_level: int,
         bosses: tuple[str, ...] = ()) -> tuple[list[dict] | None, str]:
    """Every line given for one stimulus, typed; a line naming another stimulus (or none), or an xp line at any level
    but xp_level, is malformed."""
    try:
        out = []
        for fields in raw(stimuli.get(name, []), tag):
            if fields.get("name") != name:
                raise Malformed(f"stimulus {name}: a line of another stimulus")
            out.append(typed(fields, schemas[name], f"stimulus {name}", bosses))
            if name == "xp" and out[-1]["level"] != xp_level:
                raise Malformed(f"stimulus xp: level {out[-1]['level']}, not {xp_level}")
    except Malformed as e:
        return None, str(e)
    return (out, "") if out else (None, f"no {name} stimulus")


def xp(rows_or_none, why: str, gate_name: str) -> Gate:
    """The clear at the XP level gave 30-36% of that level's XP, in every xp line."""
    if rows_or_none is None:
        return Gate(gate_name, "no data", why)
    inside = [30 * s["needed"] <= 100 * s["gained"] <= 36 * s["needed"] for s in rows_or_none]
    shares = " ".join(f"{100 * s['gained'] / s['needed']:.3f}%" for s in rows_or_none)
    return Gate(gate_name, "pass" if all(inside) else "fail",
                f"{sum(inside)}/{len(rows_or_none)} inside 30-36%: {shares}")


def xp_lines(runs: list[Run], cap: int, tag: str, xp_level: int) -> tuple[list[str], str]:
    """The xp stimulus lines for a judge's stimuli["xp"], from the runs' spans (the observer writes one for each player
    who entered at xp_level, before the mech line), and why there are none. Below cap xp_level + 1 a clear at xp_level
    gains nothing to judge: no lines, so the XP gate is no data, never a fail. A line the contract refuses is kept, so
    the judge refuses it in turn."""
    if cap <= xp_level:
        return [], f"cap {cap}: S5 needs a cap of {xp_level + 1} or more"
    out = []
    for run in runs:
        for line in run.lines:
            try:
                fields = raw([line], tag)
            except Malformed:
                out.append(line)
                continue
            if fields and fields[0].get("name") == "xp":
                out.append(line)
    return out, ""


def summary(gates: list[Gate]) -> str:
    return "\n".join(f"{g.name} {g.verdict}: {g.detail}" for g in gates)


def judge(dungeon: str, *args) -> list[Gate]:
    """The dungeon's own judge (brc, tott, tjs, stonecore, vortex-pinnacle) over its arguments; an unknown dungeon is a
    KeyError."""
    from . import brc, stonecore, tjs, tott, vortex_pinnacle
    judges = {"brc": brc.judge, "tott": tott.judge, "tjs": tjs.judge, "stonecore": stonecore.judge,
              "vortex-pinnacle": vortex_pinnacle.judge}
    return judges[dungeon](*args)
