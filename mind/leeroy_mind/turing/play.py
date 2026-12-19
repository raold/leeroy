"""The nightly play panel (Y1-Y5 of the plan's measurement map, plus the emote rate): how the cast's
bodies move compared with his, from the training ground's 1 Hz `tg_track` positions of his raids.
Plain Python, read-only, no model. Nothing here changes behaviour; it is the next round's "before".

Positions in `tg_track` are 0.1 yd. Dead members, the second of a jump, the fights where vehicles or phasing can make
positions coincide (EXCLUDED_CONTEXTS) and teleports never count: a bot's step over TELEPORT yd/s, and his over
SPEED_SLACK times his run speed as his movement tap (telemetry/move.db, beside mind.db) recorded it during the pull, at
least TELEPORT; with no recorded speed, over HIS_TELEPORT. He plays with a run-speed aura (21-34 yd/s), so a bots'
cut would drop most of his moving seconds; his running band (RUN) scales with that speed the same way.
Only his own pulls (`kind = 'his'`) of at least MIN_PULL_MS are read, over the last READ_DAYS days at
least, by the primary key's pull prefix, so the read is bounded by the pulls in that time.

Definitions, each over the alive members of a pull and a second with a sample:
- exact_spot: share of alive member-seconds on the exact 0.1 yd point of another alive member;
- crowd3: share with three or more other alive members within 1 yd;
- herd: for each bot that starts moving (a step over MOVING yd/s after a second that was not), the
  share of the other bots (with a defined step that second) that start in the same second, averaged
  over those starts; the null circularly shifts each bot's own series by a seeded random amount, NULL_SHIFTS
  times, which keeps every bot's rhythm; the ratio is observed over null;
- heading: median absolute heading change in degrees between two consecutive running seconds
  (steps of RUN yd/s, his scaled to his run speed, so blinks and walking are out);
- online_fraction: members online at hourly samples, reconstructed backwards from
  `cast_member.online` through the `login` and `logout` events (the last one up to PRIOR_DAYS before the
  window, else the opposite of the first one after it, else now);
- emote_rate_bots_native / emote_rate_his: `text_emote` rows of `game_event` a member-day (his: a day).
  Only the emotes the game itself produced (a playerbots idle emote, a native one): the mind's own
  emotes (greetings, emote-backs, reactions) arrive as `via_bridge` echoes that app.py never stores,
  and a successful send leaves no durable row (only a log line), so they are not counted here.
Logs and output carry numbers only."""
import json
import math
import random
import sqlite3
import statistics
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

from leeroy_mind.telemetry import movedb
from leeroy_mind.telemetry.protocol import MOUNTED

from .panel import Metric

EXCLUDED_CONTEXTS = ("616:", "631:2:", "724:6:")  # Malygos, the gunship, Halion: vehicles and phasing
MOVING = 1.0          # yd/s: a step over this is moving
RUN = (3.0, 8.5)      # yd/s: the running speeds a heading change is measured at
TELEPORT = 30.0       # yd/s: a longer step is a jump, not movement
BASE_RUN = 7.0        # yd/s: a player's own run speed, which RUN brackets
HIS_TELEPORT = 45.0   # yd/s: his cut for a pull his tap has no run speed for (his aura ran at 21-34 yd/s)
SPEED_SLACK = 1.3     # a 1 Hz step at a recorded run speed may run this much longer (the stamps' jitter, a blink)
UNIT = 0.1            # yd per stored position unit
NULL_SHIFTS = 20
MIN_PULL_MS = 20_000
READ_DAYS = 14
PRIOR_DAYS = 60       # how far before the window a member's last login or logout is looked for
NEAR = 10             # positions units in 1 yd

NAMES = ("play.exact_spot_bots", "play.exact_spot_his", "play.crowd3_bots", "play.crowd3_his",
         "play.herd_observed", "play.herd_null", "play.herd_ratio", "play.heading_bots",
         "play.heading_his", "play.online_fraction", "play.emote_rate_bots_native", "play.emote_rate_his")


def _series(data):
    """{second: (x, y, hp)} of one member's track, or {} when its columns do not line up;
    a sample whose x, y or hp is not a number is skipped."""
    seconds = data.get("at_s", ())
    xs, ys, hp = data.get("xs", ()), data.get("ys", ()), data.get("hp", ())
    if not (len(seconds) == len(xs) == len(ys) == len(hp)):
        return {}
    return {t: (x, y, h) for t, x, y, h in zip(seconds, xs, ys, hp)
            if type(t) is int and all(type(v) in (int, float) for v in (x, y, h))}


def _pulls(conn, lo: float, end: float):
    """[(id, start_ms, end_ms)] of his pulls in the window."""
    rows = conn.execute("SELECT id, context, start_ms, end_ms FROM tg_pull WHERE kind='his' AND start_ms>=? "
                        "AND start_ms<? AND end_ms-start_ms>=?",
                        (int(lo * 1000), int(end * 1000), MIN_PULL_MS)).fetchall()
    return [(r[0], r[2], r[3]) for r in rows if not r[1].startswith(EXCLUDED_CONTEXTS)]


