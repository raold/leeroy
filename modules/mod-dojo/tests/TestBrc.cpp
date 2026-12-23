// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Blackrock Caverns observer's pure parts: its lines (the shared fixture tests/fixtures/brc_lines.jsonl, which
// dojo/tests/test_brc_lines_golden.py reads back through the judge), the C5 flicker window and the pull tracker.

#include "DojoBrc.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <fstream>
#include <limits>
#include <map>
#include <sstream>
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

namespace
{
constexpr uint64_t P1 = 1001, P2 = 1002, Bot = 1003;
constexpr uint64_t Z1 = 2001, Z2 = 2002, K = 2003, RomoggGuid = 2004, CorlaGuid = 2005, C1 = 2101, C2 = 2102;
constexpr uint32_t Instance = 77;

States Quiet() { return States{ NotStarted, NotStarted, NotStarted, NotStarted, NotStarted }; }

States With(Boss boss, uint8_t state)
{
    States states = Quiet();
    states[std::size_t(boss)] = state;
    return states;
}

Who Player(uint64_t guid) { return Who{ guid, 0 }; }
Who Creature(uint64_t guid, uint32_t entry) { return Who{ guid, entry }; }

std::map<std::string, std::string> Fields(std::string const& line)
{
    std::map<std::string, std::string> out;
    std::istringstream in(line);
    std::string word;
    while (in >> word)
        if (std::size_t const eq = word.find('='); eq != std::string::npos)
            out[word.substr(0, eq)] = word.substr(eq + 1);
    return out;
}

// The mech line the run closes with, as fields; it must be the last line and the only mech line.
std::map<std::string, std::string> Closed(Run& run, uint64_t nowMs = 3600000)
{
    std::vector<std::string> const lines = run.Close(nowMs);
    CHECK(!lines.empty());
    if (lines.empty())
        return {};
    CHECK(lines.back().rfind("dojo_brc_mech ", 0) == 0);
    return Fields(lines.back());
}

// A pull of one boss: engaged at startMs, then ended (Done for a kill, Fail for a wipe) at endMs.
std::vector<std::string> Pull(Run& run, Boss boss, uint64_t startMs, uint64_t endMs, uint8_t end, uint32_t razArea = 0)
{
    run.Tick(With(boss, InProgress), razArea, false, startMs);
    return run.Tick(With(boss, end), razArea, false, endMs);
}
}  // namespace

DOJO_TEST(BrcOthersRemainOnlyWhileAnotherPlayerIsInTheWorld)
{
    CHECK(!OthersRemain({ { P1, true } }, P1));                                  // the last one
    CHECK(!OthersRemain({ { P1, false }, { P2, false }, { Bot, true } }, Bot));  // the rest left, not yet acknowledged
    CHECK(OthersRemain({ { P1, true }, { P2, false } }, P2));
    CHECK(OthersRemain({ { P1, false }, { P2, true } }, P1));  // the leaver, listed or not, is never one of them
    CHECK(!OthersRemain({ { P1, false } }, P1));
    CHECK(!OthersRemain({}, P1));
}

DOJO_TEST(BrcRunWritesAFightLinePerPullAndTheMechLineAtClose)
{
    Run run(Instance);
    CHECK_EQ(run.Instance(), Instance);
    CHECK(run.Tick(Quiet(), 0, false, 0).empty());
    CHECK(run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000).empty());
    run.TankDamage(50, 1000, 1000);   // 5% of the tank's health
    run.TankDamage(100, 2000, 2000);  // 5% more
    std::vector<std::string> const lines = run.Tick(With(Boss::Romogg, Done), 0, false, 11000);
    CHECK_EQ(lines.size(), std::size_t(2));
    CHECK(lines.size() == 2 && lines[1].rfind("dojo_brc_romogg instance=77 pull=1 result=kill ms=10000 ", 0) == 0);
    std::map<std::string, std::string> const fight = Fields(lines.empty() ? std::string() : lines[0]);
    CHECK(!lines.empty() && lines[0].rfind("dojo_brc_fight ", 0) == 0);
    CHECK_EQ(fight.at("boss"), std::string("romogg"));
    CHECK_EQ(fight.at("pull"), std::string("1"));
    CHECK_EQ(fight.at("result"), std::string("kill"));
    CHECK_EQ(fight.at("ms"), std::string("10000"));
    CHECK_EQ(fight.at("tank_loss_pct_s"), std::string("1.00"));
    std::vector<std::string> const closing = run.Close(12000);
    CHECK_EQ(closing.size(), std::size_t(1));
    CHECK(!closing.empty() && closing[0].rfind("dojo_brc_mech instance=77 ", 0) == 0);
}

DOJO_TEST(BrcRunCountsTankLossOnlyInsideAPull)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.TankDamage(500, 1000, 1000);  // before the pull: not this fight's
    run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
    run.TankDamage(100, 1000, 1000);
    std::vector<std::string> lines = run.Tick(With(Boss::Corla, Fail), 0, false, 11000);
    CHECK(!lines.empty() && Fields(lines[0]).at("tank_loss_pct_s") == "1.00");
    CHECK(!lines.empty() && Fields(lines[0]).at("result") == "wipe");
    run.TankDamage(500, 1000, 1000);  // between pulls
    lines = Pull(run, Boss::Corla, 20000, 30000, Done);
    CHECK(!lines.empty() && Fields(lines[0]).at("tank_loss_pct_s") == "0.00");
    CHECK(!lines.empty() && Fields(lines[0]).at("pull") == "2");
}

DOJO_TEST(BrcRunCountsATanksLossOnlyUpToItsHealth)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    run.TankDamage(800, 300, 1000);  // the killing blow: its overkill is no loss
    std::vector<std::string> const lines = run.Tick(With(Boss::Karsh, Fail), 0, false, 11000);
    CHECK(!lines.empty() && Fields(lines[0]).at("tank_loss_pct_s") == "3.00");
}

DOJO_TEST(BrcRunLosesAPullStillOpenWhenThePartyLeaves)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 5000);
    std::vector<std::string> const lines = run.Close(8000);
    // Round 2: the open pull's own later-boss line comes with its fight line.
    CHECK_EQ(lines.size(), std::size_t(3));
    std::map<std::string, std::string> const fight = Fields(lines.empty() ? std::string() : lines[0]);
    CHECK_EQ(fight.at("boss"), std::string("karsh"));
    CHECK_EQ(fight.at("result"), std::string("wipe"));
    CHECK_EQ(fight.at("ms"), std::string("3000"));
    CHECK(lines.size() == 3 && lines[1].rfind("dojo_brc_karsh ", 0) == 0);
    CHECK(lines.size() == 3 && lines[2].rfind("dojo_brc_mech ", 0) == 0);
}

DOJO_TEST(BrcRunClosesOnce)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    CHECK_EQ(run.Close(1000).size(), std::size_t(1));
    CHECK(run.Close(2000).empty());
}

DOJO_TEST(BrcRunReadsTheBossesOnceMoreAsThePartyLeaves)
{
    {
        Run run(Instance);  // Corla died in the second before the last player left: a kill, not a lost pull
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.Interrupted(Id::Corla, Id::DarkCommand);
        std::vector<std::string> const lines = run.Close(With(Boss::Corla, Done), 0, 30500);
        CHECK_EQ(lines.size(), std::size_t(2));
        CHECK(!lines.empty() && Fields(lines[0]).at("result") == "kill");
        CHECK(!lines.empty() && Fields(lines.back()).at("dark_command_interrupts") == "1");
        CHECK(run.Close(With(Boss::Corla, Done), 0, 31000).empty());
    }
    {
        Run run(Instance);  // still fighting as the party left: lost, as before
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        std::vector<std::string> const lines = run.Close(With(Boss::Corla, InProgress), 0, 30500);
        CHECK(!lines.empty() && Fields(lines[0]).at("result") == "wipe");
    }
}

DOJO_TEST(BrcRunTakesTheChainFlagsFromRomoggsKillPull)
{
    {
        Run run(Instance);
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
        run.ChainUp(C1, 2000);  // a chain in a lost pull
        run.Tick(With(Boss::Romogg, Fail), 0, false, 40000);
        run.Tick(With(Boss::Romogg, InProgress), 0, false, 50000);
        run.ChainUp(C2, 51000);
        run.ChainUp(C2, 52000);
        run.Died(Creature(C2, Id::Chain), 80000);
        run.Died(Creature(RomoggGuid, Id::Romogg), 90000);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("chain_up"), std::string("1"));
        CHECK_EQ(mech.at("chain_first"), std::string("1"));
    }
    {
        Run run(Instance);  // a chain still up when he dies
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
        run.ChainUp(C1, 2000);
        run.ChainUp(C2, 2000);
        run.Died(Creature(C1, Id::Chain), 40000);
        run.Died(Creature(RomoggGuid, Id::Romogg), 50000);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("chain_up"), std::string("1"));
        CHECK_EQ(mech.at("chain_first"), std::string("0"));
    }
    {
        Run run(Instance);  // the only chain came in the lost pull
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
        run.ChainUp(C1, 2000);
        run.Tick(With(Boss::Romogg, Fail), 0, false, 40000);
        run.Tick(With(Boss::Romogg, InProgress), 0, false, 50000);
        run.Died(Creature(RomoggGuid, Id::Romogg), 90000);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("chain_up"), std::string("0"));
        CHECK_EQ(mech.at("chain_first"), std::string("0"));
    }
    {
        Run run(Instance);  // a chain killed before any sighting was up; a sighting after its death never revives it
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
        run.Died(Creature(C1, Id::Chain), 31000);
        run.ChainUp(C1, 32000);
        run.Died(Creature(RomoggGuid, Id::Romogg), 60000);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("chain_up"), std::string("1"));
        CHECK_EQ(mech.at("chain_first"), std::string("1"));
    }
}

DOJO_TEST(BrcRunCountsSkullcrackerCastsAndHits)
{
    Run run(Instance);
    run.Cast(Id::Romogg, Id::Skullcracker);
    run.Cast(Id::Romogg, Id::Skullcracker);
    run.Cast(Id::Corla, Id::Skullcracker);  // nobody else's
    run.Cast(Id::Romogg, Id::DarkCommand);
    CHECK(!run.SkullHit(P1, Role::Dps, 3.0, true, 1, 1, 1, 1000).empty());
    std::map<std::string, std::string> const mech = Closed(run);
    CHECK_EQ(mech.at("skull_casts"), std::string("2"));
    CHECK_EQ(mech.at("skull_hits"), std::string("1"));
}

DOJO_TEST(BrcRunCountsEachEvolvedZealotOnce)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
    run.Evolved(Z1, CorlaGuid, CorlaGuid);
    run.Evolved(Z1, CorlaGuid, CorlaGuid);
    run.Evolved(Z2, CorlaGuid, CorlaGuid);
    CHECK_EQ(Closed(run).at("zealots_evolved"), std::string("2"));
}

