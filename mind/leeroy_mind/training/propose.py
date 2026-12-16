"""Wipe debriefs: from one raid's evidence to reviewable playbook diffs. Read-only and deterministic.

`attribute` ties deaths and avoidable damage to playbook mechanics (stored tg_ rows, plus a combat log
when one matches the raid), `decide` maps each cluster to a lever the playbook TOML really has, and
`build_proposal` writes a unified diff against the TOML with its rationale. Nothing here applies a
change: a proposal is a file for a human to review and turn into a PR. No model, no bridge, no write
to the database. Ids and counts only, never chat text.

Levers that are live today (what `raidplay/respond.py` sends native): a responder mechanic's `radius`
and `respond_roles`. Everything else, mechanics stock playerbots handles included, is reported as
"not a playbook lever" with the reason.
"""
from __future__ import annotations

import bisect
import csv
import difflib
import io
import json
import math
import re
import statistics
import os
import time
import tomllib
from collections import Counter, defaultdict
from datetime import datetime
from importlib import resources
from pathlib import Path

from leeroy_mind import raidplay
from leeroy_mind.console.mindlog import _open_shared
from leeroy_mind.raidplay import DIFFICULTY_KEYS, ROLES
from leeroy_mind.wow import boss_name

from .debrief_logs import MAX_LINE, _linked

MIN_EPISODES = 10      # members caught by one mechanic, summed over the raid, before it may change a lever
MIN_MEMBERS = 5        # distinct members among them
MIN_ROLE_N = 4         # episodes a role needs before its own number is a finding (else only listed)
STAY_S = 1.0           # median seconds inside: more than one tick after the first means they stayed
RADIUS_STEP = 1.0      # one proposal widens a radius by at most this many yards, never past the spell's effect radius
MIN_CASTS = 3          # independent casts of the mechanic, across at least MIN_PULLS pulls
MIN_PULLS = 2
RADIUS_AREAS = frozenset({"dest", "caster", "nearest", "line", "ring"})  # native reads rule.radius for these
PILE_MIN = 3           # distinct kickers on one enemy cast
RUNOUT_WINDOW_S = 12   # seconds after the cast a run-out is followed
DEATH_LOOKBACK_S = 3.0
LOG_MAX_BYTES = 128 * 1024 * 1024   # a combat log read stops here (the debrief's native reader stops at 32 MiB)
LOG_MAX_EVENTS = 2_000_000
CAST_MERGE_S = 1.0                   # casts of one mechanic by one source this close are one cast (a trigger and its cast)
LEVER_KINDS = frozenset({"avoid_ground", "move_out_cone"})
KICKS = frozenset({72, 1671, 1672, 29704, 6552, 6554, 1766, 1767, 1768, 1769, 38768, 2139, 47528, 57994, 19647,
                   15487, 34490, 19675, 16979, 24259})
EVENTS = frozenset({"SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE", "RANGE_DAMAGE", "SWING_DAMAGE", "ENVIRONMENTAL_DAMAGE",
                    "SPELL_AURA_APPLIED", "SPELL_AURA_REMOVED", "UNIT_DIED", "SPELL_CAST_START",
                    "SPELL_CAST_SUCCESS", "SPELL_INTERRUPT"})
DAMAGE = frozenset({"SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE", "RANGE_DAMAGE"})
BASIS = {
    "episode": "one member inside a hazard: an area aura applied to removed, else first to last damage tick; debuff auras never count",
    "role": "roles are the stored pull's roles; a role under the minimum n is listed, never used",
    "killing_blow": "the last damage on a dying member within 3 s before the death",
    "pile_on": "3 or more members kicking one enemy within 1.5 s; whether the cast was uninterruptible is not provable from a log",
    "run_out": "tg_track is 1 Hz: seconds to leave the radius are whole seconds from the cast second",
    "thresholds": f"a lever changes only with at least {MIN_EPISODES} episodes by {MIN_MEMBERS} members and a median "
                  f"of {STAY_S} s inside, from at least {MIN_CASTS} casts across {MIN_PULLS} or more pulls; a radius is widened only "
                  f"below the spell's effect radius and never past it; a role needs {MIN_ROLE_N} episodes by "
                  f"{MIN_MEMBERS} members with its own median of {STAY_S} s",
}


def code(value, default="unknown"):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:-]{0,95}", value) else default


def _player(text):
    try:
        value = int(text, 16)
    except (TypeError, ValueError):
        return None
    return value if 0 < value < 2**32 else None


def _stamp(date, clock, year, tz):
    month, day = (int(x) for x in date.split("/"))
    hour, minute, rest = clock.split(":")
    hour, minute = int(hour), int(minute)
    sec, _, frac = rest.partition(".")
    sec, milli = int(sec), int((frac + "000")[:3]) if frac else 0
    return datetime(year, month, day, hour, minute, sec, milli * 1000, tzinfo=tz).timestamp()


