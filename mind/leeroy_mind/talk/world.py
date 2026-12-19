"""The mind's view of the guild: who is online, who is grouped, who can see which line."""
import dataclasses
import logging
from collections import deque
from dataclasses import dataclass
from typing import Callable

from leeroy_mind.discord import layout
from leeroy_mind.discord.channels import is_private
from leeroy_mind.discord.transport import channel_id, is_discord
from leeroy_mind.protocol import (AfkEvent, Cast, Chat, Death, Event, Group, Hello, Login, Logout,
                                  Member, Zone)
from leeroy_mind.storage.rows import ChatLineRow
from leeroy_mind.talk import pastes
from leeroy_mind.wow import CAST_MIN_LEVEL, RAID_INSTANCES, RAID_ZONES

BOT_COMMANDS = frozenset({
    "follow", "stay", "wait", "flee", "attack", "grind", "summon", "release", "revive", "loot",
    "ss", "co", "nc", "dc", "do", "reset", "autogear", "maintenance", "tank", "heal", "dps",
    "los", "home", "rti", "formation", "ready", "leave", "invite", "give", "trade", "cast",
    "use", "equip"})
_PREFIXES = ("co ", "nc ", "dc ")
_MAX_COMMAND_TOKENS = 4
_PRONOUNS = frozenset({"you", "u", "we", "i", "ya", "they", "he", "she"})
# An "offline" ack (the bot was not in the world, as between maps on a far teleport) takes a
# member out of `online` for this long, or until any event of hers shows she is back
# (correctness M3, liveops M4); a logout is the only way out for good.
OFFLINE_ACK_S = 60.0
_QUESTION_WORDS = frozenset({"what", "why", "who", "how", "where", "when", "which"})
log = logging.getLogger(__name__)


def looks_like_bot_command(text: str) -> bool:
    """A playerbots command typed by the human: no reply, no thread. A command is short (4
    tokens or fewer), is not a question, and does not read as speech: "do you need heals",
    "wait what" are chat while "wait" and "do pull" are commands."""
    t = text.strip().lower()
    if t.startswith(_PREFIXES):
        return True
    if t.endswith("?"):
        return False
    tokens = t.split()
    if not tokens or tokens[0].strip(",.!?:;") not in BOT_COMMANDS \
            or len(tokens) > _MAX_COMMAND_TOKENS:
        return False
    if len(tokens) > 1:
        second = tokens[1].strip(",.!?:;")
        if second in _QUESTION_WORDS or (tokens[0] == "do" and second in _PRONOUNS):
            return False
    return True


@dataclass(frozen=True, slots=True)
class SeenLine:
    row: ChatLineRow
    audience: frozenset[int]