// PM ruling 2026-12-23: the bar means no zealot of Corla's evolved, so the scan counts only her own summons, during her
// encounter. Map 645 keeps evolved zealots (39987) on patrol of its own; the old scan counted any within its reach.
DOJO_TEST(BrcRunNeverCountsAPrespawnedEvolvedZealotNearCorla)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
    run.Evolved(Z1, 0, CorlaGuid);       // a patroller within 100 yd: nobody summoned it
    run.Evolved(Z2, RomoggGuid, CorlaGuid);  // somebody else's
    CHECK_EQ(Closed(run).at("zealots_evolved"), std::string("0"));
}

DOJO_TEST(BrcRunCountsACorlaSummonThatEvolvesInHerEncounterOnly)
{
    {
        Run run(Instance);
        run.Tick(Quiet(), 0, false, 0);
        run.Evolved(Z1, CorlaGuid, CorlaGuid);  // before her encounter
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.Evolved(Z2, CorlaGuid, CorlaGuid);  // her summon, evolved in her encounter
        run.Tick(With(Boss::Corla, Done), 0, false, 60000);
        run.Evolved(C1, CorlaGuid, CorlaGuid);  // after it
        CHECK_EQ(Closed(run).at("zealots_evolved"), std::string("1"));
    }
    {
        Run run(Instance);  // no Corla to compare with: nothing counts
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.Evolved(Z1, 0, 0);
        CHECK_EQ(Closed(run).at("zealots_evolved"), std::string("0"));
    }
}

DOJO_TEST(BrcRunCountsAZealotEvolvedAtItsStackCap)
{
    {
        Run run(Instance);  // fed to 100 of 100: it evolves, whatever Corla's evade does to it after
        for (uint32_t stacks = 1; stacks <= 100; ++stacks)
            run.AuraApplied(Creature(Z1, Id::Zealot), Id::Evolution, stacks, {}, 400 * stacks, 100);
        run.AuraApplied(Creature(Z2, Id::Zealot), Id::Evolution, 99, {}, 50000, 100);
        run.AuraApplied(Creature(K, Id::Karsh), Id::Evolution, 100, {}, 50000, 100);    // a zealot's only
        run.AuraApplied(Player(P1), Id::Evolution, 100, {}, 50000, 100);                 // a player is controlled instead
        run.AuraApplied(Creature(C1, Id::Zealot), Id::Evolution, 100, {}, 50000, 0);     // no cap known
        run.AuraApplied(Creature(C2, Id::Zealot), Id::SuperheatedArmour, 100, {}, 50000, 100);
        CHECK_EQ(Closed(run).at("zealots_evolved"), std::string("1"));
    }
    {
        Run run(Instance);  // the scan seeing it as 39987 afterwards is the same zealot
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.AuraApplied(Creature(Z1, Id::Zealot), Id::Evolution, 100, {}, 40000, 100);
        run.Evolved(Z1, CorlaGuid, CorlaGuid);
        CHECK_EQ(Closed(run).at("zealots_evolved"), std::string("1"));
    }
}

DOJO_TEST(BrcRunCountsEachMindControl)
{
    Run run(Instance);
    run.AuraApplied(Player(P1), Id::TwilightEvolution, 1, {}, 1000);
    run.AuraApplied(Player(P1), Id::TwilightEvolution, 1, {}, 2000);  // the same control, refreshed
    run.AuraApplied(Creature(Z1, Id::Zealot), Id::TwilightEvolution, 1, {}, 2000);
    run.AuraRemoved(Player(P1), Id::TwilightEvolution, 1, false, 3000);
    run.AuraApplied(Player(P1), Id::TwilightEvolution, 1, {}, 4000);
    run.AuraApplied(Player(P2), Id::TwilightEvolution, 1, {}, 4000);
    CHECK_EQ(Closed(run).at("mind_controlled"), std::string("3"));
}

namespace
{
void KarshStacks(Run& run, uint32_t from, uint32_t to, uint64_t atMs)
{
    for (uint32_t stacks = from; stacks <= to; ++stacks)
        run.AuraApplied(Creature(K, Id::Karsh), Id::SuperheatedArmour, stacks, {}, atMs + 1000 * stacks);
}
}  // namespace

DOJO_TEST(BrcRunTakesKarshsArmourFromHisKillPull)
{
    {
        Run run(Instance);  // broken and five stacks in a wipe, none in the kill
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
        KarshStacks(run, 1, 5, 2000);
        run.Tick(With(Boss::Karsh, Fail), 0, false, 30000);
        Pull(run, Boss::Karsh, 40000, 90000, Done);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("karsh_armour"), std::string("0"));
        CHECK_EQ(mech.at("karsh_stacks_max"), std::string("0"));
    }
    {
        Run run(Instance);  // the kill's own: broken twice, three stacks at most, after a wipe with five
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
        KarshStacks(run, 1, 5, 2000);
        run.Tick(With(Boss::Karsh, Fail), 0, false, 30000);
        run.Tick(With(Boss::Karsh, InProgress), 0, false, 40000);
        KarshStacks(run, 1, 3, 41000);
        KarshStacks(run, 1, 2, 50000);  // broken again after it fell off
        run.AuraApplied(Player(P1), Id::SuperheatedArmour, 9, {}, 60000);
        run.AuraApplied(Creature(Z1, Id::Zealot), Id::SuperheatedArmour, 9, {}, 60000);
        run.Tick(With(Boss::Karsh, Done), 0, false, 90000);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("karsh_armour"), std::string("2"));
        CHECK_EQ(mech.at("karsh_stacks_max"), std::string("3"));
    }
    {
        Run run(Instance);  // a pull the party leaves is no kill
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
        KarshStacks(run, 1, 5, 2000);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("karsh_armour"), std::string("0"));
        CHECK_EQ(mech.at("karsh_stacks_max"), std::string("0"));
    }
}

DOJO_TEST(BrcRunTakesObsidiussTransformationsFromHisKillPull)
{
    {
        Run run(Instance);  // both in a wipe, only the first in the kill
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Obsidius, InProgress), 0, false, 1000);
        run.Cast(Id::Obsidius, Id::Transformation);
        run.Cast(Id::Obsidius, Id::Transformation);
        run.Tick(With(Boss::Obsidius, Fail), 0, false, 60000);
        run.Tick(With(Boss::Obsidius, InProgress), 0, false, 70000);
        run.Cast(Id::Obsidius, Id::Transformation);  // the next pull starts again at 69%
        run.Tick(With(Boss::Obsidius, Done), 0, false, 120000);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("obsidius_69"), std::string("1"));
        CHECK_EQ(mech.at("obsidius_34"), std::string("0"));
    }
    {
        Run run(Instance);  // none in a wipe, both in the kill
        run.Tick(Quiet(), 0, false, 0);
        Pull(run, Boss::Obsidius, 1000, 30000, Fail);
        run.Tick(With(Boss::Obsidius, InProgress), 0, false, 40000);
        run.Cast(Id::Obsidius, Id::Transformation);
        run.Cast(Id::Obsidius, Id::Transformation);
        run.Cast(Id::Obsidius, Id::Transformation);  // a third is no threshold of his
        run.Cast(Id::Karsh, Id::Transformation);
        run.Tick(With(Boss::Obsidius, Done), 0, false, 90000);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("obsidius_69"), std::string("1"));
        CHECK_EQ(mech.at("obsidius_34"), std::string("1"));
    }
    {
        Run run(Instance);  // both in a pull the party leaves
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Obsidius, InProgress), 0, false, 1000);
        run.Cast(Id::Obsidius, Id::Transformation);
        run.Cast(Id::Obsidius, Id::Transformation);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("obsidius_69"), std::string("0"));
        CHECK_EQ(mech.at("obsidius_34"), std::string("0"));
    }
}

DOJO_TEST(BrcRunTakesDarkCommandKicksFromCorlasKillPull)
{
    {
        Run run(Instance);  // a kick in a wipe, none in the kill
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.Interrupted(Id::Corla, Id::DarkCommand);
        run.Tick(With(Boss::Corla, Fail), 0, false, 30000);
        Pull(run, Boss::Corla, 40000, 90000, Done);
        CHECK_EQ(Closed(run).at("dark_command_interrupts"), std::string("0"));
    }
    {
        Run run(Instance);  // the kill's own two
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.Interrupted(Id::Corla, Id::DarkCommand);
        run.Tick(With(Boss::Corla, Fail), 0, false, 30000);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 40000);
        run.Interrupted(Id::Corla, Id::DarkCommand);
        run.Interrupted(Id::Corla, Id::DarkCommand);
        run.Interrupted(Id::Corla, Id::Skullcracker);
        run.Interrupted(Id::Romogg, Id::DarkCommand);
        run.Tick(With(Boss::Corla, Done), 0, false, 90000);
        CHECK_EQ(Closed(run).at("dark_command_interrupts"), std::string("2"));
    }
    {
        Run run(Instance);  // kicks in a pull the party leaves
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.Interrupted(Id::Corla, Id::DarkCommand);
        CHECK_EQ(Closed(run).at("dark_command_interrupts"), std::string("0"));
    }
}

DOJO_TEST(BrcRunReadsRazAndTheWardensAtObsidiussFirstEngage)
{
    {
        Run run(Instance);
        run.Tick(Quiet(), 0, false, 0);
        for (uint64_t warden = 1; warden <= 7; ++warden)
            run.Died(Creature(3000 + warden, Id::Warden), 1000 * warden);
        run.Died(Creature(3001, Id::Warden), 7500);  // respawned and dead again: still one warden
        run.Died(Creature(3100, Id::Zealot), 8000);
        Pull(run, Boss::Obsidius, 10000, 50000, Fail, Id::RazAreaObsidius);
        run.Died(Creature(3008, Id::Warden), 55000);
        Pull(run, Boss::Obsidius, 60000, 90000, Done, 0);  // a later engage changes neither
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("wardens_dead_at_engage"), std::string("7"));
        CHECK_EQ(mech.at("raz_area2"), std::string("1"));
    }
    {
        Run run(Instance);
        run.Tick(Quiet(), 0, false, 0);
        run.Died(Creature(3001, Id::Warden), 1000);
        Pull(run, Boss::Obsidius, 10000, 50000, Done, 1);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("wardens_dead_at_engage"), std::string("1"));
        CHECK_EQ(mech.at("raz_area2"), std::string("0"));
    }
}

DOJO_TEST(BrcRunCountsStalledSecondsBesideRaz)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, true, 0);
    run.Tick(Quiet(), 0, false, 1000);
    run.Tick(Quiet(), 0, true, 2000);
    CHECK_EQ(Closed(run).at("raz_stall_near"), std::string("2"));
}

DOJO_TEST(BrcRunTakesBeamHitsFromCorlasKillPull)
{
    {
        Run run(Instance);  // hits in a wipe, none in the kill
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        for (uint32_t stacks = 1; stacks <= 3; ++stacks)
            run.AuraApplied(Player(P1), Id::Evolution, stacks, {}, 1000 + 400 * stacks);
        run.Tick(With(Boss::Corla, Fail), 0, false, 30000);
        Pull(run, Boss::Corla, 40000, 90000, Done);
        CHECK_EQ(Closed(run).at("beam_on_player"), std::string("0"));
    }
    {
        Run run(Instance);  // the kill's own three
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.AuraApplied(Player(P2), Id::Evolution, 1, {}, 2000);
        run.Tick(With(Boss::Corla, Fail), 0, false, 30000);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 40000);
        for (uint32_t stacks = 1; stacks <= 3; ++stacks)
            run.AuraApplied(Player(P1), Id::Evolution, stacks, {}, 40000 + 400 * stacks);
        run.AuraApplied(Creature(Z1, Id::Zealot), Id::Evolution, 1, {}, 42000);
        run.Tick(With(Boss::Corla, Done), 0, false, 90000);
        CHECK_EQ(Closed(run).at("beam_on_player"), std::string("3"));
    }
    {
        Run run(Instance);  // hits in a pull the party leaves
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.AuraApplied(Player(P1), Id::Evolution, 1, {}, 2000);
        CHECK_EQ(Closed(run).at("beam_on_player"), std::string("0"));
    }
}

