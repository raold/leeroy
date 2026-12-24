// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyGrimBatolPolicy.h"
#include "TestHarness.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <initializer_list>
#include <optional>
#include <string>
#include <vector>

using namespace Leeroy::GrimBatol;

namespace
{
// Synthetic catch tables, nothing of Grim Batol's own (Task 2 places those): a trench whose box runs 20 yd either way
// along x, the trench floor beside it, the cylinder under a sphere further east, and two raised islands to the west,
// one within knockback reach of a fight and one out of it. Each band tops out 6 yd under its deck at z 268.8.
constexpr std::array<RegionShape, 3> SyntheticShapes = {
    RegionShape{ RegionTrench6023, OrientedBox(0.0f, 0.0f, 20.0f, 6.0f, 0.0f, 185.0f, 262.8f) },
    RegionShape{ RegionTrench6023, VerticalCylinder(0.0f, 40.0f, 15.0f, 185.0f, 262.8f) },
    RegionShape{ RegionDrakeLedge, VerticalCylinder(100.0f, 0.0f, 30.0f, 185.3f, 263.0f) }
};

constexpr std::array<Island, 2> SyntheticIslands = {
    Island{ VerticalCylinder(-60.0f, 0.0f, 5.0f, 270.0f, 290.0f), RegionTrench6023 },
    Island{ VerticalCylinder(-60.0f, 80.0f, 5.0f, 270.0f, 290.0f), std::nullopt }
};

CatchTables Synthetic()
{
    return CatchTables{ SyntheticShapes, SyntheticIslands };
}

// A member hanging over nothing: catchable, still for 2 s, not flying, teleporting, on a spline or a GM.
HangRead Hanging()
{
    HangRead read{};
    read.z = 240.0f;
    read.groundZ = InvalidHeightValue;
    read.stillMs = 2000;
    read.catchable = true;
    return read;
}

// Summoned, at her first intro point, landed: phase Two as it runs without a fail-safe.
PairState LandedPair()
{
    PairState state;
    Apply(state, PhaseTwoEdge());
    Apply(state, PosOneSteps());
    Apply(state, LandingSteps());
    return state;
}

// The edges that armed Drahga's casts over a run of steps from phase One, in order.
std::vector<CastsEdge> Armed(std::initializer_list<Step> steps)
{
    PairState state;
    std::vector<CastsEdge> armed;
    for (Step const& step : steps)
    {
        if (std::optional<CastsEdge> edge = DrahgaCastsOn(state, step))
            armed.push_back(*edge);
        Apply(state, step);
    }

    return armed;
}

// A unit's auras as the core ticks them: a periodic aura ticks on its period while it is on the unit, NOT_SELECTABLE or
// not (SpellAuraEffects.cpp:6320-6329).
struct TickingUnit
{
    struct Aura
    {
        bool playerCast = false;
        std::uint32_t periodMs = 0;
        std::uint32_t sinceTickMs = 0;
    };

    std::vector<Aura> auras;
    unsigned playerTicks = 0;

    void Advance(std::uint32_t ms)
    {
        for (Aura& aura : auras)
            for (aura.sinceTickMs += ms; aura.sinceTickMs >= aura.periodMs; aura.sinceTickMs -= aura.periodMs)
                if (aura.playerCast)
                    ++playerTicks;
    }

    void Take(UnitChange const& change)
    {
        if (change.dropPlayerAuras)
            auras.erase(std::remove_if(auras.begin(), auras.end(), [](Aura const& aura) { return aura.playerCast; }),
                auras.end());
    }
};

// The victim as the core treats its stun (Unit::SetControlled, Unit.cpp:14130-14189): applying sets UNIT_STATE_STUNNED;
// releasing clears it only when no stun aura remains. 75056 carries no stun aura, so only other spells' count here, and
// each of those calls SetControlled as it lands and as it goes.
struct CoreVictim
{
    bool stunned = false;
    unsigned stunAuras = 0;

    void SetControlled(bool apply)
    {
        if (apply)
        {
            stunned = true;
            return;
        }

        if (stunAuras > 0)
            return;

        stunned = false;
    }

    void Take(StunCall call)
    {
        if (call == StunCall::Stun)
            SetControlled(true);
        else if (call == StunCall::Release)
            SetControlled(false);
    }

    void AddStunAura()
    {
        ++stunAuras;
        SetControlled(true);
    }

    void RemoveStunAura()
    {
        --stunAuras;
        SetControlled(false);
    }
};
}

// Each of the five TDB zones catches into its own region; the exit and the entrance are no catch.
LEEROY_TEST(GrimBatolPolicy_CatchRegionByTrigger)
{
    CHECK(CatchRegionOfTrigger(6023) == RegionTrench6023);
    CHECK(CatchRegionOfTrigger(6024) == RegionTrench6024);
    CHECK(CatchRegionOfTrigger(6025) == RegionTrench6025);
    CHECK(CatchRegionOfTrigger(6026) == RegionTrench6026);
    CHECK(CatchRegionOfTrigger(6676) == RegionDrakeLedge);
    CHECK(!CatchRegionOfTrigger(6177));
    CHECK(!CatchRegionOfTrigger(6179));
    CHECK(!CatchRegionOfTrigger(0));
}

