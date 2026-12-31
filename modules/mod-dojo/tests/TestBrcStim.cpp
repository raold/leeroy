// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Blackrock Caverns stimuli's pure parts (brc-dojo-gate S1-S4): what `dojo brc start` accepts, the quick kill's
// clock, the auras a quick kill leaves, where a puppy can be pulled alone and what the puppy's pulls saw.

#include "DojoBrcStim.h"
#include "TestHarness.h"

#include <algorithm>
#include <cmath>
#include <string>
#include <string_view>
#include <vector>

using namespace Dojo::BrcStim;
using namespace std::string_view_literals;
using Dojo::Brc::Boss;

DOJO_TEST(BrcStimParsesEachStimulus)
{
    Parsed wipe = ParseStart("wipe brc-wipe-1");
    CHECK(wipe.start.has_value());
    CHECK(wipe.refusal.empty());
    CHECK(wipe.start && wipe.start->kind == Kind::Wipe);
    CHECK(wipe.start && wipe.start->token == "brc-wipe-1");

    Parsed prep = ParseStart("restart-prep t");
    CHECK(prep.start && prep.start->kind == Kind::RestartPrep);

    Parsed restart = ParseStart("restart t 4294967295");
    CHECK(restart.start && restart.start->kind == Kind::Restart);
    CHECK(restart.start && restart.start->instance == 4294967295u);

    Parsed kill = ParseStart("quickkill t obsidius");
    CHECK(kill.start && kill.start->kind == Kind::QuickKill);
    CHECK(kill.start && kill.start->boss == Boss::Obsidius);

    Parsed puppy = ParseStart("  puppy   t  ");
    CHECK(puppy.start && puppy.start->kind == Kind::Puppy);

    for (Kind kind : { Kind::Wipe, Kind::RestartPrep, Kind::Restart, Kind::QuickKill, Kind::Puppy })
    {
        std::string const extra = kind == Kind::Restart ? " 7" : kind == Kind::QuickKill ? " corla" : "";
        Parsed back = ParseStart(std::string(KindName(kind)) + " t" + extra);
        CHECK_MSG(back.start && back.start->kind == kind, KindName(kind));
    }
}

DOJO_TEST(BrcStimRefusesWhatItDoesNotKnow)
{
    auto refusal = [](std::string const& args) { return ParseStart(args).refusal; };
    CHECK_EQ(refusal(""), std::string("unknown_stimulus"));
    CHECK_EQ(refusal("xp t"), std::string("unknown_stimulus"));
    CHECK_EQ(refusal("Wipe t"), std::string("unknown_stimulus"));
    CHECK_EQ(refusal("wipe"), std::string("invalid_token"));
    CHECK_EQ(refusal("wipe T"), std::string("invalid_token"));
    CHECK_EQ(refusal("wipe a_b"), std::string("invalid_token"));
    CHECK_EQ(refusal("wipe " + std::string(65, 'a')), std::string("invalid_token"));
    CHECK(ParseStart("wipe " + std::string(64, 'a')).start.has_value());
    CHECK_EQ(refusal("wipe t extra"), std::string("invalid_arguments"));
    CHECK_EQ(refusal("puppy t 1"), std::string("invalid_arguments"));
    CHECK_EQ(refusal("restart-prep t 1"), std::string("invalid_arguments"));
    CHECK_EQ(refusal("quickkill t"), std::string("invalid_arguments"));
    CHECK_EQ(refusal("quickkill t romogg corla"), std::string("invalid_arguments"));
    CHECK_EQ(refusal("quickkill t raz"), std::string("unknown_boss"));
    CHECK_EQ(refusal("restart t"), std::string("invalid_arguments"));
    CHECK_EQ(refusal("restart t 0"), std::string("invalid_instance"));
    CHECK_EQ(refusal("restart t -1"), std::string("invalid_instance"));
    CHECK_EQ(refusal("restart t 12a"), std::string("invalid_instance"));
    CHECK_EQ(refusal("restart t 4294967296"), std::string("invalid_instance"));
    CHECK(!ParseStart("restart t 0").start.has_value());
}

