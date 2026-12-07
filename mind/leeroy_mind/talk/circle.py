"""His close circle (human-likeness round 1, owner ruling "a few close ones"): the few cast members
he talks to privately the most. Member-opened whispers and DMs are meant to come mostly from them;
the nightly speech panel measures how many do (turing/speech_panel.py). Read only."""
import sqlite3

CIRCLE_N = 8   # the circle's size
DAYS = 14      # how far back his private lines are counted


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (table,)).fetchone() is not None


def close_circle(conn: sqlite3.Connection, *, human: int, n: int, now: float,
                 days: int = DAYS) -> tuple[int, ...]:
    """At most `n` cast members, ranked by his private lines to each in the `days` before `now`
    (his whispers to her, his posts in `dm:<guid>`), then by her affinity toward him, then by
    guid."""
    if n <= 0 or not _has(conn, "cast_member"):
        return ()
    since = now - days * 86400
    lines: dict[int, int] = {}
    if _has(conn, "chat_line"):
        for guid, count in conn.execute(
                "SELECT to_guid, count(*) FROM chat_line WHERE channel='whisper' "
                "AND origin='human' AND from_guid=? AND ts >= ? AND ts <= ? GROUP BY to_guid",
                (human, since, now)):
            lines[guid] = lines.get(guid, 0) + count
    if _has(conn, "discord_message"):
        for channel, count in conn.execute(
                "SELECT channel, count(*) FROM discord_message WHERE origin='human' AND author=? "
                "AND channel LIKE 'dm:%' AND deleted IS NULL AND ts >= ? AND ts <= ? "
                "GROUP BY channel", (human, since, now)):
            if channel[3:].isdigit():
                guid = int(channel[3:])
                lines[guid] = lines.get(guid, 0) + count
    affinity: dict[int, float] = {}
    if _has(conn, "relationship"):
        affinity = {a: v or 0.0 for a, v in conn.execute(
            "SELECT a, affinity FROM relationship WHERE b=? AND a != b", (human,))}
    cast = [g for (g,) in conn.execute("SELECT guid FROM cast_member WHERE guid != ?", (human,))]
    cast.sort(key=lambda g: (-lines.get(g, 0), -affinity.get(g, 0.0), g))
    return tuple(cast[:n])