def find_combat_log(root: Path, raid) -> Path | None:
    """The combatlogs file of this raid's local date, preferring one named for its raid key and size."""
    folder = root / "telemetry" / "combatlogs"
    if not folder.is_dir() or folder.is_symlink():
        return None
    day = datetime.fromtimestamp(raid["started"]).strftime("%Y-%m-%d")
    names = sorted(p for p in folder.glob(f"{day}-*.txt") if p.is_file() and not p.is_symlink())
    exact = [p for p in names if f"{raid['raid_key']}{raid['size']}" in p.name]
    return (exact or names or [None])[0]


def spell_maps(pulls):
    """Per pull id: {spell id: mechanic} over its boss's hit and cast ids at its difficulty."""
    out = {}
    for pull in pulls:
        book = raidplay.playbook_for(pull["map"], pull["boss_id"], pull["difficulty"])
        table = {}
        if book:
            for m in book.mechanics:
                for spell in (*m.hit_ids(book.difficulty), *m.spell_ids(book.difficulty)):
                    table.setdefault(spell, m)
        out[pull["id"]] = table
    return out


def check_log_path(path):
    """A combat log must be a plain file: no link or junction anywhere on its path, within the byte cap."""
    path = Path(path)
    if _linked(path):
        raise ValueError("combat log path is a link or junction")
    if not path.is_file():
        raise ValueError("combat log is not a file")
    if path.stat().st_size > LOG_MAX_BYTES:
        raise ValueError(f"combat log is over {LOG_MAX_BYTES >> 20} MiB")
    return path


def read_log(path: Path, pulls, maps, year, tz=None, area=None, *, deadline=None, issues=None,
             byte_limit=LOG_MAX_BYTES, event_limit=LOG_MAX_EVENTS):
    """One bounded streaming pass: per pull the player damage, mechanic auras, deaths, mechanic casts and kick attempts.

    The file is opened with shared handles and its identity checked against the path; the read stops at the byte,
    event or deadline cap (noted in `issues`, so the counts are lower bounds); an oversized line is skipped."""
    issues = issues if issues is not None else Counter()
    before = Path(path).stat(follow_symlinks=False)
    spans = sorted(((p["start_ms"] / 1000 - 1.0, p["end_ms"] / 1000 + DEATH_LOOKBACK_S, p) for p in pulls),
                   key=lambda s: s[0])
    starts = [s[0] for s in spans]
    ev = {p["id"]: dict(damage=[], episodes=[], open={}, deaths=[], casts=set(), enemy=[], kicks=[], lines=0)
          for p in pulls}
    seen = read = lines = 0
    last_at = 0.0
    with _open_shared(Path(path)) as stream:
        opened = os.fstat(stream.fileno())
        if _linked(Path(path)) or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            issues["changed_file"] += 1
            raise ValueError("combat log changed while opening")
        while True:
            raw = stream.readline(MAX_LINE + 1)
            if not raw:
                break
            read += len(raw)
            lines += 1
            if read > byte_limit or seen >= event_limit or (lines % 4096 == 0 and deadline is not None
                                                            and time.monotonic() >= deadline):
                issues["read_budget"] += 1
                break
            if len(raw) > MAX_LINE:
                issues["oversized_line"] += 1
                while raw and not raw.endswith(b"\n"):
                    raw = stream.readline(MAX_LINE + 1)
                continue
            line = raw.decode("utf-8", "replace")
            head, sep, rest = line.partition("  ")
            if not sep:
                continue
            kind = rest.partition(",")[0]
            if kind not in EVENTS:
                continue
            seen += 1
            parts = head.split(" ")
            if len(parts) != 2:
                continue
            try:
                at = _stamp(parts[0], parts[1], year, tz)
            except (ValueError, OverflowError):
                continue
            last_at = max(last_at, at)
            i = bisect.bisect_right(starts, at) - 1
            if i < 0 or at > spans[i][1]:
                continue
            pull = spans[i][2]
            f = next(csv.reader(io.StringIO(rest.rstrip("\r\n"))), [])
            if len(f) < 7:
                continue
            e, table = ev[pull["id"]], maps[pull["id"]]
            e["lines"] += 1
            src, dest = _player(f[1]), _player(f[4])
            if kind in DAMAGE and dest and len(f) > 10:
                e["damage"].append((at, dest, int(f[7]), int(f[10]), kind == "SPELL_PERIODIC_DAMAGE"))
            elif kind == "SWING_DAMAGE" and dest and len(f) > 7:
                e["damage"].append((at, dest, 0, int(f[7]), False))
            elif kind == "ENVIRONMENTAL_DAMAGE" and dest and len(f) > 8:
                e["damage"].append((at, dest, -1, int(f[8]), False))
            elif kind == "UNIT_DIED" and dest:
                e["deaths"].append((at, dest))
            elif kind in ("SPELL_AURA_APPLIED", "SPELL_AURA_REMOVED") and dest and len(f) > 7:
                spell = int(f[7])
                if spell in table and area is not None and area(spell):
                    key = (dest, spell)
                    if kind == "SPELL_AURA_APPLIED":
                        e["open"].setdefault(key, at)
                    elif key in e["open"]:
                        e["episodes"].append((dest, spell, e["open"].pop(key), at, False))
            elif kind in ("SPELL_CAST_START", "SPELL_CAST_SUCCESS") and len(f) > 7:
                spell = int(f[7])
                if not src and f[1].startswith("0xF13"):
                    if spell in table and kind == "SPELL_CAST_SUCCESS":
                        e["casts"].add((f[1], spell, round(at, 1), bool(_player(f[4]))))
                    if kind == "SPELL_CAST_START":
                        e["enemy"].append((at, f[1], spell))
                elif src and kind == "SPELL_CAST_SUCCESS" and spell in KICKS and f[4].startswith("0xF13"):
                    e["kicks"].append((at, src, f[4], False))
            elif kind == "SPELL_INTERRUPT" and src and f[4].startswith("0xF13"):
                e["kicks"].append((at, src, f[4], True))
    stopped = bool(issues["read_budget"])
    for p in pulls:
        e = ev[p["id"]]
        # An aura still open is censored: at the pull's end, or at the last time read when a budget stopped the read.
        close = p["end_ms"] / 1000
        for (guid, spell), began in e["open"].items():
            e["episodes"].append((guid, spell, began, max(began, min(close, last_at)) if stopped else close, True))
        e["open"] = {}
    return ev, seen


