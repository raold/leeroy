"""One reply per addon paste burst (variety track D2): synthetic lines, invented names."""
import logging

import pytest

from conftest import run
from engine_rig import RAID, engine_clock, make_rig
from leeroy_mind.protocol import Group
from leeroy_mind.talk.engine import CONTINUE_S, REPLY_FIRST_S
from leeroy_mind.talk.pastes import PASTE_BURST_S


@pytest.fixture
def clock():
    return engine_clock()


def rows_for(names):
    out = ["Recount - Damage Done for Overall Data"]
    for i, n in enumerate(names, 1):
        out.append(f"{i}. {n} {400000 - i * 1000} ({9000 - i * 10}.0, {20 - i}.0%)")
    return out


async def paste(r, lines, gap=0.25, channel="guild"):
    ids = []
    for text in lines:
        ids.append((await r.human(text, channel=channel)).id)
        await r.advance(gap, step=0.25)
    return ids


def trigger(r):
    return [(u["trigger_line"], u["why"]) for u in r.store.conn.execute(
        "SELECT trigger_line, why FROM utterance WHERE dropped IS NULL ORDER BY id")]


def test_a_paste_burst_gets_one_reply_from_a_named_member(store, clock, tmp_path):
    async def main():
        for seed in range(6):
            r = make_rig(store, clock, tmp_path, seed=seed)
            await paste(r, rows_for(["Arkon", "Belra", "Coros", "Zed", "Yan", "Xo", "Wim", "Vox",
                                     "Ula", "Tor", "Sef"]))
            await r.advance(60, step=2)
            says = r.sent.says()
            assert 1 <= len(says) <= 2, (seed, says)
            assert says[0].guid in (101, 102, 103), seed
            assert trigger(r)[-1][1] == "reply:paste"
            await r.engine.end_session()
    run(main())


def test_a_paste_naming_nobody_gets_one_reply_about_the_top_or_bottom_line(store, clock, tmp_path):
    async def main():
        for seed in range(6):
            r = make_rig(store, clock, tmp_path, seed=seed)
            ids = await paste(r, rows_for(["Foo", "Bar", "Baz", "Qux"]))
            await r.advance(60, step=2)
            assert 1 <= len(r.sent.says()) <= 2, seed
            line, why = trigger(r)[-1]
            assert why == "reply:paste" and line in (ids[1], ids[4]), (seed, line, ids)
            assert "pasted Recount damage for Overall Data" in r.prompts()[-1]
            await r.engine.end_session()
    run(main())


def test_a_second_burst_after_sixty_seconds_gets_its_own_reply(store, clock, tmp_path):
    async def main():
        r = make_rig(store, clock, tmp_path)
        first = await paste(r, rows_for(["Foo", "Bar"]))
        await r.advance(PASTE_BURST_S + 5, step=2)
        second = await paste(r, rows_for(["Foo", "Bar"]))
        await r.advance(60, step=2)
        lines = [line for line, _ in trigger(r)]
        assert any(x in first for x in lines) and any(x in second for x in lines)
        whys = [w for _, w in trigger(r)]
        assert set(whys) == {"reply:paste"} and 2 <= len(whys) <= 4
    run(main())


def test_his_ordinary_lines_between_pastes_are_answered_as_before(store, clock, tmp_path):
    async def main():
        r = make_rig(store, clock, tmp_path)
        await paste(r, rows_for(["Foo", "Bar"]))
        await r.human("arkon you up?")
        await r.advance(60, step=2)
        whys = [w for _, w in trigger(r)]
        assert 1 <= whys.count("reply:paste") <= 2 and "reply:named" in whys
    run(main())


FLASKS = ["RBS:: missing flask: Foo", "RBS:: missing flask: Bar"]


def test_a_buff_check_row_is_answered_by_the_member_it_names(store, clock, tmp_path):
    async def main():
        for seed in range(6):
            r = make_rig(store, clock, tmp_path, seed=seed)
            await paste(r, [" <Well Fed>: Dunna"])
            await r.advance(60, step=2)
            says = r.sent.says()
            assert 1 <= len(says) <= 2 and says[0].guid == 104, (seed, says)
            assert trigger(r)[-1][1] == "reply:paste"
            await r.engine.end_session()
    run(main())


def test_a_logout_during_the_settle_does_not_silence_the_next_paste(store, clock, tmp_path):
    async def main():
        r = make_rig(store, clock, tmp_path)
        await r.session()
        first = await paste(r, rows_for(["Foo", "Bar"]))
        await r.engine.end_session()
        await r.advance(10, step=2)
        await r.session()
        second = await paste(r, rows_for(["Foo", "Bar"]))
        await r.advance(60, step=2)
        assert all(line in second and line not in first for line, _ in trigger(r))
        whys = [w for _, w in trigger(r)]
        assert set(whys) == {"reply:paste"} and 1 <= len(whys) <= 2
    run(main())


