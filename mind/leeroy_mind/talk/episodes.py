"""What just happened that she could have seen (human-likeness round 1, Task 12): his and her
episodes of the last EPISODE_WINDOW_S as facts from her vantage, ranked by salience for the "What
just happened" block. Pure reads; the prompt renders the block (talk/prompt.py PromptParts.happened)
on game channels and whispers with [talk] episodes on (Pipeline._compose_prompt), and her lines may
claim what it says (Turn.facts, talk/restraint.py).

Vantage: a battleground she took part in (battleground.participant); a boss fight whose row lists
her; his death while she is in his group or in the zone he died in; her own deaths, loot and
achievements, and a guild member's achievement (the game announces it to the whole guild); his
paste, his group and his zone while she is in his group. No chat line but his addon pastes is
read, and pastes.recent_paste reads no private or restricted channel. A match still being played
is the awareness card's (its match part), so the block has finished ones only.

Times: ages from the rows' times (the mind's clock); durations from the payloads' server
milliseconds, so a sandbox replay, which stores its rows at its own now, keeps them. "Tonight" is
the TONIGHT_S before a fight."""
import json
import re
from collections import defaultdict
from dataclasses import dataclass

from leeroy_mind.clock import local_at
from leeroy_mind.personas.facts import PRONOUNS
from leeroy_mind.talk.battleground import _ago as _match_ago, _cap, match_line, matches, participant, shutout
from leeroy_mind.talk.pastes import _ordinal, meaning, recent_paste
from leeroy_mind.talk.words import COMMON_WORDS
from leeroy_mind.text import estimate_tokens, strip_wow_markup
from leeroy_mind.training.store import full_since_ms
from leeroy_mind.wow import BATTLEGROUNDS, MAP_NAMES, NON_FIGHT_STEPS, OPEN_WORLD, PVP_DEATH_S, boss_name

EPISODE_WINDOW_S = 1800.0
HALF_LIFE_S = 300.0
MAX_FACTS = 5
HAPPENED_TOKENS = 180
ONE_SHOT_S = 5.0
# A line of his that points at nothing but what just happened ("how was that", "gg", "rez?")
REFERENT_FREE = re.compile(r"^\W*(?:how (?:was|did) (?:that|it)(?: go)?|gg+|lol+|nice+|rez\??|wtf|\?+)\W*$",
                           re.I)
# The block's heading (talk/prompt.py renders it, the one definition); happened() counts it
# against its budget.
HAPPENED_HEAD = "What just happened (you saw it; it comes first):"
TONIGHT_S = 12 * 3600.0  # a kill with none of the same boss this far before it is tonight's first
ENGAGE_S = 3600.0  # an engage further back than this before a fight's end is another fight's
PULL_SLOP_MS = 1000  # a boss row's end and its pull's (training/facts.py EVENT_SLOP_MS)
DEATH_SLOP_MS = 2000  # a death row and its tg_death, by the server's clock
ZONE_LOOKBACK_S = 6 * 3600.0  # how far back a zone's name, or his zone at his death, is looked up
ACHIEVEMENT_BURST_S = 60.0  # one achievement earned again this soon after is the same announcement
# Battleground maps (the Slavery Valley's 801 too): a death there is the match's, whose scoreboard
# has it. Arenas keep theirs: no scoreboard of an arena reaches the mind.
BG_MAPS = frozenset({30, 489, 529, 566, 607, 628, 801})
# The words a trigger may name a kind of fact by, beside its names
_BG_WORDS = ("bg", "battleground")
_KILL_WORDS = ("boss", "kill", "pull")
_WIPE_WORDS = ("boss", "wipe", "wiped", "pull")
_HIS_DEATH_WORDS = ("died", "dead", "death", "rez", "res", "rezz")
_HER_DEATH_WORDS = ("died", "dead", "death", "killed", "gank", "ganked")
_PASTE_WORDS = ("meter", "meters", "dps", "damage", "details", "recount", "skada", "paste", "pasted")
_CHECK_WORDS = ("buff", "buffs", "check", "flask", "food", "paste", "pasted")
_ACHIEVEMENT_WORDS = ("gz", "grats", "gratz", "congrats", "achievement")
_LOOT_WORDS = ("loot", "drop")
_GROUP_WORDS = ("group", "party", "invite", "inv")
_WORD = re.compile(r"[\w']+")


