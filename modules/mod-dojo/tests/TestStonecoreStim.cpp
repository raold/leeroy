// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Stonecore stimuli's pure parts (Task 9, task9-stim-design.md and the PM's rulings of 2026-12-23): the phase
// clock's settle and give-up on time and ticks both, and each failure code named only on its own cause, every cause's
// condition flipped on its own.

#include "DojoStonecoreStim.h"
#include "TestHarness.h"

#include <optional>
#include <string>
#include <string_view>

using namespace Dojo::StonecoreStim;
using Dojo::Stonecore::Boss;
using Dojo::Stonecore::Intro;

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

DOJO_TEST(StonecoreStimKindNamesAreTheRunnersWords)
{
    CHECK_EQ(std::string(KindName(Kind::QuickKill)), std::string("quickkill"));
    CHECK_EQ(std::string(KindName(Kind::Wipe)), std::string("wipe"));
    CHECK_EQ(std::string(KindName(Kind::AzilWipe)), std::string("azil-wipe"));
    CHECK_EQ(std::string(KindName(Kind::Softlock)), std::string("softlock"));
    CHECK_EQ(std::string(KindName(Kind::RestartPrep)), std::string("restart-prep"));
    CHECK_EQ(std::string(KindName(Kind::Restart)), std::string("restart"));
    CHECK_EQ(std::string(KindName(Kind::Teleport)), std::string("teleport"));
}

DOJO_TEST(StonecoreStimParsesEachStartAndItsArgument)
{
    Parsed const kill = ParseStart("quickkill sc-quickkill-azil-0123456789ab azil");
    CHECK(kill.start.has_value() && kill.refusal.empty());
    CHECK(kill.start && kill.start->kind == Kind::QuickKill && kill.start->boss == Boss::Azil);
    CHECK_EQ(kill.start ? kill.start->token : std::string(), std::string("sc-quickkill-azil-0123456789ab"));

    Parsed const wipe = ParseStart("  wipe\tsc-wipe-slabhide-0123456789ab   slabhide ");
    CHECK(wipe.start && wipe.start->kind == Kind::Wipe && wipe.start->boss == Boss::Slabhide);
    Parsed const prep = ParseStart("restart-prep sc-restart-prep-slabhide-0123456789ab slabhide");
    CHECK(prep.start && prep.start->kind == Kind::RestartPrep && prep.start->point == Intro::Slabhide);
    Parsed const restart = ParseStart("restart sc-restart-4242-0123456789ab 4242");
    CHECK(restart.start && restart.start->kind == Kind::Restart && restart.start->instance == 4242u);
    std::optional<Start> const azil = ParseStart("azil-wipe sc-azil-wipe-0").start;
    std::optional<Start> const softlock = ParseStart("softlock sc-softlock-0").start;
    std::optional<Start> const teleport = ParseStart("teleport sc-teleport-0").start;
    std::optional<Start> const corborus = ParseStart("wipe sc-wipe-corborus-0 corborus").start;
    std::optional<Start> const first = ParseStart("restart-prep sc-restart-prep-corborus-0 corborus").start;
    CHECK(azil && azil->kind == Kind::AzilWipe);
    CHECK(softlock && softlock->kind == Kind::Softlock);
    CHECK(teleport && teleport->kind == Kind::Teleport);
    CHECK(corborus && corborus->boss == Boss::Corborus);
    CHECK(first && first->point == Intro::Corborus);
}

DOJO_TEST(StonecoreStimRefusesEachBadStartByName)
{
    struct Case
    {
        char const* args;
        char const* refusal;
    };
    Case const cases[] = {
        { "", "unknown_stimulus" },
        { "dance sc-dance-0", "unknown_stimulus" },
        { "wipe", "invalid_token" },
        { "wipe SC-WIPE corborus", "invalid_token" },
        { "softlock sc-softlock-0 extra", "invalid_arguments" },
        { "quickkill sc-quickkill-0", "invalid_arguments" },
        { "restart sc-restart-0", "invalid_arguments" },
        { "quickkill sc-quickkill-0 millhouse", "unknown_boss" },
        { "wipe sc-wipe-0 ozruk", "unknown_boss" },
        { "wipe sc-wipe-0 azil", "unknown_boss" },
        { "restart-prep sc-restart-prep-0 azil", "unknown_point" },
        { "restart sc-restart-0 0", "invalid_instance" },
        { "restart sc-restart-0 abc", "invalid_instance" },
    };
    for (Case const& c : cases)
    {
        Parsed const parsed = ParseStart(c.args);
        CHECK_MSG(!parsed.start.has_value(), c.args);
        CHECK_EQ(parsed.refusal, std::string(c.refusal));
    }
}

DOJO_TEST(StonecoreStimDeadlinesByKind)
{
    CHECK_EQ(DeadlineMs(Kind::Softlock), SoftlockMs);
    CHECK_EQ(DeadlineMs(Kind::AzilWipe), AzilWipeMs);
    for (Kind kind : { Kind::QuickKill, Kind::Wipe, Kind::RestartPrep, Kind::Restart, Kind::Teleport })
        CHECK_EQ(DeadlineMs(kind), TrialMs);
    CHECK(TrialMs < AzilWipeMs && AzilWipeMs < SoftlockMs);
}
