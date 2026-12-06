"""A recorded episode, replayed in the sandbox against new code: a reply prompt the live mind
captured (`bakeoff_turn`), his group then, the game events in the window before it and his line it
answered; what each prompt carried of what he saw (perception), before and after; and a case saved
to a private local file (mind-data/turing/cases/, never committed: `bakeoff_turn` rows are pruned
after 14 days). The live mind.db is only read, on a read-only connection."""
import dataclasses
import json
import os
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from leeroy_mind import protocol
from leeroy_mind.perception.coverage import covered
from leeroy_mind.perception.observed import ENGAGE_S, GUARD_S, Observed
from leeroy_mind.text import strip_wow_markup

from .runtime import SANDBOX_OWNED


@dataclass(frozen=True)
class Episode:
    group: list[int]   # his group at the turn, without him
    events: list[dict]  # bridge event objects (no "v"), oldest first, each with its server ts
    his_line: dict     # id, ts, channel, to_guid, map, zone, text: the line of his it answered
    speaker: int
    # every row of the paste his line is one of that the prompt could have read, oldest first,
    # his line among them (his rows as his_line has them); empty when his line is his own words
    burst: list[dict] = field(default_factory=list)
    raid: bool = False  # his group was a raid (the recorded flag: a raid may have five or fewer)


LINE = ("id", "ts", "channel", "to_guid", "map", "zone", "text")
CASES = Path("turing") / "cases"  # under the data dir: the only place a case is kept or read
BURST_LOOKBACK_S = 3600.0  # how far back his paste rows are read to find where his burst began


def _json(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _register() -> None:
    """The extension event types every mind registers whatever its switches (guild life, the
    Realm), so an episode keeps exactly the rows a sandbox mind can take."""
    from leeroy_mind.guild.protocol import register as guild
    from leeroy_mind.realm.protocol import register as realm
    guild()
    realm()


def _turn(conn: sqlite3.Connection, turn_id: int):
    row = conn.execute("SELECT ts, guid, channel, line_id, messages, shape FROM bakeoff_turn "
                       "WHERE id=?", (turn_id,)).fetchone()
    if row is None:
        raise LookupError(f"no bakeoff_turn {turn_id} (they are pruned after 14 days)")
    return row


def _composed(shape, ts: float) -> float | None:
    """When the turn's prompt was composed (its shape's `composed`, bakeoff/capture.py); None on
    an older row."""
    composed = shape.get("composed") if isinstance(shape := _json(shape), dict) else None
    return composed if type(composed) in (int, float) and composed <= ts else None


def turn_of_line(conn: sqlite3.Connection, line_id: int) -> int:
    """The captured turn whose lines (refs) hold this member line."""
    row = conn.execute("SELECT id FROM bakeoff_turn WHERE EXISTS (SELECT 1 FROM json_each(refs) "
                       "WHERE value=?) ORDER BY id LIMIT 1", (f"c:{line_id}",)).fetchone()
    if row is None:
        raise LookupError(f"no captured turn holds line {line_id}")
    return row[0]


def prompt_of(conn: sqlite3.Connection, turn_id: int) -> str:
    """The turn's prompt: its first user message (perception.observed.prompt_turns' rule)."""
    msgs = _json(_turn(conn, turn_id)[4])
    for m in msgs if isinstance(msgs, list) else ():
        if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str):
            return m["content"]
    raise LookupError(f"bakeoff_turn {turn_id} has no prompt")


def _his_line(conn, turn_id: int, speaker: int, channel: str, line_id: int, ts: float,
              human: int) -> dict:
    """The line of his the turn answered: the trigger of the speaker's utterance on that channel
    that became the turn's first line (the same words; else the nearest in time)."""
    text = conn.execute("SELECT text FROM chat_line WHERE id=?", (line_id,)).fetchone()
    trigger = conn.execute(
        "SELECT trigger_line FROM utterance WHERE guid=? AND channel=? AND trigger_line IS NOT "
        "NULL AND ts BETWEEN ? AND ? ORDER BY text IS ? DESC, abs(ts - ?), id LIMIT 1",
        (speaker, channel, ts - 600, ts + 600, text[0] if text else None, ts)).fetchone()
    row = conn.execute(
        f"SELECT {', '.join(LINE)} FROM chat_line WHERE id=? AND from_guid=? AND origin='human'",
        (trigger[0] if trigger else None, human)).fetchone()
    if row is None:
        raise LookupError(f"bakeoff_turn {turn_id} answers no line of his")
    return dict(zip(LINE, row))