DOJO_TEST(BrcStimKillsTwoSecondsIntoThePullAndSamplesOneSecondLater)
{
    static_assert(QuickKillAfterMs == 2000 && QuickKillLimitMs == 5000, "two seconds in, inside the registered 5 s");
    static_assert(QuickSampleMs == 1000, "the auras are counted one second after the kill");

    QuickKill clock;
    CHECK(!clock.KillDue(100000));
    clock.Engaged(10000);
    clock.Engaged(11000);  // only the first sight of the pull counts
    CHECK(!clock.KillDue(10000 + QuickKillAfterMs - 1));
    CHECK(clock.KillDue(10000 + QuickKillAfterMs));
    CHECK(!clock.SampleDue(20000));
    clock.Killed(12000);
    CHECK(!clock.KillDue(13000));
    CHECK(clock.InTime());
    CHECK(!clock.SampleDue(12000 + QuickSampleMs - 1));
    CHECK(clock.SampleDue(12000 + QuickSampleMs));

    QuickKill late;
    late.Engaged(0);
    late.Killed(QuickKillLimitMs);
    CHECK(late.InTime());
    QuickKill tooLate;
    tooLate.Engaged(0);
    tooLate.Killed(QuickKillLimitMs + 1);
    CHECK(!tooLate.InTime());
    QuickKill never;
    CHECK(!never.InTime());
    QuickKill backwards;
    backwards.Engaged(5000);
    backwards.Killed(4000);  // a clock that went back is no kill in time
    CHECK(!backwards.InTime());
}

DOJO_TEST(BrcStimCountsEachBossAuraEachPlayerStillHas)
{
    std::vector<uint32_t> const corla = { 75697, 75732, 75823 };
    CHECK_EQ(AurasLeft({}, corla), 0u);
    CHECK_EQ(AurasLeft({ { 1, 2, 3 } }, corla), 0u);
    CHECK_EQ(AurasLeft({ { 75697 } }, corla), 1u);
    CHECK_EQ(AurasLeft({ { 75697, 75697, 75732 } }, corla), 2u);  // a player's aura counts once, however many times
    CHECK_EQ(AurasLeft({ { 75697 }, { 75697, 75823 }, {} }, corla), 3u);
    CHECK_EQ(AurasLeft({ { 75697 } }, {}), 0u);  // Karsh leaves none
}

DOJO_TEST(BrcStimRingsSpotsAroundTheirCentre)
{
    std::vector<Spot> const ring = Ring({ 10.0f, 20.0f, 5.0f }, 25.0f, 16);
    CHECK_EQ(ring.size(), std::size_t(16));
    if (ring.size() != 16)
        return;
    for (Spot const& s : ring)
    {
        CHECK(std::fabs(std::hypot(s.x - 10.0f, s.y - 20.0f) - 25.0f) < 0.01f);
        CHECK_EQ(s.z, 5.0f);
    }
    CHECK(std::fabs(ring[0].x - 35.0f) < 0.01f);
    CHECK(std::fabs(ring[0].y - 20.0f) < 0.01f);
    CHECK(std::fabs(ring[4].x - 10.0f) < 0.01f);
    CHECK(std::fabs(ring[4].y - 45.0f) < 0.01f);
    CHECK(Ring({}, 5.0f, 0).empty());
}

DOJO_TEST(BrcStimPullsAPuppyFromTheFirstReachableSpotNobodyElseWouldSee)
{
    std::vector<Watcher> const others = { { { 0.0f, 0.0f, 0.0f }, 20.0f }, { { 100.0f, 0.0f, 0.0f }, 10.0f } };
    // Beauty at the origin sees 20 yd, so with the 8 yd margin a spot must be more than 28 yd from her.
    std::vector<Candidate> const candidates = {
        { { 28.0f, 0.0f, 0.0f }, true },   // exactly aggro + margin: not clear
        { { 40.0f, 0.0f, 0.0f }, false },  // clear, but the puppy has no path there
        { { 0.0f, 29.0f, 0.0f }, true },   // clear of both
        { { 0.0f, 50.0f, 0.0f }, true },
    };
    std::optional<std::size_t> const spot = PullSpot(candidates, others);
    CHECK(spot.has_value());
    CHECK_EQ(spot.value_or(99), std::size_t(2));

    // Height counts: a spot right above a watcher is no further from it than its height.
    CHECK(!PullSpot({ { { 0.0f, 0.0f, 27.0f }, true } }, others).has_value());
    CHECK(PullSpot({ { { 0.0f, 0.0f, 29.0f }, true } }, others).has_value());
    // Near the second watcher (10 yd + 8).
    CHECK(!PullSpot({ { { 85.0f, 0.0f, 0.0f }, true } }, others).has_value());
    CHECK(PullSpot({ { { 85.0f, 0.0f, 0.0f }, true } }, others, 4.0f).has_value());
    CHECK(!PullSpot({}, others).has_value());
    CHECK(PullSpot({ { { 1.0f, 1.0f, 1.0f }, true } }, {}).has_value());
}

