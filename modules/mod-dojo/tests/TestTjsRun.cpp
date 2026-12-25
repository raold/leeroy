// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Temple of the Jade Serpent observer's run (Task 10 part B): what each map 960 instance's run writes from the
// bosses' states, its per-second sample and the hooks' events, field by field as task10b-observer-design.md and the
// PM's rulings on it set them; and the training build's run setup (the force and the XP zeroing).

#include "DojoTjsRun.h"
#include "TestHarness.h"

#include <array>
#include <map>
#include <optional>
#include <sstream>
#include <string>
#include <vector>

using namespace Dojo::Tjs;

namespace
{
namespace Enc = Dojo::Dungeon::Encounter;
using States = std::array<uint8_t, BossCount>;
constexpr uint32_t Instance = 960001;
constexpr uint64_t P1 = 1, P2 = 2, P3 = 3, P4 = 4, P5 = 5;
constexpr uint32_t Needed86 = 1791300;

States Calm() { return States{ Enc::NotStarted, Enc::NotStarted, Enc::NotStarted, Enc::NotStarted }; }

States With(States states, Boss boss, uint8_t state)
{
    states[std::size_t(boss)] = state;
    return states;
}

States Only(Boss boss, uint8_t state) { return With(Calm(), boss, state); }

Who Player(uint64_t guid) { return Who{ guid, 0 }; }
Who Npc(uint64_t guid, uint32_t entry) { return Who{ guid, entry }; }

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

std::vector<std::string> Lines(std::vector<std::string> const& lines, std::string const& tag)
{
    std::vector<std::string> out;
    for (std::string const& line : lines)
        if (line.rfind(tag + " ", 0) == 0)
            out.push_back(line);
    return out;
}

std::map<std::string, std::string> MechOf(Run& run, uint64_t nowMs = 3600000)
{
    std::vector<std::string> const lines = run.Close(nowMs);
    CHECK_MSG(!lines.empty(), "a run closes once: keep what MechOf returned");
    if (lines.empty())
        return {};
    CHECK(lines.back().rfind("dojo_tjs_mech instance=960001 ", 0) == 0);
    return Fields(lines.back());
}

// A mech field by its name; "absent" when the line has none.
std::string FieldOf(std::map<std::string, std::string> const& fields, std::string const& name)
{
    auto const it = fields.find(name);
    return it == fields.end() ? "absent" : it->second;
}

// A second of a boss's fight: his health, his distance from home and the living members.
Sample Fighting(Boss boss, double pct, double homeYards, uint32_t living)
{
    Sample sample;
    sample.healthPct[std::size_t(boss)] = pct;
    sample.homeYards[std::size_t(boss)] = homeYards;
    sample.living = living;
    return sample;
}

// A second with no boss fighting.
Sample Quiet(uint32_t living)
{
    Sample sample;
    sample.living = living;
    return sample;
}

std::string EndOf(std::vector<std::string> const& lines)
{
    std::vector<std::string> const ends = Lines(lines, "dojo_tjs_end");
    return ends.size() == 1 ? ends[0] : std::to_string(ends.size()) + " end lines";
}

// A run opened at 0 and read once at 0 (its baseline).
Run Opened()
{
    Run run(Instance, 0);
    run.Tick(Calm(), {}, 0);
    return run;
}

void Engage(Run& run, Boss boss, uint64_t nowMs, Sample const& sample = {})
{
    run.Tick(Only(boss, Enc::InProgress), sample, nowMs);
}

void Hold(Run& run, Boss boss, uint64_t nowMs, Sample const& sample = {})
{
    run.Tick(Only(boss, Enc::InProgress), sample, nowMs);
}

std::vector<std::string> Kill(Run& run, Boss boss, uint64_t nowMs, Sample const& sample = {})
{
    return run.Tick(Only(boss, Enc::Done), sample, nowMs);
}

std::vector<std::string> Wipe(Run& run, Boss boss, uint64_t nowMs, Sample const& sample = {})
{
    return run.Tick(Only(boss, Enc::NotStarted), sample, nowMs);
}

TjsHit Landed(uint32_t landed, uint32_t volley = 0, FloorBand band = FloorBand::Dry, Who caster = Who{ 0, 0 })
{
    TjsHit hit;
    hit.caster = caster;
    hit.landed = landed;
    hit.maxHealth = 50000;
    hit.band = band;
    hit.volley = volley;
    return hit;
}

Death Plain() { return Death{}; }

Death Loot(bool items)
{
    Death death;
    death.lootItems = items;
    return death;
}

Death PartyLeft(uint32_t living)
{
    Death death;
    death.living = living;
    return death;
}

void Water(Run& run, uint64_t guid, uint64_t nowMs) { run.Died(Npc(guid, Id::CorruptLivingWater), Plain(), nowMs); }

void FourWaters(Run& run, uint64_t firstGuid, uint64_t fromMs)  // the fourth at fromMs + 3000
{
    for (uint64_t i = 0; i < 4; ++i)
        Water(run, firstGuid + i, fromMs + i * 1000);
}

constexpr uint64_t PuddleOne = 0xF1BE0001, PuddleTwo = 0xF1BE0002;

void Fire(Run& run, uint64_t player, uint64_t nowMs, uint64_t puddle = PuddleOne)
{
    run.SpellHit(Player(player), Id::JadeFireDamage, Landed(800, 0, FloorBand::Dry, Npc(puddle, Id::JadeFire)),
                 nowMs);
}

std::string FireStreak(Run& run)
{
    Kill(run, Boss::Liu, 30000);
    return MechOf(run).at("jade_fire_streak_s_max");
}
}  // namespace

DOJO_TEST(TjsRunWritesNaForEachKillFieldOfABossItDidNotKill)
{
    // PM 2026-12-23 (three's finding): a boss's kill fields are na in a run without its kill, so a wipe never reads as
    // a measured 0. The 7 that the close fills from the last pull without a kill (A10, A12, A20, Q17) are na only for a
    // boss never pulled; a wipe, then the kill, prints the kill's.
    std::array<char const*, 7> const lastPull = { "waters", "burst", "water4_to_burst_ms",
                                                  "burst_end_to_bubble_gone_ms", "lethal_to_breath_ms", "lethal_seen",
                                                  "breath_to_done_ms" };
    std::array<char const*, 40> const strict = {
        "bubble_dmg", "phase1_ms", "hydro_volleys", "hydro_pairs", "hydro_members_max", "wash_seen", "wash_ticks",
        "wash_hits_max", "mari_reach", "mari_loot", "mari_credit",
        "suns_dead", "zao_corrupted", "intensity_max_59051", "intensity_max_59726", "ultimate_casts", "suns_selectable",
        "sun_ms_max", "shas_released", "sha_ms_max", "shas_melee_hit", "lore_credit", "lore_holder", "lore_loot",
        "first_loot_empty",
        "essence_pct", "yulon_pct", "jade_fire_puddles", "jade_fire_streak_s_max", "liu_loot", "liu_credit",
        "bounds_casts", "bounds_by_figments", "bounds_expired", "gathering_doubt_seen", "release_heals",
        "touch_dispels", "figments_expected", "figments_made", "figments_wrong" };
    std::array<Boss, 4> const bosses = { Boss::Mari, Boss::Lorewalker, Boss::Liu, Boss::Sha };
    {
        Run run = Opened();  // no boss pulled
        std::map<std::string, std::string> const mech = MechOf(run);
        for (char const* name : strict)
            CHECK_EQ(mech.at(name), std::string("na"));
        for (char const* name : lastPull)
            CHECK_EQ(mech.at(name), std::string("na"));
        for (char const* name : { "done_mask", "waters_ticks", "bubble_stuck_pulls", "door_mari_wrong", "kill17_ms" })
            CHECK_EQ(mech.at(name), std::string("0"));
    }
    {
        Run run = Opened();  // every boss pulled and wiped
        uint64_t t = 1000;
        for (Boss boss : bosses)
        {
            Engage(run, boss, t);
            Wipe(run, boss, t + 5000);
            t += 10000;
        }
        std::map<std::string, std::string> const mech = MechOf(run);
        for (char const* name : strict)
            CHECK_EQ(mech.at(name), std::string("na"));
        for (char const* name : lastPull)
            CHECK(mech.at(name) != "na");
    }
    {
        Run run = Opened();  // every boss wiped once, then killed
        States states = Calm();
        uint64_t t = 1000;
        for (Boss boss : bosses)
        {
            run.Tick(With(states, boss, Enc::InProgress), {}, t);
            run.Tick(With(states, boss, Enc::NotStarted), {}, t + 5000);
            run.Tick(With(states, boss, Enc::InProgress), {}, t + 10000);
            states = With(states, boss, Enc::Done);
            run.Tick(states, {}, t + 15000);
            t += 20000;
        }
        std::map<std::string, std::string> const mech = MechOf(run);
        CHECK_EQ(mech.at("done_mask"), std::string("15"));
        for (char const* name : strict)
            CHECK(mech.at(name) != "na");
        for (char const* name : lastPull)
            CHECK(mech.at(name) != "na");
    }
    // #726 r1 M2: one of Mari and Liu pulled, the other never: each one's last-pull fields follow its own pulls.
    std::array<char const*, 4> const mariLast = { "waters", "burst", "water4_to_burst_ms",
                                                  "burst_end_to_bubble_gone_ms" };
    std::array<char const*, 3> const liuLast = { "lethal_to_breath_ms", "lethal_seen", "breath_to_done_ms" };
    for (Boss pulled : { Boss::Mari, Boss::Liu })
    {
        Run run = Opened();
        Engage(run, pulled, 1000);
        Wipe(run, pulled, 6000);
        std::map<std::string, std::string> const mech = MechOf(run);
        for (char const* name : mariLast)
            CHECK_EQ(mech.at(name) == "na", pulled != Boss::Mari);
        for (char const* name : liuLast)
            CHECK_EQ(mech.at(name) == "na", pulled != Boss::Liu);
    }
}

DOJO_TEST(TjsRunWritesAFightLinePerPullAndTheMechLineAtClose)
{
    Run run(Instance, 0);
    CHECK_EQ(run.Instance(), Instance);
    CHECK(run.Tick(Calm(), {}, 0).empty());
    Engage(run, Boss::Mari, 1000);
    run.TankDamage(50, 1000, 1000);
    run.TankDamage(900, 100, 1000);  // a killing blow counts up to the health the tank had
    std::vector<std::string> const lines = Kill(run, Boss::Mari, 11000);
    CHECK_EQ(lines.size(), std::size_t(2));  // the fight, then the pull's end
    CHECK(!lines.empty() &&
          lines[0] == "dojo_tjs_fight boss=mari pull=1 result=kill ms=10000 tank_loss_pct_s=1.50 variant=none");
    CHECK(!lines.empty() && lines.back().rfind("dojo_tjs_end instance=960001 pull=1 boss=mari result=kill ", 0) == 0);
    std::map<std::string, std::string> const mech = MechOf(run, 12000);
    CHECK_EQ(mech.at("done_mask"), std::string("1"));
    CHECK_EQ(mech.size(), MechNames.size() + 1);  // the instance and every field
    CHECK(run.Close(13000).empty());
}

