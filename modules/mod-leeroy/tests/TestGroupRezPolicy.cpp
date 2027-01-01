// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyGroupRezPolicy.h"
#include "TestHarness.h"
#include <fstream>
#include <iterator>
#include <string>
using namespace Leeroy::Guild;
namespace
{
constexpr std::uint64_t kRelease = 60000;
GroupRezBody Bot() { GroupRezBody b; b.bot = true; return b; }
GroupRezCandidate Rezzer(std::uint32_t guid, float distance)
{
    GroupRezCandidate c;
    c.guid = guid; c.distance = distance; c.castRange = 30.0f; c.los = distance <= 30.0f;
    c.mana = 20000; c.manaCost = 2781; // Resurrection: 72% of a level 80 priest's base mana
    return c;
}
GroupRezCandidate Dry(std::uint32_t guid, float distance)
{
    auto c = Rezzer(guid, distance);
    c.mana = 1150; // what a fresh Resurrection leaves a rezzed healer
    return c;
}
GroupRezDecision Decide(GroupRezBody const& body, bool fight, std::vector<GroupRezCandidate> const& candidates,
    GroupRezMemory& memory, std::uint64_t now, std::uint64_t release = kRelease)
{
    static GroupRezCasters const none;
    return DecideGroupRez(body, fight, candidates, memory, none, now, release);
}
std::string Code(GroupRezDecision const& d) { return GroupRezBlockCode(d.block); }
}

LEEROY_TEST(GroupRez_RanksAreHighestFirstAndOnlyForRezClasses)
{
    CHECK_EQ(RezRanks(2)->front(), 48950u);
    CHECK_EQ(RezRanks(2)->back(), 7328u);
    CHECK_EQ(RezRanks(5)->front(), 48171u);
    CHECK_EQ(RezRanks(7)->front(), 49277u);
    CHECK_EQ(RezRanks(11)->front(), 50763u); // druid Revive, rank 7
    CHECK_EQ(RezRanks(11)->back(), 50769u);
    CHECK(RezRanks(1) == nullptr);
}

LEEROY_TEST(GroupRez_CastsFromTheNearestRezzerInRangeEvenWhenMounted)
{
    GroupRezMemory m;
    auto mounted = Rezzer(7, 12.0f);
    mounted.mounted = true;
    auto d = Decide(Bot(), false, {Rezzer(9, 25.0f), mounted}, m, 0);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 7u);
    CHECK_EQ(Code(d), std::string("none"));
}

LEEROY_TEST(GroupRez_WalksTheNearestRezzerInWhenNoneIsInRangeOrSight)
{
    // Before: a walker 30-57 yards out was left to playerbots, and one past 57 yards was never used.
    GroupRezMemory m;
    auto d = Decide(Bot(), false, {Rezzer(8, 80.0f), Rezzer(6, 45.0f)}, m, 0);
    CHECK(d.step == GroupRezStep::Approach);
    CHECK_EQ(d.caster, 6u);
    CHECK_EQ(Code(d), std::string("none"));

    GroupRezMemory mounted;
    auto rider = Rezzer(7, 45.0f);
    rider.mounted = true;
    d = Decide(Bot(), false, {rider}, mounted, 0);
    CHECK(d.step == GroupRezStep::Approach); // rides in; the cast puts it down
    CHECK_EQ(d.caster, 7u);

    GroupRezMemory blind;
    auto behind = Rezzer(5, 10.0f);
    behind.los = false;
    d = Decide(Bot(), false, {behind}, blind, 0);
    CHECK(d.step == GroupRezStep::Approach);
    CHECK_EQ(d.caster, 5u);
}

LEEROY_TEST(GroupRez_TheWalkerKeepsItsBodyAndCastsOnArrival)
{
    GroupRezMemory m;
    CHECK_EQ(Decide(Bot(), false, {Rezzer(8, 60.0f), Rezzer(9, 70.0f)}, m, 0).caster, 8u);
    // 9 is now nearer, but 8 is on its way.
    auto d = Decide(Bot(), false, {Rezzer(8, 50.0f), Rezzer(9, 40.0f)}, m, 1000);
    CHECK(d.step == GroupRezStep::Approach);
    CHECK_EQ(d.caster, 8u);
    d = Decide(Bot(), false, {Rezzer(8, 28.0f), Rezzer(9, 40.0f)}, m, 6000);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 8u);
    CHECK(!m.approachCaster.has_value());
}

LEEROY_TEST(GroupRez_ARezzerAlreadyInRangeCastsInsteadOfWaitingForTheWalker)
{
    GroupRezMemory m;
    CHECK_EQ(Decide(Bot(), false, {Rezzer(8, 60.0f)}, m, 0).caster, 8u);
    auto d = Decide(Bot(), false, {Rezzer(8, 50.0f), Rezzer(9, 20.0f)}, m, 1000);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 9u);
}

