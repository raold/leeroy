"""The Blackrock Caverns gate's judge: the pre-registered bars (G1-G10, C1-C9) over two sets of dungeon-clear test
runs (ten at level 82, five at 80), the stimulus runs and the boot log.

Inputs per run: its dc_testruns.jsonl record and the Server.log lines written while it ran. Those carry mod-leeroy's
`brc_encounter boss= event=engage|wipe|done ms= alive= deaths=` and the dojo observer's lines:

    dojo_brc_fight boss=<b> pull=<n> result=kill|wipe ms=<n> tank_loss_pct_s=<x>   one per boss pull
    dojo_brc_mech <counter>=<n> ...                                                 once per run (MECH_COUNTERS)
    dojo_brc_flat spell=<id> amount=<n>                                             each flat amount seen applied
    dojo_brc_pool pool=<id> spawned=<n> limit=<n> entries=<a,b,...>                 each pool, at instance creation
    dojo_brc_stim name=wipe|restart|quickkill|puppy|xp ...                          stimulus results

Every verdict carries ids and counts only. A gate whose data is missing is "no data", never a pass."""

from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass, field

BOSSES = ("romogg", "corla", "karsh", "beauty", "obsidius")
WINDOWS_S = {"romogg": (40, 100), "corla": (40, 100), "karsh": (45, 120), "beauty": (40, 100), "obsidius": (40, 100)}
MIN_KILL_S = 30
CLEAR_LIMIT_S = 2700
SET_82, SET_80 = 10, 5
FLAT_SPELLS = (76478, 76512, 77568, 76561)
MAP_ID = 645
MECH_COUNTERS = ("chain_up", "chain_first", "skull_casts", "skull_hits", "zealots_evolved", "mind_controlled",
                 "karsh_armour", "karsh_stacks_max", "obsidius_69", "obsidius_34", "dark_command_interrupts",
                 "raz_area2", "raz_stall_near", "wardens_dead_at_engage", "beam_left", "beam_return_s_max",
                 "zealot_unbeamed_s_max", "flicker_max_10s", "beam_on_player", "tank_released")
ORDER = ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10",
         "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9")
FIELD = re.compile(r"(\w+)=(\S*)")
NUMBER = re.compile(r"\b\d+\b")


@dataclass
class Run:
    record: dict | None
    lines: list[str]
    manual: bool = False
    crashed: bool = False


@dataclass(frozen=True)
class LoadIds:
    entries: set[int] | frozenset[int]
    guids: set[int] | frozenset[int]
    spells: set[int] | frozenset[int]
    scripts: set[str] | frozenset[str]


@dataclass
class Gate:
    name: str
    verdict: str  # pass, fail, no data, report
    detail: str


def _value(text: str):
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return text


def parse(lines, tag: str) -> list[dict]:
    """The key=value fields after `tag` on each line that carries it."""
    out = []
    marker = re.compile(rf"(?:^|\s){re.escape(tag)}(?:\s|$)")
    for line in lines:
        m = marker.search(line)
        if m:
            out.append({k: _value(v) for k, v in FIELD.findall(line[m.end():])})
    return out


@dataclass
class _Parsed:
    run: Run
    done: dict[str, list[dict]] = field(default_factory=dict)
    wiped: set[str] = field(default_factory=set)
    engaged: set[str] = field(default_factory=set)
    encounter_lines: int = 0
    fights: list[dict] = field(default_factory=list)
    mech: dict | None = None
    pools: list[dict] = field(default_factory=list)
    flats: list[dict] = field(default_factory=list)

    @classmethod
    def of(cls, run: Run) -> "_Parsed":
        p = cls(run)
        encounters = parse(run.lines, "brc_encounter")
        p.encounter_lines = len(encounters)
        for e in encounters:
            boss, event = e.get("boss"), e.get("event")
            if event == "done":
                p.done.setdefault(boss, []).append(e)
            elif event == "wipe":
                p.wiped.add(boss)
            elif event == "engage":
                p.engaged.add(boss)
        p.fights = parse(run.lines, "dojo_brc_fight")
        mechs = parse(run.lines, "dojo_brc_mech")
        if mechs:
            p.mech = {k: v for m in mechs for k, v in m.items()}
        p.pools = parse(run.lines, "dojo_brc_pool")
        p.flats = parse(run.lines, "dojo_brc_flat")
        return p

    def counter(self, name: str):
        return (self.mech or {}).get(name)

    @property
    def cleared(self) -> bool:
        r, rec = self.run, self.run.record
        return bool(rec) and rec.get("bossesKilled") == 5 and int(rec.get("durationS", CLEAR_LIMIT_S + 1)) <= CLEAR_LIMIT_S \
            and not r.manual and not r.crashed

    @property
    def deaths(self) -> int:
        d = (self.run.record or {}).get("deaths", 0)
        return len(d) if isinstance(d, list) else int(d)