// Every region a catch can name has a landing, E's at Drahga's border (r1 I1); anything else has none.
LEEROY_TEST(GrimBatolPolicy_EveryRegionHasALanding)
{
    for (std::uint32_t region : { RegionTrench6023, RegionTrench6024, RegionTrench6025, RegionTrench6026,
             RegionDrakeLedge, RegionEastDrop })
        CHECK(!(Landing(region) == Point{}));

    Point const border{ -402.139f, -668.642f, 266.121f };
    CHECK(Landing(RegionEastDrop) == border);
    CHECK(Landing(6177) == Point{});
}

// The machinery under CatchRegionByPoint: a box turns by AzerothCore's rule, a cylinder keeps its radius, and both keep
// their z band, ends included.
LEEROY_TEST(GrimBatolPolicy_ShapesFollowTheCoreBoxRule)
{
    Shape const flat = OrientedBox(0.0f, 0.0f, 20.0f, 6.0f, 0.0f, 0.0f, 10.0f);
    CHECK(Inside(flat, 19.0f, 0.0f, 5.0f));
    CHECK(!Inside(flat, 0.0f, 19.0f, 5.0f));
    CHECK(Inside(flat, 0.0f, 5.5f, 5.0f));
    CHECK(!Inside(flat, 0.0f, 6.5f, 5.0f));

    // A quarter turn: the length runs along y.
    Shape const turned = OrientedBox(0.0f, 0.0f, 20.0f, 6.0f, 1.5707964f, 0.0f, 10.0f);
    CHECK(Inside(turned, 0.0f, 19.0f, 5.0f));
    CHECK(!Inside(turned, 19.0f, 0.0f, 5.0f));

    // 6024's yaw, off the origin: along the box's own axes in, 19 yd along the map's x out.
    float const yaw = 0.55f;
    float const c = std::cos(yaw);
    float const s = std::sin(yaw);
    Shape const slanted = OrientedBox(10.0f, -5.0f, 20.0f, 6.0f, yaw, 0.0f, 10.0f);
    CHECK(Inside(slanted, 10.0f + 19.0f * c, -5.0f + 19.0f * s, 5.0f));
    CHECK(Inside(slanted, 10.0f - 5.5f * s, -5.0f + 5.5f * c, 5.0f));
    CHECK(!Inside(slanted, 10.0f - 6.5f * s, -5.0f + 6.5f * c, 5.0f));
    CHECK(!Inside(slanted, 29.0f, -5.0f, 5.0f));

    CHECK(Inside(flat, 0.0f, 0.0f, 0.0f));
    CHECK(Inside(flat, 0.0f, 0.0f, 10.0f));
    CHECK(!Inside(flat, 0.0f, 0.0f, -0.1f));
    CHECK(!Inside(flat, 0.0f, 0.0f, 10.1f));

    Shape const column = VerticalCylinder(5.0f, 5.0f, 10.0f, 0.0f, 10.0f);
    CHECK(Inside(column, 14.9f, 5.0f, 5.0f));
    CHECK(!Inside(column, 15.1f, 5.0f, 5.0f));
    CHECK(Inside(column, 12.0f, 12.0f, 5.0f));  // 9.9 yd off on the diagonal
    CHECK(!Inside(column, 12.2f, 12.2f, 5.0f)); // 10.2 yd
    CHECK(!Inside(column, 5.0f, 5.0f, 10.1f));
}

// Synthetic stand-in for CatchRegionByPoint (Task 2 places the real shapes): in a region's box or on its floor beside
// it, its region; under the sphere, its region; above the band, nothing; an island within reach gives its region, one
// out of reach nothing, and both are listed islands.
LEEROY_TEST(GrimBatolPolicy_SyntheticCatchRegionByPoint)
{
    CatchTables const tables = Synthetic();
    CHECK(CatchRegionOfPoint(tables, 0.0f, 0.0f, 236.5f) == RegionTrench6023);
    CHECK(CatchRegionOfPoint(tables, 0.0f, 40.0f, 200.0f) == RegionTrench6023);
    CHECK(CatchRegionOfPoint(tables, 100.0f, 0.0f, 193.0f) == RegionDrakeLedge);

    CHECK(CatchRegionOfPoint(tables, 0.0f, 0.0f, 262.8f) == RegionTrench6023);
    CHECK(!CatchRegionOfPoint(tables, 0.0f, 0.0f, 262.9f));

    CHECK(CatchRegionOfPoint(tables, -60.0f, 0.0f, 280.0f) == RegionTrench6023);
    CHECK(!CatchRegionOfPoint(tables, -60.0f, 80.0f, 280.0f));
    CHECK(OnListedIsland(tables, -60.0f, 0.0f, 280.0f));
    CHECK(OnListedIsland(tables, -60.0f, 80.0f, 280.0f));
    CHECK(!OnListedIsland(tables, 0.0f, 0.0f, 236.5f));

    CHECK(!CatchRegionOfPoint(tables, -30.0f, -30.0f, 268.8f));

    CatchTables const none{};
    CHECK(!CatchRegionOfPoint(none, 0.0f, 0.0f, 236.5f));
    CHECK(!OnListedIsland(none, -60.0f, 0.0f, 280.0f));

    // Shapes of two regions over one point: the first in table order.
    std::array<RegionShape, 2> const overlap = {
        RegionShape{ RegionTrench6024, VerticalCylinder(0.0f, 0.0f, 10.0f, 0.0f, 10.0f) },
        RegionShape{ RegionTrench6025, VerticalCylinder(0.0f, 0.0f, 10.0f, 0.0f, 10.0f) }
    };
    CatchTables const overlapping{ overlap, {} };
    CHECK(CatchRegionOfPoint(overlapping, 0.0f, 0.0f, 5.0f) == RegionTrench6024);
}

