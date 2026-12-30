// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Throne of the Tides observer's pure parts: its lines (the shared fixture tests/fixtures/tott_lines.jsonl, which
// dojo/tests/test_tott_lines_golden.py reads back through the judge) and the run each map 643 instance keeps.

#include "DojoTott.h"
#include "DojoTottHall.h"
#include "DojoTottOzumat.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <array>
#include <cmath>
#include <fstream>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <string>
#include <vector>

using namespace Dojo::Tott;

namespace
{
std::vector<nlohmann::json> LoadTottCases()
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/tott_lines.jsonl", std::ios::binary);
    std::vector<nlohmann::json> cases;
    std::string line;
    while (std::getline(in, line))
        if (!line.empty())
            cases.push_back(nlohmann::json::parse(line));
    return cases;
}

Boss TottBossOf(nlohmann::json const& value)
{
    std::optional<Boss> boss = BossFromName(value.get<std::string>());
    CHECK(boss.has_value());
    return boss.value_or(Boss::Nazjar);
}

PullResult PullResultOf(std::string const& name)
{
    return name == "kill" ? PullResult::Kill : name == "wipe" ? PullResult::Wipe : name == "reset" ? PullResult::Reset
         : name == "lost" ? PullResult::Lost : PullResult::Unknown;
}

std::string TottFormat(nlohmann::json const& c)
{
    std::string const kind = c.at("kind").get<std::string>();
    nlohmann::json const& f = c.at("fields");
    if (kind == "open")
        return FormatOpen(f.at("instance").get<uint32_t>());
    if (kind == "fight")
        return FormatFight({ TottBossOf(f.at("boss")), f.at("pull").get<uint32_t>(), f.at("result") == "kill",
                             f.at("ms").get<uint64_t>(), f.at("tank_loss_pct_s").get<double>() });
    if (kind == "end")
        return FormatEnd({ f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(), TottBossOf(f.at("boss")),
                           PullResultOf(f.at("result")), f.at("ms").get<uint64_t>(),
                           f.at("boss_pct").is_null() ? std::nullopt
                                                      : std::optional<double>(f.at("boss_pct").get<double>()),
                           f.at("alive").is_null() ? std::nullopt
                                                   : std::optional<uint32_t>(f.at("alive").get<uint32_t>()) });
    if (kind == "neptulon")
        return FormatNeptulon(f.at("pull").get<uint32_t>(), f.at("result") == "kill", f.at("min_pct").get<uint32_t>());
    if (kind == "mech")
    {
        Mech mech;
        for (std::size_t i = 0; i < MechNames.size(); ++i)
        {
            MechId const id = static_cast<MechId>(i);
            if (IsRate(id))
                mech.SetRate(id, f.at(MechNames[i]).get<double>());
            else
                mech.values[i] = f.at(MechNames[i]).get<uint32_t>();
        }
        return FormatMech(f.at("instance").get<uint32_t>(), mech);
    }
    if (kind == "flat")
        return FormatFlat(f.at("spell").get<uint32_t>(), f.at("amount").get<int32_t>());
    if (kind == "xp")
        return FormatXpStim(f.at("member").get<uint32_t>(), f.at("level").get<uint32_t>(),
                            f.at("gained").get<uint32_t>(),
                            f.at("gained5").is_null() ? std::nullopt
                                                      : std::optional<uint32_t>(f.at("gained5").get<uint32_t>()),
                            f.at("needed").get<uint32_t>(), f.at("missed").get<uint32_t>(),
                            f.at("paying_kills").get<uint32_t>());
    if (kind == "enslave")
        return FormatEnslave({ f.at("player").get<uint64_t>(), f.at("free_min").get<uint32_t>(),
                               f.at("looks").get<uint32_t>(), f.at("on").get<uint32_t>(),
                               f.at("of").get<uint32_t>() });
    if (kind == "surge")
    {
        auto const ms = [&f](char const* name) {
            return f.at(name).is_null() ? std::nullopt : std::optional<uint64_t>(f.at(name).get<uint64_t>());
        };
        SurgeLine line;
        line.pull = f.at("pull").get<uint32_t>();
        line.lacking = f.at("lacking").get<uint32_t>();
        line.player = f.at("player").get<uint64_t>();
        line.spirit = f.at("spirit") == 1;
        line.diedMs = ms("died_ms");
        line.raisedMs = ms("raised_ms");
        line.renewedMs = ms("renewed_ms");
        line.blowMs = ms("blow_ms");
        return FormatSurge(line);
    }
    if (kind == "wipe")
        return FormatWipeStim(f.at("gossip_back_ms").get<uint32_t>(), f.at("phase2") == 1, f.at("left_over") == 1);
    if (kind == "restart")
        return FormatRestartStim(f.at("ulthok_summoned") == 1, f.at("engaged") == 1, f.at("forced") == 1);
    if (kind == "quickkill")
        return FormatQuickKillStim(TottBossOf(f.at("boss")), f.at("kill_ms").get<uint32_t>(),
                                   f.at("auras_left").get<uint32_t>());
    if (kind == "regen")
        return FormatRegen(f.at("unit") == "sapper" ? RegenUnit::Sapper : RegenUnit::Ozumat,
                           f.at("max").get<uint64_t>(), f.at("half").get<uint64_t>(), f.at("after").get<uint64_t>(),
                           f.at("ms").get<uint64_t>());
    if (kind == "sentries")
        return FormatSentriesStim(f.at("door4_open") == 1, f.at("corruptions").get<uint32_t>());
    if (kind == "elevator")
        return FormatElevatorStim(f.at("members").get<uint32_t>(), f.at("reached").get<uint32_t>(),
                                  f.at("slowest_ms").get<uint32_t>());
    if (kind == "trash")
        return FormatTrash(f.at("instance").get<uint32_t>(),
                           f.at("event") == "join" ? TrashEvent::Join
                           : f.at("event") == "died" ? TrashEvent::Died : TrashEvent::Left,
                           { f.at("entry").get<uint32_t>(), f.at("spawn").get<uint64_t>() },
                           f.at("ms").get<uint64_t>());
    if (kind == "hurt")
        return FormatHurt({ f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(),
                            static_cast<OzumatPhase>(f.at("phase").get<int>()), f.at("player").get<uint64_t>(),
                            f.at("from").get<uint32_t>(),
                            f.at("spell").is_null() ? std::nullopt
                                                    : std::optional<uint32_t>(f.at("spell").get<uint32_t>()),
                            f.at("hits").get<uint32_t>(), f.at("damage").get<uint64_t>(),
                            f.at("hit_max").get<uint32_t>() });
    if (kind == "dealt")
        return FormatDealt({ f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(),
                             static_cast<OzumatPhase>(f.at("phase").get<int>()), f.at("player").get<uint64_t>(),
                             f.at("to").get<uint32_t>(), f.at("hits").get<uint32_t>(), f.at("damage").get<uint64_t>(),
                             f.at("hit_max").get<uint32_t>() });
    if (kind == "pace")
        return FormatPace({ f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(),
                            f.at("player").get<uint64_t>(), f.at("s").get<uint32_t>(), f.at("moving").get<uint32_t>(),
                            f.at("idle").get<uint32_t>() });
    if (kind == "hall")
    {
        // The line counts the ten: those in `living` live, the first of the others are absent, the rest dead.
        HallLine line{ f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(), {}, {} };
        std::set<uint32_t> const living = f.at("living").get<std::set<uint32_t>>();
        uint32_t absent = f.at("absent").get<uint32_t>();
        for (uint32_t const spawn : Id::HallSpawns)
            if (living.count(spawn))
                line.living.insert(spawn);
            else if (absent)
                --absent;
            else
                line.died.insert(spawn);
        return FormatHall(line);
    }
    if (kind == "sapper")
        return FormatSapper({ f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(),
                              f.at("sapper").get<uint32_t>(), f.at("event") == "died", f.at("pct").get<double>(),
                              f.at("ms").get<uint64_t>() });
    if (kind == "beast" || kind == "beast_other")
        return FormatBeast({ f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(),
                             f.at("beast").get<uint32_t>(),
                             f.at("event") == "comes" ? BeastEvent::Comes
                             : f.at("event") == "turns" ? BeastEvent::Turns
                             : f.at("event") == "died" ? BeastEvent::Died : BeastEvent::Gone,
                             f.at("after").is_null()  ? After{}
                             : f.at("after") == "pet" ? After{ AfterKind::Pet, 0 }
                             : f.at("after") == "npc" ? After{ AfterKind::Npc, 0 }
                                                      : After{ AfterKind::Player, f.at("after").get<uint64_t>() },
                             f.at("alive").get<uint32_t>(), f.at("ms").get<uint64_t>() });
    if (kind == "death")
        return FormatDeath({ f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(),
                             static_cast<OzumatPhase>(f.at("phase").get<uint32_t>()), f.at("player").get<uint64_t>(),
                             f.at("ms").get<uint64_t>() });
    if (kind == "puddle")
        return FormatPuddle(f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(),
                            f.at("player").get<uint64_t>(), f.at("s").get<uint32_t>());
    return "unknown kind " + kind;
}
}  // namespace

DOJO_TEST(TottLinesMatchTheSharedFixture)
{
    std::vector<nlohmann::json> const cases = LoadTottCases();
    CHECK_EQ(cases.size(), std::size_t(48));
    for (nlohmann::json const& c : cases)
        CHECK_EQ(TottFormat(c), c.at("line").get<std::string>());
}

DOJO_TEST(TottBossNamesRoundTrip)
{
    for (Boss boss : { Boss::Nazjar, Boss::Ulthok, Boss::Ghursha, Boss::Ozumat })
        CHECK(BossFromName(BossName(boss)) == boss);
    CHECK(!BossFromName("romogg").has_value());
    CHECK(!BossFromName("").has_value());
}

DOJO_TEST(TottMechRatesAreWrittenAsRates)
{
    Mech mech;
    mech.SetRate(MechId::AbsorbHealPct, -1.0);  // nothing measurable: the judge reads "invalid" as no data
    mech.SetRate(MechId::OzumatReach, 80.004);
    std::string const line = FormatMech(5, mech);
    CHECK(line.find(" absorb_heal_pct=invalid ") != std::string::npos);
    CHECK(line.find(" ozumat_reach=80.00 ") != std::string::npos);
    CHECK(IsRate(MechId::AbsorbHealPct) && IsRate(MechId::OzumatReach) && !IsRate(MechId::DoneMask));
}

namespace
{
namespace Enc = Dojo::Dungeon::Encounter;
using TottStates = std::array<uint8_t, BossCount>;
constexpr uint32_t TottInstance = 643000;
constexpr uint64_t A = 11, B = 12, C = 13, D = 14;
constexpr uint64_t Mob1 = 31, Mob2 = 32, Mob3 = 33, Mob4 = 34;

TottStates Calm() { return TottStates{ Enc::NotStarted, Enc::NotStarted, Enc::NotStarted, Enc::NotStarted }; }

TottStates Only(Boss boss, uint8_t state)
{
    TottStates states = Calm();
    states[std::size_t(boss)] = state;
    return states;
}

Who TottPlayer(uint64_t guid) { return Who{ guid, 0 }; }
Who Mob(uint64_t guid, uint32_t entry) { return Who{ guid, entry }; }

std::map<std::string, std::string> TottFields(std::string const& line)
{
    std::map<std::string, std::string> out;
    std::istringstream in(line);
    std::string word;
    while (in >> word)
        if (std::size_t const eq = word.find('='); eq != std::string::npos)
            out[word.substr(0, eq)] = word.substr(eq + 1);
    return out;
}

// The mech line the run closes with, as fields: the last line and the only mech line.
std::map<std::string, std::string> MechOf(Run& run, uint64_t nowMs = 3600000)
{
    std::vector<std::string> const lines = run.Close(nowMs);
    CHECK(!lines.empty());
    if (lines.empty())
        return {};
    CHECK(lines.back().rfind("dojo_tott_mech instance=643000 ", 0) == 0);
    return TottFields(lines.back());
}

// One pull: engaged at startMs, ended (Done a kill, Fail a wipe) at endMs, both read with the same sample.
std::vector<std::string> TottPull(Run& run, Boss boss, uint64_t startMs, uint64_t endMs, uint8_t end,
                                  Sample const& sample = {})
{
    run.Tick(Only(boss, Enc::InProgress), sample, startMs);
    return run.Tick(Only(boss, end), sample, endMs);
}
}  // namespace

