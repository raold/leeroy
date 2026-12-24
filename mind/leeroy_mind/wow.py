from typing import NamedTuple

RACES = {1: "Human", 2: "Orc", 3: "Dwarf", 4: "Night Elf", 5: "Undead", 6: "Tauren",
         7: "Gnome", 8: "Troll", 10: "Blood Elf", 11: "Draenei"}

CLASSES = {1: "Warrior", 2: "Paladin", 3: "Hunter", 4: "Rogue", 5: "Priest", 6: "Death Knight",
           7: "Shaman", 8: "Mage", 9: "Warlock", 11: "Druid"}

CAST_MIN_LEVEL = 80  # members at or above this level are the cast

TANK_CLASSES = frozenset({"Warrior", "Paladin", "Death Knight", "Druid"})
HEALER_CLASSES = frozenset({"Priest", "Paladin", "Shaman", "Druid"})

_HORDE = frozenset({2, 5, 6, 8, 10})
_ALLIANCE = frozenset({1, 3, 4, 7, 11})


def faction_of(race: int) -> str:
    return "horde" if race in _HORDE else "alliance"


def faction_known(race: int) -> str | None:
    """A playable race's faction, "horde" or "alliance"; None for any other race (0: his
    character is not on the roster)."""
    return "horde" if race in _HORDE else "alliance" if race in _ALLIANCE else None


def class_roles(cls: int | str) -> frozenset[str]:
    """The combat roles a class (by id or by name) can fill; every class can deal damage."""
    name = CLASSES.get(cls, "") if isinstance(cls, int) else cls
    return frozenset({"damage"} | ({"tank"} if name in TANK_CLASSES else set())
                     | ({"healer"} if name in HEALER_CLASSES else set()))


# The bridge sends boss_name "" and a boss_id that is the instance script's boss index
# (SetBossState), which repeats across raids, so a boss is named by (map, boss_id).
# Indexes are the BOSS_/DATA_ enums in the core's instance scripts; indexes that are not
# a fight (ICC gauntlets, Halion's intro stages) are left out on purpose and listed in
# NON_FIGHT_STEPS. Vault of Archavon never calls SetBossState (it uses SetData): mod-leeroy
# reports its kills from the encounter table instead (instance_encounters, boss_id the
# DungeonEncounter.dbc bit, which is the script's own order), never an engage or a wipe.
BOSS_NAMES: dict[tuple[int, int], str] = {
    # Icecrown Citadel
    **{(631, i): n for i, n in enumerate((
        "Lord Marrowgar", "Lady Deathwhisper", "the Gunship Battle", "Deathbringer Saurfang",
        "Festergut", "Rotface", "Professor Putricide", "the Blood Prince Council",
        "Blood-Queen Lana'thel", "Sister Svalna", "Valithria Dreamwalker", "Sindragosa",
        "the Lich King"))},
    # Trial of the Crusader
    **{(649, i): n for i, n in enumerate((
        "the Northrend Beasts", "Lord Jaraxxus", "the Faction Champions", "the Twin Val'kyr",
        "Anub'arak"))},
    # Ulduar
    **{(603, i): n for i, n in enumerate((
        "Flame Leviathan", "Ignis the Furnace Master", "Razorscale", "XT-002 Deconstructor",
        "the Assembly of Iron", "Kologarn", "Auriaya", "Hodir", "Thorim", "Freya", "Mimiron",
        "General Vezax", "Yogg-Saron", "Algalon the Observer"))},
    # Naxxramas
    **{(533, i): n for i, n in enumerate((
        "Patchwerk", "Grobbulus", "Gluth", "Noth the Plaguebringer", "Heigan the Unclean",
        "Loatheb", "Anub'Rekhan", "Grand Widow Faerlina", "Maexxna", "Thaddius",
        "Instructor Razuvious", "Gothik the Harvester", "the Four Horsemen", "Sapphiron",
        "Kel'Thuzad"))},
    # Obsidian Sanctum
    **{(615, i): n for i, n in enumerate(("Sartharion", "Tenebron", "Vesperon", "Shadron"))},
    # Eye of Eternity
    (616, 0): "Malygos",
    # Vault of Archavon
    **{(624, i): n for i, n in enumerate((
        "Archavon the Stone Watcher", "Emalon the Storm Watcher", "Koralon the Flame Watcher",
        "Toravon the Ice Watcher"))},
    # Ruby Sanctum (3-5 are Halion's intro stages)
    (724, 0): "Baltharus the Warborn", (724, 1): "General Zarithrian",
    (724, 2): "Saviana Ragefire", (724, 6): "Halion",
    # Onyxia's Lair
    (249, 0): "Onyxia",
}