DOJO_TEST(BrcStimNamesEveryCreatureEngagedOnASpotThatWasNotQuiet)
{
    // The spot was chosen against Beauty (guid 11) and a trash pack member (guid 12); Lucky (guid 7) is the pull's own
    // target and never a watcher; guid 30 is a creature the watchers never collected.
    std::vector<Watcher> const watchers = { { { 0.0f, 0.0f, 0.0f }, 20.0f, 11 }, { { 90.0f, 0.0f, 0.0f }, 12.0f, 12 } };
    std::vector<Engager> const engaged = {
        { 40002, 30, 41.5f, 45.0f, true },  // farthest, unseen by the watchers
        { 39700, 11, 23.0f, 20.0f, false },
        { 40008, 7, 18.0f, 21.0f, true },   // Lucky, nearest
    };
    nlohmann::json const facts = EngagedFacts(engaged, watchers);
    CHECK(facts.is_array());
    CHECK_EQ(facts.size(), std::size_t(3));
    if (facts.size() == 3)
    {
        // Nearest first.
        CHECK_EQ(facts[0].value("guid", uint64_t(0)), uint64_t(7));
        CHECK_EQ(facts[1].value("guid", uint64_t(0)), uint64_t(11));
        CHECK_EQ(facts[2].value("guid", uint64_t(0)), uint64_t(30));
        // Every field, on Lucky.
        CHECK_EQ(facts[0].value("entry", uint32_t(0)), uint32_t(40008));
        CHECK(std::fabs(facts[0].value("distance", 0.0f) - 18.0f) < 0.001f);
        CHECK(std::fabs(facts[0].value("aggro", 0.0f) - 21.0f) < 0.001f);
        CHECK_EQ(facts[0].value("in_los", false), true);
        CHECK_EQ(facts[0].value("watcher", true), false);
        // Beauty was a watcher and does not see him; the far one was never collected.
        CHECK_EQ(facts[1].value("watcher", false), true);
        CHECK_EQ(facts[1].value("in_los", true), false);
        CHECK_EQ(facts[2].value("watcher", true), false);
        CHECK_EQ(facts[0].size(), std::size_t(6));  // exactly the six keys
    }

    // Equal distances order by guid, so the facts read the same each time.
    nlohmann::json const tied = EngagedFacts({ { 1, 9, 5.0f, 10.0f, true }, { 2, 4, 5.0f, 10.0f, true } }, {});
    CHECK_EQ(tied.size(), std::size_t(2));
    if (tied.size() == 2)
    {
        CHECK_EQ(tied[0].value("guid", uint64_t(0)), uint64_t(4));
        CHECK_EQ(tied[1].value("guid", uint64_t(0)), uint64_t(9));
    }

    // Nobody engaged is an empty list, never null.
    nlohmann::json const none = EngagedFacts({}, watchers);
    CHECK(none.is_array());
    CHECK(none.empty());
}

DOJO_TEST(BrcStimWaitsTenSecondsForBeautysPuppies)
{
    // Run 2 (2026-12-22) looked for Lucky 100 ms in, before Beauty had summoned him.
    CHECK_EQ(LuckyWaitMs, uint32_t(10000));
    CHECK(!LuckyLate(0));
    CHECK(!LuckyLate(9999));
    CHECK(LuckyLate(10000));
    CHECK(LuckyLate(60000));
}

DOJO_TEST(BrcStimKeepsTheSpotOutOfLuckysOwnReach)
{
    // Run 1 (2026-12-22): a spot on the 20 yd ring about a wandering Lucky, who was no watcher, was not quiet.
    CHECK_EQ(PuppyRings.front(), 20.0f);
    CHECK_EQ(PuppyRings.back(), 40.0f);
    CHECK(std::is_sorted(PuppyRings.begin(), PuppyRings.end()));
    // Lucky at the ring's centre, a watcher with a 20 yd aggro range: with the 8 yd margin the 20 and 25 yd rings are not
    // clear and the 30 yd one is, which stays 25 yd off him after a 5 yd wander toward it.
    std::vector<Watcher> const lucky = { { { 0.0f, 0.0f, 0.0f }, 20.0f, 7 } };
    std::vector<Candidate> rings;
    for (float radius : PuppyRings)
        rings.push_back({ { radius, 0.0f, 0.0f }, true });
    CHECK_EQ(PullSpot(rings, lucky).value_or(99), std::size_t(2));
    // A Lucky that sees 30 yd leaves only the outer ring.
    CHECK_EQ(PullSpot(rings, { { { 0.0f, 0.0f, 0.0f }, 30.0f, 7 } }).value_or(99), std::size_t(4));
}

