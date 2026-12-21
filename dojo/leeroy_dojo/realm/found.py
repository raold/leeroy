"""The level 90 foundation's in-world checks (brc-dojo-gate section 2b, registered 2026-12-20): F4 in world, F6, F7,
F8, F9's in-world half and F10. Inputs: the lines `dojo found` writes to Server.log, and for F8 the regear job's events as
the fake mind received them. Fields are `key=value`, typed as in brc (count, flag, rate):

    dojo_found_regen guid=<count> class=<count> level=<count> spirit=<rate> intellect=<rate> regen=<rate>
                     interrupted=<rate> interrupt_pct=<count>
        one at 83 and one at 84, the same mage (class 8, one guid) in one world tick: the core's two mana regen fields
        and the share of the Spirit-based part that goes on in combat (Player::UpdateManaRegen)
    dojo_found_equip guid=<count> level=<count> item=<count> required=<count> error=<count> equipped=<flag>
        one at 85 and one at 80, the same character and the same required-85 item: CanEquipItem's result (0 fits, 1
        too low a level), and whether it ended up equipped
    dojo_found_lift guid=<count> from=<count> to=<count> journal=<flag> items=<count> items_same=<flag>
                    talents=<count> talents_same=<flag> guild_same=<flag> map_same=<flag> moved=<rate>
        the member the follow rule lifted: its journal row, and before against after (equipped item guids, talent
        spells, guild id, map, yards moved). The after shot is taken 15 s after the level changed (the stimulus's
        settle time): playerbots answers a level-up with its upkeep on a later AI update, after a far teleport's
        2-5 s hold
    dojo_found_regear guid=<count> level=<count> items_same=<flag> mail_same=<flag>
        after the regear job ended: the member's level, and whether its equipment and mail are unchanged
    dojo_found_arena level=<count> type=<count> queued=<flag> bracket=<count>
        one per level and arena type (2, 3 and 5) signed up
    dojo_found_charter step=<buy|sign|offer|invite> path=<client|bot> level=<count> effect=<flag> too_low=<flag>
                       cap=<count>
        one per arena charter packet: client, the way a client's packet is handled (the packet scripts, then the
        core's handler); bot, queued on a bot's session for playerbots to run. level is the level the handler checks
        (the buyer's and the signer's own, the offered and the invited player's); effect, that it did what the packet
        asks; too_low, that the core answered ERR_ARENA_TEAM_TARGET_TOO_LOW_S; cap, MaxPlayerLevel read right after

The bars:
    F4  the Spirit-based part, (regen - interrupted) x 100 / (100 - interrupt_pct), per sqrt(intellect) x spirit is
        the same at 83 and 84 (relative 1e-4, re-registered 2026-12-20 from 1e-6: the fields are float32, whose
        rounding moves the rebuilt rate by up to a few 1e-6, while a step in gtRegenMPPerSpt moves it by 1e-3 or more).
        Out of combat that is the regen the core gives the same Spirit and Intellect; mp5 and the in-combat share are
        taken out exactly.
    F6  at 85 it fits (error 0) and is equipped; at 80 it is refused for its level (error 1) and not equipped
    F7  lifted 80 to 85 by the follow rule (its journal row), keeping every equipped item guid, talent spell, the
        guild and the map, moved at most 1 yd
    F8  a gear_up job event skips the level-81 member as above_80, and its equipment and mail are unchanged
    F9  for each arena type, 2, 3 and 5, at 80 and 85: both queued, in the same bracket (a type missing, or one not
        among them, is no data)
    F10 exactly six charter lines: buy, sign, offer and invite on the client path at 85 with effect and no too_low; buy
        on the client path at 79 with too_low and no effect; sign on the bot path at 85 with effect and no too_low;
        and every cap 90

A check without its data is "no data", never a pass: a missing, repeated or malformed line, the wrong levels,
two characters where the check needs one, nothing to keep, a zero rate. Verdicts carry ids and counts only, never a log line's text or an event's own words."""

from __future__ import annotations

import math

from .brc import Gate, Malformed, _raw, _typed

REGEN = {"guid": "count", "class": "count", "level": "count", "spirit": "rate", "intellect": "rate", "regen": "rate",
         "interrupted": "rate", "interrupt_pct": "count"}
EQUIP = {"guid": "count", "level": "count", "item": "count", "required": "count", "error": "count", "equipped": "flag"}
LIFT = {"guid": "count", "from": "count", "to": "count", "journal": "flag", "items": "count", "items_same": "flag",
        "talents": "count", "talents_same": "flag", "guild_same": "flag", "map_same": "flag", "moved": "rate"}