def _median(values):
    return round(statistics.median(values), 2) if values else None


def _bucket(pull_rows):
    return {"n": len(pull_rows), "median_s": _median(pull_rows)}


def pile_ons(e):
    """Kicks on one enemy within 1.5 s of each other by PILE_MIN or more distinct members: a pile-on. Its spell is
    that unit's latest cast start within 6 s before the first kick, else 0."""
    starts = defaultdict(list)
    for at, unit, spell in sorted(e["enemy"]):
        starts[unit].append((at, spell))
    by_unit = defaultdict(list)
    for at, src, unit, landed in sorted(e["kicks"]):
        by_unit[unit].append((at, src, landed))
    out = []
    for unit, rows in sorted(by_unit.items()):
        casts = [s[0] for s in starts.get(unit, ())]
        group = []
        for row in rows + [None]:
            # A window runs from its first kick; a later cast of the same unit starts a new group.
            if group and (row is None or row[0] - group[0][0] > 1.5
                          or any(group[0][0] < c <= row[0] for c in casts)):
                kickers = {r[1] for r in group}
                if len(kickers) >= PILE_MIN:
                    prior = [s for s in starts.get(unit, ()) if 0 <= group[0][0] - s[0] <= 6.0]
                    out.append(dict(spell=prior[-1][1] if prior else 0, kickers=len(kickers),
                                    landed=any(r[2] for r in group)))
                group = []
            if row is not None:
                group.append(row)
    return out


def _merge_casts(casts):
    """One cast per pull and source: casts of a mechanic within CAST_MERGE_S are a trigger and its cast, not two."""
    out, last = set(), {}
    for pull_id, src, spell, at in sorted(casts, key=lambda c: (c[0], c[1], c[3])):
        if (pull_id, src) not in last or at - last[pull_id, src] > CAST_MERGE_S:
            out.add((pull_id, src, spell, at))
        last[pull_id, src] = at
    return out


def _roles_of(pulls_rows, conn):
    roles = defaultdict(dict)
    marks = ",".join("?" * len(pulls_rows)) or "NULL"
    for row in conn.execute(f"SELECT pull,guid,role FROM tg_member WHERE pull IN ({marks})", [p["id"] for p in pulls_rows]):
        roles[row["pull"]][row["guid"]] = row["role"] if row["role"] in ROLES else "unknown"
    return roles


def _table(map_id, boss_id, difficulty):
    return spell_maps([dict(id=0, map=map_id, boss_id=boss_id, difficulty=difficulty)])[0]


