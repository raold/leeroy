"""turing_night and turing_judgement (migration *_turing.sql). The night writes them inside its
units' transactions; readers check the tables exist and never migrate."""
import json
import sqlite3
from typing import TYPE_CHECKING

from .corpus import FAMILIES, tables

if TYPE_CHECKING:
    from .pairs import Pair
    from .panel import Metric

PLAN_KEY = "turing:plan:"  # meta: the retired window judge's windows (older nights only)
PAIRS_KEY = "turing:pairs:"  # meta: the night's pairs and examples, so a resumed run judges the same
BASELINE_KEY = "turing:baseline:"  # meta: the baseline pairs planned that night ([] for none)


def available(conn: sqlite3.Connection) -> bool:
    return {"turing_night", "turing_judgement"} <= tables(conn)


def put_stylo(conn: sqlite3.Connection, night: str, result: dict, *, now: float) -> None:
    """Each family's stylometric row for the night, keeping any judge totals already there."""
    for family in FAMILIES:
        r = result["families"].get(family)
        if r is None:
            continue
        conn.execute(
            "INSERT INTO turing_night(night, family, ts, days, status, human_lines, member_lines, "
            "sample, groups, auc, auc_low, auc_high, features) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(night, family) DO UPDATE SET ts=excluded.ts, days=excluded.days, "
            "status=excluded.status, human_lines=excluded.human_lines, "
            "member_lines=excluded.member_lines, sample=excluded.sample, groups=excluded.groups, "
            "auc=excluded.auc, auc_low=excluded.auc_low, auc_high=excluded.auc_high, "
            "features=excluded.features",
            (night, family, now, result["days"], r["status"], r["human_lines"], r["member_lines"],
             r["sample"], r["groups"], r["auc"], r["low"], r["high"], json.dumps(r["features"])))


def put_judgement(conn: sqlite3.Connection, night: str, unit: str, family: str, refs: list[str],
                  scored: dict, *, now: float) -> None:
    """One judged window, and its family's night totals brought up to date with it."""
    conn.execute(
        "INSERT INTO turing_judgement(night, unit, family, refs, status, speakers, correct, his, "
        "his_correct, tells, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (night, unit, family, json.dumps(refs), scored["status"], scored["speakers"],
         scored["correct"], scored["his"], scored["his_correct"], json.dumps(scored["tells"]), now))
    totals = conn.execute(
        "SELECT count(*), coalesce(sum(speakers),0), coalesce(sum(correct),0), "
        "coalesce(sum(his),0), coalesce(sum(his_correct),0) FROM turing_judgement "
        "WHERE night=? AND family=? AND status='ok'", (night, family)).fetchone()
    tells: dict[str, dict[str, int]] = {"caught": {}, "missed": {}, "him": {}}
    for (value,) in conn.execute("SELECT tells FROM turing_judgement WHERE night=? AND family=? "
                                 "AND status='ok'", (night, family)):
        for t in json.loads(value):
            side = "him" if t["truth"] == "human" else "caught" if t["judged"] == "bot" else "missed"
            tells[side][t["code"]] = tells[side].get(t["code"], 0) + 1
    conn.execute(
        "INSERT INTO turing_night(night, family, ts, judge_windows, judge_speakers, judge_correct, "
        "judge_his, judge_his_correct, tells) VALUES (?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(night, family) DO UPDATE SET judge_windows=excluded.judge_windows, "
        "judge_speakers=excluded.judge_speakers, judge_correct=excluded.judge_correct, "
        "judge_his=excluded.judge_his, judge_his_correct=excluded.judge_his_correct, "
        "tells=excluded.tells",
        (night, family, now, *totals, json.dumps(tells, sort_keys=True)))


def judged_refs(conn: sqlite3.Connection) -> set[str]:
    """Every line some earlier window showed the judge."""
    if "turing_judgement" not in tables(conn):
        return set()
    out: set[str] = set()
    for (value,) in conn.execute("SELECT refs FROM turing_judgement"):
        try:
            out.update(r for r in json.loads(value) if isinstance(r, str))
        except (ValueError, TypeError):
            continue
    return out


