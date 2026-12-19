"""The battleground a member played, live and after (human-likeness round 1, Task 11), from
mod-leeroy's bg_start, bg_join, bg_leave, bg_update and bg_score rows (Task 10). Each member who
took part sees her match: the running scoreboard while it goes on, then the result for
LAST_MATCH_S. Reads only; names come from the caller's name map, never from a row.

Rows: only each battleground's newest bg_update is stored, and a bg_score closes its match (the
same bg_score stored again, a replay, is read once). A worldserver stop sends no bg_score and its
next start hands out the same instance ids again, so one id's rows can hold several matches: a row
of another type of battleground begins a new one; a match's rows never span the worldserver's
latest start (culture's note of his hello, wowcal.BOOT_KEY, when the mind keeps one); and a match
begins when its newest scoreboard says it was created (its `elapsed_ms` or `duration_ms` back from
its time) or its newest bg_start less PREP_S, so rows more than BEFORE_S before that are an older
match's. Silence alone ends nothing once a match has a start or a scoreboard: a long match's
keepalives are replaced by its newest, leaving its stored rows far apart; rows with neither are a
match waiting at its gates, and two of them more than SILENCE_S apart are two matches. A match
left without a bg_score never ends and stops being live once its newest scoreboard is stale. Times
are the rows' (the mind's clock); durations are the server's (`elapsed_ms`, `duration_ms`: the
match clock from the battleground's creation, preparation included, as the game's own timer shows
it).
Team scores of -1 are unknown (every type but Warsong Gulch, Arathi Basin and Eye of the Storm)
and are never shown as a number: the result then reads "Horde won in 18:40"."""
import json
import sqlite3
from dataclasses import dataclass, field, replace

from leeroy_mind.culture.wowcal import BOOT_KEY, load_boot
from leeroy_mind.protocol import BgRow, BgScore
from leeroy_mind.wow import BATTLEGROUNDS

LAST_MATCH_S = 6 * 3600
LIVE_STALE_S = 90
# Each type's scoreboard columns, in the order native sends `objectives` (mod-leeroy README,
# "Battlegrounds"); a type not listed has none.
OBJECTIVES: dict[int, tuple[str, ...]] = {
    1: ("graveyards assaulted", "graveyards defended", "towers assaulted", "towers defended",
        "mines captured"),
    2: ("flag captures", "flag returns"),
    3: ("bases assaulted", "bases defended"),
    7: ("flag captures",),
    9: ("demolishers destroyed", "gates destroyed"),
    30: ("bases assaulted", "bases defended"),
}
PREP_S = 120  # a battleground's preparation before its gates open (WotLK: two minutes)
BEFORE_S = 120  # rows this long before a match was created are an older match's
SILENCE_S = 600  # rows of a match waiting at its gates (no start, no scoreboard) this far apart: two
LOOKBACK_S = 4 * 3600  # how long before its end (or now) a match's joins and start are read
MAX_WITH = 3  # guild members named after him in "with ..." (then "and N more")
_TYPES = ("bg_start", "bg_join", "bg_leave", "bg_update", "bg_score")
_TEAMS = {"horde": "Horde", "alliance": "Alliance"}
_ROW_INTS = ("guid", "kb", "hk", "deaths", "honor", "damage", "healing")
_READ = object()  # the worldserver start: read here (a caller that read it passes it in)


@dataclass(frozen=True)
class Match:
    """One battleground: `started` the gates' opening (bg_start), else its first row; `ended` its
    bg_score's time, None while it goes on; `winner` "horde", "alliance" or "none" ("" before the
    end); `alliance`/`horde` the newest team scores (-1: unknown); `duration_s` the match clock
    at the end, or at the newest scoreboard; `rows` the final (else the newest) scoreboard of the
    tracked players by guid; `joined` every guid that entered it."""
    instance_id: int
    bg_type: int
    started: float
    ended: float | None
    winner: str
    alliance: int
    horde: int
    duration_s: int
    rows: dict[int, BgRow]
    joined: frozenset[int]


