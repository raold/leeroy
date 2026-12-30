// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Stonecore observer's run parts (Task 9): the intro, gone and wall watches, R6's streak, C4's pack pull and M4's
// re-entry watch, each as task9-prereg.md and the PM's rulings of 2026-12-23 and #733 set it.

#include "DojoStonecoreRun.h"
#include "TestHarness.h"

#include <array>
#include <cstddef>
#include <map>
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

namespace Enc = Dojo::Dungeon::Encounter;
using States = std::array<uint8_t, BossCount>;
constexpr uint64_t Open = 1000000;  // the runtime's clock at the run's open

States Calm() { return States{ Enc::NotStarted, Enc::NotStarted, Enc::NotStarted, Enc::NotStarted }; }

States With(States states, Boss boss, uint8_t state)
{
    states[static_cast<std::size_t>(boss)] = state;
    return states;
}

// The mech line's fields by name.
std::map<std::string, std::string> Fields(std::string const& line)
{
    std::map<std::string, std::string> out;
    std::size_t at = line.find(' ');
    while (at != std::string::npos)
    {
        std::size_t const next = line.find(' ', at + 1);
        std::string const word = line.substr(at + 1, next == std::string::npos ? std::string::npos : next - at - 1);
        std::size_t const eq = word.find('=');
        if (eq != std::string::npos)
            out[word.substr(0, eq)] = word.substr(eq + 1);
        at = next;
    }
    return out;
}

// One clean pass of a boss: engaged at its ms, done at its ms (since the open), from and back to the given states.
std::vector<std::string> Pull(Run& run, States& states, Boss boss, uint64_t engageMs, uint64_t doneMs, bool kill = true)
{
    std::vector<std::string> lines;
    states = With(states, boss, Enc::InProgress);
    for (std::string const& line : run.BossStates(states, Open + engageMs))
        lines.push_back(line);
    states = With(states, boss, kill ? Enc::Done : Enc::NotStarted);
    for (std::string const& line : run.BossStates(states, Open + doneMs))
        lines.push_back(line);
    return lines;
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
    CHECK_EQ(Txt(w.Progress(0, 60300)), std::string("<none>"));
    CHECK_EQ(Txt(w.Progress(1, 60500)), std::string("dojo_sc_intro intro=corborus step=moved ms=60300 progress=1"));
    CHECK_EQ(Txt(w.Progress(1, 60700)), std::string("<none>"));
    CHECK_EQ(Txt(w.Attackable(Intro::Corborus, 1, 68000)),
             std::string("dojo_sc_intro intro=corborus step=attackable ms=68000 progress=1"));
    CHECK_EQ(Txt(w.Attackable(Intro::Corborus, 1, 69000)), std::string("<none>"));
    CHECK_EQ(Num(w.Moved(Intro::Corborus)), std::string("60300"));
    CHECK_EQ(Num(w.Moved(Intro::Slabhide)), std::string("<none>"));
    CHECK_EQ(Flag(w.OrderOk()), std::string("<none>"));  // na until Slabhide's moved
    CHECK_EQ(Txt(w.Progress(1, 400200)), std::string("<none>"));
    CHECK_EQ(Txt(w.Progress(2, 400400)), std::string("dojo_sc_intro intro=slabhide step=moved ms=400200 progress=2"));
    CHECK_EQ(Flag(w.OrderOk()), std::string("1"));
}

DOJO_TEST(StonecoreIntroBaselineIsNoMoveAndAJumpMovesSlabhideOnly)
{
    IntroWatch resumed;
    CHECK_EQ(Txt(resumed.Progress(1, 0)), std::string("<none>"));
    CHECK_EQ(Num(resumed.Moved(Intro::Corborus)), std::string("<none>"));
    CHECK_EQ(Txt(resumed.Progress(1, 4800)), std::string("<none>"));
    CHECK_EQ(Txt(resumed.Progress(2, 5000)), std::string("dojo_sc_intro intro=slabhide step=moved ms=4800 progress=2"));
    CHECK_EQ(Flag(resumed.OrderOk()), std::string("0"));

    IntroWatch jump;  // Corborus died without his intro: 0 to 2
    CHECK_EQ(Txt(jump.Progress(0, 0)), std::string("<none>"));
    CHECK_EQ(Txt(jump.Progress(0, 8800)), std::string("<none>"));
    CHECK_EQ(Txt(jump.Progress(2, 9000)), std::string("dojo_sc_intro intro=slabhide step=moved ms=8800 progress=2"));
    CHECK_EQ(Num(jump.Moved(Intro::Corborus)), std::string("<none>"));
    CHECK_EQ(Flag(jump.OrderOk()), std::string("0"));

    IntroWatch odd;  // a value past 2 is none of the intros; a fall and a rise again moves nothing twice
    CHECK_EQ(Txt(odd.Progress(0, 0)), std::string("<none>"));
    CHECK_EQ(Txt(odd.Progress(3, 100)), std::string("<none>"));
    CHECK_EQ(Txt(odd.Progress(1, 200)), std::string("dojo_sc_intro intro=corborus step=moved ms=100 progress=1"));
    CHECK_EQ(Txt(odd.Progress(0, 300)), std::string("<none>"));
    CHECK_EQ(Txt(odd.Progress(1, 400)), std::string("<none>"));
    CHECK_EQ(Num(odd.Moved(Intro::Corborus)), std::string("100"));  // the sample past 2 is still the one before
}