LEEROY_TEST(GroupRez_AWalkInThatNeverArrivesGivesThatRezzerUpForTheBody)
{
    GroupRezMemory m;
    CHECK(Decide(Bot(), false, {Rezzer(8, 60.0f)}, m, 0).step == GroupRezStep::Approach);
    CHECK(Decide(Bot(), false, {Rezzer(8, 60.0f)}, m, kGroupRezApproachMs - 1).step == GroupRezStep::Approach);
    CHECK(Decide(Bot(), false, {Rezzer(8, 60.0f)}, m, kGroupRezApproachMs).step == GroupRezStep::None);
    auto d = Decide(Bot(), false, {Rezzer(8, 60.0f)}, m, kGroupRezApproachMs + 1000);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("unreachable"));
    d = Decide(Bot(), false, {Rezzer(8, 60.0f), Rezzer(9, 70.0f)}, m, kGroupRezApproachMs + 2000);
    CHECK(d.step == GroupRezStep::Approach);
    CHECK_EQ(d.caster, 9u);
    GroupRezMemory later;
    later.unreachableAt[8] = 0;
    d = Decide(Bot(), false, {Rezzer(8, 60.0f)}, later, kGroupRezUnreachableMs);
    CHECK(d.step == GroupRezStep::Approach);
    CHECK_EQ(d.caster, 8u);
}

LEEROY_TEST(GroupRez_ARezzerWithNoPathIsGivenUpAtOnce)
{
    GroupRezMemory m;
    CHECK_EQ(Decide(Bot(), false, {Rezzer(8, 60.0f), Rezzer(9, 70.0f)}, m, 0).caster, 8u);
    NoteGroupRezUnreachable(m, 8, 0);
    CHECK(!m.approachCaster.has_value());
    auto d = Decide(Bot(), false, {Rezzer(8, 60.0f), Rezzer(9, 70.0f)}, m, 1000);
    CHECK(d.step == GroupRezStep::Approach);
    CHECK_EQ(d.caster, 9u);
    NoteGroupRezUnreachable(m, 9, 1000);
    CHECK_EQ(Code(Decide(Bot(), false, {Rezzer(8, 60.0f), Rezzer(9, 70.0f)}, m, 2000)), std::string("unreachable"));
}

LEEROY_TEST(GroupRez_NeverUsesAnAirborneMountedRezzerOrOneOutOfReach)
{
    GroupRezMemory m;
    auto airborne = Rezzer(7, 5.0f);
    airborne.mounted = true; airborne.grounded = false;
    auto distant = Rezzer(9, kGroupRezReachYards + 1.0f);
    auto d = Decide(Bot(), false, {airborne, distant}, m, 0);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("casters_busy"));
    d = Decide(Bot(), false, {airborne, Rezzer(10, 20.0f)}, m, 1);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 10u);

    GroupRezMemory outside;
    d = Decide(Bot(), false, {distant}, outside, 0);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("no_caster_in_range"));
    CHECK_EQ(Code(Decide(Bot(), false, {}, outside, 0)), std::string("no_caster"));
}

LEEROY_TEST(GroupRez_PrefersARezzerWithTheManaForItsRez)
{
    // 06:32 on 2026-11-21: the nearest rezzer had no mana and was refused NO_POWER on three bodies.
    GroupRezMemory m;
    auto d = Decide(Bot(), false, {Dry(3363, 5.0f), Rezzer(2708, 20.0f)}, m, 0);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 2708u);
    GroupRezMemory walk;
    d = Decide(Bot(), false, {Dry(3363, 5.0f), Rezzer(2708, 70.0f)}, walk, 0);
    CHECK(d.step == GroupRezStep::Approach);
    CHECK_EQ(d.caster, 2708u);
    auto exact = Rezzer(4, 5.0f);
    exact.mana = exact.manaCost;
    GroupRezMemory enough;
    CHECK(Decide(Bot(), false, {exact}, enough, 0).step == GroupRezStep::Cast);
}

LEEROY_TEST(GroupRez_ADryRezzerIsAskedToDrinkOnceForEveryBodyThenCastsWhenItHasTheMana)
{
    GroupRezCasters casters;
    GroupRezMemory a, b;
    auto d = DecideGroupRez(Bot(), false, {Dry(3363, 5.0f)}, a, casters, 0, kRelease);
    CHECK(d.step == GroupRezStep::Drink);
    CHECK_EQ(d.caster, 3363u);
    CHECK_EQ(Code(d), std::string("all_oom"));
    NoteGroupRezDrinkAsked(casters, 3363, 0);
    d = DecideGroupRez(Bot(), false, {Dry(3363, 8.0f)}, b, casters, 0, kRelease);
    CHECK(d.step == GroupRezStep::None); // a second body does not ask again
    CHECK_EQ(Code(d), std::string("all_oom"));
    d = DecideGroupRez(Bot(), false, {Dry(3363, 5.0f), Dry(1686, 9.0f)}, a, casters, 1000, kRelease);
    CHECK(d.step == GroupRezStep::Drink); // the next dry one is asked too
    CHECK_EQ(d.caster, 1686u);
    CHECK(DecideGroupRez(Bot(), false, {Dry(3363, 5.0f)}, a, casters, kGroupRezDrinkRetryMs - 1, kRelease).step
        == GroupRezStep::None);
    CHECK(DecideGroupRez(Bot(), false, {Dry(3363, 5.0f)}, a, casters, kGroupRezDrinkRetryMs, kRelease).step
        == GroupRezStep::Drink);
    d = DecideGroupRez(Bot(), false, {Rezzer(3363, 5.0f)}, a, casters, kGroupRezDrinkRetryMs + 1000, kRelease);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 3363u);
}

