"""The perception-diff harness on invented rows (tests/perception/conftest.py): what he saw around
a reply prompt, and whether the prompt carried it."""
import json
from pathlib import Path

from perception.conftest import HUMAN, T0, Rows, prompt
from leeroy_mind import perception
from leeroy_mind.__main__ import main
from leeroy_mind.perception.coverage import (combat_unknown, covered, location_contradiction,
                                             stale_anchor, zone_maps)
from leeroy_mind.perception.observed import (CATEGORIES, GUARD_S, Observed, observed,
                                             prompt_turns)
from leeroy_mind.perception.report import render, report

ALL = dict(start=0, end=9e9)


def turn_of(db, turn_id):
    return next(t for t in prompt_turns(db, **ALL, human=HUMAN) if t.id == turn_id)


def found(db, turn_id, **kw):
    return {o.category: o for o in observed(db, turn_of(db, turn_id), human=HUMAN, **kw)}


def test_case_a_battleground_reply_has_no_bg_coverage(db):
    assert report(db, human=HUMAN, **ALL)["categories"]["bg_result"] == {
        "eligible": 1, "covered": 0, "rate": 0.0}


def test_bg_covered_when_the_prompt_names_the_result(db, night):
    obs_bg = found(db, night.ids["bg"])["bg_result"]
    assert obs_bg.values == ("Arathi Basin",)
    assert covered(obs_bg, "Last match: Arathi Basin, you won 1600-0 with Testy.")
    assert covered(obs_bg, "Arathi Basin just ended 1600 - 1250")
    assert not covered(obs_bg, "Arathi Basin was fun")
    assert not covered(obs_bg, "we won the roll in Ulduar")
    assert covered(obs_bg, "What just happened:\n- Arathi Basin ended\n- your side won")
    # the name in the calendar and a result word elsewhere is not the match's result
    assert not covered(obs_bg, "Upcoming calendar:\n- Event in 2 days: Arathi Basin premade\n\n"
                               "Your claims:\n- you lost the bet")
    assert not covered(obs_bg, "Arathi Basin premade on 2026-12-05")


def test_an_arena_or_unnamed_match_is_not_a_bg_result(store):
    r = Rows(store)
    r.event(T0, "bg_end", {"bg_type": 8, "winner": "horde", "members": [HUMAN, 101]})
    t = r.turn(T0 + 5, 101, prompt())
    assert "bg_result" not in found(store.conn, t)


def test_a_later_scoreboard_lists_its_players_by_row(store):
    r = Rows(store)
    r.event(T0, "bg_score", {"bg_type": 2, "rows": [{"guid": HUMAN}, {"guid": 103}]})
    assert found(store.conn, r.turn(T0 + 5, 103, prompt()))["bg_result"].values == ("Warsong Gulch",)
    assert "bg_result" not in found(store.conn, r.turn(T0 + 6, 104, prompt()))


def test_a_match_that_ends_after_the_prompt_was_composed_is_not_eligible(store):
    r = Rows(store)
    r.event(T0 + 5, "bg_end", {"bg_type": 3, "winner": "alliance", "members": [HUMAN, 101]})
    late = r.turn(T0 + 20, 101, prompt(), composing=20.0)  # composed at T0, the match ended at +5
    assert "bg_result" not in found(store.conn, late)
    after = r.turn(T0 + 30, 101, prompt(), composing=10.0)  # composed at +20, after it ended
    assert found(store.conn, after)["bg_result"].values == ("Arathi Basin",)


def test_a_fight_after_composing_does_not_replace_the_one_the_prompt_saw(store):
    r = Rows(store)
    fight = {"map": 533, "instance_id": 7, "boss_name": "", "members": [HUMAN, 101]}
    r.event(T0 - 64, "boss", {**fight, "boss_id": 4, "state": "engaged"})
    r.event(T0 - 60, "boss", {**fight, "boss_id": 4, "state": "killed"})
    r.event(T0 + 2, "boss", {**fight, "boss_id": 5, "state": "engaged"})
    r.event(T0 + 10, "boss", {**fight, "boss_id": 5, "state": "killed"})
    obs = found(store.conn, r.turn(T0 + 25, 101, prompt(), composing=25.0))  # composed at T0
    assert obs["boss_name_block"].values == ("Heigan the Unclean",)
    assert float(obs["kill_time"].values[0]) == 4.0


