// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Temple of the Jade Serpent stimuli's pure parts (DojoTjsStim.h): what `dojo tjs start` accepts, each stimulus's
// clocks and the failure codes that make it no data.

#include "DojoTjsStim.h"
#include "TestHarness.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>
#include <optional>
#include <string>
#include <vector>

using namespace Dojo::TjsStim;
using Dojo::Tjs::Boss;
using Dojo::Tjs::LorewalkerCase;

namespace
{
std::string TjsRefusal(std::string const& args) { return ParseStart(args).refusal; }

constexpr float Degree = 3.14159265f / 180.0f;

Point At(float angle, float yards) { return Point{ yards * std::cos(angle), yards * std::sin(angle), 0.0f }; }

// A point, and a scene of Mari's room, turned about her (at the origin) by `angle`: every trigger, side spot and pulse
// facing with it.
Point Turn(Point p, float angle)
{
    return Point{ p.x * std::cos(angle) - p.y * std::sin(angle), p.x * std::sin(angle) + p.y * std::cos(angle), p.z };
}

Volleys Turned(Volleys v, float angle)
{
    for (Point& p : v.triggers)
        p = Turn(p, angle);
    for (Point& p : v.sideSpots)
        p = Turn(p, angle);
    for (float& facing : v.facings)
        facing += angle;
    return v;
}

bool Near(float a, float b) { return std::fabs(a - b) < 0.01f; }

// Every candidate lands where it stands.
std::optional<Point> Flat(Point flat) { return flat; }

// The most clearance any landing of `land` has, over every candidate, by the Lib's own clearance.
float BestClear(Volleys const& v, float facing, Land const& land)
{
    std::vector<Zone> const zones = HydroZones(v);
    float best = -std::numeric_limits<float>::infinity();
    for (StandSpot const& c : StandCandidates(v.reach))
    {
        float const angle = facing + float(c.offsetDegrees) * Degree;
        Point const flat{ v.mari.x + c.distance * std::cos(angle), v.mari.y + c.distance * std::sin(angle), v.mari.z };
        if (std::optional<Point> const landed = land(flat))
            best = std::max(best, Clearance(*landed, zones));
    }
    return best;
}
}  // namespace

DOJO_TEST(TjsStimParsesEachStimulus)
{
    Parsed const wipe = ParseStart("wipe tjs-wipe-1");
    CHECK(wipe.refusal.empty());
    CHECK(wipe.start && wipe.start->kind == Kind::Wipe && wipe.start->token == "tjs-wipe-1");
    Parsed const kill = ParseStart("quickkill t sha");
    CHECK(kill.start && kill.start->kind == Kind::QuickKill && kill.start->boss == Boss::Sha);
    Parsed const lore = ParseStart("lorewalker-wipe t scroll-decay");
    CHECK(lore.start && lore.start->kind == Kind::LorewalkerWipe &&
          lore.start->lorewalkerCase == LorewalkerCase::ScrollDecay);
    Parsed const part = ParseStart("s7 t b");
    CHECK(part.start && part.start->kind == Kind::S7 && part.start->part == S7Part::B);
    Parsed const restart = ParseStart("restart t 4294967295");
    CHECK(restart.start && restart.start->kind == Kind::Restart && restart.start->instance == 4294967295u);
    for (Kind kind : { Kind::RestartPrep, Kind::Figments, Kind::Entrance })
    {
        Parsed const back = ParseStart(std::string(KindName(kind)) + " t");
        CHECK_MSG(back.start && back.start->kind == kind, KindName(kind));
    }
    CHECK_EQ(std::string(KindName(Kind::LorewalkerWipe)), std::string("lorewalker-wipe"));
    CHECK_EQ(std::string(KindName(Kind::RestartPrep)), std::string("restart-prep"));
}

DOJO_TEST(TjsStimRefusesWhatItDoesNotKnow)
{
    CHECK_EQ(TjsRefusal(""), std::string("unknown_stimulus"));
    CHECK_EQ(TjsRefusal("elevator t"), std::string("unknown_stimulus"));  // Throne of the Tides'
    CHECK_EQ(TjsRefusal("lorewalker_wipe t suns2"), std::string("unknown_stimulus"));
    CHECK_EQ(TjsRefusal("wipe"), std::string("invalid_token"));
    CHECK_EQ(TjsRefusal("wipe T"), std::string("invalid_token"));
    CHECK_EQ(TjsRefusal("wipe tjs_wipe"), std::string("invalid_token"));
    CHECK_EQ(TjsRefusal("wipe t 1"), std::string("invalid_arguments"));
    CHECK_EQ(TjsRefusal("entrance t x"), std::string("invalid_arguments"));
    CHECK_EQ(TjsRefusal("quickkill t"), std::string("invalid_arguments"));
    CHECK_EQ(TjsRefusal("quickkill t ozumat"), std::string("unknown_boss"));
    CHECK_EQ(TjsRefusal("lorewalker-wipe t"), std::string("invalid_arguments"));
    CHECK_EQ(TjsRefusal("lorewalker-wipe t peril_dead"), std::string("unknown_case"));
    CHECK_EQ(TjsRefusal("s7 t c"), std::string("unknown_part"));
    CHECK_EQ(TjsRefusal("s7 t a b"), std::string("invalid_arguments"));
    CHECK_EQ(TjsRefusal("restart t"), std::string("invalid_arguments"));
    CHECK_EQ(TjsRefusal("restart t 0"), std::string("invalid_instance"));
    CHECK_EQ(TjsRefusal("restart t 4294967296"), std::string("invalid_instance"));
}

DOJO_TEST(TjsStimS1ReadsLiuSReturnLongNeverShort)
{
    CHECK_EQ(LiuBackMs(10000, std::optional<uint64_t>(31000), 40000), 21000u);
    // Never back: the whole wait, past G8's 60 s.
    CHECK_EQ(LiuBackMs(10000, std::nullopt, 10000 + LiuBackWaitMs), static_cast<uint32_t>(LiuBackWaitMs));
    static_assert(LiuBackWaitMs > 60000, "a return later than G8's 60 s reads past the bar, never under it");
    CHECK(!LiuBackWaitOver(10000, 10000 + LiuBackWaitMs - 1));
    CHECK(LiuBackWaitOver(10000, 10000 + LiuBackWaitMs));
}

DOJO_TEST(TjsStimS1AFightThatNeverEndsIsAReadingNotAFailure)
{
    // A23: only a phase 3 never reached is no data. A Liu who never leaves her fight is S1's reading, the whole wait.
    CHECK_EQ(std::string(WipeFailure(false)), std::string("phase3_not_reached"));
    CHECK_EQ(std::string(WipeFailure(true)), std::string(""));
}