DOJO_TEST(StonecoreIntroMovedIsTheSampleBeforeTheRise)
{
    // r1 I-3, R4: a duration starts at the sample before its start was seen, so C1's gone times err long, never short.
    IntroWatch w;
    w.Progress(0, 600);
    w.Progress(0, 800);
    CHECK_EQ(Txt(w.Progress(1, 1000)), std::string("dojo_sc_intro intro=corborus step=moved ms=800 progress=1"));
    CHECK_EQ(Num(w.Moved(Intro::Corborus)), std::string("800"));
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

DOJO_TEST(StonecoreWellStreakIsItsTimeInWholeSecondsNeverItsTicks)
{
    // 79249 ticks every 500 ms (79244's aura period) and each tick stands for its own 0.5 s: a streak is its last hit
    // less its first plus 0.5 s, in whole seconds, so "under 3 s in a row" breaks at the sixth tick, not the third.
    WellStreak none;
    CHECK_EQ(none.Max(), 0u);

    auto const until = [](uint64_t lastMs) {
        WellStreak well;
        for (uint64_t ms = 1000; ms <= lastMs; ms += 500)
            well.Hit(1, 77, ms);
        return well.Max();
    };
    CHECK_EQ(until(1000), 0u);  // one tick, 0.5 s
    CHECK_EQ(until(2000), 1u);  // three, 1.5 s
    CHECK_EQ(until(3000), 2u);  // five, 2.5 s: still under 3
    CHECK_EQ(until(3500), 3u);  // six, 3.0 s: the bar
    CHECK_EQ(until(4000), 3u);  // seven, 3.5 s

    // Each hit is stamped with the world update that saw it, so a span is read to the nearest 0.5 s: six ticks are six
    // whatever the updates did, and five never become six.
    WellStreak early;  // six, seen 2.48 s apart
    for (uint64_t ms : { 1010, 1500, 2005, 2500, 3010, 3490 })
        early.Hit(1, 77, ms);
    CHECK_EQ(early.Max(), 3u);
    WellStreak late;  // five, seen 2.02 s apart
    for (uint64_t ms : { 1000, 1510, 2000, 2515, 3020 })
        late.Hit(1, 77, ms);
    CHECK_EQ(late.Max(), 2u);

    WellStreak gap;  // a gap over 1.5 s breaks it
    for (uint64_t ms : { 1000, 1500, 2000, 3600, 4100 })
        gap.Hit(1, 77, ms);
    CHECK_EQ(gap.Max(), 1u);

    WellStreak held;  // one of 1.5 s does not
    held.Hit(1, 77, 1000);
    held.Hit(1, 77, 2500);
    CHECK_EQ(held.Max(), 2u);

    WellStreak carried;  // R6: all of the player's hits, so one well hands a streak to the next
    for (uint64_t ms : { 1000, 1500, 2000, 2500 })
        carried.Hit(1, 77, ms);
    for (uint64_t ms : { 3000, 3500, 4000 })
        carried.Hit(1, 78, ms);
    CHECK_EQ(carried.Max(), 3u);

    WellStreak twice;  // a tick that hits twice adds no time
    twice.Hit(1, 77, 1000);
    twice.Hit(1, 77, 1000);
    twice.Hit(1, 77, 2000);
    CHECK_EQ(twice.Max(), 1u);

    WellStreak apart;  // each player's own
    apart.Hit(1, 77, 1000);
    apart.Hit(2, 77, 2000);
    apart.Hit(1, 77, 3000);
    CHECK_EQ(apart.Max(), 0u);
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

DOJO_TEST(StonecoreRunOpensAndWritesEachPullsFightLine)
{
    Run run(7, Open);
    CHECK_EQ(run.Instance(), 7u);
    CHECK_EQ(run.Opened(), std::string("dojo_sc_open instance=7"));
    States states = Calm();
    CHECK_EQ(Lines(run.BossStates(states, Open + 100)), std::string(""));  // the baseline
    states = With(states, Boss::Corborus, Enc::InProgress);
    CHECK_EQ(Lines(run.BossStates(states, Open + 61000)), std::string(""));
    run.TankLoss(15000, 50000);  // 30 % over 150 s
    states = With(states, Boss::Corborus, Enc::Done);
    CHECK_EQ(Lines(run.BossStates(states, Open + 211000)),
             std::string("dojo_sc_fight boss=corborus pull=1 result=kill ms=150000 tank_loss_pct_s=0.20\n"));
    CHECK_EQ(Lines(Pull(run, states, Boss::Slabhide, 400000, 440000, false)),
             std::string("dojo_sc_fight boss=slabhide pull=1 result=wipe ms=40000 tank_loss_pct_s=0.00\n"));
    CHECK_EQ(Lines(Pull(run, states, Boss::Slabhide, 500000, 700000)),
             std::string("dojo_sc_fight boss=slabhide pull=2 result=kill ms=200000 tank_loss_pct_s=0.00\n"));
}

DOJO_TEST(StonecoreRunTimesTheWallsFromSlabhidesPulls)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    CHECK_EQ(Txt(run.WallChanged(WallEntry, 5403003, false, Open + 100)),
             std::string("dojo_sc_door entry=204381 guid=5403003 pull=0 state=open ms=na"));
    states = With(states, Boss::Slabhide, Enc::InProgress);
    run.BossStates(states, Open + 400000);
    CHECK_EQ(Txt(run.WallChanged(WallEntry, 5403004, true, Open + 404000)),
             std::string("dojo_sc_door entry=204381 guid=5403004 pull=1 state=closed ms=4000"));
}

DOJO_TEST(StonecoreRunWritesTheIntroAndGoneLinesFromItsOpen)
{
    Run run(7, Open);
    CHECK_EQ(Lines(run.Progress(0, Open)), std::string(""));
    CHECK_EQ(run.IntroSent(Intro::Corborus, 0, Open + 60000),
             std::string("dojo_sc_intro intro=corborus step=sent ms=60000 progress=0"));
    CHECK_EQ(Txt(run.Removed(43391, 5403001, Open + 55000)), std::string("<none>"));
    CHECK_EQ(Lines(run.Progress(0, Open + 60300)), std::string(""));
    CHECK_EQ(Lines(run.Progress(1, Open + 60500)),
             std::string("dojo_sc_intro intro=corborus step=moved ms=60300 progress=1\n"
                         "dojo_sc_gone entry=43391 guid=5403001 ms=-5300\n"));
    CHECK_EQ(Txt(run.Attackable(Intro::Corborus, 1, Open + 68000)),
             std::string("dojo_sc_intro intro=corborus step=attackable ms=68000 progress=1"));
    CHECK_EQ(Txt(run.Removed(43537, 5403002, Open + 67500)),
             std::string("dojo_sc_gone entry=43537 guid=5403002 ms=7200"));
}

DOJO_TEST(StonecoreRunCloseWritesTheMechLine)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    run.Progress(0, Open);
    run.Progress(0, Open + 60300);
    run.Progress(1, Open + 60500);
    for (Member const& m : GoneMembers)
        run.Removed(m.entry, m.guid, Open + 67500);
    run.Sample({}, {}, Open + 70600);
    Pull(run, states, Boss::Corborus, 100000, 250000);
    run.Progress(2, Open + 400400);
    Pull(run, states, Boss::Slabhide, 500000, 700000);
    run.Entered(1, 84);  // the member who goes down in the pack pull
    run.FollowerEngaged(101, Open + 900000);
    run.MemberDown(1, Open + 905000);
    run.FollowerDied(101, Open + 930000);
    Pull(run, states, Boss::Ozruk, 800000, 990000);
    states = With(states, Boss::Azil, Enc::InProgress);
    run.BossStates(states, Open + 1000000);
    run.Summons({}, Open + 1050000);  // the most followers and wells: only from a sample in her pull
    run.AzilLanded(Open + 1100000);  // azil_land_ms is written only after her landing (R9, P8)
    states = With(states, Boss::Azil, Enc::Done);
    run.BossStates(states, Open + 1170000);
    run.Summons({}, Open + 1190000);  // and summons_alive_5s only from a sample 5 s after the done
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 1200000);
    CHECK(run.Closed());
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    CHECK_EQ(closing.back().rfind("dojo_sc_mech instance=7 ", 0), std::size_t(0));
    std::map<std::string, std::string> f = Fields(closing.back());
    CHECK_EQ(f.size(), MechNames.size() + 1);
    CHECK_EQ(f["done_mask"], std::string("15"));
    CHECK_EQ(f["intro_order_ok"], std::string("1"));
    CHECK_EQ(f["millhouse_gone_10s"], std::string("1"));
    CHECK_EQ(f["fol_engaged"], std::string("1"));
    CHECK_EQ(f["fol_deaths"], std::string("1"));
    CHECK_EQ(f["fol_wipe"], std::string("0"));
    for (std::size_t i = 0; i < MechNames.size(); ++i)
        CHECK(f[MechNames[i]] != "na");  // every boss killed: every kill field written
    CHECK_EQ(f["walls_closed_ms"], std::string("700000"));  // no wall ever changed: engage and done to the close (R4)
    CHECK_EQ(f["walls_open_after_ms"], std::string("500000"));
    CHECK_EQ(Lines(run.Close(states, {}, {}, Open + 1300000)), std::string(""));  // nothing once closed
}

