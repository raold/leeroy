"""The R8 capture (realm tott-diag ghursha): a diagnostic run, no gate. The native `dojo tottdiag` (DojoTottDiag.cpp)
puts a level-80 party of four playerbots, S6's way under the human fixture, into Ghur'sha's fight, holds every member
but the enslaved one whole, and samples each bot's targeting every 200 ms into Playerbots.log, where the engine's own
per-action trace lands too, under the tott-r8-trace overlay. Each hold's end is read on the tick it happens, before the
hold heals anyone, with the damage on the member by source, and checked against mod-leeroy's own tott_enslave_end in
Server.log. The readings registered before the run (.superpowers ghursha-r8-capture-design.md, re-registered after
review r1 and ruled after review r2) then name the cause of run 1's untouched Enslave windows, or none. Each freed
member is then left alone for 15 s, no hold healing it, and read: a member the party killed in that time, or already in
the hold, or a free bot still on it after its second tick, and the capture is not accepted (registered 2026-12-24,
before the repeat capture).

Its second case, `nazjar` (realm tott-diag nazjar), records Lady Naz'jar's fight with no hold: her shields from the
aura hooks (each down line carrying the core's removal mode), her adds, Shock Blast and its kicks, the party's health,
mana and deaths, and each bot's targeting. It reads them by the readings registered before the run
(.superpowers nazjar-capture-design.md, corrected before any data on 2026-12-23). `nazjar-held` is the ruled re-run.
Each case opens with its own line, so the cases of one boot share one Playerbots.log."""

import dataclasses
import json
import re
from collections import Counter
from pathlib import Path

from . import conf, gates, trace
from .found_run import OVERLAY
from .layout import LayoutError
from .stim import Dungeon
from .stim import run as run_dungeon
from .tott_stim import DUNGEON as TOTT_STIM

SESSION = "ghursha"
DEADLINE_S = 420  # the native's own 300 s (logins, entry, the pull, up to 135 s of watch), cleanup, home and logouts
HALF = 50.0  # Ghur'sha frees a member at half health (EnslaveEnds)
FULL_MS = 20000  # ... or after his EnslaveMs (LeeroyTottPolicy.cpp), by his own clock
SLACK_MS = 1000  # the capture's per-tick hold against his clock, at most
AFTER_MS = 15000  # how long a freed member is read for (AfterMs, DojoTottR8.h)
FLICKERS = 3  # H1: attack, then drop, at least this often for every free non-healer in a window
LET_GO = 2  # a bot's ticks after a release until its target and victim have to be off the freed member
HELD = 2  # consecutive samples of a bot's current target and victim on the enslaved member
ATTACK, DROP, TRIGGER = "tott attack forced target", "drop target", "tott forced target"
LEFT_OUT = ("inconclusive: party", "inconclusive: cut", "inconclusive: died",  # never part of the overall reading
            "inconclusive: unsampled")

CASES = ("ghursha", "nazjar", "nazjar-held")  # nazjar-held: the ruled re-run, the party kept whole to the second shield
STIMULI = {"ghursha": ("ghursha", None), "nazjar": ("nazjar", None), "nazjar-held": ("nazjar", "held")}
NAZJAR_DEADLINE_S = 720  # the native's own 600 s (logins, entry, the pull, 420 s of watch), cleanup, home and logouts
TIMER_MS = 59000  # the cross-check: a shield that ran its 60 s aura out held at least this long
CUT_MS = 1000  # a shield removed some other way this close before the wipe or her reset was cut by the fight's end
SHIELD_ADDS = 3  # her script drops the shield on the third death of any add since RaiseShield (Nazjar.cpp)
LEEROY_CONF = "modules/mod_leeroy.conf"
FALSE = ("0", "n", "off", "no", "false")  # AzerothCore's own false spellings, any case (StringConvert.h)
SHOCK_BLAST = 76008
KICK_RUN = 2  # Shock Blasts completed in a row on the tank before its death that read as kicks
SHOCK_BEFORE_DEATH_MS = 3000
LOW_MANA = 10.0  # the healer's mana at the first death, at or below which the run reads mana

