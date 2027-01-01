// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Blackrock Caverns observer's pure parts: its lines (the shared fixture tests/fixtures/brc_lines.jsonl, which
// dojo/tests/test_brc_lines_golden.py reads back through the judge), the C5 flicker window and the pull tracker.

#include "DojoBrc.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <fstream>
#include <limits>
#include <map>
#include <optional>
#include <sstream>
#include <string>
#include <vector>

using namespace Dojo::Brc;

namespace
{
std::vector<nlohmann::json> LoadCases(std::string const& file = "brc_lines.jsonl")
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/" + file, std::ios::binary);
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
        bool shared = false;  // a plan counter the fixture gives as null is na, and so are the other three
        mech.corlaKilled = !f.at("dark_command_casts").is_null();
        for (std::size_t i = 0; i < MechNames.size(); ++i)
            if (nlohmann::json const& value = f.at(MechNames[i]); static_cast<MechId>(i) == MechId::DarkCommandCasts)
                mech.values[i] = value.is_null() ? 0u : value.get<uint32_t>();
            else if (value.is_null())
                shared = true;
            else
                mech.values[i] = value.get<uint32_t>();
        return FormatMech(f.at("instance").get<uint32_t>(), mech, shared);
    }
    if (kind == "pool")
        return FormatPool({ f.at("instance").get<uint32_t>(), f.at("pool").get<uint32_t>(), f.at("spawned").get<uint32_t>(), f.at("limit").get<uint32_t>(),
                            f.at("entries").get<std::vector<uint32_t>>() });
    if (kind == "flat")
        return FormatFlat(f.at("spell").get<uint32_t>(), f.at("amount").get<int32_t>());
    if (kind == "beam")
        return FormatBeam({ f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(), f.at("member").get<uint64_t>(),
                            f.at("post") == 1, f.at("stacks").get<uint32_t>(), f.at("left_ms").get<uint64_t>(),
                            f.at("ended") == "back" ? std::optional<uint64_t>(f.at("back_ms").get<uint64_t>()) : std::nullopt,
                            f.at("died") == 1, f.at("feared") == 1 });
    if (kind == "wipe" || kind == "restart")
        return FormatWipeStim(kind == "restart", f.at("obsidius_attackable") == 1, f.at("engaged") == 1,
                              f.at("forced").get<uint32_t>());
    if (kind == "quickkill")
        return FormatQuickKillStim(BossOf(f.at("boss")), f.at("auras_left").get<uint32_t>());
    if (kind == "puppy")
        return FormatPuppyStim(f.at("beauty_out") == 1, f.at("pulls").get<uint32_t>());
    if (kind == "xp")
        return FormatXpStim({ f.at("member").get<uint32_t>(), f.at("level").get<uint32_t>(), f.at("gained").get<uint32_t>(),
                              f.at("gained5").is_null() ? std::nullopt : std::optional<uint32_t>(f.at("gained5").get<uint32_t>()),
                              f.at("needed").get<uint32_t>(), f.at("dead_kills").get<uint32_t>(),
                              f.at("paying_kills").get<uint32_t>() });
    return "unknown kind " + kind;
}
}  // namespace

DOJO_TEST(BrcLinesMatchTheSharedFixture)
{
    std::vector<nlohmann::json> const cases = LoadCases();
    CHECK_EQ(cases.size(), std::size_t(18));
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
    watch.Observe(States{ InProgress, Special, Special, NotStarted, NotStarted });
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

// An encounter is to be decided until a creature of its loads, and nobody can have pulled one that has not: in progress
// at the next reading, it was pulled between the two.
DOJO_TEST(BrcBossWatchSeesThePullOfABossNotLoadedAtItsFirstReading)
{
    BossWatch watch;
    CHECK(watch.Observe(States{ ToBeDecided, ToBeDecided, ToBeDecided, Done, ToBeDecided }).empty());
    Events got = watch.Observe(States{ InProgress, NotStarted, ToBeDecided, Done, Done });
    CHECK(got == One(Boss::Romogg, BossEvent::Engage));
    got = watch.Observe(States{ Done, InProgress, ToBeDecided, Done, Done });
    Events want = One(Boss::Romogg, BossEvent::Kill);
    want.emplace_back(Boss::Corla, BossEvent::Engage);
    CHECK(got == want);
}

// The shared watch's start, whichever way it gets it: each state a boss can have then, and the next one read.
DOJO_TEST(DungeonBossWatchStartsAlikeFromAnEntryAndFromAReading)
{
    enum class Seat { First };
    using Watch = Dojo::Dungeon::BossWatch<Seat, 1>;
    struct Case
    {
        uint8_t start;
        uint8_t next;
        bool engages;
    };
    for (Case const& c : { Case{ ToBeDecided, InProgress, true }, Case{ ToBeDecided, Done, false },
                           Case{ ToBeDecided, NotStarted, false }, Case{ ToBeDecided, ToBeDecided, false },
                           Case{ NotStarted, InProgress, true }, Case{ Fail, InProgress, true },
                           Case{ InProgress, InProgress, false }, Case{ InProgress, Special, false },
                           Case{ Special, InProgress, false }, Case{ Special, Special, false } })
        for (bool entry : { true, false })
        {
            Watch watch;
            if (entry)
                watch.Start({ c.start });
            else
                CHECK(watch.Observe({ c.start }).empty());
            watch.Start({ Done });  // it has its start: a later one changes nothing
            auto const got = watch.Observe({ c.next });
            CHECK_EQ(got.size(), std::size_t(c.engages ? 1 : 0));
            CHECK(!c.engages || (!got.empty() && got[0].second == BossEvent::Engage));
            if (c.engages)
                continue;
            CHECK(watch.Observe({ NotStarted }).empty());  // no fight it saw begin, so no end; the next one counts
            CHECK_EQ(watch.Observe({ InProgress }).size(), std::size_t(1));
        }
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

// The first line of a tag, else empty.
std::string LineOf(std::vector<std::string> const& lines, std::string const& tag)
{
    for (std::string const& line : lines)
        if (line.rfind(tag + " ", 0) == 0)
            return line;
    return {};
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
    CHECK_EQ(lines.size(), std::size_t(4));
    CHECK(lines.size() == 4 && lines[1] == "dojo_brc_tank instance=77 pull=1 boss=romogg swings=0 swing_pct_s=0.00 "
                                           "spell_pct_s=0.00 other_swing_pct_s=0.00 other_spell_pct_s=0.00 "
                                           "untold_pct_s=1.00");
    CHECK(lines.size() == 4 && lines[2].rfind("dojo_brc_romogg instance=77 pull=1 result=kill ms=10000 ", 0) == 0);
    CHECK(lines.size() == 4 && lines[3] == "dojo_brc_end instance=77 pull=1 boss=romogg result=kill ms=10000 "
                                           "boss_pct=na alive=na raz=0");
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

DOJO_TEST(BrcTankLineNamesEachPart)
{
    CHECK_EQ(FormatTank({ 77, 3, Boss::Corla, 12, 0.5, 0.25, 1.125, 0.004, 1234.5 }),
             std::string("dojo_brc_tank instance=77 pull=3 boss=corla swings=12 swing_pct_s=0.50 spell_pct_s=0.25 "
                         "other_swing_pct_s=1.13 other_spell_pct_s=0.00 untold_pct_s=1234.50"));
}

// What kind of hit it was comes from the hook before its damage, as for the death line.
DOJO_TEST(BrcRunSaysWhatKindOfHitLanded)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    for (BlowKind kind : { BlowKind::Melee, BlowKind::Spell, BlowKind::Dot })
    {
        uint64_t const at = 1000 * static_cast<uint64_t>(kind);
        run.PreHit(P1, K, kind, 75851, at);
        CHECK(run.Damaged(P1, K, Id::Karsh, 900, 50000, at) == kind);
        CHECK(run.Damaged(P1, Z1, Id::Zealot, 900, 50000, at) == BlowKind::None);  // another's hit
        CHECK(run.Damaged(P1, K, Id::Karsh, 900, 50000, at + 1) == BlowKind::None);  // a later one
    }
}

DOJO_TEST(BrcRunSplitsTheTanksLossByWhoseHitItWasAndWhatKind)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.TankDamage(500, 1000, 1000, Boss::Karsh, BlowKind::Melee);  // before the pull: not this fight's
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    run.TankDamage(100, 1000, 1000, Boss::Karsh, BlowKind::Melee);
    run.TankDamage(200, 2000, 2000, Boss::Karsh, BlowKind::Melee);  // of this one's health: 10 % again
    run.TankDamage(900, 50, 1000, Boss::Karsh, BlowKind::Spell);    // up to the health it had: 5 %
    run.TankDamage(20, 1000, 1000, Boss::Karsh, BlowKind::Dot);     // a spell's tick
    run.TankDamage(40, 1000, 1000, std::nullopt, BlowKind::Melee);
    run.TankDamage(30, 1000, 1000, std::nullopt, BlowKind::Spell);
    run.TankDamage(10, 1000, 1000, std::nullopt, BlowKind::Dot);
    run.TankDamage(50, 1000, 1000, std::nullopt, BlowKind::None);
    run.TankDamage(10, 1000, 1000, Boss::Karsh, BlowKind::None);  // nobody said what it was: untold, whoever did it
    run.TankDamage(10, 10, 0, Boss::Karsh, BlowKind::Melee);      // no health to measure it by: in neither line
    std::vector<std::string> lines = run.Tick(With(Boss::Karsh, Fail), 0, false, 11000);
    CHECK_EQ(Fields(LineOf(lines, "dojo_brc_fight"))["tank_loss_pct_s"], std::string("4.10"));
    CHECK_EQ(LineOf(lines, "dojo_brc_tank"),
             std::string("dojo_brc_tank instance=77 pull=1 boss=karsh swings=2 swing_pct_s=2.00 spell_pct_s=0.70 "
                         "other_swing_pct_s=0.40 other_spell_pct_s=0.40 untold_pct_s=0.60"));
    run.TankDamage(500, 1000, 1000, Boss::Karsh, BlowKind::Melee);  // between pulls
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 20000);
    run.TankDamage(100, 1000, 1000, Boss::Karsh, BlowKind::Spell);  // the next pull starts from nothing
    lines = run.Close(22000);                                       // and ends as the party leaves, with its line
    CHECK_EQ(LineOf(lines, "dojo_brc_tank"),
             std::string("dojo_brc_tank instance=77 pull=2 boss=karsh swings=0 swing_pct_s=0.00 spell_pct_s=5.00 "
                         "other_swing_pct_s=0.00 other_spell_pct_s=0.00 untold_pct_s=0.00"));
}

DOJO_TEST(BrcRunFilesABosssSwingAsAnotherssInAnotherBosssPull)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    States both = With(Boss::Beauty, InProgress);
    both[static_cast<std::size_t>(Boss::Karsh)] = InProgress;
    run.Tick(both, 0, false, 1000);
    run.TankDamage(100, 1000, 1000, Boss::Karsh, BlowKind::Melee);
    States karshOnly = With(Boss::Karsh, InProgress);
    karshOnly[static_cast<std::size_t>(Boss::Beauty)] = Done;
    CHECK_EQ(LineOf(run.Tick(karshOnly, 0, false, 11000), "dojo_brc_tank"),
             std::string("dojo_brc_tank instance=77 pull=1 boss=beauty swings=0 swing_pct_s=0.00 spell_pct_s=0.00 "
                         "other_swing_pct_s=1.00 other_spell_pct_s=0.00 untold_pct_s=0.00"));
    karshOnly[static_cast<std::size_t>(Boss::Karsh)] = Done;
    CHECK_EQ(LineOf(run.Tick(karshOnly, 0, false, 21000), "dojo_brc_tank"),
             std::string("dojo_brc_tank instance=77 pull=1 boss=karsh swings=1 swing_pct_s=0.50 spell_pct_s=0.00 "
                         "other_swing_pct_s=0.00 other_spell_pct_s=0.00 untold_pct_s=0.00"));
}

DOJO_TEST(BrcRunHasNoTankLineForAPullThatCostNothing)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    std::vector<std::string> const lines = Pull(run, Boss::Obsidius, 1000, 11000, Done);
    CHECK(!LineOf(lines, "dojo_brc_fight").empty());
    CHECK(LineOf(lines, "dojo_brc_tank").empty());
}

DOJO_TEST(BrcRunLosesAPullStillOpenWhenThePartyLeaves)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 5000);
    std::vector<std::string> const lines = run.Close(8000);
    // Round 2: the open pull's own later-boss line comes with its fight line.
    CHECK_EQ(lines.size(), std::size_t(4));
    std::map<std::string, std::string> const fight = Fields(lines.empty() ? std::string() : lines[0]);
    CHECK_EQ(fight.at("boss"), std::string("karsh"));
    CHECK_EQ(fight.at("result"), std::string("wipe"));
    CHECK_EQ(fight.at("ms"), std::string("3000"));
    CHECK(lines.size() == 4 && lines[1].rfind("dojo_brc_karsh ", 0) == 0);
    CHECK(lines.size() == 4 && lines[2].rfind("dojo_brc_end instance=77 pull=1 boss=karsh result=lost ms=3000 ", 0) == 0);
    CHECK(lines.size() == 4 && lines[3].rfind("dojo_brc_mech ", 0) == 0);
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
        CHECK_EQ(lines.size(), std::size_t(3));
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

namespace
{
// A fresh instance as its first player enters: no boss has loaded.
States Fresh() { return States{ ToBeDecided, ToBeDecided, ToBeDecided, ToBeDecided, ToBeDecided }; }
}  // namespace

DOJO_TEST(BrcRunCountsAPullBegunBeforeItsFirstTick)
{
    for (std::size_t i = 0; i < BossCount; ++i)
    {
        Boss const boss = static_cast<Boss>(i);
        for (States const& entry : { Fresh(), Quiet() })
        {
            Run run(Instance);
            run.Baseline(entry);
            CHECK(LineOf(run.Tick(With(boss, InProgress), 0, false, 1000), "dojo_brc_fight").empty());
            run.TankDamage(50, 1000, 1000);  // 5% of the tank's health, in the pull
            CHECK_EQ(LineOf(run.Tick(With(boss, Done), 0, false, 3000), "dojo_brc_fight"),
                     std::string("dojo_brc_fight boss=") + BossName(boss) +
                         " pull=1 result=kill ms=2000 tank_loss_pct_s=2.50");
        }
    }
}