LEEROY_TEST(GroupRez_ARefusedRezzerIsPassedOverForEveryBodySoAnotherCanTry)
{
    GroupRezCasters casters;
    GroupRezMemory a, b;
    CHECK_EQ(DecideGroupRez(Bot(), false, {Rezzer(7, 5.0f), Rezzer(9, 20.0f)}, a, casters, 0, kRelease).caster, 7u);
    NoteGroupRezRefused(casters, 7, 0, false);
    auto d = DecideGroupRez(Bot(), false, {Rezzer(7, 5.0f), Rezzer(9, 20.0f)}, b, casters, 0, kRelease);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 9u);
    d = DecideGroupRez(Bot(), false, {Rezzer(7, 5.0f)}, a, casters, kGroupRezRetryMs * 2, kRelease);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("casters_busy"));
    CHECK_EQ(DecideGroupRez(Bot(), false, {Rezzer(7, 5.0f)}, a, casters, kGroupRezRefusedMs, kRelease).caster, 7u);
}

LEEROY_TEST(GroupRez_AGlobalCooldownRefusalIsRetriedSoon)
{
    // 05:57:00 2346 was refused NOT_READY and cast on another body a second later.
    GroupRezCasters casters;
    GroupRezMemory a, b;
    NoteGroupRezRefused(casters, 2346, 0, true);
    CHECK(DecideGroupRez(Bot(), false, {Rezzer(2346, 5.0f)}, b, casters, kGroupRezRetryMs - 1, kRelease).step
        == GroupRezStep::None);
    CHECK(DecideGroupRez(Bot(), false, {Rezzer(2346, 5.0f)}, b, casters, kGroupRezRetryMs, kRelease).step
        == GroupRezStep::Cast);
}

LEEROY_TEST(GroupRez_RetriesACastOnlyAfterTheGap)
{
    GroupRezMemory m;
    CHECK(Decide(Bot(), false, {Rezzer(7, 5.0f)}, m, 1000).step == GroupRezStep::Cast);
    auto d = Decide(Bot(), false, {Rezzer(7, 5.0f)}, m, 1000 + kGroupRezRetryMs - 1);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("none")); // a wait, not a block
    CHECK(Decide(Bot(), false, {Rezzer(7, 5.0f)}, m, 1000 + kGroupRezRetryMs).step == GroupRezStep::Cast);
}

LEEROY_TEST(GroupRez_ARezzerStillInCombatOrBusyIsNotUsedAndSaysSo)
{
    GroupRezMemory m;
    auto fighting = Rezzer(7, 5.0f);
    fighting.combat = true;
    auto casting = Rezzer(8, 6.0f);
    casting.busy = true;
    auto owned = Rezzer(9, 7.0f);
    owned.fenced = true;
    auto d = Decide(Bot(), false, {fighting, casting, owned}, m, 0);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("caster_combat"));
    CHECK_EQ(Code(Decide(Bot(), false, {casting, owned}, m, 0)), std::string("casters_busy"));
    // A dry rezzer is the more useful reason: it is being asked to drink.
    CHECK_EQ(Code(Decide(Bot(), false, {fighting, Dry(3, 9.0f)}, m, 0)), std::string("all_oom"));
    d = Decide(Bot(), false, {fighting, casting, owned, Rezzer(10, 25.0f)}, m, 0);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 10u);
}

LEEROY_TEST(GroupRez_AFightNearTheBodyWaitsAndRestartsTheReleaseClock)
{
    GroupRezMemory m;
    CHECK(Decide(Bot(), false, {}, m, 0).step == GroupRezStep::None);
    auto d = Decide(Bot(), true, {Rezzer(7, 5.0f)}, m, 50000);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("combat"));
    CHECK(!m.quietSince.has_value());
    CHECK(Decide(Bot(), false, {}, m, 60000).step == GroupRezStep::None);
    CHECK(Decide(Bot(), false, {}, m, 60000 + kRelease - 1).step == GroupRezStep::None);
    CHECK(Decide(Bot(), false, {}, m, 60000 + kRelease).step == GroupRezStep::Release);
}

LEEROY_TEST(GroupRez_AFightOrAFenceStopsAWalkIn)
{
    GroupRezMemory m;
    CHECK(Decide(Bot(), false, {Rezzer(8, 60.0f)}, m, 0).step == GroupRezStep::Approach);
    CHECK(Decide(Bot(), true, {Rezzer(8, 60.0f)}, m, 1000).step == GroupRezStep::None);
    CHECK(!m.approachCaster.has_value());
}