DOJO_TEST(StonecoreRunCountsOnlyItsEntrantsInThePackPull)
{
    // Codex P2 on #733: the death hook forwards every player's death to every open run; five players dead elsewhere
    // are no death of this run and no wipe.
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    run.Entered(1, 84);
    run.FollowerEngaged(101, Open + 900000);
    for (uint64_t stranger = 901; stranger <= 905; ++stranger)
        run.MemberDown(stranger, Open + 905000);
    run.MemberDown(1, Open + 906000);
    run.MemberUp(901);  // nor does a stranger's resurrection touch the pack
    run.FollowerDied(101, Open + 930000);
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 1000000);
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    std::map<std::string, std::string> f = Fields(closing.back());
    CHECK_EQ(f["fol_deaths"], std::string("1"));
    CHECK_EQ(f["fol_wipe"], std::string("0"));
}

DOJO_TEST(StonecoreRunCloseLosesOpenPullsAndLeavesUnkilledBossesNa)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    Pull(run, states, Boss::Corborus, 100000, 250000);
    states = With(states, Boss::Azil, Enc::InProgress);
    run.BossStates(states, Open + 1000000);
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 1050000);
    CHECK_EQ(closing.size(), std::size_t(2));
    if (closing.size() != 2)
        return;
    CHECK_EQ(closing[0], std::string("dojo_sc_fight boss=azil pull=1 result=wipe ms=50000 tank_loss_pct_s=0.00"));
    std::map<std::string, std::string> f = Fields(closing[1]);
    CHECK_EQ(f["done_mask"], std::string("1"));
    CHECK_EQ(f["intro_order_ok"], std::string("na"));
    CHECK_EQ(f["millhouse_gone_10s"], std::string("na"));
    CHECK_EQ(f["fol_engaged"], std::string("0"));
    CHECK_EQ(f["fol_deaths"], std::string("na"));
    CHECK_EQ(f["corb_submerges"], std::string("0"));
    for (std::size_t i = 0; i < MechNames.size(); ++i)
    {
        std::optional<Boss> const boss = KillOf(static_cast<MechId>(i));
        if (boss && *boss != Boss::Corborus)
            CHECK_EQ(f[MechNames[i]], std::string("na"));
    }
}

DOJO_TEST(StonecoreRunCountsReentriesInTheirBossKillPullOnly)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    InHazard const well{ Hazard::Well, 77 };
    auto const reenter = [&](uint64_t at) {
        std::vector<std::string> lines;
        for (uint64_t step : { 0, 200, 400 })
            for (std::string const& line : run.Sample({}, { In(1, step == 200 ? std::vector<InHazard>{}
                                                                              : std::vector<InHazard>{ well }) },
                                                      Open + at + step))
                lines.push_back(line);
        return lines;
    };
    CHECK_EQ(Lines(reenter(50000)), std::string(""));  // no Azil pull open
    states = With(states, Boss::Azil, Enc::InProgress);
    run.BossStates(states, Open + 100000);
    CHECK_EQ(Lines(reenter(110000)),
             std::string("dojo_sc_reentry boss=azil victim=1 role=dps hazard=well out_ms=400 move=follow\n"));
    states = With(states, Boss::Azil, Enc::NotStarted);  // the wipe: its count is not the kill's
    run.BossStates(states, Open + 140000);
    Pull(run, states, Boss::Azil, 200000, 370000);
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 400000);
    CHECK(!closing.empty());
    if (!closing.empty())
        CHECK_EQ(Fields(closing.back())["reentries_azil"], std::string("0"));
}

namespace
{
constexpr uint32_t Corborus = 43438, Slabhide = 43214, Ozruk = 42188, Azil = 42333;

Hit Of(uint32_t spell, uint32_t victim, Role role, uint32_t src, double dist = 0.0)
{
    Hit hit;
    hit.spell = spell;
    hit.victim = victim;
    hit.role = role;
    hit.src = src;
    hit.dist = dist;
    return hit;
}

void Engage(Run& run, States& states, Boss boss, uint64_t ms)
{
    states = With(states, boss, Enc::InProgress);
    run.BossStates(states, Open + ms);
}

void Finish(Run& run, States& states, Boss boss, uint64_t ms, bool kill = true)
{
    states = With(states, boss, kill ? Enc::Done : Enc::NotStarted);
    run.BossStates(states, Open + ms);
}
}  // namespace