def attribute(conn, raid, pulls, *, maps, log=None, owner=None, year=None, tz=None, book=None, tg=None,
              deadline=None):
    """Mechanic clusters over the raid's complete pulls from the stored tg_ evidence (`tg`: the debrief's per-boss
    hits, deaths and failures) and, when a combat log matches, from the log, which adds time inside and a cross-check."""
    roles = _roles_of(pulls, conn)
    area = (lambda spell: bool((book.geometry(spell) or (0, False))[1])) if book is not None else (lambda spell: False)
    ev, seen, log_issues = ({}, 0, Counter())
    if log is not None:
        ev, seen = read_log(log, pulls, maps, year or datetime.fromtimestamp(raid["started"]).year, tz, area,
                            deadline=deadline, issues=log_issues)
    clusters = {}
    deaths, tg_deaths, piles, coverage = Counter(), Counter(), [], {
        "log_events": seen, "log_issues": log_issues, "pulls": len(pulls), "pulls_with_log": 0, "tg_deaths": 0, "tg_hits": 0}

    def cluster(map_id, boss_id, difficulty, mech):
        key = (boss_id, difficulty, mech.id)
        if key not in clusters:
            clusters[key] = dict(id=mech.id, name=mech.name, kind=mech.kind, handled_by=mech.handled_by,
                                 boss=boss_name(map_id, boss_id), boss_id=boss_id, map=map_id, difficulty=difficulty,
                                 casts=set(), cast_pulls=set(), hits=0, damage=0, eps=[], ep_basis=Counter(),
                                 re_entries=0, deaths=0, tg_hits=0, tg_damage=0, tg_members=set(), tg_deaths=0,
                                 failed=0)
        return clusters[key]

    for b in tg or ():
        if not b["pulls"]:
            continue
        table = _table(b["map"], b["boss_id"], b["difficulty"])
        who = {g: r for p in pulls if (p["map"], p["boss_id"], p["difficulty"]) == (b["map"], b["boss_id"], b["difficulty"])
               for g, r in roles[p["id"]].items()}
        for h in b["hits"]:
            mech = table.get(h["spell"])
            if mech:
                c = cluster(b["map"], b["boss_id"], b["difficulty"], mech)
                c["tg_hits"] += h["hits"]
                c["tg_damage"] += h["requested"]
                c["tg_members"].add(h["guid"])
                coverage["tg_hits"] += h["hits"]
        for d in b["deaths"]:
            mech = table.get(d["spell"])
            tg_deaths[(b["boss_id"], mech.id if mech else ("melee_or_unmapped" if not d["spell"] else f"spell:{d['spell']}"),
                       who.get(d["guid"], "unknown"))] += d["count"]
            if mech:
                cluster(b["map"], b["boss_id"], b["difficulty"], mech)["tg_deaths"] += d["count"]
        distinct = {m.id: m for m in table.values()}.values()      # a mechanic is in the table once per spell id
        for f in b["failures"]:
            named = [m for m in distinct if (c := raidplay.load().check(m.check)) and f["key"] in c.names]
            exact = [m for m in named if m.name.casefold() == str(f["key"]).casefold()]
            # Mechanics that share a checker: the one named like the failure, or the only one; else none.
            for mech in exact or (named if len(named) == 1 else []):
                cluster(b["map"], b["boss_id"], b["difficulty"], mech)["failed"] += f["count"]

    for pull in pulls:
        coverage["tg_deaths"] += conn.execute("SELECT count(*) FROM tg_death WHERE pull=?", (pull["id"],)).fetchone()[0]
        table, who = maps[pull["id"]], roles[pull["id"]]
        e = ev.get(pull["id"])
        if not e:
            continue
        if e["lines"]:
            coverage["pulls_with_log"] += 1
        head = (pull["map"], pull["boss_id"], pull["difficulty"])
        for src, spell, at, _ in e["casts"]:
            if spell in table:
                c = cluster(*head, table[spell])
                c["casts"].add((pull["id"], src, spell, at))
                c["cast_pulls"].add(pull["id"])
        for at, guid, spell, amount, _ in e["damage"]:
            if guid != owner and spell in table and at <= pull["end_ms"] / 1000 + 1.0:
                c = cluster(*head, table[spell])
                c["hits"] += 1
                c["damage"] += amount
        episodes = [(g, s, a, z, "aura_censored" if cut else "aura") for g, s, a, z, cut in e["episodes"] if g != owner]
        again = Counter((g, s) for g, s, *_ in episodes)
        for (g, s), n in again.items():
            if n > 1:
                cluster(*head, table[s])["re_entries"] += n - 1
        used = set(again)
        by_key = defaultdict(list)
        for at, guid, spell, amount, periodic in e["damage"]:
            # A debuff's periodic ticks span the debuff, not the time inside: only an area aura's ticks may.
            if guid != owner and spell in table and (guid, spell) not in used and (not periodic or area(spell)):
                by_key[guid, spell].append(at)
        for (guid, spell), times in by_key.items():       # no area aura: first to last tick; ticks 3 s apart start a new one
            times.sort()
            begin = last = times[0]
            for t in times[1:] + [None]:
                if t is None or t - last > 3.0:
                    episodes.append((guid, spell, begin, last, "damage_span"))
                    begin = t
                if t is not None:
                    last = t
        for guid, spell, began, ended, basis in episodes:
            c = cluster(*head, table[spell])
            seconds = max(0.0, ended - began)
            c["eps"].append((guid, who.get(guid, "unknown"), seconds, basis))
            c["ep_basis"][basis] += 1
        for at, guid in e["deaths"]:
            if guid == owner or not pull["start_ms"] / 1000 - 1 <= at <= pull["end_ms"] / 1000 + 1:
                continue
            recent = [d for d in e["damage"] if d[1] == guid and 0 <= at - d[0] <= DEATH_LOOKBACK_S]
            spell = max(recent, key=lambda d: d[0])[2] if recent else None
            mech = table.get(spell) if spell is not None else None
            deaths[(pull["boss_id"], mech.id if mech else ("environment" if spell == -1 else
                    "melee_or_unmapped" if spell in (0, None) else f"spell:{spell}"), who.get(guid, "unknown"))] += 1
            if mech:
                cluster(*head, mech)["deaths"] += 1
        piles += [dict(boss=boss_name(pull["map"], pull["boss_id"]), **p) for p in pile_ons(e)]
    for c in clusters.values():
        c["casts"] = _merge_casts(c["casts"])
    return dict(clusters=list(clusters.values()), deaths=deaths, tg_deaths=tg_deaths, pile_ons=piles,
                coverage=coverage, roles=roles, ev=ev)