LEEROY_TEST(GroupRez_ReleasesABotAfterAQuietMinuteEvenWithAFailingRezzer)
{
    GroupRezMemory m;
    CHECK(Decide(Bot(), false, {Rezzer(7, 5.0f)}, m, 0).step == GroupRezStep::Cast);
    auto d = Decide(Bot(), false, {Rezzer(7, 5.0f)}, m, kRelease);
    CHECK(d.step == GroupRezStep::Release);
    CHECK_EQ(d.caster, 0u);
}

LEEROY_TEST(GroupRez_ARezUnderWayOrAwaitingAnAnswerHoldsTheReleaseWithoutRestartingIt)
{
    GroupRezMemory m;
    auto body = Bot();
    CHECK(Decide(body, false, {}, m, 0).step == GroupRezStep::None);
    body.rezzing = true;
    auto d = Decide(body, false, {Rezzer(7, 5.0f)}, m, kRelease + 5000);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("none"));
    body.rezzing = false; body.requested = true;
    d = Decide(body, false, {Rezzer(7, 5.0f)}, m, kRelease + 9000);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("awaiting_answer"));
    body.requested = false;
    CHECK(Decide(body, false, {}, m, kRelease + 10000).step == GroupRezStep::Release);
}

LEEROY_TEST(GroupRez_NeverReleasesTheOwnerOrInsideAnInstanceOrWhenReleaseIsOff)
{
    GroupRezBody owner;
    GroupRezMemory a;
    Decide(owner, false, {}, a, 0);
    CHECK(Decide(owner, false, {}, a, 10 * kRelease).step == GroupRezStep::None);
    auto d = Decide(owner, false, {Rezzer(7, 5.0f)}, a, 10 * kRelease + 1);
    CHECK(d.step == GroupRezStep::Cast); // he still gets a rez offer

    auto raid = Bot();
    raid.instance = true;
    GroupRezMemory b;
    Decide(raid, false, {}, b, 0);
    CHECK(Decide(raid, false, {}, b, 10 * kRelease).step == GroupRezStep::None);
    CHECK(Decide(raid, false, {Rezzer(7, 90.0f)}, b, 10 * kRelease).step == GroupRezStep::Approach);

    GroupRezMemory c;
    Decide(Bot(), false, {}, c, 0, 0);
    CHECK(Decide(Bot(), false, {}, c, 10 * kRelease, 0).step == GroupRezStep::None);
}

LEEROY_TEST(GroupRez_SelfResWaitsForTheBotButStillReleasesWhenItDoesNotUseIt)
{
    GroupRezMemory m;
    auto body = Bot();
    body.selfRes = true;
    auto d = Decide(body, false, {Rezzer(7, 5.0f)}, m, 0);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("self_res"));
    CHECK(Decide(body, false, {Rezzer(7, 5.0f)}, m, kRelease).step == GroupRezStep::Release);
}

LEEROY_TEST(GroupRez_AFencedBodyIsLeftAlone)
{
    GroupRezMemory m;
    auto body = Bot();
    body.fenced = true;
    auto d = Decide(body, false, {Rezzer(7, 5.0f)}, m, 0);
    CHECK(d.step == GroupRezStep::None);
    CHECK_EQ(Code(d), std::string("fenced"));
    CHECK(Decide(body, true, {Rezzer(7, 5.0f)}, m, 10 * kRelease).step == GroupRezStep::None);
    CHECK_EQ(Code(Decide(body, true, {Rezzer(7, 5.0f)}, m, 10 * kRelease)), std::string("fenced"));
    CHECK(!m.quietSince.has_value());
}

LEEROY_TEST(GroupRez_TiesGoToTheLowestGuid)
{
    GroupRezMemory m;
    CHECK_EQ(Decide(Bot(), false, {Rezzer(9, 10.0f), Rezzer(4, 10.0f)}, m, 0).caster, 4u);
    GroupRezMemory walk;
    CHECK_EQ(Decide(Bot(), false, {Rezzer(9, 50.0f), Rezzer(4, 50.0f)}, walk, 0).caster, 4u);
    GroupRezCasters casters;
    GroupRezMemory drink;
    CHECK_EQ(DecideGroupRez(Bot(), false, {Dry(9, 10.0f), Dry(4, 10.0f)}, drink, casters, 0, kRelease).caster, 4u);
}

LEEROY_TEST(GroupRez_ABlockIsLoggedOncePerReasonAMinute)
{
    std::map<GroupRezBlock, std::uint64_t> logged;
    CHECK(GroupRezBlockLogDue(logged, GroupRezBlock::AllOom, 1000));
    CHECK(!GroupRezBlockLogDue(logged, GroupRezBlock::AllOom, 1000 + kGroupRezBlockLogMs - 1));
    CHECK(GroupRezBlockLogDue(logged, GroupRezBlock::Combat, 2000));
    CHECK(GroupRezBlockLogDue(logged, GroupRezBlock::AllOom, 1000 + kGroupRezBlockLogMs));
    CHECK(!GroupRezBlockLogDue(logged, GroupRezBlock::None, 5000));
}

