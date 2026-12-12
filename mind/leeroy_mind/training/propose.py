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
import tomllib
from collections import Counter, defaultdict
from datetime import datetime
from importlib import resources
from pathlib import Path

from leeroy_mind import raidplay
from leeroy_mind.raidplay import DIFFICULTY_KEYS, ROLES
from leeroy_mind.wow import boss_name

MIN_EPISODES = 10      # members caught by one mechanic, summed over the raid, before it may change a lever
MIN_MEMBERS = 5        # distinct members among them
MIN_ROLE_N = 4         # episodes a role needs before its own number is a finding (else only listed)
STAY_S = 1.0           # median seconds inside: more than one tick after the first means they stayed
RADIUS_STEP = 1.0      # one proposal widens a radius by at most this many yards ...
RADIUS_CAP = 1.25      # ... and never above this multiple of the stored value
PILE_MIN = 3           # distinct kickers on one enemy cast
RUNOUT_WINDOW_S = 12   # seconds after the cast a run-out is followed
DEATH_LOOKBACK_S = 3.0
LEVER_KINDS = frozenset({"avoid_ground", "move_out_cone"})
KICKS = frozenset({72, 1671, 1672, 29704, 6552, 6554, 1766, 1767, 1768, 1769, 38768, 2139, 47528, 57994, 19647,
                   15487, 34490, 19675, 16979, 24259})
EVENTS = frozenset({"SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE", "RANGE_DAMAGE", "SWING_DAMAGE", "ENVIRONMENTAL_DAMAGE",
                    "SPELL_AURA_APPLIED", "SPELL_AURA_REMOVED", "UNIT_DIED", "SPELL_CAST_START",
                    "SPELL_CAST_SUCCESS", "SPELL_INTERRUPT"})