DOJO_TEST(BrcStimLoadsEveryGridTheWatchersCanReachAboutBeauty)
{
    CHECK(2.0f * PuppyPreloadYards < GridYards);
    auto cell = [](float v) { return static_cast<long>(std::floor(v / GridYards)); };
    // Beauty's own spawn in map 645 (about 50 yd from a grid line), then centres on, beside and across grid lines.
    std::vector<Spot> const centres = { { 102.9f, 584.0f, 76.0f }, { 0.0f, 0.0f, 0.0f }, { 533.3f, 533.3f, 0.0f },
                                        { -10.0f, 266.0f, 0.0f }, { 400.0f, -300.0f, 0.0f }, { 600.0f, 1000.0f, 0.0f } };
    for (Spot const& centre : centres)
    {
        std::vector<Spot> const probes = GridProbes(centre, PuppyPreloadYards);
        CHECK_EQ(probes.size(), std::size_t(5));
        // Every grid a point of the square lies in holds a probe (the square sampled every 10 yd, edges included).
        int uncovered = 0;
        for (int i = -12; i <= 12; ++i)
            for (int j = -12; j <= 12; ++j)
            {
                long const gx = cell(centre.x + 10.0f * float(i)), gy = cell(centre.y + 10.0f * float(j));
                bool const covered = std::any_of(probes.begin(), probes.end(),
                                                 [&](Spot const& p) { return cell(p.x) == gx && cell(p.y) == gy; });
                uncovered += covered ? 0 : 1;
            }
        CHECK_EQ(uncovered, 0);
    }
}

DOJO_TEST(BrcStimLeavesEveryPoolByItsRadiusPlusFive)
{
    std::vector<Pool> const pools{ { { 0.0f, 0.0f, 0.0f }, 5.0f }, { { 30.0f, 0.0f, 0.0f }, 8.0f } };
    std::vector<Candidate> const candidates{
        { { 2.0f, 0.0f, 0.0f }, true },    // in the first pool
        { { 0.0f, 12.0f, 0.0f }, false },  // clear of both, but not reachable
        { { 19.0f, 0.0f, 0.0f }, true },   // clear of the first, 11 yd from the second: inside its 8 + 5
        { { 0.0f, 10.5f, 0.0f }, true },   // clear of both
    };
    CHECK_EQ(ExitSpot(candidates, pools).value_or(99), std::size_t(3));
    // At least the radius plus five: 10 yd from the first pool is out, just under it is in.
    CHECK(ExitSpot({ { { 10.0f, 0.0f, 0.0f }, true } }, { pools[0] }).has_value());
    CHECK(!ExitSpot({ { { 9.9f, 0.0f, 0.0f }, true } }, { pools[0] }).has_value());
    CHECK(ExitSpot({ { { 9.9f, 0.0f, 0.0f }, true } }, { pools[0] }, 4.0f).has_value());
    // Across the ground: a spot above a pool is still in it.
    CHECK(!ExitSpot({ { { 0.0f, 0.0f, 30.0f }, true } }, { pools[0] }).has_value());
    // No pool: the first reachable candidate, which the runtime makes the fixture's own spot.
    CHECK_EQ(ExitSpot({ { { 3.0f, 0.0f, 0.0f }, false }, { { 2.0f, 0.0f, 0.0f }, true } }, {}).value_or(99),
             std::size_t(1));
}

DOJO_TEST(BrcStimFindsNoPoolExitWhenEverySpotIsInAPoolOrUnreachable)
{
    std::vector<Pool> const pools{ { { 0.0f, 0.0f, 0.0f }, 5.0f }, { { 20.0f, 0.0f, 0.0f }, 5.0f } };
    std::vector<Candidate> const candidates{
        { { 1.0f, 0.0f, 0.0f }, true },    // in the first pool
        { { 12.0f, 0.0f, 0.0f }, true },   // clear of the first, in the second
        { { 0.0f, 40.0f, 0.0f }, false },  // clear of both, but not reachable
    };
    CHECK(!ExitSpot(candidates, pools).has_value());
    CHECK(!ExitSpot({}, pools).has_value());
}

DOJO_TEST(BrcStimKeepsBeautyOutOnlyIfSheNeverJoins)
{
    PuppyWatch watch;
    CHECK(watch.BeautyOut());
    CHECK_EQ(watch.Pulls(), 0u);
    watch.SawBeauty(false);
    watch.Pulled(true);
    watch.Pulled(false);  // a pull the puppy never answered is no pull
    watch.SawBeauty(false);
    CHECK(watch.BeautyOut());
    CHECK_EQ(watch.Pulls(), 1u);
    watch.Pulled(true);
    CHECK_EQ(watch.Pulls(), 2u);
    watch.SawBeauty(true);
    watch.SawBeauty(false);  // once in, she stays counted in
    CHECK(!watch.BeautyOut());
}