DOJO_TEST(StonecoreRunCountsEachCastInItsBossKillPull)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    run.CastDone(Azil, 79340, Open + 50000);  // before her engage
    Engage(run, states, Boss::Corborus, 100000);
    for (int i = 0; i < 3; ++i)
        run.CastDone(Corborus, 81629, Open + 110000);
    Finish(run, states, Boss::Corborus, 150000, false);  // the wipe's three are not the kill's
    Engage(run, states, Boss::Corborus, 200000);
    run.CastStarted(Corborus, 81629, Open + 210000);  // begun: not a submerge
    run.CastDone(Corborus, 81629, Open + 211000);
    run.CastDone(Corborus, 81629, Open + 230000);
    run.CastDone(43743, 81828, Open + 220000);
    run.CastDone(Corborus, 81828, Open + 221000);  // not its stalker
    Finish(run, states, Boss::Corborus, 300000);
    run.CastDone(Corborus, 81629, Open + 310000);  // after the kill
    Engage(run, states, Boss::Slabhide, 400000);
    run.CastDone(43242, 80800, Open + 410000);
    run.CastDone(Slabhide, 80807, Open + 420000);
    run.CastDone(Slabhide, 80656, Open + 460000);
    Finish(run, states, Boss::Slabhide, 600000);
    Engage(run, states, Boss::Ozruk, 700000);
    run.CastDone(Ozruk, 78807, Open + 710000);
    run.CastStarted(Ozruk, 78903, Open + 720000);
    run.CastDone(Ozruk, 78903, Open + 721500);
    run.CastDone(Ozruk, 78903, Open + 741500);
    Finish(run, states, Boss::Ozruk, 800000);
    Engage(run, states, Boss::Azil, 900000);
    run.CastStarted(Azil, 79351, Open + 910000);
    run.CastInterrupted(Azil, 79351, Open + 910500);
    run.CastStarted(Azil, 79351, Open + 930000);
    run.CastDone(Azil, 79351, Open + 936000);  // gone off: still one grip
    run.CastInterrupted(Azil, 79340, Open + 940000);  // not a grip
    run.CastDone(42355, 79014, Open + 950000);
    run.CastDone(Azil, 79014, Open + 951000);  // not a shard
    run.CastDone(42355, 79021, Open + 952000);  // the shard's damage, not its launch
    run.CastDone(Azil, 79340, Open + 960000);
    run.AzilLanded(Open + 1000000);
    Finish(run, states, Boss::Azil, 1100000);
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 1200000);
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    std::map<std::string, std::string> f = Fields(closing.back());
    CHECK_EQ(f["corb_submerges"], std::string("2"));
    CHECK_EQ(f["corb_charges"], std::string("1"));
    CHECK_EQ(f["slab_fissures"], std::string("1"));
    CHECK_EQ(f["slab_sandblasts"], std::string("1"));
    CHECK_EQ(f["slab_air"], std::string("1"));
    CHECK_EQ(f["ozr_shatters"], std::string("1"));
    CHECK_EQ(f["ozr_slams"], std::string("2"));
    CHECK_EQ(f["azil_grips"], std::string("2"));
    CHECK_EQ(f["azil_grip_interrupts"], std::string("1"));
    CHECK_EQ(f["azil_shards"], std::string("1"));
    CHECK_EQ(f["azil_wells"], std::string("1"));
}

DOJO_TEST(StonecoreRunHitsWriteTheirLineAndCountInTheirBossPull)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    CHECK_EQ(Txt(run.MemberHit(Of(81828, 1, Role::Tank, 43743), 0, 9000, 60000, Open + 50000)),
             std::string("<none>"));  // no Corborus pull open
    Engage(run, states, Boss::Corborus, 100000);
    CHECK_EQ(Txt(run.MemberHit(Of(81828, 1, Role::Tank, 43743), 0, 9000, 60000, Open + 112000)),
             std::string("dojo_sc_hit spell=81828 victim=1 role=tank src=43743 ms=12000 pct=15.00 dist=0.00"));
    CHECK_EQ(Txt(run.MemberHit(Of(81829, 1, Role::Tank, 43743), 0, 9000, 60000, Open + 113000)),
             std::string("<none>"));  // not a HIT_SPELLS spell
    CHECK_EQ(Txt(run.MemberHit(Of(81828, 2, Role::Dps, 43743), 0, 9000, 0, Open + 114000)),
             std::string("<none>"));  // no maximum: no line, still a hit
    Finish(run, states, Boss::Corborus, 300000);
    Engage(run, states, Boss::Slabhide, 400000);
    run.MemberHit(Of(80800, 3, Role::Dps, 43242), 0, 1000, 30000, Open + 410000);
    run.MemberHit(Of(80807, 1, Role::Tank, Slabhide), 0, 1000, 60000, Open + 420000);  // the tank's: not counted
    run.MemberHit(Of(80807, 2, Role::Healer, Slabhide), 0, 1000, 30000, Open + 420000);
    Finish(run, states, Boss::Slabhide, 600000);
    Engage(run, states, Boss::Ozruk, 700000);
    run.MemberHit(Of(78807, 4, Role::Dps, Ozruk), 0, 1000, 30000, Open + 710000);
    run.MemberHit(Of(78903, 1, Role::Tank, Ozruk), 0, 1000, 60000, Open + 721500);
    Finish(run, states, Boss::Ozruk, 800000);
    Engage(run, states, Boss::Azil, 900000);
    CHECK_EQ(Txt(run.MemberHit(Of(79249, 2, Role::Healer, 42499, 4.5), 900, 3000, 30000, Open + 903000)),
             std::string("dojo_sc_hit spell=79249 victim=2 role=healer src=42499 ms=3000 pct=10.00 dist=4.50"));
    for (uint64_t ms = 903500; ms <= 905500; ms += 500)  // six ticks, 500 ms apart: 3.0 s
        run.MemberHit(Of(79249, 2, Role::Healer, 42499, 4.5), 900, 3000, 30000, Open + ms);
    CHECK_EQ(Txt(run.MemberHit(Of(79014, 5, Role::Dps, 42355), 0, 0, 30000, Open + 949000)),
             std::string("<none>"));  // a shard's missile does no damage: not a HIT_SPELLS spell
    CHECK_EQ(Txt(run.MemberHit(Of(79021, 5, Role::Dps, 42355), 0, 15000, 30000, Open + 950000)),
             std::string("dojo_sc_hit spell=79021 victim=5 role=dps src=42355 ms=50000 pct=50.00 dist=0.00"));
    run.MemberHit(Of(79021, 4, Role::Healer, 42355), 0, 15000, 30000, Open + 950000);
    CHECK_EQ(Txt(run.MemberHit(Of(79358, 1, Role::Tank, Azil), 0, 2000, 60000, Open + 960000)).rfind("dojo_sc_hit ", 0),
             std::size_t(0));  // Force Grip's damage: a line, no field
    run.AzilLanded(Open + 1000000);
    Finish(run, states, Boss::Azil, 1100000);
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 1200000);
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    std::map<std::string, std::string> f = Fields(closing.back());
    CHECK_EQ(f["corb_charge_hits"], std::string("2"));
    CHECK_EQ(f["slab_fissure_hits"], std::string("1"));
    CHECK_EQ(f["slab_sandblast_nontank_hits"], std::string("1"));
    CHECK_EQ(f["ozr_shatter_hits"], std::string("1"));
    CHECK_EQ(f["ozr_slam_nontank_hits"], std::string("0"));
    CHECK_EQ(f["azil_shard_hits"], std::string("2"));
    CHECK_EQ(f["azil_well_streak_s_max"], std::string("3"));
}

