"""Death, observed mechanic and elapsed-time scores; never inferred DPS.

Statistical consumers accept ledger rows (mapping objects, including sqlite3.Row).
Unknown historical covariates are not zeros: adjustment falls back to raw scores.
"""

from __future__ import annotations

import json
import math
import random
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from leeroy_mind.wow import is_raid_fight

from . import store

if TYPE_CHECKING:
    from .checks import CheckResult


COVARIATES = ("ilvl", "healers", "drunk", "flask_skips", "human_in_raid", "assisted")
SCORE_BASES = frozenset({"deaths_time", "mechanics_deaths_time"})
# A trivial pull carries no signal about the cast: a kill with no member death that lasted under
# TRIVIAL_S seconds, or in which he did at least CARRIED_SHARE of the boss damage. A wipe or any
# death is never trivial (PM ruling 2026-12-05). A trivial pull keeps its checks but gets no score
# (score_basis TRIVIAL_BASIS), so it stays out of every score and farm status.
TRIVIAL_BASIS = "trivial"
TRIVIAL_S = 10.0
CARRIED_SHARE = 0.99


def _finite(value):
    try:
        return isinstance(value, (int, float)) and math.isfinite(value)
    except OverflowError:
        return False


def owner_guid(conn) -> int:
    """His guid as the last hello stored it (meta human_guid), else 0."""
    row = conn.execute("SELECT value FROM meta WHERE key='human_guid'").fetchone()
    try:
        value = int(row[0]) if row else 0
    except (TypeError, ValueError):
        return 0
    return value if value > 0 else 0


def trivial_reason(outcome, deaths, duration_s, damage_boss, owner: int) -> str | None:
    """For a kill with no recorded death: "short" (under TRIVIAL_S seconds) or "carried" (he did at
    least CARRIED_SHARE of the recorded boss damage); None otherwise, and always for a wipe or a pull
    with any death. ``deaths`` counts every recorded death of the pull; ``damage_boss`` maps each
    member's guid to their boss damage (requested amounts: a share, not health lost)."""
    if outcome != "killed" or deaths != 0:
        return None
    if not _finite(duration_s) or duration_s < TRIVIAL_S:
        return "short"
    amounts = {g: v for g, v in damage_boss.items() if type(v) is int and v > 0}
    total = sum(amounts.values())
    if owner > 0 and total > 0 and amounts.get(owner, 0) >= CARRIED_SHARE * total:
        return "carried"
    return None


def stored_trivial(conn, row, owner: int | None = None) -> str | None:
    """trivial_reason for a stored pull, from its tg_death and tg_member rows."""
    deaths = conn.execute("SELECT count(*) FROM tg_death WHERE pull=?", (row["id"],)).fetchone()[0]
    damage = dict(conn.execute("SELECT guid, damage_boss FROM tg_member WHERE pull=?", (row["id"],)).fetchall())
    return trivial_reason(row["outcome"], deaths, _duration(row), damage, owner_guid(conn) if owner is None else owner)


def pull_score(outcome: str, deaths: int, failed_mechanics: int, kill_s: float,
               median_kill_s: float | None) -> float | None:
    if outcome == "wiped":
        return -100.0
    if outcome != "killed":
        return None
    median = kill_s if median_kill_s is None else median_kill_s
    if (not all(_finite(v) for v in (deaths, failed_mechanics, kill_s, median))
            or deaths < 0 or failed_mechanics < 0 or kill_s <= 0 or median <= 0):
        return None
    value = -8 * deaths - 2 * failed_mechanics - 30 * (kill_s / median - 1)
    return float(value) if _finite(value) else None


def _eligible(row):
    return (row.get("complete") == 1 and row.get("scoreable") == 1
            and row.get("outcome") in {"killed", "wiped"}
            and is_raid_fight(row.get("map"), row.get("boss_id")))


def strategy_id(row):
    """Legacy receipts belong to unmodified training (zero). A malformed id cannot join it."""
    data = row["covariates"] if "covariates" in row.keys() else {}
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return -1
    if not isinstance(data, dict):
        return -1
    ident = data.get("guild_strategy", 0)
    return ident if type(ident) is int and ident >= 0 else -1