LEEROY_TEST(GroupRez_BlockCodesAreStable)
{
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::Combat)), std::string("combat"));
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::Fenced)), std::string("fenced"));
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::AwaitingAnswer)), std::string("awaiting_answer"));
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::SelfRes)), std::string("self_res"));
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::NoCaster)), std::string("no_caster"));
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::NoCasterInRange)), std::string("no_caster_in_range"));
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::AllOom)), std::string("all_oom"));
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::Unreachable)), std::string("unreachable"));
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::CasterCombat)), std::string("caster_combat"));
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::CastersBusy)), std::string("casters_busy"));
}

LEEROY_TEST(GroupRez_CasterMemoryIsPrunedOnceNothingIsLeft)
{
    GroupRezCasters casters;
    NoteGroupRezRefused(casters, 7, 0, false);
    NoteGroupRezDrinkAsked(casters, 8, 0);
    PruneGroupRezCasters(casters, kGroupRezDrinkRetryMs);
    CHECK(casters.contains(7));
    CHECK(!casters.contains(8));
    PruneGroupRezCasters(casters, kGroupRezRefusedMs);
    CHECK(casters.empty());
}

// A rezzer cannot move while it casts (playerbots waits a cast out), so a 10 s rez is not begun where a moving npc
// comes first (a Living Poison lane, 2026-12-05: rezzed members died again two seconds after standing up). A safe
// rezzer casts instead; with none, the one in range walks on toward the body, to a spot it may cast from (left
// standing, follow took it back out of range: fix round 2).
LEEROY_TEST(GroupRez_NoRezBeginsWhereAMovingNpcArrivesFirst)
{
    GroupRezMemory m;
    auto lane = Rezzer(7, 5.0f);
    lane.hazard = true;
    auto d = Decide(Bot(), false, {lane}, m, 0);
    CHECK(d.step == GroupRezStep::Approach);
    CHECK_EQ(d.caster, 7u);
    CHECK_EQ(Code(d), std::string("hazard"));
    // On no approach clock: however long slimes keep passing, it is never benched as unreachable (fix round 3).
    GroupRezBody naxx = Bot();
    naxx.instance = true; // inside an instance a body waits for a rez
    for (std::uint64_t now = 1000; now <= 3 * kGroupRezApproachMs; now += 1000)
    {
        d = Decide(naxx, false, {lane}, m, now);
        CHECK(d.step == GroupRezStep::Approach && d.caster == 7u);
    }
    CHECK(m.unreachableAt.empty() && !m.approachCaster);
    lane.hazard = false; // the lane clear: it casts from where it stands
    d = Decide(naxx, false, {lane}, m, 3 * kGroupRezApproachMs + 1000);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 7u);
    lane.hazard = true;
    m = {};
    CHECK_EQ(std::string(GroupRezBlockCode(GroupRezBlock::Hazard)), std::string("hazard"));
    d = Decide(Bot(), false, {lane, Rezzer(9, 25.0f)}, m, 0);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 9u);
    GroupRezMemory later;
    lane.hazard = false; // stepped aside
    d = Decide(Bot(), false, {lane}, later, 0);
    CHECK(d.step == GroupRezStep::Cast);
    CHECK_EQ(d.caster, 7u);
}

// A straight line on a map with a mesh, not into water, between these heights.
GroupRezWay Line(float from, float to, float floor, float end)
{
    GroupRezWay way;
    way.straight = way.mesh = true;
    way.from = from; way.to = to; way.floor = floor; way.end = end;
    return way;
}

// 2026-12-31: members sank through gaps in Blackrock's floor (z 191), some of them down to the terrain under the dungeon
// (z -489). One who dies down there must not draw the rezzer after them.
LEEROY_TEST(GroupRez_NobodyIsSentDownThroughTheFloorToABody)
{
    CHECK(!GroupRezMayWalk(Line(191.4f, 164.4f, -489.1f, 164.4f)));  // the body lies under the floor
    CHECK(!GroupRezMayWalk(Line(191.4f, 164.4f, -489.1f, 191.4f)));  // its own height counts, wherever the line ends
    CHECK(!GroupRezMayWalk(Line(191.4f, 191.4f, -489.1f, -489.1f))); // it lies over the gap: the line ends on the terrain
    CHECK(GroupRezMayWalk(Line(164.4f, 176.4f, -489.1f, 176.4f)));   // up from under the floor
    CHECK(GroupRezMayWalk(Line(10.0f, 7.0f, -489.1f, 7.0f)));        // a step down
    CHECK(!GroupRezMayWalk(Line(10.0f, 6.9f, -489.1f, 6.9f)));
    GroupRezWay under = Line(191.4f, 164.4f, -489.1f, -489.1f), way = under;
    CHECK(!GroupRezMayWalk(way));
    way = under; way.mesh = false;     // no mesh there: the Lich King's platform, the Eye of Eternity
    CHECK(GroupRezMayWalk(way));
    way = under; way.water = true;     // swimming down to a body
    CHECK(GroupRezMayWalk(way));
    way = under; way.straight = false; // the mesh leads down there: a ramp
    CHECK(GroupRezMayWalk(way));
    way = {}; way.none = true;
    CHECK(!GroupRezMayWalk(way));
}