DOJO_TEST(TottRunWritesAFightLinePerPullAndTheMechLineAtClose)
{
    Run run(TottInstance);
    CHECK_EQ(run.Instance(), TottInstance);
    CHECK(run.Tick(Calm(), {}, 0).empty());
    CHECK(run.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 1000).empty());
    run.TankDamage(50, 1000, 1000);  // 5% of the tank's health
    std::vector<std::string> const lines = run.Tick(Only(Boss::Ulthok, Enc::Done), {}, 11000);
    CHECK_EQ(lines.size(), std::size_t(2));  // the end line after it
    CHECK(!lines.empty() &&
          lines[0] == "dojo_tott_fight boss=ulthok pull=1 result=kill ms=10000 tank_loss_pct_s=0.50");
    std::map<std::string, std::string> const mech = MechOf(run, 12000);
    CHECK_EQ(mech.at("done_mask"), std::string("2"));  // the last reading: Ulthok's bit
    CHECK(run.Close(13000).empty());
}

DOJO_TEST(TottRunReadsTheBossesOnceMoreAsThePartyLeaves)
{
    Run run(TottInstance);
    run.Tick(Calm(), {}, 0);
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), {}, 1000);
    std::vector<std::string> const lines = run.Close(Only(Boss::Ghursha, Enc::Done), {}, 30500);
    CHECK_EQ(lines.size(), std::size_t(3));
    CHECK(!lines.empty() && TottFields(lines[0]).at("result") == "kill");
    CHECK(!lines.empty() && TottFields(lines.back()).at("done_mask") == "4");

    Run lost(TottInstance);  // still fighting as the party left: lost
    lost.Tick(Calm(), {}, 0);
    lost.Tick(Only(Boss::Nazjar, Enc::InProgress), {}, 1000);
    std::vector<std::string> const left = lost.Close(4000);
    CHECK_EQ(left.size(), std::size_t(3));
    CHECK(!left.empty() && left[0] == "dojo_tott_fight boss=nazjar pull=1 result=wipe ms=3000 tank_loss_pct_s=0.00");
    CHECK(!left.empty() && TottFields(left.back()).at("done_mask") == "0");
}

namespace
{
// A fresh instance as its first player enters: no boss has loaded, so each encounter is to be decided (the core's 5).
TottStates Fresh() { return TottStates{ 5, 5, 5, 5 }; }

std::string TottFight(std::vector<std::string> const& lines)
{
    for (std::string const& line : lines)
        if (line.rfind("dojo_tott_fight ", 0) == 0)
            return line;
    return {};
}
}  // namespace

DOJO_TEST(TottRunCountsAPullBegunBeforeItsFirstTick)
{
    for (std::size_t i = 0; i < BossCount; ++i)
    {
        Boss const boss = static_cast<Boss>(i);
        for (TottStates const& entry : { Fresh(), Calm() })
        {
            Run run(TottInstance);
            run.Baseline(entry, 0, 0);
            CHECK(run.Tick(Only(boss, Enc::InProgress), {}, 1000).empty());
            run.TankDamage(50, 1000, 1000);  // 5% of the tank's health, in the pull
            CHECK_EQ(TottFight(run.Tick(Only(boss, Enc::Done), {}, 3000)),
                     std::string("dojo_tott_fight boss=") + BossName(boss) +
                         " pull=1 result=kill ms=2000 tank_loss_pct_s=2.50");
        }
    }
}

DOJO_TEST(TottRunHasNoLineForABossDoneAsItOpened)
{
    Run run(TottInstance);
    run.Baseline(Only(Boss::Nazjar, Enc::Done), 0, 0);  // a saved instance
    CHECK(run.Tick(Only(Boss::Nazjar, Enc::Done), {}, 1000).empty());
    TottStates next = Only(Boss::Nazjar, Enc::Done);
    next[std::size_t(Boss::Ulthok)] = Enc::InProgress;
    CHECK(run.Tick(next, {}, 2000).empty());
    next[std::size_t(Boss::Ulthok)] = Enc::Done;
    CHECK_EQ(TottFight(run.Tick(next, {}, 5000)),
             std::string("dojo_tott_fight boss=ulthok pull=1 result=kill ms=3000 tank_loss_pct_s=0.00"));
    CHECK_EQ(MechOf(run, 6000).at("done_mask"), std::string("3"));

    Run unread(TottInstance);  // its map unloads before a tick: the entry is all it read
    unread.Baseline(Only(Boss::Nazjar, Enc::Done), 0, 0);
    CHECK_EQ(MechOf(unread, 500).at("done_mask"), std::string("1"));
}

// A boss a stimulus or a stage sets done before the first tick, without a fight: no line, and no count but the mask's.
DOJO_TEST(TottRunCountsNothingForABossSetDoneBeforeItsFirstTick)
{
    Run run(TottInstance);
    run.Baseline(Fresh(), 0, 0);
    CHECK(run.Tick(Only(Boss::Ghursha, Enc::Done), {}, 1000).empty());
    std::map<std::string, std::string> mech = MechOf(run, 2000);
    CHECK_EQ(mech.at("done_mask"), std::string("4"));
    Run plain(TottInstance);
    plain.Baseline(Fresh(), 0, 0);
    CHECK(plain.Tick(Calm(), {}, 1000).empty());
    std::map<std::string, std::string> const none = MechOf(plain, 2000);
    mech["done_mask"] = none.at("done_mask");
    CHECK(mech == none);
}

DOJO_TEST(TottRunKeepsItsBaselineAsTheRestOfThePartyEnters)
{
    Run run(TottInstance);
    run.Baseline(Fresh(), 0, 0);
    run.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 1000);
    run.Baseline(Calm(), Id::UlthokArrived, 1500);  // neither his end nor a new start, nor past the defense
    run.Baseline(Only(Boss::Ulthok, Enc::Done), Id::UlthokArrived, 1600);
    Sample used;
    used.progress = Id::DefenseSystemUsed;
    CHECK_EQ(TottFight(run.Tick(Only(Boss::Ulthok, Enc::Done), used, 5000)),
             std::string("dojo_tott_fight boss=ulthok pull=1 result=kill ms=4000 tank_loss_pct_s=0.00"));
    CHECK_EQ(MechOf(run, 6000).at("defense_used"), std::string("1"));
}

// Everybody out of the instance and in again: the first run closes with the pull it saw, and the second, opened on a
// boss still in its fight, neither writes that pull again nor misses the next.
DOJO_TEST(TottRunOpenedAgainWritesEachPullOnce)
{
    Run first(TottInstance);
    first.Baseline(Fresh(), 0, 0);
    first.Tick(Only(Boss::Nazjar, Enc::InProgress), {}, 1000);
    CHECK_EQ(TottFight(first.Close(Only(Boss::Nazjar, Enc::InProgress), {}, 4000)),
             std::string("dojo_tott_fight boss=nazjar pull=1 result=wipe ms=3000 tank_loss_pct_s=0.00"));

    Run second(TottInstance);
    second.Baseline(Only(Boss::Nazjar, Enc::InProgress), 0, 5000);
    CHECK(second.Tick(Only(Boss::Nazjar, Enc::InProgress), {}, 6000).empty());
    CHECK(second.Tick(Calm(), {}, 7000).empty());
    CHECK(second.Tick(Only(Boss::Nazjar, Enc::InProgress), {}, 8000).empty());
    CHECK_EQ(TottFight(second.Tick(Only(Boss::Nazjar, Enc::Done), {}, 10000)),
             std::string("dojo_tott_fight boss=nazjar pull=1 result=kill ms=2000 tank_loss_pct_s=0.00"));
}

// The defense system used before the first tick, as the restart stimulus' first half does: this run's, timed from the
// entry (C2 errs long). Past it as the party enters, it is not.
DOJO_TEST(TottRunSeesTheDefenseUsedBeforeItsFirstTick)
{
    Sample sample;
    sample.progress = Id::DefenseSystemUsed;
    Run run(TottInstance);
    run.Baseline(Fresh(), 0, 500);
    run.Tick(Only(Boss::Nazjar, Enc::Done), sample, 1500);
    sample.progress = Id::UlthokArrived;
    run.Tick(Only(Boss::Nazjar, Enc::Done), sample, 4500);
    std::map<std::string, std::string> const mech = MechOf(run, 5000);
    CHECK_EQ(mech.at("defense_used"), std::string("1"));
    CHECK_EQ(mech.at("ulthok_summoned"), std::string("1"));
    CHECK_EQ(mech.at("ulthok_after_defense_ms"), std::string("4000"));

    Run later(TottInstance);
    later.Baseline(Only(Boss::Nazjar, Enc::Done), Id::DefenseSystemUsed, 500);
    later.Tick(Only(Boss::Nazjar, Enc::Done), sample, 1500);
    std::map<std::string, std::string> const after = MechOf(later, 5000);
    CHECK_EQ(after.at("defense_used"), std::string("0"));
    CHECK_EQ(after.at("ulthok_summoned"), std::string("0"));
}

DOJO_TEST(TottRunWritesANeptulonLineAfterEachOzumatFightLine)
{
    Run run(TottInstance);
    Sample sample;
    sample.neptulonAlive = true;
    sample.neptulonHealth = 100;
    sample.neptulonMaxHealth = 100;
    run.Tick(Calm(), sample, 0);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    sample.neptulonHealth = 2996;
    sample.neptulonMaxHealth = 10000;  // 29.96%: a floor bar reads it down, 29
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 2000);
    sample.neptulonHealth = 10000;
    std::vector<std::string> lines = run.Tick(Only(Boss::Ozumat, Enc::Fail), sample, 3000);
    CHECK_EQ(lines.size(), std::size_t(3));
    CHECK(lines.size() == 3 && lines[0].rfind("dojo_tott_fight boss=ozumat pull=1 result=wipe ", 0) == 0);
    CHECK(lines.size() == 3 && lines[1] == "dojo_tott_neptulon pull=1 result=wipe min_pct=29");
    CHECK(lines.size() == 3 && lines[2].rfind("dojo_tott_end instance=643000 pull=1 boss=ozumat ", 0) == 0);

    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 10000);  // a pull starts from his health then
    sample.neptulonAlive = false;  // dead, whatever health the unit still shows
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 11000);
    lines = run.Tick(Only(Boss::Ozumat, Enc::Done), sample, 12000);
    CHECK(lines.size() == 3 && lines[1] == "dojo_tott_neptulon pull=2 result=kill min_pct=0");

    Run dies(TottInstance);  // his death fails the attempt before a sample can read it: 0
    sample.neptulonAlive = true;
    sample.neptulonHealth = 6000;
    dies.Tick(Calm(), sample, 0);
    dies.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    dies.Died(Mob(Mob1, Id::Neptulon), 1500);
    lines = dies.Tick(Only(Boss::Ozumat, Enc::Fail), sample, 2000);
    CHECK(lines.size() == 3 && lines[1] == "dojo_tott_neptulon pull=1 result=wipe min_pct=0");

    Run lost(TottInstance);
    sample.neptulonAlive = true;
    sample.neptulonHealth = 5000;
    lost.Tick(Calm(), sample, 0);
    lost.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    lines = lost.Close(5000);
    CHECK_EQ(lines.size(), std::size_t(4));
    CHECK(lines.size() == 4 && lines[1] == "dojo_tott_neptulon pull=1 result=wipe min_pct=50");
}