@dataclass(frozen=True)
class Fact:
    """One thing that happened, in the words the block gives her: `at` its row's time; `shared`
    she went through it with him (group and zone changes are context, never shared); `his` he took
    part, or it is his; `surprise` the salience rule's sum; `keys` the casefolded names and words
    a trigger may name it by."""
    kind: str
    at: float
    text: str
    shared: bool
    his: bool
    surprise: float
    keys: frozenset[str]


def facts_for(conn, *, guid: int, human: int, now: float, names: dict[int, str], called: str,
              group: frozenset[int], zone: int, his_name: str = "") -> list[Fact]:
    """Her facts of the last EPISODE_WINDOW_S, newest first. `group`: his current group, leader
    included (empty: he has none); `zone`: HER current zone (the caller's
    WorldView.place_of(guid)[0]), held against the zone he was in when he died. Who was in his
    group at a death or a paste is not stored, so his group now stands for it (a paste is at most
    recent_paste's 180 s old). `his_name`: his character's name, the one his addon's meter rows show
    (the caller's `names` may map him to what the guild calls him, `called`); "" reads names[human].
    Only his paste matches a name of his; every line about him says `called`."""
    if not guid or guid == human:
        return []
    since = now - EPISODE_WINDOW_S
    found = [*_battlegrounds(conn, guid=guid, human=human, now=now, since=since, names=names, called=called),
             *_fights(conn, guid=guid, human=human, now=now, since=since, called=called),
             *_his_death(conn, guid=guid, human=human, now=now, since=since, called=called, group=group,
                         zone=zone),
             *_her_deaths(conn, guid=guid, now=now, since=since),
             *_paste(conn, guid=guid, human=human, now=now, names=names, called=called, group=group,
                     his_name=his_name),
             *_achievements(conn, guid=guid, human=human, now=now, since=since, names=names, called=called),
             *_loot(conn, guid=guid, now=now, since=since),
             *_his_group(conn, guid=guid, human=human, now=now, since=since, names=names, called=called,
                         group=group),
             *_his_zone(conn, guid=guid, human=human, now=now, since=since, called=called, group=group)]
    return sorted(found, key=lambda f: f.at, reverse=True)


def salience(f: Fact, *, now: float, trigger: str, newest: bool = False) -> float:
    """Recency (halved every HALF_LIFE_S) x his part x hers x surprise x relevance. Relevance is 2
    when the trigger names one of the fact's keys, or when it is REFERENT_FREE and this is the
    newest fact it may point at (`newest`: happened() knows which, _points); else 1."""
    trigger = trigger or ""
    lifted = (newest and _points(f) and REFERENT_FREE.match(trigger)) or _named(trigger, f.keys)
    return (0.5 ** (max(0.0, now - f.at) / HALF_LIFE_S) * (1.0 if f.his else 0.5) * (1.0 if f.shared else 0.6)
            * f.surprise * (2.0 if lifted else 1.0))


def _points(f: Fact) -> bool:
    """Whether a referent-free line of his ("how was that", "gg") may point at this fact: one she
    went through with him. An achievement is the game's word on such a moment (the kill, the
    match it came with), never the moment itself."""
    return f.shared and f.his and f.kind != "achievement"