DOJO_TEST(TjsStimS1LiuIsBackOnlyHomeAndFreeOfBothFlags)
{
    LiuHome home;
    home.alive = home.notStarted = true;
    home.homeYards = LiuHomeYards;
    static_assert(LiuHomeYards == 4.0f, "home within 4 yd");
    CHECK(LiuIsBack(home));
    LiuHome one = home;
    one.alive = false;
    CHECK(!LiuIsBack(one));
    one = home;
    one.evading = true;
    CHECK(!LiuIsBack(one));
    one = home;
    one.notSelectable = true;
    CHECK(!LiuIsBack(one));
    one = home;
    one.nonAttackable = true;  // A23: she can be selected and still not be attacked
    CHECK(!LiuIsBack(one));
    one = home;
    one.homeYards = 4.01f;
    CHECK(!LiuIsBack(one));
    one = home;
    one.notStarted = false;
    CHECK(!LiuIsBack(one));
}

DOJO_TEST(TjsStimS3NamesEachBossSMomentNeverSeen)
{
    CHECK_EQ(std::string(MomentFailure(Boss::Mari)), std::string("burst_not_seen"));
    CHECK_EQ(std::string(MomentFailure(Boss::Lorewalker)), std::string("zao_not_corrupted"));
    CHECK_EQ(std::string(MomentFailure(Boss::Liu)), std::string("yulon_not_summoned"));
    CHECK_EQ(std::string(MomentFailure(Boss::Sha)), std::string("bounds_not_seen"));
    static_assert(QuickKillLimitMs == 5000, "G9's registered 5 s");
}

DOJO_TEST(TjsStimS3MariSFixtureTakesTheNearestPool)
{
    std::vector<Pool> const pools = { Pool{ Spot{ 10.0f, 0.0f, 0.0f }, 5.0f }, Pool{ Spot{ 0.0f, 6.0f, 0.0f }, 5.0f },
                                      Pool{ Spot{ -8.0f, 0.0f, 0.0f }, 5.0f } };
    CHECK(NearestPool(Point{}, pools) == std::optional<std::size_t>(1));
    CHECK(NearestPool(Point{ 9.0f, 0.0f, 0.0f }, pools) == std::optional<std::size_t>(0));
    // Across the ground: her pool lies yards under the landing, which makes no pool farther than another.
    std::vector<Pool> const deep = { Pool{ Spot{ 7.0f, 0.0f, 0.0f }, 5.0f }, Pool{ Spot{ 6.0f, 0.0f, -9.0f }, 5.0f } };
    CHECK(NearestPool(Point{}, deep) == std::optional<std::size_t>(1));
    CHECK(!NearestPool(Point{}, {}));
}

DOJO_TEST(TjsStimS3WaitsForThePoolSAuraWithinTheKillSWindow)
{
    // A26: in a pool with its aura on, or still waiting: nothing to say. Past G9's 5 s: which of the two never came.
    CHECK_EQ(std::string(PoolFailure(true, true, 0)), std::string(""));
    CHECK_EQ(std::string(PoolFailure(true, true, QuickKillLimitMs)), std::string(""));
    CHECK_EQ(std::string(PoolFailure(false, false, QuickKillLimitMs - 1)), std::string(""));
    CHECK_EQ(std::string(PoolFailure(true, false, QuickKillLimitMs - 1)), std::string(""));
    CHECK_EQ(std::string(PoolFailure(false, false, QuickKillLimitMs)), std::string("residue_pool_missing"));
    CHECK_EQ(std::string(PoolFailure(true, false, QuickKillLimitMs)), std::string("aura_not_landed"));
}

DOJO_TEST(TjsStimS4WaitsPastTheScrollSDecay)
{
    CHECK(!DecayWaitOver(1000, 1000 + 310000));
    CHECK(DecayWaitOver(1000, 1000 + 310001));
    // Read in whole seconds, rounded up: 310.001 s reads 311, so "more than 310" holds exactly when it is true.
    CHECK_EQ(DeadSeconds(310000), 310u);
    CHECK_EQ(DeadSeconds(310001), 311u);
    CHECK_EQ(ResetReadMs(5000, std::optional<uint64_t>(8000), 9000), 3000u);
    CHECK_EQ(ResetReadMs(5000, std::nullopt, 5000 + ResetWaitMs), static_cast<uint32_t>(ResetWaitMs));
    // A clock that went back reads long, past every bar, never 0 (#706 review r1 M8).
    CHECK_EQ(ResetReadMs(5000, std::optional<uint64_t>(4000), 9000), std::numeric_limits<uint32_t>::max());
    CHECK_EQ(ResetReadMs(5000, std::nullopt, 4000), std::numeric_limits<uint32_t>::max());
    CHECK_EQ(LiuBackMs(10000, std::optional<uint64_t>(9000), 40000), std::numeric_limits<uint32_t>::max());
    static_assert(ResetWaitMs > 10000, "a reset later than G8's 10 s reads past the bar, never under it");
    static_assert(StrifeStacks == 6 && SunsKilled == 2 && SunTriggers == 5, "S4's registered cases");
    static_assert(StoryAgainMs == 2000, "the story again within 2 s of the Scroll's next death");
    CHECK_EQ(std::string(LorewalkerFailure(false, false, false)), std::string("story_not_started"));
    CHECK_EQ(std::string(LorewalkerFailure(true, false, false)), std::string("state_not_reached"));
    CHECK_EQ(std::string(LorewalkerFailure(true, true, true)), std::string("scroll_object_left"));
    CHECK(LorewalkerFailure(true, true, false).empty());
}

DOJO_TEST(TjsStimS7ReadsTheTriggersLong)
{
    CHECK(!StacksStalled(1000, 1000 + StacksStalledMs - 1));
    CHECK(StacksStalled(1000, 1000 + StacksStalledMs));
    static_assert(StacksStalledMs == 10000, "no rise in 10 s");
    CHECK_EQ(UltimateMs(20000, std::optional<uint64_t>(21500), 22000), 1500u);
    CHECK_EQ(UltimateMs(20000, std::nullopt, 20000 + UltimateWaitMs), static_cast<uint32_t>(UltimateWaitMs));
    static_assert(UltimateShortMs == std::numeric_limits<uint32_t>::max(), "a cast short of 10 stacks fails");
    static_assert(UltimateWaitMs > 3000, "a cast later than G7's 3 s reads past the bar, never under it");
    static_assert(ReleaseWatchMs == 45000, "design D5: read until 45 s after the Bounds");
    static_assert(IntensityCap == 10, "Ultimate Power at the 10th stack");
    CHECK_EQ(std::string(S7Failure(S7Part::A, false, false)), std::string("trial_not_started"));
    CHECK_EQ(std::string(S7Failure(S7Part::A, true, true)), std::string("stacks_stalled"));
    CHECK_EQ(std::string(S7Failure(S7Part::B, false, false)), std::string("bounds_not_seen"));
    CHECK_EQ(std::string(S7Failure(S7Part::B, true, true)), std::string("no_figment"));
    CHECK(S7Failure(S7Part::B, true, false).empty());
}