DOJO_TEST(TottRunWritesHowEachPullEnded)
{
    Run run(TottInstance);
    Sample sample;
    auto see = [&sample](std::optional<double> pct, std::optional<uint32_t> alive) -> Sample const& {
        sample.bossPct[std::size_t(Boss::Ulthok)] = pct;
        sample.alive = alive;
        return sample;
    };
    auto last = [](std::vector<std::string> const& lines) { return lines.empty() ? std::string() : lines.back(); };
    run.Tick(Calm(), see(100.0, 5), 0);
    run.Tick(Only(Boss::Ulthok, Enc::InProgress), see(100.0, 5), 1000);
    run.Tick(Only(Boss::Ulthok, Enc::InProgress), see(41.5, 1), 9000);
    // He evades and is whole again in the second his wipe is seen.
    CHECK_EQ(last(run.Tick(Only(Boss::Ulthok, Enc::Fail), see(100.0, 0), 10000)),
             std::string("dojo_tott_end instance=643000 pull=1 boss=ulthok result=wipe ms=9000 "
                         "boss_pct=41.50 alive=0"));
    run.Tick(Only(Boss::Ulthok, Enc::InProgress), see(77.0, 5), 20000);
    CHECK_EQ(last(run.Tick(Only(Boss::Ulthok, Enc::Fail), see(100.0, 2), 21000)),
             std::string("dojo_tott_end instance=643000 pull=2 boss=ulthok result=reset ms=1000 "
                         "boss_pct=77.00 alive=2"));
    run.Tick(Only(Boss::Ulthok, Enc::InProgress), see(1.5, 5), 30000);
    CHECK_EQ(last(run.Tick(Only(Boss::Ulthok, Enc::Done), see(std::nullopt, 4), 31000)),
             std::string("dojo_tott_end instance=643000 pull=3 boss=ulthok result=kill ms=1000 boss_pct=1.50 alive=4"));

    Run lost(TottInstance);  // the party left mid-fight: what the last second with it showed
    lost.Tick(Calm(), see(100.0, 5), 0);
    lost.Tick(Only(Boss::Ulthok, Enc::InProgress), see(88.0, 3), 1000);
    std::vector<std::string> const left =
        lost.Close(Only(Boss::Ulthok, Enc::InProgress), see(88.0, std::nullopt), 3000);
    CHECK(left.size() == 3 && left[1] == "dojo_tott_end instance=643000 pull=1 boss=ulthok result=lost ms=2000 "
                                         "boss_pct=88.00 alive=3");

    // Ghur'sha, seed 43 (2026-12-30): the encounter stayed on after the last death, and the party left raised.
    Run raised(TottInstance);
    raised.Tick(Calm(), see(100.0, 5), 0);
    raised.Tick(Only(Boss::Ulthok, Enc::InProgress), see(88.0, 5), 1000);
    raised.Tick(Only(Boss::Ulthok, Enc::InProgress), see(53.26, 0), 9000);
    raised.Tick(Only(Boss::Ulthok, Enc::InProgress), see(60.0, 0), 10000);  // the first second all were dead stands
    raised.Tick(Only(Boss::Ulthok, Enc::InProgress), see(100.0, 5), 23000);
    std::vector<std::string> const after =
        raised.Close(Only(Boss::Ulthok, Enc::InProgress), see(100.0, 5), 24000);
    CHECK_EQ(after.size(), std::size_t(3));
    CHECK_EQ(after.size() == 3 ? after[0] : "",  // the judge's line stays the whole pull's
             std::string("dojo_tott_fight boss=ulthok pull=1 result=wipe ms=23000 tank_loss_pct_s=0.00"));
    CHECK_EQ(after.size() == 3 ? after[1] : "",
             std::string("dojo_tott_end instance=643000 pull=1 boss=ulthok result=wipe ms=8000 "
                         "boss_pct=53.26 alive=0"));

    Run stood(TottInstance);  // one stands up again before the encounter ends itself: still a wipe, at its own time
    stood.Tick(Calm(), see(100.0, 5), 0);
    stood.Tick(Only(Boss::Ulthok, Enc::InProgress), see(88.0, 5), 1000);
    stood.Tick(Only(Boss::Ulthok, Enc::InProgress), see(70.0, 0), 4000);
    CHECK_EQ(last(stood.Tick(Only(Boss::Ulthok, Enc::Fail), see(100.0, 1), 6000)),
             std::string("dojo_tott_end instance=643000 pull=1 boss=ulthok result=wipe ms=5000 "
                         "boss_pct=70.00 alive=0"));
    stood.Tick(Only(Boss::Ulthok, Enc::InProgress), see(77.0, 5), 20000);  // the next pull knows nothing of it
    CHECK_EQ(last(stood.Tick(Only(Boss::Ulthok, Enc::Fail), see(100.0, 2), 21000)),
             std::string("dojo_tott_end instance=643000 pull=2 boss=ulthok result=reset ms=1000 "
                         "boss_pct=77.00 alive=2"));

    Run won(TottInstance);  // the last one dead with him, or a member back in time: a kill is a kill
    won.Tick(Calm(), see(100.0, 5), 0);
    won.Tick(Only(Boss::Ulthok, Enc::InProgress), see(1.5, 0), 1000);
    CHECK_EQ(last(won.Tick(Only(Boss::Ulthok, Enc::Done), see(std::nullopt, 1), 2000)),
             std::string("dojo_tott_end instance=643000 pull=1 boss=ulthok result=kill ms=1000 boss_pct=1.50 alive=1"));

    Run blind(TottInstance);  // nothing read: never a wipe by default
    blind.Tick(Calm(), {}, 0);
    CHECK_EQ(last(TottPull(blind, Boss::Nazjar, 1000, 5000, Enc::Fail)),
             std::string("dojo_tott_end instance=643000 pull=1 boss=nazjar result=unknown ms=4000 "
                         "boss_pct=na alive=na"));
}

DOJO_TEST(TottRunKeepsNazjarsCountsFromHerKillPull)
{
    Run run(TottInstance);
    run.Tick(Calm(), {}, 0);
    run.Cast(Id::Nazjar, Id::WaterspoutShield);  // before any pull
    run.Tick(Only(Boss::Nazjar, Enc::InProgress), {}, 1000);
    run.Cast(Id::Nazjar, Id::WaterspoutShield);
    run.SpellHit(TottPlayer(A), Id::GeyserEruption, 1500);
    run.Interrupted(Id::Nazjar, Id::ShockBlast);
    run.Tick(Only(Boss::Nazjar, Enc::Fail), {}, 5000);  // a wipe: its counts go
    run.Tick(Only(Boss::Nazjar, Enc::InProgress), {}, 10000);
    run.Cast(Id::Nazjar, Id::WaterspoutShield);
    run.Cast(Id::Nazjar, Id::WaterspoutShield);
    run.Cast(Id::Ulthok, Id::WaterspoutShield);  // not hers
    run.Cast(Id::Nazjar, Id::ShockBlast);        // a cast that went off is no interrupt
    run.Interrupted(Id::Nazjar, Id::ShockBlast);
    run.Interrupted(Id::Nazjar, Id::GeyserEruption);
    run.SpellHit(TottPlayer(B), Id::GeyserEruption, 12000);
    run.SpellHit(Mob(Mob1, Id::Sentry), Id::GeyserEruption, 12000);  // not a player
    run.Tick(Only(Boss::Nazjar, Enc::Done), {}, 20000);
    run.Cast(Id::Nazjar, Id::WaterspoutShield);  // after her kill
    run.SpellHit(TottPlayer(B), Id::GeyserEruption, 21000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("nazjar_shields"), std::string("2"));
    CHECK_EQ(mech.at("geyser_hits"), std::string("1"));
    CHECK_EQ(mech.at("shock_interrupts"), std::string("1"));
}

DOJO_TEST(TottRunMeasuresTheLongestDarkFissureStreak)
{
    Run run(TottInstance);
    run.Tick(Calm(), {}, 0);
    run.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 1000);
    for (uint64_t t = 2000; t <= 6000; t += 1000)
        run.SpellHit(TottPlayer(A), Id::FissureDamage, t);  // five in a row in a lost pull
    run.Tick(Only(Boss::Ulthok, Enc::Fail), {}, 7000);
    run.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 10000);
    for (uint64_t t : { 11000, 12000, 13000, 15000 })
        run.SpellHit(TottPlayer(A), Id::FissureDamage, t);  // three, then a gap of two seconds
    for (uint64_t t : { 11500, 13000, 14501 })
        run.SpellHit(TottPlayer(B), Id::FissureDamage, t);  // 1500 ms keeps a streak, 1501 ends it
    run.SpellHit(Mob(Mob1, Id::Sentry), Id::FissureDamage, 11000);
    run.Tick(Only(Boss::Ulthok, Enc::Done), {}, 30000);
    CHECK_EQ(MechOf(run).at("fissure_streak_s_max"), std::string("3"));
}

// Each Dark Fissure ticks 76085 as its own caster (Ulthok.cpp's spell_ulthok_dark_fissure). A player's streak is the
// most of one fissure's ticks on him and of the seconds his hits from any fissure span, whole, plus the first.
constexpr uint64_t FissureOne = 0xF1550001, FissureTwo = 0xF1550002;

DOJO_TEST(TottRunCountsADarkFissureStreakInSecondsNotHits)
{
    Run run(TottInstance);
    run.Tick(Calm(), {}, 0);
    run.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 1000);
    for (uint64_t t : { 2000, 3000 })
    {
        run.SpellHit(TottPlayer(A), Id::FissureDamage, t, FissureOne);  // two overlapping fissures: two seconds
        run.SpellHit(TottPlayer(A), Id::FissureDamage, t + 400, FissureTwo);
    }
    for (uint64_t t : { 10000, 11020, 11980 })
        run.SpellHit(TottPlayer(B), Id::FissureDamage, t, FissureOne);  // one fissure's clock, late and early: three
    run.SpellHit(TottPlayer(B), Id::FissureDamage, 11980, FissureOne);  // a tick that hits twice is still one second
    run.Tick(Only(Boss::Ulthok, Enc::Done), {}, 30000);
    CHECK_EQ(MechOf(run).at("fissure_streak_s_max"), std::string("3"));
}