def happened(conn, *, guid: int, human: int, now: float, names: dict[int, str], called: str,
             group: frozenset[int], zone: int, trigger: str, budget: int = HAPPENED_TOKENS,
             most: int = MAX_FACTS, his_name: str = "") -> list[str]:
    """The block's lines: her facts by salience (the newest first among ties), at most `most`, each
    whole, as many as fit `budget` estimated tokens with HAPPENED_HEAD. `trigger`: his line she
    answers, else "". `his_name`: his character's name (facts_for)."""
    found = facts_for(conn, guid=guid, human=human, now=now, names=names, called=called, group=group, zone=zone,
                      his_name=his_name)
    newest = (max((f for f in found if _points(f)), key=lambda f: f.at, default=None)
              if REFERENT_FREE.match(trigger or "") else None)
    ranked = sorted(found, key=lambda f: (salience(f, now=now, trigger=trigger, newest=f is newest), f.at),
                    reverse=True)
    kept: list[str] = []
    for f in ranked:
        if len(kept) >= most:
            break
        if estimate_tokens(_block([*kept, f.text])) <= budget:
            kept.append(f.text)
    return kept


def kill_record(conn, *, map_id: int, boss_id: int, before: float, size: int | None = None,
                difficulty: int | None = None) -> float | None:
    """The fastest recorded kill of this boss that ended before `before` (unix seconds, the
    server's clock), in seconds: his and offline raids' complete, unassisted pulls, of this size
    and difficulty when given (None: any). None without one, and while the overhead gate has not
    passed, when the stored pulls are its sample and no record may be claimed from them
    (training.store.full_since_ms)."""
    since = full_since_ms(conn)
    if since is None:
        return None
    sql = ("SELECT min(end_ms - start_ms) FROM tg_pull WHERE map=? AND boss_id=? AND outcome='killed' "
           "AND kind IN ('his','offline') AND complete=1 AND assisted=0 AND end_ms>start_ms AND start_ms>=? "
           "AND end_ms<?")
    args: list = [map_id, boss_id, since, before * 1000]
    for column, value in (("size", size), ("difficulty", difficulty)):
        if value is not None:
            sql += f" AND {column}=?"
            args.append(value)
    best = conn.execute(sql, args).fetchone()[0]
    return None if best is None else best / 1000


# -- reading ---------------------------------------------------------------------------------------

def _int(value) -> bool:
    return type(value) is int


def _ids(values) -> set[int]:
    return {v for v in values if _int(v)} if isinstance(values, (list, tuple)) else set()


def _json(text) -> dict | None:
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _events(conn, kind: str, start: float, end: float, *, guid: int | None = None) -> list[tuple[float, dict]]:
    """(ts, payload) of one event type in [start, end] (`guid`'s when given), oldest first; a
    payload stored again (a replay) is read once."""
    sql = "SELECT ts, payload FROM game_event WHERE type=? AND ts BETWEEN ? AND ? AND json_valid(payload)"
    args: list = [kind, start, end]
    if guid is not None:
        sql += " AND guid=?"
        args.append(guid)
    seen, out = set(), []
    for ts, raw in conn.execute(sql + " ORDER BY ts, id", args):
        if raw not in seen and (p := _json(raw)) is not None:
            seen.add(raw)
            out.append((ts, p))
    return out


def _zone_at(conn, who: int, at: float) -> int | None:
    """The zone `who` was in at `at`: the newest zone row of hers by then."""
    row = conn.execute("SELECT payload FROM game_event WHERE type='zone' AND guid=? AND ts BETWEEN ? AND ? "
                       "AND json_valid(payload) ORDER BY ts DESC, id DESC LIMIT 1",
                       (who, at - ZONE_LOOKBACK_S, at)).fetchone()
    p = _json(row[0]) if row else None
    return p["zone_id"] if p is not None and _int(p.get("zone_id")) else None