DOJO_TEST(BrcRunHasNoLineForABossDoneAsItOpened)
{
    Run run(Instance);
    run.Baseline(With(Boss::Romogg, Done));  // a saved instance
    CHECK(run.Tick(With(Boss::Romogg, Done), 0, false, 1000).empty());
    States next = With(Boss::Romogg, Done);
    next[std::size_t(Boss::Corla)] = InProgress;
    CHECK(run.Tick(next, 0, false, 2000).empty());
    next[std::size_t(Boss::Corla)] = Done;
    std::vector<std::string> const lines = run.Tick(next, 0, false, 5000);
    CHECK_EQ(LineOf(lines, "dojo_brc_fight"),
             std::string("dojo_brc_fight boss=corla pull=1 result=kill ms=3000 tank_loss_pct_s=0.00"));
    CHECK(LineOf(lines, "dojo_brc_romogg").empty());
    CHECK_EQ(run.Close(6000).size(), std::size_t(1));
}

DOJO_TEST(BrcRunKeepsItsBaselineAsTheRestOfThePartyEnters)
{
    Run run(Instance);
    run.Baseline(Fresh());
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    run.Baseline(Quiet());  // neither his end nor a new start
    run.Baseline(With(Boss::Karsh, Done));
    CHECK_EQ(LineOf(run.Tick(With(Boss::Karsh, Done), 0, false, 5000), "dojo_brc_fight"),
             std::string("dojo_brc_fight boss=karsh pull=1 result=kill ms=4000 tank_loss_pct_s=0.00"));
}

// Everybody out of the instance and in again: the first run closes with the pull it saw, and the second, opened on a
// boss still in his fight, neither writes that pull again nor misses the next.
DOJO_TEST(BrcRunOpenedAgainWritesEachPullOnce)
{
    Run first(Instance);
    first.Baseline(Fresh());
    first.Tick(With(Boss::Beauty, InProgress), 0, false, 1000);
    CHECK_EQ(LineOf(first.Close(With(Boss::Beauty, InProgress), 0, 4000), "dojo_brc_fight"),
             std::string("dojo_brc_fight boss=beauty pull=1 result=wipe ms=3000 tank_loss_pct_s=0.00"));

    Run second(Instance);
    second.Baseline(With(Boss::Beauty, InProgress));
    CHECK(second.Tick(With(Boss::Beauty, InProgress), 0, false, 6000).empty());
    CHECK(second.Tick(Quiet(), 0, false, 7000).empty());
    CHECK(second.Tick(With(Boss::Beauty, InProgress), 0, false, 8000).empty());
    CHECK_EQ(LineOf(second.Tick(With(Boss::Beauty, Done), 0, false, 10000), "dojo_brc_fight"),
             std::string("dojo_brc_fight boss=beauty pull=1 result=kill ms=2000 tank_loss_pct_s=0.00"));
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

// PM, 2026-12-25: the casts a kick could have stopped, from the pull the kicks come from.
DOJO_TEST(BrcRunCountsTheDarkCommandsBegunInCorlasKillPull)
{
    {
        Run run(Instance);  // one in a wipe, three in the kill, of which one was kicked
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.DarkCommandBegins();
        run.Tick(With(Boss::Corla, Fail), 0, false, 30000);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 40000);
        for (int cast = 0; cast < 3; ++cast)
            run.DarkCommandBegins();
        run.Interrupted(Id::Corla, Id::DarkCommand);
        run.Tick(With(Boss::Corla, Done), 0, false, 120000);
        std::map<std::string, std::string> const mech = Closed(run);
        CHECK_EQ(mech.at("dark_command_casts"), std::string("3"));
        CHECK_EQ(mech.at("dark_command_interrupts"), std::string("1"));
    }
    {
        Run run(Instance);  // dead before her first: none is what was counted
        run.Tick(Quiet(), 0, false, 0);
        Pull(run, Boss::Corla, 1000, 20000, Done);
        CHECK_EQ(Closed(run).at("dark_command_casts"), std::string("0"));
    }
    {
        Run run(Instance);  // no kill of hers: nothing to say, as without her
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.DarkCommandBegins();
        CHECK_EQ(Closed(run).at("dark_command_casts"), std::string("na"));
        Run never(Instance);
        never.Tick(Quiet(), 0, false, 0);
        Pull(never, Boss::Romogg, 1000, 50000, Done);
        CHECK_EQ(Closed(never).at("dark_command_casts"), std::string("na"));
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

// Rule H: raz_stall_near may be 0, so the line says in how many seconds a stall beside Raz could have been seen.
DOJO_TEST(BrcRunCountsTheSecondsABotWasReadBesideRaz)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);  // nobody beside him
    run.BesideRaz();
    run.Tick(Quiet(), 0, false, 1000);
    run.BesideRaz();
    run.Tick(Quiet(), 0, true, 2000);
    run.BesideRaz();
    run.Tick(Quiet(), 0, false, 3000);
    std::map<std::string, std::string> const mech = Closed(run);
    CHECK_EQ(mech.at("raz_near_samples"), std::string("3"));
    CHECK_EQ(mech.at("raz_stall_near"), std::string("1"));

    Run never(Instance);
    never.Tick(Quiet(), 0, false, 0);
    CHECK_EQ(Closed(never).at("raz_near_samples"), std::string("0"));
}

// Rule H, its other half: that the reading finds a stall at all, wherever dungeon-clear had one.
DOJO_TEST(BrcRunCountsEveryStalledSecondOfTheRun)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Stalled();
    run.Tick(Quiet(), 0, false, 1000);
    run.Stalled();
    run.Tick(Quiet(), 0, false, 2000);
    std::map<std::string, std::string> const mech = Closed(run);
    CHECK_EQ(mech.at("stall_samples"), std::string("2"));
    CHECK_EQ(mech.at("raz_stall_near"), std::string("0"));
    CHECK_EQ(mech.at("raz_near_samples"), std::string("0"));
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
        run.AuraApplied(Player(P1), Id::Evolution, 72, {}, 10000, 0, true);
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
        run.AuraApplied(Player(P1), Id::Evolution, 70, {}, 15000, 0, true);
        run.AuraRemoved(Player(P1), Id::Evolution, 70, true, 30000);
        run.Died(Player(P1), 51000);
        run.AuraApplied(Player(P1), Id::Evolution, 1, {}, 90000);  // revived and back in a beam
        std::map<std::string, std::string> const mech = Closed(run, 100000);
        CHECK_EQ(mech.at("beam_left"), std::string("1"));
        CHECK_EQ(mech.at("beam_return_s_max"), std::string("60"));
    }
    {
        Run run(Instance);  // or, dead and never back, to the close
        run.AuraApplied(Player(P1), Id::Evolution, 70, {}, 15000, 0, true);
        run.AuraRemoved(Player(P1), Id::Evolution, 70, true, 30000);
        run.Died(Player(P1), 51000);
        CHECK_EQ(Closed(run, 100000).at("beam_return_s_max"), std::string("70"));
    }
    {
        Run run(Instance);  // so does Corla's end, kill or wipe
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        run.AuraApplied(Player(P2), Id::Evolution, 71, {}, 15000, 0, true);
        run.AuraRemoved(Player(P2), Id::Evolution, 71, true, 30000);
        run.Tick(With(Boss::Corla, Done), 0, false, 35500);
        run.AuraApplied(Player(P2), Id::Evolution, 1, {}, 90000);
        CHECK_EQ(Closed(run, 100000).at("beam_return_s_max"), std::string("6"));
    }
    {
        Run run(Instance);  // and the party leaving
        run.AuraApplied(Player(Bot), Id::Evolution, 75, {}, 25000, 0, true);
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

namespace
{
// One kill's XP for one player, as the core gives it: its rate first, then the amount.
void Pay(Run& run, uint64_t player, uint32_t amount, double rate = 0.28)
{
    run.KillRate(player, rate);
    run.XpGained(player, amount);
}
}  // namespace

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
    Pay(run, A, 200000);
    Pay(run, A, 300000);
    Pay(run, B, 450000, 0.325);        // four alive: 1.3 / 4 of a kill each, not 1.4 / 5
    Pay(run, C, 999);
    Pay(run, E, 5);
    Pay(run, 99, 7);                   // never entered: nobody's
    run.Entered(A, 82, Needed82, 90);  // back in after a level: the first entry stands
    Pay(run, A, 10);
    std::vector<std::string> const lines = run.Close(60000);
    CHECK_EQ(lines.size(), std::size_t(4));
    CHECK_EQ(lines.size() > 0 ? lines[0] : std::string(), std::string("dojo_brc_stim name=xp member=2 level=81 gained=500010 gained5=500010 needed=1523800 dead_kills=0 paying_kills=0"));
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(), std::string("dojo_brc_stim name=xp member=1 level=81 gained=450000 gained5=387692 needed=1523800 dead_kills=0 paying_kills=0"));
    CHECK_EQ(lines.size() > 2 ? lines[2] : std::string(), std::string("dojo_brc_stim name=xp member=3 level=81 gained=0 gained5=0 needed=1523800 dead_kills=0 paying_kills=0"));
    CHECK(lines.size() > 3 && lines[3].rfind("dojo_brc_mech instance=77 ", 0) == 0);  // inside the span: before the mech line
    Pay(run, A, 1);
    CHECK(run.Close(70000).empty());
}

DOJO_TEST(BrcRunCapsAnXpTallyAtTheLargestCount)
{
    Run run(Instance);
    run.Entered(1, 81, 1000, 90);
    Pay(run, 1, 4000000000u);
    Pay(run, 1, 4000000000u);
    std::vector<std::string> const lines = run.Close(0);
    CHECK_EQ(lines.size() > 0 ? lines[0] : std::string(), std::string("dojo_brc_stim name=xp member=1 level=81 gained=4294967295 gained5=4294967295 needed=1000 dead_kills=0 paying_kills=0"));
}

// PM, 2026-12-24: a kill whose rate the core didn't show can't be scaled, so that player's share of five is unread.
DOJO_TEST(BrcRunHasNoShareOfFiveOnceAKillsRateIsUnread)
{
    Run run(Instance);
    for (uint64_t player = 1; player <= 3; ++player)
        run.Entered(player, 81, 1000, 90);
    Pay(run, 1, 100);
    run.XpGained(1, 100);  // the last kill's rate pays that kill alone
    Pay(run, 1, 100);
    Pay(run, 2, 100, 0.0);
    Pay(run, 3, 100, 0.56);
    std::vector<std::string> const lines = run.Close(0);
    CHECK_EQ(lines.size() > 0 ? lines[0] : std::string(), std::string("dojo_brc_stim name=xp member=1 level=81 gained=300 gained5=na needed=1000 dead_kills=0 paying_kills=0"));
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(), std::string("dojo_brc_stim name=xp member=2 level=81 gained=100 gained5=na needed=1000 dead_kills=0 paying_kills=0"));
    CHECK_EQ(lines.size() > 2 ? lines[2] : std::string(), std::string("dojo_brc_stim name=xp member=3 level=81 gained=100 gained5=50 needed=1000 dead_kills=0 paying_kills=0"));
}

