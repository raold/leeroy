// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Vortex Pinnacle stimuli's pure parts (Task 9, task9-stim-design.md): the command and its refusals, each plan, and
// each decision at its bounds.

#include "DojoVortexPinnacleStim.h"
#include "TestHarness.h"

#include <cmath>
#include <limits>
#include <optional>
#include <string>
#include <vector>

using namespace Dojo::VortexPinnacleStim;

namespace
{
std::string Txt(std::optional<uint32_t> const& value) { return value ? std::to_string(*value) : std::string("none"); }

std::string Refusal(std::string const& args)
{
    Parsed const parsed = ParseStart(args);
    return parsed.start ? std::string("started") : parsed.refusal;
}

std::string Plan(std::string const& args)
{
    Parsed const parsed = ParseStart(args);
    if (!parsed.start)
        return parsed.refusal;
    std::string out;
    for (PlanStep const& step : PlanOf(*parsed.start))
        out += (out.empty() ? "" : " ") + StepWord(step);
    return out;
}

std::string Back(ReturnWatch const& watch)
{
    Dojo::VortexPinnacle::WipeStim line;
    watch.ReadInto(line);
    return Txt(line.backMs) + " " + (line.backDist ? std::to_string(int(*line.backDist)) : std::string("none")) +
           (line.attackable ? " attackable " : " no ") + std::to_string(line.summonAliveBeforeMax) + " " +
           std::to_string(line.aliveMax);
}

std::string Followed(FollowWatch const& watch, uint32_t boxBots = 1)
{
    Dojo::VortexPinnacle::FollowersStim const line = watch.Line(boxBots);
    return std::to_string(line.members) + " " + std::to_string(line.boxBots) + " " + std::to_string(line.firstPorts) +
           " " + std::to_string(line.firstMoves) + " " + std::to_string(line.onB) + " " + Txt(line.lastMs);
}
}

DOJO_TEST(VortexPinnacleStimReadsItsCommand)
{
    Parsed const kill = ParseStart("quickkill vp-1 altairus");
    CHECK(kill.start.has_value());
    if (kill.start)
    {
        CHECK_EQ(std::string(KindName(kill.start->kind)), std::string("quickkill"));
        CHECK_EQ(kill.start->token, std::string("vp-1"));
        CHECK(kill.start->boss == Boss::Altairus);
    }
    Parsed const back = ParseStart("restart vp-2 41 1,12,1,0,5404009,5404003");
    CHECK(back.start.has_value());
    if (back.start)
    {
        CHECK_EQ(back.start->instance, uint32_t(41));
        CHECK(back.start->carry.point == Boss::Altairus);
        CHECK_EQ(back.start->carry.alive, uint32_t(12));
        CHECK_EQ(back.start->carry.dead.size(), std::size_t(2));
    }
    for (char const* good : { "wipe t asaad", "restart-prep t ertan", "restart-prep t altairus", "box t", "gale t",
                              "followers t" })
        CHECK_EQ(Refusal(good), std::string("started"));
}

DOJO_TEST(VortexPinnacleStimRefusesWhatItCannotRun)
{
    CHECK_EQ(Refusal(""), std::string("unknown_stimulus"));
    CHECK_EQ(Refusal("reentry t"), std::string("unknown_stimulus"));  // S9 waits for the route
    CHECK_EQ(Refusal("box"), std::string("invalid_token"));
    CHECK_EQ(Refusal("box t 6477"), std::string("invalid_arguments"));
    CHECK_EQ(Refusal("wipe t"), std::string("invalid_arguments"));
    CHECK_EQ(Refusal("wipe t ozruk"), std::string("unknown_boss"));
    CHECK_EQ(Refusal("restart-prep t asaad"), std::string("unknown_point"));  // no leg opens after him
    CHECK_EQ(Refusal("restart t 41"), std::string("invalid_arguments"));
    CHECK_EQ(Refusal("restart t 0 0,1,0,0,7"), std::string("invalid_instance"));
    CHECK_EQ(Refusal("restart t 41 0,1,0"), std::string("invalid_carry"));
}

DOJO_TEST(VortexPinnacleStimCarriesItsCountsOverTheRestart)
{
    Carry carry;
    carry.point = Boss::Altairus;
    carry.alive = 12;
    carry.lateDead = 1;
    carry.dead = { 5404003, 5404009 };
    CHECK_EQ(FormatCarry(carry), std::string("1,12,1,0,5404003,5404009"));
    std::optional<Carry> const read = ParseCarry("1,12,1,0,5404003,5404009");
    CHECK(read.has_value());
    if (read)
        CHECK_EQ(FormatCarry(*read), std::string("1,12,1,0,5404003,5404009"));
    CHECK(ParseCarry("0,3,0,0").has_value());  // nobody died: a floor of the judge's, not a malformed word
    for (char const* bad : { "", "0", "0,1,0", "2,1,0,0", "0,1,0,0,", "0,,0,0", "0,1,0,0,7,7", "0,1,2,0,7", "0,1,1,2,7",
                             "0,1,0,0,x", "0,1,0,0,99999999999", "0,-1,0,0", " 0,1,0,0" })
        CHECK(!ParseCarry(bad).has_value());
}