ROSTER, PARTY, BOT = "dojo_tott_r8_roster", "dojo_tott_r8_party", "dojo_tott_r8"
RELEASE, DAMAGE, AFTER = "dojo_tott_r8_release", "dojo_tott_r8_damage", "dojo_tott_r8_after"
CASE, NZ_BOSS, NZ_PARTY = "dojo_tott_diag_case", "dojo_tott_nz_boss", "dojo_tott_nz_party"
NZ_ADD, NZ_EVENT = "dojo_tott_nz_add", "dojo_tott_nz_event"
MODES = ("none", "default", "cancel", "enemy_spell", "expire", "death")  # the core's AuraRemoveMode, by name
EVENTS = {
    "pull": {"early": "flag", "yd": "rate"},
    "shield_raise": {"wave": "count"},
    "shield_up": {"shield": "count"},
    "shield_down": {"shield": "count", "adds_alive": "count", "wave_alive": "count", "held_ms": "count",
                    "mode": MODES},
    "add_died": {"add": "count", "entry": "count", "wave": "count", "since_shield_ms": "count"},
    "add_despawned": {"add": "count", "entry": "count", "wave": "count"},
    "shock_cast": {"victim": "count"},
    "shock_kicked": {"by": "count"},
    "shock_done": {"victim": "count"},
    "shock_cut": {"kick": "flag"},
    "shock_failed": {"victim": "count"},
    "death": {"bot": "count", "nazjar_hp": "rate"},
    "end": {"ending": ("killed", "wipe", "reset", "deadline")},
}
SCHEMAS = {
    "case": (CASE, {"case": ("ghursha", "nazjar"), "held": "flag"}),
    "nz_boss": (NZ_BOSS, {"ms": "count", "hp": "rate", "shield": "flag", "casting": "count"}),
    "nz_party": (NZ_PARTY, {"ms": "count", "bot": "count", "role": ("t", "h", "d"), "hp": "rate", "power": "rate",
                            "alive": "flag"}),
    "nz_add": (NZ_ADD, {"ms": "count", "add": "count", "entry": "count", "hp": "rate", "victim": "count",
                        "on": "count"}),
    **{f"nz_{event}": (NZ_EVENT, {"ms": "count", "event": (event,)} | fields) for event, fields in EVENTS.items()},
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
    "after": (AFTER, {"ms": "count", "enslaved": "count", "after_ms": "count", "alive": "flag", "low_hp": "rate",
                      "lost": "count", "party": "count"}),
}
NULLABLE = {"nz_pull": ("yd",)}  # fields that may read na: no value (yd: no living bot at the pull)
NAME = re.compile(r"[A-Za-z]{2,12}")
ACTION = re.compile(r"^(\S+) A:(.+) - (OK|FAILED|IMPOSSIBLE|USELESS|PREREQ|UNKNOWN)$")
FIRED = re.compile(r"^(\S+) T:(.+)$")
USELESS = re.compile(r"^(\S+) Multiplier (.+) made action (.+) useless$")
END = re.compile(r"\btott_enslave_end player=(\d+) ms=(\d+)\b")
TICK = re.compile(r"^(\S+) --- AI Tick ---$")
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} ")  # a file appender's timestamp flag (the dojo's: off)

DUNGEON = Dungeon(key="tottdiag", label="ToT R8 capture", sessions=(((SESSION, None),),), session_names=(SESSION,),
                  gates=(), judge=lambda _: [], scope="diagnostic only: R8 while Ghur'sha holds a member; no gate",
                  overlay=OVERLAY, deadline_s=DEADLINE_S, slugs=TOTT_STIM.slugs, trace=True,
                  hits=TOTT_STIM.hits)


def parse(kind: str, line: str) -> dict:
    """One line's fields, as the native formats them (each kind in SCHEMAS; Naz'jar's events by their event)."""
    tag, schema = SCHEMAS[kind]
    fields, = gates.raw([line], tag)
    if set(fields) != set(schema):
        raise gates.Malformed(f"{tag}: fields {sorted(fields)}")
    name = fields.get("name")
    if name is not None and not NAME.fullmatch(name):
        raise gates.Malformed(f"{tag}: bad name")
    nulls = {k for k in NULLABLE.get(kind, ()) if fields.get(k) == "na"}
    typed = gates.typed(fields, {k: v for k, v in schema.items() if v != "name" and k not in nulls}, tag)
    typed |= dict.fromkeys(nulls)
    if name is not None:
        typed["name"] = name
    return {k: typed[k] for k in schema}


def _kind(line: str) -> str | None:
    head = line.split(" ", 1)[0]
    return {ROSTER: "roster", PARTY: "party", BOT: "bot", RELEASE: "release", DAMAGE: "damage",
            AFTER: "after"}.get(head)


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


def _let_go(w: dict, s: dict) -> None:
    """A free bot's sample between a member's release and that member's own reading."""
    if not s["alive"]:
        w["seen"].pop(s["bot"], None)  # nothing is due of it unless it was read before
        return
    after = w["ticks"].get(s["bot"], 0) >= LET_GO
    w["seen"][s["bot"]] = after
    if after:
        w["read"].add(s["bot"])
    if w["enslaved"] in (s["ctarget"], s["victim"]):
        on = w["on" if after else "before"]
        on[s["bot"]] = on.get(s["bot"], 0) + 1


def _freed_target(w: dict, roster: dict) -> dict:
    """Which free bots were read after their second tick, which living ones were not, and in how many samples a bot's
    target or victim was the freed member: after that tick (`on`), and up to it (`before`: allowed, but many of them
    mean that the tick came late)."""
    def names(bots) -> list[str]:
        return sorted(roster[b][0] if b in roster else str(b) for b in bots)

    return dict(read=names(w["read"]), unread=names(b for b, read in w["seen"].items() if not read),
                **{when: {names([b])[0]: n for b, n in sorted(w[when].items())} for when in ("on", "before")})