DOJO_TEST(BrcStimAPullNobodyAnswersTakesOneStepBeforeItIsPressed)
{
    CHECK(NextPullMove(0, false, false) == PullMove::Wait);
    CHECK(NextPullMove(StepAfterMs - 1, false, false) == PullMove::Wait);
    CHECK(NextPullMove(StepAfterMs, false, false) == PullMove::Step);
    CHECK(NextPullMove(StepAfterMs + 1, true, false) == PullMove::Wait);  // one step only
    CHECK(NextPullMove(ForceAfterMs - 1, true, false) == PullMove::Wait);
    CHECK(NextPullMove(ForceAfterMs, true, false) == PullMove::Press);
    CHECK(NextPullMove(ForceAfterMs, false, false) == PullMove::Press);  // a long tick over both: the press is due
    CHECK(NextPullMove(ForceAfterMs, true, true) == PullMove::Swing);
    CHECK(NextPullMove(EngageWaitMs, true, true) == PullMove::Swing);
    CHECK(ForceAfterMs >= StepAfterMs + 1000);  // time for him to hear of the step: up to 450 ms on a server this empty
}

DOJO_TEST(BrcStimAPullSaysWhatHeAnswered)
{
    CHECK_EQ(PullAnswer(true, false, false), "standing"sv);
    CHECK_EQ(PullAnswer(true, true, false), "step"sv);
    CHECK_EQ(PullAnswer(true, true, true), "press"sv);
    CHECK_EQ(PullAnswer(true, false, true), "press"sv);
    CHECK_EQ(PullAnswer(false, true, true), "none"sv);
    CHECK_EQ(PullAnswer(false, false, false), "none"sv);
}

DOJO_TEST(BrcStimWipeNeedsAFirstPullThatEngaged)
{
    CHECK_EQ(PullFailure(Kind::Wipe, false, false), "first_pull_failed"sv);  // no wipe, so nothing to read after one
    CHECK(PullFailure(Kind::Wipe, false, true).empty());                     // the wipe follows
    CHECK(PullFailure(Kind::Wipe, true, false).empty());   // the second pull is the reading: engaged=0 is its line
    CHECK(PullFailure(Kind::Wipe, true, true).empty());
    CHECK(PullFailure(Kind::Restart, false, false).empty());  // restart's one pull is the reading, engaged or not
    CHECK(PullFailure(Kind::Restart, false, true).empty());
}

DOJO_TEST(BrcStimCountsASecondPullOnlyAfterACompletedReset)
{
    CHECK(ReturnFailure(true, true, false).empty());
    CHECK_EQ(ReturnFailure(false, false, true), "obsidius_not_back"sv);  // never left: the first fight still going
    CHECK_EQ(ReturnFailure(true, false, false), "obsidius_not_back"sv);  // gone, not back in time
    CHECK_EQ(ReturnFailure(false, true, false), "obsidius_not_back"sv);  // standing, but he never left at his evade
    CHECK_EQ(ReturnFailure(true, true, true), "obsidius_not_back"sv);    // back, and in a fight before the pull
    CHECK(HomeFailure(false, false).empty());
    CHECK_EQ(HomeFailure(true, false), "lucky_not_home"sv);   // still in the first fight
    CHECK_EQ(HomeFailure(false, true), "lucky_not_home"sv);   // still evading home
    CHECK_EQ(HomeFailure(true, true), "lucky_not_home"sv);
}

DOJO_TEST(BrcStimWritesThePuppyLineOnlyWhenBothPullsWereAnswered)
{
    CHECK(PuppyPullFailure(1, true).empty());
    CHECK(PuppyPullFailure(2, true).empty());
    CHECK_EQ(PuppyPullFailure(1, false), "puppy_pull1_unanswered"sv);  // no wipe, so no second pull to read
    CHECK_EQ(PuppyPullFailure(2, false), "puppy_pull2_unanswered"sv);  // pulls=1 would read as C8's fail
}