// #688 review r2 N1: whatever the offset between two overlapping fissures' ticks, each second in them counts once.
DOJO_TEST(TottRunReadsEachDarkFissuresOwnStreak)
{
    for (uint64_t offset : { 0, 1, 250, 400, 499, 500, 600, 750, 900, 999 })
    {
        Run run(TottInstance);
        run.Tick(Calm(), {}, 0);
        run.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 1000);
        for (uint64_t t : { 2000, 3000 })
        {
            run.SpellHit(TottPlayer(A), Id::FissureDamage, t, FissureOne);
            run.SpellHit(TottPlayer(A), Id::FissureDamage, t + offset, FissureTwo);
        }
        run.Tick(Only(Boss::Ulthok, Enc::Done), {}, 30000);
        CHECK_MSG(MechOf(run).at("fissure_streak_s_max") == "2", "offset " + std::to_string(offset));
    }

    Run review(TottInstance);  // the review's case: 2000, 2600, 3000, 3600 is two seconds, not three
    review.Tick(Calm(), {}, 0);
    review.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 1000);
    review.SpellHit(TottPlayer(A), Id::FissureDamage, 2000, FissureOne);
    review.SpellHit(TottPlayer(A), Id::FissureDamage, 2600, FissureTwo);
    review.SpellHit(TottPlayer(A), Id::FissureDamage, 3000, FissureOne);
    review.SpellHit(TottPlayer(A), Id::FissureDamage, 3600, FissureTwo);
    review.Tick(Only(Boss::Ulthok, Enc::Done), {}, 30000);
    CHECK_EQ(MechOf(review).at("fissure_streak_s_max"), std::string("2"));

    Run longer(TottInstance);  // a third second in one fissure is three, the other's ticks beside it or not
    longer.Tick(Calm(), {}, 0);
    longer.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 1000);
    for (uint64_t t : { 2000, 3000, 4000 })
        longer.SpellHit(TottPlayer(A), Id::FissureDamage, t, FissureOne);
    for (uint64_t t : { 2600, 3600 })
        longer.SpellHit(TottPlayer(A), Id::FissureDamage, t, FissureTwo);
    longer.Tick(Only(Boss::Ulthok, Enc::Done), {}, 30000);
    CHECK_EQ(MechOf(longer).at("fissure_streak_s_max"), std::string("3"));

    Run apart(TottInstance);  // two fissures, two players: neither's streak is the other's
    apart.Tick(Calm(), {}, 0);
    apart.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 1000);
    for (uint64_t t : { 2000, 3000 })
    {
        apart.SpellHit(TottPlayer(A), Id::FissureDamage, t, FissureOne);
        apart.SpellHit(TottPlayer(B), Id::FissureDamage, t + 500, FissureOne);
    }
    apart.Tick(Only(Boss::Ulthok, Enc::Done), {}, 30000);
    CHECK_EQ(MechOf(apart).at("fissure_streak_s_max"), std::string("2"));
}

// #688 review r2, the PM's ruling: a player who steps from one fissure straight into another is still in Dark Fissure,
// so his streak carries across them; a gap over 1.5 s between his hits ends it.
DOJO_TEST(TottRunCarriesADarkFissureStreakIntoTheNextFissure)
{
    Run across(TottInstance);
    across.Tick(Calm(), {}, 0);
    across.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 1000);
    for (uint64_t t : { 2000, 3000 })
        across.SpellHit(TottPlayer(A), Id::FissureDamage, t, FissureOne);
    for (uint64_t t : { 3600, 4600 })
        across.SpellHit(TottPlayer(A), Id::FissureDamage, t, FissureTwo);
    across.Tick(Only(Boss::Ulthok, Enc::Done), {}, 30000);
    CHECK_EQ(MechOf(across).at("fissure_streak_s_max"), std::string("3"));

    Run apart(TottInstance);
    apart.Tick(Calm(), {}, 0);
    apart.Tick(Only(Boss::Ulthok, Enc::InProgress), {}, 1000);
    for (uint64_t t : { 2000, 3000 })
        apart.SpellHit(TottPlayer(A), Id::FissureDamage, t, FissureOne);
    for (uint64_t t : { 4600, 5600 })
        apart.SpellHit(TottPlayer(A), Id::FissureDamage, t, FissureTwo);
    apart.Tick(Only(Boss::Ulthok, Enc::Done), {}, 30000);
    CHECK_EQ(MechOf(apart).at("fissure_streak_s_max"), std::string("2"));
}

// The hook carries his health as the hold leaves him: the next second's sample is too late, since the core gives a
// creature out of combat a third of its health every two seconds.
DOJO_TEST(TottRunReadsErunakAsHisHoldEnds)
{
    Run run(TottInstance);
    Sample sample;
    run.Tick(Calm(), sample, 0);
    run.AuraRemoved(Mob(Mob1, Id::Erunak), Id::ErunakHeld, 500, 900, 2001);  // outside a pull
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), sample, 1000);
    run.AuraRemoved(Mob(Mob1, Id::Erunak), Id::ErunakHeld, 2000, 2000, 2001);  // Ghur'sha's evade despawns him
    run.Tick(Only(Boss::Ghursha, Enc::Fail), sample, 3000);
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), sample, 10000);
    run.AuraRemoved(Mob(Mob2, Id::Ghursha), Id::ErunakHeld, 20000, 1600, 2001);     // not on him
    run.AuraRemoved(Mob(Mob1, Id::Erunak), Id::UnrelentingAgony, 20100, 1700, 2001);  // not his hold
    // His floor, ceil(2001 / 2): 50.02%, read 50.
    CHECK(run.AuraRemoved(Mob(Mob1, Id::Erunak), Id::ErunakHeld, 20500, 1001, 2001).empty());
    run.AuraRemoved(Mob(Mob1, Id::Erunak), Id::ErunakHeld, 22000, 400, 2001);  // a later one changes nothing
    sample.erunakFriendly = true;
    run.Tick(Only(Boss::Ghursha, Enc::Done), sample, 40000);
    std::map<std::string, std::string> mech = MechOf(run);
    CHECK_EQ(mech.at("erunak_release_pct"), std::string("50"));
    CHECK_EQ(mech.at("erunak_friendly"), std::string("1"));

    Run held(TottInstance);  // never let go: 0, and the friendly reading is Ghur'sha's done
    sample.erunakFriendly = false;
    held.Tick(Calm(), sample, 0);
    TottPull(held, Boss::Ghursha, 1000, 9000, Enc::Done, sample);
    mech = MechOf(held);
    CHECK_EQ(mech.at("erunak_release_pct"), std::string("0"));
    CHECK_EQ(mech.at("erunak_friendly"), std::string("0"));

    Run low(TottInstance);  // a release always reads at least 1: only "never" reads 0
    low.Tick(Calm(), sample, 0);
    low.Tick(Only(Boss::Ghursha, Enc::InProgress), sample, 1000);
    low.AuraRemoved(Mob(Mob1, Id::Erunak), Id::ErunakHeld, 1500, 1, 1000);
    low.Tick(Only(Boss::Ghursha, Enc::Done), sample, 3000);
    CHECK_EQ(MechOf(low).at("erunak_release_pct"), std::string("1"));
}

DOJO_TEST(TottRunSumsAbsorbMagicHealsAsAShareOfGhurshasHealth)
{
    Run run(TottInstance);
    run.Tick(Calm(), {}, 0);
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), {}, 1000);
    run.Heal(Id::Ghursha, Id::AbsorbMagicHeal, 50000, 100000);
    run.Tick(Only(Boss::Ghursha, Enc::Fail), {}, 5000);  // a wipe: its heals go
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), {}, 10000);
    run.Heal(Id::Ghursha, Id::AbsorbMagicHeal, 2500, 100000);
    run.Heal(Id::Ghursha, Id::AbsorbMagicHeal, 1250, 100000);
    run.Heal(Id::Ghursha, 12345, 9999, 100000);              // another heal
    run.Heal(Id::Erunak, Id::AbsorbMagicHeal, 9999, 100000);  // not on him
    run.Heal(Id::Ghursha, Id::AbsorbMagicHeal, 9999, 0);      // no health to measure by
    run.Tick(Only(Boss::Ghursha, Enc::Done), {}, 40000);
    CHECK_EQ(MechOf(run).at("absorb_heal_pct"), std::string("3.75"));
}

// Unrelenting Agony is an instant self-aura: no kick ever cancels a cast of it. Ghur'sha's script ends it on the hit of
// any spell with an interrupt effect while it runs (tott_agony_interrupted), and an instant spell's hits come before
// its cast hook, so a landed interrupt in the tick his Agony ended is the kick the script counted.
DOJO_TEST(TottRunCountsTheAgonyKicksGhurshasScriptCounts)
{
    Run run(TottInstance);
    Who const ghursha = Mob(Mob1, Id::Ghursha);
    run.Tick(Calm(), {}, 0);
    run.AuraRemoved(ghursha, Id::UnrelentingAgony, 500);
    run.InterruptHit(Id::Ghursha, 500);  // outside a pull
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), {}, 1000);
    run.AuraRemoved(ghursha, Id::UnrelentingAgony, 2000);
    run.InterruptHit(Id::Ghursha, 2000);  // a lost pull's
    run.Tick(Only(Boss::Ghursha, Enc::Fail), {}, 5000);
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), {}, 10000);
    run.InterruptHit(Id::Ghursha, 11000);  // nothing of his ended with it
    run.AuraRemoved(ghursha, Id::UnrelentingAgony, 12000);  // its own end
    run.InterruptHit(Id::Ghursha, 13000);                   // a tick later: not what ended it
    run.Interrupted(Id::Ghursha, Id::UnrelentingAgony);     // a cast cancelled: never his Agony
    run.AuraRemoved(ghursha, Id::UnrelentingAgony, 15000);  // an end of his that only Erunak's hit follows
    run.InterruptHit(Id::Erunak, 15000);                    // (not his kick)
    run.AuraRemoved(ghursha, Id::UnrelentingAgony, 20000);  // the script ends it on the kick's hit,
    run.InterruptHit(Id::Erunak, 20000);                    // (not him)
    run.InterruptHit(Id::Ghursha, 20000);                   // then the kick's cast hook: one kick
    run.InterruptHit(Id::Ghursha, 20000);                   // a second kick that tick finds it over
    run.AuraRemoved(Mob(Mob2, Id::Erunak), Id::UnrelentingAgony, 25000);  // not his
    run.InterruptHit(Id::Ghursha, 25000);
    run.AuraRemoved(ghursha, Id::UnrelentingAgony, 30000);
    run.InterruptHit(Id::Ghursha, 30000);
    run.Tick(Only(Boss::Ghursha, Enc::Done), {}, 40000);
    CHECK_EQ(MechOf(run).at("agony_interrupts"), std::string("2"));
}

DOJO_TEST(TottRunTimesTheLongestEnslave)
{
    Run run(TottInstance);
    run.Tick(Calm(), {}, 0);
    run.AuraApplied(TottPlayer(A), Id::Enslave, 1, {}, 1000);
    run.AuraRemoved(TottPlayer(A), Id::Enslave, 13000);
    run.AuraApplied(Mob(Mob1, Id::Erunak), Id::Enslave, 1, {}, 1000);  // not a player
    run.AuraRemoved(Mob(Mob1, Id::Erunak), Id::Enslave, 90000);
    run.AuraRemoved(TottPlayer(C), Id::Enslave, 5000);  // never seen applied
    run.AuraApplied(TottPlayer(B), Id::Enslave, 1, {}, 20000);  // still on as the party leaves
    std::map<std::string, std::string> mech = MechOf(run, 45000);
    CHECK_EQ(mech.at("enslave_ms_max"), std::string("25000"));
    CHECK_EQ(mech.at("enslave_update_ms"), std::string("0"));  // the run ended it, not his update

    Run timed(TottInstance);  // his backstop ends it at his first update 20 s in: that update's interval
    timed.Tick(Calm(), {}, 0);
    timed.Updated(Id::Ghursha, 50);
    timed.AuraApplied(TottPlayer(A), Id::Enslave, 1, {}, 1000);
    timed.Updated(Id::Ghursha, 120);
    timed.Updated(Id::Sapper, 999);  // not him
    timed.AuraRemoved(TottPlayer(A), Id::Enslave, 21100);
    timed.Updated(Id::Ghursha, 300);
    timed.AuraApplied(TottPlayer(B), Id::Enslave, 1, {}, 30000);
    timed.AuraRemoved(TottPlayer(B), Id::Enslave, 35000);  // shorter: not the longest
    mech = MechOf(timed);
    CHECK_EQ(mech.at("enslave_ms_max"), std::string("20100"));
    CHECK_EQ(mech.at("enslave_update_ms"), std::string("120"));
}