def _need(fraction: float, n: int) -> int:
    return math.ceil(fraction * n - 1e-9)


def _ratio_gate(runs: list[_Parsed], ok, fraction: float, label: str) -> tuple[bool, str]:
    good = sum(1 for p in runs if ok(p))
    return good >= _need(fraction, len(runs)), f"{label} {good}/{len(runs)} (needs {_need(fraction, len(runs))})"


def _every(runs: list[_Parsed], ok, label: str) -> tuple[bool, str]:
    bad = sum(1 for p in runs if not ok(p))
    return bad == 0, f"{label} {len(runs) - bad}/{len(runs)}"


def _verdict(parts: list[tuple[bool, str]]) -> tuple[str, str]:
    return ("pass" if all(ok for ok, _ in parts) else "fail"), "; ".join(d for _, d in parts)


def _load(boot, ids: LoadIds) -> Gate:
    if boot is None:
        return Gate("G1", "no data", "no boot log")
    named: set[str] = set()
    hits = 0
    numbered = set(ids.entries) | set(ids.guids) | set(ids.spells)
    for line in boot:
        found = {int(n) for n in NUMBER.findall(line)}
        line_ids = {str(i) for i in found & numbered}
        if MAP_ID in found and re.search(r"\bmap\b", line, re.I):
            line_ids.add(f"map {MAP_ID}")
        line_ids |= {s for s in ids.scripts if s in line}
        if line_ids:
            hits += 1
            named |= line_ids
    if hits:
        return Gate("G1", "fail", f"{hits} boot lines name Blackrock Caverns ids: {', '.join(sorted(named))}")
    return Gate("G1", "pass", f"{len(boot)} boot lines, none names a Blackrock Caverns id")


def _clears(name: str, runs: list[_Parsed], size: int, need: int) -> Gate:
    if len(runs) != size:
        return Gate(name, "no data", f"{len(runs)} runs; the bar needs {size}")
    cleared = sum(1 for p in runs if p.cleared)
    results: dict[str, int] = {}
    for p in runs:
        key = (p.run.record or {}).get("result", "no record")
        results[key] = results.get(key, 0) + 1
    detail = f"{cleared}/{size} cleared (needs {need}); " + " ".join(f"{k}={v}" for k, v in sorted(results.items()))
    return Gate(name, "pass" if cleared >= need else "fail", detail)


def _fight_length(runs: list[_Parsed]) -> Gate:
    if not any(p.encounter_lines for p in runs):
        return Gate("G4", "no data", "no brc_encounter lines")
    parts, missing = [], []
    for boss in BOSSES:
        kills = [d["ms"] / 1000 for p in runs for d in p.done.get(boss, []) if isinstance(d.get("ms"), int)]
        if not kills:
            missing.append(boss)
            continue
        lo, hi = WINDOWS_S[boss]
        median, fastest = statistics.median(kills), min(kills)
        parts.append((lo <= median <= hi and fastest >= MIN_KILL_S,
                      f"{boss} median {median:.0f} s ({lo}-{hi}), fastest {fastest:.0f} s, kills {len(kills)}"))
    verdict, detail = _verdict(parts)
    if missing and verdict == "pass":
        verdict = "no data"
    return Gate("G4", verdict, detail + (f"; no kills: {', '.join(missing)}" if missing else ""))


def _deaths(runs: list[_Parsed]) -> Gate:
    if not any(p.encounter_lines for p in runs):
        return Gate("G5", "no data", "no brc_encounter lines")
    cleared = [p.deaths for p in runs if p.cleared]
    if not cleared:
        return Gate("G5", "no data", "no cleared run")
    parts = [(statistics.median(cleared) <= 2, f"median deaths a clear {statistics.median(cleared):g} (max 2)")]
    for boss in BOSSES:
        kill_deaths = [d.get("deaths", 0) for p in runs for d in p.done.get(boss, [])]
        if kill_deaths:
            parts.append((statistics.median(kill_deaths) <= 1,
                          f"{boss} kill-pull deaths median {statistics.median(kill_deaths):g} (max 1)"))
        wipes = sum(1 for p in runs if boss in p.wiped)
        parts.append((wipes <= 2, f"{boss} wiped in {wipes}/{len(runs)} runs (max 2)"))
    return Gate("G5", *_verdict(parts))


