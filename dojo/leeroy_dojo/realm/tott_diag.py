"""The R8 capture (realm tott-diag ghursha): a diagnostic run, no gate. The native `dojo tottdiag` (DojoTottDiag.cpp)
puts a level-80 party of four playerbots, S6's way under the human fixture, into Ghur'sha's fight, holds every member
but the enslaved one whole, and samples each bot's targeting every 200 ms into Playerbots.log, where the engine's own
per-action trace lands too, under the tott-r8-trace overlay. Each hold's end is read on the tick it happens, before the
hold heals anyone, with the damage on the member by source, and checked against mod-leeroy's own tott_enslave_end in
Server.log. The readings registered before the run (.superpowers ghursha-r8-capture-design.md, re-registered after
review r1 and ruled after review r2) then name the cause of run 1's untouched Enslave windows, or none."""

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
FULL_MS = 20000  # ... or after his EnslaveMs (LeeroyTottPolicy.cpp), by his own clock
SLACK_MS = 1000  # the capture's per-tick hold against his clock, at most
FLICKERS = 3  # H1: attack, then drop, at least this often for every free non-healer in a window
HELD = 2  # consecutive samples of a bot's current target and victim on the enslaved member
ATTACK, DROP, TRIGGER = "tott attack forced target", "drop target", "tott forced target"
LEFT_OUT = ("inconclusive: party", "inconclusive: cut", "inconclusive: died",  # never part of the overall reading
            "inconclusive: unsampled")

ROSTER, PARTY, BOT = "dojo_tott_r8_roster", "dojo_tott_r8_party", "dojo_tott_r8"
RELEASE, DAMAGE = "dojo_tott_r8_release", "dojo_tott_r8_damage"
SCHEMAS = {
    "roster": (ROSTER, {"bot": "count", "name": "name", "role": ("t", "h", "d")}),
    "party": (PARTY, {"ms": "count", "enslaved": "count", "charmed": "flag", "enslaved_hp": "rate",
                      "ghursha_hp": "rate"}),
    "bot": (BOT, {"ms": "count", "bot": "count", "role": ("t", "h", "d"), "alive": "flag",
                  "engine": ("c", "n", "d", "r", "?"), "ctarget": "count", "victim": "count", "forced": "count",
                  "engaged": "flag", "hostile": "flag", "range": "flag", "los": "flag", "sel": "flag"}),
    "release": (RELEASE, {"ms": "count", "enslaved": "count", "held_ms": "count", "hp": "rate", "max": "count",
                          "alive": "flag", "by": "count", "by_role": ("t", "h", "d", "x", "-"), "cut": "flag"}),
    "damage": (DAMAGE, {"ms": "count", "enslaved": "count", "by": "count", "role": ("t", "h", "d", "x"),
                        "amount": "count", "hits": "count"}),
}
NAME = re.compile(r"[A-Za-z]{2,12}")
ACTION = re.compile(r"^(\S+) A:(.+) - (OK|FAILED|IMPOSSIBLE|USELESS|PREREQ|UNKNOWN)$")
FIRED = re.compile(r"^(\S+) T:(.+)$")
USELESS = re.compile(r"^(\S+) Multiplier (.+) made action (.+) useless$")
END = re.compile(r"\btott_enslave_end player=(\d+) ms=(\d+)\b")
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} ")  # a file appender's timestamp flag (the dojo's: off)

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
    return {ROSTER: "roster", PARTY: "party", BOT: "bot", RELEASE: "release", DAMAGE: "damage"}.get(head)


def trace_event(line: str) -> tuple[str, tuple] | None:
    """An engine trace line as the window list it goes to and its entry: an action and its result, a trigger fired, a
    multiplier that made an action useless."""
    if m := ACTION.match(line):
        return "actions", (m.group(1), m.group(2), m.group(3))
    if m := FIRED.match(line):
        return "fired", (m.group(1), m.group(2))
    if m := USELESS.match(line):
        return "useless", (m.group(1), m.group(2), m.group(3))
    return None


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


def refusal(samples) -> dict:
    """Why R8 would not take the enslaved member, over the samples both engaged and hostile (I1)."""
    out = dict(range=0, los=0, selectable=0, none=0)
    for s in samples:
        out["range"] += not s["range"]
        out["los"] += not s["los"]
        out["selectable"] += not s["sel"]
        out["none"] += bool(s["range"] and s["los"] and s["sel"])
    return out