def run_outs(conn, pulls, maps, ev_casts, roles, owner):
    """Seconds from the cast second to leaving the mechanic's radius, per role, from the stored 1 Hz tracks."""
    out = []
    for pull in pulls:
        for mech in {m.id: m for m in maps[pull["id"]].values() if m.kind == "run_out_debuff"}.values():
            key = DIFFICULTY_KEYS[pull["difficulty"]]
            radius = mech.number("radius", key)
            # Only a cast with no player target is centred on the caster; a debuff on a player is centred on that player.
            casts = sorted({at for (_, spell, at, targeted) in ev_casts.get(pull["id"], ())
                            if spell in mech.spell_ids(key)[:1] and not targeted})
            if not radius or not casts:
                continue
            tracks = {}
            for row in conn.execute("SELECT who,data FROM tg_track WHERE pull=?", (pull["id"],)):
                try:
                    d = json.loads(row["data"])
                    tracks[row["who"]] = dict(zip(d["at_s"], zip(d["xs"], d["ys"])))
                except (TypeError, ValueError, KeyError):
                    continue
            boss = tracks.get(0)
            if not boss:
                continue
            seconds, censored = defaultdict(list), Counter()
            for at in casts:
                second = at - pull["start_ms"] / 1000
                for guid, track in tracks.items():
                    role = roles[pull["id"]].get(guid)
                    if guid == 0 or guid == owner or role is None:
                        continue
                    ticks = [s for s in sorted(track) if second <= s <= second + RUNOUT_WINDOW_S and s in boss]
                    dist = [math.dist(track[s], boss[s]) / 10 for s in ticks]
                    if not ticks or dist[0] >= radius:
                        continue
                    left = next((s for s, d in zip(ticks, dist) if d >= radius), None)
                    if left is None:
                        censored[role] += 1
                    else:
                        seconds[role].append(left - second)
            out.append(dict(id=mech.id, name=mech.name, boss=boss_name(pull["map"], pull["boss_id"]), radius=radius,
                            handled_by=mech.handled_by, casts=len(casts),
                            roles={r: dict(_bucket(seconds.get(r, [])), not_left=censored[r])
                                   for r in sorted(set(seconds) | set(censored))}))
    return out


def _effect_radius(book, mech, key):
    """The largest effect radius of the mechanic's spells at a difficulty (yards), None when the book cannot say."""
    if book is None:
        return None
    radii = [g[0] for s in (*mech.hit_ids(key), *mech.spell_ids(key)) if (g := book.geometry(s)) and g[0] > 0]
    return max(radii) if radii else None