// Rule B (PM, 2026-12-24): what a stimulus tests going wrong is its gate's fail, never a missing reading.
DOJO_TEST(BrcStimWritesItsLineWhenWhatItTestsWentWrong)
{
    CHECK(FailureWritesLine(Kind::Wipe, true, "obsidius_not_back"));
    CHECK(FailureWritesLine(Kind::Wipe, true, "obsidius_missing"));
    CHECK(FailureWritesLine(Kind::Restart, true, "obsidius_missing"));
    CHECK(FailureWritesLine(Kind::Puppy, true, "lucky_not_home"));
    CHECK(FailureWritesLine(Kind::Puppy, true, "lucky_missing"));
    CHECK(FailureWritesLine(Kind::Puppy, true, "puppy_pull2_unanswered"));
}

DOJO_TEST(BrcStimWritesNoLineForItsOwnFault)
{
    for (char const* own : { "obsidius_missing", "first_pull_failed", "lucky_missing", "puppy_pull1_unanswered" })
        for (Kind kind : { Kind::Wipe, Kind::Restart, Kind::Puppy })
            CHECK(!FailureWritesLine(kind, false, own));  // nothing was tested yet
    for (Kind kind : { Kind::Wipe, Kind::RestartPrep, Kind::Restart, Kind::QuickKill, Kind::Puppy })
        for (char const* own : { "timeout", "aborted", "fixture_died", "human_lost", "boss_left_fight", "aura_not_landed",
                                 "no_pool_exit", "" })
            CHECK(!FailureWritesLine(kind, true, own));
    CHECK(!FailureWritesLine(Kind::Puppy, true, "obsidius_missing"));  // another stimulus's
    CHECK(!FailureWritesLine(Kind::Wipe, true, "lucky_missing"));
}

DOJO_TEST(BrcStimReadsADeathByObsidiusAsHisFightBegun)
{
    for (Kind kind : { Kind::Wipe, Kind::Restart })
        for (bool tested : { false, true })
            for (bool attackable : { false, true })
                CHECK(ReadDeath(kind, tested, attackable, false, { 39705, 0, 0, 1 }) == DeathReads::Fought);
}

// Nothing brings him to a shadow's fight. Read as his, it would be a pull he never answered, or before the wipe a
// return that never comes.
DOJO_TEST(BrcStimReadsNothingFromAShadowsKill)
{
    for (Kind kind : { Kind::Wipe, Kind::Restart })
        for (bool tested : { false, true })
            for (bool attackable : { false, true })
                CHECK(ReadDeath(kind, tested, attackable, false, { 40817, 39705, 76189, 1 }) == DeathReads::Nothing);
}

DOJO_TEST(BrcStimReadsAWardensKillOnlyAsHimLockedAgain)
{
    for (Kind kind : { Kind::Wipe, Kind::Restart })
    {
        CHECK(ReadDeath(kind, true, false, false, { 40017, 0, 0, 1 }) == DeathReads::Locked);
        // never his fight begun, and before the wipe one the unlock left alive
        CHECK(ReadDeath(kind, true, true, false, { 40017, 0, 0, 1 }) == DeathReads::Nothing);
        CHECK(ReadDeath(kind, false, false, false, { 40017, 0, 0, 1 }) == DeathReads::Nothing);
    }
}

DOJO_TEST(BrcStimReadsHimAsLockedByEitherOfItsReadings)
{
    CHECK(AttackableAtDeath(true, true, true));
    CHECK(!AttackableAtDeath(true, true, false));  // a warden is back since the staging spot
    CHECK(!AttackableAtDeath(true, false, true));
    CHECK(!AttackableAtDeath(true, false, false));
    CHECK(AttackableAtDeath(false, false, true));  // at the staging spot this round's reading is still to come
    CHECK(!AttackableAtDeath(false, true, false));
}

DOJO_TEST(BrcStimReadsOnlyLuckysKillAsThePullAnswered)
{
    CHECK(ReadDeath(Kind::Puppy, true, false, false, { 40008, 39700, 76665, 1 }) == DeathReads::Answered);
    for (uint32_t other : { 40011u, 40013u, 40015u })  // Spot, Buster and Runty: the stimulus sends Lucky
        CHECK(ReadDeath(Kind::Puppy, true, false, false, { other, 39700, 76665, 1 }) == DeathReads::Nothing);
    for (uint32_t own : { 39700u, 40008u, 40011u, 40013u, 40015u })  // before the first pull: a spot badly chosen
        CHECK(ReadDeath(Kind::Puppy, false, false, false, { own, 0, 0, 1 }) == DeathReads::Nothing);
}