@dataclass
class _Open:
    instance_id: int
    bg_type: int
    first: float
    started: float | None = None
    ended: float | None = None
    winner: str = ""
    alliance: int = -1
    horde: int = -1
    duration_s: int = 0
    rows: dict[int, BgRow] = field(default_factory=dict)
    joined: set[int] = field(default_factory=set)
    gone: set[int] = field(default_factory=set)  # whose latest join or leave is a leave
    updated: float | None = None  # the newest scoreboard's time
    last: float = 0.0

    def match(self) -> Match:
        return Match(self.instance_id, self.bg_type, self.first if self.started is None else self.started,
                     self.ended, self.winner, self.alliance, self.horde, self.duration_s,
                     dict(self.rows), frozenset(self.joined))


def _int(value) -> bool:
    return type(value) is int


def _row(raw) -> BgRow | None:
    if not isinstance(raw, dict) or not all(_int(raw.get(k)) for k in _ROW_INTS) \
            or not isinstance(raw.get("team"), str):
        return None
    objectives = raw.get("objectives", [])
    if not isinstance(objectives, list) or not all(_int(v) for v in objectives):
        objectives = []
    return BgRow(**{k: raw[k] for k in _ROW_INTS}, team=raw["team"], objectives=tuple(objectives))


def _scoreboard(b: _Open, p: dict, ts: float, clock_key: str) -> None:
    if _int(p.get("alliance")) and _int(p.get("horde")):
        b.alliance, b.horde = p["alliance"], p["horde"]
    if _int(p.get(clock_key)) and p[clock_key] >= 0:
        b.duration_s = p[clock_key] // 1000
    rows = p.get("rows") if isinstance(p.get("rows"), list) else []
    b.rows = {r.guid: r for r in map(_row, rows) if r is not None}
    b.updated = ts


def _created(row) -> float | None:
    """When the match this row belongs to was created, as the row tells it: a scoreboard by its
    clock, a bg_start by the preparation before it; None for a join or a leave."""
    ts, kind, p = row
    if kind in ("bg_update", "bg_score"):
        clock = p.get("elapsed_ms" if kind == "bg_update" else "duration_ms")
        return ts - clock / 1000 if _int(clock) and clock >= 0 else None
    return ts - PREP_S if kind == "bg_start" else None


def _cut(rows: list, boot: float | None) -> list[list]:
    """One instance id's rows of one type (up to its bg_score) as matches, oldest first."""
    if boot is not None and any(r[0] < boot for r in rows) and any(r[0] >= boot for r in rows):
        return (_cut([r for r in rows if r[0] < boot], None)
                + _cut([r for r in rows if r[0] >= boot], None))
    newest = next((i for i in range(len(rows) - 1, -1, -1) if _created(rows[i]) is not None), None)
    if newest is None:  # waiting at the gates: only silence parts them
        parts = [[rows[0]]]
        for r in rows[1:]:
            if r[0] - parts[-1][-1][0] > SILENCE_S:
                parts.append([])
            parts[-1].append(r)
        return parts
    begin = _created(rows[newest]) - BEFORE_S
    for r in reversed(rows[:newest]):  # its own earlier start and scoreboards may reach further back
        created = _created(r)
        if created is not None and r[0] >= begin:
            begin = min(begin, created - BEFORE_S)
    old = {i for i in range(newest) if rows[i][0] < begin}
    if not old:
        return [rows]
    return _cut([rows[i] for i in sorted(old)], None) + [[r for i, r in enumerate(rows) if i not in old]]


