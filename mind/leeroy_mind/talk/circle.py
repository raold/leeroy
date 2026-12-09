"""His close circle (human-likeness round 1, owner ruling "a few close ones"): the few cast members
he talks to privately the most. Member-opened whispers and DMs come only from them: the live mind
installs a CircleCache ([talk] close_circle, TalkEngine) that the WhisperPlanner reads for every
unprompted whisper and DM opener; the nightly speech panel measures how many do
(turing/speech_panel.py). Read only."""
import logging
import sqlite3
from typing import Callable

log = logging.getLogger("leeroy_mind")

CIRCLE_N = 8   # the circle's size ([talk] close_circle's default)
DAYS = 14      # how far back his private lines are counted
CIRCLE_REFRESH_S = 600.0  # the live circle is read again this often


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


class CircleCache:
    """His close circle for the live mind: close_circle over the store's connection, at most `n`
    members, read again once CIRCLE_REFRESH_S has passed since the last read. members() is None
    (no circle: anyone may open, as before round 1) when `n` is 0, his guid (`human()`) is not
    known yet or no cast is stored yet (cast_member empty). A database error keeps the circle it
    had (none before its first read), logged `talk_circle_failed` with its code; a new circle is
    logged `talk_circle` with its size only."""

    def __init__(self, store, human: Callable[[], int], n: int):
        self.store, self.human, self.n = store, human, n
        self._at: float | None = None
        self._members: frozenset[int] | None = None

    def members(self, now: float) -> frozenset[int] | None:
        if self.n <= 0:
            return None
        if self._at is not None and now - self._at < CIRCLE_REFRESH_S:
            return self._members
        human = self.human()
        if human <= 0:
            return None
        self._at = now
        try:
            ring = frozenset(close_circle(self.store.conn, human=human, n=self.n, now=now)) or None
        except sqlite3.Error as e:
            from leeroy_mind.storage.db import error_code
            log.warning("talk_circle_failed: code=%s", error_code(e))
            return self._members
        if ring is not None and ring != self._members:
            log.info("talk_circle: size=%d", len(ring))
        self._members = ring
        return ring


_CACHE: CircleCache | None = None  # the running mind's circle (TalkEngine), process-wide


def install(cache: CircleCache | None) -> None:
    """The circle every WhisperPlanner reads from now on (None: no circle)."""
    global _CACHE
    _CACHE = cache


def current(now: float) -> frozenset[int] | None:
    """The installed circle's members now; None with none installed (anyone may open)."""
    return None if _CACHE is None else _CACHE.members(now)
