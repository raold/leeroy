// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyBrcPolicy.h"
#include "TestHarness.h"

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