def _duration(row):
    return (row["end_ms"] - row["start_ms"]) / 1000.0


def _scored_rows(rows):
    result = []
    for value in rows:
        row = dict(value)
        if (not _eligible(row) or not _finite(row.get("score"))
                or row.get("score_basis") not in SCORE_BASES):
            continue
        if row["outcome"] == "killed" and (not _finite(_duration(row)) or _duration(row) <= 0):
            continue
        result.append(row)
    return result


def _context_rows(conn, context=None):
    # Arm membership is evidence of the comparison role at observation time.
    return conn.execute("SELECT p.*, COALESCE(a.champion,0) AS champion FROM tg_pull p "
                        "LEFT JOIN tg_arm a ON a.id=p.arm_id WHERE (? IS NULL OR p.context=?) "
                        "ORDER BY p.start_ms,p.id", (context, context)).fetchall()


@dataclass(frozen=True)
class ContextStats:
    n: int
    kills: int
    median_kill_s: float | None
    mean: float
    sd: float


def context_stats(rows) -> ContextStats:
    rows = _scored_rows(rows)
    if len({(r["score_basis"], strategy_id(r)) for r in rows}) > 1:
        raise ValueError("context statistics require one score basis")
    champion = [r for r in rows if r.get("champion") == 1]
    if len(champion) >= 3:
        rows = champion
    scores = [r["score"] for r in rows]
    durations = [_duration(r) for r in rows if r["outcome"] == "killed"]
    return ContextStats(len(rows), len(durations), statistics.median(durations) if durations else None,
                        statistics.fmean(scores) if scores else 0.0,
                        max(10.0, statistics.stdev(scores)) if len(scores) > 1 else 10.0)


def standardize(score, stats) -> float:
    return (score - stats.mean) / max(10.0, stats.sd)


def is_farm(outcomes: Sequence[str]) -> bool:
    recent = list(outcomes[-10:])
    return (len(recent) >= 3 and recent[-3:] == ["killed"] * 3
            and recent.count("killed") / len(recent) >= 0.8)


def _solve(matrix, target):
    """Small, scaled normal system with partial pivoting; None if rank deficient."""
    n = len(target)
    augmented = [list(row) + [value] for row, value in zip(matrix, target)]
    scale = max((abs(value) for row in matrix for value in row), default=1.0)
    for col in range(n):
        pivot = max(range(col, n), key=lambda i: abs(augmented[i][col]))
        if abs(augmented[pivot][col]) <= scale * 1e-10:
            return None
        augmented[col], augmented[pivot] = augmented[pivot], augmented[col]
        divisor = augmented[col][col]
        augmented[col] = [v / divisor for v in augmented[col]]
        for i in range(n):
            if i != col:
                factor = augmented[i][col]
                augmented[i] = [a - factor * b for a, b in zip(augmented[i], augmented[col])]
    solution = [row[-1] for row in augmented]
    return solution if all(_finite(v) for v in solution) else None


def adjusted(rows) -> dict[str, float]:
    rows = sorted(_scored_rows(rows), key=lambda row: row["id"])
    raw = {row["id"]: float(row["score"]) for row in rows}
    if len(rows) < 20 or len({(row["score_basis"], strategy_id(row)) for row in rows}) > 1:
        return raw
    covariates = []
    for row in rows:
        value = row.get("covariates")
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (ValueError, TypeError):
                return raw
        if not isinstance(value, dict) or any(not _finite(value.get(k)) for k in COVARIATES):
            return raw
        covariates.append([float(value[k]) for k in COVARIATES])
    columns = []
    for values in zip(*covariates):
        if min(values) == max(values):
            continue
        mean = statistics.fmean(values)
        scale = max(abs(v - mean) for v in values)
        columns.append([(v - mean) / scale for v in values])
    if not columns:
        return raw
    scores = [row["score"] for row in rows]
    mean = statistics.fmean(scores)
    centered = [s - mean for s in scores]
    matrix = [[math.fsum(a * b for a, b in zip(x, y)) for y in columns] for x in columns]
    target = [math.fsum(a * b for a, b in zip(x, centered)) for x in columns]
    coefficients = _solve(matrix, target)
    if coefficients is None:
        return raw
    result = {row["id"]: row["score"] - math.fsum(b * column[i]
              for b, column in zip(coefficients, columns)) for i, row in enumerate(rows)}
    return result if all(_finite(value) for value in result.values()) else raw