namespace
{
// A fresh instance as its first player enters: no boss has loaded, so each encounter is to be decided.
States Fresh()
{
    return States{ Enc::ToBeDecided, Enc::ToBeDecided, Enc::ToBeDecided, Enc::ToBeDecided };
}

std::string FightOf(std::vector<std::string> const& lines)
{
    std::vector<std::string> const fights = Lines(lines, "dojo_tjs_fight");
    return fights.size() == 1 ? fights[0] : std::to_string(fights.size()) + " fight lines";
}
}  // namespace

DOJO_TEST(TjsRunCountsAPullBegunBeforeItsFirstTick)
{
    for (std::size_t i = 0; i < BossCount; ++i)
    {
        Boss const boss = static_cast<Boss>(i);
        for (States const& entry : { Fresh(), Calm() })
        {
            Run run(Instance, 0);
            run.Baseline(entry);
            CHECK(run.Tick(Only(boss, Enc::InProgress), {}, 1000).empty());
            run.TankDamage(50, 1000, 1000);  // 5% of the tank's health, in the pull
            std::string const want = std::string("dojo_tjs_fight boss=") + BossName(boss) +
                                     " pull=1 result=kill ms=2000 tank_loss_pct_s=2.50 variant=none";
            CHECK_EQ(FightOf(Kill(run, boss, 3000)), want);
        }
    }
}

DOJO_TEST(TjsRunHasNoLineForABossDoneAsItOpened)
{
    Run run(Instance, 0);
    run.Baseline(Only(Boss::Mari, Enc::Done));  // a saved instance
    CHECK(run.Tick(Only(Boss::Mari, Enc::Done), {}, 1000).empty());
    States next = Only(Boss::Mari, Enc::Done);
    CHECK(run.Tick(With(next, Boss::Liu, Enc::InProgress), {}, 2000).empty());
    CHECK_EQ(FightOf(run.Tick(With(next, Boss::Liu, Enc::Done), {}, 5000)),
             std::string("dojo_tjs_fight boss=liu pull=1 result=kill ms=3000 tank_loss_pct_s=0.00 variant=none"));
    std::string const mask = std::to_string((1u << unsigned(Boss::Mari)) | (1u << unsigned(Boss::Liu)));
    CHECK_EQ(FieldOf(MechOf(run, 6000), "done_mask"), mask);

    Run unread(Instance, 0);  // its map unloads before a tick: the entry is all it read
    unread.Baseline(Only(Boss::Mari, Enc::Done));
    CHECK_EQ(FieldOf(MechOf(unread, 500), "done_mask"), std::to_string(1u << unsigned(Boss::Mari)));
}

// Bosses a stimulus or a stage sets done before the first tick, without a fight: no line, and no count but the mask's.
DOJO_TEST(TjsRunCountsNothingForABossSetDoneBeforeItsFirstTick)
{
    Run run(Instance, 0);
    run.Baseline(Fresh());
    CHECK(run.Tick(With(Only(Boss::Mari, Enc::Done), Boss::Lorewalker, Enc::Done), {}, 1000).empty());
    std::map<std::string, std::string> mech = MechOf(run, 2000);
    Run plain(Instance, 0);
    plain.Baseline(Fresh());
    CHECK(plain.Tick(Calm(), {}, 1000).empty());
    std::map<std::string, std::string> const none = MechOf(plain, 2000);
    CHECK(FieldOf(mech, "done_mask") != FieldOf(none, "done_mask"));
    mech["done_mask"] = FieldOf(none, "done_mask");
    CHECK(mech == none);
}

DOJO_TEST(TjsRunKeepsItsBaselineAsTheRestOfThePartyEnters)
{
    Run run(Instance, 0);
    run.Baseline(Fresh());
    run.Tick(Only(Boss::Sha, Enc::InProgress), {}, 1000);
    run.Baseline(Calm());  // neither his end nor a new start
    run.Baseline(Only(Boss::Sha, Enc::Done));
    CHECK_EQ(FightOf(Kill(run, Boss::Sha, 5000)),
             std::string("dojo_tjs_fight boss=sha pull=1 result=kill ms=4000 tank_loss_pct_s=0.00 variant=none"));
}

// Everybody out of the instance and in again: the first run closes with the pull it saw, and the second, opened on a
// boss still in its fight, neither writes that pull again nor misses the next.
DOJO_TEST(TjsRunOpenedAgainWritesEachPullOnce)
{
    Run first(Instance, 0);
    first.Baseline(Fresh());
    first.Tick(Only(Boss::Mari, Enc::InProgress), {}, 1000);
    CHECK_EQ(FightOf(first.Close(Only(Boss::Mari, Enc::InProgress), {}, 4000)),
             std::string("dojo_tjs_fight boss=mari pull=1 result=wipe ms=3000 tank_loss_pct_s=0.00 variant=none"));

    Run second(Instance, 5000);
    second.Baseline(Only(Boss::Mari, Enc::InProgress));
    CHECK(second.Tick(Only(Boss::Mari, Enc::InProgress), {}, 6000).empty());
    CHECK(second.Tick(Calm(), {}, 7000).empty());
    CHECK(second.Tick(Only(Boss::Mari, Enc::InProgress), {}, 8000).empty());
    CHECK_EQ(FightOf(Kill(second, Boss::Mari, 10000)),
             std::string("dojo_tjs_fight boss=mari pull=1 result=kill ms=2000 tank_loss_pct_s=0.00 variant=none"));
}

// A start seen only by a sample errs long: before the first tick, back to the entry, after it back to the last tick,
// whoever enters in between.
DOJO_TEST(TjsRunTimesWhatItsFirstTickFindsFromTheEntry)
{
    Run run(Instance, 500);
    run.Baseline(Fresh());
    Sample beaten;
    beaten.yulonSeen = true;
    beaten.yulonBeaten = true;
    run.Tick(Only(Boss::Liu, Enc::InProgress), beaten, 1500);
    run.Cast(Id::Yulon, Id::CleansingBreath, 3000);
    Kill(run, Boss::Liu, 5000, beaten);
    std::map<std::string, std::string> const mech = MechOf(run, 6000);
    CHECK_EQ(FieldOf(mech, "lethal_seen"), std::string("1"));
    CHECK_EQ(FieldOf(mech, "lethal_to_breath_ms"), std::string("2500"));

    Run later(Instance, 500);
    later.Baseline(Fresh());
    later.Tick(Only(Boss::Liu, Enc::InProgress), {}, 1500);
    later.Baseline(Only(Boss::Liu, Enc::InProgress));
    later.Tick(Only(Boss::Liu, Enc::InProgress), beaten, 2500);
    later.Cast(Id::Yulon, Id::CleansingBreath, 3000);
    Kill(later, Boss::Liu, 5000, beaten);
    CHECK_EQ(FieldOf(MechOf(later, 6000), "lethal_to_breath_ms"), std::string("1500"));
}

DOJO_TEST(TjsRunEndsAPullByWhoWasStillAlive)
{
    auto const fight = [](Run& run) {
        Engage(run, Boss::Sha, 1000, Fighting(Boss::Sha, 80.0, 3.0, 5));
        Hold(run, Boss::Sha, 9000, Fighting(Boss::Sha, 41.5, 12.25, 1));
    };
    std::string const head = "dojo_tjs_end instance=960001 pull=1 boss=sha result=";
    {
        Run run = Opened();
        fight(run);
        CHECK_EQ(EndOf(Wipe(run, Boss::Sha, 10000, Quiet(0))),
                 head + "wipe ms=9000 boss_pct=41.50 alive=0 home_yd=12.25 evade=none");
    }
    {
        Run run = Opened();  // he left them standing: no wipe
        fight(run);
        CHECK_EQ(EndOf(Wipe(run, Boss::Sha, 10000, Quiet(1))),
                 head + "reset ms=9000 boss_pct=41.50 alive=1 home_yd=12.25 evade=none");
    }
    {
        Run run = Opened();
        fight(run);
        CHECK_EQ(EndOf(Kill(run, Boss::Sha, 10000, Quiet(1))),
                 head + "kill ms=9000 boss_pct=41.50 alive=1 home_yd=12.25 evade=none");
    }
    {
        Run run = Opened();  // everyone died, and one stood up again before the reading: still a wipe
        fight(run);
        run.Died(Player(P1), PartyLeft(0), 9500);
        CHECK_EQ(EndOf(Wipe(run, Boss::Sha, 10000, Quiet(1))),
                 head + "wipe ms=9000 boss_pct=41.50 alive=1 home_yd=12.25 evade=none");
    }
    {
        Run run = Opened();  // the party left in the fight: its last reading
        fight(run);
        CHECK_EQ(EndOf(run.Close(10000)), head + "lost ms=9000 boss_pct=41.50 alive=1 home_yd=12.25 evade=none");
    }
    {
        Run run = Opened();  // nobody read him or the members: neither a wipe nor a reset
        Engage(run, Boss::Sha, 1000);
        CHECK_EQ(EndOf(Wipe(run, Boss::Sha, 5000)),
                 head + "unknown ms=4000 boss_pct=na alive=na home_yd=na evade=none");
    }
}

DOJO_TEST(TjsRunEndsAnEvadeWhereItHappened)
{
    // The Sha's leash is read each tick of his own; the sample a second before could still show him well inside it.
    Run run = Opened();
    run.Evaded(Npc(1, Id::Sha), 4, 9.0);  // outside any pull: nothing
    Engage(run, Boss::Sha, 1000, Fighting(Boss::Sha, 99.0, 45.0, 5));
    run.Evaded(Npc(2, Id::Figment), 0, 70.0);  // not a boss
    run.Evaded(Npc(1, Id::Sha), 1, 53.4);
    CHECK_EQ(EndOf(Wipe(run, Boss::Sha, 2000, Quiet(5))),
             std::string("dojo_tjs_end instance=960001 pull=1 boss=sha result=reset ms=1000 boss_pct=99.00 alive=5 "
                         "home_yd=53.40 evade=boundary"));
    // The next pull starts with no reading of its own.
    Engage(run, Boss::Sha, 3000);
    CHECK_EQ(EndOf(Wipe(run, Boss::Sha, 4000)),
             std::string("dojo_tjs_end instance=960001 pull=2 boss=sha result=unknown ms=1000 boss_pct=na alive=na "
                         "home_yd=na evade=none"));
}

DOJO_TEST(TjsRunReadsTheBossesOnceMoreAsThePartyLeaves)
{
    Run run = Opened();
    Engage(run, Boss::Liu, 1000);
    std::vector<std::string> const lines = run.Close(Only(Boss::Liu, Enc::Done), {}, 30500);
    CHECK_EQ(Lines(lines, "dojo_tjs_fight").size(), std::size_t(1));
    CHECK_EQ(Lines(lines, "dojo_tjs_end").size(), std::size_t(1));
    CHECK(!lines.empty() && Fields(lines[0])["result"] == "kill");
    CHECK(!lines.empty() && Fields(lines.back())["done_mask"] == "4");

    Run lost = Opened();  // still fighting as the party left: lost
    Engage(lost, Boss::Sha, 1000);
    std::vector<std::string> const left = lost.Close(4000);
    CHECK(!left.empty() &&
          left[0] == "dojo_tjs_fight boss=sha pull=1 result=wipe ms=3000 tank_loss_pct_s=0.00 variant=none");
    CHECK(!left.empty() && Fields(left.back())["done_mask"] == "0");
}