DOJO_TEST(StonecoreRunReadsAzilsLandingEvadesAndPhaseThreeMelee)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    run.Entered(1, 84);
    Engage(run, states, Boss::Azil, 100000);
    run.AzilLanded(Open + 150000);
    run.MeleeOnAzil(Open + 151000);
    Finish(run, states, Boss::Azil, 170000, false);  // the wipe's landing is not the kill's
    Engage(run, states, Boss::Azil, 200000);
    run.MeleeOnAzil(Open + 210000);  // before her landing
    run.AzilEvaded({ 1 }, Open + 220000);
    run.AzilLanded(Open + 260000);
    run.AzilLanded(Open + 290000);  // the first is kept
    run.MeleeOnAzil(Open + 261000);
    run.MeleeOnAzil(Open + 262000);
    Finish(run, states, Boss::Azil, 300000);
    run.MeleeOnAzil(Open + 301000);  // after the kill
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 400000);
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    std::map<std::string, std::string> f = Fields(closing.back());
    CHECK_EQ(f["azil_land_ms"], std::string("60000"));
    CHECK_EQ(f["azil_p3_melee_hits"], std::string("2"));
    CHECK_EQ(f["azil_evades"], std::string("1"));

    Run grounded(8, Open);  // a kill without her landing: azil_land_ms stays na (R9, P8)
    States other = Calm();
    grounded.BossStates(other, Open);
    Engage(grounded, other, Boss::Azil, 100000);
    grounded.MeleeOnAzil(Open + 110000);
    Finish(grounded, other, Boss::Azil, 200000);
    std::vector<std::string> const shut = grounded.Close(other, {}, {}, Open + 300000);
    CHECK(!shut.empty());
    if (shut.empty())
        return;
    std::map<std::string, std::string> g = Fields(shut.back());
    CHECK_EQ(g["azil_land_ms"], std::string("na"));
    CHECK_EQ(g["azil_p3_melee_hits"], std::string("0"));
}

DOJO_TEST(StonecoreRunCountsAzilsEvadeFromAMemberNotDeadSinceHerEngage)
{
    // The core sets her boss state back before the evade's hook, so her pull has ended by then: the count is the run's.
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    run.Entered(1, 84);
    run.Entered(2, 84);
    Engage(run, states, Boss::Azil, 100000);
    run.MemberDown(1, Open + 110000);
    Finish(run, states, Boss::Azil, 150000, false);
    CHECK_EQ(run.AzilEvades(), 0u);  // what S8 and S9 read while the run is open
    run.AzilEvaded({ 2 }, Open + 150000);
    CHECK_EQ(run.AzilEvades(), 1u);
    run.MemberUp(1);
    Engage(run, states, Boss::Azil, 200000);
    Finish(run, states, Boss::Azil, 300000);  // the kill after it does not take it back
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 400000);
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    CHECK_EQ(Fields(closing.back())["azil_evades"], std::string("1"));

    Run lost(8, Open);  // nor does a run without her kill lose it
    States other = Calm();
    lost.BossStates(other, Open);
    lost.Entered(1, 84);
    Engage(lost, other, Boss::Azil, 100000);
    lost.MemberDown(1, Open + 110000);
    Finish(lost, other, Boss::Azil, 111000, false);
    lost.MemberUp(1);
    Engage(lost, other, Boss::Azil, 200000);  // dead in the wiped pull, not since this engage
    Finish(lost, other, Boss::Azil, 250000, false);
    lost.AzilEvaded({ 1 }, Open + 250000);
    std::vector<std::string> const shut = lost.Close(other, {}, {}, Open + 300000);
    CHECK(!shut.empty());
    if (!shut.empty())
        CHECK_EQ(Fields(shut.back())["azil_evades"], std::string("1"));

    Run calm(9, Open);  // no evade reads 0, never na
    std::vector<std::string> const none = calm.Close(Calm(), {}, {}, Open + 100000);
    CHECK(!none.empty());
    if (!none.empty())
        CHECK_EQ(Fields(none.back())["azil_evades"], std::string("0"));
}

DOJO_TEST(StonecoreRunCountsNoAzilEvadeAfterAPartyDeathOrFromAMemberWhoCameBack)
{
    // Each case, then a clean kill of hers: azil_evades reads 0.
    auto const evades = [](auto const& play) {
        Run run(7, Open);
        States states = Calm();
        run.BossStates(states, Open);
        run.Entered(1, 84);
        run.Entered(2, 84);
        play(run, states);
        run.MemberUp(1);
        run.MemberUp(2);
        Engage(run, states, Boss::Azil, 500000);
        Finish(run, states, Boss::Azil, 600000);
        std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 700000);
        return closing.empty() ? std::string("<none>") : Fields(closing.back())["azil_evades"];
    };
    std::string const partyDead = evades([](Run& run, States& states) {
        Engage(run, states, Boss::Azil, 100000);
        run.MemberDown(1, Open + 110000);
        run.MemberDown(2, Open + 120000);
        Finish(run, states, Boss::Azil, 121000, false);
        run.AzilEvaded({}, Open + 121000);
    });
    CHECK_EQ(partyDead, std::string("0"));
    std::string const cameBack = evades([](Run& run, States& states) {
        Engage(run, states, Boss::Azil, 100000);
        run.MemberDown(1, Open + 110000);
        run.Entered(1, 84, false);  // released: in again as a ghost
        run.MemberUp(1);
        run.Entered(1, 84);  // and in again alive
        run.MemberDown(2, Open + 130000);
        Finish(run, states, Boss::Azil, 131000, false);
        run.AzilEvaded({ 1 }, Open + 131000);
    });
    CHECK_EQ(cameBack, std::string("0"));
    std::string const deadBefore = evades([](Run& run, States& states) {
        run.MemberDown(1, Open + 90000);
        Engage(run, states, Boss::Azil, 100000);
        run.MemberUp(1);  // dead at her engage, back during the fight
        run.MemberDown(2, Open + 130000);
        Finish(run, states, Boss::Azil, 131000, false);
        run.AzilEvaded({ 1 }, Open + 131000);
    });
    CHECK_EQ(deadBefore, std::string("0"));
    std::string const stranger = evades([](Run& run, States& states) {
        Engage(run, states, Boss::Azil, 100000);
        run.MemberDown(1, Open + 110000);
        run.MemberDown(2, Open + 120000);
        Finish(run, states, Boss::Azil, 121000, false);
        run.AzilEvaded({ 901 }, Open + 121000);  // no member of this run
    });
    CHECK_EQ(stranger, std::string("0"));
    std::string const unengaged = evades([](Run& run, States&) { run.AzilEvaded({ 1, 2 }, Open + 50000); });
    CHECK_EQ(unengaged, std::string("0"));
}