def _burst(conn, his: dict, human: int, until: float, *,
           shown: tuple[str, float] | None = None) -> list[dict]:
    """The paste his line is a row of, as the engine gathers one (talk/engine.py _on_paste): his
    rows of one paste kind on one channel, to one member, from the first until PASTE_BURST_S
    later, and of those only the rows the prompt could have read: up to `until` (when it was
    composed: a row after it was never read, and replaying it would credit the new code with
    it), or, on a row with no composition time, `shown` (its recorded prompt, its line's time):
    a row its prompt shows, as the prompt renders a line, not after its line. Read from his first
    row after a quiet PASTE_BURST_S, where a burst always begins."""
    from leeroy_mind.talk.pastes import PASTE_BURST_S, machine_kind, paste_kind
    if machine_kind(his["text"]) not in ("meter", "check"):
        return []
    kind = paste_kind(his["text"])
    rows = [dict(zip(LINE, r)) for r in conn.execute(
        f"SELECT {', '.join(LINE)} FROM chat_line WHERE from_guid=? AND origin='human' "
        "AND channel=? AND to_guid=? AND ts BETWEEN ? AND ? ORDER BY ts, id",
        (human, his["channel"], his["to_guid"], his["ts"] - BURST_LOOKBACK_S,
         his["ts"] + PASTE_BURST_S))]
    rows = [r for r in rows if machine_kind(r["text"]) in ("meter", "check")
            and paste_kind(r["text"]) == kind]
    bursts: list[list[dict]] = []
    started = None
    for r in rows:
        if started is None or r["ts"] - started >= PASTE_BURST_S:
            bursts.append([])
            started = r["ts"]
        bursts[-1].append(r)
    burst = next(b for b in bursts if any(r["id"] == his["id"] for r in b))

    def read(r: dict) -> bool:  # the recorded prompt shows it: it came before the composition
        text = " ".join(strip_wow_markup(r["text"]).split())  # talk/prompt.py chat_line_text
        return shown is not None and bool(text) and r["ts"] <= shown[1] and text in shown[0]
    return [r for r in burst if r["ts"] <= until or r["id"] == his["id"] or read(r)]


def _group(conn, ts: float, human: int) -> tuple[list[int], bool]:
    """His group at `ts`: the members of the last group event, without him, and its raid flag."""
    row = conn.execute("SELECT payload FROM game_event WHERE type='group' AND ts<=? "
                       "ORDER BY ts DESC, id DESC LIMIT 1", (ts,)).fetchone()
    p = _json(row[0]) if row else None
    members = p.get("members") if isinstance(p, dict) else None
    return ([g for g in dict.fromkeys(members if isinstance(members, list) else ())
             if type(g) is int and g != human], isinstance(p, dict) and p.get("raid") is True)


def _engages(conn, rows: list[tuple]) -> list[tuple]:
    """For each boss result among the rows, the engage that began its fight even when it fell
    before the window (perception's _fight rule: the newest engage of that boss in that instance
    within ENGAGE_S before the result), so the fight's length survives the replay."""
    out, have = [], {r[0] for r in rows}
    for id_, ts, kind, _, payload in rows:
        p = _json(payload)
        if kind != "boss" or not isinstance(p, dict) or p.get("state") not in ("killed", "wiped"):
            continue
        for row in conn.execute("SELECT id, ts, type, guid, payload FROM game_event WHERE "
                                "type='boss' AND ts BETWEEN ? AND ? ORDER BY ts DESC, id DESC",
                                (ts - ENGAGE_S, ts)):
            e = _json(row[4])
            if (isinstance(e, dict) and e.get("state") == "engaged" and row[0] < id_
                    and (e.get("instance_id"), e.get("boss_id"))
                    == (p.get("instance_id"), p.get("boss_id"))):
                if row[0] not in have:
                    have.add(row[0])
                    out.append(row)
                break
    return out


def _events(conn, ts: float, human: int, window_s: float) -> list[dict]:
    """The bridge events stored in the window before `ts` whose server ts is not after it, and
    the engage of each boss result among them (_engages), oldest first. Left out: his login and
    logout, by his guid or the human flag (the replay sets his presence; an alt never becomes
    him), what the sandbox owns, chat, and rows that are no bridge event (the mind's own)."""
    _register()
    rows = conn.execute("SELECT id, ts, type, guid, payload FROM game_event WHERE ts BETWEEN ? "
                        "AND ? ORDER BY ts, id", (ts - window_s, ts)).fetchall()
    rows = sorted(rows + _engages(conn, rows), key=lambda r: (r[1], r[0]))
    out = []
    for _, _, kind, guid, payload in rows:
        p = _json(payload)
        if not isinstance(p, dict) or type(p.get("ts")) is not int or p["ts"] > ts * 1000:
            continue
        if kind in SANDBOX_OWNED or kind == "chat" or (
                kind in ("login", "logout") and (guid == human or p.get("human") is not False)):
            continue
        event = {"type": kind, **p}
        try:
            protocol.parse_event(json.dumps({"v": protocol.PROTOCOL_VERSION, **event}))
        except protocol.ProtocolError:
            continue
        out.append(event)
    return out