DOJO_TEST(TjsRunNamesLorewalkersStoryOnHisFightAndTheMech)
{
    Run run = Opened();
    Sample told;
    told.told = Variant::Trial;  // set before IN_PROGRESS, so the engage tick has it
    Engage(run, Boss::Lorewalker, 1000, told);
    std::vector<std::string> const lines = run.Tick(Only(Boss::Lorewalker, Enc::Done), {}, 90000);
    CHECK(!lines.empty() && Fields(lines[0])["variant"] == "trial");
    CHECK_EQ(MechOf(run).at("variant"), std::string("trial"));

    Run late = Opened();  // told only after the engage tick: the pull's first nonzero reading
    Engage(late, Boss::Lorewalker, 1000);
    Sample suns;
    suns.told = Variant::Suns;
    Hold(late, Boss::Lorewalker, 2000, suns);
    std::vector<std::string> const sunsLines = late.Tick(Only(Boss::Lorewalker, Enc::Fail), {}, 5000);
    CHECK(!sunsLines.empty() && Fields(sunsLines[0])["variant"] == "suns");

    Run none = Opened();
    Engage(none, Boss::Mari, 1000, told);  // only Lorewalker's line names a story
    std::vector<std::string> const mari = Kill(none, Boss::Mari, 70000, told);
    CHECK(!mari.empty() && Fields(mari[0])["variant"] == "none");

    Run never = Opened();
    CHECK_EQ(MechOf(never).at("variant"), std::string("none"));
}

DOJO_TEST(TjsRunCountsMarisKillPullAfreshAtEachEngage)
{
    Run run = Opened();
    Engage(run, Boss::Mari, 1000);
    Water(run, 101, 2000);
    Wipe(run, Boss::Mari, 3000);  // the wiped pull's waters are gone at the next engage
    Engage(run, Boss::Mari, 10000);
    Sample bubbled;
    bubbled.mariBubble = true;
    bubbled.hydroVolleys = 1;
    Hold(run, Boss::Mari, 11000, bubbled);
    run.Damage(Player(P1), false, Npc(900, Id::Mari), 300, 11500);  // a hit while 106062 held
    run.Damage(Player(P1), false, Npc(900, Id::Mari), 0, 11600);    // zeroed: no hit (Q4)
    run.Damage(Npc(950, Id::Figment), false, Npc(900, Id::Mari), 300, 11700);
    for (uint64_t i = 0; i < 4; ++i)
        Water(run, 110 + i, 20000 + i * 1000);
    run.Prepared(Id::Mari, Id::BubbleBurst, 70000, 0);
    run.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, 70800);
    run.Damage(Player(P1), false, Npc(900, Id::Mari), 300, 70900);  // gone at its removal, before any sample
    Sample washed;
    washed.hydroVolleys = 3;
    washed.mariWash = true;
    washed.mariReach = 16.5;
    washed.washTicks = 2;
    Hold(run, Boss::Mari, 71000, washed);
    run.Damage(Player(P1), false, Npc(900, Id::Mari), 300, 71500);
    washed.washTicks = 5;
    washed.mariReach = 12.0;
    Hold(run, Boss::Mari, 72000, washed);
    run.Died(Npc(900, Id::Mari), Loot(true), 79000);
    run.Credited(Id::Mari, true);
    Sample end;
    end.hydroVolleys = 4;  // the end tick's sample counts for the instance's counters
    end.washTicks = 6;
    end.mariWash = true;   // but is not one of the pull's samples
    end.mariReach = 20.0;
    Kill(run, Boss::Mari, 80000, end);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("waters"), std::string("4"));
    CHECK_EQ(mech.at("burst"), std::string("1"));
    CHECK_EQ(mech.at("bubble_dmg"), std::string("1"));
    CHECK_EQ(mech.at("phase1_ms"), std::string("60000"));
    CHECK_EQ(mech.at("hydro_volleys"), std::string("4"));
    CHECK_EQ(mech.at("wash_seen"), std::string("2"));
    CHECK_EQ(mech.at("wash_ticks"), std::string("6"));
    CHECK_EQ(mech.at("mari_reach"), std::string("16.50"));
    CHECK_EQ(mech.at("mari_loot"), std::string("1"));
    CHECK_EQ(mech.at("mari_credit"), std::string("1"));

    Run quiet = Opened();  // no burst at the kill: phase 1 reads to the kill
    Engage(quiet, Boss::Mari, 1000);
    quiet.Credited(Id::Mari, false);  // credit already held: not this kill's
    quiet.Died(Npc(900, Id::Mari), Loot(false), 41000);
    Kill(quiet, Boss::Mari, 41000);
    std::map<std::string, std::string> const q = MechOf(quiet);
    CHECK_EQ(q.at("phase1_ms"), std::string("40000"));
    CHECK_EQ(q.at("burst"), std::string("0"));
    CHECK_EQ(q.at("mari_loot"), std::string("0"));
    CHECK_EQ(q.at("mari_credit"), std::string("0"));
}

DOJO_TEST(TjsRunCountsHydrolancesVolleyMemberPairsAndWashAwaysHits)
{
    Run run = Opened();
    Engage(run, Boss::Mari, 1000);
    run.SpellHit(Player(P1), Id::HydrolanceBottom, Landed(500, 1), 2000);
    run.SpellHit(Player(P1), Id::HydrolanceSide, Landed(500, 1), 2100);  // one volley, one member: one pair
    run.SpellHit(Player(P2), Id::HydrolancePulse, Landed(500, 2), 9000);
    run.SpellHit(Player(P3), Id::HydrolancePulse, Landed(500, 2), 9000);
    run.SpellHit(Player(P4), Id::HydrolancePulse, Landed(500, 2), 9100);
    CHECK(!run.Lost(Player(P4), 0, 0, 9100));  // absorbed to 0: it still landed (Q4, a bounded count)
    run.SpellHit(Player(P5), Id::HydrolancePulse, Landed(0, 2), 9200);  // nothing landed
    run.SpellHit(Npc(800, Id::Figment), Id::HydrolancePulse, Landed(500, 2), 9300);
    for (uint64_t i = 0; i < 5; ++i)
        run.SpellHit(Player(P2), Id::WashAwayHit, Landed(200), 30000 + i);
    run.SpellHit(Player(P3), Id::WashAwayHit, Landed(200), 30100);
    Kill(run, Boss::Mari, 80000);
    run.SpellHit(Player(P5), Id::HydrolancePulse, Landed(500, 3), 81000);  // no pull open: nothing
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("hydro_pairs"), std::string("4"));
    CHECK_EQ(mech.at("hydro_members_max"), std::string("3"));
    CHECK_EQ(mech.at("wash_hits_max"), std::string("5"));
}

DOJO_TEST(TjsRunWritesAHitLineWithTheDamageAMemberLost)
{
    Run run = Opened();
    run.Entered(P1, 86, Needed86);
    run.Entered(P2, 86, Needed86);
    Engage(run, Boss::Mari, 2000);
    TjsHit hit = Landed(3000, 1, FloorBand::Wading, Npc(700, 56542));
    hit.role = Role::Healer;
    run.SpellHit(Player(P2), Id::HydrolanceBottom, hit, 12500);
    std::optional<std::string> const line = run.Lost(Player(P2), 700, 2500, 12500);  // after armor and absorb
    CHECK(line && *line == "dojo_tjs_hit spell=106267 victim=2 role=healer src=56542 ms=10500 floor_band=wading "
                           "pct=5.00");
    CHECK(!run.Lost(Player(P2), 700, 2500, 12500));  // its kept hit went with its line

    run.SpellHit(Player(P3), Id::HydrolanceBottom, hit, 13000);  // never entered: no line
    CHECK(!run.Lost(Player(P3), 700, 2500, 13000));
    run.SpellHit(Player(P1), 99999, hit, 13100);  // not a watched spell
    CHECK(!run.Lost(Player(P1), 700, 2500, 13100));
    run.SpellHit(Player(P1), Id::HydrolanceBottom, hit, 14000);  // absorbed to 0: nothing lost, no line
    CHECK(!run.Lost(Player(P1), 700, 0, 14000));
    run.SpellHit(Player(P1), Id::HydrolanceBottom, hit, 15000);  // another attacker's damage is not its damage
    CHECK(!run.Lost(Player(P1), 701, 2500, 15000));
    CHECK(!run.Lost(Player(P1), 700, 2500, 15000));  // and the mismatch dropped it
    run.SpellHit(Player(P1), Id::HydrolanceBottom, hit, 16000);  // nor a later millisecond's
    CHECK(!run.Lost(Player(P1), 700, 2500, 16001));
    TjsHit noHealth = hit;
    noHealth.maxHealth = 0;
    run.SpellHit(Player(P1), Id::HydrolanceBottom, noHealth, 17000);
    CHECK(!run.Lost(Player(P1), 700, 2500, 17000));
    run.SpellHit(Player(P1), Id::JadeFireDamage, hit, 18000);  // Liu's spell, Liu not pulled (Q16)
    CHECK(!run.Lost(Player(P1), 700, 2500, 18000));
    CHECK(!run.Lost(Player(P1), 700, 2500, 19000));  // damage with no hit kept

    Engage(run, Boss::Sha, 20000);  // the Sha's melee is spell 0
    TjsHit melee = Landed(6000, 0, FloorBand::Dry, Npc(600, Id::Sha));
    run.SpellHit(Player(P1), Id::ShaMelee, melee, 21000);
    std::optional<std::string> const sha = run.Lost(Player(P1), 600, 5000, 21000);
    CHECK(sha && *sha == "dojo_tjs_hit spell=0 victim=1 role=dps src=56439 ms=1000 floor_band=dry pct=10.00");
    run.SpellHit(Player(P1), Id::Nothingness, melee, 21500);  // counted, never a line
    CHECK(!run.Lost(Player(P1), 600, 5000, 21500));
}

DOJO_TEST(TjsRunNamesEachHitSpellsBoss)
{
    for (uint32_t spell : { Id::HydrolanceBottom, Id::HydrolanceSide, Id::HydrolancePulse, Id::WashAwayHit,
                            Id::CorruptedWaters })
        CHECK_MSG(HitBoss(spell) == Boss::Mari, std::to_string(spell));
    CHECK(HitBoss(Id::JadeFireDamage) == Boss::Liu);
    CHECK(HitBoss(Id::WitherWill) == Boss::Sha);
    CHECK(HitBoss(Id::ShaMelee) == Boss::Sha);
    CHECK(!HitBoss(Id::Nothingness));
    CHECK(!HitBoss(99999));
}

