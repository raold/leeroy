// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyLevelFollowPolicy.h"
#include "TestHarness.h"

#include <string>
#include <vector>

using namespace Leeroy::Guild;

namespace
{
// A level-80 member of his guild, beside him in a listed map, while he is 85 of 90.
LevelFollowState Beside()
{
    LevelFollowState s;
    s.cast = s.randomAccount = s.bot = s.withHim = s.alive = true;
    s.level = 80;
    s.humanLevel = 85;
    s.cap = 90;
    return s;
}

LevelRestoreState Lifted()
{
    LevelRestoreState s;
    s.online = s.alive = true;
    s.level = 85;
    s.oldLevel = 80;
    return s;
}
}

LEEROY_TEST(LevelFollow_LiftsAMemberBesideHimToHisLevel)
{
    CHECK_EQ(LevelFollowTarget(Beside()), 85u);
}

LEEROY_TEST(LevelFollow_LiftsAgainWhenHeLevelsUpThere)
{
    auto s = Beside();
    s.level = 85;
    CHECK_EQ(LevelFollowTarget(s), 0u);
    s.humanLevel = 86;
    CHECK_EQ(LevelFollowTarget(s), 86u);
}

LEEROY_TEST(LevelFollow_NeverLowersAnyoneNorLiftsPastHimOrTheCap)
{
    for (std::uint32_t cap : {80u, 85u, 90u})
        for (std::uint32_t his = 78; his <= 92; ++his)
            for (std::uint32_t hers = 80; hers <= 92; ++hers)
            {
                auto s = Beside();
                s.cap = cap;
                s.humanLevel = his;
                s.level = hers;
                auto const target = LevelFollowTarget(s);
                bool const below = hers < his && hers < cap;
                CHECK_EQ(target != 0, below);
                if (target)
                    CHECK(target > hers && target <= his && target <= cap);
            }
}

LEEROY_TEST(LevelFollow_StopsAtTheServersCap)
{
    auto s = Beside();
    s.humanLevel = 83; // set by a GM command past a cap of 80
    s.cap = 80;
    CHECK_EQ(LevelFollowTarget(s), 0u);
    s.cap = 82;
    CHECK_EQ(LevelFollowTarget(s), 82u);
}

LEEROY_TEST(LevelFollow_NeverLiftsOutsideHisGuildNorACharacterAPersonOwnsOrPlays)
{
    CHECK_EQ(LevelFollowTarget(Beside()), 85u);
    // A random bot outside his guild and a rival are both no cast of his.
    for (auto who : {&LevelFollowState::cast, &LevelFollowState::randomAccount, &LevelFollowState::bot})
    {
        auto s = Beside();
        s.*who = false;
        CHECK_EQ(LevelFollowTarget(s), 0u);
    }
}

LEEROY_TEST(LevelFollow_OnlyBesideHimOnAListedMap)
{
    CHECK_EQ(LevelFollowTarget(Beside()), 85u);
    auto s = Beside();
    s.withHim = false;
    CHECK_EQ(LevelFollowTarget(s), 0u);
}

// The level-up restores all health and mana, so it waits for the fight to end.
LEEROY_TEST(LevelFollow_WaitsWhileSheIsDeadInCombatOrTeleporting)
{
    CHECK_EQ(LevelFollowTarget(Beside()), 85u);
    auto s = Beside();
    s.alive = false;
    CHECK_EQ(LevelFollowTarget(s), 0u);
    for (auto busy : {&LevelFollowState::inCombat, &LevelFollowState::teleporting})
    {
        s = Beside();
        s.*busy = true;
        CHECK_EQ(LevelFollowTarget(s), 0u);
    }
}

LEEROY_TEST(LevelFollow_RecordsTheOldLevelBeforeItChanges)
{
    std::vector<std::string> steps;
    auto const record = [&](std::uint32_t from, std::uint32_t to)
    {
        steps.push_back("record " + std::to_string(from) + " " + std::to_string(to));
        return true;
    };
    auto const give = [&](std::uint32_t to) { steps.push_back("give " + std::to_string(to)); };
    CHECK(LiftToHisLevel(Beside(), record, give) == LevelLift::Lifted);
    CHECK(steps == std::vector<std::string>({"record 80 85", "give 85"}));

    steps.clear();
    auto s = Beside();
    s.level = 85;
    CHECK(LiftToHisLevel(s, record, give) == LevelLift::None);
    CHECK(steps.empty());
}

LEEROY_TEST(LevelFollow_WithoutAReceiptTheLevelStays)
{
    bool given = false;
    CHECK(LiftToHisLevel(Beside(), [](std::uint32_t, std::uint32_t) { return false; },
        [&](std::uint32_t) { given = true; }) == LevelLift::Unrecorded);
    CHECK(!given);
}

LEEROY_TEST(LevelFollow_ReadsTheMapList)
{
    auto const maps = ParseLevelFollowMaps("960, 645 961,,960");
    CHECK(maps.ids == std::set<std::uint32_t>({645, 960, 961}));
    CHECK_EQ(maps.bad, 0u);
    CHECK(ParseLevelFollowMaps("").ids.empty());
    CHECK_EQ(ParseLevelFollowMaps(" , ").bad, 0u);
}

LEEROY_TEST(LevelFollow_DefaultMapsAreTheDungeonsPastLevel80)
{
    // Temple of the Jade Serpent (960), Blackrock Caverns (645), Throne of the Tides (643), The Stonecore (725) and The
    // Vortex Pinnacle (657): the compiled-in default, which mod_leeroy.conf.dist repeats.
    auto const maps = ParseLevelFollowMaps(kLevelFollowMapsDefault);
    CHECK(maps.ids == std::set<std::uint32_t>({643, 645, 657, 725, 960}));
    CHECK_EQ(maps.bad, 0u);
}

LEEROY_TEST(LevelFollow_LeavesOutWhatIsNoMapId)
{
    auto const maps = ParseLevelFollowMaps("960, jade, 645x, -1, 0, 99999999999, 645");
    CHECK(maps.ids == std::set<std::uint32_t>({645, 960}));
    CHECK_EQ(maps.bad, 5u);
}

LEEROY_TEST(LevelFollow_RestoreGivesBackOnlyALowerOldLevel)
{
    CHECK(LevelRestoreRefusal(Lifted()).empty());
    auto s = Lifted();
    s.level = 80;
    CHECK_EQ(LevelRestoreRefusal(s), "not_above");
    s.level = 79;
    CHECK_EQ(LevelRestoreRefusal(s), "not_above");
}

LEEROY_TEST(LevelFollow_RestoreWaitsForHerAndNeverFightsTheRule)
{
    auto s = Lifted();
    s.online = false;
    CHECK_EQ(LevelRestoreRefusal(s), "offline");
    s = Lifted();
    s.withHim = true;
    CHECK_EQ(LevelRestoreRefusal(s), "with_him");
    s = Lifted();
    s.teleporting = true;
    CHECK_EQ(LevelRestoreRefusal(s), "teleporting");
    s = Lifted();
    s.alive = false;
    CHECK_EQ(LevelRestoreRefusal(s), "dead");
    s = Lifted();
    s.inCombat = true;
    CHECK_EQ(LevelRestoreRefusal(s), "in_combat");
}