DAMAGE = frozenset({"SPELL_DAMAGE", "SPELL_PERIODIC_DAMAGE", "RANGE_DAMAGE"})
BASIS = {
    "episode": "an episode is one member's aura on a mechanic's hit spell, applied to removed (else its first to last damage tick)",
    "role": "roles are the stored pull's roles; a role under the minimum n is listed, never used",
    "killing_blow": "the last damage on a dying member within 3 s before the death",
    "pile_on": "3 or more members kicking one enemy within 1.5 s; whether the cast was uninterruptible is not provable from a log",
    "run_out": "tg_track is 1 Hz: seconds to leave the radius are whole seconds from the cast second",
    "thresholds": f"a lever changes only with at least {MIN_EPISODES} episodes by {MIN_MEMBERS} members and a median "
                  f"of {STAY_S} s inside; a role needs {MIN_ROLE_N}",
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
    month, day = int(date[:2]), int(date[3:5])
    hour, minute, sec = int(clock[:2]), int(clock[3:5]), int(clock[6:8])
    milli = int(clock[9:12]) if len(clock) >= 12 else 0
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


def read_log(path: Path, pulls, maps, year, tz=None):
    """One streaming pass: per pull the player damage, mechanic auras, deaths, mechanic casts and kick attempts."""
    spans = sorted(((p["start_ms"] / 1000 - 1.0, p["end_ms"] / 1000 + DEATH_LOOKBACK_S, p) for p in pulls),
                   key=lambda s: s[0])
    starts = [s[0] for s in spans]
    ev = {p["id"]: dict(damage=[], episodes=[], open={}, deaths=[], casts=set(), enemy=[], kicks=[], lines=0)
          for p in pulls}
    seen = 0
    with open(path, encoding="utf-8", errors="replace") as stream:
        for line in stream:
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
                e["damage"].append((at, dest, int(f[7]), int(f[10])))
            elif kind == "SWING_DAMAGE" and dest and len(f) > 7:
                e["damage"].append((at, dest, 0, int(f[7])))
            elif kind == "ENVIRONMENTAL_DAMAGE" and dest and len(f) > 8:
                e["damage"].append((at, dest, -1, int(f[8])))
            elif kind == "UNIT_DIED" and dest:
                e["deaths"].append((at, dest))
            elif kind in ("SPELL_AURA_APPLIED", "SPELL_AURA_REMOVED") and dest and len(f) > 7:
                spell = int(f[7])
                if spell in table:
                    key = (dest, spell)
                    if kind == "SPELL_AURA_APPLIED":
                        e["open"].setdefault(key, at)
                    elif key in e["open"]:
                        e["episodes"].append((dest, spell, e["open"].pop(key), at, False))
            elif kind in ("SPELL_CAST_START", "SPELL_CAST_SUCCESS") and len(f) > 7:
                spell = int(f[7])
                if not src and f[1].startswith("0xF13"):
                    if spell in table and kind == "SPELL_CAST_SUCCESS":
                        e["casts"].add((f[1], spell, round(at, 1)))
                    if kind == "SPELL_CAST_START":
                        e["enemy"].append((at, f[1], spell))
                elif src and kind == "SPELL_CAST_SUCCESS" and spell in KICKS and f[4].startswith("0xF13"):
                    e["kicks"].append((at, src, f[4], False))
            elif kind == "SPELL_INTERRUPT" and src and f[4].startswith("0xF13"):
                e["kicks"].append((at, src, f[4], True))
    for p in pulls:
        e = ev[p["id"]]
        for (guid, spell), began in e["open"].items():
            e["episodes"].append((guid, spell, began, p["end_ms"] / 1000, True))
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
        group = [rows[0]]
        for row in rows[1:] + [None]:
            if row is None or row[0] - group[-1][0] > 1.5:
                kickers = {r[1] for r in group}
                if len(kickers) >= PILE_MIN:
                    prior = [s for s in starts.get(unit, ()) if 0 <= group[0][0] - s[0] <= 6.0]
                    out.append(dict(spell=prior[-1][1] if prior else 0, kickers=len(kickers),
                                    landed=any(r[2] for r in group)))
                group = [row] if row else []
            else:
                group.append(row)
    return out


def attribute(conn, raid, pulls, *, maps, log=None, owner=None, year=None, tz=None):
    """Mechanic clusters over the raid's complete pulls: {mechanics, deaths, pile_ons, run_outs, coverage}."""
    roles = defaultdict(dict)
    marks = ",".join("?" * len(pulls)) or "NULL"
    for row in conn.execute(f"SELECT pull,guid,role FROM tg_member WHERE pull IN ({marks})", [p["id"] for p in pulls]):
        roles[row["pull"]][row["guid"]] = row["role"] if row["role"] in ROLES else "unknown"
    ev, seen = ({}, 0)
    if log is not None:
        ev, seen = read_log(log, pulls, maps, year or datetime.fromtimestamp(raid["started"]).year, tz)
    clusters = {}
    deaths, piles, coverage = Counter(), [], {"log_events": seen, "pulls": len(pulls),
                                                            "pulls_with_log": 0, "tg_deaths": 0}

    def cluster(pull, mech):
        key = (pull["boss_id"], pull["difficulty"], mech.id)
        if key not in clusters:
            clusters[key] = dict(id=mech.id, name=mech.name, kind=mech.kind, handled_by=mech.handled_by,
                                 boss=boss_name(pull["map"], pull["boss_id"]), boss_id=pull["boss_id"], map=pull["map"],
                                 difficulty=pull["difficulty"], casts=0, hits=0, damage=0, episodes=[], members=set(),
                                 by_role=defaultdict(list), deaths=0, basis="none")
        return clusters[key]

    for pull in pulls:
        table, who = maps[pull["id"]], roles[pull["id"]]
        e = ev.get(pull["id"])
        if e and e["lines"]:
            coverage["pulls_with_log"] += 1
        if not e:
            continue
        for _, spell, _ in e["casts"]:
            if spell in table:
                cluster(pull, table[spell])["casts"] += 1
        for at, guid, spell, amount in e["damage"]:
            if guid != owner and spell in table and at <= pull["end_ms"] / 1000 + 1.0:
                c = cluster(pull, table[spell])
                c["hits"] += 1
                c["damage"] += amount
        episodes = [x for x in e["episodes"] if x[0] != owner]
        used = {(g, s) for g, s, *_ in episodes}
        by_key = defaultdict(list)
        for at, guid, spell, amount in e["damage"]:
            if guid != owner and spell in table and (guid, spell) not in used:
                by_key[guid, spell].append(at)
        for (guid, spell), times in by_key.items():       # no aura logged: first to last tick, ticks 3 s apart start a new one
            begin = last = times[0]
            for t in sorted(times[1:]) + [None]:
                if t is None or t - last > 3.0:
                    episodes.append((guid, spell, begin, last, False, "damage_span"))
                    begin = t
                if t is not None:
                    last = t
        for item in episodes:
            guid, spell, began, ended = item[:4]
            c = cluster(pull, table[spell])
            c["basis"] = "aura" if len(item) == 5 else "damage_span"
            seconds = max(0.0, ended - began)
            c["episodes"].append(seconds)
            c["members"].add(guid)
            c["by_role"][who.get(guid, "unknown")].append(seconds)
        for at, guid in e["deaths"]:
            if guid == owner or not pull["start_ms"] / 1000 - 1 <= at <= pull["end_ms"] / 1000 + 1:
                continue
            recent = [d for d in e["damage"] if d[1] == guid and 0 <= at - d[0] <= DEATH_LOOKBACK_S]
            spell = max(recent, key=lambda d: d[0])[2] if recent else None
            mech = table.get(spell) if spell is not None else None
            deaths[(pull["boss_id"], mech.id if mech else ("environment" if spell == -1 else
                    "melee_or_unmapped" if spell in (0, None) else f"spell:{spell}"), who.get(guid, "unknown"))] += 1
            if mech:
                cluster(pull, mech)["deaths"] += 1
        piles += [dict(boss=boss_name(pull["map"], pull["boss_id"]), **p) for p in pile_ons(e)]
    for pull in pulls:                                    # stored deaths count when the log is absent
        coverage["tg_deaths"] += conn.execute("SELECT count(*) FROM tg_death WHERE pull=?", (pull["id"],)).fetchone()[0]
    return dict(clusters=list(clusters.values()), deaths=deaths, pile_ons=piles, coverage=coverage, roles=roles, ev=ev)


def run_outs(conn, pulls, maps, ev_casts, roles, owner):
    """Seconds from the cast second to leaving the mechanic's radius, per role, from the stored 1 Hz tracks."""
    out = []
    for pull in pulls:
        for mech in {m.id: m for m in maps[pull["id"]].values() if m.kind == "run_out_debuff"}.values():
            key = DIFFICULTY_KEYS[pull["difficulty"]]
            radius = mech.number("radius", key)
            casts = sorted({at for (_, spell, at) in ev_casts.get(pull["id"], ()) if spell in mech.spell_ids(key)[:1]})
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
                            roles={r: dict(_bucket(v), not_left=censored[r]) for r, v in sorted(seconds.items())}))
    return out


