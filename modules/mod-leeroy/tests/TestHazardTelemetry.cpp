// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyHazardPolicy.h"
#include "TestHarness.h"
#include <algorithm>
#include <cstdint>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace
{
using uint32 = std::uint32_t;
using MapKey = std::pair<uint32, uint32>;
using Leeroy::Guild::HazardHoldClock;
using Leeroy::Guild::HazardHoldFor;
using Leeroy::Guild::HazardPoint;
enum { UNITHOOK_ON_DAMAGE = 1, CHEAT_GOD = 2 };
struct Guid
{
    uint32 value;
    uint32 GetCounter() const { return value; }
};
struct Unit
{
    uint32 entry = 0, guid = 17, map = 533, instance = 1;
    bool creature = false, player = false, god = false;
    bool IsCreature() const { return creature; }
    bool IsPlayer() const { return player; }
    uint32 GetEntry() const { return entry; }
    Guid GetGUID() const { return {guid}; }
    uint32 GetMapId() const { return map; }
    uint32 GetInstanceId() const { return instance; }
    Unit* ToPlayer() { return player ? this : nullptr; }
    bool GetCommandStatus(int flag) const { CHECK_EQ(flag, CHEAT_GOD); return god; }
};
struct UnitScript
{
    UnitScript(char const*, bool active, std::vector<int> hooks)
    {
        CHECK(active);
        CHECK(hooks == std::vector<int>{UNITHOOK_ON_DAMAGE});
    }
    virtual void OnDamage(Unit*, Unit*, uint32&) { }
};
struct Snapshot { std::unordered_map<uint32, MapKey> aware; };
struct OfflineFighters
{
    uint32 leader = 0;
    std::vector<uint32> guids;
    uint32 map = 0, instance = 0;
};
std::shared_ptr<Snapshot const> snapshot;
std::mutex snapshotLock;

#include "HazardTelemetry.inc"

std::uint64_t testNowMs = 0;
std::uint64_t NowMs() { return testNowMs; }

void ResetPoison()
{
    poisonWindows.clear();
    poisonOverflow = 0;
    followHolds.clear();
    testNowMs = 0;
    auto current = std::make_shared<Snapshot>();
    current->aware.emplace(17, MapKey{533, 1});
    snapshot = current;
}
}

LEEROY_TEST(HazardTelemetry_CountsOnlyPositivePoisonEventsForTheObservedBotInstance)
{
    ResetPoison();
    HazardDamage hook;
    Unit poison; poison.creature = true; poison.entry = 16027;
    Unit bot; bot.player = true;
    uint32 damage = 100;
    hook.OnDamage(&poison, &bot, damage);
    CHECK_EQ(poisonWindows.at({533, 1}).hitEvents, 1u);
    CHECK_EQ(damage, 100u); // observation never modifies damage
    damage = 0;
    hook.OnDamage(&poison, &bot, damage);
    damage = 100;
    hook.OnDamage(nullptr, &bot, damage);
    hook.OnDamage(&poison, nullptr, damage);
    poison.entry = 1; hook.OnDamage(&poison, &bot, damage); poison.entry = 16027;
    bot.player = false; hook.OnDamage(&poison, &bot, damage); bot.player = true;
    bot.god = true; hook.OnDamage(&poison, &bot, damage); bot.god = false;
    bot.guid = 18; hook.OnDamage(&poison, &bot, damage); bot.guid = 17;
    bot.instance = 2; hook.OnDamage(&poison, &bot, damage); bot.instance = 1;
    bot.map = 603; hook.OnDamage(&poison, &bot, damage); bot.map = 533;
    snapshot.reset(); hook.OnDamage(&poison, &bot, damage);
    CHECK_EQ(poisonWindows.size(), 2u); // the unaware hit in instance 2 opens that instance's window
    CHECK_EQ(poisonWindows.at({533, 1}).hitEvents, 1u);
    CHECK_EQ(poisonWindows.at({533, 2}).hitEvents, 0u);
}

LEEROY_TEST(HazardTelemetry_CountsEveryPlayersPoisonHitAwareOrNot)
{
    ResetPoison();
    HazardDamage hook;
    Unit poison; poison.creature = true; poison.entry = 16027;
    Unit bot; bot.player = true;
    uint32 damage = 100;
    hook.OnDamage(&poison, &bot, damage);                               // aware: both counts
    bot.guid = 18; hook.OnDamage(&poison, &bot, damage); bot.guid = 17; // a member the hazard tick does not cover
    bot.instance = 2; hook.OnDamage(&poison, &bot, damage); bot.instance = 1; // aware in another instance only
    snapshot.reset(); hook.OnDamage(&poison, &bot, damage);             // before the first pass: still counted
    damage = 0; hook.OnDamage(&poison, &bot, damage); damage = 100;
    hook.OnDamage(nullptr, &bot, damage);
    hook.OnDamage(&poison, nullptr, damage);
    poison.entry = 1; hook.OnDamage(&poison, &bot, damage); poison.entry = 16027;
    poison.creature = false; hook.OnDamage(&poison, &bot, damage); poison.creature = true;
    bot.player = false; hook.OnDamage(&poison, &bot, damage); bot.player = true;
    bot.god = true; hook.OnDamage(&poison, &bot, damage); bot.god = false;
    bot.map = 603; hook.OnDamage(&poison, &bot, damage); bot.map = 533;
    CHECK_EQ(poisonWindows.size(), 2u);
    CHECK_EQ(poisonWindows.at({533, 1}).allHitEvents, 3u);
    CHECK_EQ(poisonWindows.at({533, 1}).hitEvents, 1u);
    CHECK_EQ(poisonWindows.at({533, 2}).allHitEvents, 1u);
    CHECK_EQ(poisonWindows.at({533, 2}).hitEvents, 0u);
    CHECK_EQ(damage, 100u); // observation never modifies damage
}