DOJO_TEST(BrcRunTimesABotsWayBackToItsBeam)
{
    {
        Run run(Instance);
        run.AuraApplied(Player(P1), Id::Evolution, 72, {}, 10000);
        run.AuraRemoved(Player(P1), Id::Evolution, 72, true, 25000);  // ran out 15 s after it left at 70
        run.AuraApplied(Player(P1), Id::Evolution, 1, {}, 37500);      // back 12.5 s later
        run.AuraRemoved(Player(P2), Id::Evolution, 40, true, 25000);   // never at 70: it was not holding a post
        run.AuraApplied(Player(P2), Id::Evolution, 1, {}, 90000);
        run.AuraRemoved(Player(Bot), Id::Evolution, 100, false, 25000);  // taken at 100: controlled, not left
        run.AuraRemoved(Player(Bot), Id::Evolution, 80, false, 26000);   // gone with its death: not left either
        std::map<std::string, std::string> const mech = Closed(run, 100000);
        CHECK_EQ(mech.at("beam_left"), std::string("1"));
        CHECK_EQ(mech.at("beam_return_s_max"), std::string("13"));
    }
    {
        Run run(Instance);  // a death is not back: the clock runs on to its next stack
        run.AuraRemoved(Player(P1), Id::Evolution, 70, true, 30000);
        run.Died(Player(P1), 51000);
        run.AuraApplied(Player(P1), Id::Evolution, 1, {}, 90000);  // revived and back in a beam
        std::map<std::string, std::string> const mech = Closed(run, 100000);
        CHECK_EQ(mech.at("beam_left"), std::string("1"));
        CHECK_EQ(mech.at("beam_return_s_max"), std::string("60"));
    }
    {
        Run run(Instance);  // or, dead and never back, to the close
        run.AuraRemoved(Player(P1), Id::Evolution, 70, true, 30000);
        run.Died(Player(P1), 51000);
        CHECK_EQ(Closed(run, 100000).at("beam_return_s_max"), std::string("70"));
    }
    {
        Run run(Instance);  // so does Corla's end, kill or wipe
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.AuraRemoved(Player(P2), Id::Evolution, 71, true, 30000);
        run.Tick(With(Boss::Corla, Done), 0, false, 35500);
        run.AuraApplied(Player(P2), Id::Evolution, 1, {}, 90000);
        CHECK_EQ(Closed(run, 100000).at("beam_return_s_max"), std::string("6"));
    }
    {
        Run run(Instance);  // and the party leaving
        run.AuraRemoved(Player(Bot), Id::Evolution, 75, true, 40000);
        CHECK_EQ(Closed(run, 48000).at("beam_return_s_max"), std::string("8"));
    }
}

DOJO_TEST(BrcRunMeasuresTheLongestAZealotFedItself)
{
    Run run(Instance);
    for (uint64_t t = 0; t <= 15600; t += 400)  // nobody in its beam for 15.6 s
        run.AuraApplied(Creature(Z1, Id::Zealot), Id::Evolution, 1, {}, t);
    for (uint64_t t = 16800; t <= 22800; t += 400)  // a fresh stretch after someone stood in it for 1.2 s
        run.AuraApplied(Creature(Z1, Id::Zealot), Id::Evolution, 1, {}, t);
    for (uint64_t t = 0; t <= 20000; t += 800)  // fed at 0.8 s gaps (someone in it for single ticks): one stretch
        run.AuraApplied(Creature(Z2, Id::Zealot), Id::Evolution, 1, {}, t);
    for (uint64_t t = 0; t <= 30000; t += 400)  // only a zealot's own feeding counts
        run.AuraApplied(Creature(K, Id::Karsh), Id::Evolution, 1, {}, t);
    std::map<std::string, std::string> const mech = Closed(run);
    CHECK_EQ(mech.at("zealot_unbeamed_s_max"), std::string("20"));
}

DOJO_TEST(BrcRunEndsAZealotsStretchAtAGapOfExactlyOneSecond)
{
    Run run(Instance);
    for (uint64_t t = 0; t <= 4000; t += 400)  // 4 s
        run.AuraApplied(Creature(Z1, Id::Zealot), Id::Evolution, 1, {}, t);
    for (uint64_t t = 5000; t <= 7000; t += 400)  // 1000 ms after the last: a fresh stretch of 2 s
        run.AuraApplied(Creature(Z1, Id::Zealot), Id::Evolution, 1, {}, t);
    CHECK_EQ(Closed(run).at("zealot_unbeamed_s_max"), std::string("4"));
}

DOJO_TEST(BrcRunStartsAZealotsStretchAgainWhenTheClockGoesBack)
{
    Run run(Instance);
    for (uint64_t t = 10000; t <= 13000; t += 500)  // 3 s
        run.AuraApplied(Creature(Z1, Id::Zealot), Id::Evolution, 1, {}, t);
    for (uint64_t t = 9000; t <= 10600; t += 400)  // earlier than its last stack: a fresh stretch, 1.6 s
        run.AuraApplied(Creature(Z1, Id::Zealot), Id::Evolution, 1, {}, t);
    CHECK_EQ(Closed(run).at("zealot_unbeamed_s_max"), std::string("3"));
}

DOJO_TEST(BrcRunWritesEachFlatAmountOnce)
{
    Run run(Instance);
    std::vector<std::string> lines = run.AuraApplied(Player(P1), 76478, 1, { 750 }, 1000);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_flat spell=76478 amount=750" });
    CHECK(run.AuraApplied(Player(P2), 76478, 1, { 750 }, 2000).empty());     // seen already
    CHECK(run.AuraApplied(Player(P1), 76478, 3, { 2250 }, 3000).empty());    // a stack, not an application
    lines = run.AuraApplied(Player(P1), 76561, 1, { 0, -2000 }, 4000);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_flat spell=76561 amount=-2000" });
    lines = run.AuraApplied(Player(P1), 76561, 1, { 0, -1500 }, 5000);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_flat spell=76561 amount=-1500" });
    CHECK(run.AuraApplied(Player(P1), Id::Evolution, 1, { 1 }, 6000).empty());        // no flat spell
    CHECK(run.AuraApplied(Creature(Z1, Id::Zealot), 76512, 1, { 745 }, 7000).empty());  // on the party only
}

DOJO_TEST(BrcRunCountsFlickerAndReleasedTanks)
{
    Run run(Instance);
    run.PlanChanged(Bot, PlanBeam, Plan::Go, Plan::Stuck, 1000);
    run.PlanChanged(Bot, PlanBeam, Plan::Stuck, Plan::Go, 2000);
    run.PlanChanged(Bot, PlanBeam, Plan::Go, Plan::Stuck, 3000);
    run.PlanChanged(P1, PlanKarsh, Plan::Stay, Plan::Go, 1000);
    run.PlanChanged(P1, PlanKarsh, Plan::Go, Plan::Stuck, 2000);
    run.PlanChanged(P1, PlanKarsh, Plan::Stuck, Plan::Go, 30000);
    run.PlanChanged(P1, PlanKarsh, Plan::Stay, Plan::Stuck, 40000);
    run.PlanChanged(P1, PlanBeam, Plan::Go, Plan::Stuck, 50000);  // a beam stuck is no tank released
    std::map<std::string, std::string> const mech = Closed(run);
    CHECK_EQ(mech.at("flicker_max_10s"), std::string("3"));
    CHECK_EQ(mech.at("tank_released"), std::string("2"));
}

DOJO_TEST(BrcRunWritesAnXpLineForEachPlayerWhoEnteredAtTheXpLevel)
{
    static_assert(XpStimLevel == 81, "the judge's XP_LEVEL");
    constexpr uint64_t A = 11, B = 12, C = 13, D = 14, E = 15;
    constexpr uint32_t Needed81 = 1523800, Needed82 = 1539600;
    Run run(Instance);
    run.Entered(B, 81, Needed81, 90);
    run.Entered(A, 81, Needed81, 90);
    run.Entered(C, 82, Needed82, 90);  // set A's level: no line
    run.Entered(D, 81, Needed81, 90);  // gains nothing: a line saying so, never silence
    run.Entered(E, 81, Needed81, 81);  // at the cap no XP can come: no line, so no data rather than a fail
    run.XpGained(A, 200000);
    run.XpGained(A, 300000);
    run.XpGained(B, 450000);
    run.XpGained(C, 999);
    run.XpGained(E, 5);
    run.XpGained(99, 7);               // never entered: nobody's
    run.Entered(A, 82, Needed82, 90);  // back in after a level: the first entry stands
    run.XpGained(A, 10);
    std::vector<std::string> const lines = run.Close(60000);
    CHECK_EQ(lines.size(), std::size_t(4));
    CHECK_EQ(lines.size() > 0 ? lines[0] : std::string(), std::string("dojo_brc_stim name=xp level=81 gained=500010 needed=1523800"));
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(), std::string("dojo_brc_stim name=xp level=81 gained=450000 needed=1523800"));
    CHECK_EQ(lines.size() > 2 ? lines[2] : std::string(), std::string("dojo_brc_stim name=xp level=81 gained=0 needed=1523800"));
    CHECK(lines.size() > 3 && lines[3].rfind("dojo_brc_mech instance=77 ", 0) == 0);  // inside the span: before the mech line
    run.XpGained(A, 1);
    CHECK(run.Close(70000).empty());
}

DOJO_TEST(BrcRunCapsAnXpTallyAtTheLargestCount)
{
    Run run(Instance);
    run.Entered(1, 81, 1000, 90);
    run.XpGained(1, 4000000000u);
    run.XpGained(1, 4000000000u);
    std::vector<std::string> const lines = run.Close(0);
    CHECK_EQ(lines.size() > 0 ? lines[0] : std::string(), std::string("dojo_brc_stim name=xp level=81 gained=4294967295 needed=1000"));
}