def decide(cluster, *, min_episodes=MIN_EPISODES, min_members=MIN_MEMBERS):
    """One cluster to a lever change, or the reason it is not one. Deterministic."""
    m = raidplay.mechanic(cluster["id"])
    key = DIFFICULTY_KEYS[cluster["difficulty"]]
    n, members = len(cluster["episodes"]), len(cluster["members"])
    roles = {r: _bucket(v) for r, v in sorted(cluster["by_role"].items())}
    base = dict(id=cluster["id"], name=cluster["name"], boss=cluster["boss"], difficulty=key, kind=cluster["kind"],
                handled_by=cluster["handled_by"], casts=cluster["casts"], hits=cluster["hits"],
                episodes=n, members=members, median_s=_median(cluster["episodes"]), roles=roles,
                deaths=cluster["deaths"], basis=cluster["basis"])
    if cluster["handled_by"] == "playerbots":
        return dict(base, lever=None, reason="stock_playerbots: the playerbots raid code moves the bodies; no playbook key does")
    if cluster["kind"] not in LEVER_KINDS or not m.responder_roles():
        return dict(base, lever=None, reason="no_responder_lever: the responder does not act on this mechanic")
    if n < min_episodes or members < min_members:
        return dict(base, lever=None, reason=f"below_min_n: {n} episodes by {members} members, minimum "
                                             f"{min_episodes} by {min_members}")
    for role, b in roles.items():
        if b["n"] >= MIN_ROLE_N and role in m.roles and role not in m.responder_roles() and m.handled_by == "partial":
            return dict(base, lever=dict(key="respond_roles", add=role))
    if cluster["basis"] == "none":
        return dict(base, lever=None, reason="no_time_inside")
    if base["median_s"] is None or base["median_s"] < STAY_S:
        return dict(base, lever=None, reason=f"left_in_time: median {base['median_s']} s inside, under {STAY_S} s")
    old = m.number("radius", key)
    if not old:
        return dict(base, lever=None, reason="no_radius")
    new = int(min(old + RADIUS_STEP, math.floor(old * RADIUS_CAP)))
    if new <= old:
        return dict(base, lever=None, reason="radius_at_cap")
    return dict(base, lever=dict(key="radius", old=old, new=new))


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