DOJO_TEST(TjsRunClassesTheFloorUnderAHit)
{
    CHECK(BandOf(174.20f, 10.0f, true) == FloorBand::Wading);
    CHECK(BandOf(174.20f, 19.9f, true) == FloorBand::Wading);
    CHECK(BandOf(174.20f, 20.0f, true) == FloorBand::Dry);  // the reach is strict
    CHECK(BandOf(174.20f, 13.9f, false) == FloorBand::Wading);
    CHECK(BandOf(174.20f, 15.0f, false) == FloorBand::Dry);  // 14 yd behind the centre
    CHECK(BandOf(173.95f, 5.0f, true) == FloorBand::Dry);    // the band's edges are out
    CHECK(BandOf(174.45f, 5.0f, true) == FloorBand::Dry);
    CHECK(BandOf(170.25f, 29.9f, false) == FloorBand::Lower);
    CHECK(BandOf(170.25f, 30.0f, true) == FloorBand::Dry);
    CHECK(BandOf(170.00f, 5.0f, true) == FloorBand::Dry);
    CHECK(BandOf(172.00f, 5.0f, true) == FloorBand::Dry);
    CHECK(BandOf(NoHeight, 5.0f, true) == FloorBand::Unknown);  // GetHeight found no floor: never dry (M3)
    CHECK(BandOf(-200000.0f, 25.0f, false) == FloorBand::Unknown);  // VMAP_INVALID_HEIGHT_VALUE, what it gives
    CHECK(BandOf(NoHeight + 1.0f, 5.0f, true) == FloorBand::Dry);
}

DOJO_TEST(TjsRunCountsCorruptedWatersByTheFloorOverEveryMariPull)
{
    Run run = Opened();
    Engage(run, Boss::Mari, 1000);
    run.SpellHit(Player(P1), Id::CorruptedWaters, Landed(1000, 0, FloorBand::Dry), 2000);
    run.SpellHit(Player(P2), Id::CorruptedWaters, Landed(1000, 0, FloorBand::Wading), 2000);
    Sample ticks;
    ticks.watersTicks = 3;
    Wipe(run, Boss::Mari, 5000, ticks);  // each pull's last count is added at its end (Q14)
    run.SpellHit(Player(P1), Id::CorruptedWaters, Landed(1000, 0, FloorBand::Dry), 6000);  // no pull: none
    Engage(run, Boss::Mari, 10000);
    run.SpellHit(Player(P3), Id::CorruptedWaters, Landed(1000, 0, FloorBand::Lower), 11000);
    run.SpellHit(Player(P4), Id::CorruptedWaters, Landed(1000, 0, FloorBand::Dry), 11500);
    CHECK(!run.Lost(Player(P4), 0, 0, 11500));  // absorbed to 0 on dry floor: C6 still counts it (Q4)
    run.SpellHit(Player(P5), Id::CorruptedWaters, Landed(0, 0, FloorBand::Dry), 11600);  // nothing landed
    run.SpellHit(Player(P2), Id::CorruptedWaters, Landed(1000, 0, FloorBand::Unknown), 11700);  // no floor read
    ticks.watersTicks = 5;
    Hold(run, Boss::Mari, 12000, ticks);
    Kill(run, Boss::Mari, 13000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("waters_ticks"), std::string("8"));
    CHECK_EQ(mech.at("waters_hits"), std::string("5"));
    CHECK_EQ(mech.at("waters_hits_dry"), std::string("2"));
    CHECK_EQ(mech.at("waters_hits_wading"), std::string("1"));
    CHECK_EQ(mech.at("waters_hits_unknown"), std::string("1"));
}

DOJO_TEST(TjsRunReadsMarisChainsInHerKillPull)
{
    Run run = Opened();
    Engage(run, Boss::Mari, 1000);
    FourWaters(run, 110, 7000);  // the fourth at 10000
    run.Prepared(Id::Mari, Id::BubbleBurst, 15500, 0);
    run.Cast(Id::Mari, Id::BubbleBurst, 20000);
    run.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, 20500);
    Kill(run, Boss::Mari, 60000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("water4_to_burst_ms"), std::string("5500"));
    CHECK_EQ(mech.at("burst_end_to_bubble_gone_ms"), std::string("500"));
    CHECK_EQ(mech.at("bubble_gone_seen"), std::string("1"));
    CHECK_EQ(mech.at("bubble_stuck_pulls"), std::string("0"));

    // The core's order: Bubble Burst's own effect (164, on her) takes the bubble off in handle_immediate, before
    // the cast's hook, in one millisecond (C2).
    Run core = Opened();
    Engage(core, Boss::Mari, 1000);
    FourWaters(core, 110, 7000);
    core.Prepared(Id::Mari, Id::BubbleBurst, 15500, 0);
    core.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, 20000);
    core.Cast(Id::Mari, Id::BubbleBurst, 20000);
    Kill(core, Boss::Mari, 60000);
    std::map<std::string, std::string> const c = MechOf(core);
    CHECK_EQ(c.at("burst_end_to_bubble_gone_ms"), std::string("0"));
    CHECK_EQ(c.at("bubble_gone_seen"), std::string("1"));
    CHECK_EQ(c.at("bubble_stuck_pulls"), std::string("0"));

    Run early = Opened();  // a remove before Bubble Burst began is not its going
    Engage(early, Boss::Mari, 1000);
    FourWaters(early, 110, 7000);
    early.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, 15000);
    early.Prepared(Id::Mari, Id::BubbleBurst, 15500, 0);
    early.Cast(Id::Mari, Id::BubbleBurst, 20000);
    Kill(early, Boss::Mari, 60000);
    std::map<std::string, std::string> const e = MechOf(early);
    CHECK_EQ(e.at("burst_end_to_bubble_gone_ms"), std::string("40000"));
    CHECK_EQ(e.at("bubble_gone_seen"), std::string("0"));
    CHECK_EQ(e.at("bubble_stuck_pulls"), std::string("1"));

    Run held = Opened();  // the bubble still on at her kill: read to the kill, never past it (Q20)
    Engage(held, Boss::Mari, 1000);
    held.Cast(Id::Mari, Id::BubbleBurst, 20000);
    held.Died(Npc(900, Id::Mari), Plain(), 21500);
    held.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Death, 21500);  // her death is no going
    Kill(held, Boss::Mari, 22000);
    std::map<std::string, std::string> const h = MechOf(held);
    CHECK_EQ(h.at("burst_end_to_bubble_gone_ms"), std::string("2000"));
    CHECK_EQ(h.at("bubble_gone_seen"), std::string("0"));
    CHECK_EQ(h.at("water4_to_burst_ms"), std::string("0"));  // no fourth water: no chain
}

DOJO_TEST(TjsRunReadsMarisLastPullWithoutAKillToItsClose)
{
    // No kill: the last pull's waters, burst and chains, each read long to that pull's close, the earlier of the
    // party's wipe (its last member dead) and her reset (A12, A20).
    Run run = Opened();
    Engage(run, Boss::Mari, 1000);
    FourWaters(run, 110, 7000);
    run.Died(Player(P2), PartyLeft(1), 20000);  // one member down: no wipe
    run.Died(Player(P1), PartyLeft(0), 30000);  // the party's wipe
    Wipe(run, Boss::Mari, 45000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("waters"), std::string("4"));
    CHECK_EQ(mech.at("burst"), std::string("0"));
    CHECK_EQ(mech.at("water4_to_burst_ms"), std::string("20000"));
    CHECK_EQ(mech.at("bubble_stuck_pulls"), std::string("1"));  // no burst within 7 s
    CHECK_EQ(mech.at("done_mask"), std::string("0"));

    Run gone = Opened();  // the bubble went inside its window: seen, not stuck
    Engage(gone, Boss::Mari, 1000);
    FourWaters(gone, 110, 7000);
    gone.Prepared(Id::Mari, Id::BubbleBurst, 15000, 0);
    gone.Cast(Id::Mari, Id::BubbleBurst, 17000);
    gone.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, 19000);
    Wipe(gone, Boss::Mari, 40000);
    std::map<std::string, std::string> const g = MechOf(gone);
    CHECK_EQ(g.at("water4_to_burst_ms"), std::string("5000"));
    CHECK_EQ(g.at("burst_end_to_bubble_gone_ms"), std::string("2000"));  // at 2000, not stuck
    CHECK_EQ(g.at("bubble_gone_seen"), std::string("1"));
    CHECK_EQ(g.at("bubble_stuck_pulls"), std::string("0"));

    Run core = Opened();  // the core's order without a kill: the remove, then the cast, in one millisecond (C2)
    Engage(core, Boss::Mari, 1000);
    FourWaters(core, 110, 7000);
    core.Prepared(Id::Mari, Id::BubbleBurst, 15000, 0);
    core.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, 17000);
    core.Cast(Id::Mari, Id::BubbleBurst, 17000);
    Wipe(core, Boss::Mari, 40000);
    std::map<std::string, std::string> const k = MechOf(core);
    CHECK_EQ(k.at("burst_end_to_bubble_gone_ms"), std::string("0"));
    CHECK_EQ(k.at("bubble_gone_seen"), std::string("1"));
    CHECK_EQ(k.at("bubble_stuck_pulls"), std::string("0"));

    Run reset = Opened();  // her reset takes the bubble off: that is no going (AuraEnd::Evade)
    Engage(reset, Boss::Mari, 1000);
    FourWaters(reset, 110, 7000);
    reset.Prepared(Id::Mari, Id::BubbleBurst, 15000, 0);
    reset.Cast(Id::Mari, Id::BubbleBurst, 17000);
    reset.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Evade, 18000);
    Wipe(reset, Boss::Mari, 21000);
    std::map<std::string, std::string> const r = MechOf(reset);
    CHECK_EQ(r.at("burst_end_to_bubble_gone_ms"), std::string("4000"));
    CHECK_EQ(r.at("bubble_gone_seen"), std::string("0"));
    CHECK_EQ(r.at("bubble_stuck_pulls"), std::string("1"));
}

DOJO_TEST(TjsRunCountsEveryMariPullStuckInHerBubble)
{
    Run run = Opened();
    // Pull 1: Bubble Burst 7.001 s after the fourth water: stuck.
    Engage(run, Boss::Mari, 1000);
    FourWaters(run, 110, 7000);
    run.Prepared(Id::Mari, Id::BubbleBurst, 17001, 0);
    Wipe(run, Boss::Mari, 30000);
    // Pull 2: exactly 7 s, and the bubble 2.001 s after the cast's end: stuck the second way.
    Engage(run, Boss::Mari, 40000);
    FourWaters(run, 120, 41000);
    run.Prepared(Id::Mari, Id::BubbleBurst, 51000, 0);
    run.Cast(Id::Mari, Id::BubbleBurst, 52000);
    run.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, 54001);
    Wipe(run, Boss::Mari, 60000);
    // Pull 3: inside both windows, then killed; its own bubble went, so the run's flag is set.
    Engage(run, Boss::Mari, 70000);
    FourWaters(run, 130, 71000);
    run.Prepared(Id::Mari, Id::BubbleBurst, 81000, 0);
    run.Cast(Id::Mari, Id::BubbleBurst, 82000);
    run.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, 84000);
    Kill(run, Boss::Mari, 90000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("bubble_stuck_pulls"), std::string("2"));
    CHECK_EQ(mech.at("bubble_gone_seen"), std::string("1"));

    Run open = Opened();  // a pull closed inside the 7 s with no burst yet: not stuck (no reading)
    Engage(open, Boss::Mari, 1000);
    FourWaters(open, 110, 7000);
    Wipe(open, Boss::Mari, 16000);
    CHECK_EQ(MechOf(open).at("bubble_stuck_pulls"), std::string("0"));
}

