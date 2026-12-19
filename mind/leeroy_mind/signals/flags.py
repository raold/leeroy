"""His "that read like a bot" flags: a member line he marked (a Discord reaction, or the game
`.bot` command). Stored only in owner_flag, never in game_event or chat_line, so no flag can
reach an awareness card or a prompt. Ids, counts and codes only; the reads give no text."""

BOT_EMOJI = frozenset({"🤖"})
ANY_WINDOW_S = 120.0
NAMED_WINDOW_S = 600.0
# Game rooms he reads whenever he is online (he is the guild master, so officer too). Party and
# raid lines count only from a member of his group at the time (his latest `group` event), which
# keeps out a line relayed from another group. Say, yell and voice have no reliable range data,
# so they never match.
SEEN_CHANNELS = ("guild", "officer")
GROUP_CHANNELS = ("party", "raid", "raid_warning")


def flag(conn, *, ref: str, guid: int, family: str, source: str, now: float) -> bool:
    """True when the flag is new (a repeat of the same line changes nothing)."""
    return conn.execute(
        "INSERT OR IGNORE INTO owner_flag(ts, ref, guid, family, source) VALUES (?,?,?,?,?)",
        (now, ref, guid, family, source)).rowcount == 1


def unflag(conn, *, ref: str) -> bool:
    return conn.execute("DELETE FROM owner_flag WHERE ref = ?", (ref,)).rowcount == 1


def unmatched(conn, *, source: str, now: float, guid: int = 0) -> None:
    """Counted once per (ts, guid, source): a backlog replay of the same event adds nothing."""
    conn.execute("INSERT OR IGNORE INTO owner_flag_unmatched(ts, guid, source) VALUES (?,?,?)",
                 (now, guid, source))


def game_target(conn, *, human: int, guid: int, now: float) -> tuple[str, int, str] | None:
    """The member line a game flag at `now` marks: (ref, guid, family), or None. With a name
    (guid > 0) her newest line he saw in the last NAMED_WINDOW_S; without, the newest line of
    any member he saw in the last ANY_WINDOW_S. He saw a whisper to him, or a guild, party or
    raid line said while he was online (a session) that had readers."""
    if guid < 0:
        raise ValueError("owner_flag_guid_invalid")
    window = NAMED_WINDOW_S if guid > 0 else ANY_WINDOW_S
    marks = ",".join("?" * len(SEEN_CHANNELS))
    groups = ",".join("?" * len(GROUP_CHANNELS))
    row = conn.execute(
        "SELECT l.id, l.from_guid, l.channel FROM chat_line l WHERE l.ts BETWEEN ? AND ? "
        "AND l.from_guid > 0 AND l.from_guid != ? AND l.origin != 'human' "
        "AND (? <= 0 OR l.from_guid = ?) "
        f"AND ((l.channel = 'whisper' AND l.to_guid = ?) OR (l.channel IN ({marks}) "
        "AND l.audience IS NOT NULL AND l.audience != '[]') "
        f"OR (l.channel IN ({groups}) AND l.audience IS NOT NULL AND l.audience != '[]' "
        "AND l.from_guid IN (SELECT j.value FROM json_each((SELECT g.payload FROM game_event g "
        "WHERE g.type = 'group' AND g.ts <= l.ts AND json_valid(g.payload) "
        "ORDER BY g.ts DESC, g.id DESC LIMIT 1), '$.members') j))) "
        "AND EXISTS (SELECT 1 FROM session s WHERE s.started <= l.ts AND (s.ended IS NULL OR s.ended >= l.ts)) "
        "ORDER BY l.ts DESC, l.id DESC LIMIT 1",
        (now - window, now, human, guid, guid, human, *SEEN_CHANNELS, *GROUP_CHANNELS)).fetchone()
    if row is None:
        return None
    return f"c:{row[0]}", row[1], "private" if row[2] == "whisper" else "game"


def flags(conn, *, start: float, end: float) -> list[dict]:
    rows = conn.execute("SELECT ref, guid, family, source, ts FROM owner_flag "
                        "WHERE ts >= ? AND ts < ? ORDER BY ts, id", (start, end)).fetchall()
    return [dict(zip(("ref", "guid", "family", "source", "ts"), tuple(r))) for r in rows]


def unmatched_count(conn, *, start: float, end: float) -> int:
    return conn.execute("SELECT count(*) FROM owner_flag_unmatched WHERE ts >= ? AND ts < ?",
                        (start, end)).fetchone()[0]


def flagged_messages(conn, ids) -> set[int]:
    """Which of these Discord message ids he has flagged (for his console only)."""
    ids = list(ids)
    if not ids or not conn.execute("SELECT 1 FROM sqlite_master WHERE name='owner_flag'").fetchone():
        return set()
    refs = {f"d:{i}": i for i in ids}
    rows = conn.execute(f"SELECT ref FROM owner_flag WHERE ref IN ({','.join('?' * len(refs))})",
                        list(refs)).fetchall()
    return {refs[r[0]] for r in rows}