DOJO_TEST(VortexPinnacleStimPlansEachStimulus)
{
    CHECK_EQ(Plan("quickkill t ertan"), std::string("quickkill-ertan"));
    CHECK_EQ(Plan("quickkill t asaad"), std::string("clear-ertan clear-altairus quickkill-asaad"));
    CHECK_EQ(Plan("wipe t altairus"), std::string("clear-ertan wipe-altairus"));
    CHECK_EQ(Plan("restart-prep t ertan"), std::string("trash-ertan clear-ertan late-ertan logout"));
    CHECK_EQ(Plan("restart-prep t altairus"),
             std::string("clear-ertan trash-altairus clear-altairus late-altairus logout"));
    CHECK_EQ(Plan("restart t 41 0,1,0,0,7"), std::string("read leg"));
    CHECK_EQ(Plan("box t"), std::string("clear-ertan clear-altairus party client-6477 client-6652 client-6663 "
                                        "poll-6477 poll-6652 poll-6663"));
    CHECK_EQ(Plan("gale t"), std::string("clear-ertan party spots"));
    CHECK_EQ(Plan("followers t"), std::string("party blocked clear-ertan follow"));
}

DOJO_TEST(VortexPinnacleStimKillsOnTheFirstTickTheListIsHeld)
{
    CHECK(HoldsList(Boss::Ertan, { 86292 }));
    CHECK(!HoldsList(Boss::Ertan, {}));
    CHECK(HoldsList(Boss::Altairus, { 88350, 88282 }));
    CHECK(HoldsList(Boss::Altairus, { 88286, 88350 }));
    CHECK(!HoldsList(Boss::Altairus, { 88282, 88286 }));  // no Safe Area
    CHECK(!HoldsList(Boss::Altairus, { 88350 }));
    CHECK(HoldsList(Boss::Asaad, { 87474 }));
    CHECK(!HoldsList(Boss::Asaad, { 86292 }));  // another boss's
    CHECK_EQ(ListedAuras(Boss::Altairus).size(), std::size_t(3));

    CHECK(QuickKillDue(Boss::Ertan, { 86292 }, 1));
    CHECK(!QuickKillDue(Boss::Ertan, {}, 59999));
    CHECK(QuickKillDue(Boss::Ertan, {}, 60000));  // its line is owed all the same
}

DOJO_TEST(VortexPinnacleStimWipesAsaadInsideASupremacyThatHit)
{
    CHECK(!WipeDue(Boss::Ertan, 19999, false, 0));
    CHECK(WipeDue(Boss::Ertan, 20000, false, 0));
    CHECK(WipeDue(Boss::Altairus, 20000, false, 0));
    CHECK(WipeDue(Boss::Asaad, 20000, true, 1));
    CHECK(!WipeDue(Boss::Asaad, 19999, true, 1));
    CHECK(!WipeDue(Boss::Asaad, 89999, true, 0));
    CHECK(!WipeDue(Boss::Asaad, 89999, false, 3));
    CHECK(WipeDue(Boss::Asaad, 90000, false, 0));
}

DOJO_TEST(VortexPinnacleStimReadsTheBosssReturn)
{
    ReturnWatch watch;
    watch.Sample(1, 0.0f, true, 100);  // the old one, not yet gone, is no return
    CHECK_EQ(Back(watch), std::string("none none no 0 1"));
    watch.Sample(0, std::nullopt, false, 200);
    watch.Added(0);
    watch.Sample(1, 3.0f, true, 30100);
    watch.Sample(1, 44.0f, false, 31000);  // read at his return only
    CHECK_EQ(Back(watch), std::string("30100 3 attackable 0 1"));
    watch.Added(1);
    watch.Sample(2, 0.0f, true, 32000);
    watch.Sample(1, 0.0f, true, 33000);
    CHECK_EQ(Back(watch), std::string("30100 3 attackable 1 2"));

    ReturnWatch never;
    never.Sample(0, std::nullopt, false, 60000);
    CHECK_EQ(Back(never), std::string("none none no 0 0"));
}

DOJO_TEST(VortexPinnacleStimPicksItsTrashAndCountsWhoStandsAgain)
{
    std::vector<GroupCreature> const group = { { 12, 45915, true }, { 3, 45932, true }, { 5, 45981, true },
                                               { 7, 45912, false }, { 9, 45912, true } };
    CHECK_EQ(Txt(TrashPick(group)), std::string("9"));  // 3 and 5 are the stars', 7 is dead
    CHECK_EQ(Txt(TrashPick({ { 3, 45932, true }, { 7, 45912, false } })), std::string("none"));
    CHECK_EQ(TrashUp({ 7, 9, 12 }, group), uint32_t(2));
    CHECK_EQ(TrashUp({ 7, 44 }, group), uint32_t(0));  // one missing from the world does not stand
}

