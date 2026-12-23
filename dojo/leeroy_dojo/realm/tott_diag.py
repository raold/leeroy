"""The R8 capture (realm tott-diag ghursha): a diagnostic run, no gate. The native `dojo tottdiag` (DojoTottDiag.cpp)
puts a level-80 party of four playerbots, S6's way under the human fixture, into Ghur'sha's fight, holds every member
but the enslaved one whole, and samples each bot's targeting every 200 ms into Playerbots.log, where the engine's own
per-action trace lands too, under the tott-r8-trace overlay. The readings registered before the run
(.superpowers ghursha-r8-capture-design.md) then name the cause of run 1's untouched Enslave windows, or none."""

import json
import re
from pathlib import Path

from . import gates, trace
from .found_run import OVERLAY
from .layout import LayoutError
from .stim import Dungeon
from .stim import run as run_dungeon
from .tott_stim import DUNGEON as TOTT_STIM

SESSION = "ghursha"
DEADLINE_S = 420  # the native's own 300 s (logins, entry, the pull, 120 s of watch), cleanup, home and logouts
HALF = 50.0  # Ghur'sha frees a member at half health (EnslaveEnds)
FLICKERS = 3  # H1: attack, then drop, at least this often for every free non-healer in a window
HELD = 2  # consecutive samples of a bot's current target and victim on the enslaved member
ATTACK, DROP, TRIGGER = "tott attack forced target", "drop target", "tott forced target"

ROSTER, PARTY, BOT = "dojo_tott_r8_roster", "dojo_tott_r8_party", "dojo_tott_r8"
SCHEMAS = {
    "roster": (ROSTER, {"bot": "count", "name": "name", "role": ("t", "h", "d")}),
    "party": (PARTY, {"ms": "count", "enslaved": "count", "charmed": "flag", "enslaved_hp": "rate",
                      "ghursha_hp": "rate"}),
    "bot": (BOT, {"ms": "count", "bot": "count", "role": ("t", "h", "d"), "alive": "flag",
                  "engine": ("c", "n", "d", "r", "?"), "ctarget": "count", "victim": "count", "forced": "count",
                  "engaged": "flag", "hostile": "flag"}),
}
NAME = re.compile(r"[A-Za-z]{2,12}")
ACTION = re.compile(r"^(\S+) A:(.+) - (OK|FAILED|IMPOSSIBLE|USELESS|PREREQ|UNKNOWN)$")
FIRED = re.compile(r"^(\S+) T:(.+)$")

DUNGEON = Dungeon(key="tottdiag", label="ToT R8 capture", sessions=(((SESSION, None),),), session_names=(SESSION,),
                  gates=(), judge=lambda _: [], scope="diagnostic only: R8 while Ghur'sha holds a member; no gate",
                  overlay=OVERLAY, deadline_s=DEADLINE_S, slugs=TOTT_STIM.slugs, trace=True)


def parse(kind: str, line: str) -> dict:
    """One sampler line's fields (roster, party or bot), as the native formats them."""
    tag, schema = SCHEMAS[kind]
    fields, = gates.raw([line], tag)
    if set(fields) != set(schema):
        raise gates.Malformed(f"{tag}: fields {sorted(fields)}")
    name = fields.get("name")
    if name is not None and not NAME.fullmatch(name):
        raise gates.Malformed(f"{tag}: bad name")
    typed = gates.typed(fields, {k: v for k, v in schema.items() if v != "name"}, tag)
    if name is not None:
        typed["name"] = name
    return {k: typed[k] for k in schema}


def _kind(line: str) -> str | None:
    head = line.split(" ", 1)[0]
    return {ROSTER: "roster", PARTY: "party", BOT: "bot"}.get(head)


def alternations(events) -> int:
    """How often a bot's R8 attack was followed by a drop before its next attack: H1's flicker."""
    count, attacked = 0, False
    for action in events:
        if action == ATTACK:
            attacked = True
        elif action == DROP and attacked:
            count, attacked = count + 1, False
    return count


def held(samples, enslaved) -> bool:
    run = 0
    for s in samples:
        run = run + 1 if s["ctarget"] == enslaved and s["victim"] == enslaved else 0
        if run >= HELD:
            return True
    return False