def _zone_name(conn, zone: int, first: float, last: float) -> str:
    row = conn.execute("SELECT payload FROM game_event WHERE type='zone' AND ts BETWEEN ? AND ? "
                       "AND json_valid(payload) AND json_extract(payload, '$.zone_id')=? "
                       "ORDER BY ts DESC, id DESC LIMIT 1", (first - ZONE_LOOKBACK_S, last, zone)).fetchone()
    p = _json(row[0]) if row else None
    return _text(p.get("zone_name")) if p is not None else ""


def _spell(conn, who: int, p: dict) -> str:
    """The killing spell of this death of `who` as tg_death has it (its at_ms counts from its
    pull's start), when the spell book named it (training.hurt.stored_names)."""
    if not _int(p.get("ts")):
        return ""
    row = conn.execute(
        "SELECT d.spell FROM tg_death d JOIN tg_pull p ON p.id = d.pull WHERE d.guid=? "
        "AND p.start_ms + d.at_ms BETWEEN ? AND ? ORDER BY abs(p.start_ms + d.at_ms - ?), d.id LIMIT 1",
        (who, p["ts"] - DEATH_SLOP_MS, p["ts"] + DEATH_SLOP_MS, p["ts"])).fetchone()
    if row is None or not _int(row[0]) or row[0] <= 0:
        return ""
    from leeroy_mind.training.hurt import stored_names  # only for a death a pull recorded
    return stored_names(conn).get(row[0], "")


# -- wording ---------------------------------------------------------------------------------------

def _text(value) -> str:
    return " ".join(strip_wow_markup(value).split()) if isinstance(value, str) else ""


def _ago(seconds: float) -> str:
    """Seconds under two minutes, as the brief's fixed copy has them ("died 24 s ago", "died 60 s
    ago"); from two minutes on the battleground's own wording ("12 min ago"), so every line of the
    block agrees once it counts minutes."""
    s = max(0, int(seconds))
    if s >= 120:
        return _match_ago(s)
    return "just now" if s == 0 else f"{s} s ago"


def _length(seconds: float) -> str:
    """A fight's length by the server's clock: "1.5 s" under 10 s, "41 s", then "3:05"."""
    if seconds < 9.95:
        return f"{seconds:.1f}".removesuffix(".0") + " s"
    whole = int(seconds + 0.5)
    return f"{whole} s" if whole < 60 else f"{whole // 60}:{whole % 60:02d}"


def _span(first: float, last: float) -> str:
    """Two times as his clock on this PC shows them: "14:18-14:22"."""
    a, b = (local_at(t).strftime("%H:%M") for t in (first, last))
    return a if a == b else f"{a}-{b}"


def _keys(*names: str, words=()) -> frozenset[str]:
    """A fact's keys: each name casefolded (without a leading "the"), its uncommon words of five
    letters or more, and the kind's own words."""
    out = set(words)
    for name in names:
        name = " ".join(name.casefold().split()).removeprefix("the ")
        if name:
            out.add(name)
            out.update(w for w in _WORD.findall(name) if len(w) >= 5 and w not in COMMON_WORDS)
    return frozenset(out)


def _named(trigger: str, keys: frozenset[str]) -> bool:
    said = " ".join(trigger.casefold().split())
    return bool(said) and any(re.search(rf"(?<![\w']){re.escape(k)}(?![\w'])", said) for k in keys)


def _block(lines: list[str]) -> str:
    return HAPPENED_HEAD + "\n" + "\n".join("- " + line for line in lines)


# -- the kinds -------------------------------------------------------------------------------------

def _battlegrounds(conn, *, guid, human, now, since, names, called) -> list[Fact]:
    """Each match she took part in that ended in the window, in Task 11's last-match words. One
    that ended at the window's edge or before is the card's (match_lines' ended_before)."""
    out = []
    for m in matches(conn, now=now, since=since):
        if m.ended is None or m.ended <= since or not participant(m, guid):
            continue
        his = participant(m, human)
        out.append(Fact(kind="bg", at=m.ended,
                        text=match_line(m, guid=guid, human=human, now=now, names=names, called=called),
                        shared=his, his=his, surprise=2.0 if shutout(m) else 1.0,
                        keys=_keys(BATTLEGROUNDS.get(m.bg_type, ""), words=_BG_WORDS)))
    return out