def classify(w: dict, roster: dict, end: tuple[int, int] | None) -> dict:
    """One window by the registered readings: its release line (read before the hold heals anyone) and mod-leeroy's
    end line for it decide whether it ran full or broke; the trace and the samples say what R8 did. A break is R8's
    only if the tank's and the damage dealers' damage in the window reached half the member's maximum health."""
    enslaved, release = w["enslaved"], w["release"]

    def who(raw: int) -> str:
        return roster[raw][0] if raw in roster else str(raw)

    damage = {who(d["by"]): d["amount"] for d in w["damage"]}
    if not w["party"]:  # a hold shorter than one sample: its release, no window of its own (review r2's N2)
        return dict(enslaved=enslaved, held_ms=release["held_ms"], release_hp=release["hp"], max_hp=release["max"],
                    cut=bool(release["cut"]), damage=damage, reading="inconclusive: unsampled")
    by_bot: dict[int, list] = {}
    for s in w["bots"]:
        by_bot.setdefault(s["bot"], []).append(s)
    free = sorted(bot for bot, (_, role) in roster.items() if role != "h" and bot != enslaved and by_bot.get(bot)
                  and all(s["alive"] for s in by_bot[bot]))
    healers = [bot for bot, (_, role) in roster.items() if role == "h"]
    names = {roster[bot][0]: bot for bot in free}
    acts = {name: [a for who, a, result in w["actions"] if who == name and result == "OK"] for name in names}
    fired = any(who in names and what == TRIGGER for who, what in w["fired"])
    results: dict[str, int] = {}
    for _, action, result in w["actions"]:
        if action == ATTACK and result != "OK":
            results[result] = results.get(result, 0) + 1
    useless: dict[str, int] = {}
    for _, multiplier, action in w["useless"]:
        if action == ATTACK:
            useless[multiplier] = useless.get(multiplier, 0) + 1
    out = dict(enslaved=enslaved, from_ms=w["party"][0]["ms"], to_ms=w["party"][-1]["ms"],
               min_hp=min(p["enslaved_hp"] for p in w["party"]), non_healers=sorted(names),
               alternations={name: alternations(acts[name]) for name in sorted(names)},
               attacks=sum(a.count(ATTACK) for a in acts.values()), drops=sum(a.count(DROP) for a in acts.values()),
               triggered=fired, r8_results=results, useless=useless,
               healer_on_enslaved=sum(1 for bot in healers for s in by_bot.get(bot, ())
                                      if enslaved in (s["ctarget"], s["victim"])),
               damage=damage)
    samples = [s for bot in free for s in by_bot[bot]]
    engaged_hostile = [s for s in samples if s["engaged"] and s["hostile"]]
    if release is None:
        return out | dict(reading="error: no release")
    nonhealer = sum(d["amount"] for d in w["damage"] if d["role"] in ("t", "d"))
    out |= dict(held_ms=release["held_ms"], release_hp=release["hp"], max_hp=release["max"], nonhealer_damage=nonhealer,
                by=who(release["by"]) if release["by"] else None, by_role=release["by_role"], cut=bool(release["cut"]))
    if release["cut"]:
        return out | dict(reading="inconclusive: cut")
    if end is None or end[0] != enslaved or abs(end[1] - release["held_ms"]) > SLACK_MS:
        return out | dict(end=list(end) if end else None, reading="error: cross-check")
    full = end[1] >= FULL_MS
    broke = not full and release["hp"] <= HALF and bool(release["alive"])
    out |= dict(end_ms=end[1], full=full, broke=broke)
    if not full and not broke:
        reading = "inconclusive: cut" if release["alive"] else "inconclusive: died"
    elif len(free) < 2:
        reading = "inconclusive: party"
    elif full and all(n >= FLICKERS for n in out["alternations"].values()):
        reading = "H1"
    elif broke and out["attacks"]:
        largest = max((d for d in w["damage"] if d["role"] not in ("t", "d")), key=lambda d: d["amount"], default=None)
        reading = ("R8 works" if release["max"] and 2 * nonhealer >= release["max"]
                   else "inconclusive: healer" if largest and largest["role"] == "h" else "inconclusive: other damage")
    elif out["attacks"]:
        reading = "inconclusive: level" if any(held(by_bot[bot], enslaved) for bot in free) else "unexplained"
    elif all(not s["engaged"] for s in samples):
        reading = "H4"
    elif not any(s["hostile"] for s in samples):
        reading = "H3"
    elif any(s["forced"] == enslaved for s in samples) and not fired:
        reading = "H2"
    elif engaged_hostile and all(not s["forced"] for s in engaged_hostile):
        reading = "R8 refuses the target"
        out["refusal"] = refusal(engaged_hostile)
    else:
        reading = "unexplained"
    return out | dict(reading=reading)