def _move_path(conn):
    """move.db beside the database `conn` reads (mind-data/telemetry/move.db); None for one in memory."""
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
    except sqlite3.Error:
        return None
    return movedb.path_for(Path(row[2]).parent) if row and row[2] else None


def _his_speeds(path, human, pulls):
    """{pull: his highest run speed on foot in yd/s} as his tap recorded it during each pull it covers; {} with no
    readable move.db."""
    if path is None or not Path(path).is_file():
        return {}
    try:
        conn = movedb.open_read(path)
    except sqlite3.Error:
        return {}
    try:
        if movedb.schema_problem(conn):
            return {}
        out = {}
        for pid, start_ms, end_ms in pulls:
            (top,) = conn.execute("SELECT MAX(speed) FROM sample WHERE t>=? AND t<=? AND guid=? AND (f & ?)=0",
                                  (start_ms, end_ms, human, MOUNTED)).fetchone()
            if top:
                out[pid] = top / 100.0
        return out
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def _his_bounds(speed):
    """(teleport cut, running band) in yd/s for his steps: from his recorded run speed, else the fallback."""
    if speed is None:
        return HIS_TELEPORT, (RUN[0], HIS_TELEPORT / SPEED_SLACK)
    return max(TELEPORT, speed * SPEED_SLACK), (RUN[0], max(RUN[1], speed * RUN[1] / BASE_RUN))


def _tracks(conn, pull):
    out = {}
    for who, raw in conn.execute("SELECT who, data FROM tg_track WHERE pull=? AND who != 0 AND entry = 0", (pull,)):
        try:
            series = _series(json.loads(raw))
        except (ValueError, TypeError, AttributeError):
            continue
        if series:
            out[who] = series
    return out


def _steps(series, teleport=TELEPORT):
    """{second: (dx, dy)} in yd over one second, both ends alive, jumps (steps over `teleport`) left out."""
    out = {}
    for t, (x, y, h) in series.items():
        prev = series.get(t - 1)
        if prev is None or h <= 0 or prev[2] <= 0:
            continue
        dx, dy = (x - prev[0]) * UNIT, (y - prev[1]) * UNIT
        if math.hypot(dx, dy) <= teleport:
            out[t] = (dx, dy)
    return out


class _Tally:
    __slots__ = ("alive", "exact", "crowd")

    def __init__(self):
        self.alive = self.exact = self.crowd = 0


