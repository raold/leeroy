"""What a dungeon gate's group really wears (PM 2026-12-25). Until then the runners sent a plan's item level without a
quality, the server allowed blue at most, and every group wore item level 196 whatever its set named.

dungeon-clear logs a run's five characters out, which saves them, just before it writes the run's record; the saves
land in the background. So a character's gear is this run's once the database shows it logged out and saved within
SAVED_WITHIN_S of the run's end: before that it is what it wore in an earlier run, and after another login it may be a
later one's."""

from __future__ import annotations

import subprocess
import time

from . import mysql

QUALITY, QUALITY_ID = "epic", 4  # the plan's word, and the record's gearQuality
GROUP_BELOW, MEMBER_BELOW = 15, 30  # how far under the expected item level a group's average and a member may be
PARTY = 5
WAIT_S, POLL_S = 60, 2
SAVED_WITHIN_S = 120
SLOTS = tuple(slot for slot in range(18) if slot != 3)  # what counts for an item level: no shirt (3), no tabard (18)
MAIN_HAND, OFF_HAND, TWO_HANDER = 15, 16, 17  # two slots, and an InventoryType


class Unread(Exception):
    """What a run's group wore cannot be read."""


def _party(record: dict) -> tuple[list[int], int]:
    """The record's characters and the run's end, in seconds."""
    comp = record.get("comp")
    guids = [m.get("guid") for m in comp if isinstance(m, dict)] if isinstance(comp, list) else []
    guids = [guid for guid in guids if type(guid) is int]
    if len(guids) != PARTY or len(set(guids)) != PARTY:
        raise Unread(f"its record names {len(set(guids))} characters by GUID, not {PARTY}")
    if type(ended := record.get("endedAtMs")) is not int:
        raise Unread("its record names no end")
    return guids, ended // 1000


def _rows(layout, guids: list[int]) -> list[list[str]]:
    """One row per worn item, or one without an item for a character that wears none: a single SELECT, so all of it is
    from the same moment."""
    world = layout.schemas["world"]
    return mysql.Client(layout, layout.server.root_cnf).query(
        "SELECT c.guid, c.online, c.logout_time, i.slot, t.ItemLevel, t.InventoryType, n.itemEntry FROM characters c "
        "LEFT JOIN character_inventory i ON i.guid = c.guid AND i.bag = 0 AND i.slot < 18 AND i.slot <> 3 "
        "LEFT JOIN item_instance n ON n.guid = i.item "
        f"LEFT JOIN `{world}`.item_template t ON t.entry = n.itemEntry "
        f"WHERE c.guid IN ({', '.join(map(str, guids))})", layout.schemas["characters"])


def _member(guid: int, items: dict[int, tuple[int, int]]) -> dict:
    """An empty slot counts as 0, but for the off-hand beside a two-hander."""
    free = OFF_HAND not in items and items.get(MAIN_HAND, (0, 0))[1] == TWO_HANDER
    slots = [slot for slot in SLOTS if slot != OFF_HAND or not free]
    return dict(guid=guid, average=round(sum(items[s][0] for s in slots if s in items) / len(slots), 1),
                empty=sum(slot not in items for slot in slots))


def _read(layout, guids: list[int], ended: int) -> dict:
    found = {guid: [] for guid in guids}
    for guid, *row in _rows(layout, guids):
        found[int(guid)].append(row)
    for left, why in ((sum(not rows for rows in found.values()), "missing"),
                      (sum(any(row[0] != "0" for row in rows) for rows in found.values()), "still online"),
                      (sum(any(abs(int(row[1]) - ended) > SAVED_WITHIN_S for row in rows) for rows in found.values()),
                       "saved at another time than the run's end")):
        if left:
            raise Unread(f"{left} of its {PARTY} characters {why}")
    items = {guid: [row[2:] for row in rows if row[2] != "NULL"] for guid, rows in found.items()}
    if any("NULL" in item for worn in items.values() for item in worn):
        raise Unread("an item without an item level")
    members = [_member(guid, {int(slot): (int(level), int(kind)) for slot, level, kind, _ in items[guid]})
               for guid in guids]
    averages = [member["average"] for member in members]
    return dict(average=round(sum(averages) / PARTY, 1), lowest=min(averages), members=members)


def worn(layout, record: dict, cap: int) -> dict:
    """The group's average item level, its lowest member's, and each member's with its empty slots, once the run's saves
    have landed; Unread if they have not within WAIT_S, or nothing can tell."""
    guids, ended = _party(record)
    until = time.monotonic() + WAIT_S
    while True:
        try:
            return _read(layout, guids, ended)
        except Unread as error:
            why = str(error)
        except (mysql.MysqlError, OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
            why = f"the database gave no reading ({type(error).__name__})"
        if time.monotonic() >= until:
            raise Unread(f"{why}, {WAIT_S} s after its record")
        time.sleep(POLL_S)


def fault(reading: dict, cap: int, expected: int) -> str | None:
    """Why the group was not dressed as its set asks, or None."""
    average, lowest = reading["average"], reading["lowest"]
    if average > cap:
        return f"its group's gear: average {average}, above the cap of {cap}"
    if average < expected - GROUP_BELOW:
        return f"its group's gear: average {average}, more than {GROUP_BELOW} below the {expected} its set expects"
    if lowest < expected - MEMBER_BELOW:
        return (f"its group's gear: average {average}, lowest member {lowest}, more than {MEMBER_BELOW} below the "
                f"{expected} its set expects")
    return None


def checked(layout, record: dict, cap: int, expected: int) -> tuple[dict | None, str | None]:
    """What the group wore, and why its run is a harness fault, or None."""
    try:
        reading = worn(layout, record, cap)
    except Unread as error:
        return None, f"what its group wore can't be read: {error}"
    return reading, fault(reading, cap, expected)


def refuse_older(state: dict) -> str | None:
    """Why a run folder takes no new run, or None: one that names no quality began in blue gear, before 2026-12-25."""
    if state.get("quality") == QUALITY:
        return None
    return (f"it began before its plans asked for quality={QUALITY}, with its groups at item level 196; start a new "
            "one (what it holds is still judged and read)")