DOJO_TEST(BrcRomoggLinesFormat)
{
    CHECK_EQ(FormatRomogg({ 77, 2, false, 41057, true, 3, 1, 2, 1, 2, 1, 5, 3, 1, 2 }),
             std::string("dojo_brc_romogg instance=77 pull=2 result=wipe ms=41057 clock=cfh helpers=3 helpers_fighting=1 "
                         "chains=2 chains_killed=1 skull_begun=2 skull_landed=1 skull_hits=5 chain_bots=3 run_bots=1 "
                         "stuck_bots=2"));
    CHECK_EQ(FormatRomogg({ 77, 1, true, 5, false, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 }),
             std::string("dojo_brc_romogg instance=77 pull=1 result=kill ms=5 clock=tick helpers=0 helpers_fighting=0 "
                         "chains=0 chains_killed=0 skull_begun=0 skull_landed=0 skull_hits=0 chain_bots=0 run_bots=0 "
                         "stuck_bots=0"));
    // Round 1's fields follow dmg_h: end_cause is killed at a death whatever the channel said, the channel's cause at
    // its end, and other at the pull's; a reading never taken and a role that never hit it are -1.
    CHECK_EQ(FormatChain({ 77, 1, 2, 30500, 39000, ChainEnd::Death, ChainAnchor::Aura, 3, 2, true, false, 120000, 9000,
                           0, ChannelCause::Interrupted, std::nullopt, std::nullopt, std::nullopt, std::nullopt,
                           std::nullopt, std::nullopt, 0, 0, 0 }),
             std::string("dojo_brc_chain instance=77 pull=1 chain=2 up_ms=30500 end_ms=39000 killed=1 end=death "
                         "anchor=aura dps_alive=3 dps_hit=2 tank_hit=1 heal_hit=0 dmg_d=120000 dmg_t=9000 dmg_h=0 "
                         "end_cause=killed first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0"));
    CHECK_EQ(FormatChain({ 77, 1, 1, 0, 52000, ChainEnd::Channel, ChainAnchor::Scan, 0, 0, false, true, 0, 0, 7,
                           ChannelCause::Other, std::nullopt, std::nullopt, std::nullopt, std::nullopt, std::nullopt,
                           std::nullopt, 0, 0, 0 }),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=0 end_ms=52000 killed=0 end=channel "
                         "anchor=scan dps_alive=0 dps_hit=0 tank_hit=0 heal_hit=1 dmg_d=0 dmg_t=0 dmg_h=7 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0"));
    CHECK_EQ(FormatChain({ 77, 3, 4, 10, 20, ChainEnd::Pull, ChainAnchor::Late, std::nullopt, 0, false, false, 0, 0,
                           0, ChannelCause::Expired, std::nullopt, std::nullopt, std::nullopt, std::nullopt,
                           std::nullopt, std::nullopt, 0, 0, 0 }),
             std::string("dojo_brc_chain instance=77 pull=3 chain=4 up_ms=10 end_ms=20 killed=0 end=pull anchor=late "
                         "dps_alive=-1 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0"));
    CHECK_EQ(FormatChain({ 77, 1, 1, 30000, 38000, ChainEnd::Channel, ChainAnchor::Aura, 3, 1, true, false, 1800, 400,
                           0, ChannelCause::Interrupted, 1000, 2500, std::nullopt, 4, 1, 0, 1, 2, 2 }),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=30000 end_ms=38000 killed=0 end=channel "
                         "anchor=aura dps_alive=3 dps_hit=1 tank_hit=1 heal_hit=0 dmg_d=1800 dmg_t=400 dmg_h=0 "
                         "end_cause=interrupted first_d_ms=1000 first_t_ms=2500 first_h_ms=-1 on_chain=4 melee_far=1 "
                         "no_los=0 heal_breaks=1 ranged_on_chain=2 burst_on_chain=2"));
    CHECK_EQ(Fields(FormatChain({ 77, 1, 1, 0, 1, ChainEnd::Channel, ChainAnchor::Aura, 0, 0, false, false, 0, 0, 0,
                                  ChannelCause::Expired, std::nullopt, std::nullopt, 0, std::nullopt, std::nullopt,
                                  std::nullopt, 0, 0, 0 }))
                 .at("end_cause"),
             std::string("channel_end"));
    CHECK_EQ(FormatSkull({ 77, 1, 2, 68000, 1, 5, 4, 3, 5 }),
             std::string("dojo_brc_skull instance=77 pull=1 cast=2 at_ms=68000 chains_up=1 alive=5 in_reach=4 "
                         "rooted_in_reach=3 in_danger=5"));
    CHECK_EQ(FormatSkullHit({ 77, 1, 2, 1001, Role::Tank, 3.456, true, Plan::Go, 60000, 30000, 45000 }),
             std::string("dojo_brc_skull_hit instance=77 pull=1 cast=2 player=1001 role=t yd=3.46 rooted=1 plan=go "
                         "raw_dmg=60000 hp=30000 max_hp=45000 free_ms=-1 yd_at_free=-1"));
    CHECK_EQ(FormatSkullHit({ 77, 1, 1, 1002, Role::Healer, std::numeric_limits<double>::quiet_NaN(), false, std::nullopt,
                              1, 2, 3 }),
             std::string("dojo_brc_skull_hit instance=77 pull=1 cast=1 player=1002 role=h yd=invalid rooted=0 plan=none "
                         "raw_dmg=1 hp=2 max_hp=3 free_ms=-1 yd_at_free=-1"));
    CHECK_EQ(FormatSkullHit({ 77, 1, 3, 1004, Role::Dps, 9.0, false, Plan::Go, 1, 2, 3, 2500, 7.254 }),
             std::string("dojo_brc_skull_hit instance=77 pull=1 cast=3 player=1004 role=d yd=9.00 rooted=0 plan=go "
                         "raw_dmg=1 hp=2 max_hp=3 free_ms=2500 yd_at_free=7.25"));
    CHECK_EQ(Fields(FormatSkullHit({ 77, 1, 1, 1003, Role::Dps, 1.0, true, Plan::Stuck, 1, 2, 3 })).at("role") +
                 Fields(FormatSkullHit({ 77, 1, 1, 1003, Role::Dps, 1.0, true, Plan::Stuck, 1, 2, 3 })).at("plan") +
                 Fields(FormatSkullHit({ 77, 1, 1, 1003, Role::Dps, 1.0, true, Plan::Stay, 1, 2, 3 })).at("plan"),
             std::string("dstuckstay"));
    CHECK_EQ(FormatSkullLanded({ 77, 1, 1, 45000, 4, 2, 2, 1, 1, 2, 1, 0, 0, 1, 1 }),
             std::string("dojo_brc_skull_landed instance=77 pull=1 cast=1 at_ms=45000 alive=4 in_reach=2 "
                         "rooted_in_reach=2 free_out=1 rooted_out=1 hits=2 killed=1 killed_t=0 killed_h=0 killed_d=1 "
                         "died_in_cast=1"));
}

// Patch 0100 (the dojo's 0007): a bot in The Skullcracker's reach whose escape search found no checked way out runs
// the old step-out, and so does one never searched in the cast (review M5 on #724). Their plans read no_path and
// unsearched, and both count among the bots that ran.
DOJO_TEST(BrcRunReadsANoPathSkullcrackerPlan)
{
    CHECK_EQ(Fields(FormatSkullHit({ 77, 1, 1, 1003, Role::Dps, 13.0, false, Plan::NoPath, 1, 2, 3 })).at("plan"),
             std::string("no_path"));
    CHECK_EQ(Fields(FormatSkullHit({ 77, 1, 1, 1003, Role::Dps, 13.0, false, Plan::Unsearched, 1, 2, 3 })).at("plan"),
             std::string("unsearched"));
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.PlanChanged(P1, PlanSkull, Plan::Stay, Plan::NoPath, 34000);
    run.PlanChanged(P2, PlanSkull, Plan::Stay, Plan::Go, 34000);
    run.PlanChanged(Bot, PlanSkull, Plan::Stay, Plan::Unsearched, 34000);
    std::vector<std::string> const lines = run.Tick(With(Boss::Romogg, Fail), 0, false, 76000);
    std::string romogg;
    for (std::string const& line : lines)
        if (line.rfind("dojo_brc_romogg ", 0) == 0)
            romogg = line;
    CHECK(!romogg.empty() && Fields(romogg).at("run_bots") == "3");
}

DOJO_TEST(BrcRunWritesARomoggLineAtEveryPullEndWipesIncluded)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    // His Call for Help begins as he engages (600), before the tick sees the engage (1000): the pull's clock starts at
    // 600. Z1 was fighting already.
    run.CallForHelpBegins({ Z1, P2 }, 600);
    run.CallForHelpHit({ Z1, Z2, K });
    run.PlanChanged(Bot, PlanChain, Plan::Stay, Plan::Go, 500);
    CHECK(run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000).empty());
    run.ChainUp(C1, 32600, 3, true);   // its channel, as it is summoned
    run.ChainUp(C1, 33000, 3, false);  // the scan's later sighting changes nothing
    std::vector<std::string> lines = run.SkullcrackerBegins(1, 5, 4, 3, 5, 33600);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_skull instance=77 pull=1 cast=1 at_ms=33000 chains_up=1 alive=5 "
                                             "in_reach=4 rooted_in_reach=3 in_danger=5" });
    run.PlanChanged(P1, PlanSkull, Plan::Stay, Plan::Stuck, 34000);
    run.PlanChanged(P2, PlanSkull, Plan::Stay, Plan::Go, 34000);
    run.PlanChanged(P2, PlanSkull, Plan::Go, Plan::Stay, 36000);
    run.ChainDamaged(C1, P1, Role::Dps, 1000, 36000);
    run.ChainDamaged(C1, Bot, Role::Dps, 500, 37000);
    run.ChainDamaged(C1, P1, Role::Dps, 200, 38000);  // one hitter twice is one hitter
    run.ChainDamaged(C1, P2, Role::Tank, 300, 38000);
    run.Died(Creature(C1, Id::Chain), 40600);
    lines = run.SkullHit(P1, Role::Dps, 3.0, true, 60000, 30000, 45000, 45600);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_skull_hit instance=77 pull=1 cast=1 player=1001 role=d yd=3.00 "
                                             "rooted=1 plan=stuck raw_dmg=60000 hp=30000 max_hp=45000 free_ms=-1 "
                                             "yd_at_free=-1" });
    run.SkullHit(Bot, Role::Dps, 4.0, true, 60000, 50000, 50000, 45600);
    run.Died(Player(P1), 45600);
    lines = run.SkullcrackerLanded({ { P1, false, 3.0, false }, { P2, true, 20.0, false }, { Bot, true, 4.0, true } }, 12.0,
                                   45600);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_skull_landed instance=77 pull=1 cast=1 at_ms=45000 alive=3 "
                                             "in_reach=2 rooted_in_reach=2 free_out=1 rooted_out=0 hits=2 killed=1 "
                                             "killed_t=0 killed_h=0 killed_d=1 died_in_cast=0" });
    run.ChainUp(C2, 67600, 2, true);
    lines = run.SkullcrackerBegins(1, 2, 2, 2, 2, 68600);  // cut short by the wipe: it never lands
    CHECK(!lines.empty() && Fields(lines[0]).at("cast") == "2");
    lines = run.Tick(With(Boss::Romogg, Fail), 0, false, 76000);
    CHECK_EQ(lines.size(), std::size_t(4));
    CHECK(!lines.empty() && lines[0].rfind("dojo_brc_fight boss=romogg pull=1 result=wipe ", 0) == 0);
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=32000 end_ms=40000 killed=1 end=death "
                         "anchor=aura dps_alive=3 dps_hit=2 tank_hit=1 heal_hit=0 dmg_d=1700 dmg_t=300 dmg_h=0 "
                         "end_cause=killed first_d_ms=3400 first_t_ms=5400 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0"));
    CHECK_EQ(lines.size() > 2 ? lines[2] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=2 up_ms=67000 end_ms=75400 killed=0 end=pull "
                         "anchor=aura dps_alive=2 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0"));
    CHECK_EQ(lines.size() > 3 ? lines[3] : std::string(),
             std::string("dojo_brc_romogg instance=77 pull=1 result=wipe ms=75000 clock=cfh helpers=3 helpers_fighting=1 "
                         "chains=2 chains_killed=1 skull_begun=2 skull_landed=1 skull_hits=2 chain_bots=1 run_bots=1 "
                         "stuck_bots=1"));

    // The next pull starts afresh, its clock at the tick when no Call for Help came.
    lines = Pull(run, Boss::Romogg, 90000, 130000, Done);
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(),
             std::string("dojo_brc_romogg instance=77 pull=2 result=kill ms=40000 clock=tick helpers=0 helpers_fighting=0 "
                         "chains=0 chains_killed=0 skull_begun=0 skull_landed=0 skull_hits=0 chain_bots=0 run_bots=0 "
                         "stuck_bots=0"));
    std::map<std::string, std::string> const mech = Closed(run);
    CHECK_EQ(mech.at("skull_hits"), std::string("2"));  // the mech's own counters are unchanged
    CHECK_EQ(mech.at("chain_up"), std::string("0"));
}