DOJO_TEST(StonecoreRunCountsOnlyTheLastGroupsPartyKills)
{
    // last_group_party_kills is Millhouse's last group, formation 5403075's nine; the route has to kill the entrance's.
    auto const kills = [](uint32_t first, uint32_t last) {
        Run run(7, Open);
        States const states = Calm();
        run.BossStates(states, Open);
        for (Member const& m : GoneMembers)
            if (m.guid >= first && m.guid <= last)
                run.PartyKill(m.entry, m.guid);
        std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 100000);
        return closing.empty() ? std::string("<none>") : Fields(closing.back())["last_group_party_kills"];
    };
    CHECK_EQ(kills(5403075, 5403083), std::string("9"));
    CHECK_EQ(kills(5403001, 5403006), std::string("0"));

    Run watched(8, Open);  // M1 still watches all 14
    watched.IntroSent(Intro::Corborus, 0, Open + 60000);
    for (Member const& m : GoneMembers)
        CHECK(watched.PartyDamage(m.entry, m.guid, Open + 61000).has_value());
}

DOJO_TEST(StonecoreRunWritesM1AndTheSplashWatch)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    CHECK_EQ(Txt(run.PartyDamage(43391, 5403001, Open + 50000)), std::string("<none>"));  // nothing sent yet
    run.IntroSent(Intro::Corborus, 0, Open + 60000);
    run.IntroSent(Intro::Corborus, 0, Open + 65000);  // a re-send keeps the first
    CHECK_EQ(Txt(run.PartyDamage(43430, 5403006, Open + 62000)), std::string("dojo_sc_m1 entry=43430 ms=2000"));
    CHECK_EQ(Txt(run.PartyDamage(43430, 5403006, Open + 63000)), std::string("<none>"));  // that creature's first only
    CHECK_EQ(Txt(run.PartyDamage(42696, 5403003, Open + 70000)), std::string("dojo_sc_m1 entry=42696 ms=10000"));
    CHECK_EQ(Txt(run.PartyDamage(43537, 5403002, Open + 70001)), std::string("<none>"));  // past 10 s
    CHECK_EQ(Txt(run.PartyDamage(42428, 5403400, Open + 61000)), std::string("<none>"));  // not of the 14
    run.PartyDamage(Azil, 5403500, Open + 800000);  // no pack member engaged yet
    run.FollowerEngaged(5403363, Open + 810000);
    run.PartyDamage(Azil, 5403500, Open + 811000);
    run.PartyDamage(Azil, 5403500, Open + 812000);
    Engage(run, states, Boss::Azil, 900000);
    run.PartyDamage(Azil, 5403500, Open + 901000);  // after her engage
    run.PartyKill(43430, 5403075);
    run.PartyKill(43430, 5403006);  // the entrance's group, which the route has to kill
    run.PartyKill(42696, 5403500);  // its entry, but not one of the last group
    run.PartyKill(42428, 5403077);  // one of the last group's guids, another entry
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 1000000);
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    std::map<std::string, std::string> f = Fields(closing.back());
    CHECK_EQ(f["azil_pre_engage_hits"], std::string("2"));
    CHECK_EQ(f["last_group_party_kills"], std::string("1"));
}

DOJO_TEST(StonecoreRunSummonsAreOneSampleFiveSecondsAfterEachDone)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    Engage(run, states, Boss::Corborus, 100000);
    run.Summons({ 43917 }, Open + 200000);  // no done yet
    Finish(run, states, Boss::Corborus, 300000);
    run.Summons({ 43917, 43743, 43917 }, Open + 304800);  // too early
    run.Summons({ 43917, 42499 }, Open + 305000);         // the sample: a borer (the well is Azil's)
    run.Summons({ 43917, 43743, 43917 }, Open + 306000);  // one sample only
    Engage(run, states, Boss::Slabhide, 400000);
    Finish(run, states, Boss::Slabhide, 600000);
    run.Summons({ 43242, 43159, 43357, 43242, 42355 }, Open + 605200);
    Engage(run, states, Boss::Azil, 900000);
    run.AzilLanded(Open + 1000000);
    Finish(run, states, Boss::Azil, 1100000);
    run.Summons({ 42428, 42499 }, Open + 1104800);
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 1104900);  // before Azil's sample
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    std::map<std::string, std::string> f = Fields(closing.back());
    CHECK_EQ(f["summons_alive_5s_corborus"], std::string("1"));
    CHECK_EQ(f["summons_alive_5s_slabhide"], std::string("4"));
    CHECK_EQ(f["summons_alive_5s_azil"], std::string("na"));
}

