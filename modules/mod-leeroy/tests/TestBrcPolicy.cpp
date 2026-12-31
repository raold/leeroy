// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyBrcPolicy.h"
#include "TestHarness.h"

#include <cstdint>
#include <fstream>
#include <iterator>
#include <map>
#include <regex>
#include <set>
#include <string>
#include <utility>
#include <vector>

using namespace Leeroy::Brc;

LEEROY_TEST(BrcPolicy_EncounterLine)
{
    CHECK_EQ(EncounterLine("romogg", "engage", 0, 5, 0),
        "brc_encounter boss=romogg event=engage ms=0 alive=5 deaths=0");
    CHECK_EQ(EncounterLine("obsidius", "wipe", 61250, 0, 5),
        "brc_encounter boss=obsidius event=wipe ms=61250 alive=0 deaths=5");
    CHECK_EQ(EncounterLine("corla", "done", 4294967295u, 3, 2),
        "brc_encounter boss=corla event=done ms=4294967295 alive=3 deaths=2");
}

// What each boss state change writes: a pull, a wipe, a kill, and nothing for what is not a fight's beginning or end.
LEEROY_TEST(BrcPolicy_EncounterEvents)
{
    CHECK_EQ(EncounterEvent(State::NotStarted, State::InProgress), "engage");
    CHECK_EQ(EncounterEvent(State::InProgress, State::NotStarted), "wipe");
    CHECK_EQ(EncounterEvent(State::InProgress, State::Done), "done");
    CHECK_EQ(EncounterEvent(State::NotStarted, State::Done), "done"); // a boss killed without a pull, by a command
    CHECK_EQ(EncounterEvent(State::Loading, State::NotStarted), "");
    CHECK_EQ(EncounterEvent(State::Loading, State::Done), "");
    CHECK_EQ(EncounterEvent(State::Done, State::NotStarted), "");
    CHECK_EQ(EncounterEvent(State::InProgress, State::InProgress), "");
}

// Raz moves on one area at a time, and only once the boss before that area is dead.
LEEROY_TEST(BrcPolicy_RazMovesOnOnlyPastADeadBoss)
{
    CHECK(RazMayMove(0, 1, true));
    CHECK(RazMayMove(1, 2, true));
    CHECK(!RazMayMove(0, 1, false));
    CHECK(!RazMayMove(1, 2, false));
    CHECK(!RazMayMove(1, 1, true));  // the same trigger twice summons no second Raz
    CHECK(!RazMayMove(2, 1, true));
    CHECK(!RazMayMove(0, 2, true));
}

LEEROY_TEST(BrcPolicy_SavedRazAreaOutOfRangeIsTheFirst)
{
    CHECK_EQ(RazArea(0), 0u);
    CHECK_EQ(RazArea(2), 2u);
    CHECK_EQ(RazArea(3), 0u);
    CHECK_EQ(RazArea(4294967295u), 0u);
}

// Corla's beam comes from far behind a kneeling zealot. Whoever stands in it nearest its source takes it for them.
LEEROY_TEST(BrcPolicy_BeamHitsTheNearestPlayerInIt)
{
    Point const source{ 573.7f, 905.2f };
    Point const zealot{ 585.0f, 982.9f };
    Point const besideZealot{ 584.6f, 980.0f };
    Point const fartherOut{ 584.1f, 976.5f };
    CHECK(BeamTarget(source, zealot, { besideZealot }) == 0u);
    CHECK(BeamTarget(source, zealot, { besideZealot, fartherOut }) == 1u);
    CHECK(BeamTarget(source, zealot, { fartherOut, besideZealot }) == 0u);
}

LEEROY_TEST(BrcPolicy_PlayerBesideTheBeamIsIgnored)
{
    Point const source{ 0.0f, 0.0f };
    Point const zealot{ 0.0f, 80.0f };
    CHECK(BeamTarget(source, zealot, { { 1.4f, 76.0f } }) == 0u);
    CHECK(!BeamTarget(source, zealot, { { 1.6f, 76.0f } }));
    CHECK(!BeamTarget(source, zealot, { { -1.6f, 76.0f } }));
    CHECK(BeamTarget(source, zealot, { { 1.6f, 70.0f }, { 0.0f, 76.0f } }) == 1u);
}

LEEROY_TEST(BrcPolicy_NobodyInTheBeamMeansTheZealot)
{
    Point const source{ 0.0f, 0.0f };
    Point const zealot{ 0.0f, 80.0f };
    CHECK(!BeamTarget(source, zealot, {}));
    CHECK(!BeamTarget(source, zealot, { { 0.0f, 84.0f } })); // fighting Corla, on the zealot's other side
    CHECK(!BeamTarget(source, zealot, { { 0.0f, -2.0f } })); // behind the source
    CHECK(!BeamTarget(zealot, zealot, { { 0.0f, 80.0f } })); // no beam at all
}