def _aftermath(windows: list[dict], roster: dict) -> dict:
    """The capture's own verdict on what became of each freed member (PM 2026-12-24). Not accepted: one died within
    15 s of its release with any damage of the party's in that time, or was dead as its release was read with any of
    the party's in the hold; or a free bot's target or victim was the freed member after the bot's second tick since the
    release. None: a whole release without its reading, none read to its 15 s or a death, or a member alive at its 15 s
    without every free living bot read."""
    due = [w for w in windows if w["release"] is not None and not w["release"]["cut"]]
    read = [w for w in due if w["after"] is not None]
    whole = [w for w in read if not w["after"]["alive"] or w["after"]["after_ms"] >= AFTER_MS]
    told, refused = [], False
    for w in whole:
        a = w["after"]
        if a["alive"]:
            continue
        name = roster[w["enslaved"]][0] if w["enslaved"] in roster else str(w["enslaved"])
        if a["after_ms"]:
            party = a["party"]
            told.append(f"{name} died {a['after_ms']} ms after a release, {party} of the {a['lost']} it lost by the "
                        "party")
        else:
            party = a["party"] + sum(d["amount"] for d in w["damage"] if d["role"] != "x")
            total = a["lost"] + sum(d["amount"] for d in w["damage"])
            told.append(f"{name} dead as its release was read, {party} of the {total} damage in its hold by the party")
        refused = refused or party > 0
    unread = 0
    for w in due:
        name = roster[w["enslaved"]][0] if w["enslaved"] in roster else str(w["enslaved"])
        let_go = _freed_target(w, roster)
        told += [f"{bot} on {name} after its second tick since the release ({n} samples)"
                 for bot, n in let_go["on"].items()]
        refused = refused or bool(let_go["on"])
        unread += any(w is x for x in whole) and bool(w["after"]["alive"]) and (
            bool(let_go["unread"]) or not let_go["read"])
    if unread:
        told.append(f"{unread} without every free bot's target read")
    missing, short = len(due) - len(read), len(read) - len(whole)
    if short:
        told.append(f"{short} read for less than {AFTER_MS // 1000} s")
    if missing:
        told.append(f"{missing} without its reading")
    accepted = False if refused else None if missing or unread or not whole else True
    verdict = {True: "accepted", False: "not accepted", None: "no verdict"}[accepted]
    detail = "; ".join([f"{verdict}: {len(whole)} of {len(due)} releases read (a freed member is not healed)", *told])
    return dict(accepted=accepted, after=detail, after_missing=missing, target_missing=unread)


def readings(lines, server_lines=()) -> dict:
    """The registered readings over a Playerbots.log and the same run's Server.log: each Enslave window (consecutive
    samples holding the same member, with the trace lines logged between them and since the free sample before its
    first, and the capture's release and damage lines for it; a release no sample saw is a window of its own), each
    whole release checked against the next tott_enslave_end of its own member within the slack (end lines nothing
    pairs are listed as unseen holds), then the reading every decisive window agrees on. What became of each freed
    member stands beside its window and changes no reading: it is the capture's own verdict (_aftermath)."""
    roster: dict[int, tuple[str, str]] = {}
    unread: dict[int, dict] = {}  # each member's last whole release, until its reading comes
    alive: dict[int, int] = {}  # each bot's last sample
    windows, current, last, samples = [], None, None, 0

    def opened(enslaved: int, party: list) -> dict:
        return dict(enslaved=enslaved, party=party, bots=[], actions=[], fired=[], useless=[], release=None, damage=[],
                    after=None, ticks=Counter(), seen={}, read=set(), on={}, before={})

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
                current = opened(p["enslaved"], [p])
                for name, entry in pending:
                    current[name].append(entry)
                windows.append(current)
            pending = []
        elif kind == "release":
            r = parse(kind, line)
            last = windows[-1] if windows else None
            if last is None or last["enslaved"] != r["enslaved"] or last["release"] is not None:
                last = opened(r["enslaved"], [])
                windows.append(last)
            last["release"], current = r, None  # the hold is over: a member held again opens a new window
            if not r["cut"]:
                unread[r["enslaved"]] = last
                # Due from here on, not from its first sample: a bot the samples lose was never seen to let go.
                last["seen"] = {bot: False for bot in roster if bot != r["enslaved"] and alive.get(bot, 1)}
            pending = []
        elif kind == "damage":
            r = parse(kind, line)
            if last is None or last["enslaved"] != r["enslaved"]:
                raise gates.Malformed(f"{DAMAGE}: no release just before it for {r['enslaved']}")
            last["damage"].append(r)
        elif kind == "after":
            r = parse(kind, line)
            if (freed := unread.pop(r["enslaved"], None)) is None:
                raise gates.Malformed(f"{AFTER}: no release of {r['enslaved']} waits for it")
            if r["party"] > r["lost"]:
                raise gates.Malformed(f"{AFTER}: more by the party than was lost")
            freed["after"] = r
        elif kind == "bot":
            s = parse(kind, line)
            alive[s["bot"]] = s["alive"]
            if current is not None:
                current["bots"].append(s)
            for enslaved, freed in unread.items():
                if s["bot"] != enslaved and (current is None or current["enslaved"] not in (s["bot"], enslaved)):
                    _let_go(freed, s)
        elif m := TICK.match(line):
            for freed in unread.values():
                freed["ticks"].update(bot for bot, (name, _) in roster.items() if name == m.group(1))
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
        a = w["after"]
        judged.append(classify(w, roster, end) | dict(after=a and dict(
            ms=a["after_ms"], alive=bool(a["alive"]), low_hp=a["low_hp"], lost=a["lost"], party=a["party"]),
            freed_target=_freed_target(w, roster)))
    errors = [w["reading"] for w in judged if w["reading"].startswith("error")]
    decisive = [w["reading"] for w in judged if w["reading"] not in LEFT_OUT]
    reading = (errors[0] if errors else "inconclusive" if not decisive
               else decisive[0] if len(set(decisive)) == 1 else "mixed")
    unseen = [dict(player=p, ms=ms) for j, (p, ms) in enumerate(ends) if j not in paired]
    return dict(reading=reading, samples=samples, roster={str(k): list(v) for k, v in sorted(roster.items())},
                windows=judged, unseen_holds=unseen) | _aftermath(windows, roster)


