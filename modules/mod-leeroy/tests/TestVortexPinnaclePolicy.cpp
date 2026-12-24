// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyVortexPinnaclePolicy.h"
#include "TestHarness.h"

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <fstream>
#include <iterator>
#include <limits>
#include <optional>
#include <string>
#include <vector>

using namespace Leeroy::VortexPinnacle;

namespace
{
// The spots, as dungeons.json and TDB's spell_target_position give them.
constexpr Point Arrival = { -337.627f, 15.3073f, 626.979f, 3.89208f };    // the portal's arrival (6612)
constexpr Point L1 = { -906.08f, -176.514f, 664.505f, 2.86234f };         // 89499, island B
constexpr Point L2 = { -1193.67f, 472.835f, 634.865f, 0.506145f };        // 89501, island C
constexpr Point SpotA = { -361.017f, -6.35938f, 632.781f, 0.0f };         // 89526, island A

bool Same(Point const& a, Point const& b)
{
    return a.x == b.x && a.y == b.y && a.z == b.z && a.o == b.o;
}

bool Same(std::optional<Point> const& a, Point const& b)
{
    return a && Same(*a, b);
}

// Every combination of the three bosses' deaths.
std::vector<BossStates> AllStates()
{
    std::vector<BossStates> all;
    for (int mask = 0; mask < 8; ++mask)
        all.push_back({ (mask & 1) != 0, (mask & 2) != 0, (mask & 4) != 0 });
    return all;
}

std::string ReadVortexPinnacle(char const* file)
{
    std::ifstream in(std::string(LEEROY_SOURCE "/Dungeons/VortexPinnacle/") + file);
    return std::string{std::istreambuf_iterator<char>(in), {}};
}

// The braces after the first `head` in `text`, with what they hold; empty when there is no such head.
std::string Block(std::string const& text, std::string const& head)
{
    std::size_t const at = text.find(head);
    std::size_t const open = at == std::string::npos ? at : text.find('{', at);
    int depth = 0;
    for (std::size_t i = open; i < text.size(); ++i)
    {
        if (text[i] == '{')
            ++depth;
        else if (text[i] == '}' && --depth == 0)
            return text.substr(open, i - open + 1);
    }

    return std::string();
}

bool Has(std::string const& text, std::string const& what)
{
    return text.find(what) != std::string::npos;
}

HangRead Hanging()
{
    HangRead read;
    read.z = 630.0f;
    read.groundZ = InvalidHeight;
    read.stillMs = 2000;
    return read;
}

BlastRead WalkingOut()
{
    BlastRead read;
    read.removeModeDefault = true;
    read.altairusInCombat = true;
    read.stalkerAlive = true;
    read.targetAlive = true;
    return read;
}
}

LEEROY_TEST(VortexPinnaclePolicy_EncounterLine)
{
    CHECK_EQ(EncounterLine("altairus", "wipe", 61000, 2, 3),
        std::string("vp_encounter boss=altairus event=wipe ms=61000 alive=2 deaths=3"));
}

// Decision 2: each slipstream lands only once its own boss is dead, whatever the others' states.
LEEROY_TEST(VortexPinnaclePolicy_SlipstreamLiveOnlyAtItsBossDone)
{
    for (BossStates const& states : AllStates())
    {
        auto const check = [&](std::uint32_t trigger, bool live, Point const& lands)
        {
            std::optional<Point> const arrival = SlipstreamArrival(trigger, states);
            CHECK(live ? Same(arrival, lands) : !arrival);
        };
        check(30004, states.ertanDone, L1);
        check(30005, states.altairusDone, L2);
        check(30006, states.asaadDone, Arrival);
        check(30007, states.ertanDone, L1);
        check(30008, states.altairusDone, L2);
        CHECK(!SlipstreamArrival(6612, states));
        CHECK(!SlipstreamArrival(30003, states));
        CHECK(!SlipstreamArrival(30009, states));
        CHECK(!SlipstreamArrival(6651, states));
    }
}