def _not_trivial(runs: list[_Parsed]) -> Gate:
    per_boss = {b: [f["tank_loss_pct_s"] for p in runs for f in p.fights
                    if f.get("boss") == b and f.get("result") == "kill" and "tank_loss_pct_s" in f] for b in BOSSES}
    if not any(per_boss.values()):
        return Gate("G6", "no data", "no dojo_brc_fight kill lines")
    medians = {b: statistics.median(v) for b, v in per_boss.items() if v}
    hard = [b for b, m in medians.items() if m >= 2.0]
    detail = f"{len(hard)} bosses at 2%/s or more (needs 3): " + " ".join(f"{b}={m:.2f}" for b, m in medians.items())
    return Gate("G6", "pass" if len(hard) >= 3 else "fail", detail)


def _killed(runs: list[_Parsed], boss: str) -> list[_Parsed]:
    return [p for p in runs if p.done.get(boss)]


def _mechanics(runs: list[_Parsed]) -> Gate:
    if not any(p.encounter_lines for p in runs) or not any(p.mech for p in runs):
        return Gate("G7", "no data", "no brc_encounter or dojo_brc_mech lines")
    romogg, corla = _killed(runs, "romogg"), _killed(runs, "corla")
    karsh, obsidius = _killed(runs, "karsh"), _killed(runs, "obsidius")
    chained = [p for p in romogg if p.counter("chain_up") == 1]
    parts = [
        _every(chained, lambda p: p.counter("chain_first") == 1, "chains killed first in Rom'ogg kills with a chain"),
        _ratio_gate(romogg, lambda p: (p.counter("skull_casts") or 0) >= 1 and p.counter("skull_hits") == 0, 0.8,
                    "Skullcracker cast, nobody hit"),
        _ratio_gate(corla, lambda p: p.counter("zealots_evolved") == 0, 0.8, "no zealot evolved"),
        _ratio_gate(corla, lambda p: p.counter("mind_controlled") == 0, 0.9, "nobody mind-controlled"),
        _every(karsh, lambda p: p.counter("karsh_armour") == 1, "Karsh's armour broken"),
        _every(obsidius, lambda p: (p.counter("obsidius_69") or 0) >= 1 and (p.counter("obsidius_34") or 0) >= 1,
               "both Obsidius transformations"),
        _ratio_gate(corla, lambda p: (p.counter("dark_command_interrupts") or 0) >= 1, 0.8,
                    "Dark Command interrupted"),
    ]
    return Gate("G7", *_verdict(parts))


def _stim(stimuli: dict, name: str) -> list[dict]:
    return parse(stimuli.get(name, []), "dojo_brc_stim")


def _wipe_restart(stimuli: dict) -> Gate:
    parts = []
    for name in ("wipe", "restart"):
        found = _stim(stimuli, name)
        if not found:
            return Gate("G8", "no data", f"no {name} stimulus")
        s = found[-1]
        parts.append((s.get("obsidius_attackable") == 1 and s.get("engaged") == 1,
                      f"{name}: attackable={s.get('obsidius_attackable')} engaged={s.get('engaged')}"))
    return Gate("G8", *_verdict(parts))


def _quick_kill(stimuli: dict) -> Gate:
    found = {s.get("boss"): s for s in _stim(stimuli, "quickkill")}
    missing = [b for b in BOSSES if b not in found]
    if missing:
        return Gate("G9", "no data", f"no quick kill of {', '.join(missing)}")
    left = {b: found[b].get("auras_left") for b in BOSSES}
    bad = [b for b, n in left.items() if n != 0]
    return Gate("G9", "fail" if bad else "pass", " ".join(f"{b}={n}" for b, n in left.items()))


def _xp(stimuli: dict) -> Gate:
    found = _stim(stimuli, "xp")
    if not found or not isinstance(found[-1].get("needed"), int) or not found[-1]["needed"]:
        return Gate("G10", "no data", "no xp stimulus")
    s = found[-1]
    gained, needed = int(s.get("gained", 0)), int(s["needed"])
    ok = 30 * needed <= 100 * gained <= 36 * needed
    return Gate("G10", "pass" if ok else "fail",
                f"level {s.get('level')}: {gained}/{needed} = {100 * gained / needed:.1f}% (30-36%)")


