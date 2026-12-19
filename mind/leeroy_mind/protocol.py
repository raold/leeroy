"""Bridge protocol v1: NDJSON messages between the mind and mod-leeroy."""

import dataclasses
import json
import math
import types
import typing
import unicodedata
from dataclasses import dataclass

from .ingress import WireOrigin, _wire_origin

PROTOCOL_VERSION = 1
MAX_LINE_BYTES = 65536
MAX_TEXT_BYTES = 255
CHAT_CHANNELS = frozenset(
    {"guild", "officer", "party", "raid", "raid_warning", "say", "yell", "whisper", "emote"})
SAY_CHANNELS = frozenset({"guild", "officer", "party", "raid", "say", "yell", "whisper"})


class ProtocolError(ValueError):
    pass


class VersionError(ProtocolError):
    pass


class UnknownType(ProtocolError):
    pass


@dataclass(frozen=True, slots=True)
class Member:
    guid: int
    name: str
    race: int
    class_: int
    gender: int
    level: int
    rank: int
    online: bool
    map: int
    zone: int
    spec_tab: int


@dataclass(frozen=True, slots=True)
class LootItem:
    item_id: int
    name: str
    quality: int
    index: int


@dataclass(frozen=True, slots=True)
class Hello:
    ts: int
    server: str
    version: str
    guild_id: int
    human_guid: int
    # What native understands beyond the base protocol ("item_links"); an older one sends none.
    features: tuple[str, ...] = ()
    # The worldserver process's start (Unix ms); 0 from an older native. A later value than a
    # stored one means native restarted, taking its in-memory jobs, fences and journals with it.
    started_ms: int = 0


@dataclass(frozen=True, slots=True)
class Cast:
    ts: int
    members: tuple[Member, ...]


@dataclass(frozen=True, slots=True)
class Login:
    ts: int
    guid: int
    human: bool


@dataclass(frozen=True, slots=True)
class Logout:
    ts: int
    guid: int
    human: bool


@dataclass(frozen=True, slots=True)
class Chat:
    ts: int
    channel: str
    from_guid: int
    from_name: str
    to_guid: int
    text: str
    map: int
    zone: int
    via_bridge: bool = False


@dataclass(frozen=True, slots=True)
class TextEmote:
    ts: int
    guid: int
    emote: str
    target_guid: int
    via_bridge: bool = False


@dataclass(frozen=True, slots=True)
class AfkEvent:
    ts: int
    guid: int
    on: bool


@dataclass(frozen=True, slots=True)
class OwnerFlag:
    """His `.bot` in game: guid names the member, 0 when he gave no name."""
    ts: int
    guid: int


@dataclass(frozen=True, slots=True)
class Boss:
    ts: int
    map: int
    instance_id: int
    boss_id: int
    boss_name: str
    state: str
    members: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Death:
    ts: int
    guid: int
    map: int
    killer_entry: int


@dataclass(frozen=True, slots=True)
class Resurrect:
    ts: int
    guid: int


@dataclass(frozen=True, slots=True)
class LootDrop:
    ts: int
    map: int
    instance_id: int
    source_entry: int
    items: tuple[LootItem, ...]
    # Whether the group whose drop it is hands loot out through a master looter; None: an older native
    master_loot: bool | None = None


@dataclass(frozen=True, slots=True)
class LootWon:
    ts: int
    guid: int
    item_id: int
    name: str
    method: str


@dataclass(frozen=True, slots=True)
class Achievement:
    ts: int
    guid: int
    achievement_id: int
    name: str


@dataclass(frozen=True, slots=True)
class BgEnd:
    ts: int
    bg_type: int
    winner: str
    members: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class BgStart:
    """A battleground holding a tracked player opened its gates (never an arena). bg_type is the
    battleground played (a random queue's real one), map its map."""
    ts: int
    instance_id: int
    bg_type: int
    map: int


@dataclass(frozen=True, slots=True)
class BgJoin:
    """A tracked player entered a battleground; team is "alliance" or "horde"."""
    ts: int
    instance_id: int
    bg_type: int
    guid: int
    team: str


@dataclass(frozen=True, slots=True)
class BgLeave:
    """A tracked player left a battleground before its end (after the end nothing is sent)."""
    ts: int
    instance_id: int
    guid: int