// 2026-12-31: two members were under the floor when the chains took them. The floor was looked for from their own height,
// so they were set down on the terrain 680 yards below Rom'ogg instead of beside him.
LEEROY_TEST(BrcPolicy_TheChainsSetAPlayerDownOnRomoggsFloor)
{
    Spot const romogg{ 192.0f, 904.0f, 191.4f };
    Point const place{ 189.0f, 904.0f };
    auto const lands = [&](float floor, Spot const& at)
    {
        Spot const got = ChainLanding(romogg, place, floor);
        return got.x == at.x && got.y == at.y && got.z == at.z;
    };
    CHECK(lands(191.4f, { 189.0f, 904.0f, 191.4f }));
    CHECK(lands(190.8f, { 189.0f, 904.0f, 190.8f }));  // the step round the middle of his room
    CHECK(lands(193.0f, { 189.0f, 904.0f, 193.0f }));
    CHECK(lands(186.4f, romogg));                      // a gap, with another floor 5 yards below
    CHECK(lands(-489.1f, romogg));                     // the terrain under the dungeon
    CHECK(lands(-100000.0f, romogg));                  // no ground at all
    CHECK(lands(195.0f, romogg));                      // something above him
}

// The script asks for that floor from Rom'ogg's height, never from the player's.
LEEROY_TEST(BrcPolicy_TheChainsLookForTheFloorFromRomogg)
{
    std::ifstream in(LEEROY_SOURCE "/Dungeons/BlackrockCaverns/Romogg.cpp");
    std::string const text{std::istreambuf_iterator<char>(in), {}};
    auto const from = text.find("class spell_romogg_chains_of_woe_teleport_dest");
    CHECK(from != std::string::npos);
    std::string const landing = text.substr(from, text.find("void Register()", from) - from);
    CHECK(landing.find("Unit* romogg = GetExplTargetUnit();") != std::string::npos);
    CHECK(landing.find("romogg->GetPositionZ() + 5.0f") != std::string::npos);
    CHECK(landing.find("ChainLanding(") != std::string::npos);
    CHECK(landing.find("player->GetPositionZ()") == std::string::npos);
}

// Obsidius can't be fought while a warden lives. Living ones are counted, so a wipe or a restart locks nobody out.
LEEROY_TEST(BrcPolicy_ObsidiusWaitsForHisWardens)
{
    CHECK(ObsidiusLocked(7, 0));
    CHECK(ObsidiusLocked(1, 1));
    CHECK(!ObsidiusLocked(0, 0)); // dead before the last restart, with Raz still caged
    CHECK(!ObsidiusLocked(3, 2)); // Raz reached him and killed his guards
}

// What a boss leaves on players when they die with a mechanic in flight, checked against the boss's own script
// rather than a copy of the table: each aura is a spell that script declares, and none is one its creatures only cast
// on themselves. Lava Drool is the exception: cast on the puppy, its pool burns the players in it.
LEEROY_TEST(BrcPolicy_PlayerAurasComeFromTheBossScripts)
{
    std::pair<std::uint32_t, char const*> const bosses[] = {
        { 0, "Romogg.cpp" }, { 1, "Corla.cpp" }, { 2, "Karsh.cpp" }, { 3, "Beauty.cpp" }, { 4, "Obsidius.cpp" }
    };
    std::uint32_t const poolAroundCaster = 76628;
    std::regex const declaration(R"((SPELL_\w+)\s*=\s*(\d+))");
    std::regex const selfCast(R"(DoCastSelf\((SPELL_\w+))");
    std::string problems;
    for (auto const& [boss, file] : bosses)
    {
        std::ifstream in(std::string(LEEROY_SOURCE "/Dungeons/BlackrockCaverns/") + file);
        std::string const text{std::istreambuf_iterator<char>(in), {}};
        CHECK(!text.empty());
        std::map<std::string, std::uint32_t> declared;
        for (std::sregex_iterator it(text.begin(), text.end(), declaration), end; it != end; ++it)
            declared[(*it)[1].str()] = static_cast<std::uint32_t>(std::stoul((*it)[2].str()));
        std::set<std::uint32_t> ids, onSelf;
        for (auto const& [name, id] : declared)
            ids.insert(id);
        for (std::sregex_iterator it(text.begin(), text.end(), selfCast), end; it != end; ++it)
            if (auto found = declared.find((*it)[1].str()); found != declared.end())
                onSelf.insert(found->second);
        for (std::uint32_t aura : PlayerAuras(boss))
        {
            if (!ids.count(aura))
                problems += std::string(file) + " does not declare " + std::to_string(aura) + "; ";
            if (onSelf.count(aura) && aura != poolAroundCaster)
                problems += std::string(file) + " casts " + std::to_string(aura) + " on its own creature; ";
        }
    }
    CHECK_EQ(problems, std::string());
    CHECK(PlayerAuras(5).empty());
    CHECK(PlayerAuras(99).empty());
}

// The flame callers' two posts and their cyclones, as Trash.cpp places them. A caller clears the fire cyclones left at
// its own post, never the other post's.
LEEROY_TEST(BrcPolicy_ACallerClearsOnlyTheCyclonesOfItsPost)
{
    Point const posts[] = { { 172.762f, 1086.17f }, { 247.519f, 1081.44f } };
    Point const cyclones[2][3] = {
        { { 162.5990f, 1085.321f }, { 170.5469f, 1063.403f }, { 191.2326f, 1100.160f } },
        { { 228.0816f, 1106.000f }, { 252.8351f, 1095.127f }, { 253.6476f, 1070.226f } }
    };
    for (int post = 0; post < 2; ++post)
        for (int other = 0; other < 2; ++other)
            for (Point const& cyclone : cyclones[other])
                CHECK_EQ(CycloneOfPost(cyclone, posts[post]), post == other);
}