// A burst whose end never comes reads from when it was due: 4 s after its last start, at most 9 s after its first (one
// cut and the recast 1 s later). So the bubble's 2 s bar fails it, and a loop of cuts can't stay under it.
DOJO_TEST(TjsRunReadsABurstThatNeverEndsFromWhenItWasDue)
{
    struct Case
    {
        std::vector<uint64_t> starts;
        uint64_t closed;
        std::string gone;
        std::string stuck;
    };
    for (Case const& c : { Case{ { 15000 }, 40000, "21000", "1" },               // cut, and never cast again
                           Case{ { 15000 }, 21001, "2001", "1" },
                           Case{ { 15000 }, 21000, "2000", "0" },                // at the bar
                           Case{ { 15000 }, 18000, "0", "0" },                   // the pull closed during the cast
                           Case{ { 15000, 19500 }, 24000, "500", "0" },          // cut once, its recast due at 23500
                           Case{ { 15000, 19900, 24800, 29700 }, 30000, "6000", "1" } })  // cut over and over
    {
        Run run = Opened();
        Engage(run, Boss::Mari, 1000);
        FourWaters(run, 110, 7000);
        for (uint64_t start : c.starts)
            run.Prepared(Id::Mari, Id::BubbleBurst, start, 0);
        Wipe(run, Boss::Mari, c.closed);
        std::map<std::string, std::string> const mech = MechOf(run);
        std::string const at = std::to_string(c.starts.size()) + " starts, closed at " + std::to_string(c.closed);
        CHECK_MSG(mech.at("burst") == "1", at);
        CHECK_MSG(mech.at("water4_to_burst_ms") == "5000", at);  // the first start's
        CHECK_MSG(mech.at("burst_end_to_bubble_gone_ms") == c.gone, at + ": " + mech.at("burst_end_to_bubble_gone_ms"));
        CHECK_MSG(mech.at("bubble_gone_seen") == "0", at);
        CHECK_MSG(mech.at("bubble_stuck_pulls") == c.stuck, at);
    }

    Run again = Opened();  // cut once, and the recast ends: a good burst
    Engage(again, Boss::Mari, 1000);
    FourWaters(again, 110, 7000);
    again.Prepared(Id::Mari, Id::BubbleBurst, 15000, 0);
    again.Prepared(Id::Mari, Id::BubbleBurst, 19500, 0);
    again.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, 23500);
    again.Cast(Id::Mari, Id::BubbleBurst, 23500);
    Kill(again, Boss::Mari, 60000);
    std::map<std::string, std::string> const a = MechOf(again);
    CHECK_EQ(a.at("water4_to_burst_ms"), std::string("5000"));
    CHECK_EQ(a.at("burst_end_to_bubble_gone_ms"), std::string("0"));
    CHECK_EQ(a.at("bubble_gone_seen"), std::string("1"));
    CHECK_EQ(a.at("bubble_stuck_pulls"), std::string("0"));
}

// An end that comes at last doesn't make up for the time she was immune: past 9 s after the first start (one cut and
// its recast) the bubble reads from there, so a loop of cuts fails even when a cast ends.
DOJO_TEST(TjsRunForgivesABurstOneCutOnly)
{
    struct Case
    {
        char const* what;
        std::vector<uint64_t> starts;
        uint64_t end;
        std::string gone;
        std::string stuck;
    };
    std::vector<uint64_t> loop;
    for (uint64_t i = 0; i < 13; ++i)
        loop.push_back(15000 + i * 4900);
    for (Case const& c : { Case{ "one cut, as late as it can be", { 15000, 20000 }, 24000, "0", "0" },
                           Case{ "at the bar", { 15000, 22000 }, 26000, "2000", "0" },
                           Case{ "past the bar", { 15000, 22001 }, 26001, "2001", "1" },
                           Case{ "two cuts", { 15000, 19900, 24800 }, 28800, "4800", "1" },
                           Case{ "one cut, then a minute of refusals", { 15000, 77000 }, 81000, "57000", "1" },
                           Case{ "twelve cuts", loop, 77800, "53800", "1" } })
    {
        Run run = Opened();
        Engage(run, Boss::Mari, 1000);
        FourWaters(run, 110, 7000);
        for (uint64_t start : c.starts)
            run.Prepared(Id::Mari, Id::BubbleBurst, start, 0);
        run.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, c.end);
        run.Cast(Id::Mari, Id::BubbleBurst, c.end);
        Kill(run, Boss::Mari, 120000);
        std::map<std::string, std::string> const mech = MechOf(run);
        std::string const what = c.what;
        std::string const gone = mech.at("burst_end_to_bubble_gone_ms");
        CHECK_MSG(gone == c.gone, what + ": " + gone);
        CHECK_MSG(mech.at("bubble_stuck_pulls") == c.stuck, what);
        CHECK_MSG(mech.at("bubble_gone_seen") == "1", what);
        CHECK_MSG(mech.at("water4_to_burst_ms") == "5000", what);
    }
}

// Only Mari's own Bubble Burst, in her pull, starts the clock.
DOJO_TEST(TjsRunTakesTheBurstFromMariInHerPull)
{
    Run run = Opened();
    run.Prepared(Id::Mari, Id::BubbleBurst, 500, 0);
    Engage(run, Boss::Mari, 1000);
    FourWaters(run, 110, 7000);
    run.Prepared(Id::Yulon, Id::BubbleBurst, 12000, 0);
    run.Prepared(Id::Mari, Id::CleansingBreath, 13000, 0);
    run.Prepared(Id::Mari, Id::BubbleBurst, 15000, 0);
    run.AuraRemoved(Npc(900, Id::Mari), Id::WaterBubble, AuraEnd::Scripted, 19000);
    run.Cast(Id::Mari, Id::BubbleBurst, 19000);
    Kill(run, Boss::Mari, 60000);
    run.Prepared(Id::Mari, Id::BubbleBurst, 61000, 0);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("water4_to_burst_ms"), std::string("5000"));
    CHECK_EQ(mech.at("burst_end_to_bubble_gone_ms"), std::string("0"));
    CHECK_EQ(mech.at("bubble_stuck_pulls"), std::string("0"));
}

DOJO_TEST(TjsRunCountsLorewalkersSunsTrialAndShas)
{
    Run run = Opened();
    Engage(run, Boss::Lorewalker, 1000);
    Sample selectable;
    selectable.sunsSelectable = { 501, 502 };
    Hold(run, Boss::Lorewalker, 11000, selectable);  // first seen at 11000: from the read before, 1000 (errs long)
    selectable.sunsSelectable = { 501, 502, 503 };
    Hold(run, Boss::Lorewalker, 12000, selectable);
    run.Died(Npc(501, Id::Sun), Plain(), 30000);
    run.Died(Npc(502, Id::Sun), Plain(), 70500);  // 69500 after it was first selectable
    run.Died(Npc(503, Id::Sun), Plain(), 40000);
    run.Created(Npc(601, Id::HauntingSha), 20000);
    run.Created(Npc(601, Id::HauntingSha), 21000);  // the same Sha again: no new release (A20)
    run.Created(Npc(602, Id::HauntingSha), 22000);
    run.Died(Npc(601, Id::HauntingSha), Plain(), 44000);
    run.Died(Npc(601, Id::HauntingSha), Plain(), 90000);  // its first death stands
    run.Damage(Player(P1), true, Npc(601, Id::HauntingSha), 100, 30000);   // a melee dealer
    run.Damage(Player(P2), false, Npc(602, Id::HauntingSha), 100, 30000);  // not one
    run.Damage(Player(P1), true, Npc(602, Id::HauntingSha), 0, 30000);     // no damage
    run.AuraApplied(Npc(700, Id::Zao), Id::ShaCorruption, 1, 50000);
    run.AuraApplied(Npc(701, Id::Strife), Id::Intensity, 6, 51000);
    run.AuraApplied(Npc(701, Id::Strife), Id::Intensity, 10, 52000);
    run.AuraApplied(Npc(701, Id::Strife), Id::Intensity, 3, 53000);
    run.Cast(Id::Strife, Id::UltimatePower, 54000);
    run.Cast(Id::Peril, Id::UltimatePower, 55000);
    run.Died(Npc(701, Id::Strife), Loot(false), 60000);  // the trial's first foe: its list emptied
    run.Died(Npc(702, Id::Peril), Loot(true), 61000);    // the holder
    run.Credited(Id::Lorewalker, true);
    Kill(run, Boss::Lorewalker, 100000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("suns_dead"), std::string("3"));
    CHECK_EQ(mech.at("suns_selectable"), std::string("3"));
    CHECK_EQ(mech.at("sun_ms_max"), std::string("69500"));
    CHECK_EQ(mech.at("shas_released"), std::string("2"));
    CHECK_EQ(mech.at("sha_ms_max"), std::string("78000"));  // the second never died: read long to the kill
    CHECK_EQ(mech.at("shas_melee_hit"), std::string("1"));
    CHECK_EQ(mech.at("zao_corrupted"), std::string("1"));
    CHECK_EQ(mech.at("intensity_max_59051"), std::string("10"));
    CHECK_EQ(mech.at("intensity_max_59726"), std::string("0"));
    CHECK_EQ(mech.at("ultimate_casts"), std::string("2"));
    CHECK_EQ(mech.at("lore_credit"), std::string("1"));
    CHECK_EQ(mech.at("lore_holder"), std::to_string(Id::Peril));
    CHECK_EQ(mech.at("lore_loot"), std::string("1"));
    CHECK_EQ(mech.at("first_loot_empty"), std::string("1"));

    Run suns = Opened();  // Zao the holder, no trial foe: no first list
    Engage(suns, Boss::Lorewalker, 1000);
    suns.Died(Npc(700, Id::Zao), Loot(true), 50000);
    Kill(suns, Boss::Lorewalker, 51000);
    std::map<std::string, std::string> const s = MechOf(suns);
    CHECK_EQ(s.at("lore_holder"), std::to_string(Id::Zao));
    CHECK_EQ(s.at("first_loot_empty"), std::string("0"));
}