REGEAR = {"guid": "count", "level": "count", "items_same": "flag", "mail_same": "flag"}
ARENA = {"level": "count", "type": "count", "queued": "flag", "bracket": "count"}
CHARTER = {"step": ("buy", "sign", "offer", "invite"), "path": ("client", "bot"), "level": "count", "effect": "flag",
           "too_low": "flag", "cap": "count"}
# (step, path, level) -> (effect, too_low) the check needs
CHARTER_BARS = {("buy", "client", 85): (1, 0), ("sign", "client", 85): (1, 0), ("offer", "client", 85): (1, 0),
                ("invite", "client", 85): (1, 0), ("buy", "client", 79): (0, 1), ("sign", "bot", 85): (1, 0)}
CHARTER_CAP = 90
MAGE, RATE_TOLERANCE, MOVED_YD = 8, 1e-4, 1.0
ARENA_TYPES = {2, 3, 5}
EQUIP_OK, EQUIP_LEVEL = 0, 1  # the core's EQUIP_ERR_OK and EQUIP_ERR_CANT_EQUIP_LEVEL_I


def _rows(lines, tag: str, schema: dict) -> list[dict]:
    return [_typed(raw, schema, tag) for raw in _raw(lines, tag)]


def _one(rows: list[dict], tag: str) -> dict:
    if len(rows) != 1:
        raise Malformed(f"{tag}: {len(rows)} lines, the check needs 1")
    return rows[0]


def _by_level(rows: list[dict], tag: str, levels: set[int]) -> dict[int, dict]:
    by = {}
    for r in rows:
        if r["level"] in by:
            raise Malformed(f"{tag}: level {r['level']} twice")
        by[r["level"]] = r
    if set(by) != levels:
        have = ", ".join(str(level) for level in sorted(by)) or "none"
        raise Malformed(f"{tag}: levels {have}, the check needs {' and '.join(str(n) for n in sorted(levels))}")
    return by


def _regen(lines, events) -> Gate:
    tag = "dojo_found_regen"
    by = _by_level(_rows(lines, tag, REGEN), tag, {83, 84})
    if by[83]["guid"] != by[84]["guid"]:
        raise Malformed(f"{tag}: 83 and 84 are not the same character")
    rates = {}
    for level, r in by.items():
        if r["class"] != MAGE:
            raise Malformed(f"{tag}: level {level} is class {r['class']}, not a mage")
        if r["interrupt_pct"] >= 100:
            raise Malformed(f"{tag}: level {level} keeps all of it in combat, so the Spirit part cannot be separated")
        part = (r["regen"] - r["interrupted"]) * 100 / (100 - r["interrupt_pct"])
        if r["spirit"] <= 0 or r["intellect"] <= 0 or part <= 0:
            raise Malformed(f"{tag}: level {level} has no Spirit, Intellect or Spirit-based regen")
        rates[level] = part / (math.sqrt(r["intellect"]) * r["spirit"])
    same = math.isclose(rates[83], rates[84], rel_tol=RATE_TOLERANCE)
    return Gate("F4", "pass" if same else "fail", f"rate per Spirit at 83 {rates[83]:.6f}, at 84 {rates[84]:.6f}")


def _equip(lines, events) -> Gate:
    tag = "dojo_found_equip"
    by = _by_level(_rows(lines, tag, EQUIP), tag, {80, 85})
    high, low = by[85], by[80]
    if high["guid"] != low["guid"]:
        raise Malformed(f"{tag}: 85 and 80 are not the same character")
    if high["item"] != low["item"] or high["required"] != 85 or low["required"] != 85:
        raise Malformed(f"{tag}: not the same item requiring level 85")
    fits = high["error"] == EQUIP_OK and high["equipped"] == 1
    refused = low["error"] == EQUIP_LEVEL and low["equipped"] == 0
    return Gate("F6", "pass" if fits and refused else "fail",
                f"item {high['item']}: at 85 error {high['error']} equipped {high['equipped']}; "
                f"at 80 error {low['error']} equipped {low['equipped']}")