// The deck of Orgrim's Hammer has no mesh, but the tiles under its course are there, and it slopes 4.5 yards over 68.
LEEROY_TEST(GroupRez_ALowerBodyOnAFloorWithoutAMeshIsWalkedTo)
{
    CHECK(GroupRezMayWalk(Line(37.7f, 33.2f, 33.2f, 33.2f)));
    CHECK(GroupRezMayWalk(Line(37.7f, 33.2f, 33.9f, 33.9f)));  // the ground is looked for from above the body
    CHECK(GroupRezMayWalk(Line(20.0f, 13.0f, 10.0f, 10.0f)));  // a body that hangs a little over the deck
    CHECK(!GroupRezMayWalk(Line(20.0f, 13.0f, 9.9f, 9.9f)));   // higher up than that, nothing says it has a floor
}

// Both ways a rezzer is sent, to the body and to a spot to cast from, ask it.
LEEROY_TEST(GroupRez_BothWaysAskWhetherTheyMayBeWalked)
{
    std::ifstream in(LEEROY_SOURCE "/Guild/GroupRezJob.cpp");
    std::string const text{std::istreambuf_iterator<char>(in), {}};
    auto const part = [&](std::string const& from, std::string const& to)
    {
        auto const at = text.find(from);
        CHECK(at != std::string::npos);
        return at == std::string::npos ? std::string() : text.substr(at, text.find(to, at) - at);
    };
    CHECK(part("std::optional<HazardPoint> CastSpot(", "\n}").find("if (!MayWalk(caster, path, spot.x, spot.y, spot.z))") != std::string::npos);
    CHECK(part("bool Approach(", "\n}").find("if (!MayWalk(caster, path, body->GetPositionX(), body->GetPositionY(), body->GetPositionZ()))\n"
        "                return false;") != std::string::npos);
    std::string const asks = part("bool MayWalk(", "\n}");
    CHECK(asks.find("way.none = path.GetPathType() & (PATHFIND_NOPATH | PATHFIND_SHORTCUT);") != std::string::npos);
    CHECK(asks.find("way.straight = path.GetPathType() & PATHFIND_NOT_USING_PATH;") != std::string::npos);
    CHECK(asks.find("way.mesh = MeshTile::IsAt(caster->GetMap(), x, y, z);") != std::string::npos);
    CHECK(asks.find("way.water = (liquid.Status & MAP_LIQUID_STATUS_IN_CONTACT)\n"
        "        && (liquid.Flags & (MAP_LIQUID_TYPE_WATER | MAP_LIQUID_TYPE_OCEAN));") != std::string::npos);
    CHECK(asks.find("way.from = caster->GetPositionZ();") != std::string::npos);
    CHECK(asks.find("way.to = z;") != std::string::npos);
    CHECK(asks.find("way.floor = caster->GetMapHeight(x, y, z);") != std::string::npos);
    CHECK(asks.find("way.end = path.GetPath().empty() ? z : path.GetPath().back().z;") != std::string::npos);
    CHECK(asks.find("return GroupRezMayWalk(way);") != std::string::npos);
}

// -- A dead bot stands up beside him -----------------------------------------------------------------------------------

namespace
{
constexpr std::uint32_t kPriest = 2, kPaladin = 3, kMage = 5, kRogue = 7;
GroupRezBeside There() { GroupRezBeside his; his.here = true; return his; }
GroupRezFallen Fallen(std::uint32_t guid)
{
    GroupRezFallen f;
    f.guid = guid; f.rezzer = guid == kPriest || guid == kPaladin;
    return f;
}
GroupRezFallen Ghost(std::uint32_t guid) { auto f = Fallen(guid); f.ghost = true; return f; }

// He stands there in quiet from 0; who stands up at `at`?
std::uint32_t Beside(std::vector<GroupRezFallen> const& fallen, std::uint64_t at = kRelease,
    GroupRezBeside const& his = There(), std::uint64_t quiet = kRelease)
{
    std::optional<std::uint64_t> since;
    DecideGroupRezBeside(There(), fallen, since, 0, quiet);
    return DecideGroupRezBeside(his, fallen, since, at, quiet);
}
}

LEEROY_TEST(GroupRezBeside_TheDeadHealerStandsUpAfterAMinuteOfQuiet)
{
    CHECK_EQ(Beside({Fallen(kPriest)}), kPriest);
    CHECK_EQ(Beside({Fallen(kPriest)}, kRelease - 1), 0u);
    CHECK_EQ(Beside({}), 0u);
    CHECK_EQ(Beside({Fallen(kPriest)}, 10 * kRelease, There(), 0), 0u); // ReleaseSeconds = 0: never
}

LEEROY_TEST(GroupRezBeside_OneRezzerStandsUpAndRaisesTheOthersItself)
{
    CHECK_EQ(Beside({Fallen(kMage), Fallen(kPaladin), Fallen(kPriest)}), kPriest); // the lowest guid of the two
    auto his = There();
    his.rezzer = true; // it stands there now, or is still on its way in
    CHECK_EQ(Beside({Fallen(kMage), Fallen(kPaladin)}, kRelease + 1000, his), 0u);
}

