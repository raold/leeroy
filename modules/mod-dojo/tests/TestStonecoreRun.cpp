// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Stonecore observer's run parts (Task 9): the intro, gone and wall watches, R6's streak, C4's pack pull and M4's
// re-entry watch, each as task9-prereg.md and the PM's rulings of 2026-12-23 and #733 set it.

#include "DojoStonecoreRun.h"
#include "TestHarness.h"

#include <cstddef>
#include <optional>
#include <set>
#include <string>
#include <utility>
#include <vector>

using namespace Dojo::Stonecore;

namespace
{
std::string Txt(std::optional<std::string> const& line) { return line ? *line : "<none>"; }
std::string Num(std::optional<uint64_t> const& ms) { return ms ? std::to_string(*ms) : "<none>"; }
std::string Flag(std::optional<bool> const& flag) { return flag ? (*flag ? "1" : "0") : "<none>"; }

std::string Lines(std::vector<std::string> const& lines)
{
    std::string out;
    for (std::string const& line : lines)
        out += line + "\n";
    return out;
}

std::string Lines(std::vector<Reentry> const& reentries)
{
    std::string out;
    for (Reentry const& r : reentries)
        out += FormatReentry(r) + "\n";
    return out;
}

MemberSample In(uint32_t number, std::vector<InHazard> inside, std::string move = "follow", Role role = Role::Dps)
{
    MemberSample m;
    m.number = number;
    m.role = role;
    m.inside = std::move(inside);
    m.move = std::move(move);
    return m;
}
}  // namespace

DOJO_TEST(StonecoreIntroSentRepeatsMovedAndAttackableOnce)
{
    IntroWatch w;
    CHECK_EQ(w.Sent(Intro::Corborus, 0, 60000),
             std::string("dojo_sc_intro intro=corborus step=sent ms=60000 progress=0"));
    CHECK_EQ(w.Sent(Intro::Corborus, 0, 60200),
             std::string("dojo_sc_intro intro=corborus step=sent ms=60200 progress=0"));
    CHECK_EQ(Txt(w.Progress(0, 0)), std::string("<none>"));  // the baseline
    CHECK_EQ(Txt(w.Progress(0, 200)), std::string("<none>"));
    CHECK_EQ(Txt(w.Progress(1, 60500)), std::string("dojo_sc_intro intro=corborus step=moved ms=60500 progress=1"));
    CHECK_EQ(Txt(w.Progress(1, 60700)), std::string("<none>"));
    CHECK_EQ(Txt(w.Attackable(Intro::Corborus, 1, 68000)),
             std::string("dojo_sc_intro intro=corborus step=attackable ms=68000 progress=1"));
    CHECK_EQ(Txt(w.Attackable(Intro::Corborus, 1, 69000)), std::string("<none>"));
    CHECK_EQ(Num(w.Moved(Intro::Corborus)), std::string("60500"));
    CHECK_EQ(Num(w.Moved(Intro::Slabhide)), std::string("<none>"));
    CHECK_EQ(Flag(w.OrderOk()), std::string("<none>"));  // na until Slabhide's moved
    CHECK_EQ(Txt(w.Progress(2, 400400)), std::string("dojo_sc_intro intro=slabhide step=moved ms=400400 progress=2"));
    CHECK_EQ(Flag(w.OrderOk()), std::string("1"));
}

DOJO_TEST(StonecoreIntroBaselineIsNoMoveAndAJumpMovesSlabhideOnly)
{
    IntroWatch resumed;
    CHECK_EQ(Txt(resumed.Progress(1, 0)), std::string("<none>"));
    CHECK_EQ(Num(resumed.Moved(Intro::Corborus)), std::string("<none>"));
    CHECK_EQ(Txt(resumed.Progress(2, 5000)), std::string("dojo_sc_intro intro=slabhide step=moved ms=5000 progress=2"));
    CHECK_EQ(Flag(resumed.OrderOk()), std::string("0"));

    IntroWatch jump;  // Corborus died without his intro: 0 to 2
    CHECK_EQ(Txt(jump.Progress(0, 0)), std::string("<none>"));
    CHECK_EQ(Txt(jump.Progress(2, 9000)), std::string("dojo_sc_intro intro=slabhide step=moved ms=9000 progress=2"));
    CHECK_EQ(Num(jump.Moved(Intro::Corborus)), std::string("<none>"));
    CHECK_EQ(Flag(jump.OrderOk()), std::string("0"));

    IntroWatch odd;  // a value past 2 is none of the intros; a fall and a rise again moves nothing twice
    CHECK_EQ(Txt(odd.Progress(0, 0)), std::string("<none>"));
    CHECK_EQ(Txt(odd.Progress(3, 100)), std::string("<none>"));
    CHECK_EQ(Txt(odd.Progress(1, 200)), std::string("dojo_sc_intro intro=corborus step=moved ms=200 progress=1"));
    CHECK_EQ(Txt(odd.Progress(0, 300)), std::string("<none>"));
    CHECK_EQ(Txt(odd.Progress(1, 400)), std::string("<none>"));
    CHECK_EQ(Num(odd.Moved(Intro::Corborus)), std::string("200"));
}

