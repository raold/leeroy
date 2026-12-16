"""Additive guild-life messages for bridge protocol v1.

Importing this module does not attach guild life to the app. Call ``register``
before encoding commands or receiving job events. Game-side handlers validate
command fields; these immutable messages preserve their wire names and defaults.
"""

from dataclasses import dataclass, field
from typing import cast

from leeroy_mind.protocol import register_command, register_event


_AUTO_MIN_MEMBERS = object()


@dataclass(frozen=True, slots=True)
class DayOwnerCheck:
    request_id: str
    origins: tuple[str, ...]
    expires_ms: int
    heroic_start: str = field(default="", metadata={"omit_default": True})
    owner_guid: int = field(default=0, metadata={"omit_default": True})


@dataclass(frozen=True, slots=True)
class FormRaid:
    id: str
    leader_guid: int
    members: tuple[int, ...]
    size: int
    heroic: bool = field(default=False, kw_only=True)
    map_id: int
    main_tank_guid: int
    assistants: tuple[int, ...] = ()
    day_check: DayOwnerCheck | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    day_prepared: str = field(default="", kw_only=True, metadata={"omit_default": True})


@dataclass(frozen=True, slots=True)
class Summon:
    id: str
    map_id: int
    guids: tuple[int, ...]
    where: str = "entrance"
    summon_human: bool = False
    summoner_guid: int = 0
    day_check: DayOwnerCheck | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    day_prepared: str = field(default="", kw_only=True, metadata={"omit_default": True})


@dataclass(frozen=True, slots=True)
class ClearLockout:
    id: str
    map_id: int
    guids: tuple[int, ...]
    difficulties: tuple[int, ...] = (0, 1, 2, 3)
    day_check: DayOwnerCheck | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    day_prepared: str = field(default="", kw_only=True, metadata={"omit_default": True})


@dataclass(frozen=True, slots=True)
class SetLootMaster:
    id: str
    member_guid: int
    looter_guid: int
    threshold: int = 4


@dataclass(frozen=True, slots=True)
class GiveLoot:
    id: str
    map: int
    instance_id: int
    source_entry: int
    index: int
    item_id: int
    to_guid: int
    receipt: bool = field(default=False, kw_only=True, metadata={"omit_default": True})


@dataclass(frozen=True, slots=True)
class GetLootReceipt:
    id: str
    give_id: str
    map: int
    instance_id: int
    source_entry: int
    index: int
    item_id: int
    to_guid: int


@dataclass(frozen=True, slots=True)
class StartOfflineRaid:
    id: str
    map_id: int
    size: int
    heroic: bool = field(default=False, kw_only=True)
    leader_guid: int
    members: tuple[int, ...]
    assistants: tuple[int, ...] = field(default=(), kw_only=True)
    loot_master_guid: int
    max_wipes: int = 6
    max_wipes_per_boss: int = 3
    timeout_min: int = 180
    min_members: int = cast(int, _AUTO_MIN_MEMBERS)
    day_check: DayOwnerCheck | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    day_prepared: str = field(default="", kw_only=True, metadata={"omit_default": True})
    day_driver_ticket: str = field(default="", kw_only=True, metadata={"omit_default": True})
    reserves: tuple[int, ...] = field(default=(), kw_only=True, metadata={"omit_default": True})
    stall_timeout_min: int | None = field(default=None, kw_only=True, metadata={"omit_none": True})

    def __post_init__(self) -> None:
        # Omitted and explicitly invalid values stay distinct: the server must
        # still reject an explicit zero rather than silently changing its meaning.
        if self.min_members is _AUTO_MIN_MEMBERS:
            object.__setattr__(self, "min_members", min(self.size * 4 // 5,
                                                       len(self.members) + 1))


@dataclass(frozen=True, slots=True)
class StopOfflineRaid:
    id: str
    raid_id: str


@dataclass(frozen=True, slots=True)
class GearUp:
    id: str
    guids: tuple[int, ...]
    ilvl: int = 264
    level_to: int = 80
    # Take the cast's bots down to ilvl (the [guild] regear_to one-shot); only to a hello listing "regear".
    regear: bool = False


@dataclass(frozen=True, slots=True)
class RaidControl:
    id: str
    member_guid: int
    action: str
    leader_guid: int = 0
    param: str = ""
    training_run: str = ""


@dataclass(frozen=True, slots=True)
class RemoveFriend:
    id: str
    guid: int


@dataclass(frozen=True, slots=True)
class SetSpec:
    id: str
    guid: int
    spec_no: int
    glyphs: bool = True


@dataclass(frozen=True, slots=True)
class BotDo:
    id: str
    guids: tuple[int, ...]
    action: str
    param: str
    target_guid: int = 0
    training_run: str = ""
    day_permit: str = field(default="", metadata={"omit_default": True})