DOJO_TEST(TjsStimS7ReadsIntensityASecondAfterTheFirstBlow)
{
    static_assert(IntensityReadMs == 1000, "PM 2026-12-24: one second after the first landed blow");
    CHECK(!IntensityDue(std::nullopt, 60000));  // no blow has landed: nothing to read
    CHECK(!IntensityDue(std::optional<uint64_t>(5000), 5999));
    CHECK(IntensityDue(std::optional<uint64_t>(5000), 6000));
}

// PM 2026-12-24, gate rule B: blows landed on him in his fight and Intensity never came, so the line is written.
DOJO_TEST(TjsStimS7WritesItsLineWhenIntensityNeverCame)
{
    IntensityWatch watch;
    watch.Sample(false, false);  // before the first blow he is in no fight, and has left none
    watch.Blow(false, true, 1000);
    watch.Blow(true, true, 2000);
    watch.Sample(false, true);
    watch.Blow(true, true, 3000);
    watch.Sample(false, true);
    CHECK_EQ(watch.blows, 2u);
    CHECK_EQ(watch.SinceFirstMs(12500).value_or(0), 10500u);
    CHECK_EQ(std::string(watch.StallFailure()), std::string());
}

DOJO_TEST(TjsStimS7NamesAStallItDidNotRead)
{
    IntensityWatch none;
    none.Sample(false, true);
    none.Blow(false, true, 1000);  // a miss
    none.Blow(true, false, 2000);  // a blow on a foe who is in no fight
    CHECK_EQ(none.blows, 0u);
    CHECK(!none.SinceFirstMs(12000));
    CHECK_EQ(std::string(none.StallFailure()), std::string("no_blow_landed"));

    // He left once and was hit again: that isn't one fight, whatever he does later.
    IntensityWatch left;
    left.Blow(true, true, 1000);
    left.Sample(false, false);
    left.Blow(true, true, 2000);
    left.Sample(false, true);
    CHECK_EQ(std::string(left.StallFailure()), std::string("strife_left"));

    // Seen once is seen, also before the first blow: his partner's fight can start it.
    IntensityWatch early;
    early.Sample(true, false);
    early.Blow(true, true, 1000);
    early.Sample(false, true);
    CHECK_EQ(std::string(early.StallFailure()), std::string("stacks_stalled"));
}

DOJO_TEST(TjsStimS2CountsTheCourtyard)
{
    static_assert(CourtyardPrepKills == 9 && CourtyardKills == 17, "9 of the courtyard's 17 before the restart");
    CHECK_EQ(std::string(PrepFailure(8)), std::string("count_not_saved"));
    CHECK(PrepFailure(9).empty());
    CHECK_EQ(LiuMs(5000, std::optional<uint64_t>(9000), 9500), 4000u);
    CHECK_EQ(LiuMs(5000, std::nullopt, 5000 + LiuWaitMs), static_cast<uint32_t>(LiuWaitMs));
    // A restart short of its 17th kill: a count other than nine is the reading failing, written; nine found is the
    // courtyard's own loss (#706 review r2 N1).
    CHECK(CountLost(0));
    CHECK(CountLost(8));
    CHECK(CountLost(10));
    CHECK(!CountLost(9));
    static_assert(LiuWaitMs > 10000, "a summon later than C2's 10 s reads past the bar, never under it");
}

DOJO_TEST(TjsStimS5KillsBeforeTheSecondBoundsAndCountsTouchHolders)
{
    static_assert(KillAfterFirstBoundsMs == 55000, "about 5 s before the second Bounds, 60 s after the first");
    CHECK_EQ(std::string(FigmentsFailure(false, true, false)), std::string("second_bounds_not_seen"));
    CHECK_EQ(std::string(FigmentsFailure(true, false, false)), std::string("kill_late"));
    CHECK_EQ(std::string(FigmentsFailure(true, true, true)), std::string("party_lost"));
    CHECK(FigmentsFailure(true, true, false).empty());
    TouchCount touch;
    CHECK_EQ(touch.Applications(), 0u);
    touch.Application(1);
    touch.Sample(1);
    touch.Application(2);
    touch.Sample(0);
    CHECK_EQ(touch.Applications(), 2u);
    CHECK_EQ(touch.HoldersMax(), 2u);
}

// S5 reads the second Bounds' figments. They are made in its cast's call, so they are seen before its aura is.
namespace
{
// The Sha's side of S5's first Bounds, 50 ms a tick: five figments, their kills carried out at once.
struct FirstBounds
{
    BoundsEnd end;
    uint64_t now = 20000;
    uint32_t alive = 5, made = 5;
    bool up = true;
    bool endsWithin = false;      // his script ends the Bounds within the last figment's death
    BoundsSeen heard;             // what the next tick hears
    std::vector<uint64_t> kills;  // from the aura on: all but one, then the last

    void Tick()
    {
        BoundsSeen seen = heard;
        heard = BoundsSeen();
        seen.auraUp = up;
        seen.figmentsAlive = alive;
        seen.figmentsMade = made;
        BoundsEnd::Step const step = end.Next(now, seen);
        if (step != BoundsEnd::Step::None)
        {
            kills.push_back(now - 20000);
            alive = step == BoundsEnd::Step::KillAllButOne ? 1 : 0;
        }
        if (step == BoundsEnd::Step::KillLast)
        {
            up = up && !endsWithin;
            BoundsSeen after;
            after.auraUp = up;
            after.figmentsMade = made;
            CHECK(end.Next(now, after) == BoundsEnd::Step::None);
        }
        now += 50;
    }
    void Run(uint64_t ms)
    {
        for (uint64_t const until = now + ms; now < until;)
            Tick();
    }
    void Hear(bool BoundsSeen::* what)
    {
        heard.*what = true;
        Tick();
    }
};
}  // namespace