// Synthetic stand-in for StandingOnADeckIsNeverCaught: a deck over each shape, at its landing's height, is caught by
// none.
LEEROY_TEST(GrimBatolPolicy_SyntheticDeckIsNeverCaught)
{
    CatchTables const tables = Synthetic();
    CHECK(!CatchRegionOfPoint(tables, 0.0f, 0.0f, 268.8f));
    CHECK(!CatchRegionOfPoint(tables, 0.0f, 40.0f, 268.8f));
    CHECK(!CatchRegionOfPoint(tables, 100.0f, 0.0f, 269.0f));
    CHECK(CatchRegionOfPoint(tables, 0.0f, 0.0f, 250.0f) == RegionTrench6023);
}

// The hang rule (VP's; r1 I8, M6; r2 N-M1), and stillMs as the poll keeps it.
LEEROY_TEST(GrimBatolPolicy_HangingOverTheVoidIsCaught)
{
    HangRead const base = Hanging();
    CHECK(HangingOverTheVoid(base));

    HangRead read = base;
    read.groundZ = InvalidHeight;
    CHECK(HangingOverTheVoid(read));

    read = base;
    read.stillMs = 1999;
    CHECK(!HangingOverTheVoid(read));
    read = base;
    read.flying = true;
    CHECK(!HangingOverTheVoid(read));
    read = base;
    read.teleporting = true;
    CHECK(!HangingOverTheVoid(read));
    read = base;
    read.splineActive = true;
    CHECK(!HangingOverTheVoid(read));
    read = base;
    read.gm = true;
    CHECK(!HangingOverTheVoid(read));

    // Over ground the map knows: 10 yd and more.
    read = base;
    read.groundZ = 230.0f;
    CHECK(HangingOverTheVoid(read));
    read.groundZ = 230.1f;
    CHECK(!HangingOverTheVoid(read));

    // An unreleased body hanging is caught; a ghost never.
    read = base;
    read.catchable = Catchable(false, false, false);
    CHECK(HangingOverTheVoid(read));
    read.catchable = Catchable(false, true, false);
    CHECK(!HangingOverTheVoid(read));

    // A move of more than 0.1 yd in x, y or z starts stillMs again; 0.09 yd does not.
    StillClock clock;
    CHECK_EQ(clock.Seen(100.0f, 100.0f, 240.0f, 0), 0u);
    CHECK_EQ(clock.Seen(100.0f, 100.0f, 240.0f, 500), 500u);
    CHECK_EQ(clock.Seen(100.09f, 100.0f, 240.0f, 500), 1000u);
    CHECK_EQ(clock.Seen(100.09f, 100.09f, 240.09f, 500), 1500u);
    CHECK_EQ(clock.Seen(100.09f, 100.09f, 240.2f, 500), 0u);
    read = base;
    read.stillMs = clock.Seen(100.09f, 100.09f, 240.2f, 1999);
    CHECK(!HangingOverTheVoid(read));
    read.stillMs = clock.Seen(100.09f, 100.09f, 240.2f, 1);
    CHECK(HangingOverTheVoid(read));

    StillClock sideways;
    sideways.Seen(100.0f, 100.0f, 240.0f, 0);
    CHECK_EQ(sideways.Seen(100.0f, 100.11f, 240.0f, 500), 0u);
    StillClock forward;
    forward.Seen(100.0f, 100.0f, 240.0f, 0);
    CHECK_EQ(forward.Seen(100.11f, 100.0f, 240.0f, 500), 0u);
}

// A hang goes back to where the poll last saw the member grounded (r1 I8; r2's builder question 1), never to a landing:
// grounded at a fight's spot, then hanging 12 yd over a drop, back to that spot.
LEEROY_TEST(GrimBatolPolicy_HangGoesToLastGrounded)
{
    CatchTables const tables = Synthetic();
    LastGrounded grounded;
    CHECK(!grounded.Spot());

    grounded.Seen(tables, -30.0f, -30.0f, 268.8f, 268.5f);
    Point const home{ -30.0f, -30.0f, 268.8f };
    CHECK(grounded.Spot() == home);

    // 2 yd up (a jump) is not grounded: the spot stays.
    grounded.Seen(tables, -31.0f, -30.0f, 270.5f, 268.5f);
    CHECK(grounded.Spot() == home);

    HangRead read = Hanging();
    read.z = 250.0f;
    read.groundZ = 238.0f;
    CHECK(HangingOverTheVoid(read));
    CHECK(grounded.Spot() == home);
    CHECK(!(grounded.Spot() == Landing(RegionTrench6023)));

    // A later grounded spot, 1.9 yd over the ground, replaces it.
    grounded.Seen(tables, -35.0f, -30.0f, 270.4f, 268.5f);
    Point const later{ -35.0f, -30.0f, 270.4f };
    CHECK(grounded.Spot() == later);
}