DOJO_TEST(StonecoreGoneLinesWaitForTheMovedAndKeepTheFirst)
{
    GoneWatch g;
    CHECK_EQ(Txt(g.Removed(43391, 5403001, 55000)), std::string("<none>"));  // waits for the moved
    CHECK_EQ(Lines(g.Moved(60500)), std::string("dojo_sc_gone entry=43391 guid=5403001 ms=-5500\n"));
    CHECK_EQ(Lines(g.Moved(61000)), std::string(""));  // once
    CHECK_EQ(Txt(g.Removed(42696, 5403083, 67500)), std::string("dojo_sc_gone entry=42696 guid=5403083 ms=7000"));
    CHECK_EQ(Txt(g.Removed(42696, 5403083, 90000)), std::string("<none>"));  // a respawn's second despawn
    CHECK_EQ(Txt(g.Removed(43391, 5403001, 70000)), std::string("<none>"));
    CHECK_EQ(Txt(g.Removed(43430, 5403002, 66000)), std::string("<none>"));  // not 5403002's entry
    CHECK_EQ(Txt(g.Removed(42428, 5403400, 66000)), std::string("<none>"));  // not one of the 14
    CHECK_EQ(GoneMembers.size(), std::size_t(14));
}

DOJO_TEST(StonecoreGoneWithoutTheMovedWritesNothing)
{
    GoneWatch g;
    CHECK_EQ(Txt(g.Removed(43391, 5403001, 55000)), std::string("<none>"));
    g.Sample({}, 70000);
    g.Sample({}, 90000, true);
    CHECK_EQ(Flag(g.Gone10s()), std::string("<none>"));  // na exactly without the moved
}

DOJO_TEST(StonecoreGoneSampleIsTheFirstTenSecondsAfterTheMoved)
{
    GoneWatch g;
    CHECK_EQ(Lines(g.Moved(60500)), std::string(""));
    g.Sample({ 5403001 }, 70000);
    CHECK_EQ(Flag(g.Gone10s()), std::string("<none>"));  // 9.5 s: not yet
    g.Sample({ 5403001 }, 70600);
    CHECK_EQ(Flag(g.Gone10s()), std::string("0"));
    g.Sample({}, 80000);
    CHECK_EQ(Flag(g.Gone10s()), std::string("0"));  // one sample

    GoneWatch clean;
    clean.Moved(1000);
    clean.Sample({}, 11000);
    CHECK_EQ(Flag(clean.Gone10s()), std::string("1"));

    GoneWatch early;  // the run closed sooner: its last sample reads (R4)
    early.Moved(1000);
    early.Sample({ 5403002 }, 5000, true);
    CHECK_EQ(Flag(early.Gone10s()), std::string("0"));
    GoneWatch earlyClean;
    earlyClean.Moved(1000);
    earlyClean.Sample({}, 5000, true);
    CHECK_EQ(Flag(earlyClean.Gone10s()), std::string("1"));
}