DOJO_TEST(TjsStimS5ReadsABoundsEndedByItsFigments)
{
    FirstBounds good;
    good.Hear(&BoundsSeen::fought);  // a blow from before it counts for nothing
    good.Run(3000);                  // the last one dies in the tick at 3000
    CHECK(good.kills == (std::vector<uint64_t>{ 2000, 3000 }));
    CHECK(!good.end.Settled());
    good.up = false;
    good.Run(1500);
    CHECK(good.end.Held());
    CHECK(good.end.BackMs() == std::optional<uint32_t>(50));
    CHECK(!good.end.Settled());  // he is back, but he doesn't fight yet
    good.Hear(&BoundsSeen::fought);
    CHECK(good.end.Settled());
    CHECK(good.end.FightsMs() == std::optional<uint32_t>(1500));
    CHECK(good.end.Reason() == std::optional<BoundsReason>(BoundsReason::Figments));
    good.up = true;  // the next Bounds changes nothing, nor does his next evade
    good.Run(5000);
    good.Hear(&BoundsSeen::evaded);
    CHECK_EQ(good.kills.size(), std::size_t(2));
    CHECK(good.end.Settled() && good.end.BackMs() == std::optional<uint32_t>(50));
    CHECK(good.end.Reason() == std::optional<BoundsReason>(BoundsReason::Figments));
}

// His return is read within the tick of the last kill, so a slow tick after it is not his.
DOJO_TEST(TjsStimS5ReadsHisReturnInTheTickOfTheKill)
{
    FirstBounds slow;
    slow.endsWithin = true;
    slow.Run(3050);
    CHECK(slow.end.BackMs() == std::optional<uint32_t>(0));
    slow.now += 1100;
    slow.Hear(&BoundsSeen::fought);
    CHECK(slow.end.Settled() && slow.end.Held() && slow.end.BackMs() == std::optional<uint32_t>(0));
    CHECK(slow.end.FightsMs() == std::optional<uint32_t>(1150));
    CHECK(slow.end.Reason() == std::optional<BoundsReason>(BoundsReason::Figments));
}

// Each is his fault, so each has its line.
DOJO_TEST(TjsStimS5WritesABoundsThatEndsWrongly)
{
    FirstBounds stuck;  // its figments are dead, and it holds on
    stuck.Run(13000);
    CHECK(!stuck.end.Settled());
    stuck.Run(100);
    CHECK(stuck.end.Settled() && stuck.end.Held());
    CHECK(stuck.end.BackMs() == std::optional<uint32_t>(10000));
    CHECK(!stuck.end.FightsMs() && !stuck.end.Reason());  // it hasn't ended

    // It ends before a tick saw it up, with all five alive, or with the last one.
    for (uint64_t const ms : { 0, 1000, 2500 })
    {
        FirstBounds loose;
        loose.Run(ms);
        loose.up = false;
        loose.Tick();
        CHECK_MSG(loose.end.Settled() && !loose.end.Held(), std::to_string(ms));
        CHECK_MSG(!loose.end.BackMs() && !loose.end.FightsMs(), std::to_string(ms));
        CHECK_MSG(loose.end.Reason() == std::optional<BoundsReason>(BoundsReason::Early), std::to_string(ms));
    }

    FirstBounds idle;  // he comes back and does nothing
    idle.Run(3050);
    idle.up = false;
    idle.Run(10000);
    CHECK(!idle.end.Settled());
    idle.Run(100);
    CHECK(idle.end.Settled() && idle.end.Held());
    CHECK(idle.end.BackMs() == std::optional<uint32_t>(50));
    CHECK(!idle.end.FightsMs());  // the wait itself would pass the bar
    CHECK(idle.end.Reason() == std::optional<BoundsReason>(BoundsReason::Figments));

    for (uint64_t const ms : { 0, 100 })  // it makes no figment at all: nobody else's hand killed one
    {
        FirstBounds none;
        none.alive = none.made = 0;
        none.Run(ms);
        none.up = false;
        none.Run(10200);
        CHECK_MSG(none.end.Settled() && !none.end.Gone(), std::to_string(ms));
    }
}

// The Bounds end for another reason than its figments: a reading that only looks at the times could pass.
DOJO_TEST(TjsStimS5NamesAnotherEndThanItsFigments)
{
    for (uint64_t const ms : { 0, 500, 2500 })
        for (uint32_t const left : { 0u, 5u })  // his evade takes the aura and the figments, now or an update later
        {
            FirstBounds reset;
            reset.Run(ms);
            reset.up = false;
            reset.alive = left;
            reset.Hear(&BoundsSeen::evaded);
            CHECK_MSG(reset.end.Settled() && !reset.end.Held(), std::to_string(ms));
            CHECK_MSG(reset.end.Reason() == std::optional<BoundsReason>(BoundsReason::Reset), std::to_string(ms));
            CHECK_MSG(!reset.end.BackMs() && !reset.end.FightsMs(), std::to_string(ms));
        }

    for (uint64_t const ms : { 0, 700 })  // at the last death, or a little later, he resets, and is pulled again
    {
        FirstBounds late;
        late.endsWithin = true;
        late.Run(3050 + ms);
        late.heard.fought = true;
        late.Hear(&BoundsSeen::evaded);
        CHECK_MSG(late.end.Settled() && late.end.Held(), std::to_string(ms));
        CHECK_MSG(late.end.Reason() == std::optional<BoundsReason>(BoundsReason::Reset), std::to_string(ms));
        CHECK_MSG(late.end.BackMs() == std::optional<uint32_t>(0) && !late.end.FightsMs(), std::to_string(ms));
    }

    for (uint64_t const ms : { 2500, 3050, 4000 })  // the aura runs out by itself
    {
        FirstBounds over;
        over.Run(ms);
        over.up = false;
        over.Hear(&BoundsSeen::expired);
        CHECK_MSG(over.end.Settled() && over.end.Held() == (ms > 3000), std::to_string(ms));
        CHECK_MSG(over.end.Reason() == std::optional<BoundsReason>(BoundsReason::Expired), std::to_string(ms));
        CHECK_MSG(over.end.BackMs() == (ms > 3000 ? std::optional<uint32_t>(ms - 3000) : std::nullopt),
                  std::to_string(ms));
    }

    CHECK(ReasonName(BoundsReason::Figments) == "figments" && ReasonName(BoundsReason::Expired) == "expired");
    CHECK(ReasonName(BoundsReason::Reset) == "reset" && ReasonName(BoundsReason::Early) == "early");
    CHECK(ReasonName(std::nullopt) == "na");
}

// A member's death ends it without data, unless he was at fault by then.
DOJO_TEST(TjsStimS5KeepsAFaultFromBeforeADeath)
{
    for (uint64_t const ms : { 1000, 3050, 4000 })  // all alive, the last one just dead, a second later
    {
        FirstBounds good;
        good.Run(ms);
        good.Hear(&BoundsSeen::lost);
        CHECK_MSG(!good.end.Settled(), std::to_string(ms));
    }

    for (uint64_t const ms : { 0, 1000, 3050 })  // a wipe: he evades because they are dead
        for (uint32_t const left : { 0u, 5u })
        {
            FirstBounds wipe;
            wipe.Run(ms);
            wipe.up = false;
            wipe.alive = left;
            wipe.heard.lost = true;
            wipe.Hear(&BoundsSeen::evaded);
            CHECK_MSG(!wipe.end.Settled(), std::to_string(ms));
        }

    FirstBounds stuck;
    stuck.Run(4050);
    stuck.heard.evaded = true;
    stuck.Hear(&BoundsSeen::lost);
    CHECK(stuck.end.Settled() && stuck.end.BackMs() == std::optional<uint32_t>(1050));

    for (uint64_t const ms : { 1000, 1050 })  // back in time, or not, and nothing from him yet
    {
        FirstBounds back;
        back.Run(3000 + ms);
        back.up = false;
        back.Tick();
        back.Hear(&BoundsSeen::lost);
        CHECK_MSG(back.end.Settled() == (ms > 1000), std::to_string(ms));
    }
}