// The last grounded spot is never inside a catch shape: grounded on a trench floor or in a box is not kept; on the deck
// above the box's band it is. No ground at all is never grounded.
LEEROY_TEST(GrimBatolPolicy_LastGroundedSkipsCatchShapes)
{
    CatchTables const tables = Synthetic();
    LastGrounded grounded;
    grounded.Seen(tables, -30.0f, -30.0f, 268.8f, 268.5f);
    Point const deckSpot{ -30.0f, -30.0f, 268.8f };

    grounded.Seen(tables, 0.0f, 40.0f, 200.0f, 199.6f);
    CHECK(grounded.Spot() == deckSpot);
    grounded.Seen(tables, 0.0f, 0.0f, 236.5f, 236.0f);
    CHECK(grounded.Spot() == deckSpot);

    grounded.Seen(tables, 0.0f, 0.0f, 268.8f, 268.6f);
    Point const overTheBox{ 0.0f, 0.0f, 268.8f };
    CHECK(grounded.Spot() == overTheBox);

    grounded.Seen(tables, 5.0f, 5.0f, 268.8f, InvalidHeightValue);
    CHECK(grounded.Spot() == overTheBox);
}

// Freeze condition 2: grounded at a deck spot, then grounded on each listed island, then hanging: back to the deck
// spot.
LEEROY_TEST(GrimBatolPolicy_HangNeverReturnsToAnIsland)
{
    CatchTables const tables = Synthetic();
    LastGrounded grounded;
    grounded.Seen(tables, -30.0f, -30.0f, 268.8f, 268.5f);
    Point const deckSpot{ -30.0f, -30.0f, 268.8f };

    grounded.Seen(tables, -60.0f, 0.0f, 280.0f, 279.8f);
    grounded.Seen(tables, -60.0f, 80.0f, 280.0f, 279.8f);

    CHECK(HangingOverTheVoid(Hanging()));
    CHECK(grounded.Spot() == deckSpot);
}

// An unreleased body is caught, by a region and by the hang rule (#746 has no release exit; r1 I1).
LEEROY_TEST(GrimBatolPolicy_HangWithNoGroundedSpotGoesToALanding)
{
    // PM ruling 2026-12-24. A grounded spot always wins, wherever the hang is.
    Point const deck{ 5.0f, 5.0f, 268.8f };
    CHECK(HangTarget(Synthetic(), deck, 0.0f, 0.0f, 240.0f) == deck);
    CHECK(HangTarget(Synthetic(), deck, 3000.0f, 3000.0f, 0.0f) == deck);

    // None yet, inside a region: that region's landing, though the drake ledge's lies nearer the origin.
    CHECK(HangTarget(Synthetic(), std::nullopt, 0.0f, 0.0f, 240.0f) == Landing(RegionTrench6023));
    CHECK(HangTarget(Synthetic(), std::nullopt, 100.0f, 0.0f, 200.0f) == Landing(RegionDrakeLedge));
    // On an island in reach: its region's landing.
    CHECK(HangTarget(Synthetic(), std::nullopt, -60.0f, 0.0f, 280.0f) == Landing(RegionTrench6023));

    // None yet, in no region: the landing nearest across the floor, whatever the height.
    CHECK(HangTarget(Synthetic(), std::nullopt, -620.0f, -690.0f, 150.0f) == Landing(RegionTrench6025));
    CHECK(HangTarget(Synthetic(), std::nullopt, -395.0f, -660.0f, 100.0f) == Landing(RegionEastDrop));
    CHECK(HangTarget(Synthetic(), std::nullopt, -455.0f, -350.0f, 600.0f) == Landing(RegionDrakeLedge));
    // On an island out of reach: no region, so the nearest landing.
    CHECK(HangTarget(Synthetic(), std::nullopt, -60.0f, 80.0f, 280.0f) == Landing(RegionDrakeLedge));

    // Never the zero point.
    for (float x = -800.0f; x <= 200.0f; x += 100.0f)
        for (float y = -900.0f; y <= 200.0f; y += 100.0f)
            CHECK(!(HangTarget(Synthetic(), std::nullopt, x, y, 0.0f) == Point{}));
}

LEEROY_TEST(GrimBatolPolicy_UnreleasedBodyIsCaught)
{
    CHECK(Catchable(false, false, false));
    CHECK(Catchable(true, false, false));

    HangRead read = Hanging();
    read.catchable = Catchable(false, false, false);
    CHECK(HangingOverTheVoid(read));
}

// A ghost walks where it likes and is never caught (r2 N-M1); nor is a GM.
LEEROY_TEST(GrimBatolPolicy_GhostIsNeverCaught)
{
    CHECK(!Catchable(false, true, false));
    CHECK(!Catchable(false, true, true));
    CHECK(!Catchable(true, false, true));
    CHECK(!Catchable(false, false, true));
    CHECK(Catchable(true, false, false));

    HangRead read = Hanging();
    read.catchable = Catchable(false, true, false);
    CHECK(!HangingOverTheVoid(read));
}