DOJO_TEST(TjsRunReadsLiusPercentsFireAndChains)
{
    Run run = Opened();
    Engage(run, Boss::Liu, 1000);
    Sample s;
    s.liuPct = 71.0;
    Hold(run, Boss::Liu, 2000, s);
    s.liuPct = 68.4;
    s.liuEssence = true;
    Hold(run, Boss::Liu, 3000, s);
    s.liuPct = 66.0;
    Hold(run, Boss::Liu, 4000, s);  // the first sample with it stands
    s.liuPct = 29.1;
    s.yulonSeen = true;
    Hold(run, Boss::Liu, 5000, s);
    run.Created(Npc(801, Id::JadeFire), 6000);
    run.Created(Npc(802, Id::JadeFire), 7000);
    run.Created(Npc(801, Id::JadeFire), 7500);  // the same puddle
    Hold(run, Boss::Liu, 40000, s);
    s.yulonBeaten = true;
    Hold(run, Boss::Liu, 41000, s);  // her lethal hit landed in the second before (errs long, Q17)
    Hold(run, Boss::Liu, 42000, s);  // the first sample with it stands
    run.Cast(Id::Yulon, Id::CleansingBreath, 52000);
    run.Died(Npc(804, Id::Liu), Loot(true), 60000);
    run.Credited(Id::Liu, true);
    Kill(run, Boss::Liu, 61000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("essence_pct"), std::string("68.40"));
    CHECK_EQ(mech.at("yulon_pct"), std::string("29.10"));
    CHECK_EQ(mech.at("jade_fire_puddles"), std::string("2"));
    CHECK_EQ(mech.at("lethal_to_breath_ms"), std::string("12000"));
    CHECK_EQ(mech.at("lethal_seen"), std::string("1"));
    CHECK_EQ(mech.at("breath_to_done_ms"), std::string("8000"));
    CHECK_EQ(mech.at("liu_loot"), std::string("1"));
    CHECK_EQ(mech.at("liu_credit"), std::string("1"));

    Run blind = Opened();  // no lethal hit seen at all: the 0 is flagged unread (A21 Q17)
    Engage(blind, Boss::Liu, 1000);
    blind.Cast(Id::Yulon, Id::CleansingBreath, 52000);
    blind.Died(Npc(804, Id::Liu), Plain(), 60000);
    Kill(blind, Boss::Liu, 61000);
    std::map<std::string, std::string> const b = MechOf(blind);
    CHECK_EQ(b.at("lethal_seen"), std::string("0"));
    CHECK_EQ(b.at("lethal_to_breath_ms"), std::string("0"));
    CHECK_EQ(b.at("breath_to_done_ms"), std::string("8000"));

    Run again = Opened();  // an earlier pull's lethal hit never stands for the kill pull's (the PM's Q17 guard)
    Engage(again, Boss::Liu, 1000);
    Sample beaten;
    beaten.yulonBeaten = true;
    Hold(again, Boss::Liu, 30000, beaten);
    Wipe(again, Boss::Liu, 40000);
    Engage(again, Boss::Liu, 50000);
    again.Cast(Id::Yulon, Id::CleansingBreath, 90000);
    Kill(again, Boss::Liu, 95000);
    std::map<std::string, std::string> const a = MechOf(again);
    CHECK_EQ(a.at("lethal_seen"), std::string("0"));
    CHECK_EQ(a.at("lethal_to_breath_ms"), std::string("0"));
    CHECK_EQ(a.at("breath_to_done_ms"), std::string("5000"));  // no death hook: to the kill
}

DOJO_TEST(TjsRunReadsLiusLastPullWithoutAKillToItsClose)
{
    // A10: no DONE, her last pull's chain read long, to the breath and then to that pull's close (here the run's: she
    // never reset).
    Run run = Opened();
    Engage(run, Boss::Liu, 1000);
    Sample beaten;
    Hold(run, Boss::Liu, 39000);
    beaten.yulonBeaten = true;
    Hold(run, Boss::Liu, 40000, beaten);  // lethal at 39000
    run.Cast(Id::Yulon, Id::CleansingBreath, 52000);
    std::map<std::string, std::string> const mech = MechOf(run, 100000);
    CHECK_EQ(mech.at("lethal_to_breath_ms"), std::string("13000"));
    CHECK_EQ(mech.at("breath_to_done_ms"), std::string("48000"));
    CHECK_EQ(mech.at("lethal_seen"), std::string("1"));

    Run noBreath = Opened();
    Engage(noBreath, Boss::Liu, 1000);
    Hold(noBreath, Boss::Liu, 40000);
    Hold(noBreath, Boss::Liu, 41000, beaten);  // lethal at 40000
    Wipe(noBreath, Boss::Liu, 70000);
    std::map<std::string, std::string> const n = MechOf(noBreath, 100000);
    CHECK_EQ(n.at("lethal_to_breath_ms"), std::string("30000"));  // to that pull's reset
    CHECK_EQ(n.at("breath_to_done_ms"), std::string("0"));
    CHECK_EQ(n.at("lethal_seen"), std::string("1"));

    Run fell = Opened();  // the party's wipe closes the pull before her reset is seen
    Engage(fell, Boss::Liu, 1000);
    Hold(fell, Boss::Liu, 40000);
    Hold(fell, Boss::Liu, 41000, beaten);
    fell.Died(Player(P1), PartyLeft(0), 60000);
    Wipe(fell, Boss::Liu, 70000);
    CHECK_EQ(MechOf(fell, 100000).at("lethal_to_breath_ms"), std::string("20000"));
}

DOJO_TEST(TjsRunMeasuresTheLongestJadeFireStreak)
{
    Run run = Opened();
    Engage(run, Boss::Liu, 1000);
    for (uint64_t t = 2000; t <= 6000; t += 1000)
        Fire(run, P1, t);  // five in a row in a lost pull
    Wipe(run, Boss::Liu, 7000);
    Engage(run, Boss::Liu, 10000);
    for (uint64_t t : { 11000, 12000, 13000, 15000 })
        Fire(run, P1, t);  // three, then a gap of two seconds
    for (uint64_t t : { 11500, 13000, 14501 })
        Fire(run, P2, t);  // 1500 ms keeps a streak, 1501 ends it
    run.SpellHit(Npc(950, Id::Figment), Id::JadeFireDamage, Landed(800, 0, FloorBand::Dry, Npc(PuddleOne,
                 Id::JadeFire)), 11000);
    run.SpellHit(Player(P3), Id::JadeFireDamage, Landed(0, 0, FloorBand::Dry, Npc(PuddleOne, Id::JadeFire)), 11000);
    CHECK_EQ(FireStreak(run), std::string("3"));
}

DOJO_TEST(TjsRunCountsAJadeFireStreakInSecondsNotHits)
{
    Run run = Opened();
    Engage(run, Boss::Liu, 1000);
    for (uint64_t t : { 2000, 3000 })
    {
        Fire(run, P1, t, PuddleOne);  // two overlapping puddles: two seconds
        Fire(run, P1, t + 400, PuddleTwo);
    }
    for (uint64_t t : { 10000, 11020, 11980 })
        Fire(run, P2, t);  // one puddle's clock, late and early: three
    Fire(run, P2, 11980);  // a tick that hits twice is still one second
    CHECK_EQ(FireStreak(run), std::string("3"));
}

DOJO_TEST(TjsRunReadsEachJadeFiresOwnStreak)
{
    for (uint64_t offset : { 0, 1, 250, 400, 499, 500, 600, 750, 900, 999 })
    {
        Run run = Opened();
        Engage(run, Boss::Liu, 1000);
        for (uint64_t t : { 2000, 3000 })
        {
            Fire(run, P1, t, PuddleOne);
            Fire(run, P1, t + offset, PuddleTwo);
        }
        CHECK_MSG(FireStreak(run) == "2", "offset " + std::to_string(offset));
    }

    Run longer = Opened();  // a third second in one puddle is three, the other's ticks beside it or not
    Engage(longer, Boss::Liu, 1000);
    for (uint64_t t : { 2000, 3000, 4000 })
        Fire(longer, P1, t, PuddleOne);
    for (uint64_t t : { 2600, 3600 })
        Fire(longer, P1, t, PuddleTwo);
    CHECK_EQ(FireStreak(longer), std::string("3"));

    Run apart = Opened();  // one puddle, two players: neither's streak is the other's
    Engage(apart, Boss::Liu, 1000);
    for (uint64_t t : { 2000, 3000 })
    {
        Fire(apart, P1, t);
        Fire(apart, P2, t + 500);
    }
    CHECK_EQ(FireStreak(apart), std::string("2"));
}

DOJO_TEST(TjsRunCarriesAJadeFireStreakIntoTheNextPuddle)
{
    Run across = Opened();
    Engage(across, Boss::Liu, 1000);
    for (uint64_t t : { 2000, 3000 })
        Fire(across, P1, t, PuddleOne);
    for (uint64_t t : { 3600, 4600 })
        Fire(across, P1, t, PuddleTwo);
    CHECK_EQ(FireStreak(across), std::string("3"));

    Run apart = Opened();
    Engage(apart, Boss::Liu, 1000);
    for (uint64_t t : { 2000, 3000 })
        Fire(apart, P1, t, PuddleOne);
    for (uint64_t t : { 4600, 5600 })
        Fire(apart, P1, t, PuddleTwo);
    CHECK_EQ(FireStreak(apart), std::string("2"));
}

DOJO_TEST(TjsRunCountsTheShasBoundsFigmentsAndDoubt)
{
    Run run = Opened();
    Engage(run, Boss::Sha, 1000);
    Who const sha = Npc(900, Id::Sha);
    run.Prepared(Id::Sha, Id::Bounds, 10000, 5);  // five living
    for (uint64_t i = 0; i < 5; ++i)
        run.Created(Npc(1100 + i, Id::Figment), 10000);
    run.AuraApplied(sha, Id::Bounds, 1, 10060);
    run.AuraRemoved(sha, Id::Bounds, AuraEnd::Scripted, 25000);  // ended by its figments
    run.Prepared(Id::Sha, Id::Bounds, 40000, 4);                  // four living, five made: wrong
    for (uint64_t i = 0; i < 5; ++i)
        run.Created(Npc(1200 + i, Id::Figment), 40000);
    run.AuraApplied(sha, Id::Bounds, 1, 40060);
    run.AuraRemoved(sha, Id::Bounds, AuraEnd::Expired, 70000);
    run.Prepared(Id::Sha, Id::Bounds, 80000, 3);  // three living, three made
    for (uint64_t i = 0; i < 3; ++i)
        run.Created(Npc(1300 + i, Id::Figment), 80000);
    run.AuraApplied(sha, Id::Bounds, 1, 80060);
    Sample doubt;
    doubt.figmentDoubt = true;
    Hold(run, Boss::Sha, 81000, doubt);
    Hold(run, Boss::Sha, 82000, doubt);
    run.Heal(Id::Sha, Id::Figment, Id::ReleaseDoubt);  // the healer passed first: either argument (section 2)
    run.Heal(Id::Figment, Id::Sha, Id::ReleaseDoubt);
    run.Heal(Id::Sha, Id::Figment, 12345);
    run.AuraRemoved(Player(P1), Id::Touch, AuraEnd::Dispelled, 83000);
    run.AuraRemoved(Player(P2), Id::Touch, AuraEnd::Expired, 83000);
    run.AuraRemoved(sha, Id::Bounds, AuraEnd::Death, 90000);  // his death: neither end
    run.Died(sha, Plain(), 90000);
    Kill(run, Boss::Sha, 91000, doubt);  // the done second's sample is not the pull's
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("bounds_casts"), std::string("3"));
    CHECK_EQ(mech.at("bounds_by_figments"), std::string("1"));
    CHECK_EQ(mech.at("bounds_expired"), std::string("1"));
    CHECK_EQ(mech.at("figments_expected"), std::string("12"));
    CHECK_EQ(mech.at("figments_made"), std::string("13"));
    CHECK_EQ(mech.at("figments_wrong"), std::string("1"));
    CHECK_EQ(mech.at("gathering_doubt_seen"), std::string("2"));
    CHECK_EQ(mech.at("release_heals"), std::string("2"));
    CHECK_EQ(mech.at("touch_dispels"), std::string("1"));
}