DOJO_TEST(BrcRomoggLinesFormat)
{
    CHECK_EQ(FormatRomogg({ 77, 2, false, 41057, true, 3, 1, 2, 1, 2, 1, 5, 3, 1, 2 }),
             std::string("dojo_brc_romogg instance=77 pull=2 result=wipe ms=41057 clock=cfh helpers=3 helpers_fighting=1 "
                         "chains=2 chains_killed=1 skull_begun=2 skull_landed=1 skull_hits=5 chain_bots=3 run_bots=1 "
                         "stuck_bots=2 danger_yd=13"));
    CHECK_EQ(FormatRomogg({ 77, 1, true, 5, false, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 }),
             std::string("dojo_brc_romogg instance=77 pull=1 result=kill ms=5 clock=tick helpers=0 helpers_fighting=0 "
                         "chains=0 chains_killed=0 skull_begun=0 skull_landed=0 skull_hits=0 chain_bots=0 run_bots=0 "
                         "stuck_bots=0 danger_yd=13"));
    // Round 1's fields follow dmg_h: end_cause is killed at a death whatever the channel said, the channel's cause at
    // its end, and other at the pull's; a reading never taken and a role that never hit it are -1.
    CHECK_EQ(FormatChain({ 77, 1, 2, 30500, 39000, ChainEnd::Death, ChainAnchor::Aura, 3, 2, true, false, 120000, 9000,
                           0, ChannelCause::Interrupted, std::nullopt, std::nullopt, std::nullopt, std::nullopt,
                           std::nullopt, std::nullopt, 0, 0, 0 }),
             std::string("dojo_brc_chain instance=77 pull=1 chain=2 up_ms=30500 end_ms=39000 killed=1 end=death "
                         "anchor=aura dps_alive=3 dps_hit=2 tank_hit=1 heal_hit=0 dmg_d=120000 dmg_t=9000 dmg_h=0 "
                         "end_cause=killed first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0 "
                         "pet_dmg=0 channel_end_ms=-1 cut_by=none"));
    CHECK_EQ(FormatChain({ 77, 1, 1, 0, 52000, ChainEnd::Channel, ChainAnchor::Scan, 0, 0, false, true, 0, 0, 7,
                           ChannelCause::Other, std::nullopt, std::nullopt, std::nullopt, std::nullopt, std::nullopt,
                           std::nullopt, 0, 0, 0 }),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=0 end_ms=52000 killed=0 end=channel "
                         "anchor=scan dps_alive=0 dps_hit=0 tank_hit=0 heal_hit=1 dmg_d=0 dmg_t=0 dmg_h=7 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0 "
                         "pet_dmg=0 channel_end_ms=-1 cut_by=none"));
    CHECK_EQ(FormatChain({ 77, 3, 4, 10, 20, ChainEnd::Pull, ChainAnchor::Late, std::nullopt, 0, false, false, 0, 0,
                           0, ChannelCause::Expired, std::nullopt, std::nullopt, std::nullopt, std::nullopt,
                           std::nullopt, std::nullopt, 0, 0, 0 }),
             std::string("dojo_brc_chain instance=77 pull=3 chain=4 up_ms=10 end_ms=20 killed=0 end=pull anchor=late "
                         "dps_alive=-1 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0 "
                         "pet_dmg=0 channel_end_ms=-1 cut_by=none"));
    CHECK_EQ(FormatChain({ 77, 1, 1, 30000, 38000, ChainEnd::Channel, ChainAnchor::Aura, 3, 1, true, false, 1800, 400,
                           0, ChannelCause::Interrupted, 1000, 2500, std::nullopt, 4, 1, 0, 1, 2, 2 }),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=30000 end_ms=38000 killed=0 end=channel "
                         "anchor=aura dps_alive=3 dps_hit=1 tank_hit=1 heal_hit=0 dmg_d=1800 dmg_t=400 dmg_h=0 "
                         "end_cause=interrupted first_d_ms=1000 first_t_ms=2500 first_h_ms=-1 on_chain=4 melee_far=1 "
                         "no_los=0 heal_breaks=1 ranged_on_chain=2 burst_on_chain=2 "
                         "pet_dmg=0 channel_end_ms=-1 cut_by=none"));
    CHECK_EQ(Fields(FormatChain({ 77, 1, 1, 0, 1, ChainEnd::Channel, ChainAnchor::Aura, 0, 0, false, false, 0, 0, 0,
                                  ChannelCause::Expired, std::nullopt, std::nullopt, 0, std::nullopt, std::nullopt,
                                  std::nullopt, 0, 0, 0 }))
                 .at("end_cause"),
             std::string("channel_end"));
    CHECK_EQ(FormatSkull({ 77, 1, 2, 68000, 1, 5, 4, 3, 5 }),
             std::string("dojo_brc_skull instance=77 pull=1 cast=2 at_ms=68000 chains_up=1 alive=5 in_reach=4 "
                         "rooted_in_reach=3 in_danger=5 danger_yd=13"));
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
                                             "in_reach=4 rooted_in_reach=3 in_danger=5 danger_yd=13" });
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
    CHECK_EQ(lines.size(), std::size_t(7));  // each chain's spill line after his own
    CHECK(!lines.empty() && lines[0].rfind("dojo_brc_fight boss=romogg pull=1 result=wipe ", 0) == 0);
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=32000 end_ms=40000 killed=1 end=death "
                         "anchor=aura dps_alive=3 dps_hit=2 tank_hit=1 heal_hit=0 dmg_d=1700 dmg_t=300 dmg_h=0 "
                         "end_cause=killed first_d_ms=3400 first_t_ms=5400 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0 "
                         "pet_dmg=0 channel_end_ms=-1 cut_by=none"));
    CHECK_EQ(lines.size() > 2 ? lines[2] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=2 up_ms=67000 end_ms=75400 killed=0 end=pull "
                         "anchor=aura dps_alive=2 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0 "
                         "pet_dmg=0 channel_end_ms=-1 cut_by=none"));
    CHECK_EQ(lines.size() > 3 ? lines[3] : std::string(),
             std::string("dojo_brc_romogg instance=77 pull=1 result=wipe ms=75000 clock=cfh helpers=3 helpers_fighting=1 "
                         "chains=2 chains_killed=1 skull_begun=2 skull_landed=1 skull_hits=2 chain_bots=1 run_bots=1 "
                         "stuck_bots=1 danger_yd=13"));

    // The next pull starts afresh, its clock at the tick when no Call for Help came.
    lines = Pull(run, Boss::Romogg, 90000, 130000, Done);
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(),
             std::string("dojo_brc_romogg instance=77 pull=2 result=kill ms=40000 clock=tick helpers=0 helpers_fighting=0 "
                         "chains=0 chains_killed=0 skull_begun=0 skull_landed=0 skull_hits=0 chain_bots=0 run_bots=0 "
                         "stuck_bots=0 danger_yd=13"));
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
    CHECK_EQ(lines.size(), std::size_t(6));
    CHECK(lines.size() == 6 && lines[0].rfind("dojo_brc_fight boss=romogg pull=1 result=wipe ", 0) == 0);
    CHECK_EQ(lines.size() == 6 ? lines[1] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=30000 end_ms=39000 killed=0 end=pull "
                         "anchor=scan dps_alive=0 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0 "
                         "pet_dmg=0 channel_end_ms=-1 cut_by=none"));
    CHECK_EQ(lines.size() == 6 ? lines[2] : std::string(),
             std::string("dojo_brc_romogg instance=77 pull=1 result=wipe ms=39000 clock=tick helpers=0 helpers_fighting=0 "
                         "chains=1 chains_killed=0 skull_begun=0 skull_landed=0 skull_hits=0 chain_bots=0 run_bots=0 "
                         "stuck_bots=0 danger_yd=13"));
    CHECK_EQ(lines.size() == 6 ? lines[3] : std::string(),
             std::string("dojo_brc_spill instance=77 pull=1 chain=1 ms=9000 total=0 early=0 pets=0 by=none"));
    CHECK(lines.size() == 6 && lines[5].rfind("dojo_brc_mech instance=77 ", 0) == 0);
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
    CHECK_EQ(lines.size(), std::size_t(11));  // four chains, a line and a spill line each
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=30400 end_ms=30400 killed=1 end=death "
                         "anchor=late dps_alive=-1 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=killed first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0 "
                         "pet_dmg=0 channel_end_ms=-1 cut_by=none"));
    CHECK_EQ(lines.size() > 2 ? lines[2] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=2 up_ms=65400 end_ms=85400 killed=0 end=channel "
                         "anchor=scan dps_alive=4 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0 "
                         "pet_dmg=0 channel_end_ms=85400 cut_by=none"));
    CHECK_EQ(lines.size() > 3 ? lines[3] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=3 up_ms=100000 end_ms=110000 killed=1 end=death "
                         "anchor=aura dps_alive=1 dps_hit=0 tank_hit=0 heal_hit=0 dmg_d=0 dmg_t=0 dmg_h=0 "
                         "end_cause=killed first_d_ms=-1 first_t_ms=-1 first_h_ms=-1 on_chain=-1 melee_far=-1 "
                         "no_los=-1 heal_breaks=0 ranged_on_chain=0 burst_on_chain=0 "
                         "pet_dmg=0 channel_end_ms=104400 cut_by=none"));
    CHECK_EQ(lines.size() > 4 ? lines[4] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=4 up_ms=114400 end_ms=119400 killed=0 end=pull "
                         "anchor=late dps_alive=-1 dps_hit=0 tank_hit=0 heal_hit=1 dmg_d=0 dmg_t=0 dmg_h=50 "
                         "end_cause=other first_d_ms=-1 first_t_ms=-1 first_h_ms=0 on_chain=-1 melee_far=-1 no_los=-1 "
                         "heal_breaks=0 ranged_on_chain=0 burst_on_chain=0 "
                         "pet_dmg=0 channel_end_ms=-1 cut_by=none"));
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
    CHECK_EQ(lines.size(), std::size_t(13));  // five chains, a line and a spill line each
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(),
             std::string("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=30000 end_ms=38000 killed=0 end=channel "
                         "anchor=aura dps_alive=3 dps_hit=1 tank_hit=1 heal_hit=0 dmg_d=1800 dmg_t=400 dmg_h=0 "
                         "end_cause=interrupted first_d_ms=1000 first_t_ms=2500 first_h_ms=-1 on_chain=4 melee_far=1 "
                         "no_los=0 heal_breaks=1 ranged_on_chain=2 burst_on_chain=2 "
                         "pet_dmg=0 channel_end_ms=38000 cut_by=none"));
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
    std::map<std::string, std::string> const romogg = Fields(LineOf(lines, "dojo_brc_romogg"));
    CHECK(romogg.count("skull_begun") && romogg.at("skull_begun") == "3" && romogg.at("skull_landed") == "2" &&
          romogg.at("skull_hits") == "2");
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
    std::map<std::string, std::string> const romogg = Fields(LineOf(lines, "dojo_brc_romogg"));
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
    CHECK(lines.size() == 3 && lines[0].rfind("dojo_brc_fight", 0) == 0);
    CHECK(LineOf(lines, "dojo_brc_beauty") == "dojo_brc_beauty instance=77 pull=1 splash_hits=2 roar_fears=2 "
                                            "roar_fears_t=1 charge_t=0 charge_h=1 charge_d=2 breath_tank_raw=5100 "
                                            "pups_at_engage=na pups_joined=na pup_deaths_ms=na runty_hit=na");
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 10000);  // a new pull starts afresh
    lines = run.Tick(With(Boss::Beauty, Done), 0, false, 11000);
    CHECK(LineOf(lines, "dojo_brc_beauty") == "dojo_brc_beauty instance=77 pull=2 splash_hits=0 roar_fears=0 "
                                            "roar_fears_t=0 charge_t=0 charge_h=0 charge_d=0 breath_tank_raw=0 "
                                            "pups_at_engage=na pups_joined=na pup_deaths_ms=na runty_hit=na");
    hers();  // after her pull: no pull of hers open, so the close writes no line of hers
    for (std::string const& line : run.Close(20000))
        CHECK(line.rfind("dojo_brc_beauty", 0) != 0);
}

// Beauty's puppies (PM, 2026-12-25): she summons them, so no trash line tells of them.
namespace
{
constexpr uint64_t Lucky = 4001, Spotty = 4002, Buster = 4003;

std::vector<std::string> PupFields(std::vector<std::string> const& lines)
{
    std::map<std::string, std::string> f = Fields(LineOf(lines, "dojo_brc_beauty"));
    return { f["pups_at_engage"], f["pups_joined"], f["pup_deaths_ms"], f["runty_hit"] };
}

using Told = std::vector<std::string>;
}  // namespace

DOJO_TEST(BrcIsPupKnowsTheThreeThatFightBesideHer)
{
    for (uint32_t entry : { 40008u, 40011u, 40013u })
        CHECK(IsPup(entry));
    for (uint32_t entry : { 0u, 39700u, 40015u, 40009u })  // a player, Beauty, Runty, nobody of hers
        CHECK(!IsPup(entry));
}

DOJO_TEST(BrcBeautysLineTellsHerPuppies)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.PupFights(Lucky);  // before her: the reading as she is engaged says who still fights
    run.BossFights(Boss::Beauty, 1200);
    run.PupsAtEngage({ { Lucky, true }, { Spotty, false }, { Buster, false } }, 1200);
    run.PupFights(Lucky);   // told of again: still one
    run.PupFights(Spotty);  // before the tick sees her engage
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 2000);
    run.PupDied(14000);
    run.RuntyHit();
    run.PupDied(20500);
    CHECK_EQ(LineOf(run.Tick(With(Boss::Beauty, Fail), 0, false, 30000), "dojo_brc_beauty"),
             std::string("dojo_brc_beauty instance=77 pull=1 splash_hits=0 roar_fears=0 roar_fears_t=0 charge_t=0 "
                         "charge_h=0 charge_d=0 breath_tank_raw=0 pups_at_engage=3 pups_joined=2 "
                         "pup_deaths_ms=12000,18500 runty_hit=1"));
}

DOJO_TEST(BrcBeautysPuppiesReadAsNoneAre0AndNone)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.PupFights(Lucky);  // pulled alone and killed before her
    run.PupDied(900);
    run.BossFights(Boss::Beauty, 1200);
    run.PupsAtEngage({}, 1200);
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 2000);
    CHECK(PupFields(run.Close(9000)) == (Told{ "0", "0", "none", "0" }));
}

// Rule H: what nobody read is na. A hit that was seen is one all the same.
DOJO_TEST(BrcBeautysPuppiesAreNaWithoutAReadingAsSheIsEngaged)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 1000);
    run.PupFights(Lucky);
    run.PupDied(5000);
    CHECK(PupFields(run.Tick(With(Boss::Beauty, Fail), 0, false, 9000)) == (Told{ "na", "na", "na", "na" }));
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 10000);
    run.RuntyHit();
    CHECK(PupFields(run.Tick(With(Boss::Beauty, Fail), 0, false, 19000)) == (Told{ "na", "na", "na", "1" }));
    run.PupsAtEngage({ { Lucky, true } }, 20000);  // a reading that is no engage's
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 20500);
    CHECK(PupFields(run.Close(29000)) == (Told{ "na", "na", "na", "na" }));
}

DOJO_TEST(BrcBeautysPuppiesStartAfreshWithEachOfHerPulls)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.BossFights(Boss::Beauty, 600);
    run.PupsAtEngage({ { Lucky, true }, { Spotty, true }, { Buster, true } }, 600);
    run.PupDied(700);  // before the tick sees her engage: at 0, as every line of her pull counts
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 1000);
    run.RuntyHit();
    CHECK(PupFields(run.Tick(With(Boss::Beauty, Fail), 0, false, 9000)) == (Told{ "3", "3", "0", "1" }));
    run.PupFights(Spotty);  // between her pulls: a puppy pulled alone, and Runty hit, which may be what calls her
    run.PupDied(20000);
    run.RuntyHit();
    run.BossFights(Boss::Beauty, 30000);
    run.PupsAtEngage({ { Lucky, false }, { Buster, false } }, 30000);
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 30500);
    CHECK(PupFields(run.Tick(With(Boss::Beauty, Done), 0, false, 60000)) == (Told{ "2", "0", "none", "1" }));
}

DOJO_TEST(BrcBeautysPuppiesAreReadAtTheEngageThatStands)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.BossFights(Boss::Beauty, 1000);  // it came to nothing: no tick saw it
    run.PupsAtEngage({ { Lucky, true }, { Spotty, true }, { Buster, true } }, 1000);
    run.PupDied(1500);
    run.BossFights(Boss::Beauty, 4000);
    run.PupsAtEngage({ { Lucky, false }, { Buster, true } }, 4000);
    run.BossFights(Boss::Beauty, 4300);  // the same engage told of again: the first stands
    run.PupsAtEngage({ { Lucky, true } }, 4300);
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 5000);
    run.BossFights(Boss::Beauty, 8000);  // nor does one in her open pull count
    run.PupsAtEngage({}, 8000);
    CHECK(PupFields(run.Tick(With(Boss::Beauty, Fail), 0, false, 9000)) == (Told{ "2", "1", "none", "0" }));
}

// A line for each of her roars (PM, 2026-12-30): was the healer or the tank feared as the two came apart?
DOJO_TEST(BrcEachOfBeautysRoarsTellsWhetherItFearedHerTankAndHealer)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 1000);
    uint64_t nowMs = 5000;
    auto const roar = [&](std::vector<RoarMember> const& members) {
        std::vector<std::string> const lines = run.Roared(members, nowMs += 32000);
        std::map<std::string, std::string> f = Fields(lines.size() == 1 ? lines[0] : std::string());
        return Told{ f["ms"], f["tank"], f["heal"] };
    };
    RoarMember const tank{ Role::Tank, true, false }, healer{ Role::Healer, true, false }, dps{ Role::Dps, true, true };
    RoarMember const fearedTank{ Role::Tank, true, true }, fearedHealer{ Role::Healer, true, true };
    RoarMember const deadTank{ Role::Tank, false, false }, deadHealer{ Role::Healer, false, false };
    CHECK(roar({ fearedTank, healer, dps }) == (Told{ "36000", "1", "0" }));
    CHECK(roar({ tank, fearedHealer, dps }) == (Told{ "68000", "0", "1" }));
    CHECK(roar({ dps, fearedHealer, fearedTank }) == (Told{ "100000", "1", "1" }));
    CHECK(roar({ tank, healer, dps }) == (Told{ "132000", "0", "0" }));  // both resisted: a line all the same
    CHECK(roar({ fearedTank, deadHealer, dps }) == (Told{ "164000", "1", "na" }));
    CHECK(roar({ deadTank, fearedHealer }) == (Told{ "196000", "na", "1" }));
    CHECK(roar({ dps }) == (Told{ "228000", "na", "na" }));  // both gone
    CHECK(roar({}) == (Told{ "260000", "na", "na" }));
    CHECK(roar({ tank, deadHealer, fearedHealer }) == (Told{ "292000", "0", "1" }));  // the living one of two
    CHECK(roar({ tank, fearedHealer, healer }) == (Told{ "324000", "0", "1" }));      // one of two living ones
}