LEEROY_TEST(GroupRezBeside_WithNoRezzerAmongThemAllStandUpOneAtATime)
{
    std::optional<std::uint64_t> since;
    CHECK_EQ(DecideGroupRezBeside(There(), {Fallen(kMage), Fallen(kRogue)}, since, 0, kRelease), 0u);
    CHECK_EQ(DecideGroupRezBeside(There(), {Fallen(kMage), Fallen(kRogue)}, since, kRelease, kRelease), kMage);
    CHECK_EQ(DecideGroupRezBeside(There(), {Fallen(kRogue)}, since, kRelease + 1000, kRelease), kRogue);
}

LEEROY_TEST(GroupRezBeside_TheReleasedAllStandUpWhoeverLives)
{
    // The whole group died, he released (theirs go with his) and walked back in.
    CHECK_EQ(Beside({Ghost(kMage), Ghost(kPriest), Ghost(kRogue)}), kPriest);
    auto his = There();
    his.rezzer = true; // no rez is cast on a ghost
    CHECK_EQ(Beside({Ghost(kMage), Ghost(kRogue)}, kRelease + 1000, his), kMage);
    CHECK_EQ(Beside({Ghost(kRogue), Fallen(kMage)}, kRelease + 2000, his), kRogue); // the mage is the rezzer's
    CHECK_EQ(Beside({Fallen(kMage), Ghost(kPriest)}), kPriest); // a released rezzer is the rezzer for who lies there
}

LEEROY_TEST(GroupRezBeside_AFightRestartsTheClockAndSoDoesHisLeaving)
{
    for (int const which : {0, 1})
    {
        auto away = There();
        (which ? away.here : away.fight) = !which;
        std::optional<std::uint64_t> since;
        DecideGroupRezBeside(There(), {Fallen(kPriest)}, since, 0, kRelease);
        CHECK_EQ(DecideGroupRezBeside(away, {Fallen(kPriest)}, since, 50000, kRelease), 0u);
        CHECK(!since);
        CHECK_EQ(DecideGroupRezBeside(There(), {Fallen(kPriest)}, since, 51000, kRelease), 0u);
        CHECK_EQ(DecideGroupRezBeside(There(), {Fallen(kPriest)}, since, 51000 + kRelease - 1, kRelease), 0u);
        CHECK_EQ(DecideGroupRezBeside(There(), {Fallen(kPriest)}, since, 51000 + kRelease, kRelease), kPriest);
    }
}

LEEROY_TEST(GroupRezBeside_WhileHeIsBusyItWaitsButTheClockRuns)
{
    auto busy = There();
    busy.busy = true; // he casts, rides a lift, is being teleported
    std::optional<std::uint64_t> since;
    DecideGroupRezBeside(There(), {Fallen(kPriest)}, since, 0, kRelease);
    CHECK_EQ(DecideGroupRezBeside(busy, {Fallen(kPriest)}, since, kRelease, kRelease), 0u);
    CHECK_EQ(DecideGroupRezBeside(There(), {Fallen(kPriest)}, since, kRelease + 1000, kRelease), kPriest);
}

LEEROY_TEST(GroupRezBeside_ANewDeathStartsItsOwnMinute)
{
    std::optional<std::uint64_t> since;
    CHECK_EQ(DecideGroupRezBeside(There(), {}, since, 0, kRelease), 0u);
    CHECK_EQ(DecideGroupRezBeside(There(), {}, since, 5 * kRelease, kRelease), 0u);
    CHECK_EQ(DecideGroupRezBeside(There(), {Fallen(kPriest)}, since, 5 * kRelease + 1000, kRelease), 0u);
}

LEEROY_TEST(GroupRezBeside_ARezzersOwnSoulstoneOrAnkhGoesFirstForThreeMinutes)
{
    auto ankh = Fallen(kPriest);
    ankh.selfRes = true;
    CHECK_EQ(Beside({ankh}, kGroupRezSelfResMs - 1), 0u);
    CHECK_EQ(Beside({ankh, Fallen(kPaladin), Fallen(kMage)}, kGroupRezSelfResMs - 1), 0u); // it raises them all
    CHECK_EQ(Beside({ankh}, kGroupRezSelfResMs), kPriest); // held back for good: #746 may do that
    auto stone = Fallen(kMage);
    stone.selfRes = true; // it can raise nobody, so nobody waits for it
    CHECK_EQ(Beside({stone, Fallen(kPriest)}), kPriest);
    CHECK_EQ(Beside({stone, Fallen(kRogue)}), kRogue);
    CHECK_EQ(Beside({stone}), 0u);
    CHECK_EQ(Beside({stone}, kGroupRezSelfResMs), kMage);
}

LEEROY_TEST(GroupRezBeside_ARezUnderWayIsWaitedFor)
{
    auto waiting = Fallen(kMage);
    waiting.waiting = true; // his own rez on it, say
    CHECK_EQ(Beside({waiting, Fallen(kPriest)}), 0u);
}