def _fights(conn, *, guid, human, now, since, called) -> list[Fact]:
    """Each fight she was in (its row lists her) that ended in the window. Rows read back
    TONIGHT_S further count tonight's kills and wipes of each boss, whoever was in them."""
    engaged: dict[tuple, tuple[float, dict]] = {}
    kills: defaultdict[tuple, list[float]] = defaultdict(list)
    wipes: defaultdict[tuple, list[float]] = defaultdict(list)
    out = []
    for ts, p in _events(conn, "boss", since - TONIGHT_S, now):
        key, state = (p.get("map"), p.get("boss_id")), p.get("state")
        if not all(_int(k) for k in key) or key in NON_FIGHT_STEPS:
            continue
        fight = (*key, p.get("instance_id"))
        if state == "engaged":
            engaged[fight] = (ts, p)
            continue
        if state not in ("killed", "wiped"):
            continue
        start = engaged.pop(fight, None)
        earlier = kills[key] if state == "killed" else wipes[key]
        tonight = sum(1 for t in earlier if t >= ts - TONIGHT_S)
        earlier.append(ts)
        if ts < since or guid not in _ids(p.get("members")):
            continue
        seconds = None
        if (start is not None and ts - start[0] <= ENGAGE_S and _int(start[1].get("ts")) and _int(p.get("ts"))
                and p["ts"] > start[1]["ts"]):
            seconds = (p["ts"] - start[1]["ts"]) / 1000
        out.append(_fight(conn, p, key, state, ts, seconds, tonight, guid=guid, human=human, now=now,
                          called=called))
    return out


def _fight(conn, p, key, state, ts, seconds, tonight, *, guid, human, now, called) -> Fact:
    name = boss_name(*key, _text(p.get("boss_name")))
    his = human in _ids(p.get("members"))
    pull = _pull(conn, p, state)
    took = f", {_length(seconds)} after the pull" if seconds is not None else ""
    if state == "killed":
        first = tonight == 0
        best = _beaten(conn, key, pull)
        text = f"{_cap(name)} died {_ago(now - ts)}{took}" + (" (first kill tonight)" if first else "")
        if best is not None:
            text += f", the fastest {name.removeprefix('the ')} kill yet (previous best {_length(best)})"
        surprise = (1.0 + (1.0 if first else 0.0) + (1.0 if best is not None else 0.0)
                    + (0.5 if seconds is not None and seconds <= ONE_SHOT_S else 0.0))
        words = _KILL_WORDS
    else:
        n = tonight + 1
        text = f"Your group wiped on {name} {_ago(now - ts)}{took}" + (
            f" (the {_ordinal(n)} wipe on it tonight)" if n >= 2 else "")
        surprise = 1.5 if n >= 3 else 1.0
        words = _WIPE_WORDS
    text += "." + (_meter(conn, pull[0], guid=guid, human=human, called=called) if pull is not None else "")
    return Fact(kind="boss", at=ts, text=text, shared=his, his=his, surprise=surprise, keys=_keys(name, words=words))


def _pull(conn, p: dict, outcome: str):
    """The recorded pull this boss row ends (its end by the server's clock), if any:
    (id, start_ms, end_ms, size, difficulty, kind, complete, assisted)."""
    if not (_int(p.get("ts")) and _int(p.get("instance_id"))):
        return None
    return conn.execute(
        "SELECT id, start_ms, end_ms, size, difficulty, kind, complete, assisted FROM tg_pull "
        "WHERE map=? AND instance_id=? AND boss_id=? AND outcome=? AND end_ms BETWEEN ? AND ? "
        "ORDER BY abs(end_ms - ?), id LIMIT 1",
        (p["map"], p["instance_id"], p["boss_id"], outcome, p["ts"] - PULL_SLOP_MS, p["ts"] + PULL_SLOP_MS,
         p["ts"])).fetchone()