// Ozumat's beaten blow (alive at 1 HP) strips Tidal Surge from every player; Neptulon is despawned at his done three
// seconds on. His end readings come from the last second before the blow.
DOJO_TEST(TottRunReadsOzumatsEndFromTheSecondBeforeHisBeatenBlow)
{
    Run run(TottInstance);
    Sample sample;
    sample.neptulonAlive = true;
    sample.neptulonHealth = 80;
    sample.neptulonMaxHealth = 100;
    run.Tick(Calm(), sample, 0);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    run.Died(Mob(Mob1, Id::Sapper), 2000);
    run.Tick(Only(Boss::Ozumat, Enc::Fail), sample, 3000);  // a wipe: its sappers go
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 10000);
    run.Died(Mob(Mob2, Id::Sapper), 11000);
    run.Died(Mob(Mob3, Id::Sapper), 12000);
    run.Died(Mob(Mob4, Id::Sapper), 13000);
    run.Died(Mob(Mob4, Id::Sentry), 13000);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 59000);
    sample.surgeAll = true;
    sample.ozumatAttackable = true;
    sample.dealers = { A, B, C };
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 60000);  // the last second before the blow
    sample.ozumatBeaten = true;  // the blow: the surge is gone from every player
    sample.surgeAll = false;
    sample.neptulonHealth = 10;  // nothing after the blow is read
    sample.dealers = { A };
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 61000);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 62000);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 63000);
    sample.neptulonAlive = false;  // despawned at his done
    std::vector<std::string> const lines = run.Tick(Only(Boss::Ozumat, Enc::Done), sample, 64000);
    CHECK(lines.size() == 3 && lines[1] == "dojo_tott_neptulon pull=2 result=kill min_pct=80");
    std::map<std::string, std::string> mech = MechOf(run);
    CHECK_EQ(mech.at("neptulon_alive"), std::string("1"));
    CHECK_EQ(mech.at("surge_all"), std::string("1"));
    CHECK_EQ(mech.at("sappers_killed"), std::string("3"));
    CHECK_EQ(mech.at("p3_dealers"), std::string("3"));
    CHECK_EQ(mech.at("p3_ms"), std::string("2000"));  // to the blow (the outro is not phase 3), from 59000: long

    Run lost(TottInstance);  // no blow seen: the last second before his done; Neptulon dead, someone without the surge
    sample = Sample{};
    sample.neptulonAlive = true;
    lost.Tick(Calm(), sample, 0);
    lost.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    sample.neptulonAlive = false;
    sample.surgeAll = true;
    lost.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 2000);
    sample.surgeAll = false;
    lost.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 3000);
    lost.Tick(Only(Boss::Ozumat, Enc::Done), sample, 4000);
    mech = MechOf(lost);
    CHECK_EQ(mech.at("neptulon_alive"), std::string("0"));
    CHECK_EQ(mech.at("surge_all"), std::string("0"));
}

namespace
{
// The lines that name who was without Tidal Surge, each with its newline.
std::string SurgesOf(std::vector<std::string> const& lines)
{
    std::string out;
    for (std::string const& line : lines)
        if (line.rfind("dojo_tott_surge ", 0) == 0)
            out += line + "\n";
    return out;
}

// An Ozumat kill from its last reading before the blow, at 10000 with A alone lacking the surge, and what comes between
// that reading and the next: its line about A.
template <class Between>
std::string SurgeAfterTheReading(Between const& between)
{
    Run run(TottInstance);
    Sample sample;
    run.Tick(Calm(), sample, 0);
    run.AuraApplied(TottPlayer(A), Id::TidalSurge, 1, {}, 500);  // before the pull: neither is this pull's
    run.Struck(500, 499, 500);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    sample.unsurged = { A };
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 10000);
    between(run);
    sample.ozumatBeaten = true;
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 11000);
    return SurgesOf(run.Tick(Only(Boss::Ozumat, Enc::Done), sample, 14000));
}
}  // namespace

DOJO_TEST(TottRunNamesWhoLackedTheSurgeAtTheLastReadingBeforeTheBlow)
{
    Run run(TottInstance);
    Sample sample;
    run.Tick(Calm(), sample, 0);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    run.Died(TottPlayer(B), 30000);
    sample.unsurged = { C };
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 59000);  // C has it again by the last reading
    run.Raised(B, 59700);
    sample.unsurged = { A, B };
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 60000);  // the last one before the blow
    run.AuraApplied(TottPlayer(B), Id::TidalSurge, 1, {}, 60150);
    run.Struck(500, 499, 60420);
    sample.unsurged = { A, B, C, D };  // the blow takes it off everyone
    sample.ozumatBeaten = true;
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 61000);
    std::vector<std::string> const lines = run.Tick(Only(Boss::Ozumat, Enc::Done), sample, 63500);
    CHECK_EQ(SurgesOf(lines),
             std::string("dojo_tott_surge pull=1 lacking=2 player=11 spirit=0 died_ms=na raised_ms=na renewed_ms=na "
                         "blow_ms=420\n"
                         "dojo_tott_surge pull=1 lacking=2 player=12 spirit=0 died_ms=30000 raised_ms=300 "
                         "renewed_ms=150 blow_ms=420\n"));
    CHECK(!lines.empty() && lines.back().rfind("dojo_tott_end ", 0) == 0);  // the end line stays the last
    CHECK_EQ(MechOf(run).at("surge_all"), std::string("0"));
}

// PM, 2026-12-25: a priest in that form has died, but the core keeps them alive for its time, with no raise to see.
DOJO_TEST(TottRunTellsWhoLackedTheSurgeAsASpirit)
{
    Run run(TottInstance);
    Sample sample;
    run.Tick(Calm(), sample, 0);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    sample.unsurged = { A, C };
    sample.spirits = { C };  // no longer by the last reading
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 59000);
    run.Died(TottPlayer(B), 59800);
    sample.unsurged = { B, C };
    sample.spirits = { B, D };  // D has the surge: nobody asks
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 60000);
    run.Struck(500, 499, 60420);
    sample.spirits = { C };  // after the blow
    sample.ozumatBeaten = true;
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 61000);
    CHECK_EQ(SurgesOf(run.Tick(Only(Boss::Ozumat, Enc::Done), sample, 63500)),
             std::string("dojo_tott_surge pull=1 lacking=2 player=12 spirit=1 died_ms=200 raised_ms=na "
                         "renewed_ms=na blow_ms=420\n"
                         "dojo_tott_surge pull=1 lacking=2 player=13 spirit=0 died_ms=na raised_ms=na "
                         "renewed_ms=na blow_ms=420\n"));
}

DOJO_TEST(TottRunCountsADeathAndARaiseOfThisPullBackFromTheReading)
{
    Run run(TottInstance);
    Sample sample;
    run.Tick(Calm(), sample, 0);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    run.Died(TottPlayer(A), 2000);  // a lost pull's
    run.Raised(A, 3000);
    run.Tick(Only(Boss::Ozumat, Enc::Fail), sample, 5000);
    run.Died(TottPlayer(C), 6000);  // between the pulls
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 10000);
    run.Raised(C, 11000);
    run.Died(TottPlayer(B), 20000);
    run.Raised(B, 25000);
    run.Died(TottPlayer(B), 40000);  // the last of two counts
    run.Raised(B, 59000);
    run.Died(TottPlayer(D), 30000);
    run.Raised(D, 35000);
    run.Died(TottPlayer(D), 58000);  // alive at the reading, but no raise seen since
    run.Died(Mob(A, Id::Sapper), 59500);  // no player, whatever its number
    sample.unsurged = { A, B, C, D };
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 60000);
    run.Died(TottPlayer(B), 60100);  // after the reading: the line says how it stood then
    run.Raised(B, 60200);
    run.Struck(500, 499, 60300);
    sample.ozumatBeaten = true;
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 61000);
    CHECK_EQ(SurgesOf(run.Tick(Only(Boss::Ozumat, Enc::Done), sample, 63500)),
             std::string("dojo_tott_surge pull=2 lacking=4 player=11 spirit=0 died_ms=na raised_ms=na renewed_ms=na "
                         "blow_ms=300\n"
                         "dojo_tott_surge pull=2 lacking=4 player=12 spirit=0 died_ms=20000 raised_ms=1000 "
                         "renewed_ms=na blow_ms=300\n"
                         "dojo_tott_surge pull=2 lacking=4 player=13 spirit=0 died_ms=na raised_ms=49000 "
                         "renewed_ms=na blow_ms=300\n"
                         "dojo_tott_surge pull=2 lacking=4 player=14 spirit=0 died_ms=2000 raised_ms=na "
                         "renewed_ms=na blow_ms=300\n"));
}

DOJO_TEST(TottRunTimesTheSurgesReturnAndTheBlowFromTheReading)
{
    std::string const head = "dojo_tott_surge pull=1 lacking=1 player=11 spirit=0 died_ms=na raised_ms=na ";
    CHECK_EQ(SurgeAfterTheReading([](Run&) { }), head + "renewed_ms=na blow_ms=na\n");  // neither seen: never 0
    CHECK_EQ(SurgeAfterTheReading([](Run& run) {
        run.Struck(500, 498, 10200);  // leaves him 2: not the blow
    }), head + "renewed_ms=na blow_ms=na\n");
    CHECK_EQ(SurgeAfterTheReading([](Run& run) {  // both in the world update of the reading
        run.AuraApplied(TottPlayer(A), Id::TidalSurge, 1, {}, 10000);
        run.Struck(500, 499, 10000);
    }), head + "renewed_ms=0 blow_ms=0\n");
    CHECK_EQ(SurgeAfterTheReading([](Run& run) {
        run.AuraApplied(TottPlayer(B), Id::TidalSurge, 1, {}, 10050);  // somebody else's
        run.AuraApplied(TottPlayer(A), Id::Enslave, 1, {}, 10060);     // another aura
        run.AuraApplied(TottPlayer(A), Id::TidalSurge, 1, {}, 10100);
        run.AuraApplied(TottPlayer(A), Id::TidalSurge, 1, {}, 10200);  // the first return counts,
        run.Struck(500, 499, 10300);
        run.Struck(1, 0, 10400);  // and the first blow: he stays at 1
    }), head + "renewed_ms=100 blow_ms=300\n");
    CHECK_EQ(SurgeAfterTheReading([](Run& run) {
        run.Struck(500, 499, 10300);
        run.AuraApplied(TottPlayer(A), Id::TidalSurge, 1, {}, 10350);  // after the blow: no return
    }), head + "renewed_ms=na blow_ms=300\n");
    CHECK_EQ(SurgeAfterTheReading([](Run& run) {
        run.AuraApplied(TottPlayer(A), Id::TidalSurge, 1, {}, 10100);
        run.Struck(500, 499, 10200);
        Sample again;  // not beaten after all, and A lacks it again: that reading is the last one now
        again.unsurged = { A };
        run.Tick(Only(Boss::Ozumat, Enc::InProgress), again, 10400);
        run.Struck(500, 499, 10900);
    }), head + "renewed_ms=na blow_ms=500\n");
}