def split(lines) -> list[tuple[str, int, list]]:
    """One Playerbots.log cut at each case's opening line: (case, held, the lines up to the next case's line). Lines
    before the first case's line are the boot's, never any case's."""
    out = []
    for line in lines:
        if STAMP.sub("", line, count=1).split(" ", 1)[0] == CASE:
            c = parse("case", STAMP.sub("", line, count=1))
            out.append((c["case"], c["held"], []))
        elif out:
            out[-1][2].append(line)
    return out


def dungeon(cases=(SESSION,)) -> Dungeon:
    """One boot running the cases in order (one Playerbots.log, split by each case's line): Ghur'sha's alone is
    DUNGEON itself; Naz'jar's carry their own deadline."""
    cases = tuple(cases)
    if (not cases or any(c not in STIMULI for c in cases) or len(set(cases)) != len(cases)
            or {"nazjar", "nazjar-held"} <= set(cases)):
        raise LayoutError(f"the R8 capture runs one or more of {', '.join(CASES)}, each once (nazjar-held is the "
                          "ruled re-run of nazjar, never beside it)")
    if cases == (SESSION,):
        return DUNGEON
    stimuli = tuple(STIMULI[c] for c in cases)
    scope = "; ".join({"ghursha": "R8 while Ghur'sha holds a member",
                       "nazjar": "Naz'jar's shields, adds, Shock Blast, mana and deaths",
                       "nazjar-held": "Naz'jar's shields, the party held whole"}[c] for c in cases)
    return dataclasses.replace(DUNGEON, sessions=(stimuli,), session_names=("-".join(cases),),
                               scope=f"diagnostic only: {scope}; no gate",
                               deadlines=tuple((s, NAZJAR_DEADLINE_S) for s in stimuli if s[0] == "nazjar"))


def _nz_kind(line: str) -> str | None:
    head = line.split(" ", 1)[0]
    if head == NZ_EVENT:
        m = re.search(r"(?:^|\s)event=(\S+)", line)
        if not m or m.group(1) not in EVENTS:
            raise gates.Malformed(f"{NZ_EVENT}: bad event")
        return f"nz_{m.group(1)}"
    return {ROSTER: "roster", BOT: "bot", NZ_BOSS: "nz_boss", NZ_PARTY: "nz_party", NZ_ADD: "nz_add"}.get(head)


def _before(ticks, ms, bot):
    """The member's line in the last sample at or before `ms`, or None."""
    found = None
    for t in ticks:
        if t["ms"] > ms:
            break
        found = t["party"].get(bot, found)
    return found


def _alive_before(ticks, ms, bot):
    """The member's line in the last sample strictly before `ms` with the member alive in it, or None: a death's line
    and its tick's sample share one ms, and the core zeroes a dead member's power."""
    found = None
    for t in ticks:
        if t["ms"] >= ms:
            break
        p = t["party"].get(bot)
        if p is not None and p["alive"]:
            found = p
    return found