def put_panel(conn: sqlite3.Connection, night: str, metrics: "dict[str, Metric]", *, now: float,
              family: str = "") -> None:
    """A panel unit's metrics for the night (migration *_turing_panel.sql); a metric written again
    for the same night and family replaces its row."""
    conn.executemany(
        "INSERT INTO turing_panel(night, metric, family, value, n, ts) VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(night, metric, family) DO UPDATE SET value=excluded.value, n=excluded.n, "
        "ts=excluded.ts",
        [(night, name, family, m.value, int(m.n), now) for name, m in metrics.items()])


def put_pair(conn: sqlite3.Connection, night: str, pair: "Pair", first: str | None,
             second: str | None, score: float | None, *, now: float) -> None:
    """One judged pair (migration *_turing_pair.sql): its marked lines' references, the side each
    order picked ('his', 'other' or 'invalid'; None when its lines were gone) and its score."""
    conn.execute(
        "INSERT INTO turing_pair(night, unit, kind, conv, his_ref, other_ref, first, second, score, "
        "ts) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(night, unit) DO UPDATE SET kind=excluded.kind, "
        "conv=excluded.conv, his_ref=excluded.his_ref, other_ref=excluded.other_ref, "
        "first=excluded.first, second=excluded.second, score=excluded.score, ts=excluded.ts",
        (night, pair.unit, pair.kind, pair.conv, pair.his.marked, pair.other.marked, first, second,
         score, now))


def judged_others(conn: sqlite3.Connection) -> set[str]:
    """Every member line and raw draft a pair has shown as its designated line: never again."""
    if "turing_pair" not in tables(conn):
        return set()
    return {r for (r,) in conn.execute("SELECT other_ref FROM turing_pair WHERE kind != 'positive'")}


# Each night that planned a baseline: (night, its planned pairs, those scored: a row with a
# score; a row whose lines were gone, or with no usable answer, is not scored).
BASELINE_SLACK = 2  # planned pairs a baseline may lose (failed, gone or unscored) and be complete
BASELINES = (
    "SELECT substr(m.key, ?) AS night, json_array_length(m.value, '$.pairs') AS planned, "
    "(SELECT count(*) FROM turing_pair p WHERE p.kind = 'baseline' AND p.score IS NOT NULL "
    "AND p.night = substr(m.key, ?)) AS scored FROM meta m "
    "WHERE m.key LIKE ? AND json_valid(m.value) AND json_array_length(m.value, '$.pairs') > 0 "
    "ORDER BY night")


def baselines(conn: sqlite3.Connection) -> list[tuple[str, int, int]]:
    """(night, planned, scored) for every night that planned a baseline, oldest first."""
    if "turing_pair" not in tables(conn):
        return []
    at = len(BASELINE_KEY) + 1
    return [tuple(r) for r in conn.execute(BASELINES, (at, at, BASELINE_KEY + "%"))]


def complete(planned: int, scored: int) -> bool:
    """A baseline's pairs are all scored but at most BASELINE_SLACK (a failed unit, lines gone
    before the judge saw them, no usable answer), and one at least."""
    return scored >= max(1, planned - BASELINE_SLACK)


def night_status(conn: sqlite3.Connection, night: str) -> str:
    """The night's forced-choice status (pairs.night_reading over all its pairs)."""
    from .pairs import night_reading
    return night_reading(conn.execute(
        "SELECT kind, conv, first, second, score FROM turing_pair WHERE night = ?", (night,)))["status"]


def has_baseline(conn: sqlite3.Connection) -> bool:
    """A baseline that counts is stored: complete, and scored on a night whose controls held
    (night_status ok). A partly scored one (rows with no score count as missing), or one from a
    night that does not count, does not: the next night plans a fresh one."""
    return any(complete(planned, scored) and night_status(conn, night) == "ok"
               for night, planned, scored in baselines(conn))