LEEROY_TEST(HazardTelemetry_OfflineMembersCountOnlyInTheRunningRaidsInstance)
{
    OfflineFighters fighters;
    CHECK_EQ(OfflineMembersIn({533, 1}, fighters), 0u); // no offline raid running
    fighters.guids = {21, 22, 23};
    fighters.map = 533;
    fighters.instance = 4;
    CHECK_EQ(OfflineMembersIn({533, 4}, fighters), 3u);
    CHECK_EQ(OfflineMembersIn({533, 1}, fighters), 0u);
    CHECK_EQ(OfflineMembersIn({603, 4}, fighters), 0u);
}

LEEROY_TEST(HazardTelemetry_BoundsInstancesWithoutSilentlyDroppingUpdates)
{
    ResetPoison();
    for (uint32 instance = 1; instance <= kPoisonWindows; ++instance)
        CHECK(PoisonCounter({533, instance}) != nullptr);
    CHECK(PoisonCounter({533, 65}) == nullptr);
    CHECK_EQ(poisonOverflow, 1u);
    CHECK_EQ(poisonWindows.size(), kPoisonWindows);
    CHECK(PoisonCounter({533, 1}) != nullptr); // existing counters still work at capacity
    CHECK_EQ(poisonOverflow, 1u);
}

LEEROY_TEST(HazardTelemetry_AggregatesRouteFailuresWithoutCountingOtherMapsOrEmptyCalls)
{
    ResetPoison();
    NotePoisonRoutes({533, 1}, {}, 17, std::nullopt);
    NotePoisonRoutes({603, 1}, {1, 1}, 17, std::nullopt);
    CHECK(poisonWindows.empty());
    NotePoisonRoutes({533, 1}, {6, 1, 2, 1, 3, 1, 8, 500}, 17, std::nullopt);
    NotePoisonRoutes({533, 1}, {2, 1, 0, 1, 0, 0, 4, 250}, 17, std::nullopt);
    auto const& total = poisonWindows.at({533, 1});
    CHECK_EQ(total.hitEvents, 0u);
    CHECK_EQ(total.allHitEvents, 0u);
    CHECK_EQ(total.routes.attempts, 8u);
    CHECK_EQ(total.routes.pathRejected, 2u);
    CHECK_EQ(total.routes.endRejected, 2u);
    CHECK_EQ(total.routes.collisionRejected, 2u);
    CHECK_EQ(total.routes.budgetRejected, 3u);
    CHECK_EQ(total.routes.waits, 1u);
    CHECK_EQ(total.routes.rejectedTypes, 12u);
    CHECK_EQ(total.routes.maxHeightErrorMm, 500u);
}

LEEROY_TEST(HazardTelemetry_TimesEachMembersHoldAndDropsItOnAnAnswerThatDoesNotHold)
{
    ResetPoison();
    PoisonRoutes held{}; held.waits = 1; held.heldRefused = 1;
    PoisonRoutes leg{}; leg.attempts = 1;
    testNowMs = 1000;
    NotePoisonRoutes({533, 1}, held, 17, HazardPoint{3165.f, -3172.f, 294.f});
    testNowMs = 2500;
    NotePoisonRoutes({533, 1}, held, 17, HazardPoint{3166.f, -3173.f, 294.f});
    // Within the hold's gap, so only the answer that walked on ends it: the next hold starts over.
    testNowMs = 3000;
    NotePoisonRoutes({533, 1}, leg, 17, std::nullopt);
    testNowMs = 4000;
    NotePoisonRoutes({533, 1}, held, 17, HazardPoint{3167.f, -3174.f, 294.f});
    testNowMs = 4500;
    NotePoisonRoutes({533, 1}, held, 18, HazardPoint{3160.f, -3170.f, 294.f});
    NotePoisonRoutes({603, 1}, held, 19, HazardPoint{});
    auto const& window = poisonWindows.at({533, 1});
    CHECK_EQ(poisonWindows.size(), 1u);
    CHECK_EQ(window.holdMaxMs, 1500u);
    CHECK_EQ(window.holdAt.x, 3166.f);
    CHECK_EQ(window.holdAt.y, -3173.f);
    CHECK_EQ(window.heldMembers.size(), 2u);
    CHECK(window.heldMembers.count(17) && window.heldMembers.count(18));
    CHECK_EQ(window.routes.heldRefused, 4u);
    CHECK_EQ(window.routes.waits, 4u);
    CHECK_EQ(window.routes.attempts, 1u);
    CHECK_EQ(followHolds.size(), 2u);
    CHECK_EQ(followHolds.count(19), 0u);
}

// A walk given back to follow's own path is counted though the answer tried no route and waited none.
LEEROY_TEST(HazardTelemetry_CountsAWalkGivenBackWithNoRouteOrWait)
{
    ResetPoison();
    PoisonRoutes yielded{}; yielded.yielded = 1; yielded.yieldedShut = 1;
    NotePoisonRoutes({533, 1}, yielded, 17, std::nullopt);
    auto const& window = poisonWindows.at({533, 1});
    CHECK_EQ(window.routes.yielded, 1u);
    CHECK_EQ(window.routes.yieldedShut, 1u);
    CHECK_EQ(window.routes.attempts, 0u);
}