DOJO_TEST(BrcRunWritesTheRomoggLinesOfAPullLostAtCloseBeforeTheMechLine)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.ChainUp(C1, 31000);
    std::vector<std::string> const lines = run.Close(40000);
    CHECK_EQ(lines.size(), std::size_t(4));
    CHECK(lines.size() == 4 && lines[0].rfind("dojo_brc_fight boss=romogg pull=1 result=wipe ", 0) == 0);
    CHECK_EQ(lines.size() == 4 ? lines[1] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=30000 end_ms=39000 killed=0 end=pull "
                         "anchor=scan dps_alive=0 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0"));
    CHECK_EQ(lines.size() == 4 ? lines[2] : std::string(),
             std::string("dojo_brc_romogg instance=77 pull=1 result=wipe ms=39000 clock=tick helpers=0 helpers_fighting=0 "
                         "chains=1 chains_killed=0 skull_begun=0 skull_landed=0 skull_hits=0 chain_bots=0 run_bots=0 "
                         "stuck_bots=0"));
    CHECK(lines.size() == 4 && lines[3].rfind("dojo_brc_mech instance=77 ", 0) == 0);
}

// Round 2 (registered 2026-12-23, before its run): when and where a victim free at the hit was last freed of its root
// in this Rom'ogg pull, to tell a late start from a bot that moved but not far enough.
DOJO_TEST(BrcSkullHitTellsWhenAndWhereAFreeVictimLastLostItsRoot)
{
    constexpr uint64_t P3 = 1004;
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.RootDropped(P2, 3.0, 20000);  // a drop before the cast still counts: it is this pull's
    run.SkullcrackerBegins(1, 5, 3, 2, 3, 31000);
    run.RootDropped(P1, 6.5, 40000);
    run.RootDropped(P1, 7.25, 41000);  // its last drop stands
    std::vector<std::string> lines = run.SkullHit(P1, Role::Dps, 9.0, false, 1, 2, 3, 43500);
    CHECK(!lines.empty() && Fields(lines[0]).at("free_ms") == "2500" && Fields(lines[0]).at("yd_at_free") == "7.25");
    lines = run.SkullHit(P2, Role::Tank, 4.0, true, 1, 2, 3, 43500);  // rooted again at the hit
    CHECK(!lines.empty() && Fields(lines[0]).at("free_ms") == "-1" && Fields(lines[0]).at("yd_at_free") == "-1");
    lines = run.SkullHit(P3, Role::Healer, 5.0, false, 1, 2, 3, 43500);  // never rooted in this pull
    CHECK(!lines.empty() && Fields(lines[0]).at("free_ms") == "-1" && Fields(lines[0]).at("yd_at_free") == "-1");
    run.RootDropped(Bot, 2.0, 42000, true);  // review M3 on #722: a root its death removed is no release
    lines = run.SkullHit(Bot, Role::Dps, 5.0, false, 1, 2, 3, 43500);
    CHECK(!lines.empty() && Fields(lines[0]).at("free_ms") == "-1");
    run.Tick(With(Boss::Romogg, Fail), 0, false, 60000);
    run.RootDropped(P1, 5.0, 65000);  // review M6 on #722: between his pulls, neither pull's
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 70000);
    run.SkullcrackerBegins(1, 5, 3, 2, 3, 100000);
    lines = run.SkullHit(P1, Role::Dps, 9.0, false, 1, 2, 3, 112000);  // the last pull's drop is not this pull's
    CHECK(!lines.empty() && Fields(lines[0]).at("free_ms") == "-1");
}

DOJO_TEST(BrcRunNumbersEachSkullcrackerAndTheHitsAfterIt)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    std::vector<std::string> lines = run.SkullcrackerBegins(0, 5, 0, 0, 0, 500);  // before any engage: at 0
    CHECK(!lines.empty() && Fields(lines[0]).at("at_ms") == "0" && Fields(lines[0]).at("pull") == "1");
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    lines = run.SkullHit(P1, Role::Dps, 20.0, false, 1, 2, 3, 2000);
    CHECK(!lines.empty() && Fields(lines[0]).at("cast") == "1");
    lines = run.SkullcrackerBegins(0, 5, 2, 0, 3, 69000);
    CHECK(!lines.empty() && Fields(lines[0]).at("cast") == "2" && Fields(lines[0]).at("at_ms") == "68000");
    lines = run.SkullHit(P2, Role::Tank, 11.5, false, 1, 2, 3, 80000);
    CHECK(!lines.empty() && Fields(lines[0]).at("cast") == "2" && Fields(lines[0]).at("pull") == "1");
    lines = run.SkullcrackerLanded({ { P2, true, 11.5, false } }, 12.0, 81000);
    CHECK(!lines.empty() && Fields(lines[0]).at("cast") == "2" && Fields(lines[0]).at("at_ms") == "80000");
    lines = run.Tick(With(Boss::Romogg, Fail), 0, false, 90000);
    CHECK(lines.size() > 1 && Fields(lines[1]).at("skull_begun") == "2" && Fields(lines[1]).at("skull_landed") == "1" &&
          Fields(lines[1]).at("skull_hits") == "2");
}

DOJO_TEST(BrcRunAnchorsEachChainAndEndsItAtItsDeathItsChannelOrItsPull)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.CallForHelpBegins({}, 600);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.Died(Creature(C1, Id::Chain), 31000);  // first known by its death: up then, late
    run.ChainUp(C1, 32000, 5, true);           // a dead chain is never up again
    run.ChainUp(C2, 66000, 4);                 // the scan's sighting
    run.ChainChannelEnded(C2, 86000);
    constexpr uint64_t C3 = 2103, C4 = 2104;
    run.ChainUp(C3, 100600, 1, true);
    run.ChainChannelEnded(C3, 105000);
    run.Died(Creature(C3, Id::Chain), 110600);  // its death after its channel's end: killed
    run.Died(Creature(C3, Id::Chain), 111000);  // one death a chain
    run.ChainDamaged(C4, P1, Role::Healer, 50, 115000);  // first known by its damage
    std::vector<std::string> const lines = run.Tick(With(Boss::Romogg, Fail), 0, false, 120000);
    CHECK_EQ(lines.size(), std::size_t(6));
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=30400 end_ms=30400 killed=1 end=death "
                         "anchor=late dps_alive=-1 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=killed first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0"));
    CHECK_EQ(lines.size() > 2 ? lines[2] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=2 up_ms=65400 end_ms=85400 killed=0 end=channel "
                         "anchor=scan dps_alive=4 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0"));
    CHECK_EQ(lines.size() > 3 ? lines[3] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=3 up_ms=100000 end_ms=110000 killed=1 end=death "
                         "anchor=aura dps_alive=1 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=killed first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0"));
    CHECK_EQ(lines.size() > 4 ? lines[4] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=4 up_ms=114400 end_ms=119400 killed=0 end=pull "
                         "anchor=late dps_alive=-1 dps_hit=0 tank_hit=0 heal_hit=1 dmg_d=0 dmg_t=0 dmg_h=50 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=0 on_chain=-1 melee_far=-1 no_los=-1 "
                         "heal_breaks=0 ranged_on_chain=0 burst_on_chain=0"));
    CHECK(lines.size() > 5 && Fields(lines[5]).at("chains") == "4" && Fields(lines[5]).at("chains_killed") == "2");
}

