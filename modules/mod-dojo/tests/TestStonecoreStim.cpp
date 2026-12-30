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
    IntroMoment const cause{ true, true, true, 0, true };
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
    // r1 I-1: out of the trigger's box the core dropped the replay before any script ran (MiscHandler.cpp:754-759):
    // a placement fault, whatever else the tick shows, never the instance's.
    for (IntroMoment outOfBox : { cause, notSent, absent, noAi, moved })
    {
        outOfBox.inBox = false;
        CHECK_EQ(S(IntroFailure(outOfBox)), std::string("fixture_not_at_trigger"));
    }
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

    // r1 M-1: her evade despawns her in the same call (EnterEvadeMode, Reset, DespawnOnEvade, DespawnOrUnsummon), so
    // the next tick finds her copy gone or dead with no corpse, whatever she was doing: azil_evaded, on that cause.
    AzilMoment evaded = tail;
    evaded.alive = false;
    evaded.vanished = true;
    AzilMoment heldThenGone = held;
    heldThenGone.alive = false;
    heldThenGone.engaged = false;
    heldThenGone.inProgress = false;
    heldThenGone.vanished = true;
    for (AzilMoment const& gone : { evaded, heldThenGone })
        CHECK_EQ(S(AzilStartFailure(gone)), std::string("azil_evaded"));
    AzilMoment evadedFixtureDead = evaded;
    evadedFixtureDead.fixtureAlive = false;
    CHECK_EQ(S(AzilStartFailure(evadedFixtureDead)), std::string(""));  // fixture_died's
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

DOJO_TEST(StonecoreStimTeleportFailureNamesItsCauseOnly)
{
    CHECK_EQ(S(TeleportFailure(true)), std::string("teleport_not_taken"));
    CHECK_EQ(S(TeleportFailure(false)), std::string("fixture_not_at_trigger"));
}

DOJO_TEST(StonecoreStimKindNamesAreTheRunnersWords)
{
    CHECK_EQ(std::string(KindName(Kind::QuickKill)), std::string("quickkill"));
    CHECK_EQ(std::string(KindName(Kind::Wipe)), std::string("wipe"));
    CHECK_EQ(std::string(KindName(Kind::AzilWipe)), std::string("azil-wipe"));
    CHECK_EQ(std::string(KindName(Kind::AzilEvade)), std::string("azil-evade"));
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
    std::optional<Start> const evade = ParseStart("azil-evade sc-azil-evade-0").start;
    CHECK(azil && azil->kind == Kind::AzilWipe);
    CHECK(evade && evade->kind == Kind::AzilEvade);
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
        { "azil-evade sc-azil-evade-0 azil", "invalid_arguments" },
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
    for (Kind kind : { Kind::QuickKill, Kind::Wipe, Kind::AzilEvade, Kind::RestartPrep, Kind::Restart,
                       Kind::Teleport })
        CHECK_EQ(DeadlineMs(kind), TrialMs);
    CHECK(TrialMs < AzilWipeMs && AzilWipeMs < SoftlockMs);
}

namespace
{
// A start's plan as its step words, space-separated; empty when the start is refused.
std::string PlanWords(char const* args)
{
    Parsed const parsed = ParseStart(args);
    std::string words;
    if (parsed.start)
        for (PlanStep const& step : PlanOf(*parsed.start))
            words += (words.empty() ? "" : " ") + StepWord(step);
    return words;
}
}

