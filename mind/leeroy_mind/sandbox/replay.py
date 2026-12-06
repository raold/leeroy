"""A recorded episode, replayed in the sandbox against new code: a reply prompt the live mind
captured (`bakeoff_turn`), his group then, the game events in the window before it and his line it
answered; what each prompt carried of what he saw (perception), before and after; and a case saved
to a private local file (mind-data/turing/cases/, never committed: `bakeoff_turn` rows are pruned
after 14 days). The live mind.db is only read, on a read-only connection."""
import dataclasses
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from leeroy_mind import protocol
from leeroy_mind.perception.coverage import covered
from leeroy_mind.perception.observed import Observed

from .runtime import SANDBOX_OWNED


@dataclass(frozen=True)
class Episode:
    group: list[int]   # his group at the turn, without him
    events: list[dict]  # bridge event objects (no "v"), oldest first, each with its server ts
    his_line: dict     # id, ts, channel, to_guid, map, zone, text: the line of his it answered
    speaker: int
    # every row of the paste his line is one of, oldest first, his line among them (his rows as
    # his_line has them); empty when his line is his own words
    burst: list[dict] = field(default_factory=list)


LINE = ("id", "ts", "channel", "to_guid", "map", "zone", "text")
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
    row = conn.execute("SELECT ts, guid, channel, line_id, messages FROM bakeoff_turn WHERE id=?",
                       (turn_id,)).fetchone()
    if row is None:
        raise LookupError(f"no bakeoff_turn {turn_id} (they are pruned after 14 days)")
    return row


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


def _burst(conn, his: dict, human: int) -> list[dict]:
    """The paste his line is a row of, as the engine gathers one (talk/engine.py _on_paste): his
    rows of one paste kind on one channel, to one member, from the first until PASTE_BURST_S
    later. Read from his first row after a quiet PASTE_BURST_S, where a burst always begins."""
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
    return next(b for b in bursts if any(r["id"] == his["id"] for r in b))


def _group(conn, ts: float, human: int) -> list[int]:
    """His group at `ts`: the members of the last group event, without him."""
    row = conn.execute("SELECT payload FROM game_event WHERE type='group' AND ts<=? "
                       "ORDER BY ts DESC, id DESC LIMIT 1", (ts,)).fetchone()
    p = _json(row[0]) if row else None
    members = p.get("members") if isinstance(p, dict) else None
    return [g for g in dict.fromkeys(members if isinstance(members, list) else ())
            if type(g) is int and g != human]


def _events(conn, ts: float, human: int, window_s: float) -> list[dict]:
    """The bridge events stored in the window before `ts` whose server ts is not after it, oldest
    first. Left out: his login and logout (the replay sets his presence), what the sandbox owns,
    chat, and rows that are no bridge event (the mind's own)."""
    _register()
    out = []
    for kind, guid, payload in conn.execute(
            "SELECT type, guid, payload FROM game_event WHERE ts BETWEEN ? AND ? ORDER BY ts, id",
            (ts - window_s, ts)):
        if kind in SANDBOX_OWNED or kind == "chat" or (kind in ("login", "logout")
                                                       and guid == human):
            continue
        p = _json(payload)
        if not isinstance(p, dict) or type(p.get("ts")) is not int or p["ts"] > ts * 1000:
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
    """The episode around a captured reply turn: his group then, the game events in the
    `window_s` before it, the line of his it answered, who answered, and every row of the paste
    when his line is a paste row."""
    ts, speaker, channel, line_id, _ = _turn(conn, turn_id)
    his = _his_line(conn, turn_id, speaker, channel, line_id, ts, human)
    return Episode(_group(conn, ts, human), _events(conn, ts, human, window_s), his, speaker,
                   _burst(conn, his, human))


def compare(before: str, after: str, observed: list[Observed]) -> dict[str, tuple[bool, bool]]:
    """Per category observed: whether the recorded prompt and the replayed one carried it."""
    return {o.category: (covered(o, before), covered(o, after)) for o in observed}


def save(ep: Episode, prompt: str, path: Path) -> None:
    """The case as one JSON file (his line, the speaker's prompt: private, never committed)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps({"episode": dataclasses.asdict(ep), "prompt": prompt},
                                ensure_ascii=False, indent=1).encode("utf-8"))


def load(path: Path) -> tuple[Episode, str]:
    data = json.loads(Path(path).read_bytes())
    e = data["episode"]
    return (Episode(list(e["group"]), list(e["events"]), dict(e["his_line"]), int(e["speaker"]),
                    list(e.get("burst", []))), str(data["prompt"]))