LEEROY_TEST(GroupRezBeside_WhomTheRealmOrTrainingOwnsIsLeftAlone)
{
    auto owned = Fallen(kPriest);
    owned.fenced = true;
    CHECK_EQ(Beside({owned}), 0u);
    CHECK_EQ(Beside({owned, Fallen(kMage)}), kMage); // nor does it count as the rezzer the others wait for
    owned.selfRes = owned.waiting = true;
    CHECK_EQ(Beside({owned, Fallen(kMage)}), kMage);
}

LEEROY_TEST(GroupRezBeside_AFloorIsTheGroundWithinThreeYards)
{
    CHECK(GroupRezOnFloor(191.4f, 191.4f));
    CHECK(GroupRezOnFloor(191.4f, 188.4f));
    CHECK(GroupRezOnFloor(191.4f, 191.9f));   // a step up
    CHECK(!GroupRezOnFloor(191.4f, 188.3f));
    CHECK(!GroupRezOnFloor(191.4f, -489.1f)); // the terrain under a gap in Blackrock's floor
    CHECK(!GroupRezOnFloor(191.4f, -200000.0f)); // no ground at all (VMAP_INVALID_HEIGHT_VALUE)
    CHECK(!GroupRezOnFloor(-199998.0f, -200000.0f));
}

// The job's part, as text: what it reads for the rule above, and how the one it names is raised.
LEEROY_TEST(GroupRezBeside_TheJobReadsAndRaisesAsTheRuleSays)
{
    std::ifstream in(LEEROY_SOURCE "/Guild/GroupRezJob.cpp");
    std::string const text{std::istreambuf_iterator<char>(in), {}};
    auto const has = [](std::string const& part, char const* what) { return part.find(what) != std::string::npos; };
    auto const body = [&](std::string const& from)
    {
        auto const at = text.find(from);
        return at == std::string::npos ? std::string() : text.substr(at, text.find("\n}", at) - at);
    };
    CHECK(has(body("void ReloadGroupRez("), "besideOwner = FeatureOn(\"Leeroy.GroupRez.RaiseBesideOwner\", true);"));
    // The pass's last call: one raised outside is in no world until it arrives, and the loops before read the members.
    std::string const tick = body("void TickGroupRez("), last = "RaiseBeside(owner, members, now);";
    CHECK(tick.size() > last.size() && tick.compare(tick.size() - last.size(), last.size(), last) == 0);

    std::string const his = body("GroupRezBeside HisCopy(");
    CHECK(has(his, "his.here = owner->IsAlive() && owner->GetMap()->IsNonRaidDungeon();"));
    CHECK(has(his, "owner->IsInCombat()"));
    CHECK(has(his, "instance->IsEncounterInProgress()"));
    CHECK(has(his, "AnyEngaged(member, [](Unit*) { return true; })"));
    for (char const* what : {"owner->IsNonMeleeSpellCast(false)", "owner->GetTransport()", "owner->GetVehicle()",
             "owner->IsInFlight()", "owner->IsBeingTeleported()", "!Grounded(owner)"})
        CHECK(has(his, what));
    // A rezzer raised a second ago may be between two maps: FindOnline does not know it then, so no member says so.
    CHECK(has(his, "his.rezzer = besideRezzerAt && now - *besideRezzerAt < kGroupRezArriveMs;"));
    CHECK(has(his, "KnownRez(member) != 0 && !Fenced(")); // a fenced one casts no rez, so nobody waits for it

    std::string const fallen = body("std::vector<GroupRezFallen> FallenIn(");
    CHECK(has(fallen, "map->GetCorpseByPlayer(bot->GetGUID())")); // released: its body in this very copy
    CHECK(has(fallen, "bot->GetMap() == map"));
    // One that could not be raised is passed over, not left out: with nobody else dead that would restart the clock.
    CHECK(has(fallen, "f.fenced = Fenced(guid) || besideRefused.contains(guid);"));

    std::string const spot = body("std::optional<HazardPoint> SpotBeside(");
    CHECK(has(spot, "GroupRezOnFloor("));
    CHECK(has(spot, "MayWalk(owner, path, x, y, z)"));
    CHECK(has(body("bool Grounded("), "GroupRezOnFloor(")); // one kind of floor, not two

    std::string const raise = body("void RaiseBeside(");
    auto const off = raise.find("if (!besideOwner)");
    CHECK(off != std::string::npos && raise.find("besideSince.reset();", off) < raise.find("return;", off));
    auto const enter = raise.find("GuildAddMayEnter(bot, owner)");
    auto const up = raise.find("bot->ResurrectPlayer(kGroupRezBesidePart, false);");
    auto const go = raise.find("bot->TeleportTo(");
    CHECK(enter != std::string::npos && up != std::string::npos && go != std::string::npos);
    CHECK(enter < up && up < go); // never raised outside for a copy it may not enter
    CHECK(has(raise, "besideRezzerAt = now;"));
    CHECK(has(raise, "owner->GetMap()->ConvertCorpseToBones(bot->GetGUID());")); // else its body lies there for good
    CHECK(has(raise, "group_rez_beside_owner guid={} body_map={} quiet_ms={} ghost={}"));
}