DOJO_TEST(BrcRunWritesEachChainsRound1Diagnostics)
{
    constexpr uint64_t H = 1004, C3 = 2103, C4 = 2104, C5 = 2105;
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.CallForHelpBegins({}, 600);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.ChainUp(C1, 30600, 3, true);
    // Read once, ChainSnapMs after it came up; the first reading stands.
    CHECK(run.ChainsToSnap(32000).empty());
    CHECK(run.ChainsToSnap(32600) == std::vector<uint64_t>{ C1 });
    run.ChainSnapped(C1, 4, 1, 0);
    run.ChainSnapped(C1, 9, 9, 9);
    CHECK(run.ChainsToSnap(33000).empty());
    // Each role's first damage, from its up time; later damage moves no first.
    run.ChainDamaged(C1, P1, Role::Dps, 900, 31600);
    run.ChainDamaged(C1, P2, Role::Tank, 400, 33100);
    run.ChainDamaged(C1, P1, Role::Dps, 900, 34000);
    // A healer's chain plan going Go to Stay is a heal break; back to Go, a damage dealer's Stay or a Skullcracker plan
    // is not.
    run.PlanChanged(H, PlanChain, Plan::Go, Plan::Stay, 34000, Role::Healer);
    run.PlanChanged(H, PlanChain, Plan::Stay, Plan::Go, 35000, Role::Healer);
    run.PlanChanged(Bot, PlanChain, Plan::Go, Plan::Stay, 35000, Role::Dps);
    run.PlanChanged(H, PlanSkull, Plan::Go, Plan::Stay, 35000, Role::Healer);
    // Shooters and bursters are players, each counted once.
    run.ChainShot(C1, P1);
    run.ChainShot(C1, P1);
    run.ChainShot(C1, Bot);
    run.BurstCast(P1);
    run.BurstCast(P1);
    run.BurstCast(Bot);
    run.ChainChannelEnded(C1, 38600, ChannelCause::Interrupted);
    run.ChainChannelEnded(C1, 39000, ChannelCause::Expired);  // its first end stands
    // Once its channel has ended, nothing more counts for it.
    run.BurstCast(P2);
    run.ChainShot(C1, P2);
    run.PlanChanged(H, PlanChain, Plan::Go, Plan::Stay, 39500, Role::Healer);
    CHECK(run.ChainsToSnap(40000).empty());
    // C2's channel runs out before it is read: it never is.
    run.ChainUp(C2, 65600, 3, true);
    run.ChainChannelEnded(C2, 66600, ChannelCause::Expired);
    CHECK(run.ChainsToSnap(70000).empty());
    // C3 dies: killed, whatever its channel's end said. C4's channel ends some other way.
    run.ChainUp(C3, 100600, 3, true);
    run.ChainChannelEnded(C3, 101000, ChannelCause::Interrupted);
    run.Died(Creature(C3, Id::Chain), 101000);
    run.ChainUp(C4, 130600, 3, true);
    run.ChainChannelEnded(C4, 131000, ChannelCause::Other);
    // C5 is still up at the wipe; its burst and heal break count for it alone.
    run.ChainUp(C5, 160600, 2, true);
    run.BurstCast(P2);
    run.PlanChanged(H, PlanChain, Plan::Go, Plan::Stay, 161000, Role::Healer);
    std::vector<std::string> const lines = run.Tick(With(Boss::Romogg, Fail), 0, false, 170000);
    CHECK_EQ(lines.size(), std::size_t(7));
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=30000 end_ms=38000 killed=0 end=channel "
                         "anchor=aura dps_alive=3 dps_hit=1 tank_hit=1 heal_hit=0 dmg_d=1800 dmg_t=400 dmg_h=0 "
                         "end_cause=interrupted first_d_ms=1000 first_t_ms=2500 first_h_ms=-1 on_chain=4 melee_far=1 "
                         "no_los=0 heal_breaks=1 ranged_on_chain=2 burst_on_chain=2"));
    std::map<std::string, std::string> const c2 = Fields(lines.size() > 2 ? lines[2] : std::string("x"));
    CHECK(c2.count("end_cause") && c2.at("end_cause") == "channel_end" && c2.at("on_chain") == "-1" &&
          c2.at("melee_far") == "-1" && c2.at("no_los") == "-1" && c2.at("burst_on_chain") == "0");
    std::map<std::string, std::string> const c3 = Fields(lines.size() > 3 ? lines[3] : std::string("x"));
    CHECK(c3.count("end_cause") && c3.at("end_cause") == "killed" && c3.at("killed") == "1");
    std::map<std::string, std::string> const c4 = Fields(lines.size() > 4 ? lines[4] : std::string("x"));
    CHECK(c4.count("end_cause") && c4.at("end_cause") == "other" && c4.at("end") == "channel");
    std::map<std::string, std::string> const c5 = Fields(lines.size() > 5 ? lines[5] : std::string("x"));
    CHECK(c5.count("end_cause") && c5.at("end_cause") == "other" && c5.at("end") == "pull" &&
          c5.at("burst_on_chain") == "1" && c5.at("heal_breaks") == "1" && c5.at("ranged_on_chain") == "0");
    // The romogg line still counts every chain bot's Go, and its own fields are unchanged.
    CHECK(lines.size() > 6 && Fields(lines[6]).at("chains") == "5" && Fields(lines[6]).at("chains_killed") == "1");
}

DOJO_TEST(BrcRunSnapsEachSkullcrackerAsItLands)
{
    constexpr uint64_t P3 = 1004, P4 = 1005;
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.CallForHelpBegins({}, 600);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.PlanChanged(P2, PlanChain, Plan::Stay, Plan::Go, 33000);  // a chain plan is no Skullcracker plan
    run.SkullcrackerBegins(1, 5, 3, 3, 5, 33600);
    run.SkullHit(P1, Role::Dps, 3.0, true, 60000, 30000, 45000, 45600);
    std::vector<std::string> lines = run.SkullHit(P2, Role::Tank, 2.5, true, 60000, 50000, 60000, 45600);
    CHECK(!lines.empty() && Fields(lines[0]).at("plan") == "none" && Fields(lines[0]).at("role") == "t");
    run.Died(Player(Bot), 40000);  // dead in the cast, to something else
    run.Died(Player(P1), 45600);   // the blow's kill
    lines = run.SkullcrackerLanded({ { P1, false, 3.0, false }, { P2, true, 2.5, true }, { Bot, false, 30.0, false },
                                     { P3, true, 20.0, false }, { P4, true, 15.0, true } },
                                   12.0, 45600);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_skull_landed instance=77 pull=1 cast=1 at_ms=45000 alive=4 "
                                             "in_reach=2 rooted_in_reach=2 free_out=1 rooted_out=1 hits=2 killed=1 "
                                             "killed_t=0 killed_h=0 killed_d=1 died_in_cast=1" });
    // The next cast counts its own deaths, and its own hits: none.
    run.SkullcrackerBegins(0, 3, 0, 0, 1, 68600);
    run.Died(Player(P3), 70000);
    lines = run.SkullcrackerLanded({ { P1, false, 3.0, false }, { P2, true, 30.0, false }, { P3, false, 20.0, false },
                                     { Bot, false, 30.0, false }, { P4, true, 15.0, true } },
                                   12.0, 80600);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_skull_landed instance=77 pull=1 cast=2 at_ms=80000 alive=2 "
                                             "in_reach=0 rooted_in_reach=0 free_out=1 rooted_out=1 hits=0 killed=0 "
                                             "killed_t=0 killed_h=0 killed_d=0 died_in_cast=1" });
    run.SkullcrackerBegins(0, 2, 0, 0, 0, 103600);  // the wipe cuts it short
    lines = run.Tick(With(Boss::Romogg, Fail), 0, false, 110000);
    CHECK(lines.size() > 1 && Fields(lines.back()).at("skull_begun") == "3" &&
          Fields(lines.back()).at("skull_landed") == "2" && Fields(lines.back()).at("skull_hits") == "2");
}

DOJO_TEST(BrcRunTakesEachBotsFirstRomoggPlan)
{
    // 0006 reports a bot's first chain and Skullcracker plan, from and to the same.
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.PlanChanged(P1, PlanSkull, Plan::Stay, Plan::Stay, 2000);
    run.PlanChanged(P2, PlanSkull, Plan::Stuck, Plan::Stuck, 2000);
    run.PlanChanged(Bot, PlanChain, Plan::Go, Plan::Go, 2000);
    run.SkullcrackerBegins(0, 3, 3, 1, 3, 34000);
    std::vector<std::string> lines = run.SkullHit(P1, Role::Dps, 3.0, false, 1, 2, 3, 46000);
    CHECK(!lines.empty() && Fields(lines[0]).at("plan") == "stay");  // its trigger ran, not during this cast
    lines = run.SkullHit(P2, Role::Tank, 3.0, true, 1, 2, 3, 46000);
    CHECK(!lines.empty() && Fields(lines[0]).at("plan") == "stuck");
    lines = run.SkullHit(Bot, Role::Dps, 3.0, false, 1, 2, 3, 46000);
    CHECK(!lines.empty() && Fields(lines[0]).at("plan") == "none");  // no Skullcracker plan heard: never ran
    lines = run.Tick(With(Boss::Romogg, Fail), 0, false, 40000);
    std::map<std::string, std::string> const romogg = Fields(lines.empty() ? std::string() : lines.back());
    CHECK(romogg.count("chain_bots") && romogg.at("chain_bots") == "1" && romogg.at("run_bots") == "0" &&
          romogg.at("stuck_bots") == "1");
    std::map<std::string, std::string> const mech = Closed(run);
    CHECK_EQ(mech.at("flicker_max_10s"), std::string("0"));
}

DOJO_TEST(BrcRunKeepsRomoggsPlansOutOfTheFlickerAndTheReleasedTanks)
{
    Run run(Instance);
    for (uint64_t at : { 1000, 2000, 3000, 4000 })
    {
        run.PlanChanged(Bot, PlanSkull, Plan::Go, Plan::Stuck, at);
        run.PlanChanged(Bot, PlanSkull, Plan::Stuck, Plan::Go, at + 500);
        run.PlanChanged(P1, PlanChain, Plan::Go, Plan::Stuck, at);
    }
    std::map<std::string, std::string> const mech = Closed(run);
    CHECK_EQ(mech.at("flicker_max_10s"), std::string("0"));
    CHECK_EQ(mech.at("tank_released"), std::string("0"));
}

// Round 2 (PM ruling 2026-12-23): the killing-blow line. A member's death names what killed it and how: the killer the
// core passed to the death, the blow (the last hit that landed: melee, spell or dot from the hook that came before its
// damage, for the same attacker), and the 5 s of damage and healing before it.
DOJO_TEST(BrcFormatsADeathLine)
{
    CHECK_EQ(FormatDeath({ 77, 2, Boss::Romogg, 34500, 1001, Role::Tank, 39665u, BlowKind::Melee, 0, 12000, 3500,
                           { { "39665/melee", 30000 }, { "39665/spell:75272", 8000 } }, 0, 6000, 4 }),
             std::string("dojo_brc_death instance=77 pull=2 boss=romogg at_ms=34500 player=1001 role=t killer=39665 "
                         "blow=melee blow_dmg=12000 overkill=3500 taken5=39665/melee=30000,39665/spell:75272=8000 "
                         "heal5=6000 alive=4"));
    CHECK_EQ(FormatDeath({ 77, 0, std::nullopt, std::nullopt, 1002, Role::Dps, std::nullopt, BlowKind::None, 0, 0, 0,
                           {}, 0, 0, 0 }),
             std::string("dojo_brc_death instance=77 pull=0 boss=none at_ms=-1 player=1002 role=d killer=none "
                         "blow=none blow_dmg=0 overkill=0 taken5=none heal5=0 alive=0"));
    CHECK_EQ(FormatDeath({ 77, 1, Boss::Corla, 9000, 1003, Role::Healer, 0u, BlowKind::Dot, 75571, 900, 0,
                           { { "player/dot:75571", 900 } }, 250, 0, 3 }),
             std::string("dojo_brc_death instance=77 pull=1 boss=corla at_ms=9000 player=1003 role=h "
                         "killer=player blow=dot:75571 blow_dmg=900 overkill=0 taken5=player/dot:75571=900,other=250 "
                         "heal5=0 alive=3"));
    CHECK_EQ(Fields(FormatDeath({ 77, 1, Boss::Karsh, 1, 1001, Role::Dps, 39698u, BlowKind::Spell, 75851, 1, 0, {}, 0,
                                  0, 0 }))
                 .at("blow"),
             std::string("spell:75851"));
    // Review M2 on #722: a missing attacker is none, in taken5 as in killer; env is the member itself.
    CHECK_EQ(Fields(FormatDeath({ 77, 1, Boss::Corla, 1, 1001, Role::Dps, FiledNobody, BlowKind::Dot, 76524, 1, 0, {},
                                  0, 0, 0 }))
                 .at("killer"),
             std::string("none"));
}

DOJO_TEST(BrcFilesAHitUnderItsCreatureOwner)
{
    CHECK_EQ(FiledUnder(39665, std::nullopt), 39665u);
    CHECK_EQ(FiledUnder(50284, 39679u), 39679u);  // a pet, totem or guardian of a creature: its owner's
    CHECK_EQ(FiledUnder(0, std::nullopt), 0u);    // a player
    CHECK_EQ(FiledUnder(510, 0u), 0u);            // a player's pet: the player's
}