def decide(cluster, *, book=None, min_episodes=MIN_EPISODES, min_members=MIN_MEMBERS, min_casts=MIN_CASTS):
    """One cluster to a lever change, or the reason it is not one. Deterministic.

    A radius is widened only when the stored radius is below the spell's own effect radius, and never past it: a
    playbook radius that already covers the spell leaves the time inside to the responder's latency and the walk.
    """
    m = raidplay.mechanic(cluster["id"])
    key = DIFFICULTY_KEYS[cluster["difficulty"]]
    eps = cluster["eps"]
    n, members = len(eps), len({e[0] for e in eps})
    casts, cast_pulls = len(cluster["casts"]), len(cluster["cast_pulls"])
    by_role = defaultdict(list)
    for e in eps:
        by_role[e[1]].append(e)
    roles = {r: _bucket([e[2] for e in v]) | dict(members=len({e[0] for e in v})) for r, v in sorted(by_role.items())}
    median = _median([e[2] for e in eps])
    base = dict(id=cluster["id"], name=cluster["name"], boss=cluster["boss"], difficulty=key, kind=cluster["kind"],
                handled_by=cluster["handled_by"], casts=casts, cast_pulls=cast_pulls, hits=cluster["hits"],
                tg_hits=cluster["tg_hits"], tg_members=len(cluster["tg_members"]), tg_deaths=cluster["tg_deaths"],
                failed=cluster["failed"], episodes=n, members=members, median_s=median, roles=roles,
                deaths=cluster["deaths"], basis=dict(cluster["ep_basis"]), re_entries=cluster["re_entries"],
                evidence_needed=[])
    if cluster["handled_by"] == "playerbots":
        return dict(base, lever=None, reason="stock_playerbots: the playerbots raid code moves the bodies; no playbook key does")
    if not m.responder_roles():
        return dict(base, lever=None, reason="no_responder_lever: the responder does not act on this mechanic")
    if cluster["kind"] not in LEVER_KINDS:
        return dict(base, lever=None, reason=f"no_radius_lever_for_kind: no radius lever for a {cluster['kind']} mechanic")
    need = []
    if casts < min_casts or cast_pulls < MIN_PULLS:
        need.append(f"at least {min_casts} casts across {MIN_PULLS} or more pulls (have {casts} across {cast_pulls})")
    if n < min_episodes or members < min_members:
        need.append(f"at least {min_episodes} episodes by {min_members} members (have {n} by {members})")
    gated = not need
    if m.handled_by == "partial" and gated:
        for role in m.roles:
            rows = by_role.get(role, [])
            if (role not in m.responder_roles() and len(rows) >= MIN_ROLE_N and len({e[0] for e in rows}) >= min_members
                    and _median([e[2] for e in rows]) >= STAY_S):
                return dict(base, lever=dict(key="respond_roles", add=role))
    if not eps:
        return dict(base, lever=None, reason="no_time_inside: no episode from a log", evidence_needed=need + ["a combat log of the raid"])
    if median < STAY_S:
        return dict(base, lever=None, reason=f"left_in_time: median {median} s inside, under {STAY_S} s")
    if m.area not in RADIUS_AREAS:
        return dict(base, lever=None, reason=f"no_lever_for_area: native does not read a radius for area {m.area or 'none'}")
    stored, spell_radius = m.number("radius", key), _effect_radius(book, m, key)
    if not stored:
        return dict(base, lever=None, reason="no_radius")
    if spell_radius is None:
        return dict(base, lever=None, reason="spell_radius_unknown: no spell book (pass --dbc-dir)",
                    evidence_needed=need + ["Spell.dbc and SpellRadius.dbc"])
    if stored >= spell_radius:
        return dict(base, lever=None, reason=f"exit_latency: the stored radius {stored:g} yd already covers the spell's "
                    f"effect radius {spell_radius:g} yd, so the time inside is responder latency and the walk (native "
                    "timing or the humanizer), not a playbook key",
                    evidence_needed=need + ["each member's distance from the zone centre when the aura ends (tg_track "
                                            "or a higher-rate track), to show exits that end inside radius + reach"])
    if not gated:
        return dict(base, lever=None, reason="below_min_n: " + "; ".join(need), evidence_needed=need)
    new = min(stored + RADIUS_STEP, spell_radius)
    return dict(base, lever=dict(key="radius", old=stored, new=int(new) if float(new).is_integer() else new,
                                 spell_radius=spell_radius))


def edit_playbook(text, mechanic_id, change, difficulties, key):
    """The playbook text with one lever changed for one difficulty; ValueError when it cannot be done safely."""
    lines = text.split("\n")
    start = next((i for i, l in enumerate(lines) if l.strip() == f'id = "{mechanic_id}"'), None)
    if start is None:
        raise ValueError("mechanic not found")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("[[")), len(lines))
    name = change["key"]
    at = next((i for i in range(start, end) if re.match(rf"{name}\s*=", lines[i])), None)
    if name == "radius":
        if at is None:
            raise ValueError("radius line not found")
        value = lines[at].split("=", 1)[1].strip()
        if re.fullmatch(r"[0-9.]+", value):
            parts = ", ".join(f'"{d}" = {change["new"] if d == key else value}' for d in difficulties)
            lines[at] = f"radius = {{ {parts} }}"
        else:
            hit = re.search(rf'"{re.escape(key)}"\s*=\s*[0-9.]+', value)
            if not hit:
                raise ValueError("no explicit radius for this difficulty")
            lines[at] = f'radius = {value[:hit.start()]}"{key}" = {change["new"]}{value[hit.end():]}'
    elif name == "respond_roles":
        if at is None:
            raise ValueError("respond_roles line not found")
        current = tomllib.loads(lines[at])["respond_roles"]
        lines[at] = "respond_roles = [" + ", ".join(f'"{r}"' for r in ROLES if r in (*current, change["add"])) + "]"
    return "\n".join(lines)


def build_proposal(raid, findings, playbook_files, *, now=None):
    """(diff text, edits, notes): a unified diff per playbook file, each edit proven to still load."""
    edits, notes, texts, changed = [], [], dict(playbook_files), {}
    for f in findings:
        lever = f["lever"]
        if not lever:
            continue
        book = raidplay.load()
        mech = raidplay.mechanic(f["id"])
        raid_key = next(r for r in book.raids.values() if any(m.id == mech.id for b in r.bosses for m in b.mechanics))
        name = f"{raid_key.key}.toml"
        try:
            new = edit_playbook(texts[name], f["id"], lever, raid_key.difficulties, f["difficulty"])
            raidplay.load_files({n: t.encode() for n, t in {**texts, name: new}.items()})
        except (ValueError, raidplay.PlaybookError, KeyError) as exc:
            notes.append(dict(id=f["id"], skipped=f"edit_failed: {type(exc).__name__}"))
            continue
        texts[name] = new
        changed[name] = True
        edits.append(dict(id=f["id"], file=name, **lever, difficulty=f["difficulty"]))
    diff = "".join("".join(difflib.unified_diff(
        [l + "\n" for l in playbook_files[n].split("\n")], [l + "\n" for l in texts[n].split("\n")],
        fromfile=f"a/mind/leeroy_mind/raidplay/data/{n}", tofile=f"b/mind/leeroy_mind/raidplay/data/{n}"))
        for n in sorted(changed))
    return diff, edits, notes