# The instance each raid map is (the library's chunks name it so), to tell apart two bosses of
# one name: Anub'arak in Trial of the Crusader, not in Azjol-Nerub.
RAID_INSTANCES = {631: "Icecrown Citadel", 649: "Trial of the Crusader", 603: "Ulduar",
                  533: "Naxxramas", 615: "Obsidian Sanctum", 616: "Eye of Eternity",
                  624: "Vault of Archavon", 724: "Ruby Sanctum", 249: "Onyxia's Lair"}
# Each raid instance's zone (AreaTable), its map: a Zone event names only the zone.
RAID_ZONES = {4812: 631, 4722: 649, 4273: 603, 3456: 533, 4493: 615, 4500: 616, 4603: 624,
              4987: 724, 2159: 249}

# Encounters of several bosses whose tactics, if any, are on the members' own pages: the
# library has no page for the encounter (the Twin Val'kyr have only lore and loot pages).
ENCOUNTER_MEMBERS: dict[str, tuple[str, ...]] = {
    "the Northrend Beasts": ("Gormok the Impaler", "Acidmaw and Dreadscale", "Icehowl"),
    "the Twin Val'kyr": ("Fjola Lightbane", "Eydis Darkbane"),
}


def boss_name(map_id: int, boss_id: int, given: str = "") -> str:
    """A non-empty name from the bridge wins, then the raids' table, then the dungeons', then a
    generic phrase."""
    given = (given or "").strip()
    return (given or BOSS_NAMES.get((map_id, boss_id)) or DUNGEON_BOSS_NAMES.get((map_id, boss_id))
            or "the boss")


RAID_MAPS = frozenset(m for m, _ in BOSS_NAMES)

# The open world: the four continents and Ebon Hold. Every other map is an instance (a dungeon or
# a raid of any expansion, the Wrath ones boss tables leave out among them), or a battleground,
# whose zone id is the same in every copy of it.
OPEN_WORLD = frozenset({0, 1, 530, 571, 609})

# Wrath's 5-man dungeons, named as prose ("in the Nexus").
WRATH_DUNGEONS = {574: "Utgarde Keep", 576: "the Nexus", 595: "the Culling of Stratholme",
                  599: "the Halls of Stone", 600: "Drak'Tharon Keep", 601: "Azjol-Nerub",
                  602: "the Halls of Lightning", 604: "Gundrak", 608: "the Violet Hold",
                  619: "Ahn'kahet: The Old Kingdom", 632: "the Forge of Souls",
                  650: "the Trial of the Champion", 668: "the Halls of Reflection"}


class PortedDungeon(NamedTuple):
    """A 5-man this server added (mod-leeroy Dungeons/), all the mind has to know of it."""
    name: str                   # as prose: "the Stonecore"
    bosses: tuple[str, ...]     # by the instance script's SetBossState index
    continent: str              # where its entrance here stands
    nicknames: tuple[str, ...]  # what people type for it, lower case; none that is also a word