DOJO_TEST(BrcStimReadsBeautyInWhoeverKilledHim)
{
    CHECK(ReadDeath(Kind::Puppy, true, false, false, { 39700, 0, 76030, 1 }) == DeathReads::BeautyCame);
    for (uint32_t by : { 0u, 39700u, 40008u, 40011u, 40013u, 40015u, 50284u })
        CHECK(ReadDeath(Kind::Puppy, true, false, true, { by, 0, 0, 1 }) == DeathReads::BeautyCame);
    for (Kind kind : { Kind::Wipe, Kind::Restart })  // she is no part of theirs
        CHECK(ReadDeath(kind, true, true, true, { 50284, 0, 0, 1 }) == DeathReads::Nothing);
}

DOJO_TEST(BrcStimReadsNothingFromAnybodyElsesKill)
{
    for (Kind kind : { Kind::Wipe, Kind::RestartPrep, Kind::Restart, Kind::QuickKill, Kind::Puppy })
        for (bool tested : { false, true })
        {
            CHECK(ReadDeath(kind, tested, false, false, {}) == DeathReads::Nothing);                  // a fall
            CHECK(ReadDeath(kind, tested, false, false, { 50284, 0, 0, 1 }) == DeathReads::Nothing);  // a zealot
        }
    CHECK(ReadDeath(Kind::Puppy, true, false, false, { 39705, 0, 0, 1 }) == DeathReads::Nothing);     // another's boss
    CHECK(ReadDeath(Kind::Wipe, true, false, false, { 40008, 39700, 0, 1 }) == DeathReads::Nothing);
    for (Kind kind : { Kind::RestartPrep, Kind::QuickKill })
        CHECK(ReadDeath(kind, true, false, false, { 39705, 0, 0, 1 }) == DeathReads::Nothing);        // no pull to read
}

// C8's fail is Beauty in, so no way out of the stimulus may hide it, whoever is at fault for the ending.
DOJO_TEST(BrcStimWritesTheLineAtEveryEndingOnceBeautyWasIn)
{
    for (char const* ending : { "brc_deadline", "aborted", "brc_body_changed", "brc_left_instance", "lucky_missing",
                                "lucky_not_home", "puppy_pull1_unanswered", "puppy_pull2_unanswered",
                                "fixture_died by=40011 spell=0 at_ms=9" })
        for (bool tested : { false, true })
            CHECK(EndingWritesLine(Kind::Puppy, tested, true, false, ending));
    for (char const* own : { "brc_deadline", "aborted", "puppy_pull1_unanswered",
                             "fixture_died by=40011 spell=0 at_ms=9" })
        CHECK(!EndingWritesLine(Kind::Puppy, true, false, false, own));  // she never came: rule B as it was
    CHECK(EndingWritesLine(Kind::Puppy, true, false, false, "lucky_missing"));
    CHECK(EndingWritesLine(Kind::Wipe, true, false, false, "obsidius_missing"));
    for (Kind kind : { Kind::Wipe, Kind::RestartPrep, Kind::Restart, Kind::QuickKill })
        CHECK(!EndingWritesLine(kind, true, true, false, "aborted"));  // S4's subject and no other's
}

// G8's fail is Obsidius locked again, so nothing that ends the pull after that reading may hide it.
DOJO_TEST(BrcStimWritesTheLineAtEveryEndingOnceObsidiusWasReadAsLocked)
{
    for (char const* ending : { "brc_deadline", "aborted", "brc_body_changed", "brc_left_instance", "no_stage_spot",
                                "obsidius_missing", "fixture_died by=40817 spell=0 at_ms=9",
                                "fixture_died by=0 spell=0 at_ms=9" })
        for (Kind kind : { Kind::Wipe, Kind::Restart })
        {
            for (bool tested : { false, true })
                CHECK(EndingWritesLine(kind, tested, false, true, ending));
            CHECK(!EndingWritesLine(kind, false, false, false, ending));
        }
    for (Kind kind : { Kind::RestartPrep, Kind::QuickKill, Kind::Puppy })
        CHECK(!EndingWritesLine(kind, true, false, true, "aborted"));  // he is no part of theirs
}

DOJO_TEST(BrcStimBeginsItsTestWithTheWipeTheRestartOrThePuppysPull)
{
    for (uint32_t pulls : { 0u, 1u, 2u })
    {
        CHECK(!TestBegun(Kind::Wipe, false, pulls));  // his kill at the first pull is the wipe and no reading yet
        CHECK(TestBegun(Kind::Wipe, true, pulls));
        for (bool wiped : { false, true })
        {
            CHECK(TestBegun(Kind::Restart, wiped, pulls));
            CHECK(TestBegun(Kind::Puppy, wiped, pulls) == (pulls > 0));
            CHECK(!TestBegun(Kind::RestartPrep, wiped, pulls));
            CHECK(!TestBegun(Kind::QuickKill, wiped, pulls));
        }
    }
}