@dataclass(frozen=True, slots=True)
class BgRow:
    """One tracked player's scoreboard line. objectives: the type's own columns in the scoreboard's
    order (modules/mod-leeroy/README.md, "Battlegrounds"); none for a type without any."""
    guid: int
    team: str
    kb: int
    hk: int
    deaths: int
    honor: int
    damage: int
    healing: int
    objectives: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class BgUpdate:
    """The running scoreboard, at most one a Leeroy.Battleground.UpdateMs and only when it moved,
    and at least one a minute while the match goes on. alliance and horde are the core's team
    scores in WSG, AB and EotS, the only types that fill them; -1 (unknown) for every other type
    (AV, IC, SotA and Slavery Valley keep theirs where the core has no getter). Only each
    battleground's newest is stored (Store.insert_game_event)."""
    ts: int
    instance_id: int
    bg_type: int
    elapsed_ms: int
    alliance: int
    horde: int
    rows: tuple[BgRow, ...]


@dataclass(frozen=True, slots=True)
class BgScore:
    """The final scoreboard, sent just before the unchanged bg_end; alliance and horde as in
    BgUpdate (-1: unknown, so 0-0 is never a shutout)."""
    ts: int
    instance_id: int
    bg_type: int
    map: int
    duration_ms: int
    winner: str
    alliance: int
    horde: int
    rows: tuple[BgRow, ...]


@dataclass(frozen=True, slots=True)
class Zone:
    ts: int
    guid: int
    zone_id: int
    zone_name: str
    map: int = -1  # -1 from an older native, which sent no map


@dataclass(frozen=True, slots=True)
class Group:
    ts: int
    leader_guid: int
    raid: bool
    members: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class DcStatus:
    ts: int
    tank_guid: int
    enabled: bool
    paused: bool
    payload: str


@dataclass(frozen=True, slots=True)
class AckUnavailable:
    guid: int
    code: str


@dataclass(frozen=True, slots=True)
class Ack:
    ts: int
    id: str
    ok: bool
    error: str
    # A start_offline_raid refused for a roster body: every unavailable roster member with its code
    # (dead, in_combat, in_instance, ...), not only the one `error` names. Empty from an older native
    # and on every other ack.
    unavailable: tuple[AckUnavailable, ...] = ()


@dataclass(frozen=True, slots=True)
class Pong:
    ts: int
    id: str


@dataclass(frozen=True, slots=True)
class Error:
    ts: int
    message: str
    id: str = ""


Event = (Hello | Cast | Login | Logout | Chat | TextEmote | AfkEvent | Boss | Death | Resurrect
         | LootDrop | LootWon | Achievement | BgEnd | BgStart | BgJoin | BgLeave | BgUpdate | BgScore
         | Zone | Group | DcStatus | Ack | Pong | Error)


@dataclass(frozen=True, slots=True)
class Ping:
    id: str


@dataclass(frozen=True, slots=True)
class GetCast:
    id: str


@dataclass(frozen=True, slots=True)
class Say:
    id: str
    guid: int
    channel: str
    text: str
    to_guid: int = 0
    quiet_in_combat: bool = False


@dataclass(frozen=True, slots=True)
class Emote:
    id: str
    guid: int
    emote: str
    target_guid: int = 0


@dataclass(frozen=True, slots=True)
class HumanSay:
    id: str
    channel: str
    text: str
    to_name: str = ""


@dataclass(frozen=True, slots=True)
class SetRank:
    id: str
    guid: int
    rank: int


@dataclass(frozen=True, slots=True)
class SetMotd:
    id: str
    text: str


@dataclass(frozen=True, slots=True)
class AddFriend:
    id: str
    guid: int
    note: str


@dataclass(frozen=True, slots=True)
class Afk:
    id: str
    guid: int
    on: bool
    message: str = ""


Command = Ping | GetCast | Say | Emote | HumanSay | SetRank | SetMotd | AddFriend | Afk

_CORE_EVENTS: dict[str, type] = {
    "hello": Hello, "cast": Cast, "login": Login, "logout": Logout, "chat": Chat,
    "text_emote": TextEmote, "afk": AfkEvent, "owner_flag": OwnerFlag, "boss": Boss, "death": Death,
    "resurrect": Resurrect, "loot_drop": LootDrop, "loot_won": LootWon,
    "achievement": Achievement, "bg_end": BgEnd, "bg_start": BgStart, "bg_join": BgJoin,
    "bg_leave": BgLeave, "bg_update": BgUpdate, "bg_score": BgScore, "zone": Zone, "group": Group,
    "dc_status": DcStatus, "ack": Ack, "pong": Pong, "error": Error,
}
_CORE_COMMANDS: dict[str, type] = {
    "ping": Ping, "get_cast": GetCast, "say": Say, "emote": Emote, "human_say": HumanSay,
    "set_rank": SetRank, "set_motd": SetMotd, "add_friend": AddFriend, "afk": Afk,
}
_events: dict[str, type] = dict(_CORE_EVENTS)
_commands: dict[str, type] = dict(_CORE_COMMANDS)
CORE_EVENT_TYPES = frozenset(_CORE_EVENTS)