DOJO_TEST(StonecoreRunKeepsTheMostFollowersAndWellsAliveInAzilsKillPull)
{
    // Gate rule H: the samples C5 reads 5 s after her kill, shown above 0 for the same entries in the same pull.
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    run.Summons({ 42428, 42428, 42428, 42499, 42499, 42499 }, Open + 50000);  // before her engage
    Engage(run, states, Boss::Azil, 100000);
    run.Summons({ 42428, 42428, 42428, 42428, 42499, 42499 }, Open + 110000);
    Finish(run, states, Boss::Azil, 150000, false);  // the wipe's are not the kill's
    Engage(run, states, Boss::Azil, 200000);
    run.Summons({ 42428, 42499, 42355, 43917 }, Open + 210000);
    run.Summons({ 42499, 42428, 42499, 42428, 42428 }, Open + 210200);
    run.Summons({ 42428 }, Open + 210400);  // the most, not the last
    Finish(run, states, Boss::Azil, 300000);
    run.Summons({ 42428, 42428, 42428, 42428, 42428, 42499, 42499, 42499 }, Open + 300200);  // after the kill
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 400000);
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    std::map<std::string, std::string> f = Fields(closing.back());
    CHECK_EQ(f["azil_followers_max"], std::string("3"));
    CHECK_EQ(f["azil_wells_max"], std::string("2"));

    Run none(8, Open);  // a kill that saw none reads 0, a pull without a kill na
    States other = Calm();
    none.BossStates(other, Open);
    Engage(none, other, Boss::Azil, 100000);
    none.Summons({ 42355 }, Open + 110000);
    Finish(none, other, Boss::Azil, 200000);
    std::vector<std::string> const shut = none.Close(other, {}, {}, Open + 300000);
    CHECK(!shut.empty());
    if (!shut.empty())
    {
        std::map<std::string, std::string> g = Fields(shut.back());
        CHECK_EQ(g["azil_followers_max"], std::string("0"));
        CHECK_EQ(g["azil_wells_max"], std::string("0"));
    }
    Run lost(9, Open);
    States wiped = Calm();
    lost.BossStates(wiped, Open);
    Engage(lost, wiped, Boss::Azil, 100000);
    lost.Summons({ 42428, 42499 }, Open + 110000);
    Finish(lost, wiped, Boss::Azil, 200000, false);
    std::vector<std::string> const over = lost.Close(wiped, {}, {}, Open + 300000);
    CHECK(!over.empty());
    if (!over.empty())
    {
        std::map<std::string, std::string> h = Fields(over.back());
        CHECK_EQ(h["azil_followers_max"], std::string("na"));
        CHECK_EQ(h["azil_wells_max"], std::string("na"));
    }
    Run blind(10, Open);  // a kill pull between two samples saw nothing: na, not that there were none
    States quick = Calm();
    blind.BossStates(quick, Open);
    blind.Summons({ 42428, 42499 }, Open + 99900);
    Engage(blind, quick, Boss::Azil, 100000);
    Finish(blind, quick, Boss::Azil, 100100);
    blind.Summons({ 42428, 42499 }, Open + 100200);
    std::vector<std::string> const ended = blind.Close(quick, {}, {}, Open + 300000);
    CHECK(!ended.empty());
    if (!ended.empty())
    {
        std::map<std::string, std::string> b = Fields(ended.back());
        CHECK_EQ(b["azil_followers_max"], std::string("na"));
        CHECK_EQ(b["azil_wells_max"], std::string("na"));
        CHECK_EQ(b["azil_grips"], std::string("0"));  // counted by its casts, not by the samples
    }
}

DOJO_TEST(StonecoreRunReadsTheSummonsDueAtItsClose)
{
    // Azil dies at 1100000 with one follower left at the last sample: what the mech line says after a close at `close`.
    auto left = [](uint64_t lastSample, uint64_t close, std::optional<std::vector<uint32_t>> const& alive)
    {
        Run run(7, Open);
        States states = Calm();
        run.BossStates(states, Open);
        Engage(run, states, Boss::Azil, 900000);
        run.AzilLanded(Open + 1000000);
        Finish(run, states, Boss::Azil, 1100000);
        run.Summons({ 42428 }, Open + lastSample);
        std::vector<std::string> const closing = run.Close(states, {}, alive, Open + close);
        return closing.empty() ? std::string("<none>") : Fields(closing.back())["summons_alive_5s_azil"];
    };
    std::vector<uint32_t> const two = { 42428, 42499 };
    CHECK_EQ(left(1104900, 1105000, two), std::string("2"));  // due since the last sample
    CHECK_EQ(left(1104900, 1104999, two), std::string("na"));
    CHECK_EQ(left(1105000, 1105200, two), std::string("1"));  // the sample has read it
    CHECK_EQ(left(1104900, 1105000, std::nullopt), std::string("na"));  // a map that unloads: nothing to read
}

DOJO_TEST(StonecoreRunCountsTheSummonsSeenInTheirBossKillPull)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    run.SummonSeen(43917, Open + 50000);  // before his engage
    Engage(run, states, Boss::Corborus, 100000);
    run.SummonSeen(43917, Open + 110000);
    Finish(run, states, Boss::Corborus, 150000, false);  // the wipe's borer is not the kill's
    Engage(run, states, Boss::Corborus, 200000);
    run.SummonSeen(43917, Open + 210000);
    run.SummonSeen(43917, Open + 210000);
    run.SummonSeen(43743, Open + 220000);  // his charge stalker is no borer
    run.SummonSeen(43159, Open + 230000);  // Slabhide is not engaged
    Finish(run, states, Boss::Corborus, 300000);
    run.SummonSeen(43917, Open + 301000);  // after the kill
    Engage(run, states, Boss::Slabhide, 400000);
    for (uint64_t ms : { 410000, 411000, 412000 })
        run.SummonSeen(43159, Open + ms);
    run.SummonSeen(43357, Open + 413000);  // her other stalactite creature is not the trigger
    run.SummonSeen(43242, Open + 414000);  // nor is a Lava Fissure
    run.SummonSeen(43917, Open + 415000);  // a borer left over from his fight
    Finish(run, states, Boss::Slabhide, 600000);
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 700000);
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    std::map<std::string, std::string> f = Fields(closing.back());
    CHECK_EQ(f["corb_borers"], std::string("2"));
    CHECK_EQ(f["slab_stalactites"], std::string("3"));

    Run none(8, Open);  // a kill that saw none reads 0, a boss without a kill na
    States other = Calm();
    none.BossStates(other, Open);
    Engage(none, other, Boss::Corborus, 100000);
    Finish(none, other, Boss::Corborus, 200000);
    std::vector<std::string> const shut = none.Close(other, {}, {}, Open + 300000);
    CHECK(!shut.empty());
    if (shut.empty())
        return;
    std::map<std::string, std::string> g = Fields(shut.back());
    CHECK_EQ(g["corb_borers"], std::string("0"));
    CHECK_EQ(g["slab_stalactites"], std::string("na"));
}

DOJO_TEST(StonecoreRunDeadbandSumsMembersInItAfterEachGroundSlam)
{
    Run run(7, Open);
    States states = Calm();
    run.BossStates(states, Open);
    auto const band = [](uint32_t number, bool in) {
        MemberSample m = In(number, {});
        m.deadband = in;
        return m;
    };
    Engage(run, states, Boss::Ozruk, 700000);
    run.Sample({}, { band(1, true) }, Open + 710000);  // no slam yet
    run.CastStarted(Ozruk, 78903, Open + 718500);
    run.CastDone(Ozruk, 78903, Open + 720000);
    // r1 M-3: each sample in the window counts the real time since the sample before it (from the slam's end at the
    // earliest), never a flat SampleMs: a sample waits for a whole world pass, so its interval runs past 200 ms.
    for (uint64_t t = 720300; t <= 725400; t += 300)
    {
        std::vector<MemberSample> members = { band(1, true) };
        if (t <= 720600)
        {
            members.push_back(band(2, true));
            members.push_back(band(3, false));
        }
        run.Sample({}, members, Open + t);  // member 1 to 724800, 5 s after the end; 725100 is past
    }
    run.Sample({}, { band(4, true) }, Open + 739800);  // the next slam not ended yet: in no window
    run.CastDone(Ozruk, 78903, Open + 740000);
    run.Sample({}, { band(4, true) }, Open + 740300);
    Finish(run, states, Boss::Ozruk, 800000);
    std::vector<std::string> const closing = run.Close(states, {}, {}, Open + 900000);
    CHECK(!closing.empty());
    if (closing.empty())
        return;
    CHECK_EQ(Fields(closing.back())["deadband_s"], std::string("5.70"));  // 4.80 + 0.60 + 0.30
}