DOJO_TEST(TjsStimS5KnowsFigmentsKilledByAnotherHand)
{
    for (uint64_t const ms : { 0, 1000 })  // the party killed them, and he came back as he should: nothing against him
    {
        FirstBounds ended;
        ended.Run(ms);
        ended.alive = 0;
        ended.up = false;
        ended.Tick();
        CHECK_MSG(ended.end.Gone() && !ended.end.Settled(), std::to_string(ms));
    }

    for (uint64_t const ms : { 50, 1000, 1050 })  // his return is seen later: within a second he did as he should
    {
        FirstBounds late;
        late.Run(1000);
        late.alive = 0;
        late.Run(ms);
        late.up = false;
        late.Tick();
        CHECK_MSG(late.end.Gone() == (ms <= 1000), std::to_string(ms));
        CHECK_MSG(late.end.BackMs().has_value() == (ms > 1000), std::to_string(ms));
    }

    FirstBounds stuck;  // they are dead, but it holds on: that is read
    stuck.Run(2500);
    stuck.alive = 0;
    stuck.Run(10100);
    CHECK(stuck.end.Settled() && !stuck.end.Gone());
    CHECK(stuck.end.BackMs() == std::optional<uint32_t>(10000));
    CHECK_EQ(stuck.kills.size(), std::size_t(1));  // no last one left to kill
}

DOJO_TEST(TjsStimS5SortsFigmentsByTheirBounds)
{
    BoundsFigments sorted;
    CHECK_EQ(sorted.Count(), 0u);
    sorted.Cast(5);
    for (uint64_t guid = 1; guid <= 5; ++guid)
        sorted.Figment(guid);
    CHECK_EQ(sorted.Count(), 0u);  // cast, its aura not up yet
    sorted.Up();
    CHECK_EQ(sorted.Count(), 1u);
    CHECK_EQ(sorted.Living(), 5u);
    CHECK_EQ(sorted.Made(), 5u);

    sorted.Cast(4);
    for (uint64_t guid : { 4, 5, 11, 12, 13, 14, 11, 12 })  // two of the first still live; each is seen every update
        sorted.Figment(guid);
    sorted.Up();
    for (uint64_t guid : { 5, 13, 14 })
        sorted.Figment(guid);
    CHECK_EQ(sorted.Count(), 2u);
    CHECK_EQ(sorted.Living(), 4u);
    CHECK_EQ(sorted.Made(), 4u);

    BoundsFigments cancelled;
    cancelled.Cast(5);
    for (uint64_t guid = 1; guid <= 5; ++guid)
        cancelled.Figment(guid);
    cancelled.Cast(5);  // the first one's aura never came: no Bounds
    for (uint64_t guid = 6; guid <= 9; ++guid)
        cancelled.Figment(guid);
    cancelled.Up();
    CHECK_EQ(cancelled.Count(), 1u);
    CHECK_EQ(cancelled.Made(), 4u);
}

DOJO_TEST(TjsStimS5StartsOnlyWithTheWholePartyInHisRoom)
{
    // A scene: his door at the origin, his home 50 yd south of it, the room in between and about him.
    Point const door{};
    Point const home{ 0.0f, -50.0f, 0.0f };
    static_assert(ShaLeashYards == 53.0f && DoorInsideYards == 2.0f, "his leash; clear of the doorway");
    CHECK(InsideRoom(Point{ 0.0f, -2.0f, 0.0f }, door, home));
    CHECK(!InsideRoom(Point{ 0.0f, -1.9f, 0.0f }, door, home));  // in the doorway
    CHECK(!InsideRoom(Point{ 0.0f, 3.0f, 0.0f }, door, home));   // outside it
    CHECK(InsideRoom(Point{ 20.0f, -30.0f, 0.0f }, door, home));
    CHECK(InsideRoom(Point{ 0.0f, -100.0f, 0.0f }, door, home));
    CHECK(!InsideRoom(Point{ 0.0f, -103.5f, 0.0f }, door, home));  // past the door's plane, but beyond his leash
    CHECK(!InsideRoom(Point{ 0.0f, -50.0f, 60.0f }, door, home));  // on another floor
    CHECK_EQ(std::string(RoomFailure(0, true)), std::string(""));
    CHECK_EQ(std::string(RoomFailure(1, true)), std::string("party_outside_room"));
    CHECK_EQ(std::string(RoomFailure(1, false)), std::string("party_outside_room"));
    CHECK_EQ(std::string(RoomFailure(0, false)), std::string("sha_door_open"));
}

DOJO_TEST(TjsStimS6PutsThePartyThirtyYardsOfPathBack)
{
    // Round a corner: 20 yd east, then north. 30 yd of path is 10 yd up the second leg, 22.36 yd as the crow flies.
    std::vector<Point> const corner = { Point{}, Point{ 20.0f, 0.0f, 0.0f }, Point{ 20.0f, 40.0f, 0.0f } };
    std::optional<PathSpot> const spot = AlongPath(corner, 30.0f);
    CHECK(spot.has_value());
    if (spot)
    {
        CHECK(Near(spot->at.x, 20.0f) && Near(spot->at.y, 10.0f) && Near(spot->at.z, 0.0f));
        CHECK(Near(spot->walked, 30.0f));
        CHECK(Near(spot->straight, 22.36f));
    }
    std::optional<PathSpot> const corner20 = AlongPath(corner, 20.0f);  // exactly a path's own point
    CHECK(corner20 && Near(corner20->at.x, 20.0f) && Near(corner20->at.y, 0.0f) && Near(corner20->walked, 20.0f));
    // Shorter than asked: its end, with the yards there are.
    std::optional<PathSpot> const end = AlongPath({ Point{}, Point{ 3.0f, 4.0f, 0.0f } }, 30.0f);
    CHECK(end && Near(end->at.x, 3.0f) && Near(end->at.y, 4.0f) && Near(end->walked, 5.0f) &&
          Near(end->straight, 5.0f));
    // A point repeated on the path is no leg.
    std::optional<PathSpot> const twice = AlongPath({ Point{}, Point{}, Point{ 0.0f, 10.0f, 0.0f } }, 4.0f);
    CHECK(twice && Near(twice->at.y, 4.0f) && Near(twice->walked, 4.0f));
    CHECK(!AlongPath({ Point{} }, 30.0f));
    CHECK(!AlongPath({}, 30.0f));
}

