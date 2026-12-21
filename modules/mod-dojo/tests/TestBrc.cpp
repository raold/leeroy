// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Blackrock Caverns observer's pure parts: its lines (the shared fixture tests/fixtures/brc_lines.jsonl, which
// dojo/tests/test_brc_lines_golden.py reads back through the judge), the C5 flicker window and the pull tracker.

#include "DojoBrc.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <fstream>
#include <limits>
#include <string>
#include <vector>

using namespace Dojo::Brc;

namespace
{
std::vector<nlohmann::json> LoadCases()
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/brc_lines.jsonl", std::ios::binary);
    std::vector<nlohmann::json> cases;
    std::string line;
    while (std::getline(in, line))
        if (!line.empty())
            cases.push_back(nlohmann::json::parse(line));
    return cases;
}

Boss BossOf(nlohmann::json const& value)
{
    std::optional<Boss> boss = BossFromName(value.get<std::string>());
    CHECK(boss.has_value());
    return boss.value_or(Boss::Romogg);
}

std::string Format(nlohmann::json const& c)
{
    std::string const kind = c.at("kind").get<std::string>();
    nlohmann::json const& f = c.at("fields");
    if (kind == "fight")
        return FormatFight({ BossOf(f.at("boss")), f.at("pull").get<uint32_t>(), f.at("result") == "kill",
                             f.at("ms").get<uint64_t>(), f.at("tank_loss_pct_s").get<double>() });
    if (kind == "mech")
    {
        Mech mech;
        for (std::size_t i = 0; i < MechNames.size(); ++i)
            mech.values[i] = f.at(MechNames[i]).get<uint32_t>();
        return FormatMech(f.at("instance").get<uint32_t>(), mech);
    }
    if (kind == "pool")
        return FormatPool({ f.at("instance").get<uint32_t>(), f.at("pool").get<uint32_t>(), f.at("spawned").get<uint32_t>(), f.at("limit").get<uint32_t>(),
                            f.at("entries").get<std::vector<uint32_t>>() });
    if (kind == "flat")
        return FormatFlat(f.at("spell").get<uint32_t>(), f.at("amount").get<int32_t>());
    if (kind == "wipe" || kind == "restart")
        return FormatWipeStim(kind == "restart", f.at("obsidius_attackable") == 1, f.at("engaged") == 1);
    if (kind == "quickkill")
        return FormatQuickKillStim(BossOf(f.at("boss")), f.at("auras_left").get<uint32_t>());
    if (kind == "puppy")
        return FormatPuppyStim(f.at("beauty_out") == 1, f.at("pulls").get<uint32_t>());
    if (kind == "xp")
        return FormatXpStim(f.at("level").get<uint32_t>(), f.at("gained").get<uint32_t>(), f.at("needed").get<uint32_t>());
    return "unknown kind " + kind;
}
}  // namespace

DOJO_TEST(BrcLinesMatchTheSharedFixture)
{
    std::vector<nlohmann::json> const cases = LoadCases();
    CHECK_EQ(cases.size(), std::size_t(14));
    for (nlohmann::json const& c : cases)
        CHECK_EQ(Format(c), c.at("line").get<std::string>());
}

DOJO_TEST(BrcBossNamesRoundTrip)
{
    for (Boss boss : { Boss::Romogg, Boss::Corla, Boss::Karsh, Boss::Beauty, Boss::Obsidius })
        CHECK(BossFromName(BossName(boss)) == boss);
    CHECK(!BossFromName("Corla").has_value());
    CHECK(!BossFromName("").has_value());
}