// Each catch box names its island, by id and by a point inside it; a point just beside a box, along each of its own
// axes or over it, is in none (the turn's direction matters: 6477, 6652 and 6661 would hold a beside point under the
// opposite turn).
LEEROY_TEST(VortexPinnaclePolicy_CatchSpotByBox)
{
    struct Box
    {
        std::uint32_t trigger;
        Island island;
        float x, y, z, length, width, height, o;
    };
    Box const boxes[] = {
        { 6477, Island::Entrance, -548.262f, -65.316f, 515.0f, 650.0f, 550.0f, 200.0f, 0.2036f },
        { 6651, Island::Altairus, -945.635f, -165.389f, 640.0f, 275.0f, 275.0f, 40.0f, 5.539f },
        { 6652, Island::Altairus, -1179.78f, 41.83f, 676.0f, 500.0f, 375.0f, 30.0f, 5.539f },
        { 6660, Island::Asaad, -1122.7f, 498.941f, 617.0f, 280.0f, 300.0f, 30.0f, 5.539f },
        { 6661, Island::Asaad, -929.373f, 619.988f, 682.0f, 280.0f, 275.0f, 30.0f, 5.539f },
        { 6663, Island::Asaad, -726.688f, 469.625f, 628.0f, 300.0f, 300.0f, 30.0f, 5.539f },
        { 6667, Island::Asaad, -1000.0f, 395.0f, 643.5f, 80.0f, 160.0f, 20.0f, 5.539f },
    };
    for (Box const& box : boxes)
    {
        CHECK(IslandOfCatchTrigger(box.trigger) == box.island);
        auto const at = [&box](float along, float across, float up)
        {
            return IslandOfCatchBox(box.x + std::cos(box.o) * along + std::cos(box.o + 1.5707964f) * across,
                box.y + std::sin(box.o) * along + std::sin(box.o + 1.5707964f) * across, box.z + up);
        };
        CHECK(at(0.0f, 0.0f, 0.0f) == box.island);
        CHECK(at(box.length / 2 - 1.0f, 0.0f, 0.0f) == box.island);
        CHECK(at(0.0f, box.width / 2 - 1.0f, 0.0f) == box.island);
        CHECK(at(0.0f, 0.0f, box.height / 2 - 1.0f) == box.island);
        CHECK(!at(box.length / 2 + 1.0f, 0.0f, 0.0f));
        CHECK(!at(0.0f, box.width / 2 + 1.0f, 0.0f));
        CHECK(!at(0.0f, 0.0f, box.height / 2 + 1.0f));
    }

    CHECK(!IslandOfCatchTrigger(6610));   // the exit
    CHECK(!IslandOfCatchTrigger(6612));   // the entrance
    CHECK(!IslandOfCatchTrigger(30004));  // a slipstream
    CHECK(!IslandOfCatchBox(Arrival.x, Arrival.y, Arrival.z));
    CHECK(!IslandOfCatchBox(L1.x, L1.y, L1.z));
    CHECK(!IslandOfCatchBox(L2.x, L2.y, L2.z));
}

// r1 C3: a hanging member goes back to the island they last stood on, never the nearest anchor (Ertan's ring is nearer
// L1 than the arrival); a box names its own island over the last grounded one.
LEEROY_TEST(VortexPinnaclePolicy_CatchIslandIsTheLastGroundedIsland)
{
    std::optional<Island> const ertansRing = IslandOfGround(-719.6f, 4.3f);
    std::optional<Island> const asaadsPlatform = IslandOfGround(-622.7f, 503.5f);
    CHECK(ertansRing == Island::Entrance);
    CHECK(asaadsPlatform == Island::Asaad);
    CHECK(IslandOfGround(L1.x, L1.y) == Island::Altairus);
    CHECK(!IslandOfGround(-1000.0f, 395.0f));  // over the void between B and C, above catch box 6667

    CHECK(CatchIsland(std::nullopt, ertansRing) == Island::Entrance);
    CHECK(CatchIsland(std::nullopt, asaadsPlatform) == Island::Asaad);
    CHECK(CatchIsland(Island::Altairus, Island::Asaad) == Island::Altairus);
    CHECK(CatchIsland(Island::Entrance, Island::Asaad) == Island::Entrance);
    CHECK(CatchIsland(std::nullopt, std::nullopt) == Island::Entrance);
    CHECK(Same(CatchSpot(Island::Entrance), SpotA));
    CHECK(Same(CatchSpot(Island::Altairus), L1));
    CHECK(Same(CatchSpot(Island::Asaad), L2));
}

