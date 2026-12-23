// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Stonecore stimuli's pure parts (Task 9, task9-stim-design.md and the PM's rulings of 2026-12-23): the phase
// clock's settle and give-up on time and ticks both, and each failure code named only on its own cause, every cause's
// condition flipped on its own.

#include "DojoStonecoreStim.h"
#include "TestHarness.h"

#include <string>
#include <string_view>

using namespace Dojo::StonecoreStim;

namespace
{
std::string S(std::string_view code) { return std::string(code); }

PhaseClock Clock(uint64_t beganMs, uint64_t nowMs, uint32_t ticks)
{
    PhaseClock clock;
    clock.Begin(beganMs);
    for (uint32_t i = 1; i <= ticks; ++i)
        clock.Tick(beganMs + (nowMs - beganMs) * i / ticks);
    return clock;
}
}

DOJO_TEST(StonecoreStimClockCountsFromItsFirstTickOnly)
{
    PhaseClock clock;
    clock.Begin(10000);
    CHECK_EQ(clock.Ms(), uint64_t(0));
    CHECK_EQ(clock.Ticks(), uint32_t(0));
    clock.Tick(10050);
    clock.Tick(10400);
    CHECK_EQ(clock.Ms(), uint64_t(400));
    CHECK_EQ(clock.Ticks(), uint32_t(2));
    clock.Begin(20000);  // a new phase starts both counters again
    CHECK_EQ(clock.Ms(), uint64_t(0));
    CHECK_EQ(clock.Ticks(), uint32_t(0));
}

DOJO_TEST(StonecoreStimSettlesOnTimeAndTicksBoth)
{
    CHECK_EQ(SettleMs, uint64_t(2000));
    CHECK_EQ(SettleTicks, uint32_t(3));
    CHECK(Clock(1000, 3000, 3).Settled());
    CHECK(!Clock(1000, 2999, 3).Settled());   // one tick of time short
    CHECK(!Clock(1000, 60000, 2).Settled());  // a stalled world: time alone is no pass
    CHECK(Clock(1000, 60000, 40).Settled());
    CHECK(!PhaseClock().Settled());
}

DOJO_TEST(StonecoreStimGivesUpOnTimeAndTicksBoth)
{
    CHECK(Clock(0, 10000, 3).GivenUp(10000));
    CHECK(!Clock(0, 9999, 50).GivenUp(10000));
    CHECK(!Clock(0, 900000, 2).GivenUp(10000));  // a stalled world only delays a give-up
    CHECK(!Clock(0, 10000, 9).GivenUp(10000, 10));
    CHECK(Clock(0, 10000, 10).GivenUp(10000, 10));
    CHECK(!Clock(0, 10000, 2).GivenUp(10000, 1));  // never fewer than SettleTicks
    CHECK(Clock(0, 10000, 3).GivenUp(10000, 0));
}

DOJO_TEST(StonecoreStimFixtureDiedIsFirst)
{
    CHECK_EQ(S(FixtureFailure(false)), std::string("fixture_died"));
    CHECK_EQ(S(FixtureFailure(true)), std::string(""));
}

DOJO_TEST(StonecoreStimIntroFailureNamesItsCauseOnly)
{
    IntroMoment const cause{ true, true, true, 0 };
    CHECK_EQ(S(IntroFailure(cause)), std::string("corborus_intro_not_moved"));
    IntroMoment notSent = cause;
    notSent.sent = false;
    IntroMoment absent = cause;
    absent.corborusPresent = false;
    IntroMoment noAi = cause;
    noAi.corborusAi = false;
    IntroMoment moved = cause;
    moved.progress = 1;
    for (IntroMoment const& other : { notSent, absent, noAi, moved })
        CHECK_EQ(S(IntroFailure(other)), std::string("intro_not_moved"));
}

DOJO_TEST(StonecoreStimLandingFailureNamesItsCauseOnly)
{
    LandingMoment const cause{ true, true, 2 };
    CHECK_EQ(S(LandingFailure(cause)), std::string("slabhide_not_landed"));
    CHECK_EQ(S(LandingFailure({ true, true, 3 })), std::string("slabhide_not_landed"));
    LandingMoment dead = cause;
    dead.alive = false;
    LandingMoment selectable = cause;
    selectable.unselectable = false;
    LandingMoment noIntro = cause;
    noIntro.progress = 1;
    for (LandingMoment const& other : { dead, selectable, noIntro })
        CHECK_EQ(S(LandingFailure(other)), std::string("slabhide_not_attackable"));
}

DOJO_TEST(StonecoreStimAzilResetAfterStartOnlyOnItsTail)
{
    // Her Reset's tail on an engaged Azil: in progress, passive, on the ground, neither shield, not casting.
    AzilMoment const tail{ true, true, true, true, true, false, false, false, false };
    CHECK_EQ(S(AzilStartFailure(tail)), std::string("azil_reset_after_start"));

    AzilMoment held = tail;
    held.passive = false;
    AzilMoment intro = tail;
    intro.shield = true;
    AzilMoment fury = tail;
    fury.furyShield = true;
    AzilMoment flightDown = tail;
    flightDown.flying = true;
    AzilMoment casting = tail;
    casting.casting = true;
    for (AzilMoment const& legit : { held, intro, fury, flightDown, casting })
        CHECK_EQ(S(AzilStartFailure(legit)), std::string(""));

    AzilMoment fixtureDead = tail;
    fixtureDead.fixtureAlive = false;
    AzilMoment killed = tail;
    killed.alive = false;
    CHECK_EQ(S(AzilStartFailure(fixtureDead)), std::string(""));
    CHECK_EQ(S(AzilStartFailure(killed)), std::string(""));

    AzilMoment outOfProgress = held;
    outOfProgress.inProgress = false;
    AzilMoment disengaged = held;
    disengaged.engaged = false;
    AzilMoment resetOutOfProgress = tail;
    resetOutOfProgress.inProgress = false;
    for (AzilMoment const& lost : { outOfProgress, disengaged, resetOutOfProgress })
        CHECK_EQ(S(AzilStartFailure(lost)), std::string("azil_start_lost"));
}

DOJO_TEST(StonecoreStimPhase2FailureNamesItsCauseOnly)
{
    Phase2Moment const cause{ true, true, true, false };
    CHECK_EQ(S(Phase2Failure(cause)), std::string("phase2_not_reached"));
    Phase2Moment dead = cause;
    dead.alive = false;
    Phase2Moment disengaged = cause;
    disengaged.engaged = false;
    Phase2Moment outOfProgress = cause;
    outOfProgress.inProgress = false;
    Phase2Moment began = cause;
    began.furyBegan = true;
    for (Phase2Moment const& other : { dead, disengaged, outOfProgress, began })
        CHECK_EQ(S(Phase2Failure(other)), std::string("azil_no_phase2"));
}