DOJO_TEST(BrcFightRatesRoundToHundredths)
{
    CHECK_EQ(FormatFight({ Boss::Romogg, 1, true, 5, 0.004 }), std::string("dojo_brc_fight boss=romogg pull=1 result=kill ms=5 tank_loss_pct_s=0.00"));
    CHECK_EQ(FormatFight({ Boss::Romogg, 1, true, 5, 0.005 }), std::string("dojo_brc_fight boss=romogg pull=1 result=kill ms=5 tank_loss_pct_s=0.01"));
    CHECK_EQ(FormatFight({ Boss::Romogg, 1, false, 5, 1234.5 }), std::string("dojo_brc_fight boss=romogg pull=1 result=wipe ms=5 tank_loss_pct_s=1234.50"));
    // A rate that cannot be one is written so the judge reads no data, never as a small loss.
    for (double bad : { -3.0, std::numeric_limits<double>::quiet_NaN(), std::numeric_limits<double>::infinity(), 1e300 })
        CHECK_EQ(FormatFight({ Boss::Romogg, 1, true, 5, bad }),
                 std::string("dojo_brc_fight boss=romogg pull=1 result=kill ms=5 tank_loss_pct_s=invalid"));
}

DOJO_TEST(BrcFlickerCountsGoStuckChangesInAnyTenSeconds)
{
    Flicker flicker;
    CHECK_EQ(flicker.Max(), 0u);
    for (uint64_t at : { 1000, 4000, 7000, 10999 })
        flicker.Note(7, 0, Plan::Go, Plan::Stuck, at);
    CHECK_EQ(flicker.Max(), 4u);

    Flicker edge;
    for (uint64_t at : { 1000, 4000, 7000, 11000 })
        edge.Note(7, 0, Plan::Stuck, Plan::Go, at);
    CHECK_EQ(edge.Max(), 3u);  // a change exactly 10 s earlier is outside the window
}

DOJO_TEST(BrcFlickerKeepsEachBotsPlansApart)
{
    Flicker flicker;
    for (uint64_t at : { 1000, 2000 })
    {
        flicker.Note(7, 0, Plan::Go, Plan::Stuck, at);
        flicker.Note(8, 0, Plan::Go, Plan::Stuck, at);
        flicker.Note(7, 1, Plan::Go, Plan::Stuck, at);
    }
    CHECK_EQ(flicker.Max(), 2u);
}

DOJO_TEST(BrcFlickerCountsOnlyChangesBetweenGoAndStuck)
{
    Flicker flicker;
    flicker.Note(7, 0, Plan::Stay, Plan::Go, 1000);
    flicker.Note(7, 0, Plan::Go, Plan::Stay, 2000);
    flicker.Note(7, 0, Plan::Stuck, Plan::Stay, 3000);
    flicker.Note(7, 0, Plan::Stay, Plan::Stuck, 4000);
    flicker.Note(7, 0, Plan::Go, Plan::Go, 5000);
    CHECK_EQ(flicker.Max(), 0u);
    flicker.Note(7, 0, Plan::Stuck, Plan::Go, 6000);
    CHECK_EQ(flicker.Max(), 1u);
}

DOJO_TEST(BrcFlickerKeepsItsMaximumUntilCleared)
{
    Flicker flicker;
    for (uint64_t at : { 1000, 2000, 3000 })
        flicker.Note(7, 0, Plan::Go, Plan::Stuck, at);
    flicker.Note(7, 0, Plan::Go, Plan::Stuck, 60000);
    CHECK_EQ(flicker.Max(), 3u);
    flicker.Clear();
    CHECK_EQ(flicker.Max(), 0u);
    flicker.Note(7, 0, Plan::Go, Plan::Stuck, 61000);
    CHECK_EQ(flicker.Max(), 1u);  // the window starts over too
}