DOJO_TEST(BrcARoarIsToldInBeautysOpenPullOnly)
{
    std::vector<RoarMember> const party = { { Role::Tank, true, true }, { Role::Healer, true, false } };
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    CHECK(run.Roared(party, 500).empty());
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    CHECK(run.Roared(party, 1500).empty());
    run.Tick(With(Boss::Karsh, Done), 0, false, 2000);
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 3000);
    CHECK(run.Roared(party, 39000) == Told{ "dojo_brc_roar instance=77 pull=1 ms=36000 tank=1 heal=0" });
    run.Tick(With(Boss::Beauty, Fail), 0, false, 40000);
    CHECK(run.Roared(party, 41000).empty());
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 50000);
    CHECK(run.Roared(party, 86250) == Told{ "dojo_brc_roar instance=77 pull=2 ms=36250 tank=1 heal=0" });
    run.Close(90000);
    CHECK(run.Roared(party, 91000).empty());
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
    CHECK(LineOf(lines, "dojo_brc_obsidius") == "dojo_brc_obsidius instance=77 pull=1 twitchy_t=1 twitchy_h=0 twitchy_d=4 "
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
    CHECK_EQ(Fields(LineOf(lines, "dojo_brc_obsidius"))["shadows_t1"], std::string("none"));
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
    CHECK(LineOf(lines, "dojo_brc_beauty") == "dojo_brc_beauty instance=77 pull=1 splash_hits=0 roar_fears=0 "
                                            "roar_fears_t=0 charge_t=0 charge_h=1 charge_d=1 breath_tank_raw=0 "
                                            "pups_at_engage=na pups_joined=na pup_deaths_ms=na runty_hit=na");
    lines = run.MemberDied(P2, Role::Dps, Id::Karsh, 2, 3500);
    CHECK(!lines.empty() && Fields(lines[0]).at("boss") == "karsh");
    lines = run.Tick(With(Boss::Karsh, Fail), 0, false, 4000);
    CHECK(LineOf(lines, "dojo_brc_karsh") == "dojo_brc_karsh instance=77 pull=1 heatwave_hits=1 heatwave_nontank=1 "
                                            "reheat_stacks=none cleave_nontank=0");
}

// Review M7 on #722: the observer checks a spell or aura against these before it takes the lock or a role.
DOJO_TEST(BrcCountsOnlyTheLaterBossesOwnSpellsAndAuras)
{
    for (uint32_t spell : { Id::MagmaBlast, Id::BerserkerCharge, Id::PupBreath, Id::HeatWave, Id::Cleave })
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
                                           "reheat_stacks=3,5 cleave_nontank=0"));
        }
    CHECK(seen);
    // After his pull: nothing more is counted, and the close writes no second line of his.
    Run after(Instance);
    after.Tick(Quiet(), 0, false, 0);
    after.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    after.LaterSpellHit(Id::HeatWave, K, Role::Dps, P2, 900);
    std::vector<std::string> const ended = after.Tick(With(Boss::Karsh, Fail), 0, false, 5000);
    CHECK_EQ(Fields(LineOf(ended, "dojo_brc_karsh"))["heatwave_hits"], std::string("1"));
    after.LaterSpellHit(Id::HeatWave, K, Role::Dps, P2, 900);
    for (std::string const& line : after.Close(9000))
        CHECK(line.rfind("dojo_brc_karsh", 0) != 0);
}

// Round 3's diagnosis (brc-diagnosis-session-design.md, approved 2026-12-24 before any run).
namespace
{
constexpr uint64_t W1 = 4001, W2 = 4002, W3 = 4003;                        // trash guids
constexpr uint64_t Spawn1 = 1645010, Spawn2 = 1645011, Spawn3 = 1645012;   // ...and their spawns

std::vector<StageStart> Starts()
{
    return { { "brc-corla", { 300.0f, 1000.0f, 190.0f } }, { "brc-karsh", { 480.0f, 850.0f, 127.0f } },
             { "brc-beauty", { 160.0f, 640.0f, 80.0f } }, { "brc-obsidius", { 200.0f, 560.0f, 72.0f } } };
}

PullNow Now(double bossPct, bool casting = false, bool fighting = true)
{
    PullNow now{};
    now.bossPct = bossPct;
    now.fighting = fighting;
    now.casting = casting;
    return now;
}

MemberNow Member(uint64_t guid, bool alive)
{
    return MemberNow{ guid, Role::Dps, alive, alive ? 90.0 : 0.0, std::nullopt, 5.0, 100.0, false, On::Boss };
}
}  // namespace

DOJO_TEST(BrcStagesNameEachLaterStartAndItsBoss)
{
    CHECK_EQ(Stages.size(), std::size_t(4));
    std::vector<StageStart> const starts = Starts();
    for (std::size_t i = 0; i < Stages.size(); ++i)
    {
        std::optional<Stage> const stage = StageAt(starts, starts[i].at);
        CHECK(stage.has_value());
        CHECK(stage && std::string(stage->token) == Stages[i].token);
        CHECK_EQ(static_cast<std::size_t>(Stages[i].focus), i + 1);  // every boss before it is done
    }
    // Raz: his own way needs Karsh dead, so he is put on it only for the starts behind Karsh's room.
    CHECK(Stages[0].razArea == 0 && Stages[1].razArea == 0 && Stages[2].razArea == 1 && Stages[3].razArea == 1);
}

DOJO_TEST(BrcStageIsTheStartWithinTenYards)
{
    std::vector<StageStart> const starts = Starts();
    CHECK(StageAt(starts, { 480.0f, 859.9f, 127.0f }).has_value());
    CHECK(!StageAt(starts, { 480.0f, 860.1f, 127.0f }).has_value());
    CHECK(!StageAt(starts, { 480.0f, 850.0f, 138.0f }).has_value());  // in three dimensions
    CHECK(!StageAt({}, { 480.0f, 850.0f, 127.0f }).has_value());      // no rows in this build: no stage
    CHECK(!StageAt({ { "brc-elsewhere", { 480.0f, 850.0f, 127.0f } } }, { 480.0f, 850.0f, 127.0f }).has_value());
}

DOJO_TEST(BrcStageIsNeverTheEntrance)
{
    CHECK(!StageAt(Starts(), Entrance).has_value());
    // Not even for a row whose start was put there by mistake.
    CHECK(!StageAt({ { "brc-corla", Entrance } }, Entrance).has_value());
    CHECK(!StageAt({ { "brc-corla", { 209.9f, 1100.0f, 205.6f } } }, { 209.9f, 1100.0f, 205.6f }).has_value());
}

// The PM's condition on carrying this in round 3's build (2026-12-24): a party entering at the entrance gets no stage
// and no other difference except the new end line.
DOJO_TEST(BrcRunFromTheEntranceDiffersOnlyByItsEndLines)
{
    Run run(Instance);
    CHECK(run.Arrived(Starts(), Entrance).empty());
    CHECK(!run.StageOf().has_value());
    CHECK(run.Tick(Quiet(), 0, false, 0).empty());
    CHECK(run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000).empty());
    std::vector<std::string> const lines = run.Tick(With(Boss::Karsh, Done), 0, false, 61000);
    CHECK_EQ(lines.size(), std::size_t(3));
    CHECK(lines.size() == 3 && lines[0] == "dojo_brc_fight boss=karsh pull=1 result=kill ms=60000 tank_loss_pct_s=0.00");
    CHECK(lines.size() == 3 && lines[1].rfind("dojo_brc_karsh ", 0) == 0);
    CHECK(lines.size() == 3 && lines[2].rfind("dojo_brc_end ", 0) == 0);
    CHECK_EQ(run.Close(62000).size(), std::size_t(1));
}

DOJO_TEST(BrcRunDecidesItsStageOnceByTheFirstArrival)
{
    {
        Run run(Instance);
        std::vector<std::string> const lines = run.Arrived(Starts(), { 481.0f, 851.0f, 127.0f });
        CHECK(lines == std::vector<std::string>{ "dojo_brc_stage instance=77 from=brc-karsh" });
        CHECK(run.StageOf() && run.StageOf()->focus == Boss::Karsh);
        CHECK(run.Arrived(Starts(), Starts()[2].at).empty());  // the rest of the party changes nothing
        CHECK(run.StageOf() && run.StageOf()->focus == Boss::Karsh);
    }
    {
        Run run(Instance);
        run.Arrived(Starts(), Entrance);
        CHECK(run.Arrived(Starts(), Starts()[1].at).empty());  // a later arrival never stages a run under way
        CHECK(!run.StageOf().has_value());
    }
}

// A staged start sets the bosses before its own done at its first tick, after the baseline: no fight, and every count
// as in a run that never had them.
DOJO_TEST(BrcRunCountsNothingForABossItsStageSetsDone)
{
    States staged = Fresh();
    staged[std::size_t(Boss::Romogg)] = Done;
    staged[std::size_t(Boss::Corla)] = Done;
    Run run(Instance);
    run.Baseline(Fresh());
    CHECK(!run.Arrived(Starts(), { 481.0f, 851.0f, 127.0f }).empty());
    CHECK(run.Tick(staged, 0, false, 1000).empty());
    Run plain(Instance);
    plain.Baseline(Fresh());
    CHECK(plain.Tick(Fresh(), 0, false, 1000).empty());
    CHECK(run.Close(2000) == plain.Close(2000));
}

DOJO_TEST(BrcEndLineTellsAWipeFromAResetAndALostPull)
{
    auto const ended = [](std::vector<MemberNow> members, uint8_t state) {
        Run run(Instance);
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 1, false, 1000);
        run.See(Boss::Corla, Now(41.5), 9000);
        PullNow last = Now(100.0, false, false);  // back at full health, out of the fight
        last.members = std::move(members);
        run.See(Boss::Corla, last, 10000);
        return LineOf(run.Tick(With(Boss::Corla, state), 0, false, 10000), "dojo_brc_end");
    };
    CHECK_EQ(ended({ Member(P1, false), Member(P2, false) }, Fail),
             std::string("dojo_brc_end instance=77 pull=1 boss=corla result=wipe ms=9000 boss_pct=41.50 alive=0 raz=1"));
    CHECK_EQ(ended({ Member(P1, true), Member(P2, false) }, NotStarted),
             std::string("dojo_brc_end instance=77 pull=1 boss=corla result=reset ms=9000 boss_pct=41.50 alive=1 raz=1"));
    CHECK_EQ(ended({ Member(P1, true) }, Done),
             std::string("dojo_brc_end instance=77 pull=1 boss=corla result=kill ms=9000 boss_pct=41.50 alive=1 raz=1"));

    Run run(Instance);  // nobody read the members: neither a wipe nor a reset
    run.Tick(Quiet(), 0, false, 0);
    CHECK_EQ(LineOf(Pull(run, Boss::Corla, 1000, 5000, Fail), "dojo_brc_end"),
             std::string("dojo_brc_end instance=77 pull=1 boss=corla result=unknown ms=4000 boss_pct=na alive=na raz=0"));
    run.Tick(With(Boss::Corla, InProgress), 0, false, 6000);
    run.See(Boss::Corla, Now(77.0), 7000);
    CHECK_EQ(LineOf(run.Close(8000), "dojo_brc_end"),  // the party left mid-fight; the last pull's readings are gone
             std::string("dojo_brc_end instance=77 pull=2 boss=corla result=lost ms=2000 boss_pct=77.00 alive=0 raz=0"));
}

DOJO_TEST(BrcEndLineEndsAPullOnceTheWholePartyIsDead)
{
    auto const seen = [](Run& run) {
        run.Tick(Quiet(), 0, false, 0);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
        auto const see = [&run](double pct, bool one, bool two, uint64_t ms) {
            PullNow now = Now(pct);
            now.members = { Member(P1, one), Member(P2, two) };
            run.See(Boss::Corla, now, ms);
        };
        see(60.0, true, false, 5000);
        see(41.5, false, false, 9000);
        see(55.0, false, false, 10000);  // the first reading that found them all dead stands
        see(100.0, true, true, 23000);   // raised where they lay, the encounter still on
    };
    Run left(Instance);
    seen(left);
    std::vector<std::string> const lines = left.Close(24000);
    CHECK_EQ(LineOf(lines, "dojo_brc_end"),
             std::string("dojo_brc_end instance=77 pull=1 boss=corla result=wipe ms=8000 "
                         "boss_pct=41.50 alive=0 raz=0"));
    CHECK_EQ(LineOf(lines, "dojo_brc_fight"),  // the judge's line stays the whole pull's
             std::string("dojo_brc_fight boss=corla pull=1 result=wipe ms=23000 tank_loss_pct_s=0.00"));
    Run ended(Instance);  // the encounter ended itself: still a wipe, at its own time
    seen(ended);
    CHECK_EQ(LineOf(ended.Tick(With(Boss::Corla, Fail), 0, false, 24000), "dojo_brc_end"),
             std::string("dojo_brc_end instance=77 pull=1 boss=corla result=wipe ms=23000 "
                         "boss_pct=41.50 alive=0 raz=0"));
    Run won(Instance);
    seen(won);
    CHECK_EQ(LineOf(won.Tick(With(Boss::Corla, Done), 0, false, 24000), "dojo_brc_end"),
             std::string("dojo_brc_end instance=77 pull=1 boss=corla result=kill ms=23000 "
                         "boss_pct=100.00 alive=2 raz=0"));
}