def _checklist(runs: list[_Parsed], stimuli: dict) -> list[Gate]:
    with_mech = [p for p in runs if p.mech]
    gates = []

    def gate(name: str, population: list[_Parsed], parts_of) -> None:
        if not population:
            gates.append(Gate(name, "no data", "no runs with the data"))
        else:
            gates.append(Gate(name, *_verdict(parts_of(population))))

    gate("C1", [p for p in runs if p.cleared], lambda ps: [
        _every(ps, lambda p: p.counter("raz_area2") == 1, "Raz in area 2 before Obsidius"),
        _every(ps, lambda p: p.counter("raz_stall_near") == 0, "no stall beside Raz")])
    karsh = _killed(runs, "karsh")
    released = sum(int(p.counter("tank_released") or 0) for p in karsh)
    gate("C2", karsh, lambda ps: [
        _ratio_gate(ps, lambda p: (p.counter("karsh_stacks_max") or 0) >= 5, 0.8, "5 stacks of 75846"),
        (True, f"tank released for no free spot {released} times")])
    gate("C3", [p for p in runs if "obsidius" in p.engaged], lambda ps: [
        _every(ps, lambda p: isinstance(p.counter("wardens_dead_at_engage"), int)
               and p.counter("wardens_dead_at_engage") >= 7, "seven wardens dead before Obsidius")])
    gate("C4", with_mech, lambda ps: [
        _every(ps, lambda p: not p.counter("beam_left") or (p.counter("beam_return_s_max") or 0) <= 20,
               "back at the post within 20 s"),
        (sum(1 for p in ps if (p.counter("zealot_unbeamed_s_max") or 0) > 15) <= 2,
         f"a zealot unbeamed over 15 s in {sum(1 for p in ps if (p.counter('zealot_unbeamed_s_max') or 0) > 15)}"
         f"/{len(ps)} runs (max 2)")])
    gate("C5", with_mech, lambda ps: [
        _every(ps, lambda p: p.counter("flicker_max_10s") is not None and p.counter("flicker_max_10s") <= 3,
               "at most 3 Go/Stuck changes in 10 s")])
    seen: dict[int, set] = {s: set() for s in FLAT_SPELLS}
    for p in runs:
        for f in p.flats:
            if f.get("spell") in seen:
                seen[f["spell"]].add(f.get("amount"))
    gates.append(Gate("C6", "report", " ".join(
        f"{s}=" + (",".join(str(a) for a in sorted(v, key=str)) if v else "none") for s, v in seen.items())))
    pooled = [p for p in runs if p.pools]
    if not pooled:
        gates.append(Gate("C7", "no data", "no dojo_brc_pool lines"))
    else:
        short = sum(1 for p in pooled if any(x.get("spawned") != x.get("limit") for x in p.pools))
        rolls: dict = {}
        for p in pooled:
            for x in p.pools:
                rolls.setdefault(x.get("pool"), []).append(str(x.get("entries")))
        repeats = sum(len(v) - len(set(v)) for v in rolls.values())
        gates.append(Gate("C7", "fail" if short else "pass",
                          f"{len(pooled) - short}/{len(pooled)} runs spawn every pool's limit; {len(rolls)} pools, "
                          f"repeats across runs {repeats}"))
    puppy = _stim(stimuli, "puppy")
    if not puppy:
        gates.append(Gate("C8", "no data", "no puppy stimulus"))
    else:
        gates.append(Gate("C8", "pass" if puppy[-1].get("beauty_out") == 1 else "fail",
                          f"beauty_out={puppy[-1].get('beauty_out')} pulls={puppy[-1].get('pulls')}"))
    gate("C9", _killed(runs, "corla"), lambda ps: [
        _every(ps, lambda p: p.counter("beam_on_player") == 1, "the beam on a player in it")])
    return gates


def judge(set_82: list[Run], set_80: list[Run], stimuli: dict[str, list[str]], boot: list[str] | None,
          ids: LoadIds) -> list[Gate]:
    """Every gate, in ORDER. Set A (level 82) judges everything but G3; set B (level 80) judges G3 only. `boot` is the
    error and warning lines from the world's start to the first run (None when there is no boot log)."""
    a = [_Parsed.of(r) for r in set_82]
    b = [_Parsed.of(r) for r in set_80]
    gates = [_load(boot, ids), _clears("G2", a, SET_82, 9), _clears("G3", b, SET_80, 3), _fight_length(a),
             _deaths(a), _not_trivial(a), _mechanics(a), _wipe_restart(stimuli), _quick_kill(stimuli), _xp(stimuli)]
    gates += _checklist(a, stimuli)
    by_name = {g.name: g for g in gates}
    return [by_name[n] for n in ORDER]


def summary(gates: list[Gate]) -> str:
    return "\n".join(f"{g.name} {g.verdict}: {g.detail}" for g in gates)