def _lift(lines, events) -> Gate:
    tag = "dojo_found_lift"
    r = _one(_rows(lines, tag, LIFT), tag)
    if r["from"] != 80 or r["to"] != 85:
        raise Malformed(f"{tag}: from {r['from']} to {r['to']}, the check needs 80 to 85")
    if r["items"] < 1 or r["talents"] < 1:
        raise Malformed(f"{tag}: nothing to keep ({r['items']} items, {r['talents']} talent spells)")
    kept = (r["journal"] and r["items_same"] and r["talents_same"] and r["guild_same"] and r["map_same"]
            and r["moved"] <= MOVED_YD)
    return Gate("F7", "pass" if kept else "fail",
                f"guid {r['guid']} 80 to 85: journal {r['journal']}, {r['items']} items same {r['items_same']}, "
                f"{r['talents']} talent spells same {r['talents_same']}, guild same {r['guild_same']}, "
                f"map same {r['map_same']}, moved {r['moved']:.2f} yd")


def _regear(lines, events) -> Gate:
    tag = "dojo_found_regear"
    r = _one(_rows(lines, tag, REGEAR), tag)
    guid = r["guid"]
    if r["level"] != 81:
        raise Malformed(f"{tag}: the member is level {r['level']}, the check needs 81")

    def skips(event):
        return [s for s in event.get("skipped") or [] if isinstance(s, dict) and s.get("guid") == guid]

    named = [e for e in events if isinstance(e, dict) and e.get("kind") == "gear_up"
             and (guid in (e.get("guids") or []) or skips(e))]
    if not named:
        raise Malformed(f"no gear_up event names guid {guid}")
    above = any(s.get("reason") == "above_80" for e in named for s in skips(e))
    ok = above and r["items_same"] and r["mail_same"]
    return Gate("F8", "pass" if ok else "fail",
                f"guid {guid} at 81: skipped above_80 {int(above)}, items same {r['items_same']}, "
                f"mail same {r['mail_same']}")


def _arena(lines, events) -> Gate:
    tag = "dojo_found_arena"
    types: dict[int, dict[int, dict]] = {}
    for r in _rows(lines, tag, ARENA):
        seen = types.setdefault(r["type"], {})
        if r["level"] in seen:
            raise Malformed(f"{tag}: type {r['type']} level {r['level']} twice")
        seen[r["level"]] = r
    if set(types) != ARENA_TYPES:
        have = ", ".join(str(kind) for kind in sorted(types)) or "none"
        raise Malformed(f"{tag}: types {have}, the check needs 2, 3 and 5")
    parts, ok = [], True
    for kind in sorted(types):
        if not {80, 85} <= set(types[kind]):
            raise Malformed(f"{tag}: type {kind} lacks level 80 or 85")
        low, high = types[kind][80], types[kind][85]
        ok = ok and low["queued"] == 1 and high["queued"] == 1 and low["bracket"] == high["bracket"]
        parts.append(f"type {kind}: 80 in bracket {low['bracket']}, 85 in bracket {high['bracket']} "
                     f"(queued {low['queued']}/{high['queued']})")
    return Gate("F9", "pass" if ok else "fail", "; ".join(parts))


def _charter(lines, events) -> Gate:
    tag = "dojo_found_charter"
    seen: dict[tuple, dict] = {}
    for r in _rows(lines, tag, CHARTER):
        key = (r["step"], r["path"], r["level"])
        if key not in CHARTER_BARS:
            raise Malformed(f"{tag}: {r['step']} on the {r['path']} path at {r['level']} is not a registered line")
        if key in seen:
            raise Malformed(f"{tag}: {r['step']} on the {r['path']} path at {r['level']} twice")
        seen[key] = r
    missing = [k for k in CHARTER_BARS if k not in seen]
    if missing:
        step, path, level = missing[0]
        raise Malformed(f"{tag}: no {step} on the {path} path at {level} ({len(missing)} of 6 lines missing)")
    wrong = [k for k, (effect, too_low) in CHARTER_BARS.items()
             if (seen[k]["effect"], seen[k]["too_low"]) != (effect, too_low) or seen[k]["cap"] != CHARTER_CAP]
    parts = [f"{step} {path} {level}: effect {seen[(step, path, level)]['effect']} too_low "
             f"{seen[(step, path, level)]['too_low']} cap {seen[(step, path, level)]['cap']}"
             for step, path, level in CHARTER_BARS]
    return Gate("F10", "fail" if wrong else "pass", "; ".join(parts))


CHECKS = (("F4", _regen), ("F6", _equip), ("F7", _lift), ("F8", _regear), ("F9", _arena), ("F10", _charter))


def judge(lines: list[str], events: list) -> list[Gate]:
    out = []
    for name, check in CHECKS:
        try:
            out.append(check(lines, events))
        except Malformed as e:
            out.append(Gate(name, "no data", str(e)))
    return out
