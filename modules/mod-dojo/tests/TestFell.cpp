// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoFell.h"
#include "TestHarness.h"

#include <optional>
#include <string>

using namespace Dojo::Fell;

namespace
{
constexpr Spot Ledge{ 167.4f, 934.5f, 191.0f };  // where round 1's wrong order was given
constexpr Spot Under{ 150.4f, 933.7f, -489.1f };

constexpr uint64_t Unix = 1798148200000;

Sample On(uint64_t ms, Spot at, char const* move = "follow")
{
    return { ms, Unix + ms, at, true, true, false, move };
}

Sample Off(uint64_t ms, Spot at, char const* move = "avoid_aoe")
{
    return { ms, Unix + ms, at, true, false, false, move };
}

Spot Down(float yards)
{
    return { Ledge.x, Ledge.y, Ledge.z - yards };
}

// On a floor `yards` below the leader, who stands on the ledge.
Sample Low(uint64_t ms, float yards, char const* move = "melee")
{
    Sample sample = On(ms, Down(yards), move);
    sample.leader = Ledge;
    return sample;
}
}  // namespace

DOJO_TEST(FellIsTwoReadingsOffTheFloorAndThirtyYardsBelowIt)
{
    Watch watch;
    CHECK(!watch.See(On(0, Ledge)).fell);
    CHECK(!watch.See(Off(1000, Under)).fell);  // one reading may be a landing not yet on its floor
    std::optional<Fall> const fall = watch.See(Off(2000, Under)).fell;
    CHECK(fall.has_value());
    CHECK_EQ(fall->offMs, 2000u);
    CHECK_EQ(fall->from.z, Ledge.z);
    CHECK_EQ(fall->at.z, Under.z);
    CHECK(!fall->dead);
}

DOJO_TEST(FellIsWrittenOnceUntilItStandsOnAFloorAgain)
{
    Watch watch;
    watch.See(On(0, Ledge));
    watch.See(Off(1000, Under));
    CHECK(watch.See(Off(2000, Under)).fell.has_value());
    CHECK(!watch.See(Off(3000, Under)).fell);
    CHECK(!watch.See(On(4000, Ledge)).fell);
    watch.See(Off(5000, Under));
    CHECK(watch.See(Off(6000, Under)).fell.has_value());
}

DOJO_TEST(FellTakesOneReadingOfTheDead)
{
    Watch watch;
    watch.See(On(0, Ledge));
    Sample dead = Off(1000, Under);
    dead.alive = false;
    std::optional<Fall> const fall = watch.See(dead).fell;
    CHECK(fall.has_value());
    CHECK(fall->dead);
}

DOJO_TEST(FellIsNotAStepDownAFloorHoldsNorAShortDrop)
{
    Watch watch;
    watch.See(On(0, Ledge));
    Spot const lower{ 150.0f, 930.0f, 120.0f };
    CHECK(!watch.See(Off(1000, { 155.0f, 932.0f, 150.0f })).fell);
    CHECK(!watch.See(On(2000, lower)).fell);  // it landed: that is its floor now
    CHECK(!watch.See(Off(3000, { 150.0f, 930.0f, 90.0f })).fell);
    CHECK(!watch.See(Off(4000, { 150.0f, 930.0f, 90.0f })).fell);  // 30 yd is not more than 30
    CHECK(!watch.See(Off(5000, { 150.0f, 930.0f, 89.9f })).fell);
    CHECK(watch.See(Off(6000, { 150.0f, 930.0f, 89.9f })).fell.has_value());
}

DOJO_TEST(FellIgnoresWhoeverIsCarried)
{
    // Flying, on a transport or in the middle of a teleport: Chains of Woe, an elevator, a slipstream.
    Watch watch;
    watch.See(On(0, Ledge));
    Sample carried = Off(1000, Under);
    carried.carried = true;
    CHECK(!watch.See(carried).fell);
    carried.ms = 2000;
    CHECK(!watch.See(carried).fell);
    CHECK(!watch.See(Off(3000, Under)).fell);  // let go: the first reading of its own
    CHECK(watch.See(Off(4000, Under)).fell.has_value());
}