@dataclass(frozen=True, slots=True)
class PlayStyleEntry:
    """One member's style in a playstyle_table: a bot_do "playstyle" param ("<delay>:<potions>"), and her
    persona's skill ("clutch", "solid" or "sloppy", playstyle.skill) for native's humanizer profiles. None
    leaves the field off the wire; a native that predates it ignores it."""
    guid: int
    param: str
    skill: str | None = field(default=None, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class PlayStyleTable:
    """The whole play-style table (playstyle/), at most 512 members, held natively for this connection
    only: native styles each member whenever she is free and he is in game outside a raid group, and
    takes back what the table added once it no longer lists her (an empty table, or the mind gone).
    Sent only to a hello that lists playstyle_table; refused playstyle_table_off with
    Leeroy.PlayStyle.Table at 0, when the mind keeps its one bot_do a member."""
    id: str
    styles: tuple[PlayStyleEntry, ...]


@dataclass(frozen=True, slots=True)
class StockItems:
    id: str
    guid: int
    items: tuple[int, ...]
    count: int = 5


@dataclass(frozen=True, slots=True)
class StringDo:
    """His string in game (godmode, D6 Part B): one cast member comes to him, joins his party,
    follows him (or stops), duels him, emotes at him or sits near him. Carried out at once or
    refused with one code in the ack; a done `job` (kind string_do) names what she did.
    His invitations in game (invites/) send it marked via="invite" (native Leeroy.Invites.Enable),
    and add go_to {spot, slot} and fish; the three fields go only when set, so a console string's
    wire is as it was."""
    id: str
    guid: int
    kind: str
    target_guid: int = 0
    emote: str = ""
    spot: str = field(default="", metadata={"omit_default": True})
    slot: int = field(default=0, metadata={"omit_default": True})
    via: str = field(default="", metadata={"omit_default": True})
    day_check: DayOwnerCheck | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    day_prepared: str = field(default="", kw_only=True, metadata={"omit_default": True})


@dataclass(frozen=True, slots=True)
class GuildAddRoster:
    """The posted raid lineup (decisions.lineup) the owner's add-from-guild picker follows while
    Leeroy.GuildAdd.FollowRoster is on: members first within each role, the bench only when nobody
    else fits, until until_ms (Unix ms, at most 12 h ahead). Empty members and bench clear it.
    Held in memory: a worldserver start clears it and the mind sends it again on hello."""
    id: str
    members: tuple[int, ...]
    bench: tuple[int, ...]
    until_ms: int


@dataclass(frozen=True, slots=True)
class StartMemberDungeon:
    id: str
    leader_guid: int
    members: tuple[int, ...]
    map_id: int
    day_check: DayOwnerCheck | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    day_prepared: str = field(default="", kw_only=True, metadata={"omit_default": True})
    dungeon_inspect: bool = field(default=False, kw_only=True, metadata={"omit_default": True})
    dungeon_driver_ticket: str = field(default="", kw_only=True, metadata={"omit_default": True})


@dataclass(frozen=True, slots=True)
class MemberDungeonCapability:
    ts: int
    enabled: bool
    guild: int
    human: int


@dataclass(frozen=True, slots=True)
class StopMemberDungeon:
    id: str
    start_id: str


@dataclass(frozen=True, slots=True)
class MemberDungeonStatus:
    id: str
    start_id: str


@dataclass(frozen=True, slots=True)
class JobSkip:
    guid: int
    reason: str


@dataclass(frozen=True, slots=True)
class Job:
    ts: int
    id: str
    kind: str
    state: str
    reason: str
    stage: str
    guids: tuple[int, ...]
    skipped: tuple[JobSkip, ...]
    kills: int
    wipes: int
    instance_id: int
    guid: int
    level: int
    avg_ilvl: int
    training_run: str = ""
    members_in_instance: int | None = None
    last_progress_ts: int | None = None
    boss_engaged: bool | None = None
    # What dungeon-clear's leader run is doing (offline running heartbeats): unknown, off, on,
    # paused, door. Absent from older worldservers.
    dc_state: str | None = None
    # A capped gear-up's progress: slots that kept an item above the cap (nothing capped could fill them).
    kept: int | None = None
    map_id: int | None = None
    returned: bool | None = None
    slot_held: bool | None = None
    revision: int | None = None


@dataclass(frozen=True, slots=True)
class GuildGroupAdd:
    guid: int
    role: str


@dataclass(frozen=True, slots=True)
class GuildGroup:
    """His own `.playerbots bot addN` filled his group from free guild members (mod-leeroy, not a
    raid call). reason "built": this run added `added`; "entered": he then reached an instance map
    leading that same group. map/instance_id/difficulty are where he is (instance_id 0 outside an
    instance); members are the guild's cast in his group, him excluded. roster_followed: the
    picker used the guild's posted lineup (guild_add_roster) for at least one member it added to
    this group (absent from older worldservers: False)."""
    ts: int
    reason: str
    size: int
    leader_guid: int
    raid: bool
    map: int
    instance_id: int
    difficulty: int
    added: tuple[GuildGroupAdd, ...]
    members: tuple[int, ...]
    roster_followed: bool = False


COMMANDS: dict[str, type] = {
    "form_raid": FormRaid,
    "summon": Summon,
    "clear_lockout": ClearLockout,
    "set_loot_master": SetLootMaster,
    "give_loot": GiveLoot,
    "get_loot_receipt": GetLootReceipt,
    "start_offline_raid": StartOfflineRaid,
    "start_member_dungeon": StartMemberDungeon,
    "member_dungeon_stop": StopMemberDungeon,
    "member_dungeon_status": MemberDungeonStatus,
    "offline_raid_stop": StopOfflineRaid,
    "gear_up": GearUp,
    "raid_control": RaidControl,
    "remove_friend": RemoveFriend,
    "set_spec": SetSpec,
    "bot_do": BotDo,
    "stock_items": StockItems,
    "string_do": StringDo,
    "guild_add_roster": GuildAddRoster,
    "playstyle_table": PlayStyleTable,
}


def register() -> None:
    """Register exactly the guild-life extension types; safe to call again."""
    for name, cls in COMMANDS.items():
        register_command(name, cls)
    register_event("job", Job)
    register_event("guild_group", GuildGroup)
    register_event("member_dungeon_capability", MemberDungeonCapability)