def test_a_paste_nobody_can_answer_still_counts_as_talk(store, clock, tmp_path):
    async def main():
        r = make_rig(store, clock, tmp_path, online=())
        r.engine._last_talk_at = -1000.0
        await paste(r, rows_for(["Foo"]), gap=0.25)
        assert r.engine._last_talk_at > 0
        await r.advance(20, step=2)
        assert r.sent.says() == []
    run(main())


def test_a_meter_then_a_flask_check_get_one_reply_each(store, clock, tmp_path):
    async def main():
        r = make_rig(store, clock, tmp_path)
        meter = await paste(r, rows_for(["Foo", "Bar"]))
        await r.advance(20, step=2)
        check = await paste(r, FLASKS)
        await r.advance(20, step=2)
        await paste(r, ["3. Baz 1000 (10.0, 1.0%)"])
        await r.advance(30, step=2)
        lines = [line for line, _ in trigger(r)]
        assert any(x in meter for x in lines) and any(x in check for x in lines)
        whys = [w for _, w in trigger(r)]
        assert set(whys) == {"reply:paste"} and 2 <= len(whys) <= 4
    run(main())


def test_a_whisper_burst_is_answered_only_by_the_whispered_member(store, clock, tmp_path):
    async def main():
        for seed in range(5):
            r = make_rig(store, clock, tmp_path, seed=seed)
            await r.human(rows_for(["Arkon"])[0], channel="whisper", to_guid=104)
            for t in rows_for(["Arkon", "Belra", "Coros"])[1:]:
                await r.human(t, channel="whisper", to_guid=104)
            await r.advance(60, step=2)
            says = r.sent.says()
            assert len(says) == 1 and says[0].guid == 104, seed
            await r.engine.end_session()
    run(main())


DETAILS = ["Details!: Damage Done for Trash Cleanup [0:16 EF]",
           "1. Arkon ............... 5.13M (327.4k, 61.8%)", "2. Belra ........... 1.68M (108.2k, 20.3%)",
           "3. Coros ......... 702.1K (45.0k, 8.5%)", "4. Dunna ......... 401.9K (25.8k, 4.8%)",
           "5. Ebbo ........ 210.4K (13.5k, 2.5%)", "6. Foo ........ 101.2K (6.5k, 1.2%)",
           "7. Bar ....... 50.1K (3.2k, 0.6%)", "8. Baz ...... 20.4K (1.3k, 0.2%)",
           "9. Qux ..... 9.8K (628, 0.1%)"]


class Planned(list):
    """The metas of every turn planned, and in `turns` the turns themselves."""
    def __init__(self):
        super().__init__()
        self.turns = []


async def raid_rig(store, clock, tmp_path):
    """A raid with him in it, and every turn the engine plans recorded as it is queued."""
    r = make_rig(store, clock, tmp_path)
    await r.event(Group(ts=0, leader_guid=102, raid=True, members=RAID))
    planned, queue = Planned(), r.engine._queue

    def spy(items):
        planned.extend(meta for _, meta in items)
        planned.turns.extend(turn for turn, _ in items)
        return queue(items)
    r.engine._queue = spy
    return r, planned


def test_details_burst_plans_one_answer_not_one_per_row(store, clock, tmp_path):
    async def main():
        r, planned = await raid_rig(store, clock, tmp_path)
        await paste(r, DETAILS, gap=0.3, channel="raid")
        await r.advance(60, step=2)
        whys = [m.why for m in planned]
        assert set(whys) == {"reply:paste"} and 1 <= len(whys) <= 2 and "reply:named" not in whys
    run(main())


def test_dbm_line_plans_nothing(store, clock, tmp_path, caplog):
    async def main():
        r, planned = await raid_rig(store, clock, tmp_path)
        with caplog.at_level(logging.INFO, logger="leeroy_mind"):
            first = await r.human("{rt8} Combat starts in 5", channel="raid")
            await r.human("Ignis trash respawn 12:30", channel="raid")
        await r.advance(60, step=2)
        assert planned == []
        assert f"machine_line_skipped: line={first.id} kind=dbm" in caplog.text
    run(main())


def test_gm_line_plans_nothing(store, clock, tmp_path, caplog):
    async def main():
        r, planned = await raid_rig(store, clock, tmp_path)
        with caplog.at_level(logging.INFO, logger="leeroy_mind"):
            first = await r.human(".instance unbind all", channel="guild")
            await r.human(".gm on", channel="raid")
        await r.advance(60, step=2)
        assert planned == []
        assert f"machine_line_skipped: line={first.id} kind=gm" in caplog.text
    run(main())


def test_burst_answered_by_one_or_two_never_per_row(store, clock, tmp_path):
    async def main():
        counts = []
        for seed in range(100):
            r, planned = await raid_rig(store, clock, tmp_path)
            r.engine.rng.seed(seed)
            await paste(r, DETAILS, gap=0.3, channel="raid")
            await r.advance(60, step=2)
            whys = [m.why for m in planned]
            assert "reply:named" not in whys
            counts.append(len(whys))
            await r.engine.end_session()
        assert set(counts) == {1, 2} and 20 <= counts.count(2) <= 50, counts.count(2)  # PASTE_SECOND_P
    run(main())