def render(raid, report):
    """The Markdown rationale: counts and ids only."""
    r = report
    lines = [f"# Debrief proposal: raid {raid['raid_id']} ({raid['raid_key']} {raid['size']})", "",
             "Never applied automatically. A reviewer turns the diff into a PR (or discards it).", "",
             "## Evidence", "",
             f"- Pulls read: {r['coverage']['pulls']}, with a combat log: {r['coverage']['pulls_with_log']}; "
             f"log events read: {r['coverage']['log_events']}; stored deaths: {r['coverage']['tg_deaths']}.",
             f"- Thresholds: {BASIS['thresholds']}.", ""]
    changes = [f for f in r["findings"] if f["lever"]]
    lines += ["## Proposed changes", ""] if changes else ["## Proposed changes", "", "None: no cluster met the thresholds.", ""]
    for f in changes:
        lv = f["lever"]
        what = f"`radius` {lv['old']:g} -> {lv['new']:g} yards" if lv["key"] == "radius" else f"`respond_roles` adds `{lv['add']}`"
        lines += [f"### {f['boss']}: {f['name']} (`{f['id']}`, {f['difficulty']})", "",
                  f"- Lever: {what}, bounded (+{RADIUS_STEP:g} yd at most, never above {RADIUS_CAP}x the stored value).",
                  f"- Evidence: {f['episodes']} episodes by {f['members']} members from {f['casts']} cast(s), "
                  f"median {f['median_s']} s inside ({f['basis']}), {f['hits']} hits, {f['deaths']} deaths.",
                  "- By role: " + ", ".join(f"{k} n={v['n']} median={v['median_s']}" for k, v in f["roles"].items()) +
                  f" (a role under n={MIN_ROLE_N} is not a finding).",
                  f"- Responder: {f['responses']['activations']} activation(s) logged, {f['responses']['moved']} bots issued movement.",
                  "- Caveat: a radius change moves where the responder sends bots; it does not make them walk faster. "
                  + ("Few casts: " + str(f["casts"]) + " independent cast(s) behind these episodes." if f["casts"] < 3 else ""),
                  ""]
    lines += ["## Not a playbook lever", ""]
    other = [f for f in r["findings"] if not f["lever"] and max(f["hits"], f["episodes"]) >= MIN_ROLE_N]
    for f in other:
        lines.append(f"- {f['boss']}: {f['name']} (`{f['id']}`): {f['hits']} hits, {f['episodes']} episodes, "
                     f"{f['deaths']} deaths. {f['reason']}.")
    for p in r["run_outs"]:
        roles = ", ".join(f"{k} median {v['median_s']} s (n={v['n']}, not left {v['not_left']})" for k, v in p["roles"].items())
        lines.append(f"- {p['boss']}: {p['name']} run-out to {p['radius']:g} yd after {p['casts']} cast(s): {roles}. "
                     f"Handled by {p['handled_by']}: the playerbots code, not a playbook key ({BASIS['run_out']}).")
    if r["pile_ons"]:
        landed = sum(p["landed"] for p in r["pile_ons"])
        lines.append(f"- Interrupt pile-ons: {len(r['pile_ons'])} enemy casts drew {PILE_MIN} or more kickers "
                     f"({landed} interrupted), most {max(p['kickers'] for p in r['pile_ons'])}. This is the raid brain's "
                     "interrupt assignment (#599), not a playbook lever.")
    if r["deaths"]:
        lines += ["", "## Deaths by killing blow", ""]
        lines += [f"- boss {b}, {s}, {role}: {n}" for (b, s, role), n in sorted(r["deaths"].items())]
    return "\n".join(lines) + "\n"