namespace
{
std::optional<double> Opt(nlohmann::json const& value)
{
    return value.is_null() ? std::nullopt : std::optional<double>(value.get<double>());
}

std::optional<bool> OptFlag(nlohmann::json const& value)
{
    return value.is_null() ? std::nullopt : std::optional<bool>(value.get<bool>());
}

// The place of a word in its enum's order.
template <typename E>
E Named(std::string const& word, std::vector<std::string> const& names)
{
    auto const at = std::find(names.begin(), names.end(), word);
    CHECK(at != names.end());
    return static_cast<E>(at - names.begin());
}

std::string FormatDiag(nlohmann::json const& c)
{
    nlohmann::json const& f = c.at("fields");
    std::string const kind = c.at("kind");
    uint32_t const at = f.at("instance").get<uint32_t>();
    if (kind == "stage")
    {
        Run run(at);
        std::string const token = f.at("start");
        std::vector<std::string> const lines = run.Arrived({ { token, { 1.0f, 2.0f, 3.0f } } }, { 1.0f, 2.0f, 3.0f });
        return lines.empty() ? std::string() : lines[0];
    }
    if (kind == "follow")
        return FormatFollow(at, { f.at("ms").get<uint64_t>(), f.at("yd").get<double>(), f.at("moved").get<double>(),
                                  f.at("past").get<bool>(), f.at("alive").get<bool>() },
                            Named<FollowResult>(f.at("result"), { "walking", "pass", "teleported", "late", "died" }));
    uint32_t const pull = f.at("pull").get<uint32_t>();
    if (kind == "unbeamed")
        return FormatUnbeamed({ at, pull, f.at("zealot").get<uint64_t>(),
                                { f.at("x").get<float>(), f.at("y").get<float>(), 0.0f },
                                f.at("from_ms").get<uint64_t>(), f.at("to_ms").get<uint64_t>(),
                                Named<BeamEnd>(f.at("ended"), { "taken", "evolved", "died", "over" }) });
    uint64_t const ms = f.at("ms").get<uint64_t>();
    if (kind == "roar")
        return FormatRoar({ at, pull, ms, OptFlag(f.at("tank")), OptFlag(f.at("heal")) });
    Boss const boss = BossOf(f.at("boss"));
    if (kind == "end")
        return FormatEnd({ at, pull, boss, Named<PullResult>(f.at("result"), { "kill", "wipe", "reset", "lost", "unknown" }),
                           ms, Opt(f.at("boss_pct")),
                           f.at("alive").is_null() ? std::nullopt : std::optional<uint32_t>(f.at("alive").get<uint32_t>()),
                           f.at("raz").get<uint32_t>() });
    if (kind == "trash")
        return FormatTrash({ at, pull, boss, ms, f.at("event") == "died", f.at("entry").get<uint32_t>(),
                             f.at("spawn").get<uint64_t>(),
                             Named<JoinReason>(f.at("reason"), { "fighting", "call_for_help", "hit", "unknown" }) });
    PullNow now{};
    now.bossPct = Opt(f.at("boss_pct"));
    now.trash = f.at("trash").get<std::vector<uint32_t>>();
    for (nlohmann::json const& m : f.at("members"))
        now.members.push_back(MemberNow{ m.at("guid").get<uint64_t>(), Named<Role>(m.at("role"), { "t", "h", "d" }),
                                         m.at("alive").get<bool>(), m.at("hp").get<double>(), Opt(m.at("mana")),
                                         m.at("yd").get<double>(), m.at("z").get<double>(), m.at("rooted").get<bool>(),
                                         Named<On>(m.at("on"), { "none", "boss", "chain", "trash" }),
                                         m.value("target", 0u),
                                         { m.at("x").get<float>(), m.at("y").get<float>(), m.at("z").get<float>() } });
    for (nlohmann::json const& z : f.value("zealots", nlohmann::json::array()))
        now.zealots.push_back(ZealotSeen{ z.at("guid").get<uint64_t>(), z.at("entry").get<uint32_t>(),
                                          z.at("hp").get<double>(),
                                          { z.at("x").get<float>(), z.at("y").get<float>(), 0.0f },
                                          z.at("stacks").get<uint32_t>() });
    return FormatState({ at, pull, boss, ms, Named<At>(f.at("at"), { "engage", "tick", "cast", "blow", "end" }), now });
}
}  // namespace

// The diagnosis lines' contract with their reader (`realm diag`): the fixture both sides' tests read.
DOJO_TEST(BrcDiagnosisLinesMatchTheSharedFixture)
{
    std::vector<nlohmann::json> const cases = LoadCases("brc_diag_lines.jsonl");
    CHECK_EQ(cases.size(), std::size_t(22));
    for (nlohmann::json const& c : cases)
        CHECK_EQ(FormatDiag(c), c.at("line").get<std::string>());
}

DOJO_TEST(BrcRunWritesTheStateAtTheEngageEveryFiveSecondsAndEachSecondOfACast)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    CHECK(run.See(Boss::Romogg, Now(100.0), 500).empty());  // no pull of his open
    run.CallForHelpBegins({}, 600);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    std::vector<std::string> at;
    auto const see = [&](uint64_t ms, bool casting, At when = At::Tick) {
        for (std::string const& line : run.See(Boss::Romogg, Now(90.0, casting), ms, when))
        {
            std::map<std::string, std::string> const fields = Fields(line);
            at.push_back(fields.at("at") + "@" + fields.at("ms"));
        }
    };
    for (uint64_t ms = 1600; ms <= 12600; ms += 1000)
        see(ms, false);
    // From his Call for Help, as his other lines; the first, then each 5 s after the last line.
    CHECK(at == (std::vector<std::string>{ "engage@1000", "tick@6000", "tick@11000" }));
    at.clear();
    see(13000, true, At::Cast);  // as he begins it
    see(13600, true);
    see(14600, true);
    see(15100, true, At::Blow);
    for (uint64_t ms = 15600; ms <= 20600; ms += 1000)
        see(ms, false);
    CHECK(at == (std::vector<std::string>{ "cast@12400", "cast@13000", "cast@14000", "blow@14500", "tick@20000" }));
}

DOJO_TEST(BrcRunWritesTheStateAsAPullEnds)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Beauty, InProgress), 0, false, 1000);
    run.See(Boss::Beauty, Now(60.0), 1000);
    run.See(Boss::Beauty, Now(3.0), 4000);
    std::vector<std::string> const lines = run.Tick(With(Boss::Beauty, Done), 0, false, 4000);
    std::map<std::string, std::string> const state = Fields(LineOf(lines, "dojo_brc_state"));
    CHECK(state.count("at") && state.at("at") == "end" && state.at("ms") == "3000" && state.at("boss_pct") == "3.00");
    CHECK(!lines.empty() && lines.back().rfind("dojo_brc_end ", 0) == 0);
    // A pull never read has no state to write, so the older tests' pulls stay as they were.
    Run unread(Instance);
    unread.Tick(Quiet(), 0, false, 0);
    CHECK(LineOf(Pull(unread, Boss::Beauty, 1000, 4000, Done), "dojo_brc_state").empty());
}

// She and her zealots are gone by the reading that ends her pull: its line tells what they were while she fought.
DOJO_TEST(BrcRunKeepsCorlasZealotsAsTheyWereWhileSheFought)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
    PullNow now = Now(50.0);
    now.zealots = { { 9002, Id::EvolvedZealot, 71.0, { 570.0f, 970.5f, 155.4f }, 0 },
                    { 9001, Id::Zealot, 100.0, { 585.03f, 982.9f, 155.44f }, 37 } };
    std::string const both = "9001/50284/100.00/585.03/982.90/37;9002/39987/71.00/570.00/970.50/0";  // by guid
    std::vector<std::string> lines = run.See(Boss::Corla, now, 1000);
    CHECK_EQ(Fields(LineOf(lines, "dojo_brc_state"))["zealots"], both);
    run.See(Boss::Corla, Now(0.0, false, false), 4000);
    lines = run.Tick(With(Boss::Corla, Done), 0, false, 4000);
    std::map<std::string, std::string> end = Fields(LineOf(lines, "dojo_brc_state"));
    CHECK_EQ(end["at"], std::string("end"));
    CHECK_EQ(end["zealots"], both);

    Run again(Instance);  // while she fights, what isn't there isn't told
    again.Tick(Quiet(), 0, false, 0);
    again.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
    again.See(Boss::Corla, now, 1000);
    CHECK_EQ(Fields(LineOf(again.See(Boss::Corla, Now(50.0), 6000), "dojo_brc_state"))["zealots"], std::string("none"));
    again.Tick(With(Boss::Karsh, InProgress), 0, false, 7000);  // and no other boss has any
    CHECK_EQ(Fields(LineOf(again.See(Boss::Karsh, now, 7000), "dojo_brc_state")).count("zealots"), std::size_t(0));
}

DOJO_TEST(BrcRunTellsWalkInsFromTrashTheCallBroughtAndTrashAMemberHit)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.TrashFights(W1, Spawn1, 39978, 200);  // a trash fight he walks into
    run.BossFights(Boss::Romogg, 600);
    run.CallForHelpBegins({ W1 }, 600);
    run.TrashFights(W2, Spawn2, 39980, 600);
    run.CallForHelpHit({ W1, W2 });
    std::vector<std::string> lines = run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    CHECK(lines == (std::vector<std::string>{
                       "dojo_brc_trash instance=77 pull=1 boss=romogg ms=0 event=join entry=39978 spawn=1645010 "
                       "reason=fighting",
                       "dojo_brc_trash instance=77 pull=1 boss=romogg ms=0 event=join entry=39980 spawn=1645011 "
                       "reason=call_for_help" }));
    run.TrashFights(W3, Spawn3, 39982, 8600);
    run.TrashHit(W3, 8600);   // the damage that started it comes in the same ms
    lines = run.Tick(With(Boss::Romogg, InProgress), 0, false, 9000);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_trash instance=77 pull=1 boss=romogg ms=8000 event=join "
                                             "entry=39982 spawn=1645012 reason=hit" });
    run.TrashHit(W3, 9500);   // damage later on is no reason, and no second line
    run.TrashDied(W2, 20600);
    lines = run.Tick(With(Boss::Romogg, InProgress), 0, false, 21000);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_trash instance=77 pull=1 boss=romogg ms=20000 event=died "
                                             "entry=39980 spawn=1645011 reason=call_for_help" });
    CHECK(run.Tick(With(Boss::Romogg, InProgress), 0, false, 22000).empty());
}

DOJO_TEST(BrcRunCallsAJoinNoHookExplainsUnknown)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.BossFights(Boss::Karsh, 900);
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    run.TrashFights(W1, Spawn1, 39990, 5000);
    run.TrashHit(W1, 5600);  // hit after it had joined
    run.TrashFights(W1, Spawn1, 39990, 5700);  // another combat reference of the same mob
    std::vector<std::string> const lines = run.Tick(With(Boss::Karsh, InProgress), 0, false, 6000);
    CHECK(lines == std::vector<std::string>{ "dojo_brc_trash instance=77 pull=1 boss=karsh ms=4000 event=join "
                                             "entry=39990 spawn=1645010 reason=unknown" });
}

DOJO_TEST(BrcRunForgetsTrashThatLeftTheFight)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.TrashFights(W1, Spawn1, 39978, 100);
    run.TrashFights(W2, Spawn2, 39980, 100);
    run.TrashStanding({ W2 });       // W1 evaded
    run.TrashFights(W3, Spawn3, 39982, 300);
    run.TrashDied(W3, 400);          // dead before any boss: no pull to write it in
    run.BossFights(Boss::Corla, 900);
    std::vector<std::string> lines = run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
    CHECK_EQ(lines.size(), std::size_t(1));
    CHECK(!lines.empty() && Fields(lines[0]).at("spawn") == "1645011" && Fields(lines[0]).at("reason") == "fighting");
    run.Tick(With(Boss::Corla, Fail), 0, false, 30000);
    // Still fighting when she comes back: the next pull's own walk-in.
    run.BossFights(Boss::Corla, 40000);
    lines = run.Tick(With(Boss::Corla, InProgress), 0, false, 40100);
    CHECK(!lines.empty() && Fields(lines[0]).at("pull") == "2" && Fields(lines[0]).at("reason") == "fighting");
}

DOJO_TEST(BrcRunKeepsTrashThatDiedBeforeTheTickSawTheEngage)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.TrashFights(W1, Spawn1, 39978, 300);
    run.BossFights(Boss::Corla, 500);
    run.TrashDied(W1, 700);
    std::vector<std::string> const lines = run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
    CHECK(lines == (std::vector<std::string>{
                       "dojo_brc_trash instance=77 pull=1 boss=corla ms=0 event=join entry=39978 spawn=1645010 "
                       "reason=fighting",
                       "dojo_brc_trash instance=77 pull=1 boss=corla ms=0 event=died entry=39978 spawn=1645010 "
                       "reason=fighting" }));
}

DOJO_TEST(BrcRunWritesTheLastTrashBeforeThePullsEnd)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.BossFights(Boss::Corla, 1000);
    run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
    run.TrashFights(W1, Spawn1, 39978, 20200);
    std::vector<std::string> const lines = run.Tick(With(Boss::Corla, Fail), 0, false, 21000);
    CHECK(!lines.empty() && lines[0].rfind("dojo_brc_trash ", 0) == 0);
    CHECK(!lines.empty() && lines.back().rfind("dojo_brc_end ", 0) == 0);
}

DOJO_TEST(BrcRunCountsKarshsCleaveOnAnyoneButTheTank)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.LaterSpellHit(Id::Cleave, K, Role::Dps, P2, 900);  // no pull open
    run.Tick(With(Boss::Karsh, InProgress), 0, false, 1000);
    run.LaterSpellHit(Id::Cleave, K, Role::Tank, P1, 900);
    run.LaterSpellHit(Id::Cleave, K, Role::Dps, P2, 900);
    run.LaterSpellHit(Id::Cleave, K, Role::Healer, Bot, 900);
    std::map<std::string, std::string> const karsh =
        Fields(LineOf(run.Tick(With(Boss::Karsh, Fail), 0, false, 9000), "dojo_brc_karsh"));
    CHECK(karsh.count("cleave_nontank") && karsh.at("cleave_nontank") == "2" && karsh.at("heatwave_hits") == "0");
}

// PM, 2026-12-24: playerbots' plan hook names no instance, so with a second one open the plan counters say nothing. A
// zero there would read as a clean pass.
DOJO_TEST(BrcRunWritesItsPlanCountersNaOnceASecondInstanceIsOpen)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.PlanChanged(P1, PlanKarsh, Plan::Go, Plan::Stuck, 2000);
    run.ChainUp(C1, 3000);
    run.PlansShared();
    std::vector<std::string> lines = run.SkullHit(P1, Role::Dps, 3.0, true, 1, 1, 1, 4000);
    CHECK(!lines.empty() && Fields(lines[0]).at("plan") == "na");
    lines = run.Tick(With(Boss::Romogg, Fail), 0, false, 9000);
    std::map<std::string, std::string> romogg = Fields(LineOf(lines, "dojo_brc_romogg"));
    std::map<std::string, std::string> chain = Fields(LineOf(lines, "dojo_brc_chain"));
    CHECK(romogg["chain_bots"] == "na" && romogg["run_bots"] == "na" && romogg["stuck_bots"] == "na");
    CHECK_EQ(romogg["skull_hits"], std::string("1"));  // no plan in it
    CHECK_EQ(chain["heal_breaks"], std::string("na"));
    std::map<std::string, std::string> mech = Closed(run);
    for (char const* name : { "flicker_max_10s", "tank_released", "beam_plans", "karsh_plans" })
        CHECK_EQ(mech[name], std::string("na"));
    CHECK_EQ(mech["post_turns"], std::string("0"));  // read from her beams, not from a plan
}