def _crowding(tracks, human, tallies, his_teleport=TELEPORT):
    seconds = defaultdict(list)
    for who, series in tracks.items():
        teleport = his_teleport if who == human else TELEPORT
        for t, (x, y, h) in series.items():
            prev = series.get(t - 1)
            if h > 0 and not (prev and math.hypot(x - prev[0], y - prev[1]) * UNIT > teleport):
                seconds[t].append((who, x, y))  # the second of a jump (an arrival) is not a position
    for members in seconds.values():
        spots = defaultdict(int)
        grid = defaultdict(list)
        for who, x, y in members:
            spots[(x, y)] += 1
            grid[(x // NEAR, y // NEAR)].append((x, y))
        for who, x, y in members:
            tally = tallies[who == human]
            tally.alive += 1
            tally.exact += spots[(x, y)] > 1
            near = 0
            for gx in (x // NEAR - 1, x // NEAR, x // NEAR + 1):
                for gy in (y // NEAR - 1, y // NEAR, y // NEAR + 1):
                    near += sum(math.hypot(x - px, y - py) <= NEAR for px, py in grid.get((gx, gy), ()))
            tally.crowd += near - 1 >= 3  # the member itself is among them


def _starts(steps):
    """{second: 1 if a move starts, 0 if it does not} where the step and the one before are known."""
    out = {}
    for t, (dx, dy) in steps.items():
        before = steps.get(t - 1)
        if before is not None:
            out[t] = int(math.hypot(dx, dy) > MOVING and math.hypot(*before) <= MOVING)
    return out


def _herd(rows):
    """(sum of shares, starts): `rows` is a list of per-bot {second: start} over the pull's seconds."""
    total, count = 0.0, 0
    seconds = defaultdict(lambda: [0, 0])  # defined, starting
    for row in rows:
        for t, v in row.items():
            seconds[t][0] += 1
            seconds[t][1] += v
    for defined, starting in seconds.values():
        if starting and defined > 1:
            total += starting * (starting - 1) / (defined - 1)
            count += starting
    return total, count


def _shifted(row, length, rng):
    k = rng.randrange(1, length) if length > 1 else 0
    return {(t + k) % length: v for t, v in row.items()}


def _headings(steps, bucket, band=RUN):
    lo, hi = band
    for t, (dx, dy) in steps.items():
        before = steps.get(t - 1)
        if before is None:
            continue
        if not (lo <= math.hypot(dx, dy) <= hi and lo <= math.hypot(*before) <= hi):
            continue
        turn = abs(math.degrees(math.atan2(dy, dx) - math.atan2(before[1], before[0])))
        turn %= 360.0
        bucket.append(360.0 - turn if turn > 180.0 else turn)


def _movement(conn, human, lo, end, seed, move_path=None):
    tallies = {False: _Tally(), True: _Tally()}
    headings = {False: [], True: []}
    obs_sum = obs_n = null_sum = null_n = 0
    pulls = _pulls(conn, lo, end)
    speeds = _his_speeds(move_path if move_path is not None else _move_path(conn), human, pulls)
    for pull, _start, _end in pulls:
        his_teleport, his_band = _his_bounds(speeds.get(pull))
        tracks = _tracks(conn, pull)
        _crowding(tracks, human, tallies, his_teleport)
        steps = {who: _steps(series, his_teleport if who == human else TELEPORT) for who, series in tracks.items()}
        for who, s in steps.items():
            _headings(s, headings[who == human], his_band if who == human else RUN)
        rows = [_starts(s) for who, s in steps.items() if who != human]
        length = max((t for row in rows for t in row), default=-1) + 1
        s, n = _herd(rows)
        obs_sum, obs_n = obs_sum + s, obs_n + n
        if not n:
            continue
        for k in range(NULL_SHIFTS):
            rng = random.Random(f"{seed}:{pull}:{k}")
            s, n = _herd([_shifted(row, length, rng) for row in rows])
            null_sum, null_n = null_sum + s, null_n + n
    return tallies, headings, (obs_sum, obs_n), (null_sum, null_n)


def _share(tally, field):
    return Metric(getattr(tally, field) / tally.alive if tally.alive else None, tally.alive)


def _median(values):
    return Metric(statistics.median(values) if values else None, len(values))


def _online(conn, human, start, end):
    members = [g for (g,) in conn.execute("SELECT guid FROM cast_member WHERE guid != ?", (human,))]
    now = {g: bool(o) for g, o in conn.execute("SELECT guid, online FROM cast_member WHERE guid != ?", (human,))}
    events = defaultdict(list)
    for guid, kind, ts in conn.execute("SELECT guid, type, ts FROM game_event WHERE type IN ('login','logout') "
                                       "AND ts>=? ORDER BY ts", (start - PRIOR_DAYS * 86400.0,)):
        events[guid].append((ts, kind == "login"))
    times = [end - k * 3600.0 for k in range(int((end - start) // 3600) + 1)]
    up = total = 0
    for guid in members:
        evs = events.get(guid, [])
        stamps = [e[0] for e in evs]
        for t in times:
            i = bisect_right(stamps, t)
            if i:
                state = evs[i - 1][1]
            elif evs:
                state = not evs[0][1]  # before its first event it was the opposite of what that event made it
            else:
                state = now[guid]
            up += state
            total += 1
    return Metric(up / total if total else None, total)


def _emotes(conn, human, start, end):
    members = {g for (g,) in conn.execute("SELECT guid FROM cast_member WHERE guid != ?", (human,))}
    bots = his = 0
    for (guid,) in conn.execute("SELECT guid FROM game_event WHERE type='text_emote' AND ts>=? AND ts<?",
                                (start, end)):
        if guid == human:
            his += 1
        elif guid in members:
            bots += 1
    days = max(end - start, 1.0) / 86400.0
    return (Metric(bots / (len(members) * days) if members else None, bots),
            Metric(his / days, his))


def play_panel(conn, *, human: int, start: float, end: float, seed: str, move_path=None) -> dict[str, Metric]:
    """`move_path`: his movement tap's move.db; by default the one beside the database `conn` reads."""
    lo = min(start, end - READ_DAYS * 86400.0)
    tallies, headings, (obs_sum, obs_n), (null_sum, null_n) = _movement(conn, human, lo, end, seed, move_path)
    observed = obs_sum / obs_n if obs_n else None
    null = null_sum / null_n if null_n else None
    emote_bots, emote_his = _emotes(conn, human, start, end)
    return {
        "play.exact_spot_bots": _share(tallies[False], "exact"),
        "play.exact_spot_his": _share(tallies[True], "exact"),
        "play.crowd3_bots": _share(tallies[False], "crowd"),
        "play.crowd3_his": _share(tallies[True], "crowd"),
        "play.herd_observed": Metric(observed, obs_n),
        "play.herd_null": Metric(null, null_n),
        "play.herd_ratio": Metric(observed / null if observed is not None and null else None, obs_n),
        "play.heading_bots": _median(headings[False]),
        "play.heading_his": _median(headings[True]),
        "play.online_fraction": _online(conn, human, start, end),
        "play.emote_rate_bots_native": emote_bots,
        "play.emote_rate_his": emote_his,
    }