DOJO_TEST(VortexPinnacleStimPutsItsBotWhereAGaleThrowsItOff)
{
    // A platform 40 by 20 yd with the gale in its middle: the way off is shortest to the north and south.
    std::vector<Spot> const hull = { { 0.0f, 0.0f }, { 40.0f, 0.0f }, { 40.0f, 20.0f }, { 0.0f, 20.0f } };
    std::vector<Spot> const spots = GaleSpots({ 20.0f, 10.0f }, 16.0f, hull);
    CHECK_EQ(spots.size(), GaleSpotsMax);
    if (spots.size() == GaleSpotsMax)
    {
        CHECK(std::fabs(spots[0].x - 20.0f) < 0.01f);
        CHECK(std::fabs(std::fabs(spots[0].y - 10.0f) - 8.0f) < 0.01f);
        CHECK(std::fabs(spots[1].x - 20.0f) < 0.01f);  // the other side, not a neighbour of the first
    }
    for (std::size_t i = 0; i < spots.size(); ++i)
    {
        CHECK(spots[i].x >= 0.0f && spots[i].x <= 40.0f && spots[i].y >= 0.0f && spots[i].y <= 20.0f);
        for (std::size_t j = 0; j < i; ++j)
            CHECK(std::hypot(spots[i].x - spots[j].x, spots[i].y - spots[j].y) >= GaleSpotsApart);
    }
    // By the edge, only the side with a floor.
    for (Spot const& spot : GaleSpots({ 20.0f, 1.0f }, 16.0f, hull))
        CHECK(spot.y >= 0.0f);
    CHECK(GaleSpots({ 20.0f, 10.0f }, 16.0f, {}).empty());
    CHECK(GaleSpots({ 200.0f, 10.0f }, 16.0f, hull).empty());
}

DOJO_TEST(VortexPinnacleStimTimesACatchFromItsPlacement)
{
    CHECK_EQ(Txt(CaughtMs(10000, 10450, 0)), std::string("450"));
    CHECK_EQ(Txt(CaughtMs(10000, 10600, 150)), std::string("450"));
    CHECK_EQ(Txt(CaughtMs(10000, 10000, 0)), std::string("0"));     // inside the trigger's own call
    CHECK_EQ(Txt(CaughtMs(10000, 10600, 601)), std::string("none"));  // the placement before's
    CHECK_EQ(Txt(CaughtMs(10000, 10600, std::numeric_limits<uint32_t>::max())), std::string("none"));
}

DOJO_TEST(VortexPinnacleStimPlacesItsBotRightAfterAPoll)
{
    CHECK(PlaceNow(std::nullopt, 1234, 0));
    CHECK(PlaceNow(10000, 11500, 0));
    CHECK(PlaceNow(10000, 11649, 0));
    CHECK(!PlaceNow(10000, 11650, 0));
    CHECK(!PlaceNow(10000, 11999, 0));
    CHECK(!PlaceNow(10000, 11999, 1999));
    CHECK(PlaceNow(10000, 11999, 2000));  // ticks too coarse for the gap
}

DOJO_TEST(VortexPinnacleStimWatchesTheLegToAltairus)
{
    FollowWatch watch(1, { 2, 3, 4, 5 });
    std::vector<MemberAt> at = { { 1, Island::A }, { 2, Island::A }, { 3, std::nullopt }, { 4, Island::A },
                                 { 5, Island::A } };
    watch.Sample(at, 1000);
    CHECK_EQ(Followed(watch, 2), std::string("4 2 0 0 0 none"));
    watch.Opened(20000);
    watch.Ported(1);  // the open leg's teleports are none of the first try's
    at[1].on = at[2].on = at[3].on = Island::B;
    watch.Sample(at, 24000);
    CHECK(!watch.AllOver());
    CHECK_EQ(Followed(watch), std::string("4 1 0 0 3 none"));
    at[1].on = std::nullopt;  // he was there
    at[4].on = Island::B;
    watch.Sample(at, 31000);
    CHECK(watch.AllOver());
    CHECK_EQ(Followed(watch), std::string("4 1 0 0 4 11000"));
}

DOJO_TEST(VortexPinnacleStimSeesWhoCrossedTooEarly)
{
    FollowWatch watch(1, { 2, 3, 4, 5 });
    watch.Ported(1);
    watch.Ported(1);
    watch.Ported(3);
    watch.Sample({ { 1, Island::B }, { 2, Island::A }, { 3, Island::B } }, 1000);
    watch.Sample({ { 1, Island::A }, { 2, Island::A }, { 3, Island::B } }, 2000);
    CHECK_EQ(Followed(watch), std::string("4 1 2 2 0 none"));  // B before the leg opened is no arrival
    watch.Opened(5000);
    watch.Sample({ { 3, Island::B } }, 6000);
    CHECK_EQ(Followed(watch), std::string("4 1 2 2 1 none"));
}