def episode(conn: sqlite3.Connection, turn_id: int, *, human: int,
            window_s: float = 300.0) -> Episode:
    """The episode around a captured reply turn: his group when its prompt was composed, the game
    events in the `window_s` before that (an older row, with no composition time: before its
    line), the line of his it answered, who answered, and every row of the paste when his line is
    a paste row."""
    ts, speaker, channel, line_id, _, shape = _turn(conn, turn_id)
    composed = _composed(shape, ts)
    end = ts if composed is None else composed
    his = _his_line(conn, turn_id, speaker, channel, line_id, ts, human)
    # a paste row after the composition was never read: on an older row, with no composition
    # time, perception's rule (its line less GUARD_S), but never before his line, which the reply
    # was composed after
    until = max(ts - GUARD_S if composed is None else composed, his["ts"])
    # there, the recorded prompt is the record of what it read: a row it shows was read
    try:
        shown = (prompt_of(conn, turn_id), ts) if composed is None else None
    except LookupError:
        shown = None
    group, raid = _group(conn, end, human)
    return Episode(group, _events(conn, end, human, window_s), his, speaker,
                   _burst(conn, his, human, until, shown=shown), raid)


def compare(before: str, after: str, observed: list[Observed]) -> dict[str, tuple[bool, bool]]:
    """Per category observed: whether the recorded prompt and the replayed one carried it."""
    return {o.category: (covered(o, before), covered(o, after)) for o in observed}


def case_path(path, data_dir) -> Path:
    """`path` for a case to save or read: refused (ValueError) unless it lies under
    <data dir>/turing/cases/, reached through no link or junction (a case holds his lines and a
    member's whole prompt, so it never lands where git or a sync could take it)."""
    raw = Path(os.path.abspath(Path(path).expanduser()))
    cases = Path(os.path.abspath(Path(data_dir).expanduser() / CASES))
    if any(p.is_symlink() or p.is_junction() for p in (raw, *raw.parents)):
        raise ValueError("a case path goes through a link or junction")
    if raw == cases or not raw.is_relative_to(cases):
        raise ValueError(f"a case is kept only under {cases}")
    return raw


def save(ep: Episode, prompt: str, path: Path) -> None:
    """The case as one JSON file (his line, the speaker's prompt: private, never committed). The
    caller checks the path (case_path)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps({"episode": dataclasses.asdict(ep), "prompt": prompt},
                                ensure_ascii=False, indent=1).encode("utf-8"))


def _line(x, where: str) -> dict:
    types = {"id": (int,), "ts": (int, float), "channel": (str,), "to_guid": (int,),
             "map": (int,), "zone": (int,), "text": (str,)}
    if not (isinstance(x, dict) and all(type(x.get(k)) in t for k, t in types.items())):
        raise ValueError(f"malformed case: {where}")
    return dict(x)


def load(path: Path) -> tuple[Episode, str]:
    """A saved case; ValueError when it is not one (a field missing or of the wrong type)."""
    data = json.loads(Path(path).read_bytes())
    e = data.get("episode") if isinstance(data, dict) else None
    if not isinstance(e, dict) or not isinstance(data.get("prompt"), str):
        raise ValueError("malformed case: episode and prompt")
    group, events, burst = e.get("group"), e.get("events"), e.get("burst", [])
    if not (isinstance(group, list) and all(type(g) is int for g in group)):
        raise ValueError("malformed case: group")
    if not (isinstance(events, list) and all(isinstance(x, dict) and isinstance(x.get("type"), str)
                                             for x in events)):
        raise ValueError("malformed case: events")
    if type(e.get("speaker")) is not int or not isinstance(burst, list):
        raise ValueError("malformed case: speaker or burst")
    his = _line(e.get("his_line"), "his_line")
    # a case saved before the flag was kept: a raid when his line was on raid or the group was
    # one by its size (what /group made of it then)
    raid = e.get("raid", his["channel"] in ("raid", "raid_warning") or len(group) > 4)
    if type(raid) is not bool:
        raise ValueError("malformed case: raid")
    return (Episode(list(group), list(events), his, e["speaker"],
                    [_line(x, "burst") for x in burst], raid), data["prompt"])