def playbook_texts():
    folder = resources.files("leeroy_mind.raidplay") / "data"
    return {f.name: f.read_bytes().decode().replace("\r\n", "\n") for f in folder.iterdir() if f.name.endswith(".toml")}


RUNOUT_WORDS = {
    "playerbots": "Stock playerbots handles it: the fix is in the playerbots code, not a playbook key.",
    "partial": "Stock playerbots covers only part of it; the playbook's responder acts on the rest, so read its rows.",
    "none": "Stock playerbots does nothing here; the playbook's responder acts on it where its area allows.",
}


def render(raid, report):
    """The Markdown rationale: counts and ids only."""
    r = report
    lines = [f"# Debrief proposal: raid {raid['raid_id']} ({raid['raid_key']} {raid['size']})", "",
             "Never applied automatically. A reviewer turns the diff into a PR (or discards it).", "",
             "## Evidence", "",
             f"- Pulls read: {r['coverage']['pulls']}, with a combat log: {r['coverage']['pulls_with_log']}; "
             f"log events read: {r['coverage']['log_events']}; stored hits mapped to mechanics: {r['coverage']['tg_hits']}; "
             f"stored deaths: {r['coverage']['tg_deaths']}.",
             f"- Thresholds: {BASIS['thresholds']}.", ""]
    changes = [f for f in r["findings"] if f["lever"]]
    lines += ["## Proposed changes", ""] if changes else ["## Proposed changes", "", "None: no cluster met the thresholds.", ""]
    for f in changes:
        lv = f["lever"]
        what = (f"`radius` {lv['old']:g} -> {lv['new']:g} yards (the spell's effect radius is {lv['spell_radius']:g})"
                if lv["key"] == "radius" else f"`respond_roles` adds `{lv['add']}`")
        lines += [f"### {f['boss']}: {f['name']} (`{f['id']}`, {f['difficulty']})", "",
                  f"- Lever: {what}, bounded (+{RADIUS_STEP:g} yd at most, never past the spell's effect radius).",
                  f"- Evidence: {f['episodes']} episodes by {f['members']} members from {f['casts']} cast(s), "
                  f"in {f['cast_pulls']} pull(s), median {f['median_s']} s inside ({f['basis']}), {f['hits']} logged hits, "
                  f"{f['tg_hits']} stored hits, {f['deaths']} deaths.",
                  "- By role: " + ", ".join(f"{k} n={v['n']} median={v['median_s']}" for k, v in f["roles"].items()) +
                  f" (a role under n={MIN_ROLE_N} is not a finding).",
                  f"- Responder: {f['responses']['activations']} activation(s) logged, {f['responses']['moved']} bots issued movement.",
                  "- Caveat: a radius change moves where the responder sends bots; it does not make them walk faster.",
                  ""]
    lines += ["## Not a playbook lever", ""]
    other = [f for f in r["findings"] if not f["lever"] and max(f["hits"], f["tg_hits"], f["episodes"]) >= MIN_ROLE_N]
    for f in other:
        lines.append(f"- {f['boss']}: {f['name']} (`{f['id']}`): {f['hits']} logged and {f['tg_hits']} stored hits, "
                     f"{f['episodes']} episodes from {f['casts']} cast(s), {f['deaths']} logged and {f['tg_deaths']} "
                     f"stored deaths. {f['reason']}.")
    for p in r["run_outs"]:
        roles = ", ".join((f"{k} median {v['median_s']} s (n={v['n']}, not left {v['not_left']})" if v["n"] else
                           f"{k} never left in {RUNOUT_WINDOW_S} s ({v['not_left']} members)") for k, v in p["roles"].items())
        lines.append(f"- {p['boss']}: {p['name']} run-out to {p['radius']:g} yd after {p['casts']} cast(s): {roles}. "
                     f"{RUNOUT_WORDS[p['handled_by']]} ({BASIS['run_out']}).")
    if r["pile_ons"]:
        landed = sum(p["landed"] for p in r["pile_ons"])
        lines.append(f"- Interrupt pile-ons: {len(r['pile_ons'])} enemy casts drew {PILE_MIN} or more kickers "
                     f"({landed} interrupted), most {max(p['kickers'] for p in r['pile_ons'])}. This is the raid brain's "
                     "interrupt assignment (#599), not a playbook lever.")
    needed = [f for f in r["findings"] if not f["lever"] and f["evidence_needed"] and max(f["hits"], f["tg_hits"], f["episodes"]) >= MIN_ROLE_N]
    if needed:
        lines += ["", "## Evidence needed before a lever could change", ""]
        lines += [f"- {f['boss']}: {f['name']}: " + "; ".join(f["evidence_needed"]) for f in needed]
    for title, table in (("Deaths by killing blow (log)", r["deaths"]), ("Deaths by stored killing blow", r["tg_deaths"])):
        if table:
            lines += ["", f"## {title}", ""]
            lines += [f"- boss {b}, {s}, {role}: {n}" for (b, s, role), n in sorted(table.items())]
    return "\n".join(lines) + "\n"