def _shield_reading(s, ticks, actions, roster, end):
    """One shield by the registered readings 1-3, as corrected before any data and as ruled at review: its removal
    mode names the timer (expire), her next shield (cancel, with her next raise in its update: superseded; else her
    channel broke on a move: moved), the fight's end (cut) or her adds (default, after three add deaths since her
    raise, any wave, as her script counts them); held_ms cross-checks it; a timer's samples and trace name targeting
    or damage."""
    down = s["down"]
    end_ms = end["ms"] if end else None
    # still up at the end; with no end line either (a native failure, a truncated log), to the log's last sample
    stop = down["ms"] if down else end_ms if end_ms is not None else float("inf")
    names = {bot: name for bot, (name, _) in roster.items()}
    dps_bots = sorted(bot for bot, (_, role) in roster.items() if role == "d")
    pairs = on_add = 0
    dps = {names[bot]: dict(samples=0, forced_add=0, followed=0, forced_empty=0) for bot in dps_bots}
    for t in ticks:
        if not s["up_ms"] <= t["ms"] <= stop:
            continue
        adds = set(t["adds"])
        for bot, p in t["party"].items():
            b = t["bots"].get(bot)
            if p["role"] == "h" or not p["alive"] or b is None:
                continue
            pairs += 1
            on_add += b["ctarget"] in adds
            if p["role"] == "d" and bot in names:
                d = dps.setdefault(names[bot], dict(samples=0, forced_add=0, followed=0, forced_empty=0))
                d["samples"] += 1
                if b["forced"] in adds:
                    d["forced_add"] += 1
                    d["followed"] += b["ctarget"] == b["forced"]
                else:  # R8 named no add: nothing, or a unit that is not one of her adds
                    d["forced_empty"] += 1
    oks = {name: [a for who, a, result in actions if who == name and result == "OK"] for name in dps}
    deaths = len(s["add_deaths"])
    out = dict(shield=s["shield"], up_ms=s["up_ms"], down_ms=down["ms"] if down else None,
               held_ms=down["held_ms"] if down else None, adds_alive=down["adds_alive"] if down else None,
               wave_alive=down["wave_alive"] if down else None, mode=down["mode"] if down else None, tie=0,
               deaths_since_raise=deaths, add_deaths=s["add_deaths"], pairs=pairs,
               share=round(on_add / pairs, 4) if pairs else None, dps=dps,
               alternations={name: alternations(a) for name, a in oks.items()},
               actions={name: dict(Counter(a for a in acts if a != ATTACK)) for name, acts in oks.items()})
    if down is None:  # still up at the capture's end
        return out | dict(reading="inconclusive: cut")
    # her evade (the wipe, or her reset) takes the shield off by default and despawns her adds in the case's last
    # tick: removed this close before the end, or with no sample of hers after it. A deadline is not the fight's end.
    ended = end is not None and end["ending"] in ("wipe", "reset") and (
        0 <= end_ms - down["ms"] <= CUT_MS or not any(t["pos"] > s["down_at"] for t in ticks))
    if down["mode"] == "expire":
        out["tie"] = int(down["adds_alive"] == 0)  # the last add died on the tick it lapsed: the timer still won
        if down["held_ms"] < TIMER_MS:
            return out | dict(reading="error: shield", error="removed by expire before the timer")
    elif down["mode"] == "cancel":  # her next RaiseShield's interrupt, else a move of hers (ChannelInterruptFlags 8)
        return out | dict(reading="inconclusive: superseded" if s["raised_next"] else "inconclusive: moved")
    elif ended:
        return out | dict(reading="inconclusive: cut")
    elif down["mode"] == "default" and deaths >= SHIELD_ADDS:
        if down["held_ms"] >= TIMER_MS:
            return out | dict(reading="error: shield", error="its third add death only after the timer")
        return out | dict(reading="handled")
    else:
        return out | dict(reading="error: shield", error=f"removed by {down['mode']} after {deaths} add deaths "
                                                         "since her raise while the fight went on")
    if not pairs:
        return out | dict(reading="inconclusive: party")
    samples = sum(d["samples"] for d in dps.values())
    if not samples:  # the share would be the tank's alone and the sub-readings would read nothing
        return out | dict(reading="inconclusive: no dps samples")
    if 2 * on_add >= pairs:
        return out | dict(reading="inconclusive: level", cause="damage")
    if any(n >= FLICKERS for n in out["alternations"].values()):
        reading = "targeting: drop target"
    elif 2 * sum(d["forced_empty"] for d in dps.values()) >= samples:
        reading = "targeting: R8 named no add"
    else:
        reading = "targeting: R8 lost to another action"
    return out | dict(reading=reading, cause="targeting")


def _cast_events(seq) -> str | None:
    """I4: each Shock Blast has one outcome (done, cut, or failed at completion) before her next; each kick's cut has
    its kicker line and each kicker line a kick's cut; her cast bar shows Shock Blast exactly while a cast is open. What
    breaks one of these, or None. A cast still open at the end is allowed."""
    open_, kicks = False, 0
    for item in seq:
        if item[0] == "tick":
            if (item[1]["boss"]["casting"] == SHOCK_BLAST) != open_:
                return f"her cast bar at {item[1]['ms']} against the cast lines"
            continue
        _, kind, f = item
        if kind == "nz_shock_cast":
            if open_ or kicks:
                return f"a cast at {f['ms']} before the last one's outcome"
            open_ = True
        elif kind in ("nz_shock_done", "nz_shock_cut", "nz_shock_failed"):
            if not open_:
                return f"{kind[3:]} at {f['ms']} with no cast open"
            open_ = False
            kicks += kind == "nz_shock_cut" and f["kick"]
        elif kind == "nz_shock_kicked":
            if not kicks:
                return f"a kicker at {f['ms']} with no kick's cut"
            kicks -= 1
    return "a kick's cut with no kicker line" if kicks else None