namespace
{
CreatureDeath Death(uint32_t entry, bool recipient = true, bool elite = false, std::vector<uint32_t> items = {},
                    uint32_t copper = 0, bool xp = true)
{
    CreatureDeath d;
    d.entry = entry;
    d.recipient = recipient;
    d.elite = elite;
    d.items = std::move(items);
    d.copper = copper;
    d.xp = xp;
    return d;
}

std::vector<std::string> Tagged(std::vector<std::string> const& lines, std::string const& tag)
{
    std::vector<std::string> out;
    for (std::string const& line : lines)
        if (line.rfind(tag + " ", 0) == 0)
            out.push_back(line);
    return out;
}
}  // namespace

DOJO_TEST(StonecoreRunNumbersMembersAndWritesTheirXpAtTheClose)
{
    Run run(7, Open);
    run.Entered(101, 83);
    run.Entered(102, 83);
    run.Entered(101, 84);         // a return: the first level stands
    run.Entered(103, 83, false);  // in as a ghost: down
    CHECK_EQ(Num(run.Number(102)), std::string("2"));
    CHECK_EQ(Num(run.Number(999)), std::string("<none>"));
    run.KillRate(101, 0.28);
    run.XpGained(101, 1000);
    run.KillRate(102, 0.56);
    run.XpGained(102, 1000);
    run.XpGained(101, 300);  // no rate told: gained, not gained5
    run.XpGained(999, 50);   // not a member
    run.Died(Death(42696));  // paying: member 3 is down
    run.MemberDown(102, Open + 5000);
    run.Died(Death(42696));
    run.MemberUp(102);
    run.Died(Death(42696, false));                    // nobody's kill
    run.Died(Death(42696, true, false, {}, 0, false));  // no XP
    std::vector<std::string> const closing = run.Close(Calm(), {}, {}, Open + 100000);
    CHECK_EQ(Lines(Tagged(closing, "dojo_sc_xp")),
             std::string("dojo_sc_xp member=1 level=83 gained=1300 gained5=1000 dead_kills=0 paying_kills=2\n"
                         "dojo_sc_xp member=2 level=83 gained=1000 gained5=500 dead_kills=1 paying_kills=2\n"
                         "dojo_sc_xp member=3 level=83 gained=0 gained5=0 dead_kills=2 paying_kills=2\n"));
    CHECK(!closing.empty() && closing.back().rfind("dojo_sc_mech ", 0) == 0);
}

DOJO_TEST(StonecoreRunWritesBossLootAtTheCloseAndEliteGoldAtTheDeath)
{
    Run run(7, Open);
    CHECK_EQ(Txt(run.Died(Death(43430, true, true, { 55000 }, 12345))),
             std::string("dojo_sc_gold entry=43430 summon=0 copper=12345 items=55000"));
    CreatureDeath imp = Death(43014, true, true);  // r1 I-6: an elite summon, no gold by design, marked for the judge
    imp.summon = true;
    CHECK_EQ(Txt(run.Died(imp)), std::string("dojo_sc_gold entry=43014 summon=1 copper=0 items="));
    CHECK_EQ(Txt(run.Died(Death(42428, true, false, {}, 50))), std::string("<none>"));   // not elite
    CHECK_EQ(Txt(run.Died(Death(43430, false, true, {}, 0))), std::string("<none>"));    // not the party's
    run.Credited(43438, 5);
    CHECK_EQ(Txt(run.Died(Death(43438, true, true, { 55777, 55778 }, 9000))), std::string("<none>"));  // at the close
    CHECK_EQ(Txt(run.Died(Death(43214, true, true, { 55790 }))), std::string("<none>"));
    run.Credited(43214, 4);  // after its death: still its credit
    run.Credited(12345, 5);  // not a boss
    run.Died(Death(42188, true, true));  // no credit: 0
    run.Died(Death(43438, true, true, { 1 }));  // a second death keeps the first loot
    std::vector<std::string> const closing = run.Close(Calm(), {}, {}, Open + 100000);
    CHECK_EQ(Lines(Tagged(closing, "dojo_sc_loot")),
             std::string("dojo_sc_loot boss=corborus items=55777,55778 credit=5\n"
                         "dojo_sc_loot boss=slabhide items=55790 credit=4\n"
                         "dojo_sc_loot boss=ozruk items= credit=0\n"));
}

DOJO_TEST(StonecoreMoveWordIsTheJudgesWord)
{
    CHECK_EQ(MoveWord("move out of enemy contact"), std::string("move_out_of_enemy_contact"));
    CHECK_EQ(MoveWord("Flee"), std::string("flee"));
    CHECK_EQ(MoveWord("2 avoid-aoe"), std::string("avoid_aoe"));
    CHECK_EQ(MoveWord("follow"), std::string("follow"));
    CHECK_EQ(MoveWord(""), std::string("unknown"));
    CHECK_EQ(MoveWord(" 42 "), std::string("unknown"));
    ReentryWatch w;
    InHazard const fissure{ Hazard::Fissure, 9 };
    w.Sample({ In(1, { fissure }) }, 1000);
    w.Sample({ In(1, {}) }, 1200);
    CHECK_EQ(Lines(w.Sample({ In(1, { fissure }, "move out of enemy contact") }, 1400)),
             std::string("dojo_sc_reentry boss=slabhide victim=1 role=dps hazard=fissure out_ms=400 "
                         "move=move_out_of_enemy_contact\n"));
}

DOJO_TEST(StonecoreLastExecutedIsTheTrailsLastOkAction)
{
    CHECK_EQ(LastExecuted("|--- AI Tick ---|A:follow - OK|A:attack - FAILED|--- AI Tick ---|A:move out of enemy contact"
                          " - OK|A:melee - IMPOSSIBLE"),
             std::string("move out of enemy contact"));
    CHECK_EQ(LastExecuted("|A:flee - PREREQ|A:follow - USELESS"), std::string(""));
    CHECK_EQ(LastExecuted(""), std::string(""));
    CHECK_EQ(LastExecuted("|A:avoid aoe - OK"), std::string("avoid aoe"));
    CHECK_EQ(MoveWord(LastExecuted("|A:avoid aoe - OK|no actions executed")), std::string("avoid_aoe"));
}