def his_meter(share):
    return ["Details!: Damage Done for Trash Cleanup [0:16 EF]",
            f"1. Testmage ......... 5.13M (327.4k, {share}%)", "2. Belra ......... 68.7K (4.8k, 2.0%)"]


def test_his_own_share_at_exactly_the_joke_share_always_gets_a_second_answer(store, clock, tmp_path):
    async def main():
        two = {}
        for share in ("95.0", "96.8", "94.9"):
            two[share] = 0
            for seed in range(30):
                r, planned = await raid_rig(store, clock, tmp_path)
                r.engine.rng.seed(seed)
                await paste(r, his_meter(share), gap=0.3, channel="raid")
                await r.advance(60, step=2)
                two[share] += len(planned) == 2
                assert {m.why for m in planned} == {"reply:paste"}, (share, seed)
                await r.engine.end_session()
        assert two["95.0"] == two["96.8"] == 30 and two["94.9"] < 30, two
    run(main())


def test_the_two_answerers_differ_wait_longer_and_each_carry_her_own_rank(store, clock, tmp_path):
    async def main():
        ordinal = {101: "1st", 102: "2nd", 103: "3rd", 104: "4th", 105: "5th"}
        seen = 0
        for seed in range(60):
            r, planned = await raid_rig(store, clock, tmp_path)
            r.engine.rng.seed(seed)
            await paste(r, DETAILS, gap=0.3, channel="raid")
            await r.advance(60, step=2)
            t = planned.turns
            for turn in t:
                want = f"you were {ordinal[turn.speaker]}" if turn.speaker in ordinal else "you aren't on it"
                assert want in turn.instruction, (turn.speaker, turn.instruction)
            if len(t) == 2:
                seen += 1
                assert t[0].speaker != t[1].speaker and t[0].instruction != t[1].instruction
                assert t[1].delay >= CONTINUE_S[0] and t[0].delay <= REPLY_FIRST_S[1]
                assert t[1].trigger_line is not None
            await r.engine.end_session()
        assert seen >= 10
    run(main())


def test_his_typed_line_mid_burst_gets_its_own_answer(store, clock, tmp_path):
    async def main():
        r, planned = await raid_rig(store, clock, tmp_path)
        await paste(r, DETAILS[:4], gap=0.3, channel="raid")
        await r.human("arkon you up?", channel="raid")
        await paste(r, DETAILS[4:], gap=0.3, channel="raid")
        await r.advance(60, step=2)
        whys = [m.why for m in planned]
        assert "reply:paste" in whys and any(w.startswith("reply:") and w != "reply:paste" for w in whys), whys
    run(main())


def test_paste_prompt_carries_meaning_and_one_chat_line(store, clock, tmp_path):
    async def main():
        r, planned = await raid_rig(store, clock, tmp_path)
        await paste(r, DETAILS, gap=0.3, channel="raid")
        await r.advance(60, step=2)
        prompt = r.prompts()[0]
        assert "you were " in prompt or "you aren't on it" in prompt
        assert prompt.count("..........") == 0 and "pasted his damage meter" in prompt
    run(main())


def test_each_answerer_gets_her_own_rank(store, clock, tmp_path):
    async def main():
        r, planned = await raid_rig(store, clock, tmp_path)
        await paste(r, DETAILS, gap=0.3, channel="raid")
        await r.advance(60, step=2)
        assert r.prompts() and all("Details damage for Trash Cleanup (0:16)" in p for p in r.prompts())
    run(main())


def invented(seed, which):
    """A reply no earlier rig on the shared store said (the repeat guard would drop it)."""
    syl = ("ba", "ko", "ri", "tu", "me", "sa", "lo", "vi")
    n = seed * 2 + which
    return f"{syl[n % 8]}{syl[n // 8 % 8]}{syl[n // 64 % 8]}{syl[(n * 5) % 8]} ok then"


def test_the_second_answerer_sees_the_first_answer_and_an_echo_of_it_is_dropped(store, clock, tmp_path):
    async def main():
        saw = echoed = 0
        for seed in range(60):
            for same in (False, True):
                r, planned = await raid_rig(store, clock, tmp_path)
                r.engine.rng.seed(seed)
                r.llm.set_script(lambda model, messages: invented(seed, 1 if same is False and "already answered" in " ".join(
                    m["content"] for m in messages) else 0))
                await paste(r, DETAILS, gap=0.3, channel="raid")
                await r.advance(60, step=2)
                says = r.sent.says()
                if len(planned) == 2:
                    assert planned.turns[0].trigger_line == planned.turns[1].trigger_line
                if len(planned) == 2 and not same and len(says) == 2:
                    first = r.engine.world.members[says[0].guid].name
                    last = r.prompts()[-1]
                    saw += "already answered" in last and first in last.split("already answered")[0][-60:]
                if len(planned) == 2 and same:
                    echoed += len(says) == 1
                await r.engine.end_session()
        assert saw >= 5 and echoed >= 5, (saw, echoed)
    run(main())