DOJO_TEST(TottRunNamesNobodyWhenAllHadTheSurgeOrThePullWasLost)
{
    Run run(TottInstance);
    Sample sample;
    sample.unsurged = { A };
    run.Tick(Calm(), sample, 0);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    CHECK_EQ(SurgesOf(run.Tick(Only(Boss::Ozumat, Enc::Fail), sample, 5000)), std::string());  // a wipe
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 10000);
    sample.unsurged = {};
    sample.surgeAll = true;
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 20000);
    CHECK_EQ(SurgesOf(run.Tick(Only(Boss::Ozumat, Enc::Done), sample, 21000)), std::string());
    CHECK_EQ(MechOf(run).at("surge_all"), std::string("1"));
}

DOJO_TEST(TottRunMeasuresPhaseThree)
{
    Run run(TottInstance);
    Sample sample;
    run.Tick(Calm(), sample, 0);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 1000);
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 49000);
    sample.ozumatAttackable = true;
    sample.ozumatReach = 9.5;
    sample.dealers = { A, B, C, D };
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 50000);  // phase 3 first seen
    run.Damage(A, Id::Ozumat);
    run.Damage(B, Id::Ozumat);
    run.Damage(B, Id::Ozumat);
    run.Damage(C, Id::Neptulon);  // not him
    sample.ozumatReach = 12.25;
    sample.dealers = { A, B, C };  // D died: not a dealer at the end
    run.Tick(Only(Boss::Ozumat, Enc::InProgress), sample, 80000);
    sample.ozumatAttackable = false;  // despawned with his done
    sample.ozumatReach = 0.0;
    sample.dealers = {};
    run.Tick(Only(Boss::Ozumat, Enc::Done), sample, 81000);  // no beaten blow seen: phase 3 ends at his done
    run.Damage(C, Id::Ozumat);  // after his done
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("p3_ms"), std::string("32000"));  // errs long: from the second before phase 3 was seen
    CHECK_EQ(mech.at("p3_dealers"), std::string("3"));
    CHECK_EQ(mech.at("p3_dealers_hit"), std::string("2"));
    CHECK_EQ(mech.at("ozumat_reach"), std::string("12.25"));
}

DOJO_TEST(TottRunSamplesDoorOneOutsideUlthoksFights)
{
    Run run(TottInstance);
    Sample sample;
    run.Tick(Calm(), sample, 0);  // no event yet: no sample
    sample.progress = 1;
    sample.door1Open = true;
    run.Tick(Calm(), sample, 1000);
    sample.door1Open = false;
    run.Tick(Calm(), sample, 2000);  // shut
    run.Tick(Only(Boss::Ulthok, Enc::InProgress), sample, 3000);  // his engage: none from here
    run.Tick(Only(Boss::Ulthok, Enc::Fail), sample, 4000);
    run.Tick(Calm(), sample, 5000);
    run.Tick(Only(Boss::Ulthok, Enc::InProgress), sample, 6000);
    sample.door1Open = true;
    run.Tick(Only(Boss::Ulthok, Enc::Done), sample, 7000);  // his done: again
    run.Tick(Only(Boss::Ulthok, Enc::Done), sample, 8000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("door1_samples"), std::string("4"));
    CHECK_EQ(mech.at("door1_shut"), std::string("1"));
}

DOJO_TEST(TottRunTimesUlthokFromTheDefenseSystem)
{
    Run run(TottInstance);
    Sample sample;
    sample.progress = 2;
    run.Tick(Calm(), sample, 0);
    sample.stalled = true;
    run.Tick(Calm(), sample, 1000);  // before the defense system: not counted
    sample.stalled = false;
    sample.progress = 3;
    run.Tick(Calm(), sample, 2000);  // used
    sample.stalled = true;
    run.Tick(Calm(), sample, 3000);  // a stall
    run.Tick(Calm(), sample, 4000);  // the same stall
    sample.stalled = false;
    run.Tick(Calm(), sample, 5000);
    sample.stalled = true;
    run.Tick(Calm(), sample, 6000);  // another
    sample.progress = 4;
    run.Tick(Calm(), sample, 30000);  // Ulthok summoned
    sample.stalled = false;
    run.Tick(Calm(), sample, 31000);
    sample.stalled = true;
    run.Tick(Calm(), sample, 32000);  // after him: not counted
    std::map<std::string, std::string> mech = MechOf(run);
    CHECK_EQ(mech.at("defense_used"), std::string("1"));
    CHECK_EQ(mech.at("ulthok_summoned"), std::string("1"));
    CHECK_EQ(mech.at("ulthok_after_defense_ms"), std::string("29000"));  // from the second before its use was seen
    CHECK_EQ(mech.at("stalls_before_ulthok"), std::string("2"));

    Run already(TottInstance);  // a stall already on as its use is seen, lasting to Ulthok: one
    sample.progress = 2;
    sample.stalled = true;
    already.Tick(Calm(), sample, 0);
    sample.progress = 3;
    already.Tick(Calm(), sample, 1000);
    already.Tick(Calm(), sample, 2000);
    sample.progress = 4;
    already.Tick(Calm(), sample, 3000);
    CHECK_EQ(MechOf(already).at("stalls_before_ulthok"), std::string("1"));
    sample.stalled = false;

    Run restarted(TottInstance);  // already past it at the first reading: not this run's use
    sample.progress = 4;
    restarted.Tick(Calm(), sample, 0);
    mech = MechOf(restarted);
    CHECK_EQ(mech.at("defense_used"), std::string("0"));
    CHECK_EQ(mech.at("ulthok_summoned"), std::string("0"));

    Run both(TottInstance);  // both in one second
    sample.progress = 2;
    both.Tick(Calm(), sample, 0);
    sample.progress = 4;
    both.Tick(Calm(), sample, 1000);
    mech = MechOf(both);
    CHECK_EQ(mech.at("defense_used"), std::string("1"));
    CHECK_EQ(mech.at("ulthok_summoned"), std::string("1"));
    CHECK_EQ(mech.at("ulthok_after_defense_ms"), std::string("1000"));
}

// Rule H: stalls_before_ulthok may be 0, so the line says in how many seconds a stall could have been seen there.
DOJO_TEST(TottRunCountsTheSecondsAStallCouldBeReadBeforeUlthok)
{
    Run run(TottInstance);
    Sample sample;
    sample.progress = 2;
    sample.stallRead = true;
    run.Tick(Calm(), sample, 0);
    run.Tick(Calm(), sample, 1000);  // before the defense system: not counted
    sample.progress = 3;
    run.Tick(Calm(), sample, 2000);  // used
    run.Tick(Calm(), sample, 3000);
    sample.stallRead = false;
    run.Tick(Calm(), sample, 4000);  // no bot running dungeon-clear to read
    sample.stallRead = true;
    run.Tick(Calm(), sample, 5000);
    sample.progress = 4;
    run.Tick(Calm(), sample, 6000);  // Ulthok summoned: over
    run.Tick(Calm(), sample, 7000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("before_ulthok_samples"), std::string("3"));
    CHECK_EQ(mech.at("stalls_before_ulthok"), std::string("0"));
}

// Rule H, its other half: that the reading finds a stall at all, wherever dungeon-clear had one.
DOJO_TEST(TottRunCountsEveryStalledSecondOfTheRun)
{
    Run run(TottInstance);
    Sample sample;
    sample.progress = 2;
    sample.stalled = true;
    run.Tick(Calm(), sample, 0);
    run.Tick(Calm(), sample, 1000);  // the same stall, another second
    sample.stalled = false;
    run.Tick(Calm(), sample, 2000);
    sample.stalled = true;
    run.Tick(Calm(), sample, 3000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("stall_samples"), std::string("3"));
    CHECK_EQ(mech.at("stalls_before_ulthok"), std::string("0"));
}

// The fourth sentry dead before the first tick: nobody has read the door yet, so an open one is not his doing.
DOJO_TEST(TottRunReadsNoDoorFourFromItsEntry)
{
    Run run(TottInstance);
    run.Baseline(Fresh(), 0, 0);
    for (uint64_t guid : { Mob1, Mob2, Mob3, Mob4 })
        run.Died(Mob(guid, Id::Sentry), 500);
    Sample sample;
    sample.door4Open = true;
    run.Tick(Calm(), sample, 1000);
    std::map<std::string, std::string> const mech = MechOf(run, 2000);
    CHECK_EQ(mech.at("sentry4_dead"), std::string("1"));
    CHECK_EQ(mech.at("door4_opened"), std::string("0"));
}

DOJO_TEST(TottRunTimesDoorFourFromTheFourthSentry)
{
    Run run(TottInstance);
    Sample sample;
    run.Tick(Calm(), sample, 0);
    run.Died(Mob(Mob1, Id::Sentry), 1000);
    run.Died(Mob(Mob2, Id::Sentry), 1100);
    run.Died(Mob(Mob3, Id::Sentry), 1200);
    run.Died(TottPlayer(A), 1300);
    run.Tick(Calm(), sample, 2000);
    run.Died(Mob(Mob4, Id::Sentry), 2500);
    sample.door4Open = true;
    run.Tick(Calm(), sample, 3000);
    run.Tick(Calm(), sample, 4000);
    std::map<std::string, std::string> mech = MechOf(run);
    CHECK_EQ(mech.at("sentry4_dead"), std::string("1"));
    CHECK_EQ(mech.at("door4_opened"), std::string("1"));
    CHECK_EQ(mech.at("door4_after_ms"), std::string("500"));

    Run early(TottInstance);  // open before the fourth sentry: not opened by it
    early.Tick(Calm(), sample, 0);
    for (uint64_t guid : { Mob1, Mob2, Mob3, Mob4 })
        early.Died(Mob(guid, Id::Sentry), 1000);
    early.Tick(Calm(), sample, 2000);
    mech = MechOf(early);
    CHECK_EQ(mech.at("sentry4_dead"), std::string("1"));
    CHECK_EQ(mech.at("door4_opened"), std::string("0"));

    Run three(TottInstance);
    sample.door4Open = false;
    three.Tick(Calm(), sample, 0);
    for (uint64_t guid : { Mob1, Mob2, Mob3 })
        three.Died(Mob(guid, Id::Sentry), 1000);
    sample.door4Open = true;
    three.Tick(Calm(), sample, 2000);
    mech = MechOf(three);
    CHECK_EQ(mech.at("sentry4_dead"), std::string("0"));
    CHECK_EQ(mech.at("door4_opened"), std::string("0"));
}

// The reading errs long: from his death (a wipe: the second before it was seen) to the first second a player is seen
// free.
DOJO_TEST(TottRunTimesCharmsLeftAfterGhurshasEnd)
{
    Run run(TottInstance);
    Sample sample;
    sample.charmed = { A };
    run.Tick(Calm(), sample, 0);
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), sample, 1000);  // charmed in the fight: not counted
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), sample, 9000);
    run.Died(Mob(Mob1, Id::Ghursha), 9100);
    run.Tick(Only(Boss::Ghursha, Enc::Done), sample, 10000);  // still charmed as his death is seen
    run.Tick(Only(Boss::Ghursha, Enc::Done), sample, 11000);
    sample.charmed = {};
    run.Tick(Only(Boss::Ghursha, Enc::Done), sample, 12000);  // first seen free
    sample.charmed = { A };
    run.Tick(Only(Boss::Ghursha, Enc::Done), sample, 13000);  // a charm after that is not his
    CHECK_EQ(MechOf(run).at("charm_after_ms_max"), std::string("2900"));

    Run late(TottInstance);  // a charm 2.5 s past his death reads at least 2500
    sample.charmed = { A };
    late.Tick(Calm(), sample, 0);
    late.Tick(Only(Boss::Ghursha, Enc::InProgress), sample, 1000);
    late.Died(Mob(Mob1, Id::Ghursha), 20000);
    late.Tick(Only(Boss::Ghursha, Enc::Done), sample, 20500);
    late.Tick(Only(Boss::Ghursha, Enc::Done), sample, 21500);
    sample.charmed = {};
    late.Tick(Only(Boss::Ghursha, Enc::Done), sample, 22500);
    CHECK_EQ(MechOf(late).at("charm_after_ms_max"), std::string("2500"));

    Run gone(TottInstance);  // free by the second his death is seen: no charm after it
    sample.charmed = { A };
    gone.Tick(Calm(), sample, 0);
    gone.Tick(Only(Boss::Ghursha, Enc::InProgress), sample, 1000);
    gone.Died(Mob(Mob1, Id::Ghursha), 1500);
    sample.charmed = {};
    gone.Tick(Only(Boss::Ghursha, Enc::Done), sample, 2000);
    CHECK_EQ(MechOf(gone).at("charm_after_ms_max"), std::string("0"));

    Run wiped(TottInstance);
    sample.charmed = {};
    wiped.Tick(Calm(), sample, 0);
    wiped.Tick(Only(Boss::Ghursha, Enc::InProgress), sample, 1000);
    wiped.Tick(Only(Boss::Ghursha, Enc::InProgress), sample, 24000);  // the second before the wipe is seen
    sample.charmed = { B };
    wiped.Tick(Only(Boss::Ghursha, Enc::Fail), sample, 25000);
    wiped.Tick(Calm(), sample, 26000);
    std::vector<std::string> const lines = wiped.Close(Calm(), sample, 28000);  // still charmed as they leave
    CHECK(!lines.empty() && TottFields(lines.back()).at("charm_after_ms_max") == "4000");
}