def _quantile(values, fraction):
    pos = (len(values) - 1) * fraction
    lower = math.floor(pos)
    upper = math.ceil(pos)
    return values[lower] + (values[upper] - values[lower]) * (pos - lower)


def bootstrap_diff(before, after, *, seed: str, n=2000, level=0.9) -> tuple[float, float, float]:
    before, after = tuple(before), tuple(after)
    if (not before or not after or not all(_finite(v) for v in (*before, *after))
            or type(n) is not int or n < 1 or not _finite(level) or not 0 < level < 1):
        raise ValueError("bootstrap requires finite nonempty samples and valid n/level")
    rng = random.Random(seed)
    draws = sorted(statistics.fmean(rng.choices(after, k=len(after)))
                   - statistics.fmean(rng.choices(before, k=len(before))) for _ in range(n))
    tail = (1 - level) / 2
    return (statistics.fmean(after) - statistics.fmean(before),
            _quantile(draws, tail), _quantile(draws, 1 - tail))


def _write_first(conn):
    """End this connection's read snapshot and take the write lock before reading, as
    storage.Store.write_first does: a unit that reads and then writes on an older WAL snapshot
    fails at once with "database is locked" when another connection (the signals capture thread)
    commits in between, and busy_timeout cannot help. A writer elsewhere now waits its turn, and
    this one waits for it at most busy_timeout."""
    conn.commit()
    conn.execute("UPDATE meta SET value = value WHERE key = ''")


async def score_pull(ports, rec, ctx, result: CheckResult) -> float | None:
    """Persist checks then score a committed eligible pull, respecting ledger vetoes.

    Deaths and duration remain observable when damage/spell attribution is unknown.
    CheckResult supplies only failures supported by its own evidence checks. Each of its two
    write units (checks, then score) takes the write lock before it reads (_write_first); a lock
    it cannot get raises sqlite3.OperationalError with nothing written.
    """
    conn = ports.conn
    _write_first(conn)
    try:
        return _score_locked(conn, rec, result)
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.commit()  # an early return still holds the write lock: give it back


def _score_locked(conn, rec, result):
    saved = conn.execute("SELECT * FROM tg_pull WHERE id=?", (rec.header.id,)).fetchone()
    if saved is None:
        raise ValueError("cannot score an uncommitted pull")
    row = dict(saved)
    if not rec.complete or not _eligible(row):
        return None
    version = getattr(result, "version", 1)
    if row["checks_version"] >= version and (row["score"] is not None and row["score_basis"] in SCORE_BASES
                                             or row["score_basis"] == TRIVIAL_BASIS):
        return row["score"]
    store.set_checks(conn, row["id"], result.failures, result.causes,
                     deaths=row["deaths"], failed=result.failed_mechanics, version=version,
                     complete=getattr(result, "complete", False), coverage=getattr(result, "coverage", ()))
    _write_first(conn)  # set_checks committed, so the score unit takes the lock again first
    # Read back the committed check version: stale callbacks cannot overwrite a
    # newer result. Exclude this pull and later observations from its reference.
    row = dict(conn.execute("SELECT * FROM tg_pull WHERE id=?", (row["id"],)).fetchone())
    if stored_trivial(conn, row) is not None:
        store.set_score(conn, row["id"], None, basis=TRIVIAL_BASIS)
        return None
    basis = "mechanics_deaths_time" if row["checks_complete"] else "deaths_time"
    history = [dict(r) for r in _context_rows(conn, row["context"])
               if r["start_ms"] < row["start_ms"] and r["received"] <= row["received"]
               and r["score_basis"] == basis and strategy_id(r) == strategy_id(row)]
    median = context_stats(history).median_kill_s
    failed = row["failed_mechanics"] if row["checks_complete"] else 0
    score = pull_score(row["outcome"], row["deaths"], failed, _duration(row), median)
    store.set_score(conn, row["id"], score, basis=basis)
    return score