DOJO_TEST(BrcRunWritesEachMemberDeathWithItsKillingBlowAndLastFiveSeconds)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.Damaged(P1, RomoggGuid, Id::Romogg, 900, 50000, 2000);  // over 5 s before the death: left out
    run.Healed(P1, 700, 20000);                                  // likewise
    run.PreHit(P1, RomoggGuid, BlowKind::Melee, 0, 28000);
    run.Damaged(P1, RomoggGuid, Id::Romogg, 10000, 50000, 28000);  // exactly 5 s before: in
    run.PreHit(P1, K, BlowKind::Spell, 75272, 30000);               // another attacker's: never Rom'ogg's
    run.Damaged(P1, RomoggGuid, Id::Romogg, 2000, 40000, 30000);   // no hook of his own came first: none
    run.PreHit(P1, RomoggGuid, BlowKind::Spell, 75272, 31000);
    run.Damaged(P1, RomoggGuid, Id::Romogg, 8000, 38000, 31000);
    run.PreHit(P1, Z1, BlowKind::Dot, 75571, 31500);
    run.Damaged(P1, Z1, Id::Zealot, 500, 30000, 31500);
    run.Healed(P1, 5000, 31500);
    run.PreHit(P1, RomoggGuid, BlowKind::Melee, 0, 33000);
    run.Damaged(P1, RomoggGuid, Id::Romogg, 40000, 37000, 33000);  // the killing blow, 3000 over
    std::vector<std::string> lines = run.MemberDied(P1, Role::Tank, Id::Romogg, 4, 33000);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_death instance=77 pull=1 boss=romogg at_ms=32000 player=1001 "
                                             "role=t killer=39665 blow=melee blow_dmg=40000 overkill=3000 "
                                             "taken5=39665/melee=50000,39665/spell:75272=8000,39665/none=2000,"
                                             "50284/dot:75571=500 heal5=5000 alive=4" });
}

DOJO_TEST(BrcDeathLineKeepsTheTopFourSourcesThenTheRest)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    uint32_t spell = 1;
    for (uint32_t damage : { 100, 600, 300, 500, 200, 400 })
    {
        run.PreHit(P1, K, BlowKind::Spell, spell, 1000 + spell);
        run.Damaged(P1, K, Id::Karsh, damage, 100000, 1000 + spell);
        ++spell;
    }
    std::vector<std::string> const lines = run.MemberDied(P1, Role::Dps, 0, 2, 2000);
    CHECK(!lines.empty());
    std::map<std::string, std::string> const f = Fields(lines.empty() ? std::string() : lines[0]);
    CHECK_EQ(f.at("taken5"), std::string("39698/spell:2=600,39698/spell:4=500,39698/spell:6=400,39698/spell:3=300,"
                                         "other=300"));
    CHECK_EQ(f.at("pull"), std::string("0"));  // no pull open: no boss and no pull time
    CHECK_EQ(f.at("boss"), std::string("none"));
    CHECK_EQ(f.at("at_ms"), std::string("-1"));
    CHECK_EQ(f.at("killer"), std::string("player"));
    CHECK_EQ(f.at("blow"), std::string("spell:6"));
    CHECK_EQ(f.at("overkill"), std::string("0"));
}

DOJO_TEST(BrcDeathLineStartsAfreshAfterARez)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.PreHit(P1, K, BlowKind::Melee, 0, 1000);
    run.Damaged(P1, K, Id::Karsh, 9000, 5000, 1000);
    run.MemberDied(P1, Role::Dps, Id::Karsh, 4, 1000);
    std::vector<std::string> const lines = run.MemberDied(P1, Role::Dps, std::nullopt, 3, 3000);  // a fall, rezzed
    CHECK(!lines.empty());
    std::map<std::string, std::string> const f = Fields(lines.empty() ? std::string() : lines[0]);
    CHECK_EQ(f.at("taken5"), std::string("none"));
    CHECK_EQ(f.at("blow"), std::string("none"));
    CHECK_EQ(f.at("killer"), std::string("none"));
    CHECK_EQ(f.at("blow_dmg"), std::string("0"));
}

// Lava, a fall and other harm with no attacker but the victim itself are filed as env, never as a player's.
DOJO_TEST(BrcDeathLineFilesHarmWithoutAnAttackerAsEnv)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    run.Damaged(P1, P1, FiledEnvironment, 6000, 4000, 9000);
    std::vector<std::string> const lines = run.MemberDied(P1, Role::Dps, FiledEnvironment, 3, 9000);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_death instance=77 pull=1 boss=karsh at_ms=8000 player=1001 "
                                             "role=d killer=env blow=none blow_dmg=6000 overkill=2000 "
                                             "taken5=env/none=6000 heal5=0 alive=3" });
}

DOJO_TEST(BrcHealTickLeavesNoBlowForALaterEnvironmentalHit)
{
    // The core runs the periodic damage hook for heal ticks too (HandlePeriodicHealAurasTick), and lava or a fall comes
    // from the member itself: the same pair as its own HoT. Its heal's OnHeal comes straight after, on every heal path
    // and in the same order, a full overheal (gain 0) included, so the pair's tag goes there. Each case lands in the
    // tick's own ms, so only the heal can have dropped the tag.
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    run.PreHit(P1, P1, BlowKind::Dot, 774, 9000);  // its own Rejuvenation, fully overhealed: no Healed follows
    run.HealLanded(P1, P1);
    run.Damaged(P1, P1, FiledEnvironment, 6000, 4000, 9000);
    std::vector<std::string> lines = run.MemberDied(P1, Role::Dps, FiledEnvironment, 3, 9000);
    std::map<std::string, std::string> f = Fields(lines.empty() ? std::string() : lines[0]);
    CHECK_EQ(f.at("blow"), std::string("none"));
    CHECK_EQ(f.at("taken5"), std::string("env/none=6000"));
    // Another member's HoT on it: that pair's tag goes the same way.
    run.PreHit(P2, Bot, BlowKind::Dot, 774, 10000);
    run.HealLanded(P2, Bot);
    run.Damaged(P2, Bot, 0, 500, 300, 10000);  // a hook-less hit from that member (a damage shield)
    lines = run.MemberDied(P2, Role::Dps, 0u, 2, 10000);
    CHECK_EQ(Fields(lines.empty() ? std::string() : lines[0]).at("blow"), std::string("none"));
    // A heal takes only its own pair's tag: Karsh's blow, hooked in the same ms, is still his.
    run.PreHit(P2, K, BlowKind::Melee, 0, 12000);
    run.HealLanded(P2, Bot);
    run.Damaged(P2, K, Id::Karsh, 9000, 5000, 12000);
    lines = run.MemberDied(P2, Role::Dps, Id::Karsh, 2, 12000);
    CHECK_EQ(Fields(lines.empty() ? std::string() : lines[0]).at("blow"), std::string("melee"));
}

// A hook's tag is taken only by damage in its own game-time ms (set once per world tick, so a hook and its damage share
// it). A melee swing hooks before its roll, so a miss, dodge or parry leaves a tag; so does a fully absorbed hit, which
// reaches no OnDamage. A later hook-less hit from the same attacker (a damage shield, an instakill) never takes it.
DOJO_TEST(BrcStaleTagsNeverNameALaterBlow)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.PreHit(P1, K, BlowKind::Melee, 0, 1000);      // missed
    run.Damaged(P1, K, Id::Karsh, 300, 5000, 2000);    // his damage shield, a tick later
    std::vector<std::string> lines = run.MemberDied(P1, Role::Tank, Id::Karsh, 4, 2000);
    CHECK_EQ(Fields(lines.empty() ? std::string() : lines[0]).at("blow"), std::string("none"));
    run.PreHit(P2, K, BlowKind::Spell, 75851, 3000);   // fully absorbed: no damage came
    run.Damaged(P2, K, Id::Karsh, 9000, 4000, 4000);   // an instakill, hook-less
    lines = run.MemberDied(P2, Role::Dps, Id::Karsh, 3, 4000);
    CHECK_EQ(Fields(lines.empty() ? std::string() : lines[0]).at("blow"), std::string("none"));
    run.PreHit(Bot, K, BlowKind::Spell, 75851, 5000);  // the control: in its own ms, it is the blow
    run.Damaged(Bot, K, Id::Karsh, 9000, 4000, 5000);
    lines = run.MemberDied(Bot, Role::Dps, Id::Karsh, 2, 5000);
    CHECK_EQ(Fields(lines.empty() ? std::string() : lines[0]).at("blow"), std::string("spell:75851"));
}

// Review P1 on #722: a melee hit with two damage schools runs its hook once per part while its damage is worked out,
// then deals each part in turn, all in its own ms. The second part, the killing one here, is still the melee blow.
DOJO_TEST(BrcTwoSchoolMeleeKeepsItsBlowOnTheSecondPart)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.PreHit(P1, K, BlowKind::Melee, 0, 1000);      // the first part's hook
    run.PreHit(P1, K, BlowKind::Melee, 0, 1000);      // the second's
    run.Damaged(P1, K, Id::Karsh, 3000, 5000, 1000);  // the first part dealt
    run.Damaged(P1, K, Id::Karsh, 2500, 2000, 1000);  // the second, which kills
    std::vector<std::string> const lines = run.MemberDied(P1, Role::Tank, Id::Karsh, 4, 1000);
    std::map<std::string, std::string> const f = Fields(lines.empty() ? std::string() : lines[0]);
    CHECK_EQ(f.at("blow"), std::string("melee"));
    CHECK_EQ(f.at("blow_dmg"), std::string("2500"));
    CHECK_EQ(f.at("overkill"), std::string("500"));
}

// Review M2 on #722: harm with no attacker at all (a DoT outliving its caster) is none in taken5, as killer says.
DOJO_TEST(BrcDeathLineFilesAMissingAttackerAsNone)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.PreHit(P1, 0, BlowKind::Dot, 76524, 9000);
    run.Damaged(P1, 0, FiledNobody, 2000, 1000, 9000);
    std::vector<std::string> const lines = run.MemberDied(P1, Role::Dps, std::nullopt, 3, 9000);
    std::map<std::string, std::string> const f = Fields(lines.empty() ? std::string() : lines[0]);
    CHECK_EQ(f.at("killer"), std::string("none"));
    CHECK_EQ(f.at("taken5"), std::string("none/dot:76524=2000"));
    CHECK_EQ(f.at("player"), std::string("1001"));
}