# The only place a ported dungeon is written down: the names below, talk/names.py's instance words
# and shorthand, perception/coverage.py's continents and library/wikitext.py's later-era names all
# read it. A row goes live with its dungeon's native release or after it, never before.
# Ozumat (643, 3) is set DONE by his encounter's end, with nobody killing him, and so is Lorewalker
# Stonestep (960, 1) by his story's. Corla goes without "Herald of Twilight", so a card's
# comma-separated list of kills stays countable.
PORTED_DUNGEONS = {
    643: PortedDungeon(
        "Throne of the Tides",
        ("Lady Naz'jar", "Commander Ulthok", "Mindbender Ghur'sha", "Ozumat"),
        "Northrend", ("tott",)),       # its portal in Dalaran, as the next ones'
    645: PortedDungeon(
        "Blackrock Caverns",
        ("Rom'ogg Bonecrusher", "Corla", "Karsh Steelbender", "Beauty", "Ascendant Lord Obsidius"),
        "Eastern Kingdoms", ("brc",)),  # its own entrance, in Blackrock Mountain
    725: PortedDungeon(
        "the Stonecore", ("Corborus", "Slabhide", "Ozruk", "High Priestess Azil"),
        "Northrend", ()),
    657: PortedDungeon(
        "the Vortex Pinnacle", ("Grand Vizier Ertan", "Altairus", "Asaad"),
        "Northrend", ("vp",)),
    960: PortedDungeon(
        "the Temple of the Jade Serpent",
        ("Wise Mari", "Lorewalker Stonestep", "Liu Flameheart", "the Sha of Doubt"),
        "Northrend", ("tjs", "jade serpent temple")),
}

# The 5-man dungeons, named as prose ("in the Nexus"): Wrath's, and the ones this server added
# (mod-leeroy Dungeons/): Cataclysm's Throne of the Tides, Blackrock Caverns, the Stonecore and the
# Vortex Pinnacle, and Pandaria's Temple of the Jade Serpent.
DUNGEONS = {574: "Utgarde Keep", 576: "the Nexus", 595: "the Culling of Stratholme",
            599: "the Halls of Stone", 600: "Drak'Tharon Keep", 601: "Azjol-Nerub",
            602: "the Halls of Lightning", 604: "Gundrak", 608: "the Violet Hold",
            619: "Ahn'kahet: The Old Kingdom", 632: "the Forge of Souls",
            650: "the Trial of the Champion", 668: "the Halls of Reflection",
            643: "Throne of the Tides", 645: "Blackrock Caverns", 725: "the Stonecore",
            657: "the Vortex Pinnacle", 960: "the Temple of the Jade Serpent"}

# Their fights by (map, boss_id), the instance script's SetBossState index, as for raids.
# Only fights are listed. Left out on purpose: the Nexus's sphere locks (576, 5-7) and its
# commander (576, 4: two NPCs by team under one index); the Tribunal of Ages event, Brann's
# escort and Sjonnir's door (599, 2/4/5); Novos's crystal door (600, 2); the Violet Hold's two
# prison-slot markers (608, 0/1); the Lich King escape (668, 2). Utgarde Pinnacle, the Oculus
# and the Pit of Saron set no boss count, so none of their bosses can arrive. Some listed
# fights cannot arrive either (they only use SetData, or never pass IN_PROGRESS to DONE:
# 574, 1-2; 599, 0-1; 619, 4; 650, 0) and are kept for completeness. Ozumat (643, 3) is set DONE
# by his encounter's end, with nobody killing him, and so is Lorewalker Stonestep (960, 1) by his
# story's. Corla goes without "Herald of Twilight", so a card's comma-separated list of kills stays
# countable.
DUNGEON_BOSS_NAMES: dict[tuple[int, int], str] = {
    **{(574, i): n for i, n in enumerate((
        "Prince Keleseth", "Skarvald and Dalronn", "Ingvar the Plunderer"))},
    **{(576, i): n for i, n in enumerate((
        "Grand Magus Telestra", "Anomalus", "Ormorok the Tree-Shaper", "Keristrasza"))},
    **{(595, i): n for i, n in enumerate((
        "Meathook", "Salramm the Fleshcrafter", "Chrono-Lord Epoch", "Mal'Ganis",
        "the Infinite Corruptor"))},
    (599, 0): "Krystallus", (599, 1): "the Maiden of Grief", (599, 3): "Sjonnir the Ironshaper",
    (600, 0): "Trollgore", (600, 1): "Novos the Summoner", (600, 3): "King Dred",
    (600, 4): "the Prophet Tharon'ja",
    **{(601, i): n for i, n in enumerate(("Krik'thir the Gatewatcher", "Hadronox", "Anub'arak"))},
    **{(602, i): n for i, n in enumerate(("General Bjarngrim", "Ionar", "Loken", "Volkhan"))},
    **{(604, i): n for i, n in enumerate((
        "Slad'ran", "Moorabi", "the Drakkari Colossus", "Gal'darah", "Eck the Ferocious"))},
    **{(608, i): n for i, n in enumerate((
        "Cyanigosa", "Moragg", "Erekem", "Ichoron", "Lavanthor", "Xevozz",
        "Zuramat the Obliterator"), start=2)},
    **{(619, i): n for i, n in enumerate((
        "Elder Nadox", "Prince Taldaram", "Jedoga Shadowseeker", "Herald Volazj", "Amanitar"))},
    (632, 0): "Bronjahm", (632, 1): "the Devourer of Souls",
    **{(650, i): n for i, n in enumerate((
        "the Grand Champions", "the Argent Champion", "the Black Knight"))},
    (668, 0): "Falric", (668, 1): "Marwyn",
    **{(643, i): n for i, n in enumerate((
        "Lady Naz'jar", "Commander Ulthok", "Mindbender Ghur'sha", "Ozumat"))},
    **{(645, i): n for i, n in enumerate((
        "Rom'ogg Bonecrusher", "Corla", "Karsh Steelbender", "Beauty", "Ascendant Lord Obsidius"))},
    **{(725, i): n for i, n in enumerate((
        "Corborus", "Slabhide", "Ozruk", "High Priestess Azil"))},
    **{(657, i): n for i, n in enumerate(("Grand Vizier Ertan", "Altairus", "Asaad"))},
    **{(960, i): n for i, n in enumerate((
        "Wise Mari", "Lorewalker Stonestep", "Liu Flameheart", "the Sha of Doubt"))},
}