def propose(conn, raid, pulls, *, root: Path, log=None, owner=None, responses=None, tz=None, deadline=None,
            min_episodes=MIN_EPISODES, min_members=MIN_MEMBERS, min_casts=MIN_CASTS, out_dir=None, now=None,
            book=None, tg=None):
    """Attribute, decide, and (with out_dir) write `<date>-raid-<id>.diff` and `.md`. Returns the summary."""
    pulls = [p for p in pulls if p["complete"] and p["outcome"] in ("killed", "wiped")]
    maps = spell_maps(pulls)
    attr = attribute(conn, raid, pulls, maps=maps, log=log, owner=owner, tz=tz, book=book, tg=tg, deadline=deadline)
    findings = []
    for c in sorted(attr["clusters"], key=lambda c: (c["boss_id"], c["id"])):
        f = decide(c, book=book, min_episodes=min_episodes, min_members=min_members, min_casts=min_casts)
        f["responses"] = (responses or {}).get(f["id"], dict(activations=0, moved=0))
        findings.append(f)
    merged = {}
    for f in findings:                                    # one row per mechanic and difficulty
        merged[f["id"], f["difficulty"]] = f
    findings = list(merged.values())
    outs = []
    if log is not None:
        outs = run_outs(conn, pulls, maps, {pid: v["casts"] for pid, v in attr["ev"].items()}, attr["roles"], owner)
    report = dict(findings=findings, deaths=attr["deaths"], tg_deaths=attr["tg_deaths"], pile_ons=attr["pile_ons"], run_outs=outs,
                  coverage=attr["coverage"])
    texts = playbook_texts()
    diff, edits, notes = build_proposal(raid, findings, texts)
    summary = dict(raid=raid["raid_id"], proposals=len(edits), edits=edits, skipped=notes,
                   findings=findings,
                   not_levers=sum(1 for f in findings if not f["lever"]), pile_ons=len(attr["pile_ons"]),
                   run_outs=outs, coverage=dict(attr["coverage"], log_issues=dict(attr["coverage"]["log_issues"])),
                   evidence=BASIS)
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.fromtimestamp(raid["started"]).strftime("%Y-%m-%d")
        stem = out_dir / f"{stamp}-raid-{raid['raid_id']}"
        summary["overwrote"] = [s.name for s in (stem.with_suffix(".md"), stem.with_suffix(".diff")) if s.exists()]
        stem.with_suffix(".md").write_bytes(render(raid, report).encode())
        summary["files"] = [stem.with_suffix(".md").name]
        if edits:
            stem.with_suffix(".diff").write_bytes(diff.encode())
            summary["files"].append(stem.with_suffix(".diff").name)
        else:                                             # an earlier run's diff for this raid no longer stands
            stem.with_suffix(".diff").unlink(missing_ok=True)
    return summary


def debrief_proposals(conn, *, root: Path, native_dir: Path, raid_id=None, combat_log=None, out_dir=None, tz=None,
                      deadline=None, min_episodes=MIN_EPISODES, min_members=MIN_MEMBERS, min_casts=MIN_CASTS, book=None):
    """`training debrief --propose`: the stored raid (latest completed by default), its combat log if one matches."""
    from .debrief import raid_debrief
    base = raid_debrief(conn, data=root, native_dir=native_dir, raid_id=raid_id, deadline=deadline, tz=tz)
    if base["raid"] is None:
        return dict(proposals=0, issues=base["issues"])
    raid = conn.execute("SELECT * FROM guild_raid WHERE raid_id=?", (base["raid"]["id"],)).fetchone()
    pulls = [dict(r) for r in conn.execute(
        "SELECT id,map,boss_id,difficulty,outcome,start_ms,end_ms,complete FROM tg_pull WHERE raid_id=? "
        "ORDER BY start_ms,id", (raid["raid_id"],))]
    row = conn.execute("SELECT value FROM meta WHERE key='human_guid'").fetchone()
    owner = int(row[0]) if row and str(row[0]).isdigit() else None
    log = check_log_path(combat_log) if combat_log else find_combat_log(root, raid)
    if log is not None and not combat_log:
        log = check_log_path(log)
    responses = {m["id"]: dict(activations=m["activations"], moved=m["moved_total"])
                 for b in base["bosses"] for m in b["mechanics"] if m["activations"]}
    out = propose(conn, raid, pulls, root=root, log=log, owner=owner, responses=responses, tz=tz, deadline=deadline,
                  min_episodes=min_episodes, min_members=min_members, min_casts=min_casts, out_dir=out_dir,
                  book=book, tg=base["bosses"])
    out["combat_log"] = log.name if log else None
    return out