DOJO_TEST(StonecoreStimPlansEachStimulusInTheDesignsOrder)
{
    // Corborus and Slabhide are fought only after their intros, Slabhide's only once Corborus is dead (her intro waits
    // for his); Ozruk and Azil are rows, fought where they stand.
    CHECK_EQ(PlanWords("quickkill sc-quickkill-corborus-0 corborus"), S("corborus-intro quickkill-corborus"));
    CHECK_EQ(PlanWords("quickkill sc-quickkill-slabhide-0 slabhide"),
             S("corborus-intro clear-corborus slabhide-intro quickkill-slabhide"));
    CHECK_EQ(PlanWords("quickkill sc-quickkill-ozruk-0 ozruk"), S("quickkill-ozruk"));
    CHECK_EQ(PlanWords("quickkill sc-quickkill-azil-0 azil"), S("quickkill-azil"));
    CHECK_EQ(PlanWords("wipe sc-wipe-corborus-0 corborus"), S("corborus-intro wipe-corborus"));
    CHECK_EQ(PlanWords("wipe sc-wipe-slabhide-0 slabhide"),
             S("corborus-intro clear-corborus slabhide-intro wipe-slabhide"));
    CHECK_EQ(PlanWords("azil-wipe sc-azil-wipe-0"), S("azil-wipe"));
    CHECK_EQ(PlanWords("azil-evade sc-azil-evade-0"), S("azil-evade"));
    // S7: into 6070's box first (its trigger and the hold), then Corborus's intro and the clear in the instance's
    // order.
    CHECK_EQ(PlanWords("softlock sc-softlock-0"),
             S("box corborus-intro clear-corborus slabhide-intro clear-slabhide clear-ozruk clear-azil"));
    // S4's points: between Corborus's intro and his death; between Slabhide's intro and hers.
    CHECK_EQ(PlanWords("restart-prep sc-restart-prep-corborus-0 corborus"), S("corborus-intro prep"));
    CHECK_EQ(PlanWords("restart-prep sc-restart-prep-slabhide-0 slabhide"),
             S("corborus-intro clear-corborus slabhide-intro prep"));
    CHECK_EQ(PlanWords("restart sc-restart-4242-0 4242"), S("read"));
    // S6: the teleporter works only once Slabhide is dead.
    CHECK_EQ(PlanWords("teleport sc-teleport-0"),
             S("corborus-intro clear-corborus slabhide-intro clear-slabhide party fire"));
    CHECK_EQ(PlanWords("teleport"), S(""));
}

DOJO_TEST(StonecoreStimStepWordsAreTheJudgesStepWords)
{
    // stonecore.py's STEP: [a-z0-9][a-z0-9_-]*
    for (char const* args : { "quickkill sc-q-0 slabhide", "wipe sc-w-0 slabhide", "azil-wipe sc-a-0",
                              "azil-evade sc-e-0", "softlock sc-s-0", "restart-prep sc-p-0 slabhide",
                              "restart sc-r-0 1",
                              "teleport sc-t-0" })
    {
        Parsed const parsed = ParseStart(args);
        CHECK_MSG(parsed.start.has_value(), args);
        if (!parsed.start)
            continue;
        CHECK_MSG(!PlanOf(*parsed.start).empty(), args);
        for (PlanStep const& step : PlanOf(*parsed.start))
        {
            std::string const word = StepWord(step);
            bool ok = !word.empty() && word[0] != '-' && word[0] != '_';
            for (char c : word)
                ok = ok && ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-' || c == '_');
            CHECK_MSG(ok, word.c_str());
        }
    }
}