def _beaten(conn, key: tuple[int, int], pull) -> float | None:
    """The previous best this kill beat (kill_record, same size and difficulty), when its own
    pull is one a record counts; else None."""
    if pull is None:
        return None
    _, start, end, size, difficulty, kind, complete, assisted = pull
    if kind not in ("his", "offline") or not complete or assisted or end <= start:
        return None
    best = kill_record(conn, map_id=key[0], boss_id=key[1], before=start / 1000, size=size, difficulty=difficulty)
    return best if best is not None and (end - start) / 1000 < best else None


def _meter(conn, pull_id: str, *, guid, human, called) -> str:
    """" Testy did 99% of the damage; you were 4th." from the pull's members."""
    rows = [(g, d) for g, d in conn.execute("SELECT guid, damage FROM tg_member WHERE pull=? "
                                            "ORDER BY damage DESC, guid", (pull_id,)) if _int(g) and _int(d)]
    total = sum(max(0, d) for _, d in rows)
    order = [g for g, _ in rows]
    his = next((d for g, d in rows if g == human), None)
    parts = [f"{_cap(called)} did {round(100 * his / total)}% of the damage"] if his is not None and total > 0 else []
    if guid in order:
        rank = _ordinal(order.index(guid) + 1)
        parts.append(f"you were {rank}" if parts else f"You were {rank} on damage")
    return " " + "; ".join(parts) + "." if parts else ""


def _his_death(conn, *, guid, human, now, since, called, group, zone) -> list[Fact]:
    """His newest death she could see: she is in his group, or, in the open world, in the zone he
    was in then. An instance's zone id is the same in every copy of it, so inside one only his
    group saw it."""
    for ts, p in reversed(_events(conn, "death", since, now, guid=human)):
        if guid in group or (p.get("map") in OPEN_WORLD and _int(zone) and zone > 0
                             and zone == _zone_at(conn, human, ts)):
            spell = _spell(conn, human, p)
            text = f"{_cap(called)} died {_ago(now - ts)}" + (f" to {spell}" if spell else "") + "."
            return [Fact(kind="his_death", at=ts, text=text, shared=True, his=True, surprise=2.0,
                         keys=frozenset(_HIS_DEATH_WORDS))]
    return []


def _her_deaths(conn, *, guid, now, since) -> list[Fact]:
    """Her deaths outside battlegrounds: by players (the Realm's pvp_kill, which it sends for the
    players it watches: him and the cast) by zone, the others by map, each place one fact."""
    killed = [(ts, p) for ts, raw in conn.execute(
        "SELECT ts, payload FROM game_event WHERE type='pvp_kill' AND ts BETWEEN ? AND ? AND json_valid(payload) "
        "AND json_extract(payload, '$.victim')=? ORDER BY ts, id", (since - PVP_DEATH_S, now, guid))
        if (p := _json(raw)) is not None]
    by_zone: defaultdict[int, list[float]] = defaultdict(list)
    for ts, p in killed:
        if ts >= since and p.get("map") not in BG_MAPS:
            by_zone[p["zone"] if _int(p.get("zone")) else 0].append(ts)
    by_map: defaultdict[int, list[tuple[float, dict]]] = defaultdict(list)
    for ts, p in _events(conn, "death", since, now, guid=guid):
        if p.get("map") not in BG_MAPS and not any(abs(ts - k) <= PVP_DEATH_S for k, _ in killed):
            by_map[p["map"] if _int(p.get("map")) else -1].append((ts, p))
    out = []
    for zone, times in by_zone.items():
        place = _zone_name(conn, zone, times[0], times[-1]) if zone > 0 else ""
        where = f" in {place}" if place else ""
        text = (f"You were killed by a player{where} {_ago(now - times[-1])}." if len(times) == 1 else
                f"You were killed by players {len(times)} times{where} ({_span(times[0], times[-1])}).")
        out.append(Fact(kind="her_death", at=times[-1], text=text, shared=False, his=False, surprise=1.0,
                        keys=_keys(place, words=_HER_DEATH_WORDS)))
    for map_id, deaths in by_map.items():
        place = MAP_NAMES.get(map_id, "")
        where = f" in {place}" if place else ""
        last = deaths[-1][0]
        if len(deaths) == 1:
            spell = _spell(conn, guid, deaths[0][1])
            text = f"You died {_ago(now - last)}{where}" + (f" to {spell}" if spell else "") + "."
        else:
            text = f"You died {len(deaths)} times{where} ({_span(deaths[0][0], last)})."
        out.append(Fact(kind="her_death", at=last, text=text, shared=False, his=False, surprise=1.0,
                        keys=_keys(place, words=_HER_DEATH_WORDS)))
    return out