def test_an_older_row_ends_its_window_the_guard_before_its_line(store):
    """A row from before the composition time was kept: only what happened GUARD_S (a game answer
    to him's deadline: model queue, generation and first-line typing) before its line counts."""
    r = Rows(store)
    r.event(T0 - 12, "bg_end", {"bg_type": 3, "winner": "alliance", "members": [HUMAN, 101]})
    old = r.turn(T0, 101, prompt(), composing=None)
    assert turn_of(store.conn, old).composed is None
    assert "bg_result" not in found(store.conn, old)  # may have ended after its prompt
    r.event(T0 + 1000, "bg_end", {"bg_type": 2, "winner": "horde", "members": [HUMAN, 102]})
    old = r.turn(T0 + 1000 + GUARD_S + 10, 102, prompt(), composing=None)
    assert found(store.conn, old)["bg_result"].values == ("Warsong Gulch",)
    stale = r.turn(T0 + 1000 + GUARD_S + 400, 102, prompt(), composing=None)
    assert "bg_result" not in found(store.conn, stale)  # 5 min before its latest composing


def test_an_older_row_counts_what_ended_before_the_line_it_answers(store):
    """A reply is composed after the line of his it answers: on a row with no composition time,
    whatever happened before that line counts, even inside the guard."""
    r = Rows(store)
    r.event(T0 - 50, "bg_end", {"bg_type": 3, "winner": "alliance", "members": [HUMAN, 101]})
    his = r.chat(T0 - 30, "raid", HUMAN, "invented line", origin="human")
    old = r.turn(T0, 101, prompt(), composing=None, answers=his)
    assert turn_of(store.conn, old).answered == T0 - 30
    assert found(store.conn, old)["bg_result"].values == ("Arathi Basin",)
    # his line further back than the guard: the guard is the later bound
    r.event(T0 + 900, "bg_end", {"bg_type": 2, "winner": "horde", "members": [HUMAN, 102]})
    his = r.chat(T0 + 880, "raid", HUMAN, "invented line", origin="human")
    assert found(store.conn, r.turn(T0 + 1000, 102, prompt(), composing=None, answers=his)
                 )["bg_result"].values == ("Warsong Gulch",)


def test_an_older_row_still_drops_what_came_after_the_line_it_answers(store):
    r = Rows(store)
    his = r.chat(T0 - 30, "raid", HUMAN, "invented line", origin="human")
    r.event(T0 - 20, "bg_end", {"bg_type": 3, "winner": "alliance", "members": [HUMAN, 101]})
    old = r.turn(T0, 101, prompt(), composing=None, answers=his)
    assert "bg_result" not in found(store.conn, old)


def test_an_older_row_with_no_line_found_keeps_the_guard(store):
    r = Rows(store)
    r.event(T0 - 50, "bg_end", {"bg_type": 3, "winner": "alliance", "members": [HUMAN, 101]})
    member = r.chat(T0 - 30, "raid", 103, "invented line")  # a member's line, never his
    for at, answers in ((T0, None), (T0 + 1, member)):
        old = r.turn(at, 101, prompt(), composing=None, answers=answers)
        assert turn_of(store.conn, old).answered is None
        assert "bg_result" not in found(store.conn, old)


def test_a_later_utterance_with_other_words_never_names_the_line_answered(store):
    """No utterance is tied to a capture row by id: the row's own is found by its words and the
    second it was recorded in; failing that, one said by then, never a later reply's."""
    r = Rows(store)
    earlier = r.chat(T0 - 60, "raid", HUMAN, "invented line", origin="human")
    later = r.chat(T0 - 10, "raid", HUMAN, "invented line", origin="human")
    r.utterance(T0 - 40, 101, "raid", "other words", earlier)
    r.utterance(T0 + 8, 101, "raid", "other words again", later)  # nearer, but after the line
    old = r.turn(T0, 101, prompt(), composing=None)
    assert turn_of(store.conn, old).answered == T0 - 60
    r.utterance(T0 + 1003, 102, "raid", "other words", later)  # the only one, 3 s after: allowed
    assert turn_of(store.conn, r.turn(T0 + 1000, 102, prompt(), composing=None)).answered == T0 - 10
    r.utterance(T0 + 2008, 103, "raid", "other words", later)  # the only one, 8 s after: never
    assert turn_of(store.conn, r.turn(T0 + 2000, 103, prompt(), composing=None)).answered is None
    own = r.turn(T0 + 3000, 104, prompt(), composing=None, answers=earlier)  # its own words
    r.utterance(T0 + 3000, 104, "raid", "other words", later)
    assert turn_of(store.conn, own).answered == T0 - 60