# The continents, and every map named: a card's or an episode's place, perception's yardstick
CONTINENTS = {0: "Eastern Kingdoms", 1: "Kalimdor", 530: "Outland", 571: "Northrend"}
MAP_NAMES = {**CONTINENTS, **RAID_INSTANCES, **DUNGEONS}

# A death row and the Realm's pvp_kill of the same victim this close together (mind seconds) are
# one death: the kill is its cause (the awareness card's death line, the episodes' her deaths).
PVP_DEATH_S = 2.0

# The zones whose AreaTable entry has AREA_FLAG_CAPITAL (0x100), the core's in-city rule, in this
# server's DBC: Undercity, Stormwind, Ironforge, Orgrimmar, Thunder Bluff, Darnassus, Silvermoon,
# the Exodar, Shattrath, Dalaran and Awan (5001, mod-bg-slaveryvalley's map 801).
CITY_ZONES = frozenset({1497, 1519, 1537, 1637, 1638, 1657, 3487, 3557, 3703, 4395, 5001})

# SetBossState steps that are not a fight: the Sindragosa gauntlet, the blood-prince trash and
# Halion's intro stages. They must never become kill or wipe memories.
NON_FIGHT_STEPS = frozenset({(631, 13), (631, 14), (724, 3), (724, 4), (724, 5)})


def is_raid_fight(map_id: int, boss_id: int) -> bool:
    return map_id in RAID_MAPS and (map_id, boss_id) not in NON_FIGHT_STEPS


def raid_fights(map_id: int) -> int:
    """How many fights a raid map has (BOSS_NAMES less NON_FIGHT_STEPS): the most kills one run
    of it can count (Ruby Sanctum 4, never the 7 its instance script's steps add up to)."""
    return sum(1 for m, b in BOSS_NAMES if m == map_id and (m, b) not in NON_FIGHT_STEPS)


# The battlegrounds and arenas by BattlegroundTypeId (bg_end's bg_type): a member's evening names
# the one she played, never a zone it is not in (talk/reactions.py, 2026-11-15). Random (32) and
# the custom Slavery Valley (31) are a battleground with no name here.
BATTLEGROUNDS = {1: "Alterac Valley", 2: "Warsong Gulch", 3: "Arathi Basin",
                 7: "Eye of the Storm", 9: "Strand of the Ancients", 30: "Isle of Conquest"}
ARENAS = frozenset({4, 5, 6, 8, 10, 11})


def bg_played(bg_type: int) -> str:
    """What she played, as her evening says it: the battleground by name, an arena match, else
    a battleground."""
    if bg_type in BATTLEGROUNDS:
        return f"a game of {BATTLEGROUNDS[bg_type]}"
    return "an arena match" if bg_type in ARENAS else "a battleground"