def _shock(events, roster, deaths):
    """Reading 4: Shock Blast's casts, kicks by whom, completions, other cuts, failures at completion, and the
    completions on the tank in a row before its death. Each cast is read by its state at the death ms (the PM's ruling
    on Codex's P2): completed on the tank by then adds to the run; resolved by then any other way (kicked, cut, failed,
    done on another victim) resets it; still open then neither adds nor resets, and is counted apart with its cast ms;
    begun after the death, it is not read."""
    tank = next((bot for bot, (_, role) in sorted(roster.items()) if role == "t"), None)
    death = next((d["ms"] for d in deaths if d["bot"] == tank), None)
    kinds = [(kind, f) for kind, f in events
             if kind in ("nz_shock_cast", "nz_shock_kicked", "nz_shock_done", "nz_shock_cut", "nz_shock_failed")]
    casts = []  # each cast in order: its start ms, its outcome's ms (None while open), done on the tank
    for kind, f in kinds:
        if kind == "nz_shock_cast":
            casts.append(dict(start=f["ms"], end=None, landed=False))
        elif casts and casts[-1]["end"] is None and kind in ("nz_shock_done", "nz_shock_cut", "nz_shock_failed"):
            casts[-1].update(end=f["ms"], landed=kind == "nz_shock_done" and f["victim"] == tank)
    last = next((k for k, _ in reversed(kinds) if k != "nz_shock_kicked"), None)
    run = open_at_death = open_ms = None
    if death is not None:
        run = open_at_death = 0
        for c in casts:
            if c["start"] > death:  # begun after the death
                continue
            if c["end"] is None or c["end"] > death:  # in flight at the death
                open_at_death += 1
                open_ms = c["start"]
            else:
                run = run + 1 if c["landed"] else 0
    names = {bot: name for bot, (name, _) in roster.items()}
    return dict(casts=sum(k == "nz_shock_cast" for k, _ in kinds),
                kicked=sum(k == "nz_shock_kicked" for k, _ in kinds),
                completed=sum(k == "nz_shock_done" for k, _ in kinds),
                cut=sum(k == "nz_shock_cut" and not f["kick"] for k, f in kinds),
                failed=sum(k == "nz_shock_failed" for k, _ in kinds), open_at_end=int(last == "nz_shock_cast"),
                kicked_by=dict(Counter(names.get(f["by"], str(f["by"])) if f["by"] else "unnamed"
                                       for k, f in kinds if k == "nz_shock_kicked")),
                run_before_tank_death=run, open_at_death=open_at_death, open_at_death_cast_ms=open_ms,
                on_tank_within_3s_of_its_death=0 if death is None else sum(
                    1 for k, f in kinds if k == "nz_shock_done" and f["victim"] == tank
                    and death - SHOCK_BEFORE_DEATH_MS <= f["ms"] <= death))