// Erudax's FAIL sends the eggs away for 30 s; nothing else but his DONE sends any.
LEEROY_TEST(GrimBatolPolicy_EggsComeBackAfterFail)
{
    CHECK(EggDespawnRespawn(EncounterState::Fail) == std::chrono::seconds(30));
    CHECK(!EggStaysDown(EncounterState::Fail));

    EggQueue queue;
    queue.Created(7, EncounterState::Fail);
    CHECK(queue.Due().empty());

    for (EncounterState state : { EncounterState::NotStarted, EncounterState::InProgress, EncounterState::Special })
    {
        CHECK(EggDespawnRespawn(state) == std::chrono::seconds(0));
        CHECK(!EggStaysDown(state));
    }
}

// His DONE sends them away for a week, and an egg created again is queued, then despawned on the next update, once.
LEEROY_TEST(GrimBatolPolicy_EggsStayDownAfterDone)
{
    CHECK(EggDespawnRespawn(EncounterState::Done) == std::chrono::hours(24 * 7));
    CHECK(EggStaysDown(EncounterState::Done));

    EggQueue queue;
    queue.Created(101, EncounterState::Done);
    queue.Created(102, EncounterState::Done);
    std::vector<std::uint32_t> const expected = { 101, 102 };
    CHECK(queue.Due() == expected);
    CHECK(queue.Due().empty());
}

// The save holds the header and the four boss states, nothing else (no drake state), and reads back as the core reads
// it: a restart inside Drahga's phase Two loads him as not started, the bosses before him done.
LEEROY_TEST(GrimBatolPolicy_SaveDataRoundTrips)
{
    using S = EncounterState;
    BossStates const cleared = { S::Done, S::Done, S::Done, S::Done };
    CHECK_EQ(SaveString(cleared), std::string("G B 3 3 3 3 "));
    CHECK(LoadBossStates(SaveString(cleared)) == cleared);

    BossStates const insideDrahga = { S::Done, S::Done, S::InProgress, S::NotStarted };
    CHECK_EQ(SaveString(insideDrahga), std::string("G B 3 3 1 0 "));
    BossStates const restarted = { S::Done, S::Done, S::NotStarted, S::NotStarted };
    std::optional<BossStates> const loaded = LoadBossStates(SaveString(insideDrahga));
    CHECK(loaded == restarted);
    CHECK(loaded.has_value() && (*loaded)[DrahgaAt] == S::NotStarted);

    BossStates const odd = { S::Fail, S::Special, S::Done, S::NotStarted };
    BossStates const oddRead = { S::NotStarted, S::NotStarted, S::Done, S::NotStarted };
    CHECK(LoadBossStates(SaveString(odd)) == oddRead);

    CHECK(!LoadBossStates("S C 3 3 3 3 "));
    CHECK(!LoadBossStates(""));
}

// A Faceless Corruptor is summoned only while Erudax is engaged.
LEEROY_TEST(GrimBatolPolicy_ShortSaveIsRefused)
{
    // PM ruling 2026-12-24, as VP's: a save with fewer than four boss states, or a state that is no number, is refused
    // like a wrong header, so a corrupt row is logged, never half reset.
    CHECK(!LoadBossStates("G B 3 3 3 "));
    CHECK(!LoadBossStates("G B 3 "));
    CHECK(!LoadBossStates("G B "));
    CHECK(!LoadBossStates("G B"));
    CHECK(!LoadBossStates("G B 3 3 x 3 "));

    // Four states load, with or without the core's trailing space; what follows them is the core's to read.
    CHECK(LoadBossStates("G B 3 3 3 3 ").has_value());
    CHECK(LoadBossStates("G B 3 3 3 3").has_value());
    CHECK(LoadBossStates("G B 3 3 3 3 7 ").has_value());
    CHECK(LoadBossStates(SaveString(BossStates{})).has_value());
}

LEEROY_TEST(GrimBatolPolicy_CorruptorOnlyWhileErudaxEngaged)
{
    CHECK(SummonCorruptor(EncounterState::InProgress));
    for (EncounterState state : { EncounterState::NotStarted, EncounterState::Fail, EncounterState::Done,
             EncounterState::Special })
        CHECK(!SummonCorruptor(state));
}

// One yes, Two no, Three yes, and the steps agree at every stage.
LEEROY_TEST(DrahgaPolicy_SelectableOnlyOutsidePhaseTwo)
{
    CHECK(DrahgaSelectable(Phase::One));
    CHECK(!DrahgaSelectable(Phase::Two));
    CHECK(DrahgaSelectable(Phase::Three));

    PairState state;
    CHECK(state.drahga.selectable == DrahgaSelectable(state.phase));
    for (Step const& step : { PhaseTwoEdge(), PosOneSteps(), LandingSteps(), FleeEdge() })
    {
        Apply(state, step);
        CHECK(state.drahga.selectable == DrahgaSelectable(state.phase));
    }

    CHECK(state.phase == Phase::Three);
}