DOJO_TEST(FellNeedsAFloorItOnceStoodOn)
{
    Watch watch;
    CHECK(!watch.See(Off(0, Under)).fell);
    CHECK(!watch.See(Off(1000, Under)).fell);
}

DOJO_TEST(FellNamesTheMoveOnTheFloorAndTheFirstOneOffIt)
{
    Watch watch;
    watch.See(On(0, Ledge, "run away from rom'ogg"));
    watch.See(Off(1000, Under, "flee"));
    std::optional<Fall> const fall = watch.See(Off(2000, Under, "follow")).fell;
    CHECK(fall.has_value());
    CHECK_EQ(fall->move, std::string("run away from rom'ogg"));
    CHECK_EQ(fall->moveOff, std::string("flee"));
}

DOJO_TEST(FellLineIsKeyValueWithoutASpaceInAValue)
{
    Fall fall;
    fall.at = Under;
    fall.from = Ledge;
    fall.offMs = 2000;
    fall.dead = true;
    fall.move = "run away from Rom'ogg";
    CHECK_EQ(Format(3, 645, 12, fall),
             std::string("dojo_fell instance=3 map=645 player=12 x=150.40 y=933.70 z=-489.10 from_x=167.40 "
                         "from_y=934.50 from_z=191.00 off_ms=2000 dead=1 move=run_away_from_rom_ogg "
                         "move_off=unknown"));
}

DOJO_TEST(UnderIsTwoReadingsMoreThanEightYardsBelowTheFloor)
{
    Watch watch;
    watch.See(On(0, Ledge));
    CHECK(!watch.See(Off(1000, Down(8.0f))).under);  // 8 yd is not more than 8
    CHECK(!watch.See(Off(2000, Down(8.1f))).under);
    Found const found = watch.See(Off(3000, Down(14.0f)));
    CHECK(found.under.has_value());
    CHECK(!found.fell);
    CHECK_EQ(found.under->offMs, 3000u);
    CHECK_EQ(found.under->at.z, Ledge.z - 14.0f);
    CHECK_EQ(found.under->from.z, Ledge.z);
    CHECK(!found.under->dead);
}

DOJO_TEST(UnderTakesOneReadingOfTheDead)
{
    // A member that dies 6 to 30 yd down and stays there: the old mark alone never told.
    Watch watch;
    watch.See(On(0, Ledge));
    Sample dead = Off(1000, Down(9.0f));
    dead.alive = false;
    Found const found = watch.See(dead);
    CHECK(found.under.has_value());
    CHECK(found.under->dead);
    CHECK(!found.fell);
}

DOJO_TEST(UnderIsWrittenOncePerOccasionBesideTheFall)
{
    Watch watch;
    watch.See(On(0, Ledge));
    watch.See(Off(1000, Down(9.0f)));
    CHECK(watch.See(Off(2000, Down(16.0f))).under.has_value());
    CHECK(!watch.See(Off(3000, Down(23.0f))).under);
    CHECK(!watch.See(Off(4000, Down(31.0f))).under);
    Found const deep = watch.See(Off(5000, Down(38.0f)));  // the same sinking passes the second mark: its own line
    CHECK(!deep.under);
    CHECK(deep.fell.has_value());
    watch.See(On(6000, Ledge));
    watch.See(Off(7000, Down(9.0f)));
    CHECK(watch.See(Off(8000, Down(9.0f))).under.has_value());  // back on a floor in between: a new occasion
}

DOJO_TEST(UnderIgnoresWhoeverIsCarried)
{
    Watch watch;
    watch.See(On(0, Ledge));
    watch.See(Off(1000, Down(9.0f)));
    Sample carried = Off(2000, Down(9.0f));
    carried.carried = true;
    CHECK(!watch.See(carried).under);
    CHECK(!watch.See(Off(3000, Down(9.0f))).under);  // let go: the first reading of its own
    CHECK(watch.See(Off(4000, Down(9.0f))).under.has_value());
}