def nazjar_readings(lines, held=False) -> dict:
    """The registered readings over one Naz'jar case's slice of Playerbots.log: per shield 1-3 (the held re-run reads
    only these), then Shock Blast, the healer's mana and the outcome; each that holds is listed."""
    roster: dict[int, tuple[str, str]] = {}
    ticks, events, seq, open_shield, roster_lines = [], [], [], None, 0
    actions: dict[int, list] = {}
    for line in lines:
        line = STAMP.sub("", line, count=1)
        kind = _nz_kind(line)
        if kind == "roster":
            r = parse(kind, line)
            roster[r["bot"]] = (r["name"], r["role"])
            roster_lines += 1
        elif kind == "nz_boss":
            b = parse(kind, line)
            ticks.append(dict(ms=b["ms"], pos=len(events), boss=b, party={}, adds={}, bots={}))
            seq.append(("tick", ticks[-1]))
        elif kind in ("nz_party", "nz_add", "bot"):
            if not ticks:
                raise gates.Malformed(f"{line.split(' ', 1)[0]}: no boss line before it")
            f = parse(kind, line)
            key = {"nz_party": "party", "nz_add": "adds", "bot": "bots"}[kind]
            ticks[-1][key][f["add"] if kind == "nz_add" else f["bot"]] = f
        elif kind is not None:
            f = parse(kind, line)
            events.append((kind, f))
            seq.append(("event", kind, f))
            if kind == "nz_shield_up":
                open_shield = f["shield"]
            elif kind == "nz_shield_down":
                open_shield = None
        elif open_shield is not None and (m := ACTION.match(line)):
            actions.setdefault(open_shield, []).append((m.group(1), m.group(2), m.group(3)))
    pull = next((f for k, f in events if k == "nz_pull"), None)
    end = next((f for k, f in reversed(events) if k == "nz_end"), None)
    deaths = [f for k, f in events if k == "nz_death"]
    # each shield from her raise (where her add counter restarts) to its down line, in log order: the hook lines carry
    # the tick before the adds', and are written first
    shields: dict[int, dict] = {}
    raises: list[int] = []  # each raise's place in the events, wave 1 first
    stray = False
    for i, (k, f) in enumerate(events):
        if k == "nz_shield_raise":
            stray = stray or f["wave"] != len(raises) + 1
            raises.append(i)
        elif k == "nz_shield_up":
            n = f["shield"]
            if n in shields or n != len(raises):  # the latest raise is its own
                stray = True
            else:
                shields[n] = dict(shield=n, up_ms=f["ms"], raise_at=raises[-1], down=None, down_at=None)
        elif k == "nz_shield_down" and f["shield"] in shields and shields[f["shield"]]["down"] is None:
            shields[f["shield"]] |= dict(down=f, down_at=i)
        elif k in ("nz_shield_down", "nz_add_died", "nz_add_despawned"):
            stray = stray or k == "nz_shield_down" or f["wave"] == 0
    for s in shields.values():
        stop = s["down_at"] if s["down_at"] is not None else len(events)
        s["add_deaths"] = [dict(add=f["add"], entry=f["entry"], wave=f["wave"], ms=f["ms"])
                           for i, (k, f) in enumerate(events) if k == "nz_add_died" and s["raise_at"] < i < stop]
        # her next raise in this shield's ending update: RaiseShield's interrupt cancels the channel, then it casts the
        # next, both in one map update (one ms), its hook line written before the shield lines
        s["raised_next"] = s["down"] is not None and any(
            i < s["down_at"] and events[i][1]["wave"] == s["shield"] + 1 and events[i][1]["ms"] == s["down"]["ms"]
            for i in raises)
    judged = [_shield_reading(s, ticks, actions.get(n, []), roster, end) for n, s in sorted(shields.items())]

    def covered(ms):
        return any(s["up_ms"] <= ms and (s["down"] is None or ms <= s["down"]["ms"]) for s in shields.values())
    silent = stray or any(t["boss"]["shield"] and not covered(t["ms"]) for t in ticks)
    holds = [f"shield {s['shield']}: {s['reading']}" + (" (tie=1)" if s["tie"] else "") for s in judged]
    healer = next((bot for bot, (_, role) in sorted(roster.items()) if role == "h"), None)
    names = {bot: name for bot, (name, _) in roster.items()}
    shock = mana = outcome = None
    if not held:
        shock = _shock(events, roster, deaths)
        if shock["run_before_tank_death"] is not None and shock["run_before_tank_death"] >= KICK_RUN:
            holds.append("kicks")

        def power(ms):
            p = _before(ticks, ms, healer)
            return p["power"] if p else None
        first = deaths[0] if deaths else None
        before = _alive_before(ticks, first["ms"], healer) if first else None
        mana = dict(shields=[dict(shield=s["shield"], up=power(s["up_ms"]),
                                  down=power(s["down"]["ms"]) if s["down"] else None)
                             for _, s in sorted(shields.items())],
                    first_death=before["power"] if before else None)
        if mana["first_death"] is not None and mana["first_death"] <= LOW_MANA:
            holds.append("mana")
        second = shields.get(2, {}).get("down")
        outcome = dict(ending=end["ending"] if end else None, first_death_ms=first["ms"] if first else None,
                       nazjar_hp_at_first_death=first["nazjar_hp"] if first else None,
                       after_second_shield=bool(first and second and first["ms"] > second["ms"]))
        if end:
            holds.append(f"outcome: {'kill' if end['ending'] == 'killed' else end['ending']}")
    errors = [s["reading"] for s in judged if s["reading"].startswith("error")]
    second_done = shields.get(2, {}).get("down") is not None
    roles = sorted(role for _, role in roster.values())
    cast_error = _cast_events(seq)
    rerun = False
    if pull is None:
        reading = "error: no pull"
    elif end is None:
        reading = "error: no end"
    elif roster_lines != 4 or roles != ["d", "d", "h", "t"]:
        reading = "error: roster"
    elif silent:
        reading = "error: shield events"
    elif cast_error:
        reading = "error: cast events"
    elif end["ending"] == "killed" and sum(s["down"] is not None for s in shields.values()) < 2:
        reading = "error: end"  # NazjarMayDie: she dies only once her second shield ended
    elif errors:
        reading = errors[0]
    elif not shields:
        reading = {"wipe": "inconclusive: level", "deadline": "inconclusive: deadline",
                   "reset": "inconclusive: reset"}.get(end["ending"], "inconclusive: no shield")
        rerun = not held and end["ending"] in ("wipe", "deadline")
    else:
        reading = "; ".join(holds)
        rerun = not held and end["ending"] == "deadline" and not second_done
    return dict(case="nazjar-held" if held else "nazjar", held=held, reading=reading, holds=holds,
                notes=["pulled early"] if pull and pull["early"] else [], rerun_allowed=rerun, samples=len(ticks),
                roster={str(k): list(v) for k, v in sorted(roster.items())},
                pull=dict(early=pull["early"], yd=pull["yd"]) if pull else None, shields=judged,
                superseded=sum(s["reading"] == "inconclusive: superseded" for s in judged),
                moved=sum(s["reading"] == "inconclusive: moved" for s in judged),
                despawned=sum(k == "nz_add_despawned" for k, _ in events), cast_error=cast_error,
                deaths=[dict(bot=names.get(d["bot"], str(d["bot"])), ms=d["ms"], nazjar_hp=d["nazjar_hp"])
                        for d in deaths],
                shock=shock, mana=mana, outcome=outcome)