// The summon tick sets Drahga's flag and summons her; the flee tick clears both units' state. Each is one step.
LEEROY_TEST(DrahgaPolicy_BothEdgesOnTheSameTick)
{
    Step const summon = PhaseTwoEdge();
    CHECK(summon.phase == Phase::Two);
    CHECK(summon.summonValiona);
    CHECK(summon.drahga.selectable == false);
    CHECK(summon.drahga.aggressive == false);
    CHECK(summon.drahga.stopAttackers);
    CHECK(summon.drahga.dropPlayerAuras);
    CHECK(summon.twilightProtection == true);
    CHECK(summon.valiona.attackable == false);

    PairState state;
    Apply(state, summon);
    CHECK(state.valionaSummoned);
    CHECK(!state.drahga.selectable);
    CHECK(!state.drahga.aggressive);
    CHECK(state.twilightProtection);
    CHECK(!state.valiona.attackable);

    state = LandedPair();
    Step const flee = FleeEdge();
    CHECK(flee.phase == Phase::Three);
    CHECK(flee.valiona.stopAttackers);
    CHECK(flee.valiona.dropPlayerAuras);
    Apply(state, flee);
    CHECK(!state.valiona.selectable);
    CHECK(!state.valiona.aggressive);
    CHECK(!state.valiona.events);
    CHECK(!state.pulse);
    CHECK(state.drahga.selectable);
    CHECK(state.drahga.aggressive);
    CHECK(state.drahga.events);
    CHECK(!state.twilightProtection);
    CHECK(!state.follow);
    CHECK(state.phase == Phase::Three);
}

// Flee and loss lead to phase Three, an evade to the encounter's FAIL, and nothing else leaves phase Two.
LEEROY_TEST(DrahgaPolicy_EveryValionaExitEndsPhaseTwo)
{
    CHECK(PhaseTwoExit(PhaseTwoEvent::Flee) == PhaseTwoOutcome::PhaseThree);
    CHECK(PhaseTwoExit(PhaseTwoEvent::Evade) == PhaseTwoOutcome::EncounterFail);
    CHECK(PhaseTwoExit(PhaseTwoEvent::Gone) == PhaseTwoOutcome::PhaseThree);
    for (PhaseTwoEvent event : { PhaseTwoEvent::ArrivedAtBorder, PhaseTwoEvent::MovedToBorder,
             PhaseTwoEvent::ReachedPosOne, PhaseTwoEvent::Landed, PhaseTwoEvent::ForcedLanding, PhaseTwoEvent::Pulse,
             PhaseTwoEvent::EvadeHeld })
        CHECK(PhaseTwoExit(event) == PhaseTwoOutcome::Stays);

    CHECK(FleeEdge().phase == Phase::Three);
    CHECK(LostEdge().phase == Phase::Three);

    CHECK(ValionaLost(Phase::Two, false));
    CHECK(!ValionaLost(Phase::Two, true));
    CHECK(!ValionaLost(Phase::One, false));
    CHECK(!ValionaLost(Phase::Three, false));

    // Her loss leaves Drahga as her flee does.
    PairState fled = LandedPair();
    PairState lost = LandedPair();
    Apply(fled, FleeEdge());
    Apply(lost, LostEdge());
    CHECK(fled.phase == lost.phase);
    CHECK(fled.drahga == lost.drahga);
    CHECK(fled.twilightProtection == lost.twilightProtection);
    CHECK(fled.follow == lost.follow);
    CHECK(fled.pulse == lost.pulse);
}

// Twice the intro's 37.7 s after his arrival at the border: 75,999 ms no, 76,000 ms forced. His walk's 15 s likewise.
LEEROY_TEST(DrahgaPolicy_ForcedLandingAfterTwiceTheIntro)
{
    using std::chrono::milliseconds;
    CHECK(!ForcedLandingDue(false, milliseconds(75999)));
    CHECK(ForcedLandingDue(false, milliseconds(76000)));
    CHECK(!ForcedLandingDue(true, milliseconds(76000)));
    CHECK(ForcedLandingAfter >= 2 * IntroTime);

    CHECK(!WalkFailSafeDue(false, milliseconds(14999)));
    CHECK(WalkFailSafeDue(false, milliseconds(15000)));
    CHECK(!WalkFailSafeDue(true, milliseconds(15000)));
}

// r1 C2: forced at any point before Pos1 (no step runs between the summon and Pos1), or after Pos1, she ends
// attackable, aggressive, pulsing and with her casts, and Drahga with his casts and following: the state a normal
// landing leaves.
LEEROY_TEST(DrahgaPolicy_ForcedLandingLeavesHerAttackable)
{
    PairState const normal = LandedPair();

    PairState early;
    Apply(early, PhaseTwoEdge());
    Step const step = ForcedLandingSteps(early.posOne);
    CHECK(step.teleportToLanding);
    CHECK(step.valiona.zonePull);
    Apply(early, step);
    CHECK(early.valiona.attackable);
    CHECK(early.valiona.selectable);
    CHECK(early.valiona.aggressive);
    CHECK(early.valiona.events);
    CHECK(early.pulse);
    CHECK(early.landed);
    CHECK(early.posOne);
    CHECK(early.drahga.events);
    CHECK(early.follow);
    CHECK(!early.drahga.selectable);
    CHECK(early.phase == Phase::Two);
    CHECK(early == normal);

    PairState late;
    Apply(late, PhaseTwoEdge());
    Apply(late, PosOneSteps());
    Apply(late, ForcedLandingSteps(late.posOne));
    CHECK(late == normal);
}