DOJO_TEST(TottRunWritesEachFlatAmountOnce)
{
    Run run(TottInstance);
    std::vector<std::string> lines = run.AuraApplied(TottPlayer(A), Id::TidalSurge, 1, { 500, 2000 }, 1000);
    CHECK_EQ(lines.size(), std::size_t(2));
    CHECK(lines.size() == 2 && lines[0] == "dojo_tott_flat spell=76155 amount=500");
    CHECK(lines.size() == 2 && lines[1] == "dojo_tott_flat spell=76155 amount=2000");
    CHECK(run.AuraApplied(TottPlayer(B), Id::TidalSurge, 1, { 500, 2000 }, 1000).empty());
    CHECK(run.AuraApplied(TottPlayer(A), Id::TidalSurge, 2, { 750 }, 1000).empty());     // not its first stack
    CHECK(run.AuraApplied(Mob(Mob1, Id::Sapper), Id::TidalSurge, 1, { 999 }, 1000).empty());  // not a player
    CHECK(run.AuraApplied(TottPlayer(A), Id::Enslave, 1, { 1 }, 1000).empty());           // not a flat spell
}

DOJO_TEST(TottRunWritesAnXpLineForEachPlayerWhoEnteredAtTheXpLevel)
{
    Run run(TottInstance);
    run.Entered(A, XpStimLevel, 1000, 85);
    run.Entered(A, 82, 5000, 85);  // its first entry stands
    run.Entered(B, 80, 900, 85);   // another level
    run.Entered(C, XpStimLevel, 1000, XpStimLevel);  // at the cap: no XP can come
    run.Entered(D, XpStimLevel, 1000, 85);           // gained nothing: still a line
    std::set<uint64_t> const all = { A, B, C, D };
    run.KillRate(A, 0.28);
    run.XpGained(A, 300, Mob1, all, 1000);
    run.KillRate(A, 0.35);
    run.XpGained(A, 200, Mob2, all, 2000);
    run.XpGained(B, 50, Mob2, all, 2000);
    std::vector<std::string> const lines = run.Close(5000);
    CHECK_EQ(lines.size(), std::size_t(3));
    CHECK(lines.size() == 3 && lines[0] == "dojo_tott_stim name=xp member=1 level=81 gained=500 gained5=460 "
                                        "needed=1000 missed=0 paying_kills=2");
    CHECK(lines.size() == 3 && lines[1] == "dojo_tott_stim name=xp member=4 level=81 gained=0 gained5=0 needed=1000 "
                                        "missed=0 paying_kills=2");
}

// The core pays the living more while a member is dead. gained5 is each payment as if five were alive, by the rate the
// core gives just before it: one rate pays one amount, the sum is rounded once, and a payment without a rate that can
// scale it leaves the whole line without gained5, never with a sum that is too low.
DOJO_TEST(TottRunGivesTheShareOfFiveLivingMembers)
{
    auto const line = [](std::vector<std::pair<std::optional<double>, uint32_t>> const& payments)
    {
        Run run(TottInstance);
        run.Entered(A, XpStimLevel, 1000, 85);
        uint64_t at = 1000;
        for (auto const& [rate, amount] : payments)
        {
            if (rate)
                run.KillRate(A, *rate);
            run.KillRate(B, 0.5);  // another's, and one who never entered
            run.XpGained(A, amount, Mob1, { A }, at += 1000);
        }
        std::vector<std::string> const lines = run.Close(at + 1000);
        std::string const text = lines.empty() ? std::string() : lines[0];
        std::size_t const from = text.find("gained5=");
        return from == std::string::npos ? text : text.substr(from, text.find(' ', from) - from);
    };
    CHECK_EQ(line({ { 0.28, 300 } }), std::string("gained5=300"));
    CHECK_EQ(line({ { 0.35, 300 }, { 0.28, 100 } }), std::string("gained5=340"));  // one dead, then none
    CHECK_EQ(line({ { 0.56, 1 }, { 0.56, 1 } }), std::string("gained5=1"));        // two halves, rounded once
    CHECK_EQ(line({ { 0.35, 2 } }), std::string("gained5=2"));                     // 1.6, to the nearest
    CHECK_EQ(line({ { 0.28, 300 }, { std::nullopt, 300 } }), std::string("gained5=na"));  // the first rate is spent
    CHECK_EQ(line({ { std::nullopt, 300 }, { 0.28, 300 } }), std::string("gained5=na"));
    CHECK_EQ(line({ { 0.0, 300 }, { 0.28, 300 } }), std::string("gained5=na"));
    CHECK_EQ(line({ { std::nan(""), 300 } }), std::string("gained5=na"));
    CHECK_EQ(line({ { 0.28, 4000000000u }, { 0.28, 4000000000u } }), std::string("gained5=4294967295"));
    CHECK_EQ(line({}), std::string("gained5=0"));
}

// The core pays a kill to the living only, so G10 reads the members alive at every paid kill: a member dead, gone or
// not yet in at one missed it. Each kill's payments come in one tick, one a member.
DOJO_TEST(TottRunCountsThePaidKillsAPlayerMissed)
{
    Run run(TottInstance);
    run.Entered(A, XpStimLevel, 1000, 85);
    run.Entered(B, XpStimLevel, 1000, 85);
    run.Entered(C, XpStimLevel, 1000, 85);
    run.XpGained(A, 10, Mob1, { A, B, C }, 1000);
    run.XpGained(B, 10, Mob1, { A, B, C }, 1000);
    run.XpGained(C, 10, Mob1, { A, B, C }, 1000);
    run.XpGained(A, 10, Mob2, { A, C }, 2000);  // B dead: one kill, two payments
    run.XpGained(C, 10, Mob2, { A, C }, 2000);
    run.XpGained(A, 10, Mob3, { A }, 2000);     // another kill in the same tick: B and C dead
    run.XpGained(A, 10, Mob1, { A, B, C }, 9000);  // the first one again, respawned: a kill of its own
    run.Entered(D, XpStimLevel, 1000, 85);         // four kills in
    run.XpGained(A, 10, Mob4, { A, B, C, D }, 10000);
    std::vector<std::string> const lines = run.Close(20000);
    CHECK_EQ(lines.size(), std::size_t(5));
    if (lines.size() != 5)
        return;
    CHECK_EQ(lines[0], std::string("dojo_tott_stim name=xp member=1 level=81 gained=50 gained5=na needed=1000 missed=0 "
                                   "paying_kills=5"));
    CHECK_EQ(lines[1], std::string("dojo_tott_stim name=xp member=2 level=81 gained=10 gained5=na needed=1000 missed=2 "
                                   "paying_kills=5"));
    CHECK_EQ(lines[2], std::string("dojo_tott_stim name=xp member=3 level=81 gained=20 gained5=na needed=1000 missed=1 "
                                   "paying_kills=5"));
    CHECK_EQ(lines[3], std::string("dojo_tott_stim name=xp member=4 level=81 gained=0 gained5=0 needed=1000 missed=4 "
                                   "paying_kills=5"));
}

// A bar that passes on zero needs to know that it could have been more: the casts begun in the kill pull.
DOJO_TEST(TottRunCountsTheCastsBegunInAKillPull)
{
    Run run(TottInstance);
    run.Tick(Calm(), {}, 0);
    run.CastBegun(Id::GeyserEruption);  // outside a pull
    run.Tick(Only(Boss::Nazjar, Enc::InProgress), {}, 1000);
    run.CastBegun(Id::GeyserEruption);
    run.Tick(Only(Boss::Nazjar, Enc::Fail), {}, 5000);  // a wipe: its casts go
    run.Tick(Only(Boss::Nazjar, Enc::InProgress), {}, 10000);
    run.CastBegun(Id::GeyserEruption);
    run.CastBegun(Id::GeyserEruption);
    run.CastBegun(Id::ShockBlast);     // not one of them
    run.CastBegun(Id::FissureDamage);  // another boss's
    run.CastBegun(Id::AbsorbMagic);
    TottStates states = Only(Boss::Nazjar, Enc::Done);
    run.Tick(states, {}, 20000);
    states[std::size_t(Boss::Ulthok)] = Enc::InProgress;
    run.Tick(states, {}, 30000);
    for (int i = 0; i < 3; ++i)
        run.CastBegun(Id::FissureDamage);
    run.CastBegun(Id::GeyserEruption);  // her kill's count stands
    states[std::size_t(Boss::Ulthok)] = Enc::Done;
    run.Tick(states, {}, 40000);
    states[std::size_t(Boss::Ghursha)] = Enc::InProgress;
    run.Tick(states, {}, 50000);
    run.CastBegun(Id::AbsorbMagic);
    run.CastBegun(Id::AbsorbMagicHeal);  // its heal, not the shield
    states[std::size_t(Boss::Ghursha)] = Enc::Done;
    run.Tick(states, {}, 60000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("geyser_casts"), std::string("2"));
    CHECK_EQ(mech.at("fissure_casts"), std::string("3"));
    CHECK_EQ(mech.at("absorb_casts"), std::string("1"));
}

// C5's zero says something only if a member was charmed as he ended: the last sample before each of his ends.
DOJO_TEST(TottRunCountsTheMembersCharmedAsGhurshaEnds)
{
    Run run(TottInstance);
    Sample charmed, none;
    charmed.charmed = { A, B };
    run.Tick(Calm(), charmed, 0);
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), none, 1000);
    run.Tick(Only(Boss::Ghursha, Enc::Fail), charmed, 2000);  // charmed only once it was over: no reading of the end
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), none, 10000);
    charmed.charmed = { A };
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), charmed, 11000);
    run.Tick(Only(Boss::Ghursha, Enc::Fail), none, 12000);  // a wipe's count too
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), none, 20000);
    charmed.charmed = { B, C };
    run.Tick(Only(Boss::Ghursha, Enc::InProgress), charmed, 21000);
    run.Tick(Only(Boss::Ghursha, Enc::Done), none, 22000);  // free by the second his end is seen: still a reading
    TottStates states = Only(Boss::Ghursha, Enc::Done);
    states[std::size_t(Boss::Ozumat)] = Enc::InProgress;
    run.Tick(states, charmed, 30000);
    states[std::size_t(Boss::Ozumat)] = Enc::Fail;  // another boss's end
    run.Tick(states, none, 31000);
    CHECK_EQ(MechOf(run).at("charmed_at_end"), std::string("3"));

    Run unloaded(TottInstance);  // closed with no sample: nothing after his end can be read
    unloaded.Tick(Calm(), none, 0);
    unloaded.Tick(Only(Boss::Ghursha, Enc::InProgress), charmed, 1000);
    unloaded.Tick(Only(Boss::Ghursha, Enc::InProgress), charmed, 2000);
    CHECK_EQ(MechOf(unloaded, 3000).at("charmed_at_end"), std::string("0"));
}