// r1 M9: still for 2 s, over no floor or 10 yd above one; nobody flying, being moved, dead or a GM.
LEEROY_TEST(VortexPinnaclePolicy_HangingOverTheVoidIsCaught)
{
    CHECK(HangingOverTheVoid(Hanging()));

    HangRead read = Hanging();
    read.stillMs = 1999;
    CHECK(!HangingOverTheVoid(read));

    read = Hanging();
    read.groundZ = -200000.0f;  // VMAP_INVALID_HEIGHT_VALUE, below the core's invalid height
    CHECK(HangingOverTheVoid(read));
    read.groundZ = read.z - 10.0f;
    CHECK(HangingOverTheVoid(read));
    read.groundZ = read.z - 9.9f;
    CHECK(!HangingOverTheVoid(read));

    auto const without = [](auto change)
    {
        HangRead r = Hanging();
        change(r);
        return HangingOverTheVoid(r);
    };
    CHECK(!without([](HangRead& r) { r.flying = true; }));
    CHECK(!without([](HangRead& r) { r.teleporting = true; }));
    CHECK(!without([](HangRead& r) { r.alive = false; }));
    CHECK(!without([](HangRead& r) { r.splineActive = true; }));
    CHECK(!without([](HangRead& r) { r.gm = true; }));
}

LEEROY_TEST(VortexPinnaclePolicy_StandingOnAFloorIsNeverCaught)
{
    for (std::uint32_t still : { 0u, 1999u, 2000u, 60000u, std::numeric_limits<std::uint32_t>::max() })
    {
        HangRead read = Hanging();
        read.groundZ = read.z - 0.5f;
        read.stillMs = still;
        CHECK(!HangingOverTheVoid(read));
    }
}

// Decision 14, r1 I4, r2 M-N3: only walking out, in the fight, by the aura's own measure.
LEEROY_TEST(VortexPinnaclePolicy_LightningBlastOnlyOnWalkingOut)
{
    CHECK(LightningBlastOnRemoval(WalkingOut()));

    auto const without = [](auto change)
    {
        BlastRead r = WalkingOut();
        change(r);
        return LightningBlastOnRemoval(r);
    };
    CHECK(!without([](BlastRead& r) { r.altairusInCombat = false; }));     // an evade, Altairus dead
    CHECK(!without([](BlastRead& r) { r.altairusEvading = true; }));
    CHECK(!without([](BlastRead& r) { r.stalkerAlive = false; }));         // summons.DespawnAll
    CHECK(!without([](BlastRead& r) { r.removeModeDefault = false; }));    // a cleanup, EXPIRE included
    CHECK(!without([](BlastRead& r) { r.targetAlive = false; }));
    CHECK(!without([](BlastRead& r) { r.targetTeleporting = true; }));
    CHECK(!without([](BlastRead& r) { r.targetWithinSafeArea = true; }));  // still inside by IsWithinDistInMap
    CHECK(!without([](BlastRead& r) { r.msSinceCaught = 1000; }));         // our own catch
    CHECK(!without([](BlastRead& r) { r.msSinceCaught = 1999; }));
    CHECK(without([](BlastRead& r) { r.msSinceCaught = 2000; }));
}

// r2 M-N3, Task 5 review I1: Altairus's script measures the walk-out exactly as Safe Area's enemy aura does
// (GridNotifiers.h:1132): from the stalker, 3D, the stalker's own size left out and the member's counted. Never in 2D.
LEEROY_TEST(VortexPinnacleSource_BlastRangeUsesTheAurasMeasure)
{
    std::string const altairus = ReadVortexPinnacle("Altairus.cpp");
    std::size_t const at = altairus.find("targetWithinSafeArea");
    CHECK(at != std::string::npos);
    std::string const fill = at == std::string::npos ? std::string() : altairus.substr(at, 200);
    CHECK(Has(fill, "stalker->IsWithinDistInMap(target, radius, true, false, true)"));
    CHECK(!Has(fill, "IsWithinDistInMap(stalker, radius)"));
    CHECK(!Has(altairus, "Dist2d"));
    CHECK(!Has(altairus, "GetDistance2d"));
    CHECK(!Has(altairus, "IsInDist2d"));
}

// Trash that dies after its boss stays dead however it leaves: the core saves its respawn from its delay right after
// OnUnitDeath. A despawn 3 s later never came for a Skyfall Star and its Skyfall, which leave at once (Trash.cpp).
LEEROY_TEST(VortexPinnacleSource_LateTrashDeathSetsItsRespawnDelay)
{
    std::string const death = Block(ReadVortexPinnacle("Instance.cpp"), "void OnUnitDeath(Unit* unit) override");
    CHECK(Has(death, "TrashBossOf(creature)"));
    CHECK(Has(death, "creature->SetRespawnDelay(YEAR);"));
    CHECK(!Has(death, "DespawnOrUnsummon"));
}

