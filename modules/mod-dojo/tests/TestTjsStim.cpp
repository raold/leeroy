// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Temple of the Jade Serpent stimuli's pure parts (DojoTjsStim.h): what `dojo tjs start` accepts, each stimulus's
// clocks and the failure codes that make it no data.

#include "DojoTjsStim.h"
#include "TestHarness.h"

#include <limits>
#include <optional>
#include <string>

using namespace Dojo::TjsStim;
using Dojo::Tjs::Boss;
using Dojo::Tjs::LorewalkerCase;

namespace
{
std::string TjsRefusal(std::string const& args) { return ParseStart(args).refusal; }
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
    CHECK_EQ(std::string(WipeFailure(false, false)), std::string("phase3_not_reached"));
    CHECK_EQ(std::string(WipeFailure(true, false)), std::string("no_wipe"));
    CHECK(WipeFailure(true, true).empty());
}

DOJO_TEST(TjsStimS3NamesEachBossSMomentNeverSeen)
{
    CHECK_EQ(std::string(MomentFailure(Boss::Mari)), std::string("burst_not_seen"));
    CHECK_EQ(std::string(MomentFailure(Boss::Lorewalker)), std::string("zao_not_corrupted"));
    CHECK_EQ(std::string(MomentFailure(Boss::Liu)), std::string("yulon_not_summoned"));
    CHECK_EQ(std::string(MomentFailure(Boss::Sha)), std::string("bounds_not_seen"));
    static_assert(QuickKillLimitMs == 5000, "G9's registered 5 s");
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

DOJO_TEST(TjsStimS6UsesTheRegisteredPoints)
{
    static_assert(EntranceTrigger == 7854 && ExitTrigger == 7687, "retail's entrance on niche 7, its exit inside");
    CHECK(Yards(EntranceArrival, Point{ 953.37f, -2487.5f, 180.43f }) < 0.001f);
    CHECK(Yards(NicheLand, Point{ 5803.97f, 591.09f, 660.88f }) < 0.001f);
    static_assert(BotsWatchMs == ElevatorWatchMs && BotsWatchMs > 30000, "an arrival past G11's 30 s reads long");
    CHECK(StayedPut(Point{ 1.0f, 1.0f, 1.0f }, Point{ 1.5f, 1.5f, 1.0f }));
    CHECK(StayedPut(Point{ 1.0f, 1.0f, 1.0f }, Point{ 2.0f, 1.0f, 1.0f }));  // 1 yd is within 1 yd
    CHECK(!StayedPut(Point{ 1.0f, 1.0f, 1.0f }, Point{ 2.5f, 1.0f, 1.0f }));
    CHECK_EQ(std::string(EntranceFailure(false, 4, true)), std::string("trigger_missing"));
    CHECK_EQ(std::string(EntranceFailure(true, 0, true)), std::string("no_party"));
    CHECK_EQ(std::string(EntranceFailure(true, 4, false)), std::string("fixture_not_teleported"));
    CHECK(EntranceFailure(true, 4, true).empty());
}