def test_a_line_on_another_channel_or_not_his_keeps_the_guard(store):
    r = Rows(store)
    guild = r.chat(T0 - 30, "guild", HUMAN, "invented line", origin="human")
    stranger = r.chat(T0 - 30, "raid", 999, "invented line", origin="human")
    for at, trigger in ((T0, guild), (T0 + 500, stranger)):
        old = r.turn(at, 101, prompt(), composing=None, answers=trigger)
        assert turn_of(store.conn, old).answered is None
    assert prompt_turns(store.conn, **ALL)[0].answered is None  # no human given: never resolved


def test_a_composed_row_ignores_the_line_it_answers(store):
    r = Rows(store)
    r.event(T0 - 20, "bg_end", {"bg_type": 3, "winner": "alliance", "members": [HUMAN, 101]})
    his = r.chat(T0 - 10, "raid", HUMAN, "invented line", origin="human")
    t = r.turn(T0, 101, prompt(), composing=25.0, answers=his)  # its stamp wins over the line
    assert "bg_result" not in found(store.conn, t)


def test_kill_time_matches_the_real_duration_only(db, night):
    obs = found(db, night.ids["boss"])
    obs_4s = obs["kill_time"]
    assert float(obs_4s.values[0]) == 4.0  # the server's ms, not the mind's receipt (6 s)
    assert covered(obs_4s, "killed in 4 s") and not covered(obs_4s, "40 s")
    assert covered(obs_4s, "down in 5 seconds") and covered(obs_4s, "a 0:04 kill")
    assert not covered(obs_4s, "took 7 sec") and not covered(obs_4s, "killed it fast")


def test_meter_rank_from_his_dot_leader_rows(db, night):
    obs_rank2 = found(db, night.ids["meter"])["meter_rank"]
    assert obs_rank2.values == ("2",)  # from his paste; tg_member had Arkon first
    assert covered(obs_rank2, "you were 2nd at 3.0%")
    assert covered(obs_rank2, "You: #2 on damage") and covered(obs_rank2, "you came second")
    assert not covered(obs_rank2, "Arkon was 2nd") and not covered(obs_rank2, "you were 12th")
    assert not covered(obs_rank2, "you " + "x" * 70 + " 2nd")


def test_a_meter_rank_needs_his_paste(store):
    r = Rows(store)
    r.pull("p9", T0, T0 + 30, {101: 500, 102: 100})
    r.chat(T0 + 31, "guild", HUMAN, "1. Arkon .......... 5.13M (327.4k, 91.8%)", origin="human")
    assert "meter_rank" not in found(store.conn, r.turn(T0 + 40, 101, prompt()))


def test_his_death_needs_vantage(db, night):
    stranger_turn = turn_of(db, night.ids["stranger"])
    assert "his_death" not in {o.category for o in observed(db, stranger_turn, human=HUMAN)}
    group, zone = found(db, night.ids["group"]), found(db, night.ids["zone"])
    assert group["his_death"].values == ("Testmage",)  # his name from mind.db
    assert "his_death" in zone
    names = found(db, night.ids["zone"], names=("Testy", "Testmage"))["his_death"]
    assert covered(names, "Testy died to a cleave") and covered(names, "death of Testmage, again")
    assert not covered(names, "Testy is fine") and not covered(names, "Arkon died")


def test_boss_name_counts_only_in_the_perception_block(db, night):
    obs_boss = found(db, night.ids["boss"])["boss_name_block"]
    assert obs_boss.values == ("Heigan the Unclean",)
    assert not covered(obs_boss, "You remember: Heigan ...\n\nRecent events:\n- Boss kill: a boss")
    assert covered(obs_boss, "What just happened (you saw it):\n- Heigan the Unclean died ...")
    assert covered(obs_boss, "Recent events:\n- Died 2 min ago\n- Boss kill: Heigan the Unclean")