def propose(conn, raid, pulls, *, root: Path, log=None, owner=None, responses=None, tz=None,
            min_episodes=MIN_EPISODES, min_members=MIN_MEMBERS, out_dir=None, now=None):
    """Attribute, decide, and (with out_dir) write `<date>-raid-<id>.diff` and `.md`. Returns the summary."""
    pulls = [p for p in pulls if p["complete"] and p["outcome"] in ("killed", "wiped")]
    maps = spell_maps(pulls)
    attr = attribute(conn, raid, pulls, maps=maps, log=log, owner=owner, tz=tz)
    findings = []
    for c in sorted(attr["clusters"], key=lambda c: (c["boss_id"], c["id"])):
        f = decide(c, min_episodes=min_episodes, min_members=min_members)
        f["responses"] = (responses or {}).get(f["id"], dict(activations=0, moved=0))
        findings.append(f)
    merged = {}
    for f in findings:                                    # one row per mechanic and difficulty
        merged[f["id"], f["difficulty"]] = f
    findings = list(merged.values())
    outs = []
    if log is not None:
        outs = run_outs(conn, pulls, maps, {pid: v["casts"] for pid, v in attr["ev"].items()}, attr["roles"], owner)
    report = dict(findings=findings, deaths=attr["deaths"], pile_ons=attr["pile_ons"], run_outs=outs,
                  coverage=attr["coverage"])
    texts = playbook_texts()
    diff, edits, notes = build_proposal(raid, findings, texts)
    summary = dict(raid=raid["raid_id"], proposals=len(edits), edits=edits, skipped=notes,
                   findings=[{k: v for k, v in f.items() if k != "roles"} | {"roles": f["roles"]} for f in findings],
                   not_levers=sum(1 for f in findings if not f["lever"]), pile_ons=len(attr["pile_ons"]),
                   run_outs=outs, coverage=attr["coverage"], evidence=BASIS)
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.fromtimestamp(raid["started"]).strftime("%Y-%m-%d")
        stem = out_dir / f"{stamp}-raid-{raid['raid_id']}"
        stem.with_suffix(".md").write_bytes(render(raid, report).encode())
        stem.with_suffix(".diff").write_bytes(diff.encode())
        summary["files"] = [stem.with_suffix(".md").name, stem.with_suffix(".diff").name]
    return summary


def debrief_proposals(conn, *, root: Path, native_dir: Path, raid_id=None, combat_log=None, out_dir=None, tz=None,
                      deadline=None, min_episodes=MIN_EPISODES, min_members=MIN_MEMBERS):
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
    log = Path(combat_log) if combat_log else find_combat_log(root, raid)
    responses = {m["id"]: dict(activations=m["activations"], moved=m["moved_total"])
                 for b in base["bosses"] for m in b["mechanics"] if m["activations"]}
    out = propose(conn, raid, pulls, root=root, log=log, owner=owner, responses=responses, tz=tz,
                  min_episodes=min_episodes, min_members=min_members, out_dir=out_dir)
    out["combat_log"] = log.name if log else None
    return out
