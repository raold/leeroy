"""mind-data/telemetry/move.db: the owner movement tap's samples, apart from mind.db (README.md).

Made on demand at the first batch, with its own small schema and version (PRAGMA user_version),
outside mind.db's migration chain. Nothing is ever pruned: it is his own data, about 1-2 MB an hour
of his play. One row a sample, in the units native sends, and one row a batch."""
import math
import sqlite3
from pathlib import Path

from .protocol import COLUMNS, MOVING, PACKET, TAXI

SCHEMA_VERSION = 1
GAP_MS = 5000   # a longer silence is not covered time: he was away, offline or the tap was off
STEP_MS = 1000  # turn rate and speed come from his packets at most this far apart
_CLIENT_WRAP = 1 << 32  # his client's ms counter is 32 bits
TABLES = frozenset({"batch", "sample"})
WRITE_TIMEOUT_S = 0.5  # the mind writes on its event loop: a locked file fails the batch, never stalls it
_SCHEMA = """
CREATE TABLE batch (
    id       INTEGER PRIMARY KEY,
    received INTEGER NOT NULL,   -- the mind's Unix ms when it arrived
    ts       INTEGER NOT NULL,   -- native's event ts, Unix ms
    guid     INTEGER NOT NULL,   -- his character (Leeroy.HumanGuid)
    seq      INTEGER NOT NULL,   -- 1, 2, ... per worldserver process
    hz       INTEGER NOT NULL,   -- Leeroy.OwnerMove.Hz then
    samples  INTEGER NOT NULL,
    dropped  INTEGER NOT NULL    -- kept natively that did not fit in a batch
);
CREATE TABLE sample (
    batch        INTEGER NOT NULL REFERENCES batch(id),
    t            INTEGER NOT NULL,   -- server Unix ms
    guid         INTEGER NOT NULL,
    ct           INTEGER NOT NULL,   -- his client's own ms of a movement packet; 0: a world-tick read
    map          INTEGER NOT NULL,
    x            INTEGER NOT NULL,   -- centi-yards
    y            INTEGER NOT NULL,
    z            INTEGER NOT NULL,
    o            INTEGER NOT NULL,   -- milliradians, 0..6283
    f            INTEGER NOT NULL,   -- flag bits (protocol.py)
    speed        INTEGER NOT NULL,   -- his run speed, centi-yards a second
    target       INTEGER NOT NULL,   -- his target's guid counter, 0 for none
    target_entry INTEGER NOT NULL,   -- its creature entry, 0 for a player or none
    spell        INTEGER NOT NULL    -- the spell he is casting, 0 for none
);
CREATE INDEX sample_t ON sample(t);
"""
_INSERT = f"INSERT INTO sample(batch,guid,{','.join(COLUMNS)}) VALUES ({','.join('?' * (len(COLUMNS) + 2))})"


class MoveDbError(Exception):
    pass


def path_for(data_dir) -> Path:
    return Path(data_dir) / "telemetry" / "move.db"


def open_db(path) -> sqlite3.Connection:
    """move.db for writing, made with its schema when new; a newer schema is refused."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=WRITE_TIMEOUT_S)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise MoveDbError(f"move.db schema {version} is newer than this code's {SCHEMA_VERSION}")
        if version == 0:
            conn.executescript(f"BEGIN;{_SCHEMA}PRAGMA user_version={SCHEMA_VERSION};COMMIT;")
        return conn
    except BaseException:
        conn.close()
        raise


def open_read(path) -> sqlite3.Connection:
    return sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)


def schema_problem(conn: sqlite3.Connection) -> str | None:
    """Why this file is not a move.db this code reads, in words; None when it is."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        return f"move.db schema {version} is newer than {SCHEMA_VERSION}: update the mind"
    names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if version != SCHEMA_VERSION or not TABLES <= names:
        return "the file has no owner movement tables (schema version 0 or tables missing)"
    return None


def step_ms(t: int, ct: int, prev_t: int, prev_ct: int) -> int:
    """A step's length between two of his packets: his client's spacing when both carry its clock
    and it agrees the step is at most STEP_MS long (it restarts or jumps otherwise), else the server's.
    The server stamps a packet when its map update runs, so its spacing jitters by a world tick."""
    if ct and prev_ct:
        client = (ct - prev_ct) % _CLIENT_WRAP
        if 0 < client <= STEP_MS:
            return client
    return t - prev_t


