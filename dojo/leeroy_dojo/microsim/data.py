"""Reference data for the micro-sim, read from local sources that never enter the repo.

Three sources, all opened read-only:
- the mind's training-ground tables (`tg_pull`, `tg_member`, `tg_track`) for every stored Lady Deathwhisper pull;
- a 3.3.5a client combat log, for the Death and Decay aura and tick times at the millisecond;
- his movement tap (`move.db`), copied with SQLite's backup API, for the behaviour-cloned style model.

Outputs carry ids, roles, positions, counts and times only: no names and no chat. They go to the caller's data
directory (F:/azerothcore/dojo-data/microsim), never into the repository. Standard library only.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import sqlite3
from pathlib import Path

DND_SPELLS = (71001, 72108, 72109, 72110)  # 10, 25, 10 heroic, 25 heroic (the core's spell difficulty table)
DEATHWHISPER = (631, 1)  # map, boss index in the ICC playbook
# The pull recorder keeps only the boss's first 64 casts (kMaxBossCasts, mod-leeroy Lib/LeeroyPullRecorder.h), while
# each member's hit and debuff totals cover the whole pull: a pull whose list is full is missing later casts.
BOSS_CAST_CAP = 64


def connect_ro(path: Path) -> sqlite3.Connection:
    """A read-only connection to a live database: the `mode=ro` URI never writes, not even a journal."""
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def _track(data: dict) -> list[list[float]]:
    """tg_track JSON -> [[second, x_yd, y_yd, hp], ...] (xs/ys are tenths of a yard)."""
    at, xs, ys, hp = data.get("at_s", []), data.get("xs", []), data.get("ys", []), data.get("hp", [])
    rows = []
    for i, s in enumerate(at):
        if i < len(xs) and i < len(ys):
            rows.append([int(s), xs[i] / 10.0, ys[i] / 10.0, hp[i] if i < len(hp) else None])
    return rows


def extract_pulls(mind_db: Path) -> list[dict]:
    """Every stored Deathwhisper pull: members (role, Death and Decay hits and stays), 1 Hz tracks, the boss's
    recorded Death and Decay casts and how many casts of any spell the recorder kept (`boss_casts`)."""
    db = connect_ro(mind_db)
    try:
        pulls = []
        for pid, difficulty, size, outcome, start, end, kind, upd in db.execute(
                "SELECT id, difficulty, size, outcome, start_ms, end_ms, kind, upd_mean_ms FROM tg_pull"
                " WHERE map=? AND boss_id=? ORDER BY start_ms", DEATHWHISPER):
            members = {}
            for guid, role, cls, deaths, detail in db.execute(
                    "SELECT guid, role, class, deaths, detail FROM tg_member WHERE pull=?", (pid,)):
                info = json.loads(detail or "{}")
                hits = sum(int(t.get("hits", 0)) for t in info.get("taken_by", []) if t.get("spell") in DND_SPELLS)
                stays = sum(int(d.get("count", 0)) for d in info.get("debuffs", []) if d.get("spell") in DND_SPELLS)
                members[str(guid)] = {"role": role, "class": cls, "deaths": deaths, "dnd_hits": hits,
                                      "dnd_stays": stays}
            tracks, boss, casts, boss_casts = {}, [], [], 0
            for who, entry, data in db.execute("SELECT who, entry, data FROM tg_track WHERE pull=?", (pid,)):
                d = json.loads(data)
                if who == 0:
                    boss = _track(d)
                    boss_casts = len(d.get("casts", []))
                    casts = sorted(int(c["at_s"]) for c in d.get("casts", []) if c.get("spell") in DND_SPELLS)
                else:
                    tracks[str(who)] = _track(d)
            pulls.append({"id": pid, "kind": kind, "difficulty": difficulty, "size": size, "outcome": outcome,
                          "start_ms": start, "end_ms": end, "upd_mean_ms": upd, "members": members,
                          "boss": boss, "dnd_casts": casts, "boss_casts": boss_casts, "tracks": tracks})
        return pulls
    finally:
        db.close()


def _log_ms(stamp: str, year: int, utc_offset_h: float | None = None) -> int:
    """A 3.3.5a stamp (local wall time, no zone) -> Unix ms: the system's local zone (daylight saving included)
    unless an explicit UTC offset is given."""
    day, clock = stamp.split(" ")
    month, mday = day.split("/")
    hh, mm, rest = clock.split(":")
    ss, ms = rest.split(".")
    tz = None if utc_offset_h is None else dt.timezone(dt.timedelta(hours=utc_offset_h))
    when = dt.datetime(year, int(month), int(mday), int(hh), int(mm), int(ss), int(ms) * 1000, tzinfo=tz)
    return int(when.timestamp() * 1000)


def _player(guid: str) -> int:
    """A player's low guid, or 0 for anything else (creatures, pets, vehicles)."""
    value = int(guid, 16) if guid and guid != "nil" else 0
    return value if value >> 48 == 0 else 0


def parse_log(log_path: Path, year: int, utc_offset_h: float | None = None) -> dict:
    """Death and Decay in a 3.3.5a combat log: casts, and per cast every aura and tick event in ms.

    Each event is [ms, event, player low guid or 0]. Player names are read only to skip them; none is kept.
    """
    casts, events = [], []
    with open(log_path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "  " not in line or ",7" not in line:
                continue
            stamp, body = line.rstrip("\n").split("  ", 1)
            fields = next(csv.reader([body]))
            if len(fields) < 8 or not fields[0].startswith("SPELL_"):
                continue
            try:
                spell = int(fields[7])
            except ValueError:
                continue
            if spell not in DND_SPELLS:
                continue
            ms = _log_ms(stamp, year, utc_offset_h)
            if fields[0] == "SPELL_CAST_SUCCESS":
                casts.append({"ms": ms, "spell": spell})
            elif fields[0] in ("SPELL_AURA_APPLIED", "SPELL_AURA_REMOVED", "SPELL_PERIODIC_DAMAGE",
                               "SPELL_PERIODIC_MISSED"):
                events.append([ms, fields[0][6:], _player(fields[4])])
    out = []
    for i, cast in enumerate(casts):
        upto = casts[i + 1]["ms"] if i + 1 < len(casts) else cast["ms"] + 12_000
        mine = [e for e in events if cast["ms"] <= e[0] < min(upto, cast["ms"] + 12_000)]
        out.append({"ms": cast["ms"], "spell": cast["spell"], "events": mine})
    return {"casts": out}


def copy_tap(move_db: Path, out: Path) -> Path:
    """A consistent copy of his movement tap through SQLite's backup API (the live file is opened read-only)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    src = connect_ro(move_db)
    dst = sqlite3.connect(out)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return out


def extract(out_dir: Path, *, mind_db: Path | None = None, log_path: Path | None = None, log_year: int = 2026,
            move_db: Path | None = None, log_utc_offset_h: float | None = None) -> dict[str, str]:
    """Write pulls.json, log_dnd.json and move.db into out_dir from whichever sources were given."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    if mind_db:
        pulls = extract_pulls(mind_db)
        path = out_dir / "pulls.json"
        path.write_text(json.dumps(pulls), encoding="utf-8")
        written["pulls"] = f"{path} ({len(pulls)} pulls)"
    if log_path:
        log = parse_log(log_path, log_year, log_utc_offset_h)
        path = out_dir / "log_dnd.json"
        path.write_text(json.dumps(log), encoding="utf-8")
        written["log"] = f"{path} ({len(log['casts'])} casts)"
    if move_db:
        written["tap"] = str(copy_tap(move_db, out_dir / "move.db"))
    return written