DOJO_TEST(BrcPullsRateTheTanksLossOverThePull)
{
    Pulls pulls;
    CHECK(pulls.Engage(Boss::Corla, 1000));
    pulls.TankLoss(Boss::Corla, 5000, 100000);
    pulls.TankLoss(Boss::Corla, 5000, 100000);
    pulls.TankLoss(Boss::Karsh, 50000, 100000);  // no open pull: ignored
    pulls.TankLoss(Boss::Corla, 9999, 0);        // no max health: ignored
    std::optional<FightLine> line = pulls.End(Boss::Corla, false, 5000);
    CHECK(line.has_value());
    if (!line)
        return;
    CHECK_EQ(FormatFight(*line), std::string("dojo_brc_fight boss=corla pull=1 result=wipe ms=4000 tank_loss_pct_s=2.50"));

    // The next pull of the same boss is pull 2 and starts from no loss.
    CHECK(pulls.Engage(Boss::Corla, 10000));
    CHECK(!pulls.Engage(Boss::Corla, 11000));  // already open
    line = pulls.End(Boss::Corla, true, 30000);
    CHECK(line.has_value());
    if (line)
        CHECK_EQ(FormatFight(*line), std::string("dojo_brc_fight boss=corla pull=2 result=kill ms=20000 tank_loss_pct_s=0.00"));
    CHECK(!pulls.End(Boss::Corla, true, 31000).has_value());  // nothing open

    // A pull that ends in the millisecond it began rates its loss over one millisecond, never a division by zero.
    CHECK(pulls.Engage(Boss::Romogg, 500));
    pulls.TankLoss(Boss::Romogg, 1, 100000);
    line = pulls.End(Boss::Romogg, true, 500);
    CHECK(line.has_value());
    if (line)
        CHECK_EQ(FormatFight(*line), std::string("dojo_brc_fight boss=romogg pull=1 result=kill ms=0 tank_loss_pct_s=1.00"));

    pulls.Clear();
    CHECK(pulls.Engage(Boss::Corla, 40000));
    line = pulls.End(Boss::Corla, true, 41000);
    CHECK(line.has_value() && line->pull == 1u);
}

DOJO_TEST(BrcMechRaisesAndCounts)
{
    Mech mech;
    mech.Add(MechId::SkullCasts);
    mech.Add(MechId::SkullCasts, 2);
    mech.Raise(MechId::KarshStacksMax, 9);
    mech.Raise(MechId::KarshStacksMax, 4);
    mech.Flag(MechId::ChainUp, true);
    CHECK_EQ(mech.values[std::size_t(MechId::SkullCasts)], 3u);
    CHECK_EQ(mech.values[std::size_t(MechId::KarshStacksMax)], 9u);
    CHECK_EQ(mech.values[std::size_t(MechId::ChainUp)], 1u);
    mech.Flag(MechId::ChainUp, false);
    CHECK_EQ(mech.values[std::size_t(MechId::ChainUp)], 0u);
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::TankReleased)]), std::string("tank_released"));
}

namespace
{
using States = std::array<uint8_t, BossCount>;
using Events = std::vector<std::pair<Boss, BossEvent>>;
constexpr uint8_t NotStarted = 0, InProgress = 1, Fail = 2, Done = 3, Special = 4, ToBeDecided = 5;

Events One(Boss boss, BossEvent event) { return Events{ std::make_pair(boss, event) }; }
}  // namespace

DOJO_TEST(BrcBossWatchStartsFromItsFirstReading)
{
    BossWatch watch;
    CHECK(watch.Observe(States{ Done, InProgress, NotStarted, NotStarted, NotStarted }).empty());
    // A pull already under way when the watch began is not one it saw start: its end is no event either.
    CHECK(watch.Observe(States{ Done, Done, NotStarted, NotStarted, NotStarted }).empty());
}

DOJO_TEST(BrcBossWatchNeverStartsAPullMidFight)
{
    BossWatch watch;
    watch.Observe(States{ InProgress, NotStarted, NotStarted, NotStarted, NotStarted });
    CHECK(watch.Observe(States{ InProgress, NotStarted, NotStarted, NotStarted, NotStarted }).empty());
    CHECK(watch.Observe(States{ Done, NotStarted, NotStarted, NotStarted, NotStarted }).empty());
}