def classify(w: dict, roster: dict) -> dict:
    enslaved = w["enslaved"]
    by_bot: dict[int, list] = {}
    for s in w["bots"]:
        by_bot.setdefault(s["bot"], []).append(s)
    free = sorted(bot for bot, (_, role) in roster.items() if role != "h" and bot != enslaved and by_bot.get(bot)
                  and all(s["alive"] for s in by_bot[bot]))
    names = {roster[bot][0]: bot for bot in free}
    acts = {name: [a for who, a, result in w["actions"] if who == name and result == "OK"] for name in names}
    fired = any(who in names and what == TRIGGER for who, what in w["fired"])
    out = dict(enslaved=enslaved, from_ms=w["party"][0]["ms"], to_ms=w["party"][-1]["ms"],
               min_hp=min(p["enslaved_hp"] for p in w["party"]), non_healers=sorted(names),
               alternations={name: alternations(acts[name]) for name in sorted(names)},
               attacks=sum(a.count(ATTACK) for a in acts.values()), drops=sum(a.count(DROP) for a in acts.values()),
               triggered=fired)
    broke = out["min_hp"] <= HALF
    samples = [s for bot in free for s in by_bot[bot]]
    if len(free) < 2:
        reading = "inconclusive: party"
    elif all(n >= FLICKERS for n in out["alternations"].values()) and not broke:
        reading = "H1"
    elif out["attacks"] and broke:
        reading = "R8 works"
    elif out["attacks"]:
        reading = "inconclusive: level" if any(held(by_bot[bot], enslaved) for bot in free) else "unexplained"
    elif all(not s["engaged"] for s in samples):
        reading = "H4"
    elif not any(s["hostile"] for s in samples):
        reading = "H3"
    elif not fired:
        reading = "H2"
    else:
        reading = "unexplained"
    return out | dict(reading=reading)


def readings(lines) -> dict:
    """The registered readings over a Playerbots.log: each Enslave window (consecutive samples holding the same
    member, with the trace lines logged between them), then the reading every decisive window agrees on."""
    roster: dict[int, tuple[str, str]] = {}
    windows, current, samples = [], None, 0
    for line in lines:
        kind = _kind(line)
        if kind == "roster":
            r = parse(kind, line)
            roster[r["bot"]] = (r["name"], r["role"])
        elif kind == "party":
            samples += 1
            p = parse(kind, line)
            if not p["enslaved"]:
                current = None
            elif current is not None and current["enslaved"] == p["enslaved"]:
                current["party"].append(p)
            else:
                current = dict(enslaved=p["enslaved"], party=[p], bots=[], actions=[], fired=[])
                windows.append(current)
        elif current is None:
            continue
        elif kind == "bot":
            current["bots"].append(parse(kind, line))
        elif m := ACTION.match(line):
            current["actions"].append((m.group(1), m.group(2), m.group(3)))
        elif m := FIRED.match(line):
            current["fired"].append((m.group(1), m.group(2)))
    judged = [classify(w, roster) for w in windows]
    decisive = [w["reading"] for w in judged if w["reading"] != "inconclusive: party"]
    reading = "inconclusive" if not decisive else decisive[0] if len(set(decisive)) == 1 else "mixed"
    return dict(reading=reading, samples=samples, roster={str(k): list(v) for k, v in sorted(roster.items())},
                windows=judged)


def run(layout, log=print):
    if getattr(layout, "rules_overlay", None) != trace.OVERLAY:
        raise LayoutError(f"the R8 capture runs under the {trace.OVERLAY} overlay: name it in the layout's "
                          "rules_overlay, then provision --configs-only")
    if not trace.on(layout):
        raise LayoutError(f"the configs do not carry {trace.OVERLAY}'s trace keys: provision --configs-only first")
    report = run_dungeon(layout, DUNGEON, log)
    out = Path(report["out"])
    path = out / SESSION / "Playerbots.log"
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
        result = readings(lines)
    except (OSError, ValueError) as error:
        result = dict(reading="inconclusive", error=f"{type(error).__name__}: {error}", windows=[])
    (out / "readings.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    report["readings"] = result
    return report