def test_an_achievement_needs_a_guild_gz_after_it(db, night):
    obs = found(db, night.ids["gz"])["achievement"]
    assert obs.values == ("Explore Testland",)
    assert covered(obs, "Dunna got Explore Testland.") and not covered(obs, "gz Dunna")
    assert "achievement" not in found(db, night.ids["no_gz"])


def test_location_contradiction():
    maps = {"Orgrimmar": "Kalimdor"}
    assert location_contradiction("Location: Orgrimmar, Northrend", maps)
    assert not location_contradiction("Location: Orgrimmar, Kalimdor", maps)
    assert not location_contradiction("Location: Orgrimmar", maps)
    # an instance's zone with the continent it lies on is stale, not a contradiction
    maps = {"Icecrown Citadel": "Icecrown Citadel"}
    assert not location_contradiction("- Location: Icecrown Citadel, Northrend", maps)
    assert location_contradiction("- Location: Icecrown Citadel, Eastern Kingdoms", maps)
    assert location_contradiction("- Location: Icecrown Citadel, Ulduar", maps)
    assert not location_contradiction("- Location: Icecrown Citadel, unknown map", maps)
    assert not location_contradiction("- Location: Somewhere, Northrend", maps)


def test_the_jade_serpent_temple_lies_where_its_portal_is():
    """The Temple of the Jade Serpent is entered by its portal in Dalaran (the portal room's
    seventh niche): Northrend is a stale continent for it, Kalimdor a contradiction."""
    maps = {"Temple of the Jade Serpent": "the Temple of the Jade Serpent"}
    assert not location_contradiction("Location: Temple of the Jade Serpent, Northrend", maps)
    assert location_contradiction("Location: Temple of the Jade Serpent, Kalimdor", maps)


def test_the_ported_dungeons_lie_where_their_entrances_are():
    """Throne of the Tides is entered by its portal in Dalaran, Blackrock Caverns in Blackrock
    Mountain: a stale continent is Northrend for one and the Eastern Kingdoms for the other."""
    maps = {"Throne of the Tides": "Throne of the Tides", "Blackrock Caverns": "Blackrock Caverns"}
    assert not location_contradiction("Location: Throne of the Tides, Northrend", maps)
    assert not location_contradiction("Location: Blackrock Caverns, Eastern Kingdoms", maps)
    assert location_contradiction("Location: Blackrock Caverns, Northrend", maps)


def test_the_stonecore_lies_where_its_portal_is():
    """The Stonecore's own entrance is in Deepholm, which this game lacks: it is entered by its
    portal in Dalaran, so a stale continent is Northrend."""
    maps = {"the Stonecore": "the Stonecore"}
    assert not location_contradiction("Location: the Stonecore, Northrend", maps)
    assert location_contradiction("Location: the Stonecore, Eastern Kingdoms", maps)


def test_the_vortex_pinnacle_lies_where_its_portal_is():
    """The Vortex Pinnacle's own entrance is in Uldum, which this game lacks: it is entered by its
    portal in Dalaran (the portal room's niche 3), so a stale continent is Northrend."""
    maps = {"the Vortex Pinnacle": "the Vortex Pinnacle"}
    assert location_contradiction("Location: the Vortex Pinnacle, Eastern Kingdoms", maps)


def test_the_vortex_pinnacle_in_northrend_is_no_contradiction():
    maps = {"the Vortex Pinnacle": "the Vortex Pinnacle"}
    assert not location_contradiction("Location: the Vortex Pinnacle, Northrend", maps)


def test_zone_maps_take_the_bridges_pairs_over_the_minds_stale_map(db):
    maps = zone_maps(db)
    assert maps["Orgrimmar"] == "Kalimdor"  # one game line against three stale mind lines
    assert maps["Dalaran"] == "Northrend" and maps["Naxxramas"] == "Naxxramas"