// r1 I2: whoever comes in on an island whose leg is not live goes to the arrival, from each of the six teleports into
// 657 and in every state.
LEEROY_TEST(VortexPinnaclePolicy_EntryOnALegNotLiveGoesToTheArrival)
{
    struct Target
    {
        std::uint32_t trigger;  // the teleport row that lands there
        Point lands;
        Island island;
    };
    Target const targets[] = {
        { 6612, Arrival, Island::Entrance },
        { 30004, L1, Island::Altairus },
        { 30005, L2, Island::Asaad },
        { 30006, Arrival, Island::Entrance },
        { 30007, L1, Island::Altairus },
        { 30008, L2, Island::Asaad },
    };
    for (Target const& target : targets)
    {
        std::optional<Island> const ground = IslandOfGround(target.lands.x, target.lands.y);
        CHECK(ground == target.island);
        for (BossStates const& states : AllStates())
        {
            bool const notLive = (target.island == Island::Altairus && !states.ertanDone)
                || (target.island == Island::Asaad && !states.altairusDone);
            std::optional<Point> const moved = RelocateOnEnter(ground, states);
            CHECK(notLive ? Same(moved, Arrival) : !moved);
        }
    }

    for (BossStates const& states : AllStates())
        CHECK(!RelocateOnEnter(std::nullopt, states));
}

// r2 M-N1: no catch, by box or hanging, lands a member on an island before its leg.
LEEROY_TEST(VortexPinnaclePolicy_CatchNeverLandsOnAnIslandNotLive)
{
    BossStates none;
    BossStates ertan;
    ertan.ertanDone = true;
    BossStates both = ertan;
    both.altairusDone = true;

    CHECK(Same(CatchLanding(CatchIsland(IslandOfCatchTrigger(6652), std::nullopt), none), SpotA));
    CHECK(Same(CatchLanding(CatchIsland(IslandOfCatchTrigger(6652), std::nullopt), ertan), L1));
    CHECK(Same(CatchLanding(CatchIsland(IslandOfCatchTrigger(6663), std::nullopt), ertan), SpotA));
    CHECK(Same(CatchLanding(CatchIsland(IslandOfCatchTrigger(6663), std::nullopt), both), L2));
    CHECK(Same(CatchLanding(CatchIsland(IslandOfCatchTrigger(6477), std::nullopt), none), SpotA));

    CHECK(Same(CatchLanding(CatchIsland(std::nullopt, Island::Altairus), none), SpotA));
    CHECK(Same(CatchLanding(CatchIsland(std::nullopt, Island::Altairus), ertan), L1));
    CHECK(Same(CatchLanding(CatchIsland(std::nullopt, Island::Asaad), ertan), SpotA));
    CHECK(Same(CatchLanding(CatchIsland(std::nullopt, Island::Asaad), both), L2));

    CHECK(LandingIsland(Island::Asaad, ertan) == Island::Entrance);
    CHECK(LandingIsland(Island::Asaad, both) == Island::Asaad);
    CHECK(LandingIsland(Island::Entrance, none) == Island::Entrance);
}

// r1 I1: the slipstream script treats bots and clients alike.
LEEROY_TEST(VortexPinnacleSource_SlipstreamIgnoresWhoSendsIt)
{
    std::string const script = Block(ReadVortexPinnacle("Trash.cpp"), "class at_vp_slipstream");
    CHECK(!script.empty());
    CHECK(Has(script, "SlipstreamArrival("));
    for (char const* kind : { "IsBot", "IsHeadless", "GetSession", "Playerbot", "GET_PLAYERBOT_AI", "IsGameMaster" })
        CHECK(!Has(script, kind));
}

LEEROY_TEST(VortexPinnaclePolicy_TrashGroupsStopAtTheirBossDone)
{
    CHECK_EQ(TrashGroup(0), 65701u);
    CHECK_EQ(TrashGroup(1), 65702u);
    CHECK_EQ(TrashGroup(2), 65703u);
    CHECK_EQ(TrashGroup(3), 0u);
    CHECK(TrashGroupSpawns(Encounter::NotStarted));
    CHECK(TrashGroupSpawns(Encounter::InProgress));
    CHECK(TrashGroupSpawns(Encounter::Fail));
    CHECK(TrashGroupSpawns(Encounter::Special));
    CHECK(TrashGroupSpawns(Encounter::ToBeDecided));
    CHECK(!TrashGroupSpawns(Encounter::Done));
}