// X-C2 (b), keyed on state (r2 N-I1): an empty threat list with a living member in reach pulls first and stays if the
// pull engaged anyone, with the core's real reason (OTHER) or NO_HOSTILES; nobody in reach, or a threat list (a
// boundary), FAILs. Every reason gives the same answer for the same state.
LEEROY_TEST(DrahgaPolicy_CastsScheduledExactlyOnce)
{
    // PM ruling 2026-12-24: whichever edge comes first arms him, and no later one again.
    CHECK(Armed({ PhaseTwoEdge() }).empty());
    CHECK(Armed({ PhaseTwoEdge(), PosOneSteps(), LandingSteps(), FleeEdge() })
          == std::vector<CastsEdge>{ CastsEdge::Land });
    CHECK(Armed({ PhaseTwoEdge(), ForcedLandingSteps(false), FleeEdge() })
          == std::vector<CastsEdge>{ CastsEdge::Land });
    CHECK(Armed({ PhaseTwoEdge(), PosOneSteps(), LandingSteps(), LostEdge() })
          == std::vector<CastsEdge>{ CastsEdge::Land });

    // Her flee or her loss before she lands, and a stray landing after it.
    CHECK(Armed({ PhaseTwoEdge(), PosOneSteps(), FleeEdge() }) == std::vector<CastsEdge>{ CastsEdge::Flee });
    CHECK(Armed({ PhaseTwoEdge(), PosOneSteps(), FleeEdge(), LandingSteps(), ForcedLandingSteps(true) })
          == std::vector<CastsEdge>{ CastsEdge::Flee });
    CHECK(Armed({ PhaseTwoEdge(), FleeEdge() }) == std::vector<CastsEdge>{ CastsEdge::Flee });
    CHECK(Armed({ PhaseTwoEdge(), PosOneSteps(), LostEdge() }) == std::vector<CastsEdge>{ CastsEdge::Lost });
    CHECK(Armed({ PhaseTwoEdge(), LostEdge(), LandingSteps() }) == std::vector<CastsEdge>{ CastsEdge::Lost });

    // In phase One his casts are on: a step that would arm them arms nothing.
    CHECK(Armed({ LandingSteps() }).empty());

    // The steps that are edges carry their own, and the log reads it.
    CHECK(LandingSteps().castsEdge == CastsEdge::Land);
    CHECK(ForcedLandingSteps(false).castsEdge == CastsEdge::Land);
    CHECK(FleeEdge().castsEdge == CastsEdge::Flee);
    CHECK(LostEdge().castsEdge == CastsEdge::Lost);
    CHECK(!PhaseTwoEdge().castsEdge && !PosOneSteps().castsEdge);
    CHECK(CastsEdgeName(CastsEdge::Land) == "land");
    CHECK(CastsEdgeName(CastsEdge::Flee) == "flee");
    CHECK(CastsEdgeName(CastsEdge::Lost) == "lost");
}

LEEROY_TEST(DrahgaPolicy_ValionaEvadeDefersWhileAMemberLives)
{
    ValionaEvadeRead read;
    read.why = EvadeReason::Other;
    read.threatListEmpty = true;
    read.livingMemberInReach = true;
    CHECK(ValionaEvadePullsFirst(read));
    CHECK(ValionaEvadeHeld(read, true));
    CHECK(!ValionaEvadeHeld(read, false));

    read.why = EvadeReason::NoHostiles;
    CHECK(ValionaEvadePullsFirst(read));
    CHECK(ValionaEvadeHeld(read, true));

    read.livingMemberInReach = false;
    CHECK(!ValionaEvadePullsFirst(read));
    CHECK(!ValionaEvadeHeld(read, false));

    read.why = EvadeReason::Boundary;
    read.threatListEmpty = false;
    read.livingMemberInReach = true;
    CHECK(!ValionaEvadePullsFirst(read));
    CHECK(!ValionaEvadeHeld(read, true));

    for (bool empty : { false, true })
        for (bool inReach : { false, true })
        {
            ValionaEvadeRead first;
            first.threatListEmpty = empty;
            first.livingMemberInReach = inReach;
            for (EvadeReason why : { EvadeReason::NoHostiles, EvadeReason::Boundary, EvadeReason::SequenceBreak,
                     EvadeReason::NoPath, EvadeReason::Other })
            {
                ValionaEvadeRead other = first;
                other.why = why;
                CHECK(ValionaEvadePullsFirst(other) == ValionaEvadePullsFirst(first));
                CHECK(ValionaEvadeHeld(other, true) == ValionaEvadeHeld(first, true));
            }
        }
}

// r2: a DoT a player put on her before her 20% is gone on the flee tick, and no tick of it lands after; her own aura
// stays. Drahga's edge takes his player auras the same way.
LEEROY_TEST(ValionaFlee_PlayerAurasGoOnTheFleeTick)
{
    TickingUnit valiona;
    valiona.auras.push_back(TickingUnit::Aura{ true, 3000, 0 });
    valiona.auras.push_back(TickingUnit::Aura{ false, 2000, 0 });
    valiona.Advance(6500);
    CHECK_EQ(valiona.playerTicks, 2u);

    Step const flee = FleeEdge();
    CHECK(flee.valiona.dropPlayerAuras);
    valiona.Take(flee.valiona);
    unsigned const atFlee = valiona.playerTicks;
    valiona.Advance(1500);
    valiona.Advance(10000);
    CHECK_EQ(valiona.playerTicks, atFlee);
    CHECK_EQ(valiona.auras.size(), std::size_t(1));

    CHECK(PhaseTwoEdge().drahga.dropPlayerAuras);
}