DOJO_TEST(BrcRunCountsThePlansItHears)
{
    Run run(Instance);
    run.PlanChanged(P1, PlanBeam, Plan::Stay, Plan::Go, 1000);
    run.PlanChanged(P1, PlanBeam, Plan::Go, Plan::Stay, 2000);
    run.PlanChanged(P2, PlanKarsh, Plan::Stay, Plan::Go, 3000);
    run.PlanChanged(P2, PlanSkull, Plan::Stay, Plan::Go, 3000);  // Rom'ogg's: neither
    run.PlanChanged(P2, PlanChain, Plan::Stay, Plan::Go, 3000);
    std::map<std::string, std::string> mech = Closed(run);
    CHECK_EQ(mech["beam_plans"], std::string("2"));
    CHECK_EQ(mech["karsh_plans"], std::string("1"));
}

DOJO_TEST(BrcPostIsThreeYardsBeforeTheZealotOnItsBeam)
{
    Spot const zealot = { 585.03f, 982.90f, 155.4f };
    Spot const source = { 585.03f, 904.90f, 160.0f };  // 78 yd south: the post is 3 yd south of the zealot
    CHECK(AtPost({ 585.03f, 979.90f, 155.4f }, zealot, source));
    CHECK(AtPost({ 585.03f, 977.90f, 155.4f }, zealot, source));    // the relief's spot, 5 yd before it
    CHECK(AtPost({ 588.00f, 979.90f, 155.4f }, zealot, source));    // 2.97 yd aside
    CHECK(!AtPost({ 588.10f, 979.90f, 155.4f }, zealot, source));   // 3.07 yd aside
    CHECK(!AtPost({ 585.03f, 976.80f, 155.4f }, zealot, source));   // 6.1 yd before it
    CHECK(!AtPost({ 585.03f, 983.10f, 155.4f }, zealot, source));   // behind it
    CHECK(AtPost({ 585.03f, 979.90f, 190.0f }, zealot, source));    // on the ground plan, as the beam's hits
}

namespace
{
// Corla's pull open from 1000, then a member's stacks from `from` to `to`, one each 0.4 s, the last at `lastMs`.
void Beam(Run& run, uint64_t player, uint32_t from, uint32_t to, uint64_t lastMs, bool atPost)
{
    for (uint32_t stacks = from; stacks <= to; ++stacks)
        run.AuraApplied(Player(player), Id::Evolution, stacks, {}, lastMs - 400 * uint64_t(to - stacks), 0, atPost);
}

Run Corla()
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Corla, InProgress), 0, false, 1000);
    return run;
}
}  // namespace

// C4's exposure (approved 2026-12-24, before the hand-off ships): a turn at a post past 50 stacks, left alive while she
// still fought.
DOJO_TEST(BrcRunCountsAPostTurnOnceItsHolderLeftAlive)
{
    Run run = Corla();
    Beam(run, P1, 1, 50, 30000, true);
    run.Tick(With(Boss::Corla, InProgress), 0, false, 31999);  // the next stack could still come
    Beam(run, P2, 1, 49, 30000, true);                          // a turn under 50
    Beam(run, Bot, 1, 60, 30000, false);                        // not at a post
    run.Tick(With(Boss::Corla, InProgress), 0, false, 32000);
    run.Tick(With(Boss::Corla, InProgress), 0, false, 33000);   // counted once
    Beam(run, P1, 1, 55, 60000, true);                          // its second turn
    run.Tick(With(Boss::Corla, InProgress), 0, false, 62000);
    CHECK_EQ(Closed(run).at("post_turns"), std::string("2"));
}

DOJO_TEST(BrcRunCountsNoPostTurnThatEndedInADeathACharmOrTheFightsEnd)
{
    {
        Run run = Corla();
        Beam(run, P1, 1, 60, 30000, true);
        run.Died(Player(P1), 30500);
        run.Tick(With(Boss::Corla, InProgress), 0, false, 33000);
        CHECK_EQ(Closed(run).at("post_turns"), std::string("0"));
    }
    {
        Run run = Corla();
        Beam(run, P1, 1, 100, 45000, true);
        run.AuraApplied(Player(P1), Id::TwilightEvolution, 1, {}, 45000);  // charmed at 100
        run.Tick(With(Boss::Corla, InProgress), 0, false, 48000);
        CHECK_EQ(Closed(run).at("post_turns"), std::string("0"));
    }
    {
        Run run = Corla();
        Beam(run, P1, 1, 60, 30000, true);
        run.Tick(With(Boss::Corla, Done), 0, false, 32000);  // she died under it
        run.Tick(With(Boss::Corla, Done), 0, false, 33000);
        CHECK_EQ(Closed(run).at("post_turns"), std::string("0"));
    }
}

// Audit brc-6 (PM ruling 2026-12-24): only a member who held a post starts C4's return clock.
DOJO_TEST(BrcRunTimesOnlyAPostsHolderForTheBar)
{
    Run run = Corla();
    Beam(run, P1, 1, 72, 30000, true);
    Beam(run, P2, 1, 80, 30000, false);
    run.AuraRemoved(Player(P1), Id::Evolution, 72, true, 45000);
    run.AuraRemoved(Player(P2), Id::Evolution, 80, true, 45000);
    run.AuraRemoved(Player(Bot), Id::Evolution, 90, true, 45000);  // never seen at a post: beside the bar too
    run.AuraApplied(Player(P1), Id::Evolution, 1, {}, 55000, 0, true);
    run.AuraApplied(Player(P2), Id::Evolution, 1, {}, 85000, 0, false);
    run.AuraApplied(Player(Bot), Id::Evolution, 1, {}, 46000, 0, false);
    std::map<std::string, std::string> mech = Closed(run, 100000);
    CHECK_EQ(mech["beam_left"], std::string("1"));
    CHECK_EQ(mech["beam_return_s_max"], std::string("10"));
    CHECK_EQ(mech["beam_left_other"], std::string("2"));
    CHECK_EQ(mech["beam_return_other_s_max"], std::string("40"));
}

DOJO_TEST(BrcRunJudgesAHolderByItsLastStack)
{
    Run run = Corla();
    Beam(run, P1, 1, 70, 30000, true);
    run.AuraApplied(Player(P1), Id::Evolution, 71, {}, 30400, 0, false);  // it had left the post, still in the beam
    run.AuraRemoved(Player(P1), Id::Evolution, 71, true, 45400);
    std::map<std::string, std::string> mech = Closed(run, 50000);
    CHECK(mech["beam_left"] == "0" && mech["beam_left_other"] == "1");
}

// PM and two, 2026-12-24, before round 3's runs: each leave of a beam in Corla's fight and the way back. No gate reads them.
namespace
{
std::vector<std::string> BeamLines(std::vector<std::string> const& lines)
{
    std::vector<std::string> beams;
    for (std::string const& line : lines)
        if (line.rfind("dojo_brc_beam ", 0) == 0)
            beams.push_back(line);
    return beams;
}

// `player` leaves its beam with these stacks at `lastMs`, and its Evolution runs out 15 s later.
void Leave(Run& run, uint64_t player, uint32_t stacks, uint64_t lastMs, bool atPost)
{
    Beam(run, player, stacks, stacks, lastMs, atPost);
    run.AuraRemoved(Player(player), Id::Evolution, stacks, true, lastMs + 15000);
}
}  // namespace

DOJO_TEST(BrcRunWritesALineForEachLeaveOfABeamAndTheWayBack)
{
    Run run = Corla();
    Leave(run, P1, 38, 19000, true);  // a post's short first turn
    std::vector<std::string> lines = run.AuraApplied(Player(P1), Id::Evolution, 1, {}, 36500);
    CHECK_EQ(lines.size(), std::size_t(1));
    CHECK_EQ(lines.empty() ? std::string() : lines[0],
             "dojo_brc_beam instance=77 pull=1 member=" + std::to_string(P1) +
                 " post=1 stacks=38 left_ms=18000 back_ms=2500 ended=back died=0 feared=0");
    CHECK(run.AuraApplied(Player(P1), Id::Evolution, 2, {}, 36900).empty());  // said once
    Leave(run, P2, 70, 40000, false);  // no post, but at the bar's 70
    lines = run.AuraApplied(Player(P2), Id::Evolution, 1, {}, 60000);
    CHECK(lines.size() == 1 && lines[0].find(" post=0 stacks=70 left_ms=39000 back_ms=5000 ") != std::string::npos);
    Leave(run, Bot, 69, 40000, false);  // it only crossed a beam
    CHECK(run.AuraApplied(Player(Bot), Id::Evolution, 1, {}, 60000).empty());
}

DOJO_TEST(BrcRunNamesTheSecondPullInALeavesLine)
{
    Run run = Corla();
    run.Tick(With(Boss::Corla, Fail), 0, false, 30000);
    run.Tick(With(Boss::Corla, InProgress), 0, false, 100000);
    Leave(run, P1, 82, 140000, true);
    std::vector<std::string> const lines = run.AuraApplied(Player(P1), Id::Evolution, 1, {}, 160000);
    CHECK(lines.size() == 1 &&
          lines[0].find(" pull=2 member=" + std::to_string(P1) + " post=1 stacks=82 left_ms=40000 back_ms=5000 ") !=
              std::string::npos);
}

DOJO_TEST(BrcRunEndsAnOpenLeaveWithCorlasFightBeforeItsEndLine)
{
    Run run = Corla();
    Leave(run, P1, 82, 40000, true);
    run.Died(Player(P1), 56000);
    std::vector<std::string> const lines = run.Tick(With(Boss::Corla, Done), 0, false, 80000);
    std::vector<std::string> const beams = BeamLines(lines);
    CHECK_EQ(beams.size(), std::size_t(1));
    CHECK(beams.size() == 1 &&
          beams[0].find(" stacks=82 left_ms=39000 back_ms=-1 ended=over died=1 feared=0") != std::string::npos);
    auto const at = [&lines](char const* tag) {
        return std::find_if(lines.begin(), lines.end(), [tag](std::string const& line) { return line.rfind(tag, 0) == 0; });
    };
    CHECK(at("dojo_brc_end ") != lines.end() && at("dojo_brc_beam ") < at("dojo_brc_end "));
    CHECK(run.AuraApplied(Player(P1), Id::Evolution, 1, {}, 90000).empty());  // the next pull's
    CHECK(BeamLines(run.Close(100000)).empty());

    Run left = Corla();  // or with the party leaving
    Leave(left, P1, 82, 40000, true);
    CHECK_EQ(BeamLines(left.Close(60000)).size(), std::size_t(1));
}

namespace
{
constexpr Spot Kneeling = { 585.03f, 982.9f, 155.44f };

// A zealot fed by its own beam from `fromMs` to `toMs`, a stack each 0.4 s: the lines that came of it.
std::vector<std::string> Fed(Run& run, uint64_t zealot, uint64_t fromMs, uint64_t toMs)
{
    std::vector<std::string> lines;
    for (uint64_t ms = fromMs; ms <= toMs; ms += 400)
        for (std::string& line :
             run.AuraApplied(Creature(zealot, Id::Zealot), Id::Evolution, 1, {}, ms, 100, false, Kneeling))
            lines.push_back(std::move(line));
    return lines;
}

std::vector<std::string> UnbeamedLines(std::vector<std::string> const& lines)
{
    std::vector<std::string> found;
    for (std::string const& line : lines)
        if (line.rfind("dojo_brc_unbeamed ", 0) == 0)
            found.push_back(line);
    return found;
}

std::string Unbeamed(uint32_t pull, uint64_t zealot, uint64_t fromMs, uint64_t toMs)
{
    return "dojo_brc_unbeamed instance=77 pull=" + std::to_string(pull) + " zealot=" + std::to_string(zealot) +
           " x=585.03 y=982.90 from_ms=" + std::to_string(fromMs) + " to_ms=" + std::to_string(toMs) + " ended=taken";
}
}  // namespace

// PM, 2026-12-25: the longest stretch alone (zealot_unbeamed_s_max) tells neither when it was nor whether there were
// more.
DOJO_TEST(BrcRunTellsWhenAZealotsBeamHeldNobody)
{
    Run run = Corla();
    CHECK(Fed(run, Z1, 800, 32000).empty());  // from before the tick saw the engage; it is not over yet
    CHECK(Fed(run, Z2, 1200, 16000).empty());
    run.AuraApplied(Creature(Z2, Id::Zealot), Id::Evolution, 1, {}, 16200);  // 15.0 s in all: what C4 allows
    std::vector<std::string> lines = Fed(run, Z1, 40000, 55600);  // somebody stood in it meanwhile
    CHECK_EQ(lines.size(), std::size_t(1));
    CHECK_EQ(lines.empty() ? std::string() : lines[0], Unbeamed(1, Z1, 0, 31000));
    CHECK(Fed(run, Z2, 20000, 21200).empty());
    lines = run.Tick(With(Boss::Corla, Done), 0, false, 60000);  // the second is still open as she dies
    CHECK(UnbeamedLines(lines) == (std::vector<std::string>{ Unbeamed(1, Z1, 39000, 54600) }));
    CHECK(!lines.empty() && lines.back().rfind("dojo_brc_end ", 0) == 0);
    CHECK(UnbeamedLines(run.Close(70000)).empty());  // said once
}

DOJO_TEST(BrcRunTellsAnEmptyBeamInItsOwnPullOnly)
{
    Run run = Corla();
    Fed(run, Z1, 1200, 21200);
    std::vector<std::string> lines = run.Tick(With(Boss::Corla, Fail), 0, false, 30000);
    CHECK(UnbeamedLines(lines) == (std::vector<std::string>{ Unbeamed(1, Z1, 200, 20200) }));
    CHECK(Fed(run, Z2, 40000, 60000).empty());  // none of her pulls is open
    run.Tick(With(Boss::Corla, InProgress), 0, false, 100000);
    CHECK(Fed(run, Z2, 100000, 101200).empty());  // nor does the next one tell of it
    Fed(run, Z1, 110000, 130000);
    lines = run.Close(140000);  // the party left mid-fight
    CHECK(UnbeamedLines(lines) == (std::vector<std::string>{ Unbeamed(2, Z1, 10000, 30000) }));
}