// One line for each Enslave, as the member goes free: how many living, free non-healers there were to break it, and
// how many of them had the member as their attack target from the third second on.
DOJO_TEST(TottRunWritesHowThePartyMetEachEnslave)
{
    Run run(TottInstance);
    TottStates const fight = Only(Boss::Ghursha, Enc::InProgress);
    Sample sample;
    sample.nonHealers = { { A, Mob1 }, { B, Mob1 }, { C, 0 } };
    run.Tick(Calm(), sample, 0);
    run.Tick(fight, sample, 1000);
    CHECK(run.AuraApplied(TottPlayer(A), Id::Enslave, 1, {}, 1500).empty());
    sample.nonHealers = { { B, A }, { C, A } };  // on the member at once, but too early to look
    run.Tick(fight, sample, 2500);
    run.Tick(fight, sample, 3499);
    run.Tick(fight, sample, 1500 + EnslaveLookFromMs);  // both on the member
    sample.nonHealers = { { B, A }, { C, Mob1 } };
    run.Tick(fight, sample, 4500);  // one of two
    std::vector<std::string> lines = run.AuraRemoved(TottPlayer(A), Id::Enslave, 5000, 9000, 20000);
    CHECK_EQ(lines.size(), std::size_t(1));
    CHECK(lines.size() == 1 && lines[0] == "dojo_tott_enslave player=11 free_min=2 looks=2 on=3 of=4");
    CHECK(run.AuraRemoved(TottPlayer(A), Id::Enslave, 5100).empty());  // over
    CHECK(run.AuraRemoved(Mob(Mob1, Id::Erunak), Id::Enslave, 5100).empty());

    // The fewest at any moment: a death between two samples counts, and the member's own place never does.
    sample.nonHealers = { { A, Mob1 }, { B, Mob1 }, { C, Mob1 }, { D, Mob1 } };
    run.Tick(fight, sample, 10000);
    run.AuraApplied(TottPlayer(B), Id::Enslave, 1, {}, 10100);  // three free
    run.Died(TottPlayer(C), 10200);                             // two
    run.Died(TottPlayer(55), 10300);                            // the healer: still two
    sample.nonHealers = { { A, B }, { C, B }, { D, B } };       // raised
    run.Tick(fight, sample, 11000);
    lines = run.AuraRemoved(TottPlayer(B), Id::Enslave, 11500);
    CHECK(lines.size() == 1 && lines[0] == "dojo_tott_enslave player=12 free_min=2 looks=0 on=0 of=0");

    // The count before the hold is its first; a second with nobody free is no look.
    sample.nonHealers = { { A, Mob1 }, { B, Mob1 } };
    run.Tick(fight, sample, 20000);
    run.AuraApplied(TottPlayer(A), Id::Enslave, 1, {}, 20000);
    sample.nonHealers = { { B, A }, { C, A } };
    run.Tick(fight, sample, 22000);
    sample.nonHealers = {};
    run.Tick(fight, sample, 23000);
    lines = run.AuraRemoved(TottPlayer(A), Id::Enslave, 24000);
    CHECK(lines.size() == 1 && lines[0] == "dojo_tott_enslave player=11 free_min=0 looks=1 on=2 of=2");

    // Still held as the party leaves: written before the mech line.
    sample.nonHealers = { { A, Mob1 }, { B, Mob1 }, { C, Mob1 } };
    run.Tick(fight, sample, 30000);
    run.AuraApplied(TottPlayer(C), Id::Enslave, 1, {}, 30000);
    lines = run.Close(31000);
    CHECK_EQ(lines.size(), std::size_t(4));  // his pull's fight and end lines first
    CHECK(lines.size() == 4 && lines[2] == "dojo_tott_enslave player=13 free_min=2 looks=0 on=0 of=0");
    CHECK(lines.size() == 4 && lines[3].rfind("dojo_tott_mech ", 0) == 0);
}

DOJO_TEST(TottRunReadsTheCorruptionsAfterDoorFour)
{
    Run run(TottInstance);
    Sample sample;
    sample.corruptions = { Mob1, Mob2, Mob3 };
    run.Tick(Calm(), sample, 0);
    for (uint64_t guid : { 41, 42, 43, 44 })
        run.Died(Mob(guid, Id::Sentry), 500);
    sample.door4Open = true;
    run.Tick(Calm(), sample, 1000);  // opened: the readings count from here
    sample.corruptions = { Mob1, Mob2 };
    run.Tick(Calm(), sample, 2000);
    sample.corruptions = { Mob2, Mob4 };
    run.Tick(Calm(), sample, 3000);  // Mob4: a life begun
    sample.corruptions = { Mob1, Mob2, Mob4 };
    run.Tick(Calm(), sample, 4000);  // Mob1 back under the same guid: another
    sample.corruptions = { Mob4 };
    run.Tick(Calm(), sample, 65999);  // not yet 65 s
    run.Tick(Calm(), sample, 66000);  // the 65 s reading
    sample.corruptions = {};
    run.Tick(Calm(), sample, 121000);  // the 120 s reading
    std::map<std::string, std::string> mech = MechOf(run);
    CHECK_EQ(mech.at("corruptions_read"), std::string("1"));
    CHECK_EQ(mech.at("corruptions_65s"), std::string("1"));
    CHECK_EQ(mech.at("corruptions_120s"), std::string("0"));
    CHECK_EQ(mech.at("corruptions_new"), std::string("2"));

    Run early(TottInstance);  // the party left before the 120 s reading: no reading, not none alive
    sample.door4Open = false;
    sample.corruptions = { Mob1 };
    early.Tick(Calm(), sample, 0);
    for (uint64_t guid : { 41, 42, 43, 44 })
        early.Died(Mob(guid, Id::Sentry), 500);
    sample.door4Open = true;
    early.Tick(Calm(), sample, 1000);
    early.Tick(Calm(), sample, 66000);
    mech = MechOf(early, 100000);
    CHECK_EQ(mech.at("corruptions_read"), std::string("0"));
    CHECK_EQ(mech.at("corruptions_65s"), std::string("1"));
    CHECK_EQ(mech.at("corruptions_120s"), std::string("0"));
}

// Rule H: the readings after door 4 may be 0, so the line says how many the looks before its opening ever saw at once:
// the most, since the party can kill them shortly before the fourth sentry falls.
DOJO_TEST(TottRunCountsTheMostCorruptionsBeforeDoorFour)
{
    Run run(TottInstance);
    Sample sample;
    sample.corruptions = { Mob1, Mob2 };
    run.Tick(Calm(), sample, 0);
    sample.corruptions = { Mob1, Mob2, Mob3 };
    run.Tick(Calm(), sample, 1000);
    for (uint64_t guid : { 41, 42, 43, 44 })
        run.Died(Mob(guid, Id::Sentry), 1500);
    sample.corruptions = {};
    run.Tick(Calm(), sample, 2000);  // the door still shut, and the party killed them
    sample.door4Open = true;
    sample.corruptions = { Mob1, Mob2, Mob3, Mob4 };
    run.Tick(Calm(), sample, 3000);  // opened: no look before it
    run.Tick(Calm(), sample, 4000);
    std::map<std::string, std::string> mech = MechOf(run);
    CHECK_EQ(mech.at("door4_opened"), std::string("1"));
    CHECK_EQ(mech.at("corruptions_before_max"), std::string("3"));

    Run shut(TottInstance);  // the door never opened: the looks saw them all the same
    sample.door4Open = false;
    sample.corruptions = { Mob1 };
    shut.Tick(Calm(), sample, 0);
    mech = MechOf(shut);
    CHECK_EQ(mech.at("door4_opened"), std::string("0"));
    CHECK_EQ(mech.at("corruptions_before_max"), std::string("1"));

    Run restarted(TottInstance);  // open at the first look: none came before it
    sample.door4Open = true;
    restarted.Tick(Calm(), sample, 0);
    CHECK_EQ(MechOf(restarted).at("corruptions_before_max"), std::string("0"));
}

namespace
{
using Lines = std::vector<std::string>;
constexpr TrashMob WatcherOne{ 40936, 5401140 };
constexpr TrashMob WatcherTwo{ 40936, 5401150 };

std::string TrashLineOf(char const* event, TrashMob const& mob, uint64_t ms)
{
    return "dojo_tott_trash instance=" + std::to_string(TottInstance) + " event=" + event +
           " entry=" + std::to_string(mob.entry) + " spawn=" + std::to_string(mob.spawn) + " ms=" + std::to_string(ms);
}
}  // namespace

DOJO_TEST(TottTrashWatchWritesEachFightsBeginningAndEnd)
{
    TrashWatch watch(TottInstance, 1000);
    CHECK(watch.Joined(Mob1, WatcherOne, 31000) == Lines{ TrashLineOf("join", WatcherOne, 30000) });
    CHECK(watch.Joined(Mob1, WatcherOne, 31200).empty());  // fighting already
    CHECK(watch.Read({ { Mob1, WatcherOne } }, 32000).empty());
    CHECK(watch.Died(Mob2, 32500).empty());  // never in a fight
    CHECK(watch.Died(Mob1, 40000) == Lines{ TrashLineOf("died", WatcherOne, 39000) });
    CHECK(watch.Died(Mob1, 40000).empty());
    CHECK(watch.Read({}, 41000).empty());  // dead, not gone
}

DOJO_TEST(TottTrashWatchTellsAMobThatLeftFromADeadOne)
{
    TrashWatch watch(TottInstance, 0);
    watch.Joined(Mob1, WatcherOne, 5000);
    watch.Joined(Mob2, WatcherTwo, 5000);
    CHECK(watch.Read({ { Mob2, WatcherTwo } }, 6000) == Lines{ TrashLineOf("left", WatcherOne, 6000) });
    CHECK(watch.Died(Mob1, 6500).empty());  // its fight had ended
    CHECK(watch.Joined(Mob1, WatcherOne, 9000) == Lines{ TrashLineOf("join", WatcherOne, 9000) });  // back again
    CHECK(watch.Read({}, 10000) ==
          (Lines{ TrashLineOf("left", WatcherOne, 10000), TrashLineOf("left", WatcherTwo, 10000) }));
}

DOJO_TEST(TottTrashWatchFindsAFightItDidNotSeeBegin)
{
    TrashWatch watch(TottInstance, 2000);
    watch.Joined(Mob1, WatcherOne, 3000);
    // One gone, one that began on somebody else: what ended comes first.
    CHECK(watch.Read({ { Mob2, WatcherTwo } }, 4000) ==
          (Lines{ TrashLineOf("left", WatcherOne, 2000), TrashLineOf("join", WatcherTwo, 2000) }));
    CHECK(watch.Joined(Mob2, WatcherTwo, 4500).empty());
    CHECK(watch.Died(Mob2, 5000) == Lines{ TrashLineOf("died", WatcherTwo, 3000) });
    CHECK(watch.Joined(Mob1, WatcherOne, 1000) == Lines{ TrashLineOf("join", WatcherOne, 0) });  // a clock set back
}