def insert(conn: sqlite3.Connection, ev, *, received_ms: int) -> int:
    """One batch and its samples, in one transaction. Returns the samples kept."""
    with conn:
        batch = conn.execute("INSERT INTO batch(received,ts,guid,seq,hz,samples,dropped) VALUES (?,?,?,?,?,?,?)",
                             (received_ms, ev.ts, ev.guid, ev.seq, ev.hz, len(ev.t), ev.dropped)).lastrowid
        columns = [getattr(ev, name) for name in COLUMNS]
        conn.executemany(_INSERT, [(batch, ev.guid, *values) for values in zip(*columns)])
    return len(ev.t)


class _Histogram:
    """Bounded memory for any number of steps: quantiles to within half a bin."""

    def __init__(self, step: float, top: float):
        self.step = step
        self.bins = [0] * (int(top / step) + 1)
        self.n = 0

    def add(self, value: float) -> None:
        self.bins[min(int(value / self.step), len(self.bins) - 1)] += 1
        self.n += 1

    def quantile(self, q: float) -> float | None:
        if not self.n:
            return None
        want, seen = max(1, math.ceil(q * self.n)), 0
        for i, count in enumerate(self.bins):
            seen += count
            if seen >= want:
                return round((i + 0.5) * self.step, 2)
        return None

    def report(self) -> dict:
        return {"median": self.quantile(0.5), "p90": self.quantile(0.9), "n": self.n}


def stats(conn: sqlite3.Connection, since_ms: int | None = None) -> dict:
    """Counts, covered hours, the moving share of that time, and his turn rate and ground speed
    between consecutive packets of his (a world-tick read repeats the server's last position).

    Two turn rates: over every step from a moving packet (a straight step counts as 0), and over
    only the steps his facing changed in, moving or standing (a mouse turn on the spot)."""
    where, args = ("WHERE t >= ?", (since_ms,)) if since_ms is not None else ("", ())
    turn_moving, turn_turning, speed = _Histogram(0.5, 3600), _Histogram(0.5, 3600), _Histogram(0.05, 100)
    samples = packets = covered = moving = 0
    first = last = prev = step = None
    for row in conn.execute(f"SELECT t,guid,map,x,y,o,f,ct FROM sample {where} ORDER BY t,rowid", args):
        t, guid, map_id, x, y, o, f, ct = row
        samples += 1
        first = t if first is None else first
        last = t
        if prev is not None and prev[1] == guid and 0 < t - prev[0] <= GAP_MS:
            covered += t - prev[0]
            if prev[6] & MOVING and not prev[6] & TAXI:
                moving += t - prev[0]
        prev = row
        if not f & PACKET:
            continue
        packets += 1
        # Timed by its own duration (his client's when usable), not the server's: two packets one map
        # update handled share the server's ms.
        duration = (step_ms(t, ct, step[0], step[7]) if step is not None and t - step[0] <= GAP_MS else 0)
        if (0 < duration <= STEP_MS and step[1] == guid and step[2] == map_id
                and not (f | step[6]) & TAXI):
            seconds = duration / 1000
            turned = ((o - step[5]) / 1000 + math.pi) % (2 * math.pi) - math.pi
            rate = math.degrees(abs(turned)) / seconds
            if turned:
                turn_turning.add(rate)
            if step[6] & MOVING:
                turn_moving.add(rate)
                pace = math.hypot(x - step[3], y - step[4]) / 100 / seconds
                if pace <= 100:   # faster is a blink, a charge or a teleport, not his running
                    speed.add(pace)
        step = row
    batch_where = f"WHERE id IN (SELECT DISTINCT batch FROM sample {where})" if where else ""
    batches = dropped = gaps = 0
    seq = None
    for guid, number, lost in conn.execute(f"SELECT guid,seq,dropped FROM batch {batch_where} ORDER BY id", args):
        batches += 1
        dropped += lost
        if seq is not None and seq[0] == guid and number > seq[1] + 1:
            gaps += number - seq[1] - 1
        seq = (guid, number)
    return {"db": True, "samples": samples, "packets": packets, "batches": batches,
            "hours": covered / 3_600_000, "moving_share": moving / covered if covered else 0.0,
            "turn_rate_moving_deg_s": turn_moving.report(), "turn_rate_turning_deg_s": turn_turning.report(),
            "speed_yd_s": speed.report(),
            "dropped": dropped, "gaps": gaps, "first_ms": first, "last_ms": last, "since_ms": since_ms}


def empty(since_ms: int | None = None) -> dict:
    none = {"median": None, "p90": None, "n": 0}
    return {"db": False, "samples": 0, "packets": 0, "batches": 0, "hours": 0.0, "moving_share": 0.0,
            "turn_rate_moving_deg_s": dict(none), "turn_rate_turning_deg_s": dict(none),
            "speed_yd_s": dict(none), "dropped": 0, "gaps": 0,
            "first_ms": None, "last_ms": None, "since_ms": since_ms}
