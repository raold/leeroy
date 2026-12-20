// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyBrcPolicy.h"
#include "TestHarness.h"

#include <cstdint>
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

// Obsidius can't be fought while a warden lives. Living ones are counted, so a wipe or a restart locks nobody out.
LEEROY_TEST(BrcPolicy_ObsidiusWaitsForHisWardens)
{
    CHECK(ObsidiusLocked(7, 0));
    CHECK(ObsidiusLocked(1, 1));
    CHECK(!ObsidiusLocked(0, 0)); // dead before the last restart, with Raz still caged
    CHECK(!ObsidiusLocked(3, 2)); // Raz reached him and killed his guards
}

// What a boss leaves on players when they die with a mechanic in flight.
LEEROY_TEST(BrcPolicy_EveryBossAuraOnPlayersIsListed)
{
    using Auras = std::vector<std::uint32_t>;
    CHECK(PlayerAuras(0) == (Auras{ 75441, 82192 }));
    CHECK(PlayerAuras(1) == (Auras{ 75697, 75732, 75823 }));
    CHECK(PlayerAuras(2).empty());
    CHECK(PlayerAuras(3) == (Auras{ 76031, 76628 }));
    CHECK(PlayerAuras(4) == (Auras{ 76188, 76189 }));
    CHECK(PlayerAuras(5).empty());
}