// Bounds of Reality is channeled: its aura goes up an update after the cast, whose own call made the figments. Whoever
// lives is counted at the cast, however long the aura takes and whoever dies until then.
DOJO_TEST(TjsRunCountsFigmentsByTheCastThatMadeThem)
{
    Run run = Opened();
    Engage(run, Boss::Sha, 1000);
    Who const sha = Npc(900, Id::Sha);
    run.Prepared(Id::Sha, Id::Bounds, 10000, 5);
    for (uint64_t i = 0; i < 5; ++i)
        run.Created(Npc(1100 + i, Id::Figment), 10000);
    run.AuraApplied(sha, Id::Bounds, 1, 13000);  // one died in between: five figments are right
    run.AuraRemoved(sha, Id::Bounds, AuraEnd::Scripted, 25000);
    run.Prepared(Id::Sha, Id::Bounds, 70000, 5);  // five living, one figment short
    for (uint64_t i = 0; i < 4; ++i)
        run.Created(Npc(1200 + i, Id::Figment), 70000);
    run.AuraApplied(sha, Id::Bounds, 1, 70060);
    run.AuraRemoved(sha, Id::Bounds, AuraEnd::Scripted, 85000);
    run.Died(sha, Plain(), 90000);
    Kill(run, Boss::Sha, 91000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("bounds_casts"), std::string("2"));
    CHECK_EQ(mech.at("figments_expected"), std::string("10"));
    CHECK_EQ(mech.at("figments_made"), std::string("9"));
    CHECK_EQ(mech.at("figments_wrong"), std::string("1"));
}

// Prepared is not cast. If he dies before the aura, that is no Bounds, and its figments are neither expected nor made.
// If he fights on without it, a Bounds was lost: its figments count as made, so that C4 fails (#818 review N1).
DOJO_TEST(TjsRunCountsNoBoundsWithoutTheirAura)
{
    Run run = Opened();
    Engage(run, Boss::Sha, 1000);
    Who const sha = Npc(900, Id::Sha);
    run.Prepared(Id::Sha, Id::Bounds, 10000, 5);  // cut before its aura, and he fights on
    for (uint64_t i = 0; i < 5; ++i)
        run.Created(Npc(1100 + i, Id::Figment), 10000);
    run.Prepared(Id::Sha, Id::Bounds, 70000, 5);  // the next one goes up
    for (uint64_t i = 0; i < 5; ++i)
        run.Created(Npc(1200 + i, Id::Figment), 70000);
    run.AuraApplied(sha, Id::Bounds, 1, 70060);
    run.AuraRemoved(sha, Id::Bounds, AuraEnd::Scripted, 85000);
    run.Prepared(Id::Sha, Id::Bounds, 90000, 5);  // he dies before this one does
    for (uint64_t i = 0; i < 5; ++i)
        run.Created(Npc(1300 + i, Id::Figment), 90000);
    run.Died(sha, Plain(), 90030);
    Kill(run, Boss::Sha, 91000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("bounds_casts"), std::string("1"));
    CHECK_EQ(mech.at("figments_expected"), std::string("5"));
    CHECK_EQ(mech.at("figments_made"), std::string("10"));
    CHECK_EQ(mech.at("figments_wrong"), std::string("0"));

    Run last = Opened();  // the last one is cut, with 50 s of fight after it
    Engage(last, Boss::Sha, 1000);
    last.Prepared(Id::Sha, Id::Bounds, 10000, 1);
    last.Created(Npc(1100, Id::Figment), 10000);
    last.Died(sha, Plain(), 60000);
    Kill(last, Boss::Sha, 60030);
    std::map<std::string, std::string> const lost = MechOf(last);
    CHECK_EQ(lost.at("figments_expected"), std::string("0"));
    CHECK_EQ(lost.at("figments_made"), std::string("1"));

    Run stray = Opened();
    Engage(stray, Boss::Sha, 1000);
    stray.Created(Npc(1100, Id::Figment), 5000);  // before any Bounds
    stray.Prepared(Id::Sha, Id::Bounds, 10000, 1);
    stray.Created(Npc(1101, Id::Figment), 10000);
    stray.AuraApplied(sha, Id::Bounds, 1, 10060);
    stray.Prepared(Id::Lorewalker, Id::Bounds, 12000, 5);  // not his cast
    stray.Prepared(Id::Sha, Id::Touch, 12500, 5);          // not this spell
    stray.Created(Npc(1102, Id::Figment), 13000);          // so this is one too many of his Bounds
    stray.Died(sha, Plain(), 20000);
    Kill(stray, Boss::Sha, 21000);
    std::map<std::string, std::string> const counted = MechOf(stray);
    CHECK_EQ(counted.at("figments_expected"), std::string("1"));
    CHECK_EQ(counted.at("figments_made"), std::string("3"));
    CHECK_EQ(counted.at("figments_wrong"), std::string("1"));
}

DOJO_TEST(TjsRunCountsTouchAndNothingnessOverEveryShaPull)
{
    Run run = Opened();
    Engage(run, Boss::Sha, 1000);
    run.AuraApplied(Player(P1), Id::Touch, 1, 2000);  // one holder
    run.Cast(0, Id::Nothingness, 3000);                   // a pulse, whatever its caster (Q10)
    run.SpellHit(Player(P2), Id::Nothingness, Landed(400, 0, FloorBand::Dry, Player(P1)), 3000);
    run.SpellHit(Player(P3), Id::Nothingness, Landed(400, 0, FloorBand::Dry, Player(P1)), 3000);
    run.SpellHit(Player(P4), Id::Nothingness, Landed(0, 0, FloorBand::Dry, Player(P1)), 3000);  // nothing landed
    run.AuraApplied(Player(P2), Id::Touch, 1, 4000);  // two holders at once
    run.AuraRemoved(Player(P1), Id::Touch, AuraEnd::Death, 5000);
    run.AuraRemoved(Player(P2), Id::Touch, AuraEnd::Dispelled, 6000);  // a dispel in a lost pull
    Wipe(run, Boss::Sha, 7000);
    run.AuraApplied(Player(P3), Id::Touch, 1, 8000);  // no Sha pull: not counted
    run.Cast(Id::Sha, Id::Nothingness, 8000);
    Engage(run, Boss::Sha, 10000);
    run.AuraApplied(Player(P3), Id::Touch, 1, 11000);  // its holder again: still one
    run.Cast(Id::Sha, Id::Nothingness, 12000);
    Kill(run, Boss::Sha, 20000);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("touch_applications"), std::string("3"));
    CHECK_EQ(mech.at("touch_holders_max"), std::string("2"));
    CHECK_EQ(mech.at("nothingness_pulses"), std::string("2"));
    CHECK_EQ(mech.at("nothingness_hits"), std::string("2"));
    CHECK_EQ(mech.at("touch_dispels"), std::string("0"));  // the kill pull's
}

DOJO_TEST(TjsRunCountsTheDoorsSamplesAgainstTheirBosses)
{
    CHECK(DoorOf(Id::DoorMari) == Door::Mari);
    CHECK(DoorOf(Id::DoorTwin) == Door::Twin);
    CHECK(DoorOf(Id::DoorScrollkeepersExit) == Door::ScrollkeepersExit);
    CHECK(DoorOf(Id::DoorFountainExit) == Door::FountainExit);
    CHECK(DoorOf(Id::DoorSha) == Door::Sha);
    CHECK(!DoorOf(1));

    Run run = Opened();
    Sample sample;
    sample.doors[std::size_t(Door::Mari)] = true;
    run.Tick(Calm(), sample, 1000);  // open while she is not fighting: right
    Engage(run, Boss::Mari, 2000, sample);  // open while she fights: wrong
    sample.doors[std::size_t(Door::Mari)] = false;
    Hold(run, Boss::Mari, 3000, sample);  // shut while she fights: right
    sample.doors[std::size_t(Door::Mari)] = std::nullopt;
    Hold(run, Boss::Mari, 4000, sample);  // not loaded: no reading
    sample.doors[std::size_t(Door::Mari)] = false;
    Wipe(run, Boss::Mari, 5000, sample);  // shut after her pull: wrong
    sample.doors[std::size_t(Door::Sha)] = true;
    Engage(run, Boss::Sha, 6000, sample);  // the Sha's door open in his fight: wrong
    Hold(run, Boss::Sha, 7000, sample);
    sample.doors[std::size_t(Door::Sha)] = false;
    Hold(run, Boss::Sha, 8000, sample);
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("door_mari_wrong"), std::string("5"));  // open at 2000, then shut in each sample from 5000 on
    CHECK_EQ(mech.at("door_sha_wrong"), std::string("2"));
    // Each door's samples in its own boss's fight, right or wrong: Mari's at 2000 and 3000, the Sha's three.
    CHECK_EQ(FieldOf(mech, "door_mari_samples"), std::string("2"));
    CHECK_EQ(FieldOf(mech, "door_sha_samples"), std::string("3"));

    Run blind = Opened();  // both fought, neither door ever loaded: 0 samples, never na
    Engage(blind, Boss::Mari, 1000);
    Wipe(blind, Boss::Mari, 5000);
    Engage(blind, Boss::Sha, 6000);
    std::map<std::string, std::string> const none = MechOf(blind);
    CHECK_EQ(FieldOf(none, "door_mari_samples"), std::string("0"));
    CHECK_EQ(FieldOf(none, "door_sha_samples"), std::string("0"));
    CHECK_EQ(none.at("door_mari_wrong"), std::string("0"));
}