def readings(lines, server_lines=()) -> dict:
    """The registered readings over a Playerbots.log and the same run's Server.log: each Enslave window (consecutive
    samples holding the same member, with the trace lines logged between them and since the free sample before its
    first, and the capture's release and damage lines for it; a release no sample saw is a window of its own), each
    whole release checked against the next tott_enslave_end of its own member within the slack (end lines nothing
    pairs are listed as unseen holds), then the reading every decisive window agrees on."""
    roster: dict[int, tuple[str, str]] = {}
    windows, current, last, samples = [], None, None, 0
    # The native samples after the map update, so R8 can fire and attack before a hold's first sample: the trace lines
    # since the last free sample go to the window the next held sample opens, and to none if a free sample or a
    # release comes first (Codex on #728).
    pending: list[tuple[str, tuple]] = []
    for line in lines:
        line = STAMP.sub("", line, count=1)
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
                current = dict(enslaved=p["enslaved"], party=[p], bots=[], actions=[], fired=[], useless=[],
                               release=None, damage=[])
                for name, entry in pending:
                    current[name].append(entry)
                windows.append(current)
            pending = []
        elif kind == "release":
            r = parse(kind, line)
            last = windows[-1] if windows else None
            if last is None or last["enslaved"] != r["enslaved"] or last["release"] is not None:
                last = dict(enslaved=r["enslaved"], party=[], bots=[], actions=[], fired=[], useless=[], release=None,
                            damage=[])
                windows.append(last)
            last["release"], current = r, None  # the hold is over: a member held again opens a new window
            pending = []
        elif kind == "damage":
            r = parse(kind, line)
            if last is None or last["enslaved"] != r["enslaved"]:
                raise gates.Malformed(f"{DAMAGE}: no release just before it for {r['enslaved']}")
            last["damage"].append(r)
        elif kind == "bot":
            if current is not None:
                current["bots"].append(parse(kind, line))
        elif (event := trace_event(line)) is not None:
            if current is not None:
                current[event[0]].append(event[1])
            else:
                pending.append(event)
    ends = [(int(m.group(1)), int(m.group(2))) for line in server_lines if (m := END.search(line))]
    judged, at, paired = [], 0, set()
    for w in windows:
        end, r = None, w["release"]
        if r is not None and not r["cut"]:
            j = next((j for j in range(at, len(ends))
                      if ends[j][0] == r["enslaved"] and abs(ends[j][1] - r["held_ms"]) <= SLACK_MS), None)
            if j is not None:
                end, at = ends[j], j + 1
                paired.add(j)
        judged.append(classify(w, roster, end))
    errors = [w["reading"] for w in judged if w["reading"].startswith("error")]
    decisive = [w["reading"] for w in judged if w["reading"] not in LEFT_OUT]
    reading = (errors[0] if errors else "inconclusive" if not decisive
               else decisive[0] if len(set(decisive)) == 1 else "mixed")
    unseen = [dict(player=p, ms=ms) for j, (p, ms) in enumerate(ends) if j not in paired]
    return dict(reading=reading, samples=samples, roster={str(k): list(v) for k, v in sorted(roster.items())},
                windows=judged, unseen_holds=unseen)


def run(layout, log=print):
    if getattr(layout, "rules_overlay", None) != trace.OVERLAY:
        raise LayoutError(f"the R8 capture runs under the {trace.OVERLAY} overlay: name it in the layout's "
                          "rules_overlay, then provision --configs-only")
    if not trace.on(layout):
        raise LayoutError(f"the configs do not carry {trace.OVERLAY}'s trace keys: provision --configs-only first")
    report = run_dungeon(layout, DUNGEON, log)
    out = Path(report["out"])
    path, server = out / SESSION / "Playerbots.log", out / SESSION / "Server.log"
    if not path.is_file():
        result = dict(reading="error: no log", windows=[])
    else:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            ends = server.read_text(encoding="utf-8", errors="replace").splitlines() if server.is_file() else []
            result = readings(lines, ends)
            if not result["samples"]:
                result = dict(result, reading="error: no samples")
        except (OSError, ValueError) as error:
            reason = "malformed" if isinstance(error, gates.Malformed) else "unreadable"
            result = dict(reading=f"error: {reason}", error=f"{type(error).__name__}: {error}", windows=[])
    (out / "readings.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    report["readings"] = result
    if result["reading"].startswith("error"):  # the instrument failed: no reading, and no re-run would read it (M2)
        report["ok"] = False
        report["error"] = report.get("error") or f"the capture's readings: {result['reading']}"
    # run_dungeon saved its report before the readings: the saved one is the one returned (Codex on #728)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