def event_type(ev) -> str:
    """The wire type name of a parsed event: "chat", or the name an extension registered."""
    for name, cls in _events.items():
        if type(ev) is cls:
            return name
    return type(ev).__name__.lower()


def _register(registry: dict[str, type], core: dict[str, type], type_name: str, cls: type) -> None:
    if not isinstance(type_name, str) or not type_name:
        raise ValueError("type name must be a non-empty string")
    if not isinstance(cls, type) or not dataclasses.is_dataclass(cls):
        raise ValueError(f"{cls!r} is not a dataclass")
    if type_name in core:
        raise ValueError(f"{type_name!r} is a core type")
    existing = registry.get(type_name)
    if existing is cls:
        return
    if existing is not None:
        raise ValueError(f"{type_name!r} is already registered to {existing.__name__}")
    registry[type_name] = cls


def register_event(type_name: str, cls: type) -> None:
    _register(_events, _CORE_EVENTS, type_name, cls)


def register_command(type_name: str, cls: type) -> None:
    _register(_commands, _CORE_COMMANDS, type_name, cls)


def _key(field_name: str) -> str:
    return field_name[:-1] if field_name.endswith("_") else field_name


def _convert(value, hint, where: str):
    if typing.get_origin(hint) in (types.UnionType, typing.Union):
        args = typing.get_args(hint)
        if len(args) == 2 and type(None) in args:
            inner = next(arg for arg in args if arg is not type(None))
            return None if value is None else _convert(value, inner, where)
    if hint is bool or hint is int or hint is str:
        if type(value) is not hint:
            raise ProtocolError(f"field {where}: expected {hint.__name__}")
        return value
    if hint is float:
        if type(value) not in (int, float):
            raise ProtocolError(f"field {where}: expected finite number")
        try:
            number = float(value)
        except OverflowError:
            raise ProtocolError(f"field {where}: expected finite number") from None
        if not math.isfinite(number):
            raise ProtocolError(f"field {where}: expected finite number")
        return number
    if typing.get_origin(hint) is tuple:
        item_hint = typing.get_args(hint)[0]
        if type(value) is not list:
            raise ProtocolError(f"field {where}: expected array")
        return tuple(_convert(v, item_hint, f"{where}[{i}]") for i, v in enumerate(value))
    if isinstance(hint, type) and dataclasses.is_dataclass(hint):
        return _build(hint, value, where)
    raise ProtocolError(f"field {where}: unsupported type {hint}")


def _build(cls: type, obj, where: str = ""):
    if type(obj) is not dict:
        raise ProtocolError(f"field {where}: expected object")
    hints = typing.get_type_hints(cls)
    prefix = f"{where}." if where else ""
    kwargs = {}
    for f in dataclasses.fields(cls):
        key = _key(f.name)
        if key not in obj:
            if f.default is not dataclasses.MISSING or f.default_factory is not dataclasses.MISSING:
                continue
            raise ProtocolError(f"missing field: {prefix}{key}")
        kwargs[f.name] = _convert(obj[key], hints[f.name], f"{prefix}{key}")
    return cls(**kwargs)


def parse_event(line: bytes | str) -> Event:
    """Parse one bridge line. Raises ProtocolError (or a subclass) and nothing else."""
    try:
        raw = line.encode("utf-8", "replace") if isinstance(line, str) else bytes(line)
        if len(raw) > MAX_LINE_BYTES:
            raise ProtocolError(f"line too long: {len(raw)} bytes")
        try:
            obj = json.loads(raw.decode("utf-8", "replace"))
        except (ValueError, RecursionError) as exc:
            raise ProtocolError(f"invalid json: {exc}") from None
        if type(obj) is not dict:
            raise ProtocolError("message is not a json object")
        v = obj.get("v")
        if type(v) is not int or v != PROTOCOL_VERSION:
            raise VersionError(f"unsupported v: {v!r}")
        type_name = obj.get("type")
        if type(type_name) is not str:
            raise ProtocolError("field type: expected str")
        cls = _events.get(type_name)
        if cls is None:
            raise UnknownType(f"unknown type: {type_name}")
        return _build(cls, obj)
    except ProtocolError:
        raise
    except Exception as exc:
        raise ProtocolError(f"unparseable line: {exc.__class__.__name__}") from None