// r1 I6: no hit, strong every tick; a hit, 20 quiet, 10 weak, then strong; a hit within 10 s of the last one does
// nothing, one 10 s or more after it starts over.
LEEROY_TEST(VortexPinnaclePolicy_GaleCycle)
{
    GaleCounter gale;
    for (int i = 0; i < 5; ++i)
        CHECK(GaleTick(gale) == GalePhase::Strong);

    GaleHit(gale, 1000);
    for (int i = 0; i < 5; ++i)
        CHECK(GaleTick(gale) == GalePhase::Quiet);
    GaleHit(gale, 10999);  // ignored: 15 quiet ticks left
    for (int i = 0; i < 15; ++i)
        CHECK(GaleTick(gale) == GalePhase::Quiet);
    for (int i = 0; i < 10; ++i)
        CHECK(GaleTick(gale) == GalePhase::Weak);
    CHECK(GaleTick(gale) == GalePhase::Strong);

    GaleHit(gale, 11000);  // 10 s after the last hit taken
    for (int i = 0; i < 20; ++i)
        CHECK(GaleTick(gale) == GalePhase::Quiet);
    GaleHit(gale, 30000);  // as the weak ticks begin: starts over
    for (int i = 0; i < 20; ++i)
        CHECK(GaleTick(gale) == GalePhase::Quiet);
    for (int i = 0; i < 10; ++i)
        CHECK(GaleTick(gale) == GalePhase::Weak);
    CHECK(GaleTick(gale) == GalePhase::Strong);

    GaleCounter wrapped;
    GaleHit(wrapped, std::numeric_limits<std::uint32_t>::max() - 1000);
    GaleHit(wrapped, 5000);  // 6001 ms later, across the clock's wrap: ignored
    for (int i = 0; i < 20; ++i)
        CHECK(GaleTick(wrapped) == GalePhase::Quiet);
}

// A restart between Ertan's death and the B leg keeps the leg open; a fight in flight comes back not started. The
// literals are the core's own saves (InstanceScript::GetSaveData: each header character, then each boss's state, each
// followed by a space).
LEEROY_TEST(VortexPinnaclePolicy_SaveDataRoundTrips)
{
    Encounters const ertanDead = { Encounter::Done, Encounter::NotStarted, Encounter::NotStarted };
    std::optional<Encounters> const loaded = ParseSave("V P 3 0 0 ");
    CHECK(loaded && *loaded == ertanDead);
    BossStates const states = loaded ? BossStates{ (*loaded)[0] == Encounter::Done, (*loaded)[1] == Encounter::Done,
        (*loaded)[2] == Encounter::Done } : BossStates{};
    CHECK(states.ertanDone && !states.altairusDone && !states.asaadDone);
    CHECK(Same(SlipstreamArrival(30004, states), L1));
    CHECK(Same(SlipstreamArrival(30007, states), L1));
    CHECK(!SlipstreamArrival(30005, states));
    CHECK(!RelocateOnEnter(Island::Altairus, states));
    CHECK(Same(RelocateOnEnter(Island::Asaad, states), Arrival));

    std::optional<Encounters> const midFight = ParseSave("V P 3 1 2 ");
    CHECK(midFight && *midFight == Encounters({ Encounter::Done, Encounter::NotStarted, Encounter::NotStarted }));
    std::optional<Encounters> const special = ParseSave("V P 4 3 9 ");
    CHECK(special && *special == Encounters({ Encounter::NotStarted, Encounter::Done, Encounter::ToBeDecided }));
    CHECK(ParseSave("V P 3 3 3 ") == Encounters({ Encounter::Done, Encounter::Done, Encounter::Done }));
    // A save the core never writes: it would read an uninitialised number past its end.
    CHECK(!ParseSave("V P 3 "));
    CHECK(ParseSave("VP 3 0 0") == ertanDead);  // the core skips spaces before each header character
    CHECK(!ParseSave("S C 3 3 3 "));
    CHECK(!ParseSave(""));
}