class WorldView:
    def __init__(self, *, is_officer: Callable[[int], bool],
                 discord_roster: Callable[[], dict[int, Member]] | None = None):
        self.is_officer = is_officer
        self._discord_roster = discord_roster
        self._saved_discord_members: dict[int, Member] | None = None
        self._cast_seen = False
        self.human_guid = 0
        self.human_called = "he"  # what the guild calls him: the name in a collapsed paste's line
        self.members: dict[int, Member] = {}
        self.online: set[int] = set()  # cast guids only; the human is human_online
        self._acked_off: dict[int, float] = {}  # taken out by an "offline" ack, and when
        self.human_online = False
        self.human_last_active = 0.0
        self.human_afk = False
        self.human_zone = 0
        self.human_map = 0  # his map by his last line, death or raid zone (human_raiding)
        self.group: Group | None = None
        # when each member's zone and map were last seen, in event order (place_of)
        self._place_seen: dict[int, tuple[int, int]] = {}
        self._seen_n = 0
        self.afk: set[int] = set()
        self.history: deque[SeenLine] = deque(maxlen=300)
        self.last_spoke: dict[int, float] = {}
        # who sits in a `voice:` channel's room, once the voice extension is attached
        self.room_audience: Callable[[str], frozenset[int]] | None = None
        self.group_audience: Callable[[str], frozenset[int]] | None = None

    def cast_guids(self) -> set[int]:
        return {g for g, m in self.members.items()
                if g != self.human_guid and m.level >= CAST_MIN_LEVEL}

    def discord_members(self) -> dict[int, Member]:
        """Before the first bridge cast, Discord can use a saved guild roster snapshot. It
        is read once, never gives anyone a game body, and every cast permanently replaces it."""
        if self._cast_seen or self._discord_roster is None:
            return self.members
        if self._saved_discord_members is None:
            try:
                self._saved_discord_members = {g: dataclasses.replace(m, online=False)
                                              for g, m in self._discord_roster().items()}
            except Exception as exc:
                log.warning("discord_roster_failed: kind=%s", type(exc).__name__)
                return {}
        return self._saved_discord_members

    def _touch_member(self, guid: int, **changes) -> None:
        m = self.members.get(guid)
        if m is not None:
            self.members[guid] = dataclasses.replace(m, **changes)
            if "zone" in changes or "map" in changes:
                self._seen_n += 1
                zone_at, map_at = self._place_seen.get(guid, (0, 0))
                self._place_seen[guid] = (self._seen_n if "zone" in changes else zone_at,
                                          self._seen_n if "map" in changes else map_at)

    def place_of(self, guid: int) -> tuple[int, int, bool]:
        """(zone, map, current) for `guid`: current says the map was seen at least as late as
        the zone. A zone event from an older native carries no map, so after it the map may be
        another continent's until a line, a death or a zone with its map says it again. Callers
        pass the speaking member's guid, so the zone is hers. (0, -1, False) for a guid the
        world does not know."""
        m = self.members.get(guid)
        if m is None:
            return 0, -1, False
        zone_at, map_at = self._place_seen.get(guid, (0, 0))
        return m.zone, m.map, map_at >= zone_at

    def mark_offline(self, guid: int, now: float) -> None:
        """The bridge answered "offline" for her: out of `online` until she shows up again or
        OFFLINE_ACK_S passes (refresh)."""
        if guid in self.online:
            self.online.discard(guid)
            self._acked_off[guid] = now

    def _back(self, guid: int) -> None:
        if self._acked_off.pop(guid, None) is not None:
            m = self.members.get(guid)
            if m is not None and m.online and guid in self.cast_guids():
                self.online.add(guid)

    def refresh(self, now: float) -> None:
        """The tick: an "offline" mark older than OFFLINE_ACK_S runs out."""
        for guid, at in list(self._acked_off.items()):
            if now - at >= OFFLINE_ACK_S:
                self._back(guid)

    def set_group(self, ev: Group) -> None:
        """A group event with no leader and no members means the group is gone."""
        self.group = None if ev.leader_guid == 0 and not ev.members else ev

    def apply(self, ev: Event, now: float) -> None:
        """A hello (a new connection) forgets every AFK flag (final fix wave ruling): the
        bridge forgets what it published at each greeting and re-sends only the players who
        are AFK, and a hard worldserver kill sends no logout that would clear them. Any event
        of a member's but her logout ends an "offline" mark (mark_offline)."""
        if isinstance(ev, Hello):
            if ev.human_guid:
                self.human_guid = ev.human_guid
            self.human_online = ev.human_guid != 0
            self.human_afk = False
            self.afk.clear()
            if self.human_online:
                self.human_last_active = now
            return
        if isinstance(ev, Cast):
            self._cast_seen = True
            self._saved_discord_members = None
            self.members = {m.guid: m for m in ev.members}
            self._place_seen.clear()  # a push says each member's zone and map at once
            cast = self.cast_guids()
            self.online = {g for g in cast if self.members[g].online}
            self._acked_off.clear()
            self.afk &= cast
            h = self.members.get(self.human_guid)
            if h is not None:
                self.human_online = h.online
                self.human_map = h.map
            return
        if isinstance(ev, Group):
            self.set_group(ev)
            return
        guid = ev.from_guid if isinstance(ev, Chat) else getattr(ev, "guid", None)
        if not guid:
            return
        if isinstance(ev, (Login, Logout)) and ev.human:
            self.human_guid = guid  # the mind often starts before he logs in: hello said 0
        is_human = guid == self.human_guid
        if isinstance(ev, Logout):
            self._acked_off.pop(guid, None)
        elif not is_human:
            self._back(guid)  # any other event of hers: she is in the world
        if isinstance(ev, (Login, Logout)):
            on = isinstance(ev, Login)
            if is_human or ev.human:
                self.human_online = on
                if not on:
                    self.human_afk = False
                    self.human_zone = self.human_map = 0
            elif on:
                self.online.add(guid)
            else:
                self.online.discard(guid)
                self.afk.discard(guid)
            self._touch_member(guid, online=on)
        elif isinstance(ev, AfkEvent):
            if is_human:
                self.human_afk = ev.on
            elif ev.on:
                self.afk.add(guid)
            else:
                self.afk.discard(guid)
        elif isinstance(ev, Zone):
            # Zone.map is -1 from an older native, which sent no map
            self._touch_member(guid, zone=ev.zone_id, **({"map": ev.map} if ev.map >= 0 else {}))
            if is_human:
                self.human_zone = ev.zone_id
                self.human_map = RAID_ZONES.get(ev.zone_id, 0)
        elif isinstance(ev, Chat) and not is_discord(ev.channel):
            self._touch_member(guid, map=ev.map, zone=ev.zone)
            if is_human:
                self.human_zone, self.human_map = ev.zone, ev.map
        elif isinstance(ev, Death):
            self._touch_member(guid, map=ev.map)
            if is_human:
                self.human_map = ev.map
        if is_human:
            self.human_last_active = now

    def in_group(self, guid: int) -> bool:
        g = self.group
        return g is not None and (guid in g.members or guid == g.leader_guid)

    def human_raiding(self) -> bool:
        """He is raiding: online and in a raid group, or standing in a raid instance
        (wow.RAID_INSTANCES: the map his last line or death carried, or his raid zone)."""
        if not self.human_online or not self.human_guid:
            return False
        g = self.group
        if g is not None and g.raid and self.in_group(self.human_guid):
            return True
        return self.human_map in RAID_INSTANCES

    def audience(self, channel: str, *, from_guid: int, to_guid: int = 0,
                 zone: int = 0) -> frozenset[int]:
        """Cast guids that can see a line on this channel right now. A Discord channel's
        (discord.layout.audience): the whole cast, online or not, its officers only in an
        officers' channel, the two of a DM, and him in each."""
        from leeroy_mind.discord.channels import is_group
        if is_group(channel):
            return self.group_audience(channel) if self.group_audience else frozenset()
        if is_discord(channel):
            cast = {g for g, m in self.discord_members().items()
                    if g != self.human_guid and m.level >= CAST_MIN_LEVEL}
            return layout.audience(channel_id(channel), cast=cast,
                                   officers={g for g in cast if self.is_officer(g)},
                                   human=self.human_guid)
        cast = self.cast_guids()
        online = self.online & cast
        if channel.startswith("voice:"):
            return self.room_audience(channel) & online if self.room_audience else frozenset()
        if channel == "guild":
            return frozenset(online)
        if channel == "officer":
            return frozenset(g for g in online if self.is_officer(g))
        if channel == "whisper":
            return frozenset({from_guid, to_guid} & cast)
        grouped = {g for g in online if self.in_group(g)}
        if channel in ("party", "raid", "raid_warning"):
            return frozenset(grouped)
        if channel in ("say", "yell"):
            return frozenset(g for g in grouped if self.members[g].zone == zone)
        return frozenset()

    def conversation_readers(self, channel, *, from_guid, to_guid=0, comms=None, human_officer=False):
        """Observed readers, including the owner when this conversation reaches him."""
        member = self.members.get(from_guid)
        zone = getattr(member, 'zone', 0)
        readers = set(self.audience(channel, from_guid=from_guid, to_guid=to_guid, zone=zone))
        human = self.human_guid
        if is_private(channel):
            return frozenset({from_guid, to_guid} - {0})
        if not is_discord(channel) and human and self.human_online:
            heard = (channel == 'guild' or channel == 'officer' and human_officer
                or channel in ('party', 'raid', 'raid_warning') and self.in_group(human)
                or channel in ('say', 'yell') and self.in_group(human) and self.human_zone == zone
                or channel.startswith('voice:') and comms is not None and comms.available()
                   and comms.human_room() == channel.removeprefix('voice:'))
            if heard:
                readers.add(human)
        return frozenset(readers)

    def add_line(self, row: ChatLineRow, now: float) -> SeenLine:
        seen = SeenLine(row, self.audience(
            row.channel, from_guid=row.from_guid, to_guid=row.to_guid, zone=row.zone))
        self.history.append(seen)
        if row.from_guid:
            self.last_spoke[row.from_guid] = now
        if row.from_guid == self.human_guid:
            self.human_last_active = now
            self.human_zone = row.zone
        return seen

    def visible_to(self, seen: SeenLine, guid: int) -> bool:
        return guid in seen.audience

    def recent_visible(self, guid: int, n: int = 8, channel: str | None = None,
                       keep: Callable[[ChatLineRow], bool] | None = None) -> list[ChatLineRow]:
        """The last n lines `guid` could see, oldest first; with `keep`, the last n of those
        it accepts."""
        vis = [seen.row for seen in self.history
               if guid in seen.audience and (channel is None or seen.row.channel == channel)
               and (keep is None or keep(seen.row))]
        return self._collapse(vis)[-n:]

    def _collapse(self, rows: list[ChatLineRow]) -> list[ChatLineRow]:
        """`rows` with each run of his addon paste rows (a damage meter's, a buff check's) as the
        one line pastes.summary gives, stamped as the run's last row. A run is one paste: of one
        kind, on one channel to one recipient, each row within PASTE_BURST_S of the one before and
        none a new head."""
        out: list[ChatLineRow] = []
        run: list[ChatLineRow] = []

        def flush():
            if run:
                paste = pastes.parse_burst(run)
                out.append(dataclasses.replace(run[-1], text=pastes.summary(paste, called=self.human_called)))
                run.clear()
        for r in rows:
            kind = pastes.machine_kind(r.text) if r.from_guid == self.human_guid else None
            if kind in ("meter", "check") and (not run or (
                    pastes.paste_kind(run[0].text) == kind and (r.channel, r.to_guid) == (
                        run[-1].channel, run[-1].to_guid)
                    and r.ts - run[-1].ts <= pastes.PASTE_BURST_S and not pastes.is_head(r.text))):
                run.append(r)
                continue
            flush()
            if kind in ("meter", "check"):
                run.append(r)
            else:
                out.append(r)
        flush()
        return out

    def human_idle(self, now: float, idle_s: float = 600) -> bool:
        return self.human_afk or now - self.human_last_active > idle_s