namespace
{
struct StagedReading
{
    bool read = false;
    std::size_t tick = 0;
    uint64_t phaseMs = 0;
    uint64_t hisMs = 0;  // what Obsidius' own clock had seen by then
};

// The staging spot as the core runs it: each world tick with its length, the map's full pass on every third one from
// `firstPass` on, which brings him all the time since the pass before, and then the stimulus's look.
StagedReading ReadStaged(std::vector<uint32_t> const& ticks, std::size_t firstPass)
{
    StagedReading out;
    StagedWait wait;
    uint64_t sincePass = 0;
    for (std::size_t i = 0; i < ticks.size(); ++i)
    {
        out.tick = i;
        out.phaseMs += ticks[i];
        sincePass += ticks[i];
        if (i % 3 == firstPass)
        {
            out.hisMs += sincePass;
            sincePass = 0;
        }
        if (wait.Over(out.phaseMs))
        {
            out.read = true;
            break;
        }
    }
    return out;
}
}  // namespace

DOJO_TEST(BrcStimReadsObsidiusOnlyOnceHisOwnSecondIsOver)
{
    // A stall anywhere at the staging spot: he learns of it only with the map's next full pass.
    for (std::size_t firstPass : { 0u, 1u, 2u })
        for (std::size_t stalled = 0; stalled < 9; ++stalled)
            for (uint32_t stall : { 1000u, 2980u, 2990u, 3000u, 5000u, 60000u })
            {
                std::vector<uint32_t> ticks(600, 10);
                ticks[stalled] = stall;
                StagedReading const reading = ReadStaged(ticks, firstPass);
                CHECK(reading.read);
                CHECK(reading.phaseMs >= SettleMs);
                CHECK(reading.hisMs >= ObsidiusFreesMs);
            }
}

DOJO_TEST(BrcStimWaitsAtTheStagingSpotNoLongerThanAPassNeeds)
{
    for (std::size_t firstPass : { 0u, 1u, 2u })
    {
        StagedReading const steady = ReadStaged(std::vector<uint32_t>(600, 10), firstPass);
        CHECK(steady.read);
        CHECK_EQ(steady.tick, std::size_t(301));  // the 300th tick ends SettleMs, and he is read two later
    }
}

// Each wait against his second, with a second or more to spare: shorter, and he reads as locked, which fails G8.
DOJO_TEST(BrcStimWaitsArePinned)
{
    CHECK_EQ(ObsidiusFreesMs, 1000u);
    CHECK_EQ(SettleMs, 3000u);
    CHECK_EQ(AppearMs, 2000u);
    CHECK_EQ(SettleTicks, 3u);
}

DOJO_TEST(BrcStimReadsWardensBackAfterTheRestartWithoutAStagingSpot)
{
    CHECK(NoSpotReadsLocked(Kind::Restart, 1, true));
    CHECK(NoSpotReadsLocked(Kind::Restart, 7, true));
    CHECK(NoSpotReadsLocked(Kind::Restart, 0, false));   // he is dead himself, so nobody can attack him
    CHECK(!NoSpotReadsLocked(Kind::Restart, 0, true));   // the ground or a path: the setup's fault
    for (Kind kind : { Kind::Wipe, Kind::RestartPrep, Kind::QuickKill, Kind::Puppy })
        CHECK(!NoSpotReadsLocked(kind, 7, false));       // S1 looks for its spot before the wipe
}

DOJO_TEST(BrcStimWritesNoLineForAFixtureSomebodyElseKilled)
{
    for (Kind kind : { Kind::Wipe, Kind::Restart, Kind::Puppy })
        CHECK(!FailureWritesLine(kind, true, "fixture_died by=40017 spell=0 at_ms=9"));
}

DOJO_TEST(BrcStimKillsOnlyABossStillInItsFightWithEachOfItsAurasOn)
{
    KillMoment moment;
    moment.bossInFight = true;
    CHECK(KillFailure(moment).empty());
    moment.charmed = true;  // 75732 charms the fixture by design: the line stands
    CHECK(KillFailure(moment).empty());
    moment.missing = { 76628 };  // an aura that never landed would pass G9 for nothing
    CHECK_EQ(KillFailure(moment), "aura_not_landed"sv);
    moment.bossInFight = false;  // the boss leaving is the first reason
    CHECK_EQ(KillFailure(moment), "boss_left_before_kill"sv);
    moment.missing.clear();
    moment.charmed = false;
    CHECK_EQ(KillFailure(moment), "boss_left_before_kill"sv);
}