DOJO_TEST(TjsRunTimesTheTwinDoorAndExitsFromTheSecondDone)
{
    States const mariDone = Only(Boss::Mari, Enc::Done);
    States const bothDone = With(mariDone, Boss::Lorewalker, Enc::Done);

    Run run = Opened();
    Engage(run, Boss::Mari, 1000);
    Kill(run, Boss::Mari, 60000);
    run.Tick(With(mariDone, Boss::Lorewalker, Enc::InProgress), {}, 61000);
    run.Tick(With(mariDone, Boss::Lorewalker, Enc::InProgress), {}, 99000);
    run.DoorChanged(Id::DoorTwin, true, bothDone, 99400);  // the doors move as his done is set
    run.DoorChanged(Id::DoorScrollkeepersExit, true, bothDone, 99400);
    run.DoorChanged(Id::DoorFountainExit, false, bothDone, 99500);  // a door shutting is no opening
    run.DoorChanged(Id::DoorFountainExit, true, bothDone, 99600);
    run.Tick(bothDone, {}, 100000);  // his done seen at 100000: from the read before, 99000 (errs long)
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("twin_opened"), std::string("1"));
    CHECK_EQ(mech.at("twin_after_ms"), std::string("400"));
    CHECK_EQ(mech.at("exits_opened"), std::string("1"));
    CHECK_EQ(mech.at("exits_after_ms"), std::string("600"));
    CHECK_EQ(mech.at("doors_early"), std::string("0"));
    CHECK_EQ(mech.at("done_mask"), std::string("3"));

    Run early = Opened();  // opened before Lorewalker's done: early, and no opening after it
    Engage(early, Boss::Mari, 1000);
    Kill(early, Boss::Mari, 60000);
    early.DoorChanged(Id::DoorFountainExit, true, mariDone, 70000);
    early.Tick(With(mariDone, Boss::Lorewalker, Enc::InProgress), {}, 71000);
    early.Tick(bothDone, {}, 90000);  // done from 71000
    std::map<std::string, std::string> const e = MechOf(early, 100000);
    CHECK_EQ(e.at("doors_early"), std::string("1"));
    CHECK_EQ(e.at("exits_opened"), std::string("0"));
    CHECK_EQ(e.at("exits_after_ms"), std::string("29000"));  // read long to the close
    CHECK_EQ(e.at("twin_opened"), std::string("0"));
    CHECK_EQ(e.at("twin_after_ms"), std::string("29000"));

    Run neither = Opened();  // with neither done, an opening is early too; nothing to time from
    neither.DoorChanged(Id::DoorTwin, true, Calm(), 5000);
    std::map<std::string, std::string> const n = MechOf(neither, 100000);
    CHECK_EQ(n.at("doors_early"), std::string("1"));
    CHECK_EQ(n.at("twin_after_ms"), std::string("0"));
}

DOJO_TEST(TjsRunTimesLiuFromTheSeventeenthCourtyardKill)
{
    Run run(Instance, 5000);  // opened at 5000
    run.Tick(Calm(), {}, 5000);
    for (uint64_t i = 0; i < 16; ++i)
        run.Died(Npc(2000 + i, i % 2 ? Id::MinionOfDoubt : Id::LesserSha), Plain(), 10000 + i * 1000);
    run.Died(Npc(2100, Id::Sun), Plain(), 50000);           // not a courtyard kill
    run.Created(Npc(3000, Id::Liu), 95000);                 // summoned inside the 17th death, before its hook
    run.Died(Npc(2016, Id::LesserSha), Plain(), 95000);
    run.Died(Npc(2017, Id::MinionOfDoubt), Plain(), 96000);  // past the 17th: nothing moves
    std::map<std::string, std::string> const mech = MechOf(run);
    CHECK_EQ(mech.at("kill17_ms"), std::string("90000"));
    CHECK_EQ(mech.at("liu_summoned"), std::string("1"));
    CHECK_EQ(mech.at("liu_after_ms"), std::string("0"));

    Run late = Opened();  // no Liu: read long to the close
    for (uint64_t i = 0; i < 17; ++i)
        late.Died(Npc(2000 + i, Id::LesserSha), Plain(), 10000 + i * 1000);  // the 17th at 26000
    std::map<std::string, std::string> const l = MechOf(late, 50000);
    CHECK_EQ(l.at("kill17_ms"), std::string("26000"));
    CHECK_EQ(l.at("liu_summoned"), std::string("0"));
    CHECK_EQ(l.at("liu_after_ms"), std::string("24000"));

    Run shy = Opened();  // sixteen: no 17th kill, no reading
    for (uint64_t i = 0; i < 16; ++i)
        shy.Died(Npc(2000 + i, Id::MinionOfDoubt), Plain(), 10000 + i * 1000);
    std::map<std::string, std::string> const s = MechOf(shy, 50000);
    CHECK_EQ(s.at("kill17_ms"), std::string("0"));
    CHECK_EQ(s.at("liu_after_ms"), std::string("0"));
}

DOJO_TEST(TjsRunWritesEachMembersXpAtClose)
{
    Run run = Opened();
    run.Entered(P1, 86, Needed86);
    run.Entered(P2, 86, Needed86);
    run.Entered(P1, 87, 999);       // its first entry stands
    run.Entered(P3, 85, 1500000);   // not at 86: still written, for the judge to name (Q12)
    Sample told;
    told.told = Variant::Suns;
    run.Tick(Calm(), told, 1000);
    run.KillRate(P1, 0.28);
    run.XpGained(P1, 1000);
    run.KillRate(P2, 0.325);  // four members' share: 1000 x 0.28 / 0.325 = 861.5
    run.XpGained(P2, 1000);
    run.XpGained(P2, 500);    // no rate before it: gained, but nothing to scale
    Death paying;
    paying.paying = true;
    run.Down(P3);
    run.Died(Npc(4000, 59555), paying, 2000);   // a library elite that paid, P3 dead at it
    run.Died(Npc(4001, 59544), Plain(), 3000);  // an elite that paid nothing
    run.Up(P3);
    run.Died(Npc(4002, Id::LesserSha), paying, 4000);
    run.KillRate(P1, 0.28);
    run.XpGained(P1, 2000);
    std::vector<std::string> const lines = run.Close(10000);
    std::vector<std::string> const xp = Lines(lines, "dojo_tjs_xp");
    CHECK_EQ(xp.size(), std::size_t(3));
    CHECK(xp.size() == 3 && xp[0] == "dojo_tjs_xp member=1 level=86 gained=3000 needed=1791300 lib_elites_killed=2 "
                                     "variant=suns gained5=3000 dead_kills=0 paying_kills=2");
    CHECK(xp.size() == 3 && xp[1] == "dojo_tjs_xp member=2 level=86 gained=1500 needed=1791300 lib_elites_killed=2 "
                                     "variant=suns gained5=862 dead_kills=0 paying_kills=2");
    CHECK(xp.size() == 3 && xp[2] == "dojo_tjs_xp member=3 level=85 gained=0 needed=1500000 lib_elites_killed=2 "
                                     "variant=suns gained5=0 dead_kills=1 paying_kills=2");
    CHECK(!lines.empty() && Fields(lines.back())["variant"] == "suns");  // the xp lines come before the mech line

    Run untold = Opened();  // no told variant: no xp lines (the judge reads none as no clear)
    untold.Entered(P1, 86, Needed86);
    untold.XpGained(P1, 1000);
    std::vector<std::string> const quiet = untold.Close(10000);
    CHECK(Lines(quiet, "dojo_tjs_xp").empty());
    CHECK_EQ(Lines(quiet, "dojo_tjs_mech").size(), std::size_t(1));
}

DOJO_TEST(TjsRunCountsEachPayingKillForEveryMemberDownAtIt)
{
    // dead_kills: each paying kill a member was down for, in the instance or not (dead there, a ghost on a corpse run
    // or back as one); a member living away from it is not excused (I1).
    Run run = Opened();
    run.Entered(P1, 86, Needed86);
    run.Entered(P2, 86, Needed86);
    run.Entered(P3, 86, Needed86);         // living throughout, away from the kills: judged
    run.Entered(P4, 86, Needed86, false);  // a ghost at its first entry
    run.Entered(P5, 86, Needed86);
    Sample told;
    told.told = Variant::Suns;
    run.Tick(Calm(), told, 1000);
    Death paying;
    paying.paying = true;
    run.Died(Player(P1), PartyLeft(4), 1500);  // dead in the instance
    run.Down(P2);                              // dead outside it
    run.Died(Npc(4000, 59555), paying, 2000);  // P1, P2 and P4 down
    run.Up(P1);
    run.Entered(P2, 86, Needed86, false);      // back as a ghost: still down
    run.Died(Npc(4001, 59555), paying, 3000);  // P2 and P4
    run.Up(P4);
    run.Died(Npc(4002, 59555), paying, 4000);  // P2
    run.Entered(P2, 86, Needed86, true);       // back alive
    run.Down(99);                              // not a member: nothing
    run.Died(Npc(4003, 59555), paying, 5000);  // none
    run.Down(P5);
    run.Died(Npc(4004, 59544), Plain(), 6000);  // a kill that paid nothing counts for no one
    std::vector<std::string> const xp = Lines(run.Close(10000), "dojo_tjs_xp");
    CHECK_EQ(xp.size(), std::size_t(5));
    if (xp.size() != 5)
        return;
    char const* const want[] = { "1", "3", "0", "2", "0" };
    for (std::size_t i = 0; i < 5; ++i)
    {
        std::map<std::string, std::string> const f = Fields(xp[i]);
        CHECK_EQ(f.at("member"), std::to_string(i + 1));
        CHECK_EQ(f.at("dead_kills"), std::string(want[i]));
        CHECK_EQ(f.at("paying_kills"), std::string("4"));
    }
}

DOJO_TEST(TjsRunSetupTakesOneForcePerInstanceAndZeroesXpOnce)
{
    RunSetup setup;
    CHECK(!setup.Pending());
    CHECK(setup.Force(Variant::None) == "bad_force");
    CHECK(setup.Force(Variant::Suns).empty());
    CHECK(setup.Pending() == Variant::Suns);
    CHECK(setup.Force(Variant::Trial) == "force_pending");  // the plan before never took its force
    CHECK(setup.Pending() == Variant::Suns);
    CHECK(setup.Consume(7, false) == Variant::Suns);
    CHECK(!setup.Pending());
    CHECK(setup.Consume(7, false) == Variant::Suns);  // the same after
    CHECK(setup.Consume(8, false) == Variant::None);  // none waited
    CHECK(setup.ForcedOf(7) == Variant::Suns);
    CHECK(setup.ForcedOf(8) == Variant::None);
    CHECK(!setup.ForcedOf(9));
    CHECK(setup.Force(Variant::Trial).empty());
    setup.Clear();
    CHECK(!setup.Pending());
    CHECK(setup.Consume(9, false) == Variant::None);
    CHECK(setup.Force(Variant::Trial).empty());
    CHECK(setup.Consume(10, true) == Variant::None);  // a stimulus's instance leaves it for the sets instance (M4)
    CHECK(setup.Pending() == Variant::Trial);
    CHECK(setup.ForcedOf(10) == Variant::None);
    CHECK(setup.Consume(10, false) == Variant::None);  // its own, once
    CHECK(setup.Pending() == Variant::Trial);
    CHECK(setup.Consume(11, false) == Variant::Trial);
    CHECK(!setup.Pending());

    CHECK(setup.ZeroXp(7, P1));
    CHECK(!setup.ZeroXp(7, P1));  // a corpse run's return
    CHECK(setup.ZeroXp(7, P2));
    CHECK(setup.ZeroXp(8, P1));  // a new instance
}