def parse_event_with_origin(line: bytes | str, *, received_at: float,
                            transport_epoch: int) -> tuple[Event, WireOrigin | None]:
    """Parse compatibly, adding strict complete-envelope metadata when available.

    Constructing metadata here does not grant native dispatcher authority.
    An ordinary accepted event may have no strict provenance.
    """
    ev = parse_event(line)
    return ev, _wire_origin(line, received_at=received_at, transport_epoch=transport_epoch)


def clean_say_text(text: str) -> str:
    """The chat-line rule without a length cut: `|` and control characters dropped, whitespace
    collapsed to single spaces, none at either end."""
    out = []
    for c in text:
        if c == "|":
            continue
        if c in "\r\n\t":
            out.append(" ")
        elif unicodedata.category(c) in ("Cc", "Cs"):
            continue
        elif c.isspace():
            out.append(" ")
        else:
            out.append(c)
    return " ".join("".join(out).split())


def sanitize_say_text(text: str) -> str:
    """clean_say_text, cut to MAX_TEXT_BYTES of UTF-8 on a character boundary."""
    return clean_say_text(text).encode("utf-8")[:MAX_TEXT_BYTES].decode("utf-8", "ignore").rstrip()


def _jsonable(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {_key(f.name): _jsonable(getattr(value, f.name)) for f in dataclasses.fields(value)
                if not (f.metadata.get("omit_none") is True and getattr(value, f.name) is None)
                and not (f.metadata.get("omit_default") is True and getattr(value, f.name) == f.default)}
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    return value


# A command carrying a day check goes out as day_check_<type>; the driver preparations have names of
# their own (encode_command). Old native guild handlers would otherwise run them as the real thing.
DAY_CHECK_TYPES = frozenset(
    {"string_do", "clear_lockout", "form_raid", "summon", "start_offline_raid", "start_member_dungeon"})
DRIVER_TYPES = {"start_offline_raid": ("day_prepare_offline_driver",),
                "start_member_dungeon": ("member_dungeon_inspect", "member_dungeon_prepare_driver")}


def wire_command_types(registered=None) -> frozenset[str]:
    """Every type name encode_command can put on the wire for these registered command types
    (default: all registered now)."""
    registered = set(_commands if registered is None else registered)
    names = set(registered)
    for name in registered:
        if name in DAY_CHECK_TYPES:
            names.add("day_check_" + name)
        names.update(DRIVER_TYPES.get(name, ()))
    return frozenset(names)


def encode_command(cmd, ts_ms: int) -> bytes:
    type_name = next((n for n, c in _commands.items() if type(cmd) is c), None)
    if type_name is None:
        raise ValueError(f"not a registered command: {type(cmd).__name__}")
    body = _jsonable(cmd)
    if isinstance(cmd, Say):
        if type(cmd.quiet_in_combat) is not bool:
            raise ValueError('quiet_in_combat must be a boolean')
        if not cmd.quiet_in_combat:
            body.pop('quiet_in_combat')  # off keeps the existing wire message byte-for-byte
    # Old native guild handlers ignore optional fields. They must reject a read-only day check by type.
    if type_name == "start_offline_raid" and body.get("day_driver_ticket"):
        if not body.get("day_check") or body.get("day_prepared"):
            raise ValueError("driver preparation requires an original offline raid check")
        type_name = "day_prepare_offline_driver"
    elif type_name == "start_member_dungeon" and (body.get("dungeon_inspect") or body.get("dungeon_driver_ticket")):
        if not body.get("day_check") or body.get("day_prepared"):
            raise ValueError("driver preparation requires the bound heroic check")
        type_name = "member_dungeon_prepare_driver" if body.get("dungeon_driver_ticket") else "member_dungeon_inspect"
    elif type_name in DAY_CHECK_TYPES and body.get("day_check"):
        type_name = "day_check_" + type_name
    if isinstance(cmd, (Say, HumanSay)) and cmd.channel not in SAY_CHANNELS:
        raise ValueError(f"channel not allowed: {cmd.channel!r}")
    if isinstance(cmd, (Say, HumanSay, SetMotd)):
        body["text"] = sanitize_say_text(cmd.text)
    if isinstance(cmd, HumanSay) and body["text"].startswith((".", "!")):
        raise ValueError("human_say text may not start with '.' or '!'")
    envelope = {"v": PROTOCOL_VERSION, "type": type_name, "ts": ts_ms}
    line = json.dumps({**envelope, **body}, separators=(",", ":")).encode("ascii") + b"\n"
    if len(line) > MAX_LINE_BYTES:
        raise ValueError("command line too long")
    return line
