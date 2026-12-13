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


# --- Halion's Fiery Combustion (the second arena) -----------------------------------------------------------------

HALION = (724, 6)  # map, boss index in the Ruby Sanctum playbook (creature 39863)
COMBUSTION = 74562  # Fiery Combustion, the carried debuff (one id in every difficulty)
MARK = 74567  # Mark of Combustion: the target casts it on itself, so the recorder counts it as that member's cast
EXPLOSION = 74607  # the blast when the debuff ends (12 yd, the carrier's allies)
FIRE = (74630, 75882, 75883, 75884)  # the fire's tick, 10 / 25 / 10H / 25H (SpellDifficulty.dbc row 2322)
METEOR = (74637, 74638)  # Meteor Strike and its targeting
BREATH = (74525, 74526, 74527, 74528)  # Flame Breath, 10 / 25 / 10H / 25H (row 2304)


def _hits(info: dict, spells) -> tuple[int, int]:
    """(hits, amount) a member took from these spells, summed over every source (the recorder keys by source)."""
    rows = [t for t in info.get("taken_by", []) if t.get("spell") in spells]
    return sum(int(t.get("hits", 0)) for t in rows), sum(int(t.get("amount", 0)) for t in rows)


def extract_halion_pulls(mind_db: Path) -> list[dict]:
    """Every stored Halion pull: per member the Combustion totals (applications, debuff ticks, mark casts, explosion
    and fire hits, the heroic fire's stack), 1 Hz tracks, the boss's recorded casts and its target, and the deaths.

    Member totals cover the whole pull; the boss cast list holds at most BOSS_CAST_CAP casts and no cast's target."""
    db = connect_ro(mind_db)
    try:
        pulls = []
        for pid, difficulty, size, outcome, start, end, kind, upd in db.execute(
                "SELECT id, difficulty, size, outcome, start_ms, end_ms, kind, upd_mean_ms FROM tg_pull"
                " WHERE map=? AND boss_id=? ORDER BY start_ms", HALION):
            members = {}
            for guid, role, cls, deaths, detail in db.execute(
                    "SELECT guid, role, class, deaths, detail FROM tg_member WHERE pull=?", (pid,)):
                info = json.loads(detail or "{}")
                debuffs = {d.get("spell"): d for d in info.get("debuffs", [])}
                casts = {c.get("spell"): int(c.get("count", 0)) for c in info.get("casts", [])}
                fire = [debuffs[s] for s in FIRE if s in debuffs]
                members[str(guid)] = {
                    "role": role, "class": cls, "deaths": deaths,
                    "comb_apps": int(debuffs.get(COMBUSTION, {}).get("count", 0)),
                    "comb_ticks": _hits(info, (COMBUSTION,))[0], "mark_casts": casts.get(MARK, 0),
                    "expl_hits": _hits(info, (EXPLOSION,))[0], "fire_hits": _hits(info, FIRE)[0],
                    "fire_damage": _hits(info, FIRE)[1],
                    "fire_debuffs": sum(int(d.get("count", 0)) for d in fire),
                    "fire_max_stack": max([int(d.get("max_stack", 0)) for d in fire], default=0)}
            tracks, boss, casts, target, boss_casts = {}, [], [], [], 0
            for who, entry, data in db.execute("SELECT who, entry, data FROM tg_track WHERE pull=?", (pid,)):
                d = json.loads(data)
                if who == 0:
                    boss = _track(d)
                    target = list(d.get("target", []))
                    boss_casts = len(d.get("casts", []))
                    casts = [[int(c["spell"]), int(c["at_s"])] for c in d.get("casts", [])]
                else:
                    tracks[str(who)] = _track(d)
            deaths = []
            for at, guid, spell, x, y, hits in db.execute(
                    "SELECT at_ms, guid, spell, x, y, hits FROM tg_death WHERE pull=? ORDER BY at_ms", (pid,)):
                last = [int(h.get("spell", 0)) for h in json.loads(hits or "[]")]
                deaths.append([at / 1000.0, str(guid), int(spell), x / 10.0, y / 10.0, last])
            pulls.append({"id": pid, "kind": kind, "difficulty": difficulty, "size": size, "outcome": outcome,
                          "start_ms": start, "end_ms": end, "upd_mean_ms": upd, "members": members, "boss": boss,
                          "boss_target": target, "casts": casts, "boss_casts": boss_casts,
                          "comb_casts": sorted(s for sp, s in casts if sp == COMBUSTION),
                          "meteor_casts": sorted(s for sp, s in casts if sp == METEOR[0]),
                          "breath_casts": sorted(s for sp, s in casts if sp in BREATH),
                          "tracks": tracks, "deaths": deaths})
        return pulls
    finally:
        db.close()