def _build(rows: list) -> _Open | None:
    bg_type = next((p["bg_type"] for _, _, p in rows if _int(p.get("bg_type"))), None)
    if bg_type is None:
        return None  # a leave alone
    b = _Open(rows[0][2]["instance_id"], bg_type, rows[0][0])
    for ts, kind, p in rows:
        b.last = max(b.last, ts)
        guid = p.get("guid")
        if kind == "bg_start":
            b.started = ts
        elif kind == "bg_join" and _int(guid):
            b.joined.add(guid)
            b.gone.discard(guid)
        elif kind == "bg_leave" and _int(guid):
            b.gone.add(guid)
        elif kind == "bg_update":
            _scoreboard(b, p, ts, "elapsed_ms")
        elif kind == "bg_score":
            _scoreboard(b, p, ts, "duration_ms")
            b.ended = ts
            winner = p.get("winner")
            b.winner = winner if winner in _TEAMS else "none"
    return b


def _boot(conn) -> float | None:
    """The worldserver's latest start, when the mind keeps culture's note of it."""
    try:
        found = conn.execute("SELECT value FROM meta WHERE key=?", (BOOT_KEY,)).fetchone()
    except sqlite3.OperationalError:
        return None
    boot = load_boot(found[0]) if found else None
    return boot[0] if boot else None


def _scan(conn, *, now: float, since: float, boot=_READ) -> list[_Open]:
    """Every match with a row in [since, now], oldest first, with its earlier rows read back
    LOOKBACK_S. `boot`: the worldserver's latest start when the caller already read it (None:
    none kept); by default it is read here, once, only when there are rows."""
    marks = ",".join("?" * len(_TYPES))
    found = conn.execute(
        f"SELECT ts, type, payload FROM game_event WHERE type IN ({marks}) AND ts BETWEEN ? AND ? "
        "AND json_valid(payload) ORDER BY id", (*_TYPES, since - LOOKBACK_S, now)).fetchall()
    open_: dict[int, list] = {}
    segments: list[list] = []
    scores: set[tuple[int, str]] = set()
    for ts, kind, payload in found:
        p = json.loads(payload)
        inst = p.get("instance_id") if isinstance(p, dict) else None
        if not _int(inst):
            continue
        if kind == "bg_score":
            if (inst, payload) in scores:
                continue  # the same bg_score again: a replay
            scores.add((inst, payload))
        bg_type = p.get("bg_type")
        seg = open_.get(inst)
        if seg is not None and _int(bg_type) and bg_type != seg[0][2].get("bg_type", bg_type):
            segments.append(open_.pop(inst))  # another battleground under the same id
            seg = None
        if seg is None:
            if not _int(bg_type):
                continue  # a leave of a match not read
            seg = open_[inst] = []
        seg.append((ts, kind, p))
        if kind == "bg_score":
            segments.append(open_.pop(inst))
    segments.extend(open_.values())
    if boot is _READ:
        boot = _boot(conn) if segments else None
    out = [b for seg in segments for part in _cut(seg, boot) if (b := _build(part)) is not None]
    out.sort(key=lambda b: b.first)
    return [b for b in out if (b.ended if b.ended is not None else b.last) >= since]


def matches(conn, *, now: float, since: float) -> list[Match]:
    """Every match with a row from `since` to `now` (a finished one: that ended then), oldest
    first."""
    return [b.match() for b in _scan(conn, now=now, since=since)]


def participant(m: Match, guid: int) -> bool:
    """She entered it or is on its scoreboard."""
    return guid in m.joined or guid in m.rows


# -- wording ---------------------------------------------------------------------------------------