DOJO_TEST(StonecoreStimSoftlockReadsTheHoldThenTheIntrosOrder)
{
    SoftlockWatch held;
    held.Sample(0, false, 1000);
    held.Sample(0, false, 2000);
    held.CorborusIntroSent(3000);
    held.Sample(1, false, 3500);
    held.Sample(1, true, 9000);
    held.Sample(2, true, 9100);
    CHECK(!held.SlabMovedBefore());
    CHECK_EQ(held.ProgressMax(), uint32_t(0));
    CHECK(held.OrderOk());

    SoftlockWatch early;  // Slabhide moved during the hold: C2b's first failure, and the order broken
    early.Sample(0, true, 1000);
    early.CorborusIntroSent(3000);
    early.Sample(1, true, 3500);
    early.Sample(2, true, 4000);
    CHECK(early.SlabMovedBefore());
    CHECK_EQ(early.ProgressMax(), uint32_t(0));
    CHECK(!early.OrderOk());

    SoftlockWatch jumped;  // the index at 2 during the hold, Slabhide never seen moving
    jumped.Sample(2, false, 1000);
    jumped.CorborusIntroSent(3000);
    jumped.Sample(2, false, 3500);
    CHECK(!jumped.SlabMovedBefore());
    CHECK_EQ(jumped.ProgressMax(), uint32_t(2));
    CHECK(!jumped.OrderOk());

    SoftlockWatch after;  // what the clear does after the intro is never the hold's
    after.Sample(0, false, 1000);
    after.CorborusIntroSent(2000);
    after.Sample(2, true, 2500);
    CHECK(!after.SlabMovedBefore());
    CHECK_EQ(after.ProgressMax(), uint32_t(0));
    CHECK(!after.OrderOk());  // both first seen in one sample: the order is unread, never ok

    SoftlockWatch stalled;  // Corborus's intro moved, Slabhide's never did
    stalled.CorborusIntroSent(1000);
    stalled.Sample(1, false, 2000);
    CHECK(!stalled.OrderOk());

    SoftlockWatch none;  // nothing sampled at all
    CHECK(!none.SlabMovedBefore());
    CHECK_EQ(none.ProgressMax(), uint32_t(0));
    CHECK(!none.OrderOk());
}

DOJO_TEST(StonecoreStimABossThatNeverCameBackReadsPastG11sBar)
{
    // The audit's rule B: the boss missing after the restart is what S4 tests, so its line is written and G11 fails.
    CHECK_EQ(Dojo::Stonecore::FormatRestartStim(NotBack(Intro::Corborus, true)),
             std::string("dojo_sc_stim name=restart point=corborus boss_dist=9999.00 attackable=0 door_open=1 "
                         "planned_path_yd=na near_millhouse=na"));
    CHECK_EQ(Dojo::Stonecore::FormatRestartStim(NotBack(Intro::Slabhide, false)),
             std::string("dojo_sc_stim name=restart point=slabhide boss_dist=9999.00 attackable=0 door_open=0 "
                         "planned_path_yd=na near_millhouse=na"));
}

DOJO_TEST(StonecoreStimReadsTheFixturesHealthUpToItsOwnWipe)
{
    // S8 refills him every tick, so his line says what her fight took from him in one: a fixture too weak for it dies,
    // and that is the stimulus's fault, never Azil's.
    FixtureWatch none;
    CHECK_EQ(none.MaxHp(), uint32_t(0));
    CHECK_EQ(none.MinHp(), uint32_t(0));
    CHECK(!none.Died());

    FixtureWatch held;
    held.Sample(24500, 24500);
    held.Sample(12400, 24500);  // a shard, before the refill
    held.Sample(24500, 24500);
    held.Sample(17300, 26000);  // his maximum is the start's
    CHECK_EQ(held.MaxHp(), uint32_t(24500));
    CHECK_EQ(held.MinHp(), uint32_t(12400));
    CHECK(!held.Died());

    held.Wiped();
    held.Sample(0, 24500);     // the stimulus's own blow
    held.Sample(9000, 24500);  // her second pull, for the kill
    CHECK_EQ(held.MinHp(), uint32_t(12400));
    CHECK(!held.Died());

    FixtureWatch died;
    died.Sample(24500, 24500);
    died.Sample(0, 24500);
    CHECK_EQ(died.MaxHp(), uint32_t(24500));
    CHECK_EQ(died.MinHp(), uint32_t(0));
    CHECK(died.Died());

    FixtureWatch hurt;  // he logs in as he was saved: the first sample is before any refill, so no hit of her fight
    hurt.Sample(9500, 24500);
    hurt.Sample(21000, 24500);
    CHECK_EQ(hurt.MinHp(), uint32_t(21000));

    FixtureWatch deadAtOnce;
    deadAtOnce.Sample(0, 24500);
    CHECK_EQ(deadAtOnce.MinHp(), uint32_t(0));
    CHECK(deadAtOnce.Died());
}