DOJO_TEST(TjsStimS6UsesTheRegisteredPoints)
{
    static_assert(EntranceTrigger == 7854 && ExitTrigger == 7687, "retail's entrance on niche 7, its exit inside");
    CHECK(Yards(EntranceArrival, Point{ 953.37f, -2487.5f, 180.43f }) < 0.001f);
    CHECK(Yards(NicheLand, Point{ 5803.97f, 591.09f, 660.88f }) < 0.001f);
    static_assert(BotsWatchMs == ElevatorWatchMs && BotsWatchMs > 30000, "an arrival past G11's 30 s reads long");
    CHECK(StayedPut(Point{ 1.0f, 1.0f, 1.0f }, Point{ 1.5f, 1.5f, 1.0f }));
    CHECK(StayedPut(Point{ 1.0f, 1.0f, 1.0f }, Point{ 2.0f, 1.0f, 1.0f }));  // 1 yd is within 1 yd
    CHECK(!StayedPut(Point{ 1.0f, 1.0f, 1.0f }, Point{ 2.5f, 1.0f, 1.0f }));
    CHECK_EQ(std::string(EntranceFailure(false, 4)), std::string("trigger_missing"));
    CHECK_EQ(std::string(EntranceFailure(true, 0)), std::string("no_party"));
    // A portal that moves nobody is G11's reading (arrived=0), never no data (tjs gate audit).
    CHECK_EQ(std::string(EntranceFailure(true, 4)), std::string(""));
}

DOJO_TEST(TjsStimMariStandsOnEveryVolleysKeepOut)
{
    // stim-fix A: each volley's spots with their spells' radii (106267, 106105, 106104) and the fixture's 4 yd margin.
    static_assert(StandMargin == 4.0f, "the fixture's 1.5 yd size and 2.5 yd more");
    static_assert(BottomRadius == 8.0f && SideRadius == 5.0f && PulseRadius == 3.5f, "106267, 106105, 106104");
    static_assert(BottomReach == 50.0f && PulseTicks == 7 && PulseStep == 2.0f, "WiseMari.cpp's");
    Volleys v;
    v.reach = 16.5f;
    v.facings = { 0.0f };
    v.sideSpots = { Point{ 0.0f, -18.0f, 0.0f } };
    // The triggers as her script finds them (the runtime's own search within BottomReach): each is kept out.
    v.triggers = { Point{ 20.0f, 5.0f, 0.0f } };
    std::vector<Zone> const zones = HydroZones(v);
    CHECK_EQ(zones.size(), std::size_t(1 + 1 + PulseTicks));
    std::size_t bottom = 0, side = 0, pulse = 0;
    for (Zone const& z : zones)
    {
        if (z.radius == BottomRadius)
        {
            ++bottom;
            CHECK(Near(z.at.x, 20.0f) && Near(z.at.y, 5.0f));
        }
        else if (z.radius == SideRadius)
        {
            ++side;
            CHECK(Near(z.at.x, 0.0f) && Near(z.at.y, -18.0f));
        }
        else if (z.radius == PulseRadius)
        {
            // From her reach out along the facing, a tick every 2 yd: 16.5 to 28.5 yd.
            CHECK_MSG(Near(z.at.y, 0.0f) && z.at.x >= 16.49f && z.at.x <= 28.51f, std::to_string(z.at.x));
            CHECK(Near(std::fmod(z.at.x - 16.5f, 2.0f), 0.0f));
            ++pulse;
        }
    }
    CHECK_EQ(bottom, std::size_t(1));
    CHECK_EQ(side, std::size_t(1));
    CHECK_EQ(pulse, std::size_t(PulseTicks));
    // Clearance: flat yards outside the nearest keep-out (radius and margin); none at all reads infinite.
    CHECK(Near(Clearance(Point{ 20.0f, 25.0f, 9.0f }, { Zone{ Point{ 20.0f, 5.0f, 0.0f }, BottomRadius } }), 8.0f));
    CHECK(Near(Clearance(Point{ 20.0f, 7.0f, 0.0f }, { Zone{ Point{ 20.0f, 5.0f, 0.0f }, BottomRadius } }), -10.0f));
    CHECK(Clearance(Point{}, {}) == std::numeric_limits<float>::infinity());
}

DOJO_TEST(TjsStimMariStandCandidatesFillHerRoomNearestFirst)
{
    // Beside's distance (her reach and 5.5 yd) out to 30 yd every 2 yd, each every 15 degrees from her facing.
    static_assert(StandStepDegrees == 15 && StandRingYards == 2.0f && StandFarYards == 30.0f, "her room");
    static_assert(StandPastReach == 5.5f, "Beside's: the fixture's 1.5 yd size and NearYards' 4");
    std::vector<StandSpot> const all = StandCandidates(16.5f);
    CHECK_EQ(all.size(), std::size_t(5 * 24));
    CHECK(all.front().offsetDegrees == 0 && Near(all.front().distance, 22.0f));
    CHECK(all[1].offsetDegrees == 15 && all[2].offsetDegrees == -15);
    CHECK(all[23].offsetDegrees == 180 && Near(all[23].distance, 22.0f));
    CHECK(all[24].offsetDegrees == 0 && Near(all[24].distance, 24.0f));
    CHECK(all.back().offsetDegrees == 180 && Near(all.back().distance, 30.0f));
    // A wider reach starts farther out and still ends at the room's 30 yd.
    std::vector<StandSpot> const wide = StandCandidates(20.5f);
    CHECK(Near(wide.front().distance, 26.0f) && Near(wide.back().distance, 30.0f));
    CHECK_EQ(wide.size(), std::size_t(3 * 24));
}

DOJO_TEST(TjsStimMariStandTakesTheMostClearanceNotTheFirstClear)
{
    // One trigger just off her right front: the first candidate in order that clears is +15 at 22 yd by half a yard,
    // the most clearance is on the far side of the room.
    Volleys v;
    v.reach = 16.5f;
    Point const plus15 = At(15.0f * Degree, 22.0f);
    v.triggers = { Point{ plus15.x, plus15.y - 12.5f, 0.0f } };
    std::vector<Zone> const zones = HydroZones(v);
    CHECK(Clearance(At(0.0f, 22.0f), zones) < 0.0f);
    CHECK(Near(Clearance(plus15, zones), 0.5f));
    std::optional<Stand> const stand = MariStand(v, 0.0f, Flat);
    CHECK(stand.has_value());
    if (!stand)
        return;
    CHECK_EQ(stand->offsetDegrees, 165);
    CHECK(Near(stand->distance, 30.0f));
    CHECK(stand->clear > 30.0f);
    CHECK(Near(stand->clear, BestClear(v, 0.0f, Flat)));
    CHECK(Near(stand->at.x, At(165.0f * Degree, 30.0f).x) && Near(stand->at.y, At(165.0f * Degree, 30.0f).y));
}