def _clock(seconds: int) -> str:
    h, rest = divmod(max(0, int(seconds)), 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"


def _ago(seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{s // 60} min ago"
    h, m = divmod(s // 60, 60)
    return f"{h} h {m} min ago" if m else f"{h} h ago"


def _count(n: int, label: str) -> str:
    """"2 bases assaulted", "1 base assaulted": the plural word is the first ending in s."""
    if n == 1:
        words = label.split()
        i = next((i for i, w in enumerate(words) if w.endswith("s")), None)
        if i is not None:
            words[i] = words[i][:-1]
        label = " ".join(words)
    return f"{n} {label}"


def _list(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _known(m: Match) -> bool:
    return m.alliance >= 0 and m.horde >= 0


def _score(m: Match, team: str) -> int:
    return m.horde if team == "horde" else m.alliance


def _team(m: Match, guid: int) -> str | None:
    row = m.rows.get(guid)
    return row.team if row is not None and row.team in _TEAMS else None


def shutout(m: Match) -> bool:
    """The loser scored nothing (known scores only: -1 is never a 0)."""
    if m.winner not in _TEAMS or not _known(m):
        return False
    loser = "alliance" if m.winner == "horde" else "horde"
    return _score(m, loser) == 0 < _score(m, m.winner)


def match_of(conn, event_id: int, ev: BgScore, *, at: float) -> Match | None:
    """The match a stored bg_score row (`event_id`) ends, with who entered it; None when that row
    ends none (the same bg_score stored again); with no such row, the scoreboard alone, ended at
    `at`."""
    found = conn.execute("SELECT ts FROM game_event WHERE id=? AND type='bg_score'", (event_id,)).fetchone()
    if found is not None:
        ts = found[0]
        return next((m for m in matches(conn, now=ts, since=ts)
                     if m.ended == ts and m.instance_id == ev.instance_id), None)
    duration = max(0, ev.duration_ms) // 1000
    return Match(ev.instance_id, ev.bg_type, at - duration, at, ev.winner if ev.winner in _TEAMS else "none",
                 ev.alliance, ev.horde, duration, {r.guid: r for r in ev.rows}, frozenset())


def _with(m: Match, guid: int, human: int, names: dict[int, str], called: str) -> str:
    who = [called] if human and human != guid and participant(m, human) else []
    others = [names[g] for g in sorted({*m.joined, *m.rows} - {guid, human}) if names.get(g)]
    who += others[:MAX_WITH]
    if len(others) > MAX_WITH:
        who.append(f"{len(others) - MAX_WITH} more")
    return f" with {_list(who)}" if who else ""


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _objectives(m: Match, row: BgRow) -> list[str]:
    return [_count(n, label) for label, n in zip(OBJECTIVES.get(m.bg_type, ()), row.objectives) if n > 0]


def _yours(m: Match, guid: int) -> str:
    row = m.rows.get(guid)
    if row is None:
        return " You left before the end." if m.ended is not None and guid in m.joined else ""
    bits = [_count(row.kb, "killing blows"), _count(row.deaths, "deaths"), *_objectives(m, row)]
    return f" You: {', '.join(bits)}."


def _result(m: Match, guid: int) -> str:
    """'Horde won 1600-0', 'Horde won' (scores unknown), 'a draw at 1-1', 'no winner'."""
    if m.winner in _TEAMS:
        loser = "alliance" if m.winner == "horde" else "horde"
        score = f" {_score(m, m.winner)}-{_score(m, loser)}" if _known(m) else ""
        return f"{_TEAMS[m.winner]} won{score}"
    if _known(m):
        first = _team(m, guid) or "horde"
        second = "alliance" if first == "horde" else "horde"
        return f"a draw at {_score(m, first)}-{_score(m, second)}"
    return "no winner"


def match_line(m: Match, *, guid: int, human: int, now: float, names: dict[int, str],
               called: str) -> str:
    """Her match in one line: live while it has not ended, else the last match with its age."""
    name = BATTLEGROUNDS.get(m.bg_type, "a battleground")
    his = m.rows.get(human) if human and human != guid else None
    if m.ended is None:
        head = f"In {name}{_with(m, guid, human, names, called)}, {_clock(m.duration_s)} in"
        if _known(m):
            first = _team(m, guid) or ("alliance" if m.alliance > m.horde else "horde")
            second = "alliance" if first == "horde" else "horde"
            head += f": {_TEAMS[first]} {_score(m, first)}, {_TEAMS[second]} {_score(m, second)}"
        tail = f" {_cap(called)}: {_count(his.kb, 'killing blows')}." if his is not None else ""
        return f"{head}.{_yours(m, guid)}{tail}"
    result = f"{_result(m, guid)} in {_clock(m.duration_s)}" + (", a shutout" if shutout(m) else "")
    tail = (f" {_cap(called)}: {_count(his.kb, 'killing blows')}, {_count(his.deaths, 'deaths')}."
            if his is not None else "")
    return (f"Last battleground ({_ago(now - m.ended)}): {name}{_with(m, guid, human, names, called)}, "
            f"{result}.{_yours(m, guid)}{tail}")


def match_lines(conn, *, guid: int, human: int, now: float, names: dict[int, str], called: str,
                ended_before: float | None = None, boot=_READ) -> list[str]:
    """Her battleground for her card: the match she is in while its newest scoreboard is at most
    LIVE_STALE_S old (its clock run on to `now`; one she left, or is still waiting at the gates
    of, has none), else the last finished match she took part in within LAST_MATCH_S, with
    `ended_before` only one that ended at or before that time (never a filter on a live match).
    At most one line today; a list so the card and the episode block take it alike. `boot`: the
    worldserver's latest start (wowcal.load_boot's first value, or None) when the caller read meta
    already, as the card does; by default read here."""
    if guid == human:
        return []
    found = _scan(conn, now=now, since=now - LAST_MATCH_S, boot=boot)
    for b in sorted(found, key=lambda b: b.updated or 0.0, reverse=True):
        if b.ended is not None or b.updated is None or now - b.updated > LIVE_STALE_S:
            continue
        m = replace(b.match(), duration_s=b.duration_s + int(now - b.updated),
                    rows={g: r for g, r in b.rows.items() if g not in b.gone},
                    joined=frozenset(b.joined - b.gone))
        if participant(m, guid):
            return [match_line(m, guid=guid, human=human, now=now, names=names, called=called)]
    done = [m for m in map(_Open.match, found) if m.ended is not None and now - m.ended <= LAST_MATCH_S
            and (ended_before is None or m.ended <= ended_before) and participant(m, guid)]
    if not done:
        return []
    last = max(done, key=lambda m: m.ended)
    return [match_line(last, guid=guid, human=human, now=now, names=names, called=called)]


def memory_text(m: Match, *, guid: int, human: int, called: str) -> str:
    """The match as she remembers it, in her own words: "I played Arathi Basin with Rabbi: we won
    1600-0 in 4:58, a shutout. I had 3 killing blows, 0 deaths and 2 bases assaulted; Rabbi had
    69 killing blows." """
    name = BATTLEGROUNDS.get(m.bg_type, "a battleground")
    head = f"I played {name}" + (f" with {called}" if human and human != guid and participant(m, human) else "")
    team = _team(m, guid)
    if m.winner in _TEAMS and team is not None:
        other = "alliance" if team == "horde" else "horde"
        result = ("we won" if team == m.winner else "we lost") + \
            (f" {_score(m, team)}-{_score(m, other)}" if _known(m) else "")
    elif m.winner in _TEAMS:
        result = _result(m, guid)
    else:
        result = "it was " + _result(m, guid) if _known(m) else "nobody won"
    result += f" in {_clock(m.duration_s)}" + (", a shutout" if shutout(m) else "")
    row = m.rows.get(guid)
    if row is not None:
        mine = "I had " + _list([_count(row.kb, "killing blows"), _count(row.deaths, "deaths"),
                                 *_objectives(m, row)])
    else:
        mine = "I left before the end"
    his = m.rows.get(human) if human and human != guid else None
    tail = f"; {called} had {_count(his.kb, 'killing blows')}" if his is not None else ""
    return f"{head}: {result}. {mine}{tail}."