def _paste(conn, *, guid, human, now, names, called, group, his_name="") -> list[Fact]:
    """His newest paste, for his group: its rows name him by his character (`his_name`, as the
    engine's paste path reads them), the line says `called`."""
    if guid not in group:
        return []
    found = recent_paste(conn, human=human, now=now)
    if found is None:
        return []
    paste, at = found
    rows = {**names, human: his_name} if his_name else names
    return [Fact(kind="paste", at=at, text=meaning(paste, guid=guid, names=rows, human=human, called=called),
                 shared=True, his=True, surprise=1.0,
                 keys=_keys(paste.segment, words=_CHECK_WORDS if paste.kind == "check" else _PASTE_WORDS))]


def _whom(conn, who: int, human: int) -> str:
    """Him, else the member's player as a person (her persona's player gender, as the guild
    talks about her); "them" without one."""
    if who == human:
        return "him"
    row = conn.execute("SELECT json_extract(json, '$.identity.player_gender') FROM persona_core "
                       "WHERE guid=? AND json_valid(json)", (who,)).fetchone()
    return PRONOUNS.get(row[0] if row else None, ("", "them"))[1]


def _achievements(conn, *, guid, human, now, since, names, called) -> list[Fact]:
    """One fact per achievement and moment: the same achievement earned again within
    ACHIEVEMENT_BURST_S of the last earner (a raid at a kill, a team at a match's end) is the same
    announcement, whoever earned it."""
    bursts: list[tuple[str, dict[int, float]]] = []
    open_: dict[object, tuple[str, dict[int, float]]] = {}
    for ts, p in _events(conn, "achievement", since, now):
        who, name = p.get("guid"), _text(p.get("name"))
        if not _int(who) or not name:
            continue
        key = p["achievement_id"] if _int(p.get("achievement_id")) else name
        burst = open_.get(key)
        if burst is None or ts - max(burst[1].values()) > ACHIEVEMENT_BURST_S:
            burst = open_[key] = (name, {})
            bursts.append(burst)
        burst[1].setdefault(who, ts)
    return [f for name, earned in bursts
            if (f := _achievement(conn, name, earned, guid=guid, human=human, now=now, names=names,
                                  called=called)) is not None]