DOJO_TEST(TjsStimMariStandOnAFrontSemicircleStaysOffEveryVolley)
{
    // Like her room: the Bottom triggers on a front semicircle 15-24 yd out, the side spots on a back arc at 18 yd,
    // and the three pulse lines along her facing and about 130 degrees either side of it.
    Volleys v;
    v.reach = 16.5f;
    v.facings = { 0.0f, 132.0f * Degree, -130.0f * Degree };
    v.triggers.push_back(At(0.0f, 15.0f));
    for (int a = -81; a <= 81; a += 18)
        v.triggers.push_back(At(float(a) * Degree, 24.0f));
    for (int a = 120; a <= 240; a += 13)
        v.sideSpots.push_back(At(float(a) * Degree, 18.0f));
    std::optional<Stand> const stand = MariStand(v, 0.0f, Flat);
    CHECK(stand.has_value());
    if (!stand)
        return;
    CHECK(stand->clear >= 0.0f);
    CHECK(Near(stand->clear, Clearance(stand->at, HydroZones(v))));
    CHECK(Near(stand->clear, BestClear(v, 0.0f, Flat)));
    CHECK_MSG(stand->offsetDegrees > 90 || stand->offsetDegrees < -90, std::to_string(stand->offsetDegrees));
    CHECK(Near(std::hypot(stand->at.x, stand->at.y), stand->distance));
}

DOJO_TEST(TjsStimMariStandJudgesTheLandingAndKeepsTheEarlierOnATie)
{
    Volleys v;
    v.reach = 16.5f;
    v.triggers = { Point{ 5.0f, 0.0f, 0.0f } };
    v.sideSpots = { Point{ -30.0f, 0.0f, 0.0f } };  // straight behind her, at the room's edge
    // Symmetric about her facing: each +angle has a -angle twin with the same clearance, and the + comes first.
    std::optional<Stand> const tie = MariStand(v, 0.0f, Flat);
    CHECK(tie.has_value() && tie->offsetDegrees > 0 && tie->offsetDegrees < 180);
    // A landing with no ground or no line of sight (here every 30 yd one) is skipped.
    auto const noFar = [](Point flat) -> std::optional<Point>
    {
        if (std::hypot(flat.x, flat.y) > 29.0f)
            return std::nullopt;
        return flat;
    };
    std::optional<Stand> const inside = MariStand(v, 0.0f, noFar);
    CHECK(inside.has_value() && inside->distance < 29.0f);
    CHECK(inside.has_value() && Near(inside->clear, BestClear(v, 0.0f, noFar)));
    // The landing is what is judged: the core moving every spot onto the trigger leaves no clear stand.
    auto const ontoTrigger = [](Point) -> std::optional<Point> { return Point{ 5.0f, 0.0f, 0.0f }; };
    CHECK(!MariStand(v, 0.0f, ontoTrigger).has_value());
    // A landing moved off its candidate keeps the landing's own place and clearance.
    auto const shifted = [](Point flat) -> std::optional<Point> { return Point{ flat.x, flat.y + 1.0f, 7.0f }; };
    std::optional<Stand> const moved = MariStand(v, 0.0f, shifted);
    CHECK(moved.has_value() && Near(moved->at.z, 7.0f));
    CHECK(moved.has_value() && Near(moved->clear, Clearance(moved->at, HydroZones(v))));
}

DOJO_TEST(TjsStimMariStandNeedsATrigger)
{
    // No trigger seen proves no spot clear of the Bottom volley: no stand, however open the room.
    Volleys v;
    v.reach = 16.5f;
    v.sideSpots = { Point{ 0.0f, -18.0f, 0.0f } };
    v.facings = { 0.0f };
    CHECK(!MariStand(v, 0.0f, Flat).has_value());
    v.triggers = { Point{ 49.0f, 0.0f, 0.0f } };
    CHECK(MariStand(v, 0.0f, Flat).has_value());
}

DOJO_TEST(TjsStimMariStandTurnsWithHerFacing)
{
    // #716 review r1 M2: her spawn faces 1.239 rad. The candidates are offsets from her facing and the zones stand
    // where the world has them, so the room turned with her gives the same stand, turned. Read from facing 0, the
    // turned room gives another (offset 135), which is what dropping her facing from the candidates would do.
    constexpr float Facing = 1.239f;
    Volleys v;
    v.reach = 16.5f;
    v.facings = { 0.0f, 132.0f * Degree, -130.0f * Degree };
    Point const plus15 = At(15.0f * Degree, 22.0f);
    v.triggers = { Point{ plus15.x, plus15.y - 12.5f, 0.0f } };
    v.sideSpots = { At(150.0f * Degree, 18.0f) };
    std::optional<Stand> const base = MariStand(v, 0.0f, Flat);
    std::optional<Stand> const turned = MariStand(Turned(v, Facing), Facing, Flat);
    CHECK(base.has_value() && turned.has_value());
    if (!base || !turned)
        return;
    CHECK_EQ(base->offsetDegrees, 60);
    CHECK_EQ(turned->offsetDegrees, base->offsetDegrees);
    CHECK(Near(turned->distance, base->distance));
    CHECK(Near(turned->clear, base->clear));
    Point const at = Turn(base->at, Facing);
    CHECK(Near(turned->at.x, at.x) && Near(turned->at.y, at.y));
    std::optional<Stand> const unfaced = MariStand(Turned(v, Facing), 0.0f, Flat);
    CHECK(unfaced.has_value() && unfaced->offsetDegrees == 135);
}

DOJO_TEST(TjsStimMariStandReadsEachVolleysFacingAsTheWorldsAngle)
{
    // #716 review r1 M2: WiseMari turns her to HydroFacing(phase) before each pulse, an angle of the world, not one from
    // her spawn facing. A pulse line 90 degrees off her facing of 1.239 keeps its place: the stand (straight behind
    // her) clears it. Read as relative to her facing, the line would move and the stand with it (offset 60).
    constexpr float Facing = 1.239f;
    float const pulse = Facing + 90.0f * Degree;
    Volleys v;
    v.reach = 16.5f;
    v.facings = { pulse };
    v.triggers = { At(pulse + 205.0f * Degree, 15.0f) };
    std::optional<Stand> const stand = MariStand(v, Facing, Flat);
    CHECK(stand.has_value());
    if (!stand)
        return;
    CHECK_EQ(stand->offsetDegrees, 180);
    for (uint32_t tick = 0; tick < PulseTicks; ++tick)
    {
        Point const spot = At(pulse, 16.5f + PulseStep * float(tick));
        CHECK_MSG(std::hypot(stand->at.x - spot.x, stand->at.y - spot.y) >= PulseRadius + StandMargin,
                  std::to_string(tick));
    }
    Volleys relative = v;
    relative.facings = { pulse + Facing };
    std::optional<Stand> const moved = MariStand(relative, Facing, Flat);
    CHECK(moved.has_value() && moved->offsetDegrees == 60);
}