DOJO_TEST(UnderLineNamesTheGroundTheMapDataShows)
{
    Fall fall;
    fall.at = Down(14.0f);
    fall.from = Ledge;
    fall.offMs = 3000;
    fall.move = "follow";
    fall.moveOff = "flee";
    std::string const line = "dojo_under instance=3 map=645 player=12 x=167.40 y=934.50 z=177.00 from_x=167.40 "
                             "from_y=934.50 from_z=191.00 off_ms=3000 dead=0 move=follow move_off=flee ground_z=";
    CHECK_EQ(FormatUnder(3, 645, 12, fall, -488.9f), line + "-488.90");
    CHECK_EQ(FormatUnder(3, 645, 12, fall, std::nullopt), line + "na");
}

DOJO_TEST(LowerIsTwoReadingsInARowMoreThanThreeYardsBelowTheLeader)
{
    LowerWatch watch;
    CHECK(!watch.See(Low(0, 3.0f, "follow")));
    CHECK(!watch.See(Low(1000, 3.0f, "follow")));  // 3 yd is not more than 3
    CHECK(!watch.See(Low(2000, 7.0f, "flee")));
    std::optional<Lower> const low = watch.See(Low(3000, 7.0f));
    CHECK(low.has_value());
    CHECK_EQ(low->fall.at.z, Ledge.z - 7.0f);
    CHECK_EQ(low->fall.from.z, Ledge.z - 3.0f);
    CHECK_EQ(low->fall.offMs, 2000u);
    CHECK_EQ(low->fall.move, std::string("follow"));
    CHECK_EQ(low->fall.moveOff, std::string("flee"));
    CHECK_EQ(low->leader.z, Ledge.z);
}

DOJO_TEST(LowerIsAskedOncePerStay)
{
    LowerWatch watch;
    watch.See(Low(0, 0.0f));
    watch.See(Low(1000, 7.0f));
    CHECK(watch.See(Low(2000, 7.0f)).has_value());
    CHECK(!watch.See(Low(3000, 7.0f)));
    CHECK(!watch.See(Low(60000, 9.5f)));
    watch.See(Low(61000, 1.0f));  // up again: the stay is over
    CHECK(!watch.See(Low(62000, 7.0f)));
    CHECK(watch.See(Low(63000, 7.0f)).has_value());
}

DOJO_TEST(LowerCountsNoReadingThatCannotTell)
{
    Sample const good = Low(2000, 7.0f);
    Sample air = good, dead = good, lost = good, away = good;
    air.onFloor = false;
    dead.alive = false;
    lost.leader = std::nullopt;
    away.leader->x += 40.1f;
    for (Sample const& blind : { air, dead, lost, away })
    {
        LowerWatch watch;
        watch.See(Low(0, 0.0f));
        watch.See(Low(1000, 7.0f));
        CHECK(!watch.See(blind));
        CHECK(!watch.See(Low(3000, 7.0f)));  // the row starts again
        CHECK(watch.See(Low(4000, 7.0f)).has_value());
        CHECK(!watch.See(blind));
        watch.See(Low(5000, 7.0f));
        CHECK(!watch.See(Low(6000, 7.0f)));  // but the stay goes on
    }
    Sample edge = good;
    edge.leader->x += 40.0f;
    LowerWatch watch;
    watch.See(edge);
    CHECK(watch.See(edge).has_value());
}

DOJO_TEST(LowerNamesTheFirstMoveAfterTheUpperFloorEvenInTheAir)
{
    LowerWatch watch;
    watch.See(Low(0, 0.0f, "follow"));
    Sample air = Low(1000, 4.0f, "flee");
    air.onFloor = false;
    watch.See(air);
    watch.See(Low(2000, 7.0f, "melee"));
    std::optional<Lower> const low = watch.See(Low(3000, 7.0f, "heal"));
    CHECK(low.has_value());
    CHECK_EQ(low->fall.from.z, Ledge.z);
    CHECK_EQ(low->fall.offMs, 3000u);
    CHECK_EQ(low->fall.move, std::string("follow"));
    CHECK_EQ(low->fall.moveOff, std::string("flee"));
}