// Round 2 (PM ruling 2026-12-23): the later bosses' counters, diagnostic only. Each counts in its own boss's open pull
// only and gives that pull's line as it ends, after its fight line.
DOJO_TEST(BrcRunCountsBeautysHitsInHerPullOnly)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    auto const hers = [&run] {
        run.LaterSpellHit(Id::MagmaBlast, P1, Role::Dps, P2, 3000);     // the Spit's target's magma on another member
        run.LaterSpellHit(Id::MagmaBlast, P1, Role::Healer, Bot, 3000);
        run.LaterSpellHit(Id::MagmaBlast, P1, Role::Tank, P1, 3000);    // on its own target: no splash
        run.MemberAura(Id::TerrifyingRoar, Role::Tank, 1);
        run.MemberAura(Id::TerrifyingRoar, Role::Dps, 1);
        run.LaterSpellHit(Id::BerserkerCharge, K, Role::Dps, P2, 5000);
        run.LaterSpellHit(Id::BerserkerCharge, K, Role::Healer, Bot, 5000);
        run.LaterSpellHit(Id::BerserkerCharge, K, Role::Dps, P2, 5000);
        run.LaterSpellHit(Id::PupBreath, Z1, Role::Tank, P1, 2550);
        run.LaterSpellHit(Id::PupBreath, Z1, Role::Tank, P1, 2550);
        run.LaterSpellHit(Id::PupBreath, Z1, Role::Dps, P2, 2550);      // not on the tank
    };
    hers();  // no pull open
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    hers();  // Karsh's pull
    std::vector<std::string> lines = run.Tick(With(Boss::Karsh, Fail), 0, false, 2000);
    for (std::string const& line : lines)
        CHECK(line.rfind("dojo_brc_beauty", 0) != 0);
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 3000);
    hers();
    lines = run.Tick(With(Boss::Beauty, Fail), 0, false, 9000);
    CHECK(lines.size() == 2 && lines[0].rfind("dojo_brc_fight", 0) == 0);
    CHECK(!lines.empty() && lines.back() == "dojo_brc_beauty instance=77 pull=1 splash_hits=2 roar_fears=2 "
                                            "roar_fears_t=1 charge_t=0 charge_h=1 charge_d=2 breath_tank_raw=5100");
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 10000);  // a new pull starts afresh
    lines = run.Tick(With(Boss::Beauty, Done), 0, false, 11000);
    CHECK(!lines.empty() && lines.back() == "dojo_brc_beauty instance=77 pull=2 splash_hits=0 roar_fears=0 "
                                            "roar_fears_t=0 charge_t=0 charge_h=0 charge_d=0 breath_tank_raw=0");
    hers();  // after her pull: no pull of hers open, so the close writes no line of hers
    for (std::string const& line : run.Close(20000))
        CHECK(line.rfind("dojo_brc_beauty", 0) != 0);
}

DOJO_TEST(BrcRunCountsObsidiusShadowsInHisPullOnly)
{
    constexpr uint64_t S1 = 3001, S2 = 3002, Pet = 3003;
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    auto const his = [&run](uint64_t at) {
        // Twitchy (review I2 on #722): hits with damage, one per attacker, shadow and game-time ms, since a player's
        // swing works out two damage parts.
        run.ShadowStruck(P1, S1, Role::Dps, at);
        run.ShadowStruck(P1, S1, Role::Dps, at);       // the same swing's second part: one hit
        run.ShadowStruck(P1, S2, Role::Dps, at);       // another shadow
        run.ShadowStruck(Pet, S1, Role::Dps, at);      // its pet, under its owner's role: another attacker
        run.ShadowStruck(P2, S1, Role::Tank, at);
        run.ShadowStruck(P1, S1, Role::Dps, at + 50);  // its next hit, a tick later
        // Each Veil applied or stacked is one landed shadow hit (76190 procs it on every hit): shadow_melee.
        run.MemberAura(Id::CrepuscularVeil, Role::Tank, 3);
        run.MemberAura(Id::CrepuscularVeil, Role::Tank, 4);
        run.MemberAura(Id::CrepuscularVeil, Role::Tank, 1);  // a fresh stack after it ran out: the most stands
        run.MemberAura(Id::CrepuscularVeil, Role::Dps, 2);
        run.ShadowVictims({ Role::Healer, std::nullopt }, at);
    };
    his(500);  // no pull open
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 600);
    his(700);  // another boss's pull
    run.Tick(With(Boss::Karsh, Fail), 0, false, 800);
    run.Tick(With(Boss::Obsidius, InProgress), 0, false, 1000);
    run.ShadowVictims({ std::nullopt, std::nullopt }, 1000);  // no victim yet: not the engage's reading
    his(2000);                                                 // the engage's: the first with a victim
    run.ShadowVictims({ Role::Dps, Role::Dps }, 3000);
    run.Cast(Id::Obsidius, Id::Transformation, 10000);
    run.ShadowVictims({ Role::Tank, Role::Tank }, 15000);      // under 6 s after it
    run.ShadowVictims({ Role::Dps, std::nullopt }, 16000);     // the first 6 s after it
    run.ShadowVictims({ Role::Healer, Role::Healer }, 17000);
    std::vector<std::string> lines = run.Tick(With(Boss::Obsidius, Fail), 0, false, 20000);
    CHECK(!lines.empty() && lines.back() == "dojo_brc_obsidius instance=77 pull=1 twitchy_t=1 twitchy_h=0 twitchy_d=4 "
                                            "veil_max_t=4 veil_max_h=0 veil_max_d=2 shadow_melee=4 "
                                            "shadows_engage=h,- shadows_t1=d,- shadows_t2=none");
    his(21000);  // after it
    lines = run.Close(30000);
    for (std::string const& line : lines)
        CHECK(line.rfind("dojo_brc_obsidius", 0) != 0);
}

// Review M4 on #722: a reading after a Transformation with no live shadow in reach is none, never an empty field.
DOJO_TEST(BrcRunWritesNoneForAShadowReadingWithNoShadows)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Obsidius, InProgress), 0, false, 1000);
    run.ShadowVictims({ Role::Tank }, 2000);
    run.Cast(Id::Obsidius, Id::Transformation, 10000);
    run.ShadowVictims({}, 16000);
    std::vector<std::string> const lines = run.Tick(With(Boss::Obsidius, Fail), 0, false, 20000);
    CHECK(!lines.empty() && Fields(lines.back()).at("shadows_t1") == "none");
}

// Review M1 on #722: each boss's counters are its own pull's, even while another boss's pull overlaps it, and each
// line comes at its own pull's end; a death in the overlap is filed under the pull engaged last.
DOJO_TEST(BrcRunKeepsEachBossCountersWhenPullsOverlap)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 1000);
    run.LaterSpellHit(Id::BerserkerCharge, K, Role::Dps, P2, 5000);
    States both = With(Boss::Beauty, InProgress);
    both[static_cast<std::size_t>(Boss::Karsh)] = InProgress;
    run.Tick(both, 0, false, 2000);  // Karsh engages with her pull still open
    run.LaterSpellHit(Id::HeatWave, K, Role::Dps, P2, 900);
    run.LaterSpellHit(Id::BerserkerCharge, K, Role::Healer, Bot, 5000);
    std::vector<std::string> lines = run.MemberDied(P1, Role::Dps, Id::Karsh, 3, 2500);
    CHECK(!lines.empty() && Fields(lines[0]).at("boss") == "karsh" && Fields(lines[0]).at("at_ms") == "500");
    States karshOnly = With(Boss::Karsh, InProgress);
    karshOnly[static_cast<std::size_t>(Boss::Beauty)] = Fail;
    lines = run.Tick(karshOnly, 0, false, 3000);  // her pull ends first, with its own line
    CHECK(!lines.empty() && lines.back() == "dojo_brc_beauty instance=77 pull=1 splash_hits=0 roar_fears=0 "
                                            "roar_fears_t=0 charge_t=0 charge_h=1 charge_d=1 breath_tank_raw=0");
    lines = run.MemberDied(P2, Role::Dps, Id::Karsh, 2, 3500);
    CHECK(!lines.empty() && Fields(lines[0]).at("boss") == "karsh");
    lines = run.Tick(With(Boss::Karsh, Fail), 0, false, 4000);
    CHECK(!lines.empty() && lines.back() == "dojo_brc_karsh instance=77 pull=1 heatwave_hits=1 heatwave_nontank=1 "
                                            "reheat_stacks=none");
}

// Review M7 on #722: the observer checks a spell or aura against these before it takes the lock or a role.
DOJO_TEST(BrcCountsOnlyTheLaterBossesOwnSpellsAndAuras)
{
    for (uint32_t spell : { Id::MagmaBlast, Id::BerserkerCharge, Id::PupBreath, Id::HeatWave })
        CHECK(CountsLaterSpell(spell));
    for (uint32_t spell : { Id::Skullcracker, Id::TerrifyingRoar, Id::CrepuscularVeil, 774u })
        CHECK(!CountsLaterSpell(spell));
    for (uint32_t spell : { Id::TerrifyingRoar, Id::CrepuscularVeil })
        CHECK(CountsMemberAura(spell));
    for (uint32_t spell : { Id::MagmaBlast, Id::SuperheatedArmour, 774u })
        CHECK(!CountsMemberAura(spell));
}

DOJO_TEST(BrcRunCountsKarshsHeatInHisPullOnly)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.AuraApplied(Creature(K, Id::Karsh), Id::SuperheatedArmour, 1, {}, 500);  // no pull open
    run.LaterSpellHit(Id::HeatWave, K, Role::Dps, P2, 900);
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 600);
    run.AuraApplied(Creature(K, Id::Karsh), Id::SuperheatedArmour, 2, {}, 700);  // another boss's pull
    run.LaterSpellHit(Id::HeatWave, K, Role::Dps, P2, 900);
    run.Tick(With(Boss::Beauty, Fail), 0, false, 800);
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    for (uint32_t stacks = 1; stacks <= 3; ++stacks)  // a reheat, one stack a second
        run.AuraApplied(Creature(K, Id::Karsh), Id::SuperheatedArmour, stacks, {}, 1000 + stacks * 1000);
    run.LaterSpellHit(Id::HeatWave, K, Role::Dps, P2, 900);
    run.LaterSpellHit(Id::HeatWave, K, Role::Healer, Bot, 900);
    run.LaterSpellHit(Id::HeatWave, K, Role::Tank, P1, 900);  // the tank: counted in hits only
    for (uint32_t stacks = 4; stacks <= 5; ++stacks)  // the next, after a gap
        run.AuraApplied(Creature(K, Id::Karsh), Id::SuperheatedArmour, stacks, {}, 10000 + stacks * 1000);
    run.AuraApplied(Creature(Z1, Id::Zealot), Id::SuperheatedArmour, 9, {}, 15500);  // never his
    std::vector<std::string> const lines = run.Close(20000);  // his pull still open: lost, with its line
    bool seen = false;
    for (std::size_t i = 0; i < lines.size(); ++i)
        if (lines[i].rfind("dojo_brc_karsh", 0) == 0)
        {
            seen = true;
            CHECK(i > 0 && lines[i - 1].rfind("dojo_brc_fight", 0) == 0);
            CHECK_EQ(lines[i], std::string("dojo_brc_karsh instance=77 pull=1 heatwave_hits=3 heatwave_nontank=2 "
                                           "reheat_stacks=3,5"));
        }
    CHECK(seen);
    // After his pull: nothing more is counted, and the close writes no second line of his.
    Run after(Instance);
    after.Tick(Quiet(), 0, false, 0);
    after.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    after.LaterSpellHit(Id::HeatWave, K, Role::Dps, P2, 900);
    std::vector<std::string> const ended = after.Tick(With(Boss::Karsh, Fail), 0, false, 5000);
    CHECK(!ended.empty() && Fields(ended.back()).at("heatwave_hits") == "1");
    after.LaterSpellHit(Id::HeatWave, K, Role::Dps, P2, 900);
    for (std::string const& line : after.Close(9000))
        CHECK(line.rfind("dojo_brc_karsh", 0) != 0);
}