DOJO_TEST(StonecoreWallLinesCarrySlabhidesPullAndItsTime)
{
    WallWatch w;
    CHECK_EQ(Txt(w.Changed(WallEntry, 5403003, false, 100)),
             std::string("dojo_sc_door entry=204381 guid=5403003 pull=0 state=open ms=na"));
    w.Engage(400000);
    CHECK_EQ(Txt(w.Changed(WallEntry, 5403003, true, 404000)),
             std::string("dojo_sc_door entry=204381 guid=5403003 pull=1 state=closed ms=4000"));
    w.Ended(false, 440000);
    CHECK_EQ(Txt(w.Changed(WallEntry, 5403003, false, 440800)),
             std::string("dojo_sc_door entry=204381 guid=5403003 pull=1 state=open ms=40800"));
    CHECK_EQ(Num(w.ClosedMs(900000)), std::string("<none>"));  // no kill yet
    w.Engage(500000);
    CHECK_EQ(Txt(w.Changed(WallEntry, 5403003, true, 503000)),
             std::string("dojo_sc_door entry=204381 guid=5403003 pull=2 state=closed ms=3000"));
    CHECK_EQ(Txt(w.Changed(WallEntry, 5403004, true, 504500)),
             std::string("dojo_sc_door entry=204381 guid=5403004 pull=2 state=closed ms=4500"));
    w.Ended(true, 700000);
    w.Changed(WallEntry, 5403003, false, 700800);
    w.Changed(WallEntry, 5403004, false, 701000);
    CHECK_EQ(Num(w.ClosedMs(900000)), std::string("4500"));
    CHECK_EQ(Num(w.OpenAfterMs(900000)), std::string("1000"));
    CHECK_EQ(Txt(w.Changed(207343, 5403002, false, 710000)), std::string("<none>"));  // the rock door is no wall
    CHECK_EQ(Txt(w.Changed(WallEntry, 5403002, false, 710000)), std::string("<none>"));
}

DOJO_TEST(StonecoreWallFieldsReadToTheCloseAndOnlyTheKillPull)
{
    WallWatch never;  // one wall never closed, one never opened: to the close (R4)
    never.Engage(500000);
    never.Changed(WallEntry, 5403003, true, 503000);
    never.Ended(true, 700000);
    never.Changed(WallEntry, 5403003, false, 700800);
    CHECK_EQ(Num(never.ClosedMs(900000)), std::string("400000"));
    CHECK_EQ(Num(never.OpenAfterMs(900000)), std::string("200000"));

    WallWatch wiped;  // closed only in the wiped pull
    wiped.Engage(400000);
    wiped.Changed(WallEntry, 5403003, true, 409000);
    wiped.Changed(WallEntry, 5403004, true, 409000);
    wiped.Ended(false, 440000);
    wiped.Engage(500000);
    wiped.Ended(true, 700000);
    wiped.Changed(WallEntry, 5403003, false, 700500);
    wiped.Changed(WallEntry, 5403004, false, 700500);
    CHECK_EQ(Num(wiped.ClosedMs(900000)), std::string("400000"));
    CHECK_EQ(Num(wiped.OpenAfterMs(900000)), std::string("500"));

    WallWatch midFight;  // an open before her done is not the open after it
    midFight.Engage(500000);
    midFight.Changed(WallEntry, 5403003, true, 503000);
    midFight.Changed(WallEntry, 5403004, true, 503000);
    midFight.Changed(WallEntry, 5403003, false, 520000);
    midFight.Changed(WallEntry, 5403003, true, 521000);
    midFight.Ended(true, 700000);
    midFight.Changed(WallEntry, 5403003, false, 701500);
    midFight.Changed(WallEntry, 5403004, false, 700500);
    CHECK_EQ(Num(midFight.ClosedMs(900000)), std::string("3000"));
    CHECK_EQ(Num(midFight.OpenAfterMs(900000)), std::string("1500"));
}

DOJO_TEST(StonecoreWellStreakIsTheLargerOfOneWellsTicksAndTheSpan)
{
    WellStreak none;
    CHECK_EQ(none.Max(), 0u);

    WellStreak one;  // one well, a tick a second
    for (uint64_t ms : { 1000, 2000, 3000 })
        one.Hit(1, 77, ms);
    CHECK_EQ(one.Max(), 3u);

    WellStreak gap;  // a gap over 1.5 s breaks both readings
    for (uint64_t ms : { 1000, 2000, 3600 })
        gap.Hit(1, 77, ms);
    CHECK_EQ(gap.Max(), 2u);

    WellStreak carried;  // the span carries a streak from one well into the next
    carried.Hit(1, 77, 1000);
    carried.Hit(1, 77, 2000);
    carried.Hit(1, 78, 3000);
    carried.Hit(1, 78, 4000);
    CHECK_EQ(carried.Max(), 4u);

    WellStreak twice;  // a tick that hits twice counts once
    twice.Hit(1, 77, 1000);
    twice.Hit(1, 77, 1000);
    twice.Hit(1, 77, 2000);
    CHECK_EQ(twice.Max(), 2u);

    WellStreak apart;  // each player's own
    apart.Hit(1, 77, 1000);
    apart.Hit(2, 77, 2000);
    apart.Hit(1, 77, 3000);
    CHECK_EQ(apart.Max(), 1u);
}