TWILIGHT_REALM = 74807  # in the twilight realm: no Combustion target, outside the blast (and normal fire)
NPC_PERIODIC = 74629  # the Combustion npc's own burning aura, cast on itself at its summon
SCALE_AURA = 70507  # its scale aura, one stack per mark (server-side spell_dbc: may not reach a client's log)
TWILIGHT_PHASING = 74808  # phase 2 begins: the physical Halion phases out (on itself until Twilight Division)
TWILIGHT_DIVISION = 75063  # phase 3 begins: its script removes Twilight Phasing from the physical Halion
HALION_LOG_SPELLS = {COMBUSTION, MARK, EXPLOSION, *FIRE, TWILIGHT_REALM, METEOR[0], NPC_PERIODIC, SCALE_AURA,
                     TWILIGHT_PHASING, TWILIGHT_DIVISION}


def _source(guid: str) -> int:
    """A player's low guid; for a creature minus its spawn counter (the low 24 bits), so each Combustion npc keeps
    its own id; 0 for nil."""
    if not guid or guid == "nil":
        return 0
    value = int(guid, 16)
    return value if value >> 48 == 0 else -(value & 0xFFFFFF)


def parse_log_halion(log_path: Path, year: int, utc_offset_h: float | None = None) -> dict:
    """Fiery Combustion in a 3.3.5a combat log: every event of the debuff, its mark, the blast and the fire, the
    fire npc's own birth auras, the twilight realm's aura, Meteor Strike's casts and players' deaths.

    Each event is [ms, event, spell, source, target, extra]: source and target are a player's low guid, or minus a
    creature's spawn counter (each fire npc is told apart, as a caster and as a target), or 0; `extra` is the stack
    for a dose and the removed spell for a dispel, else 0. A player's death is [ms, "UNIT_DIED", 0, 0, guid, 0].
    Player names are read only to skip them; none is kept."""
    events = []
    with open(log_path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "  " not in line or (",7" not in line and "UNIT_DIED" not in line):
                continue
            stamp, body = line.rstrip("\n").split("  ", 1)
            fields = next(csv.reader([body]))
            if fields and fields[0] == "UNIT_DIED":
                if len(fields) > 4 and _player(fields[4]):
                    events.append([_log_ms(stamp, year, utc_offset_h), "UNIT_DIED", 0, 0, _player(fields[4]), 0])
                continue
            if len(fields) < 8 or not fields[0].startswith("SPELL_"):
                continue
            try:
                spell = int(fields[7])
            except ValueError:
                continue
            kind = fields[0][6:]
            extra = 0
            if kind == "DISPEL" and len(fields) > 10:
                try:
                    extra = int(fields[10])
                except ValueError:
                    extra = 0
                if extra not in HALION_LOG_SPELLS:
                    continue
            elif spell not in HALION_LOG_SPELLS:
                continue
            elif kind in ("AURA_APPLIED_DOSE", "AURA_REMOVED_DOSE") and len(fields) > 11:
                try:
                    extra = int(fields[11])
                except ValueError:
                    extra = 0
            events.append([_log_ms(stamp, year, utc_offset_h), kind, spell, _source(fields[1]), _source(fields[4]),
                           extra])
    return {"events": events}


def extract(out_dir: Path, *, mind_db: Path | None = None, log_path: Path | None = None, log_year: int = 2026,
            move_db: Path | None = None, log_utc_offset_h: float | None = None, arena: str = "deathwhisper"
            ) -> dict[str, str]:
    """Write pulls.json, log_dnd.json and move.db into out_dir from whichever sources were given (for the Halion
    arena halion_pulls.json and log_halion.json instead of the first two)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    if arena == "halion":
        if mind_db:
            pulls = extract_halion_pulls(mind_db)
            path = out_dir / "halion_pulls.json"
            path.write_text(json.dumps(pulls), encoding="utf-8")
            written["pulls"] = f"{path} ({len(pulls)} pulls)"
        if log_path:
            log = parse_log_halion(log_path, log_year, log_utc_offset_h)
            path = out_dir / "log_halion.json"
            path.write_text(json.dumps(log), encoding="utf-8")
            written["log"] = f"{path} ({len(log['events'])} events)"
        if move_db:
            written["tap"] = str(copy_tap(move_db, out_dir / "move.db"))
        return written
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