DOJO_TEST(LowerIsANewStayForWhoeverStepsOffTheRamp)
{
    // Up a ramp behind the leader: asked once, there is a way. Then off its edge.
    LowerWatch watch;
    watch.See(Low(0, 0.0f));
    watch.See(Low(1000, 12.0f));
    CHECK(watch.See(Low(2000, 12.0f)).has_value());
    CHECK(!watch.See(Low(3000, 5.0f, "follow")));
    CHECK(!watch.See(Low(4000, 8.0f, "follow")));  // 3 yd back down the ramp
    CHECK(!watch.See(Low(5000, 8.1f, "flee")));    // more than that below the highest place: a new stay
    std::optional<Lower> const low = watch.See(Low(6000, 9.0f));
    CHECK(low.has_value());
    CHECK_EQ(low->fall.from.z, Ledge.z - 8.0f);
    CHECK_EQ(low->fall.move, std::string("follow"));
    CHECK_EQ(low->fall.moveOff, std::string("flee"));
}

DOJO_TEST(LowerIsNotAskedOnTheWayDownASteepRamp)
{
    LowerWatch watch;
    watch.See(Low(0, 0.0f));
    for (uint64_t s = 1; s <= 6; ++s)
        CHECK(!watch.See(Low(s * 1000, 4.0f * static_cast<float>(s))));
    CHECK(watch.See(Low(7000, 24.0f)).has_value());  // it stays down there
}

DOJO_TEST(LowerShowsALeaderWhoWentUpAlone)
{
    LowerWatch watch;
    watch.See(Low(0, 0.0f));
    Sample left = Low(1000, 0.0f);
    left.leader->z += 9.0f;
    CHECK(!watch.See(left));
    std::optional<Lower> const low = watch.See(left);
    CHECK(low.has_value());
    CHECK_EQ(low->fall.from.z, low->fall.at.z);
}

DOJO_TEST(LowerLineNamesTheLeadersPlaceAndThePath)
{
    Lower lower;
    lower.fall.at = Down(14.0f);
    lower.fall.from = Ledge;
    lower.fall.offMs = 2000;
    lower.fall.move = "follow";
    lower.fall.moveOff = "flee";
    lower.leader = { 170.0f, 930.5f, 191.2f };
    CHECK_EQ(FormatLower(3, 645, 12, lower, 4),
             std::string("dojo_lower instance=3 map=645 player=12 x=167.40 y=934.50 z=177.00 from_x=167.40 "
                         "from_y=934.50 from_z=191.00 off_ms=2000 dead=0 move=follow move_off=flee leader_x=170.00 "
                         "leader_y=930.50 leader_z=191.20 path=4"));
}

DOJO_TEST(CoverageCountsTheReadingsAndTheLongestGapBetweenTwo)
{
    Watch watch;
    for (uint64_t const ms : { 0u, 1000u, 2010u, 5210u, 6210u })
        watch.See(On(ms, Ledge));
    Coverage const& seen = watch.Seen();
    CHECK_EQ(seen.readings, 5u);
    CHECK_EQ(seen.gapMs, 3200u);
    CHECK_EQ(seen.blindMs, 3200u);  // a time without any reading is one that could not tell either
    CHECK_EQ(seen.fromUnixMs, Unix);
    CHECK_EQ(seen.toUnixMs, Unix + 6210);
}

DOJO_TEST(CoverageIsBlindWithoutAFloorAndWhileItIsCarried)
{
    Watch never;  // swapped axes, no navmesh, a floor never found: read each second and never able to tell
    for (uint64_t ms = 0; ms <= 60000; ms += 1000)
        never.See(Off(ms, Ledge));
    CHECK_EQ(never.Seen().gapMs, 1000u);
    CHECK_EQ(never.Seen().blindMs, 60000u);

    Watch carried;
    carried.See(On(0, Ledge));
    for (uint64_t ms = 1000; ms <= 4000; ms += 1000)
    {
        Sample sample = Off(ms, Ledge);
        sample.carried = true;
        carried.See(sample);
    }
    CHECK_EQ(carried.Seen().blindMs, 4000u);  // still carried at the last reading
    carried.See(On(5000, Ledge));
    CHECK_EQ(carried.Seen().blindMs, 5000u);

    Watch off;
    off.See(On(0, Ledge));
    for (uint64_t ms = 1000; ms <= 9000; ms += 1000)
        off.See(Off(ms, Down(3.0f)));
    CHECK_EQ(off.Seen().blindMs, 1000u);  // off the floor with a last floor known: that it can tell
}