DOJO_TEST(BrcRunTellsHowAnEmptyBeamsStretchEnded)
{
    auto const ended = [](auto const& then, uint64_t endMs) {
        Run run = Corla();
        Fed(run, Z1, 1200, 21200);
        then(run);
        std::vector<std::string> const lines =
            UnbeamedLines(run.Tick(With(Boss::Corla, Done), 0, false, endMs));
        return lines.size() == 1 ? Fields(lines[0])["ended"] : std::to_string(lines.size()) + " lines";
    };
    auto const nothing = [](Run&) { };
    CHECK_EQ(ended(nothing, 23199), std::string("over"));  // her end is read up to a second late,
    CHECK_EQ(ended(nothing, 23200), std::string("taken"));  // and a second without a stack is a beam held
    CHECK_EQ(ended([](Run& run) { run.Died(Creature(Z1, Id::Zealot), 22199); }, 40000), std::string("died"));
    CHECK_EQ(ended([](Run& run) { run.Died(Creature(Z1, Id::Zealot), 22200); }, 40000), std::string("taken"));
    CHECK_EQ(ended([](Run& run) { run.Died(Creature(Z2, Id::Zealot), 21300); }, 22000), std::string("over"));
    CHECK_EQ(ended([](Run& run) {
        run.AuraApplied(Creature(Z1, Id::Zealot), Id::Evolution, 100, {}, 21600, 100, false, Kneeling);
        run.Died(Creature(Z1, Id::EvolvedZealot), 30000);
    }, 40000), std::string("evolved"));
}

DOJO_TEST(BrcRunTellsWhetherAMemberWasFearedOnItsWayBack)
{
    auto const feared = [](std::optional<uint64_t> on, std::optional<uint64_t> off) {
        Run run = Corla();
        if (on && *on < 55000)
            run.AuraApplied(Player(P1), Id::DarkCommand, 1, {}, *on);
        if (off && *off < 55000)
            run.AuraRemoved(Player(P1), Id::DarkCommand, 1, true, *off);
        Leave(run, P1, 82, 40000, true);  // the aura's end, and so the clock's start, is 55000
        if (on && *on >= 55000)
            run.AuraApplied(Player(P1), Id::DarkCommand, 1, {}, *on);
        run.AuraApplied(Player(P2), Id::DarkCommand, 1, {}, 56000);  // somebody else's fear
        std::vector<std::string> const lines = run.AuraApplied(Player(P1), Id::Evolution, 1, {}, 60000);
        return lines.size() == 1 && lines[0].find(" feared=1") != std::string::npos;
    };
    CHECK(!feared(std::nullopt, std::nullopt));
    CHECK(feared(57000, std::nullopt));
    CHECK(feared(54000, std::nullopt));  // already on as the clock starts
    CHECK(!feared(30000, 33000));        // over before it
}

// Rule D (PM, 2026-12-24).
DOJO_TEST(BrcRunCountsThePaidKillsAMemberWasDeadAt)
{
    Run run(Instance);
    run.Entered(1, 81, 1000, 90);
    run.Entered(2, 81, 1000, 90);
    run.PaidKill(W1, { 1, 2 });
    run.PaidKill(W2, { 1 });
    run.PaidKill(W2, { 1 });  // one kill pays each member in turn
    run.PaidKill(W3, { 1 });
    Pay(run, 1, 10);
    std::vector<std::string> const lines = run.Close(1000);
    CHECK_EQ(lines.size() > 0 ? lines[0] : std::string(),
             std::string("dojo_brc_stim name=xp member=1 level=81 gained=10 gained5=10 needed=1000 dead_kills=0 paying_kills=3"));
    CHECK_EQ(lines.size() > 1 ? lines[1] : std::string(),
             std::string("dojo_brc_stim name=xp member=2 level=81 gained=0 gained5=0 needed=1000 dead_kills=2 paying_kills=3"));
}

// PM, 2026-12-24 (#790's review, M3): the kills paid before a member came in are kills it missed, or it reads as there
// at every paid kill with too little XP.
DOJO_TEST(BrcRunCountsThePaidKillsBeforeAMemberCameIn)
{
    Run run(Instance);
    run.Entered(1, 81, 1000, 90);
    run.PaidKill(W1, { 1 });
    run.PaidKill(W2, { 1 });
    run.Entered(2, 81, 1000, 90);
    run.Entered(1, 81, 1000, 90);  // back in: its first entry stands
    run.PaidKill(W3, { 1, 2 });
    std::vector<std::string> const lines = run.Close(1000);
    CHECK(lines.size() > 0 && lines[0].find(" member=1 ") != std::string::npos &&
          lines[0].find(" dead_kills=0 paying_kills=3") != std::string::npos);
    CHECK(lines.size() > 1 && lines[1].find(" member=2 ") != std::string::npos &&
          lines[1].find(" dead_kills=2 paying_kills=3") != std::string::npos);
}

// PM ruling 2026-12-24 (the chain study), before round 3's runs: what pets did to a chain, and its channel's own end.
DOJO_TEST(BrcChainLineTellsThePetsDamageAndTheChannelsOwnEnd)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.ChainUp(C1, 31000, 3, true);
    run.ChainDamaged(C1, P1, Role::Dps, 1000, 32000);
    run.ChainDamaged(C1, P1, Role::Dps, 400, 32500, true);  // its pet, in its owner's damage too
    run.ChainChannelEnded(C1, 36000, ChannelCause::Interrupted, CutBy::Stun, 853);
    run.Died(Creature(C1, Id::Chain), 40000);
    run.ChainUp(C2, 61000, 3, true);
    run.ChainChannelEnded(C2, 66000, ChannelCause::Interrupted, CutBy::Lockout);
    std::vector<std::string> const lines = run.Tick(With(Boss::Romogg, Fail), 0, false, 70000);
    std::map<std::string, std::string> first = Fields(lines.size() > 1 ? lines[1] : std::string());
    CHECK(first["dmg_d"] == "1400" && first["pet_dmg"] == "400" && first["end"] == "death");
    CHECK(first["channel_end_ms"] == "35000" && first["cut_by"] == "stun:853");
    std::map<std::string, std::string> second = Fields(lines.size() > 2 ? lines[2] : std::string());
    CHECK(second["pet_dmg"] == "0" && second["channel_end_ms"] == "65000" && second["cut_by"] == "lockout");
}

// The chain window (PM, 2026-12-25): what the party does while a chain is up or The Skullcracker comes.
DOJO_TEST(BrcReadCastTellsWhatASpellWentAt)
{
    CHECK(ReadCast(std::nullopt, false) == CastOn::None);                            // a spot on the ground
    CHECK(ReadCast(TargetNow{ true, false, 0 }, true) == CastOn::Self);
    CHECK(ReadCast(TargetNow{ true, false, 0 }, false) == CastOn::Member);
    CHECK(ReadCast(TargetNow{ true, false, Id::Chain }, false) == CastOn::Member);   // whatever a player controls
    CHECK(ReadCast(TargetNow{ false, true, Id::Romogg }, false) == CastOn::Boss);
    CHECK(ReadCast(TargetNow{ false, false, Id::Chain }, false) == CastOn::Chain);
    CHECK(ReadCast(TargetNow{ false, false, 39982 }, false) == CastOn::Trash);
}

DOJO_TEST(BrcChainWindowLinesFormat)
{
    WindowNow const now{ { { 12, Role::Dps, 14.4, { 230.5f, 912.25f, 190.0f }, false, true, 8, 0,
                             CastSeen{ 54785, CastOn::Boss, 250 } },
                           { 98, Role::Healer, 3.456, { 228.0f, 905.0f, 190.5f }, true, false, 0, 48782,
                             std::nullopt } },
                         27.125 };
    CHECK_EQ(FormatWindow({ 77, 2, 33500, 1, true, now }),
             std::string("dojo_brc_window instance=77 pull=2 ms=33500 chains=1 casting=1 camp_yd=27.13 "
                         "m=12/d/14.40/230.50/912.25/190.00/0/1/8/0/54785/boss/250;"
                         "98/h/3.46/228.00/905.00/190.50/1/0/0/48782/0/none/-1"));
    CHECK_EQ(FormatWindow({ 77, 1, 0, 0, false, { {}, std::nullopt } }),
             std::string("dojo_brc_window instance=77 pull=1 ms=0 chains=0 casting=0 camp_yd=na m=none"));
    std::string targets;
    for (CastOn on : { CastOn::None, CastOn::Self, CastOn::Member, CastOn::Boss, CastOn::Chain, CastOn::Trash })
    {
        WindowMember const member{ 12, Role::Tank, 1.0, {}, false, false, 0, 0, CastSeen{ 7, on, 1 } };
        std::string const line = FormatWindow({ 77, 1, 0, 0, false, { { member }, std::nullopt } });
        std::size_t const at = line.find("/7/");
        targets += at == std::string::npos ? std::string("?") : line.substr(at + 3);
    }
    CHECK_EQ(targets, std::string("none/1self/1member/1boss/1chain/1trash/1"));

    CHECK_EQ(FormatSpill({ 77, 1, 2, 8400, { { 33, Role::Tank, 0, BlowKind::Melee, 0, 900, 100 },
                                              { 12, Role::Dps, 0, BlowKind::Dot, 47843, 5200, 2100 },
                                              { 12, Role::Dps, 26125, BlowKind::Spell, 47468, 1400, 0 },
                                              { 98, Role::Healer, 0, BlowKind::None, 0, 900, 900 } } }),
             std::string("dojo_brc_spill instance=77 pull=1 chain=2 ms=8400 total=8400 early=3100 pets=1400 "
                         "by=12/d/0/dot:47843/5200/2100,12/d/26125/spell:47468/1400/0,33/t/0/melee/900/100,"
                         "98/h/0/none/900/900"));
    CHECK_EQ(FormatSpill({ 77, 1, 1, 0, {} }),
             std::string("dojo_brc_spill instance=77 pull=1 chain=1 ms=0 total=0 early=0 pets=0 by=none"));
}

DOJO_TEST(BrcASpellIsBeingCastOnlyWhileItIsUnderWay)
{
    CHECK_EQ(ReadCasting(std::nullopt, std::nullopt), uint32_t(0));
    CHECK_EQ(ReadCasting(SlotNow{ 48782, true }, std::nullopt), uint32_t(48782));
    CHECK_EQ(ReadCasting(SlotNow{ 47809, false }, std::nullopt), uint32_t(0));      // its bolt is in flight
    CHECK_EQ(ReadCasting(std::nullopt, SlotNow{ 64843, true }), uint32_t(64843));
    CHECK_EQ(ReadCasting(std::nullopt, SlotNow{ 64843, false }), uint32_t(0));      // its channel is over
    CHECK_EQ(ReadCasting(SlotNow{ 47809, false }, SlotNow{ 64843, true }), uint32_t(64843));
    CHECK_EQ(ReadCasting(SlotNow{ 48782, true }, SlotNow{ 64843, true }), uint32_t(48782));
}

DOJO_TEST(BrcRunReadsTheWindowOnlyWhileAChainIsUpOrASkullcrackerComes)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    CHECK(!run.WindowDue(20000));  // his fight alone is not enough
    CHECK(run.Window({}, 20000).empty());
    run.ChainUp(C1, 31000, 3, true);
    CHECK(run.WindowDue(31000));  // at once
    CHECK_EQ(LineOf(run.Window({}, 31000), "dojo_brc_window"),
             std::string("dojo_brc_window instance=77 pull=1 ms=30000 chains=1 casting=0 camp_yd=na m=none"));
    CHECK(!run.WindowDue(31499));
    CHECK(run.Window({}, 31499).empty());
    CHECK(run.WindowDue(31500));
    run.SkullcrackerBegins(1, 5, 4, 3, 5, 32000);
    run.Died(Creature(C1, Id::Chain), 40000);
    CHECK(run.WindowDue(40000));  // the chain is dead, the blow still to come
    CHECK_EQ(LineOf(run.Window({}, 40000), "dojo_brc_window"),
             std::string("dojo_brc_window instance=77 pull=1 ms=39000 chains=0 casting=1 camp_yd=na m=none"));
    run.SkullcrackerLanded({}, 12.0, 44000);
    CHECK(!run.WindowDue(45000));
    run.ChainUp(C2, 66000, 3, true);
    CHECK(run.WindowDue(66000));
    run.ChainChannelEnded(C2, 70000);
    CHECK(!run.WindowDue(71000));  // it holds nobody any more
    run.ChainUp(2103, 101000, 3, true);
    run.SkullcrackerBegins(1, 5, 4, 3, 5, 102000);
    run.Tick(With(Boss::Romogg, Fail), 0, false, 103000);
    CHECK(!run.WindowDue(104000));  // his pull is over, whatever was up
    run.ChainUp(2103, 104500);
    CHECK(!run.WindowDue(105000));  // and a chain that outlives it opens no window
}

DOJO_TEST(BrcWindowCountsEveryChainUp)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.ChainUp(C1, 31000, 3, true);
    run.ChainUp(C2, 32000, 3, true);
    CHECK_EQ(LineOf(run.Window({}, 32000), "dojo_brc_window"),
             std::string("dojo_brc_window instance=77 pull=1 ms=31000 chains=2 casting=0 camp_yd=na m=none"));
    run.Died(Creature(C1, Id::Chain), 33000);
    CHECK_EQ(LineOf(run.Window({}, 33000), "dojo_brc_window"),
             std::string("dojo_brc_window instance=77 pull=1 ms=32000 chains=1 casting=0 camp_yd=na m=none"));
}

DOJO_TEST(BrcWindowTellsEachMembersLastCast)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.MemberCast(P1, 47843, CastOn::Boss, 20000);
    run.MemberCast(P1, 54785, CastOn::Chain, 30500);  // the later one stands
    run.MemberCast(P2, 48071, CastOn::Member, 30900);
    run.ChainUp(C1, 31000, 3, true);
    WindowMember member{ P1, Role::Dps, 5.0, { 1.0f, 2.0f, 3.0f }, true, false, 0, 0, std::nullopt };
    WindowNow now{ { member, member, member }, std::nullopt };
    now.members[1].guid = P2;
    now.members[2].guid = Bot;  // it has cast nothing
    CHECK_EQ(LineOf(run.Window(now, 31000), "dojo_brc_window"),
             std::string("dojo_brc_window instance=77 pull=1 ms=30000 chains=1 casting=0 camp_yd=na "
                         "m=1001/d/5.00/1.00/2.00/3.00/1/0/0/0/54785/chain/500;"
                         "1002/d/5.00/1.00/2.00/3.00/1/0/0/0/48071/member/100;" +
                         std::to_string(Bot) + "/d/5.00/1.00/2.00/3.00/1/0/0/0/0/none/-1"));
}