// r1 M10: in every phase no unit stands attackable at 1% health or less where its clamp keeps it alive. Drahga's
// killing hit in phase One starts phase Two on that hit; in phase Three his clamp is gone. Valiona's clamp stays, and
// her 20% is her flee, out of reach on that hit.
LEEROY_TEST(DrahgaPolicy_NoUnitAttackableAtOnePercent)
{
    std::uint32_t const maxHealth = 1000000;
    auto const atOnePercent = [&](std::uint32_t health)
    {
        return health > 0 && static_cast<std::uint64_t>(health) * 100u <= maxHealth;
    };
    std::uint32_t const healths[] = { maxHealth, 310000, 300001, 20000, 10000, 1 };
    std::uint32_t const damages[] = { 1, 5000, 9999, 290001, maxHealth, 5 * maxHealth };

    Hit const killing = DrahgaHit(Phase::One, maxHealth, maxHealth, 5 * maxHealth);
    CHECK(killing.edge);
    CHECK_EQ(killing.damage, maxHealth - 1);
    CHECK_EQ(DrahgaHit(Phase::Two, 100, maxHealth, 1000).damage, 99u);
    CHECK_EQ(DrahgaHit(Phase::Three, 5000, maxHealth, 9000).damage, 9000u);

    for (Phase phase : { Phase::One, Phase::Two, Phase::Three })
        for (std::uint32_t health : healths)
            for (std::uint32_t damage : damages)
            {
                Hit const hit = DrahgaHit(phase, health, maxHealth, damage);
                Phase const after = hit.edge ? Phase::Two : phase;
                std::uint32_t const left = health - (hit.damage < health ? hit.damage : health);
                if (atOnePercent(left) && DrahgaSelectable(after))
                    CHECK_EQ(DrahgaHit(after, left, maxHealth, left).damage, left);
            }

    Hit const herKilling = ValionaHit(false, maxHealth, maxHealth, 5 * maxHealth);
    CHECK(herKilling.edge);
    CHECK_EQ(herKilling.damage, maxHealth - 1);
    CHECK(!ValionaHit(true, 1000, maxHealth, 5000).edge);
    CHECK_EQ(ValionaHit(true, 1000, maxHealth, 5000).damage, 999u);

    for (std::uint32_t health : healths)
        for (std::uint32_t damage : damages)
        {
            PairState state = LandedPair();
            Hit const hit = ValionaHit(false, health, maxHealth, damage);
            if (hit.edge)
                Apply(state, FleeEdge());

            std::uint32_t const left = health - (hit.damage < health ? hit.damage : health);
            CHECK(left > 0);
            bool const attackable = state.valiona.attackable && state.valiona.selectable;
            CHECK(!(atOnePercent(left) && attackable));
        }
}

// The impale's stun is the aura's window: apply stuns, removal releases, and a stun from another spell outlives it.
LEEROY_TEST(ThrongusImpale_StunIsTheAurasWindow)
{
    CoreVictim victim;
    victim.Take(ImpaleStun(ImpaleMoment::AuraApplied, true));
    CHECK(victim.stunned);
    victim.Take(ImpaleStun(ImpaleMoment::AuraRemoved, false));
    CHECK(!victim.stunned);

    CoreVictim held;
    held.AddStunAura();
    held.Take(ImpaleStun(ImpaleMoment::AuraApplied, true));
    held.Take(ImpaleStun(ImpaleMoment::AuraRemoved, false));
    CHECK(held.stunned);

    CHECK(ImpaleStun(ImpaleMoment::ThrongusUpdate, false) == StunCall::None);
    CoreVictim freed;
    freed.Take(ImpaleStun(ImpaleMoment::ThrongusUpdate, false));
    CHECK(!freed.stunned);
}

// r1 M11; r2 N-M4: another stun ending mid-impale frees the victim in the core; Throngus's next update stuns it again,
// and every update keeps it until 75056 goes.
LEEROY_TEST(ThrongusImpale_AnotherStunsRemovalKeepsTheImpale)
{
    CoreVictim victim;
    victim.Take(ImpaleStun(ImpaleMoment::AuraApplied, true));
    victim.AddStunAura();
    victim.RemoveStunAura();
    CHECK(!victim.stunned);

    victim.Take(ImpaleStun(ImpaleMoment::ThrongusUpdate, true));
    CHECK(victim.stunned);
    victim.Take(ImpaleStun(ImpaleMoment::ThrongusUpdate, true));
    CHECK(victim.stunned);

    victim.Take(ImpaleStun(ImpaleMoment::AuraRemoved, false));
    CHECK(!victim.stunned);
    victim.Take(ImpaleStun(ImpaleMoment::ThrongusUpdate, false));
    CHECK(!victim.stunned);
}
