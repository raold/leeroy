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

Sample On(uint64_t ms, Spot at, char const* move = "follow")
{
    return { ms, at, true, true, false, move };
}

Sample Off(uint64_t ms, Spot at, char const* move = "avoid_aoe")
{
    return { ms, at, true, false, false, move };
}
}  // namespace

DOJO_TEST(FellIsTwoReadingsOffTheFloorAndThirtyYardsBelowIt)
{
    Watch watch;
    CHECK(!watch.See(On(0, Ledge)));
    CHECK(!watch.See(Off(1000, Under)));  // one reading may be a landing not yet on its floor
    std::optional<Fall> const fall = watch.See(Off(2000, Under));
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
    CHECK(watch.See(Off(2000, Under)).has_value());
    CHECK(!watch.See(Off(3000, Under)));
    CHECK(!watch.See(On(4000, Ledge)));
    watch.See(Off(5000, Under));
    CHECK(watch.See(Off(6000, Under)).has_value());
}

DOJO_TEST(FellTakesOneReadingOfTheDead)
{
    Watch watch;
    watch.See(On(0, Ledge));
    Sample dead = Off(1000, Under);
    dead.alive = false;
    std::optional<Fall> const fall = watch.See(dead);
    CHECK(fall.has_value());
    CHECK(fall->dead);
}

DOJO_TEST(FellIsNotAStepDownAFloorHoldsNorAShortDrop)
{
    Watch watch;
    watch.See(On(0, Ledge));
    Spot const lower{ 150.0f, 930.0f, 120.0f };
    CHECK(!watch.See(Off(1000, { 155.0f, 932.0f, 150.0f })));
    CHECK(!watch.See(On(2000, lower)));  // it landed: that is its floor now
    CHECK(!watch.See(Off(3000, { 150.0f, 930.0f, 90.0f })));
    CHECK(!watch.See(Off(4000, { 150.0f, 930.0f, 90.0f })));  // 30 yd is not more than 30
    CHECK(watch.See(Off(5000, { 150.0f, 930.0f, 89.9f })).has_value() == false);
    CHECK(watch.See(Off(6000, { 150.0f, 930.0f, 89.9f })).has_value());
}

DOJO_TEST(FellIgnoresWhoeverIsCarried)
{
    // Flying, swimming, on a transport or in the middle of a teleport: Chains of Woe, an elevator, a slipstream.
    Watch watch;
    watch.See(On(0, Ledge));
    Sample carried = Off(1000, Under);
    carried.carried = true;
    CHECK(!watch.See(carried));
    carried.ms = 2000;
    CHECK(!watch.See(carried));
    CHECK(!watch.See(Off(3000, Under)));  // let go: the first reading of its own
    CHECK(watch.See(Off(4000, Under)).has_value());
}

DOJO_TEST(FellNeedsAFloorItOnceStoodOn)
{
    Watch watch;
    CHECK(!watch.See(Off(0, Under)));
    CHECK(!watch.See(Off(1000, Under)));
}

DOJO_TEST(FellNamesTheMoveOnTheFloorAndTheFirstOneOffIt)
{
    Watch watch;
    watch.See(On(0, Ledge, "run away from rom'ogg"));
    watch.See(Off(1000, Under, "flee"));
    std::optional<Fall> const fall = watch.See(Off(2000, Under, "follow"));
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
    KillCheck const good{ false, true, true, true, true, true };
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
    c.alive = false;
    CHECK_EQ(Refusal(c), std::string("dead"));
}

DOJO_TEST(KillAtStrikesOnlyWhereItWasPutAndGivesUpAfterTenSeconds)
{
    CHECK(NextStep(true, false, 5.0f, 100) == KillStep::Strike);
    CHECK(NextStep(true, false, 5.1f, 100) == KillStep::Wait);
    CHECK(NextStep(true, true, 0.0f, 100) == KillStep::Wait);  // a bot answers a near teleport on its own next update
    CHECK(NextStep(true, false, 5.1f, 10000) == KillStep::Late);
    CHECK(NextStep(false, false, 0.0f, 100) == KillStep::Gone);
}