DOJO_TEST(CoverageLineNamesTheMemberAndItsTimes)
{
    Coverage seen;
    seen.fromUnixMs = Unix;
    seen.toUnixMs = Unix + 477000;
    seen.readings = 470;
    seen.gapMs = 1240;
    seen.blindMs = 2100;
    CHECK_EQ(FormatWatch(3, 645, 12, seen),
             std::string("dojo_fell_watch instance=3 map=645 player=12 from_ms=1798148200000 to_ms=1798148677000 "
                         "readings=470 gap_ms=1240 blind_ms=2100"));
}

DOJO_TEST(FellReadsDetoursAxesTheRightWayRound)
{
    DetourPoint const point = ToDetour(Ledge);  // Detour's x, y, z are the game's y, z, x
    CHECK_EQ(point[0], Ledge.y);
    CHECK_EQ(point[1], Ledge.z);
    CHECK_EQ(point[2], Ledge.x);
    Spot const back = FromDetour(point);
    CHECK_EQ(back.x, Ledge.x);
    CHECK_EQ(back.y, Ledge.y);
    CHECK_EQ(back.z, Ledge.z);
}

DOJO_TEST(FellOnTheFloorIsTheNavmeshCloseBy)
{
    CHECK(OnFloor({ 0.0f, 0.0f, 10.0f }, Spot{ 1.2f, 1.6f, 5.0f }));     // 2 yd aside, 5 yd under
    CHECK(!OnFloor({ 0.0f, 0.0f, 10.0f }, Spot{ 2.1f, 0.0f, 10.0f }));
    CHECK(!OnFloor({ 0.0f, 0.0f, 10.0f }, Spot{ 0.0f, 0.0f, 4.9f }));
    CHECK(!OnFloor({ 0.0f, 0.0f, 10.0f }, Spot{ 0.0f, 0.0f, 15.1f }));
    CHECK(!OnFloor({ 0.0f, 0.0f, 10.0f }, std::nullopt));
}

DOJO_TEST(KillAtRefusesWhatItCannotPutDown)
{
    KillCheck const good{ false, true, true, true, true, true, true, true };
    CHECK_EQ(Refusal(good), std::string());
    KillCheck c = good;
    c.busy = true;
    CHECK_EQ(Refusal(c), std::string("busy"));
    c = good;
    c.spotValid = false;
    CHECK_EQ(Refusal(c), std::string("bad_spot"));
    c = good;
    c.online = false;
    CHECK_EQ(Refusal(c), std::string("no_player"));
    c = good;
    c.bot = false;
    CHECK_EQ(Refusal(c), std::string("not_a_bot"));
    c = good;
    c.dungeon = false;
    CHECK_EQ(Refusal(c), std::string("not_in_a_dungeon"));
    c = good;
    c.named = false;  // another instance than the command's: a mistyped name
    CHECK_EQ(Refusal(c), std::string("another_instance"));
    c = good;
    c.party = false;
    CHECK_EQ(Refusal(c), std::string("no_party"));
    c = good;
    c.alive = false;
    CHECK_EQ(Refusal(c), std::string("dead"));
}

DOJO_TEST(KillAtLineNamesTheRunInEveryState)
{
    std::string const who = "dojo_killat instance=3 map=645 player=12 state=";
    std::string const where = " x=150.40 y=933.70 z=-489.10";
    CHECK_EQ(FormatKill(3, 645, 12, "placing", Under), who + "placing" + where);
    CHECK_EQ(FormatKill(3, 645, 12, "strike", Under), who + "strike" + where);
    CHECK_EQ(FormatKill(3, 645, 12, "failed", Under), who + "failed" + where);
}

DOJO_TEST(KillAtStrikesOnlyWhereItWasPutAndGivesUpAfterTenSeconds)
{
    CHECK(NextStep(true, false, 5.0f, 100) == KillStep::Strike);
    CHECK(NextStep(true, false, 5.1f, 100) == KillStep::Wait);
    CHECK(NextStep(true, true, 0.0f, 100) == KillStep::Wait);  // a bot answers a near teleport on its own next update
    CHECK(NextStep(true, false, 5.1f, 10000) == KillStep::Late);
    CHECK(NextStep(false, false, 0.0f, 100) == KillStep::Gone);
}