DOJO_TEST(BrcRunSumsWhatWentIntoRomoggWhileEachChainWasUp)
{
    constexpr uint64_t Pet = 3001;
    constexpr uint64_t Guardian = 3002;
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.Tick(With(Boss::Romogg, InProgress), 0, false, 1000);
    run.PreHit(RomoggGuid, P1, BlowKind::Dot, 47843, 30000);
    run.Spilled(RomoggGuid, P1, P1, Role::Dps, 0, 9999, 30000);  // no chain up yet
    run.ChainUp(C1, 31000, 3, true);
    run.PreHit(RomoggGuid, P1, BlowKind::Dot, 47843, 32000);
    run.Spilled(RomoggGuid, P1, P1, Role::Dps, 0, 1000, 32000);
    run.PreHit(RomoggGuid, P2, BlowKind::Melee, 0, 32999);
    run.Spilled(RomoggGuid, P2, P2, Role::Tank, 0, 5, 32999);
    run.PreHit(RomoggGuid, P2, BlowKind::Melee, 0, 33000);
    run.Spilled(RomoggGuid, P2, P2, Role::Tank, 0, 10, 33000);   // its first two seconds are over
    run.PreHit(RomoggGuid, P1, BlowKind::Dot, 47843, 35000);
    run.Spilled(RomoggGuid, P1, P1, Role::Dps, 0, 700, 35000);   // the same source again
    run.PreHit(RomoggGuid, Pet, BlowKind::Melee, 0, 35000);
    run.Spilled(RomoggGuid, Pet, P1, Role::Dps, 17252, 400, 35000);     // that member's pet: apart
    run.PreHit(RomoggGuid, Guardian, BlowKind::Melee, 0, 35000);
    run.Spilled(RomoggGuid, Guardian, P1, Role::Dps, 15438, 40, 35000);  // and so is another creature of its own
    run.Spilled(RomoggGuid, P2, P2, Role::Tank, 0, 30, 35000);   // no hook of its own came: none
    run.PreHit(RomoggGuid, P2, BlowKind::Melee, 0, 35500);
    run.Spilled(RomoggGuid, P2, P2, Role::Tank, 0, 60, 36000);   // a hook of an earlier ms: a swing that missed
    run.ChainUp(C2, 37000, 3, true);
    run.PreHit(RomoggGuid, P1, BlowKind::Spell, 47809, 38000);
    run.Spilled(RomoggGuid, P1, P1, Role::Dps, 0, 5000, 38000);  // both chains were up: early for the second alone
    run.PreHit(RomoggGuid, Bot, BlowKind::Spell, 47809, 38500);
    run.Spilled(RomoggGuid, Bot, Bot, Role::Dps, 0, 500, 38500);  // the same spell of another member: apart
    run.Died(Creature(C1, Id::Chain), 40000);
    run.PreHit(RomoggGuid, P1, BlowKind::Spell, 47809, 41000);
    run.Spilled(RomoggGuid, P1, P1, Role::Dps, 0, 800, 41000);   // the second chain's alone
    std::vector<std::string> const lines = run.Tick(With(Boss::Romogg, Fail), 0, false, 45000);
    std::vector<std::string> spills;
    for (std::string const& line : lines)
        if (line.rfind("dojo_brc_spill ", 0) == 0)
            spills.push_back(line);
    CHECK_EQ(spills.size(), std::size_t(2));
    CHECK_EQ(spills.size() > 0 ? spills[0] : std::string(),
             "dojo_brc_spill instance=77 pull=1 chain=1 ms=9000 total=7745 early=1005 pets=440 "
             "by=1001/d/0/spell:47809/5000/0,1001/d/0/dot:47843/1700/1000," + std::to_string(Bot) +
                 "/d/0/spell:47809/500/0,1001/d/17252/melee/400/0,1002/t/0/none/90/0,1001/d/15438/melee/40/0,"
                 "1002/t/0/melee/15/5");
    CHECK_EQ(spills.size() > 1 ? spills[1] : std::string(),
             "dojo_brc_spill instance=77 pull=1 chain=2 ms=8000 total=6300 early=5500 pets=0 "
             "by=1001/d/0/spell:47809/5800/5000," + std::to_string(Bot) + "/d/0/spell:47809/500/500");
}

DOJO_TEST(BrcFollowWatchPassesAWalkToTheTankPastTheLanding)
{
    FollowWatch watch;
    CHECK(watch.See({ 0, 45.0, 0.0, false, true }) == FollowResult::Walking);
    CHECK(watch.See({ 1000, 8.0, 7.0, false, true }) == FollowResult::Walking);   // beside it, still above the landing
    CHECK(watch.See({ 2000, 10.1, 7.0, true, true }) == FollowResult::Walking);
    CHECK(watch.See({ 60000, 10.0, 7.0, true, true }) == FollowResult::Pass);
    CHECK(watch.See({ 61000, 90.0, 80.0, false, false }) == FollowResult::Pass);  // the first result stands
}

DOJO_TEST(BrcFollowWatchFailsATeleportADeathAndALateFollower)
{
    {
        FollowWatch watch;
        watch.See({ 0, 45.0, 0.0, false, true });
        CHECK(watch.See({ 1000, 3.0, 15.1, true, true }) == FollowResult::Teleported);  // even when it lands beside it
    }
    {
        FollowWatch watch;
        watch.See({ 0, 45.0, 0.0, false, true });
        CHECK(watch.See({ 3000, 20.0, 40.0, true, true }) == FollowResult::Walking);  // 13.3 yd a second over a late reading
    }
    {
        FollowWatch watch;
        watch.See({ 0, 45.0, 0.0, false, true });
        CHECK(watch.See({ 1000, 45.0, 0.0, false, false }) == FollowResult::Died);
    }
    {
        FollowWatch watch;
        watch.See({ 0, 45.0, 0.0, false, true });
        watch.See({ 59000, 45.0, 0.0, false, true });
        CHECK(watch.See({ 60001, 5.0, 7.0, true, true }) == FollowResult::Late);
    }
}

// What the runtime sees and what the lines say of it: the observer only collects, so these are its rules (review of #772).
DOJO_TEST(BrcReadBossTellsAFightFromACorpseAndAnEvade)
{
    BossNow seen{ 42.5, true, true, false, true, false };
    CHECK(ReadBoss(seen).fighting && ReadBoss(seen).casting && ReadBoss(seen).bossPct == 42.5);
    seen.evading = true;
    CHECK(!ReadBoss(seen).fighting && ReadBoss(seen).bossPct == 42.5);
    seen = { 100.0, true, false, false, false, false };
    CHECK(!ReadBoss(seen).fighting && !ReadBoss(seen).casting && ReadBoss(seen).bossPct == 100.0);
    CHECK(!ReadBoss(std::nullopt).fighting && !ReadBoss(std::nullopt).casting && !ReadBoss(std::nullopt).bossPct);
}

// All five despawn on evade, which leaves them dead at 0 health until the update is over: a wipe is no kill.
DOJO_TEST(BrcReadBossGivesADeadBossItsHealthOnlyWhenItsStateIsDone)
{
    BossNow const killed{ 0.0, false, false, false, false, true };
    CHECK(ReadBoss(killed).bossPct == 0.0 && !ReadBoss(killed).fighting);
    BossNow const despawned{ 0.0, false, true, false, false, false };
    CHECK(!ReadBoss(despawned).bossPct && !ReadBoss(despawned).fighting);
    StateLine const line{ Instance, 1, Boss::Karsh, 9000, At::End, ReadBoss(despawned) };
    CHECK(Fields(FormatState(line)).at("boss_pct") == "na");
}

DOJO_TEST(BrcReadTargetTellsTheBossAChainAndTheRest)
{
    using Target = std::pair<On, uint32_t>;
    CHECK(ReadTarget(std::nullopt) == Target(On::None, 0));
    CHECK(ReadTarget(TargetNow{ true, false, 0 }) == Target(On::None, 0));  // a member, or something a player controls
    CHECK(ReadTarget(TargetNow{ true, false, Id::Chain }) == Target(On::None, 0));
    CHECK(ReadTarget(TargetNow{ false, true, Id::Romogg }) == Target(On::Boss, 0));
    CHECK(ReadTarget(TargetNow{ false, false, Id::Chain }) == Target(On::Chain, 0));
    CHECK(ReadTarget(TargetNow{ false, false, 39982 }) == Target(On::Trash, 39982));  // which mob it is
    CHECK(ReadTarget(TargetNow{ false, false, Id::Zealot }) == Target(On::Trash, Id::Zealot));
}

DOJO_TEST(BrcReadPostTakesAnyLivingZealotsBeamAndNeverTheTank)
{
    Spot const west = { 500.0f, 900.0f, 155.0f };
    Spot const east = { 540.0f, 900.0f, 155.0f };
    Spot const westSource = { 500.0f, 800.0f, 155.0f };
    Spot const eastSource = { 540.0f, 800.0f, 155.0f };
    Spot const eastPost = { 540.0f, 897.0f, 155.0f };
    std::vector<ZealotNow> zealots{ { true, west, westSource }, { true, east, eastSource } };
    CHECK(ReadPost(Role::Dps, eastPost, zealots));
    CHECK(ReadPost(Role::Healer, eastPost, zealots));
    CHECK(!ReadPost(Role::Tank, eastPost, zealots));
    CHECK(!ReadPost(Role::Dps, { 520.0f, 897.0f, 155.0f }, zealots));  // between the two
    zealots[1].source.reset();
    CHECK(!ReadPost(Role::Dps, eastPost, zealots));  // no stalker by it: no beam to stand in
    zealots[1] = { false, east, eastSource };
    CHECK(!ReadPost(Role::Dps, eastPost, zealots));
    CHECK(!ReadPost(Role::Dps, eastPost, {}));
}

DOJO_TEST(BrcReadCutNamesAStunBeforeALockoutAndNothingForAChannelThatRanOut)
{
    using Cut = std::pair<CutBy, uint32_t>;
    CHECK(ReadCut(ChannelCause::Interrupted, 853u, false) == Cut(CutBy::Stun, 853));
    CHECK(ReadCut(ChannelCause::Interrupted, 853u, true) == Cut(CutBy::Stun, 853));
    CHECK(ReadCut(ChannelCause::Interrupted, std::nullopt, true) == Cut(CutBy::Lockout, 0));
    CHECK(ReadCut(ChannelCause::Other, std::nullopt, true) == Cut(CutBy::Lockout, 0));
    CHECK(ReadCut(ChannelCause::Interrupted, std::nullopt, false) == Cut(CutBy::None, 0));
    CHECK(ReadCut(ChannelCause::Expired, 853u, true) == Cut(CutBy::None, 0));  // what is on it then cut nothing
}

namespace
{
FollowInstance Five(uint32_t instance)
{
    return { instance, { { 15, Role::Dps, true, true }, { 11, Role::Tank, true, true }, { 14, Role::Dps, true, true },
                         { 12, Role::Healer, true, true }, { 13, Role::Dps, true, true } } };
}
using Pair = std::pair<uint64_t, uint64_t>;
}  // namespace

DOJO_TEST(BrcFollowPartyIsTheOnePartyItsTankAndItsFirstDamageDealer)
{
    FollowParty party;
    CHECK(party.See({}));
    CHECK(party.Instance() == 0 && !party.Pair());
    CHECK(party.See({ Five(77), Five(78) }));  // two: neither can be told to be the check's
    CHECK(party.Instance() == 0 && !party.Pair());
    CHECK(party.See({ Five(77) }));
    CHECK(party.Instance() == 77 && party.Pair() == Pair(11, 13));
}

// Review I1 on #772: a check whose party never came past the landing must not move a member of the next one.
DOJO_TEST(BrcFollowPartyKeepsItsInstanceAndEndsWhenItsPartyHasLeft)
{
    {
        FollowParty party;
        party.See({ Five(77) });
        CHECK(party.See({ Five(78), Five(77) }));
        CHECK(party.Instance() == 77 && party.Pair() == Pair(11, 13));
        CHECK(!party.See({ Five(78) }));  // replaced
        CHECK(!party.Pair());
        CHECK(!party.See({ Five(77) }));  // gone for good, even if the instance fills again
    }
    {
        FollowParty party;
        party.See({ Five(77) });
        CHECK(!party.See({}));  // empty
    }
    {
        FollowParty party;  // pinned by whoever arrives first, before there is a pair to take
        CHECK(party.See({ { 77, { { 12, Role::Healer, true, true } } } }));
        CHECK(party.Instance() == 77 && !party.Pair());
        CHECK(!party.See({ Five(78) }));
    }
}

DOJO_TEST(BrcFollowPartyTakesOnlyPlayerbotsThatStandThere)
{
    FollowInstance five = Five(77);
    five.players[4].bot = false;  // the damage dealer it would take
    FollowParty party;
    party.See({ five });
    CHECK(party.Pair() == Pair(11, 14));
    five.players[2].ready = false;  // dead, or on its way somewhere
    party.See({ five });
    CHECK(party.Pair() == Pair(11, 15));
    five.players[0].ready = false;
    CHECK(party.See({ five }));
    CHECK(!party.Pair());
    five = Five(77);
    five.players[1].bot = false;
    party.See({ five });
    CHECK(!party.Pair());
}

// Review M9 on #772: the end of one of two overlapping pulls left the trash of the other to join it again.
DOJO_TEST(BrcRunWritesEachTrashJoinOnceWhenPullsOverlap)
{
    Run run(Instance);
    run.Tick(Quiet(), 0, false, 0);
    run.TrashFights(W1, Spawn1, 39978, 500);
    CHECK(!run.Tick(With(Boss::Beauty, InProgress), 0, false, 1000).empty());  // joins her pull
    States both = With(Boss::Beauty, InProgress);
    both[static_cast<std::size_t>(Boss::Karsh)] = InProgress;
    run.Tick(both, 0, false, 2000);
    run.TrashFights(W2, Spawn2, 39980, 2500);
    CHECK(LineOf(run.Tick(both, 0, false, 3000), "dojo_brc_trash").find("boss=karsh") != std::string::npos);
    States karshOnly = With(Boss::Karsh, InProgress);
    karshOnly[static_cast<std::size_t>(Boss::Beauty)] = Fail;
    std::vector<std::string> joins;
    for (std::string const& line : run.Tick(karshOnly, 0, false, 4000))
        if (line.rfind("dojo_brc_trash ", 0) == 0)
            joins.push_back(line);
    // Hers fights on, now in his pull; his own is in it already.
    CHECK_EQ(joins.size(), std::size_t(1));
    CHECK(!joins.empty() && Fields(joins[0]).at("spawn") == "1645010" && Fields(joins[0]).at("boss") == "karsh");
}