DOJO_TEST(BrcBossWatchIgnoresAPullUnderWayAtItsFirstReadingUntilItEnds)
{
    BossWatch watch;
    watch.Observe(States{ InProgress, Special, ToBeDecided, NotStarted, NotStarted });
    // However a pull already under way moves between its states, and however it ends, it is no event.
    CHECK(watch.Observe(States{ InProgress, InProgress, Special, NotStarted, NotStarted }).empty());
    CHECK(watch.Observe(States{ Done, Fail, InProgress, NotStarted, NotStarted }).empty());
    // Once it has ended, a later pull counts.
    Events got = watch.Observe(States{ Done, InProgress, NotStarted, NotStarted, NotStarted });
    CHECK(got == One(Boss::Corla, BossEvent::Engage));
    got = watch.Observe(States{ Done, Done, InProgress, NotStarted, NotStarted });
    Events want = One(Boss::Corla, BossEvent::Kill);
    want.emplace_back(Boss::Karsh, BossEvent::Engage);
    CHECK(got == want);
    got = watch.Observe(States{ Done, Done, NotStarted, NotStarted, NotStarted });
    CHECK(got == One(Boss::Karsh, BossEvent::Wipe));
}

DOJO_TEST(BrcBossWatchTurnsStatesIntoPulls)
{
    BossWatch watch;
    watch.Observe(States{ NotStarted, NotStarted, NotStarted, NotStarted, NotStarted });
    Events got = watch.Observe(States{ InProgress, NotStarted, NotStarted, NotStarted, NotStarted });
    CHECK(got == One(Boss::Romogg, BossEvent::Engage));
    CHECK(watch.Observe(States{ InProgress, NotStarted, NotStarted, NotStarted, NotStarted }).empty());
    got = watch.Observe(States{ Done, NotStarted, NotStarted, NotStarted, NotStarted });
    CHECK(got == One(Boss::Romogg, BossEvent::Kill));

    // A lost pull, however the script reports it, is one wipe.
    got = watch.Observe(States{ Done, InProgress, NotStarted, NotStarted, NotStarted });
    CHECK(got == One(Boss::Corla, BossEvent::Engage));
    got = watch.Observe(States{ Done, Fail, NotStarted, NotStarted, NotStarted });
    CHECK(got == One(Boss::Corla, BossEvent::Wipe));
    CHECK(watch.Observe(States{ Done, NotStarted, NotStarted, NotStarted, NotStarted }).empty());

    // A script's own phase state keeps the pull open.
    watch.Observe(States{ Done, NotStarted, InProgress, NotStarted, NotStarted });
    CHECK(watch.Observe(States{ Done, NotStarted, Special, NotStarted, NotStarted }).empty());
    got = watch.Observe(States{ Done, NotStarted, Done, NotStarted, NotStarted });
    CHECK(got == One(Boss::Karsh, BossEvent::Kill));
}

DOJO_TEST(BrcBossWatchNeverInventsAPull)
{
    BossWatch watch;
    watch.Observe(States{ NotStarted, NotStarted, NotStarted, NotStarted, NotStarted });
    CHECK(watch.Observe(States{ NotStarted, NotStarted, NotStarted, Done, NotStarted }).empty());
}

DOJO_TEST(BrcBossWatchReportsBossesInOrder)
{
    BossWatch watch;
    watch.Observe(States{ NotStarted, NotStarted, NotStarted, NotStarted, NotStarted });
    watch.Observe(States{ NotStarted, NotStarted, NotStarted, InProgress, NotStarted });
    Events const got = watch.Observe(States{ InProgress, NotStarted, NotStarted, Done, InProgress });
    Events want = One(Boss::Romogg, BossEvent::Engage);
    want.emplace_back(Boss::Beauty, BossEvent::Kill);
    want.emplace_back(Boss::Obsidius, BossEvent::Engage);
    CHECK(got == want);
    watch.Clear();
    CHECK(watch.Observe(States{ Done, NotStarted, NotStarted, Done, InProgress }).empty());  // a fresh start
}