def _read(label, chunk, ends):
    if label == SESSION:
        result = readings(chunk, ends)
    else:
        result = nazjar_readings(chunk, held=label == "nazjar-held")
    return result if result["samples"] else dict(result, reading="error: no samples")


def leeroy_refusal(layout) -> str | None:
    """Why the capture may not run on this realm's configs: mod-leeroy's group rez releases dead bots where it is on
    (GroupRezJob), which would end a case on party_member_lost. Leeroy.Enable defaults to on (compiled and in the
    .dist), so only an explicit false, in the core's own spellings, runs. A repeated key is refused outright: the
    core keeps a key's first value in a file (it trims each line), conf.parse its last."""
    path = Path(layout.configs) / LEEROY_CONF
    if not path.is_file():
        return f"{LEEROY_CONF} is missing, so Leeroy.Enable defaults to on and its group rez releases dead bots"
    text = path.read_text(encoding="utf-8", errors="replace")
    times = sum(1 for line in text.splitlines() if not line.lstrip().startswith("#")
                and (m := conf.KEY_LINE.match(line)) and m.group(2) == "Leeroy.Enable")
    if times > 1:
        return (f"{LEEROY_CONF} sets Leeroy.Enable {times} times: the core keeps the first, this check would read the "
                "last; keep one")
    value = conf.parse(text).get("Leeroy.Enable")
    if value is None or value.strip().lower() not in FALSE:
        return (f"{LEEROY_CONF} has Leeroy.Enable = {value!r}, not an explicit false: its group rez releases dead "
                "bots; provision a realm with mod-leeroy off")
    return None


def run(layout, cases=(SESSION,), log=print):
    """The capture's cases in one boot, each read from its own slice of the one Playerbots.log, keyed by case."""
    cases = tuple(cases)
    d = dungeon(cases)
    if getattr(layout, "rules_overlay", None) != trace.OVERLAY:
        raise LayoutError(f"the R8 capture runs under the {trace.OVERLAY} overlay: name it in the layout's "
                          "rules_overlay, then provision --configs-only")
    if not trace.on(layout):
        raise LayoutError(f"the configs do not carry {trace.OVERLAY}'s trace keys: provision --configs-only first")
    if why := leeroy_refusal(layout):
        raise LayoutError(f"the capture refuses this realm: {why}")
    report = run_dungeon(layout, d, log)
    out = Path(report["out"])
    session = d.session_names[0]
    path, server = out / session / "Playerbots.log", out / session / "Server.log"
    found: dict[str, dict] = {}
    if not path.is_file():
        found = {c: dict(reading="error: no log", windows=[]) for c in cases}
    else:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            ends = server.read_text(encoding="utf-8", errors="replace").splitlines() if server.is_file() else []
            slices = split(lines)
        except (OSError, ValueError) as error:
            reason = "malformed" if isinstance(error, gates.Malformed) else "unreadable"
            slices, found = [], {c: dict(reading=f"error: {reason}", error=f"{type(error).__name__}: {error}",
                                         windows=[]) for c in cases}
        by_case: dict[str, list] = {}
        for case, held, chunk in slices:
            by_case.setdefault("nazjar-held" if case == "nazjar" and held else case, []).append(chunk)
        for c in cases:
            if c in found:
                continue
            chunks = by_case.get(c, [])
            if len(chunks) != 1:
                found[c] = dict(reading="error: no case line" if not chunks else "error: malformed",
                                error="" if not chunks else f"{c}: {len(chunks)} case lines", windows=[])
                continue
            try:
                found[c] = _read(c, chunks[0], ends)
            except ValueError as error:
                reason = "malformed" if isinstance(error, gates.Malformed) else "unreadable"
                found[c] = dict(reading=f"error: {reason}", error=f"{type(error).__name__}: {error}", windows=[])
    (out / "readings.json").write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8")
    report["readings"] = found
    failed = [f"{c}: {r['reading']}" for c, r in found.items() if r["reading"].startswith("error")]
    if failed:  # the instrument failed: no reading, and no re-run would read it (M2)
        report["ok"] = False
        report["error"] = report.get("error") or f"the capture's readings: {'; '.join(failed)}"
    # A freed member the party killed or was still on, or a release nobody read, or none read to its end: back to the
    # PM, never a clean run (2026-12-24).
    refused = [f"{c}: {r['after']}" for c, r in found.items() if "accepted" in r and r["accepted"] is not True]
    if refused:
        report["ok"] = False
        report["error"] = report.get("error") or f"the capture after its releases: {'; '.join(refused)}"
    # run_dungeon saved its report before the readings: the saved one is the one returned (Codex on #728)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