def test_stale_anchor():
    ts = T0
    prompt_with_card_head = prompt(grounding=("Ulduar 25-player: 4 kills, 1 wipe",))
    obs_bg_12s = Observed("bg_result", ("Arathi Basin",), ts - 12)
    assert stale_anchor(prompt_with_card_head, [obs_bg_12s], raid_end=ts - 2100, ts=ts)
    assert not stale_anchor(prompt(), [obs_bg_12s], raid_end=ts - 2100, ts=ts)
    assert not stale_anchor(prompt_with_card_head, [obs_bg_12s], raid_end=None, ts=ts)
    assert not stale_anchor(prompt_with_card_head, [], raid_end=ts - 2100, ts=ts)
    assert not stale_anchor(prompt_with_card_head, [Observed("bg_result", ("x",), ts - 3000)],
                            raid_end=ts - 2100, ts=ts)


def test_combat_unknown():
    assert combat_unknown(prompt()) and not combat_unknown(prompt(combat="in combat"))
    assert not combat_unknown(prompt(card=False))


def test_the_prompt_is_the_composed_user_message(store):
    r = Rows(store)
    t = r.turn(T0, 101, "the composed prompt", retry=True)
    assert turn_of(store.conn, t).prompt == "the composed prompt"
    r.turn(T0 + 1, 101, "a Discord turn", channel="discord:general")
    r.turn(T0 + 2, 101, "his whisper", channel="whisper")
    r.turn(T0 + 3, 101, "an opener", kind="open")
    assert [x.prompt for x in prompt_turns(store.conn, **ALL)] == ["the composed prompt", "his whisper"]


def test_report_counts_replies_and_every_game_prompts_card(db, night):
    data = report(db, human=HUMAN, **ALL)
    assert data["turns"] == 8 and data["prompts"] == 9 and data["cards"] == 9
    assert data["composed"] == 8  # every reply's composition time is known
    cats = data["categories"]
    assert set(cats) == set(CATEGORIES)
    assert cats["boss_name_block"] == {"eligible": 2, "covered": 0, "rate": 0.0}
    assert cats["kill_time"]["eligible"] == 2
    assert cats["meter_rank"] == {"eligible": 2, "covered": 1, "rate": 0.5}
    assert cats["his_death"] == {"eligible": 2, "covered": 1, "rate": 0.5}
    assert cats["achievement"] == {"eligible": 1, "covered": 1, "rate": 1.0}
    assert data["stale_anchor"] == {"n": 1, "of": 8, "rate": 0.125}
    # card hygiene counts every game prompt with a card, the member's opener too
    assert data["location_contradiction"] == {"n": 1, "of": 9, "rate": 1 / 9}
    assert data["combat_unknown"] == {"n": 9, "of": 9, "rate": 1.0}
    assert set(data["tokens"]) == {"raid", "party", "guild"}
    assert data["tokens"]["guild"]["n"] == 3 and data["tokens"]["raid"]["median"] > 0
    assert 0 < data["tokens"]["raid"]["awareness"] < data["tokens"]["raid"]["median"]
    text = render(data)
    assert "BG result" in text and "1 of 9" in text
    assert "Testy" not in text and "Ulduar" not in text  # counts only, never prompt text


def test_an_empty_window_reads_no_rate(db):
    data = report(db, human=HUMAN, start=0, end=1)
    assert data["turns"] == 0 and data["categories"]["bg_result"]["rate"] is None
    assert data["combat_unknown"] == {"n": 0, "of": 0, "rate": None}
    assert "no reply prompts" in render(data)


def data_dir(conn) -> Path:
    return Path(conn.execute("PRAGMA database_list").fetchone()[2]).parent


def test_cli_prints_counts_and_one_turn_never_text(db, night, capsys):
    root = str(data_dir(db))
    assert main(["turing", "perception", "--days", "90", "--json", "--data-dir", root]) == 0
    out = capsys.readouterr().out
    assert "Testmage" not in out and "Heigan" not in out
    assert json.loads(out)["categories"]["bg_result"]["eligible"] == 0  # the evening is in 2027
    assert main(["turing", "perception", "--turn", str(night.ids["group"]), "--data-dir", root]) == 0
    out = capsys.readouterr().out
    assert "his_death: eligible 1, covered 1" in out and "Testmage" not in out
    assert "composed: 1" in out
    assert main(["turing", "perception", "--turn", "999999", "--data-dir", root]) == 1


def test_perception_never_imports_the_episode_code():
    src = "".join(p.read_text() for p in Path(perception.__file__).parent.glob("*.py"))
    assert "talk.episodes" not in src and "talk.battleground" not in src
