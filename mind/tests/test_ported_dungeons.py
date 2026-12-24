"""The 5-mans this server added (wow.PORTED_DUNGEONS): one row each, which every list that knows a
dungeon reads, so a new one is named everywhere or fails here."""
import pytest

from leeroy_mind.library.wikitext import is_later_era, names_later
from leeroy_mind.perception.coverage import INSTANCE_CONTINENT
from leeroy_mind.talk.names import expand, names_in
from leeroy_mind.wow import (CONTINENTS, DUNGEON_BOSS_NAMES, DUNGEONS, MAP_NAMES, PORTED_DUNGEONS,
                             RAID_INSTANCES, WRATH_DUNGEONS, boss_name)

ROWS = pytest.mark.parametrize("map_id", sorted(PORTED_DUNGEONS))


def plain(name: str) -> str:
    return name.removeprefix("the ")


def test_every_dungeon_is_wraths_or_has_a_row():
    assert set(DUNGEONS) == set(WRATH_DUNGEONS) | set(PORTED_DUNGEONS)
    assert not set(WRATH_DUNGEONS) & set(PORTED_DUNGEONS)
    assert set(PORTED_DUNGEONS) == {643, 645, 657, 725, 960}


@ROWS
def test_a_row_names_its_map_and_its_bosses_in_the_instances_order(map_id):
    row = PORTED_DUNGEONS[map_id]
    assert DUNGEONS[map_id] == MAP_NAMES[map_id] == row.name
    assert [boss_name(map_id, i) for i in range(len(row.bosses))] == list(row.bosses)
    assert sum(m == map_id for m, _ in DUNGEON_BOSS_NAMES) == len(row.bosses) > 0


@pytest.mark.parametrize("name", sorted(DUNGEONS.values()))
def test_the_chat_reads_every_dungeons_name(name):
    assert names_in(f"we cleared {name} last night"), name


@ROWS
def test_the_chat_reads_a_rows_nicknames(map_id):
    row = PORTED_DUNGEONS[map_id]
    assert row.nicknames or map_id == 725  # "stonecore" is what people type
    for nickname in row.nicknames:
        assert names_in(expand(f"{nickname} tonight?")) == (plain(row.name).casefold(),)
        assert names_in(expand(f"{nickname.upper()} tonight?")) == (plain(row.name).casefold(),)


def test_every_instance_has_the_continent_it_is_entered_from():
    assert set(INSTANCE_CONTINENT) == {*RAID_INSTANCES.values(), *DUNGEONS.values()}
    assert set(INSTANCE_CONTINENT.values()) <= set(CONTINENTS.values())
    for row in PORTED_DUNGEONS.values():
        assert INSTANCE_CONTINENT[row.name] == row.continent


@ROWS
def test_no_name_of_a_row_is_later_era_in_any_case(map_id):
    row = PORTED_DUNGEONS[map_id]
    for name in map(plain, (row.name, *row.bosses)):
        for typed in (name, name.casefold(), name.capitalize()):
            line = f"{typed} took forever"
            assert not names_later(line) and not is_later_era(line), line


@pytest.mark.parametrize("line", [
    "Lorewalker Cho told the story twice.", "The Lorewalkers keep the scrolls.",
    "The Jade Forest has the Temple of the Jade Serpent.",
    "Lorewalker Stonestep and Lorewalker Cho are friends.",
    "Throne of the Four Winds came after the Throne of the Tides.",
    "We cleared Mogu'shan Palace.", "Halls of Origination is next to the Vortex Pinnacle."])
def test_a_later_name_beside_a_rows_name_is_still_later_era(line):
    assert names_later(line) and is_later_era(line)