DOJO_TEST(TjsStimArrivalIsSeenOnALaterTick)
{
    // #716 review r1 M5: a near teleport is accepted at once and done when it is acknowledged. The fixture has arrived
    // once a later tick finds it within ArriveYards (2D) of where it was sent; by ArriveWaitMs, it never came.
    static_assert(ArriveYards == 1.0f && ArriveWaitMs == 5000, "a yard, five seconds");
    Point const target{ 10.0f, 20.0f, 5.0f };
    Point const there{ 10.0f, 21.0f, 9.0f };  // 1 yd off, flat: z is not read
    Point const off{ 10.0f, 21.01f, 5.0f };
    CHECK(ArrivalOf(target, target, 1000, 1000) == Arrival::Waiting);  // the tick that sent it is never the arrival
    CHECK(ArrivalOf(target, there, 1000, 1001) == Arrival::Arrived);
    CHECK(ArrivalOf(target, off, 1000, 1001) == Arrival::Waiting);
    CHECK(ArrivalOf(target, off, 1000, 5999) == Arrival::Waiting);
    CHECK(ArrivalOf(target, there, 1000, 6000) == Arrival::Arrived);
    CHECK(ArrivalOf(target, off, 1000, 6000) == Arrival::NotReached);
    CHECK(ArrivalOf(target, there, 1000, 6001) == Arrival::NotReached);  // seen there only after the wait
}

DOJO_TEST(TjsStimMariLossIsNamedByWhatHappened)
{
    // Once her pull was seen, losing it is the fixture's death or her wipe; only before it is it mari_no_pull.
    CHECK_EQ(std::string(MariLoss(true, false)), std::string("fixture_died"));
    CHECK_EQ(std::string(MariLoss(true, true)), std::string("mari_wiped"));
    CHECK_EQ(std::string(MariLoss(false, true)), std::string("mari_no_pull"));
    CHECK_EQ(std::string(MariLoss(false, false)), std::string("mari_no_pull"));
}

DOJO_TEST(TjsStimTrialMeleeLandsInsideTheCoresRange)
{
    // stim-fix B: Unit::GetMeleeRange, both standing: max(the two combat reaches + 4/3, NOMINAL_MELEE_RANGE 5). The
    // fixture lands MeleeInside short of it: GetNearPoint adds the foe's reach to what it is given. Both reaches are
    // read live (#716 review r1 M7): a player's is scale x 1.5, so a scaled fixture moves the edge.
    static_assert(MeleeInside == 1.0f && MeleeTries == 3, "a yard in, three placements");
    for (float fixture : { 1.5f, 1.65f, 3.0f })
        for (float reach : { 0.0f, 0.5f, 1.0f, 1.5f, 2.0f, 2.17f, 2.5f, 3.0f, 4.0f, 5.0f, 8.0f, 16.5f, 30.0f })
        {
            std::string const at = std::to_string(fixture) + " " + std::to_string(reach);
            float const core = std::max(fixture + reach + 4.0f / 3.0f, 5.0f);
            CHECK_MSG(Near(MeleeRange(fixture, reach), core), at);
            CHECK_MSG(MeleeNear(fixture, reach) > 0.0f, at);
            CHECK_MSG(Near(reach + MeleeNear(fixture, reach), core - MeleeInside), at);
            CHECK_MSG(reach + MeleeNear(fixture, reach) < MeleeRange(fixture, reach), at);
            // Beside's landing (the foe's reach, the fixture's own and NearYards' 4) is never inside it.
            CHECK_MSG(reach + fixture + 4.0f >= MeleeRange(fixture, reach), at);
        }
    // Above the 5 yd floor the fixture's own reach moves the landing: a fixed 1.5 would stand a scaled one short.
    // On the floor it changes nothing.
    CHECK(Near(MeleeNear(3.0f, 4.0f) - MeleeNear(1.5f, 4.0f), 1.5f));
    CHECK(Near(MeleeNear(3.0f, 0.0f), MeleeNear(1.5f, 0.0f)));
    // A placement left out of range, or never reached (#716 review r1 M5), is made again from the next angle round the
    // foe, up to three in all; the last one names which.
    CHECK(Near(MeleeAngle(1.0f, 0), 1.0f));
    CHECK(!Near(MeleeAngle(1.0f, 1), MeleeAngle(1.0f, 0)) && !Near(MeleeAngle(1.0f, 2), MeleeAngle(1.0f, 1)));
    CHECK(!Near(MeleeAngle(1.0f, 2), MeleeAngle(1.0f, 0)));
    for (uint32_t placements : { 0u, 1u, 2u })
        CHECK(MeleeFailure(placements, true).empty() && MeleeFailure(placements, false).empty());
    CHECK_EQ(std::string(MeleeFailure(3, true)), std::string("strife_out_of_reach"));
    CHECK_EQ(std::string(MeleeFailure(4, true)), std::string("strife_out_of_reach"));
    CHECK_EQ(std::string(MeleeFailure(3, false)), std::string("melee_not_reached"));
    CHECK_EQ(std::string(MeleeFailure(4, false)), std::string("melee_not_reached"));
}

DOJO_TEST(TjsStimLiuPhase3LeadsEachRunItsOwnWay)
{
    // stim-fix C: S3's Sha goes on through her beaten blow toward the Sha, as s7 b does; only Liu's own quick kill,
    // whose moment is Yu'lon's summon, ends at the kill.
    CHECK_EQ(std::string(AfterLiuPhase3(Kind::QuickKill, Boss::Liu)), std::string("kill"));
    CHECK_EQ(std::string(AfterLiuPhase3(Kind::QuickKill, Boss::Sha)), std::string("liu_beaten"));
    for (Boss boss : { Boss::Mari, Boss::Lorewalker, Boss::Liu, Boss::Sha })
        CHECK_EQ(std::string(AfterLiuPhase3(Kind::Wipe, boss)), std::string("wipe"));
    for (Kind kind : { Kind::S7, Kind::Figments, Kind::RestartPrep })
        CHECK_EQ(std::string(AfterLiuPhase3(kind, Boss::Mari)), std::string("liu_beaten"));
}