DOJO_TEST(StonecoreFollowerPackWindowRunsFromFirstEngagedToLastDead)
{
    FollowerPack none;
    CHECK_EQ(none.EngagedCount(), 0u);
    CHECK(!none.DeathsAndWipe(10000).has_value());  // na: no follower engaged (P3)

    FollowerPack clean;
    clean.Down(1, 500);  // before the pack: not counted
    clean.Up(1);
    clean.Engaged(101, 1000);
    clean.Engaged(102, 1200);
    clean.Engaged(101, 1300);
    clean.Down(2, 1500);
    clean.Up(2);
    clean.Died(101, 5000);
    clean.Died(103, 6000);  // died unseen: engaged too
    clean.Died(102, 9000);
    clean.Down(3, 9500);  // after the last dead: not counted
    CHECK_EQ(clean.EngagedCount(), 3u);
    auto const got = clean.DeathsAndWipe(20000);
    CHECK(got.has_value());
    if (got)
    {
        CHECK_EQ(got->first, 1u);
        CHECK(!got->second);
    }
}

DOJO_TEST(StonecoreFollowerPackWipeIsAllFiveDownAtOnce)
{
    FollowerPack wipe;  // the pack never dies: the window runs to the close (R4)
    wipe.Engaged(101, 1000);
    for (uint64_t p = 1; p <= PartySize; ++p)
        wipe.Down(p, 2000 + 100 * p);
    auto const lost = wipe.DeathsAndWipe(10000);
    CHECK(lost.has_value());
    if (lost)
    {
        CHECK_EQ(lost->first, 5u);
        CHECK(lost->second);
    }

    FollowerPack staggered;  // five deaths, never five down at once
    staggered.Engaged(101, 1000);
    for (uint64_t p = 1; p <= 4; ++p)
        staggered.Down(p, 2000);
    staggered.Up(1);
    staggered.Down(5, 3000);
    staggered.Down(5, 3100);  // the same death seen twice
    staggered.Died(101, 4000);
    auto const held = staggered.DeathsAndWipe(10000);
    CHECK(held.has_value());
    if (held)
    {
        CHECK_EQ(held->first, 5u);
        CHECK(!held->second);
    }
}

DOJO_TEST(StonecoreReentryIsBackInsideTheSameHazardWithinTwoSeconds)
{
    ReentryWatch w;
    InHazard const well{ Hazard::Well, 77 };
    CHECK_EQ(Lines(w.Sample({ In(1, { well }) }, 0)), std::string(""));  // first sight inside
    CHECK_EQ(Lines(w.Sample({ In(1, { well }) }, 200)), std::string(""));  // staying inside
    CHECK_EQ(Lines(w.Sample({ In(1, {}) }, 400)), std::string(""));
    CHECK_EQ(Lines(w.Sample({ In(1, { well }, "follow", Role::Healer) }, 600)),
             std::string("dojo_sc_reentry boss=azil victim=1 role=healer hazard=well out_ms=400 move=follow\n"));

    ReentryWatch edge;  // 2000 counts, 2200 does not
    edge.Sample({ In(2, { well }), In(3, { well }) }, 0);
    edge.Sample({ In(2, {}), In(3, {}) }, 200);
    CHECK_EQ(Lines(edge.Sample({ In(2, { well }, ""), In(3, {}) }, 2000)),
             std::string("dojo_sc_reentry boss=azil victim=2 role=dps hazard=well out_ms=2000 move=unknown\n"));
    CHECK_EQ(Lines(edge.Sample({ In(2, { well }), In(3, { well }) }, 2200)), std::string(""));

    ReentryWatch other;  // another well, or another member, is no re-entry
    other.Sample({ In(1, { well }) }, 0);
    other.Sample({ In(1, {}) }, 200);
    CHECK_EQ(Lines(other.Sample({ In(1, { InHazard{ Hazard::Well, 78 } }), In(4, { well }) }, 400)), std::string(""));
}

DOJO_TEST(StonecoreEachHazardIsFoughtInItsBossPull)
{
    CHECK(HazardBoss(Hazard::Charge) == Boss::Corborus);
    CHECK(HazardBoss(Hazard::Fissure) == Boss::Slabhide);
    CHECK(HazardBoss(Hazard::Shade) == Boss::Slabhide);
    CHECK(HazardBoss(Hazard::Slam) == Boss::Ozruk);
    CHECK(HazardBoss(Hazard::Well) == Boss::Azil);
    CHECK(HazardBoss(Hazard::Shard) == Boss::Azil);
}