def _achievement(conn, name, earned: dict[int, float], *, guid, human, now, names, called) -> Fact | None:
    """"You earned X 12 s ago; the gz are for you." (the brief's copy) for her own, "Dunna earned
    X 12 s ago; the guild's gz are for her." for another's; earned by several: "You, Testy and 4
    others earned X ...; the gz are for you all." or "Belra and 3 others earned X ...; the guild's
    gz are for them." (her first, then him, then the first other earner with a name)."""
    hers, his = guid in earned, human in earned
    who = [*(["You"] if hers else []), *([called] if his else [])]
    if not who:
        first = next((g for g in earned if names.get(g)), None)
        if first is None:
            return None
        who = [names[first]]
    rest = len(earned) - len(who)
    who += [f"{rest} other{'s' if rest != 1 else ''}"] if rest else []
    by = who[0] if len(who) == 1 else f"{', '.join(who[:-1])} and {who[-1]}"
    if hers:
        gz = "the gz are for you" + (" all" if len(earned) > 1 else "")
    else:
        gz = "the guild's gz are for " + (_whom(conn, next(iter(earned)), human) if len(earned) == 1 else "them")
    at = max(earned.values())
    return Fact(kind="achievement", at=at, text=f"{_cap(by)} earned {name} {_ago(now - at)}; {gz}.", shared=True,
                his=his, surprise=2.0 if hers else 1.0, keys=_keys(name, words=_ACHIEVEMENT_WORDS))


def _loot(conn, *, guid, now, since) -> list[Fact]:
    out = []
    for ts, p in _events(conn, "loot_won", since, now, guid=guid):
        item = _text(p.get("name"))
        if item:
            out.append(Fact(kind="loot", at=ts, text=f"You won {item} {_ago(now - ts)}.", shared=False, his=False,
                            surprise=1.0, keys=_keys(item, words=_LOOT_WORDS)))
    return out


def _members(p: dict | None) -> set[int]:
    return (_ids(p.get("members")) | _ids([p.get("leader_guid")])) if p is not None else set()


def _his_group(conn, *, guid, human, now, since, names, called, group) -> list[Fact]:
    """When she came to be in his group, the newest time in the window, while she is in it; named
    by its leader. A group row is always his group, so who joined whom is read from its leader: a
    leader other than him who was not in his group before led a group he joined, she already in it."""
    if guid not in group:
        return []
    before = conn.execute("SELECT payload FROM game_event WHERE type='group' AND ts<? AND json_valid(payload) "
                          "ORDER BY ts DESC, id DESC LIMIT 1", (since,)).fetchone()
    prev = _json(before[0]) if before else None
    joined = None
    for ts, p in _events(conn, "group", since, now):
        if {guid, human} <= _members(p) and not {guid, human} <= _members(prev):
            joined = (ts, p, p.get("leader_guid") not in _members(prev))
        prev = p
    if joined is None:
        return []
    ts, p, he_joined = joined
    what, ago, leader = "raid" if p.get("raid") is True else "group", _ago(now - ts), p.get("leader_guid")
    owner = names.get(leader) if _int(leader) else None
    if leader == guid:
        text = f"{_cap(called)} joined your {what} {ago}."
    elif leader == human:
        text = f"You joined {called}'s {what} {ago}."
    elif he_joined:
        text = (f"{_cap(called)} joined {owner}'s {what}, with you in it, {ago}." if owner
                else f"{_cap(called)} joined the {what} you are in {ago}.")
    else:
        whose = f"{owner}'s" if owner else "a"
        text = f"You joined {whose} {what} with {called} {ago}."
    return [Fact(kind="group", at=ts, text=text, shared=False, his=True, surprise=1.0, keys=frozenset(_GROUP_WORDS))]


def _his_zone(conn, *, guid, human, now, since, called, group) -> list[Fact]:
    """Where he went last in the window, for his group."""
    if guid not in group:
        return []
    row = conn.execute("SELECT ts, payload FROM game_event WHERE type='zone' AND guid=? AND ts BETWEEN ? AND ? "
                       "AND json_valid(payload) ORDER BY ts DESC, id DESC LIMIT 1", (human, since, now)).fetchone()
    p = _json(row[1]) if row else None
    name = _text(p.get("zone_name")) if p is not None else ""
    if not name:
        return []
    return [Fact(kind="zone", at=row[0], text=f"{_cap(called)} went to {name} {_ago(now - row[0])}.", shared=False,
                 his=True, surprise=1.0, keys=_keys(name))]
