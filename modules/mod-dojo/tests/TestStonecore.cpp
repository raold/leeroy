// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Stonecore's dojo lines, the observer's and the stimuli's: the shared fixture tests/fixtures/sc_lines.jsonl,
// which dojo/tests/test_stonecore_lines_golden.py reads back through the judge (realm/stonecore.py).

#include "DojoStonecore.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <fstream>
#include <limits>
#include <set>
#include <sstream>
#include <string>
#include <vector>

using namespace Dojo::Stonecore;

namespace
{
std::vector<nlohmann::json> LoadScCases()
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/sc_lines.jsonl", std::ios::binary);
    std::vector<nlohmann::json> cases;
    std::string line;
    while (std::getline(in, line))
        if (!line.empty())
            cases.push_back(nlohmann::json::parse(line));
    return cases;
}

Boss ScBossOf(nlohmann::json const& value)
{
    std::optional<Boss> boss = BossFromName(value.get<std::string>());
    CHECK(boss.has_value());
    return boss.value_or(Boss::Corborus);
}

Role ScRoleOf(nlohmann::json const& value)
{
    std::string const name = value.get<std::string>();
    return name == "tank" ? Role::Tank : name == "healer" ? Role::Healer : Role::Dps;
}

Hazard ScHazardOf(nlohmann::json const& value)
{
    std::string const name = value.get<std::string>();
    for (Hazard hazard : { Hazard::Charge, Hazard::Fissure, Hazard::Shade, Hazard::Well, Hazard::Shard, Hazard::Slam })
        if (name == HazardName(hazard))
            return hazard;
    CHECK(false);
    return Hazard::Charge;
}

Intro ScIntroOf(nlohmann::json const& value) { return value == "slabhide" ? Intro::Slabhide : Intro::Corborus; }

IntroStep ScStepOf(nlohmann::json const& value)
{
    return value == "moved" ? IntroStep::Moved : value == "attackable" ? IntroStep::Attackable : IntroStep::Sent;
}

uint32_t U(nlohmann::json const& f, char const* name) { return f.at(name).get<uint32_t>(); }

std::string ScFormat(nlohmann::json const& c)
{
    std::string const kind = c.at("kind").get<std::string>();
    nlohmann::json const& f = c.at("fields");
    if (kind == "open")
        return FormatOpen(U(f, "instance"));
    if (kind == "fight")
        return FormatFight({ ScBossOf(f.at("boss")), U(f, "pull"), f.at("result") == "kill", f.at("ms").get<uint64_t>(),
                             f.at("tank_loss_pct_s").get<double>() });
    if (kind == "intro")
        return FormatIntro(ScIntroOf(f.at("intro")), ScStepOf(f.at("step")), U(f, "ms"), U(f, "progress"));
    if (kind == "gone")
        return FormatGone(U(f, "entry"), U(f, "guid"), f.at("ms").get<int64_t>());
    if (kind == "door")
        return FormatDoor(U(f, "entry"), U(f, "guid"), U(f, "pull"), f.at("state") == "closed",
                          f.at("ms").is_null() ? 0 : f.at("ms").get<uint64_t>());
    if (kind == "hit")
        return FormatHit({ U(f, "spell"), U(f, "victim"), ScRoleOf(f.at("role")), U(f, "src"), U(f, "ms"),
                           f.at("pct").get<double>(), f.at("dist").get<double>() });
    if (kind == "loot")
        return FormatLoot(ScBossOf(f.at("boss")), f.at("items").get<std::vector<uint32_t>>(), U(f, "credit"));
    if (kind == "gold")
        return FormatGold(U(f, "entry"), f.at("summon") == 1, U(f, "copper"),
                          f.at("items").get<std::vector<uint32_t>>());
    if (kind == "xp")
        return FormatXp({ U(f, "member"), U(f, "level"), U(f, "gained"), U(f, "gained5"), U(f, "dead_kills"),
                          U(f, "paying_kills") });
    if (kind == "reentry")
        return FormatReentry({ ScBossOf(f.at("boss")), U(f, "victim"), ScRoleOf(f.at("role")),
                               ScHazardOf(f.at("hazard")), U(f, "out_ms"), f.at("move").get<std::string>() });
    if (kind == "m1")
        return FormatM1(U(f, "entry"), U(f, "ms"));
    if (kind == "mech")
    {
        Mech mech;
        for (std::size_t i = 0; i < MechNames.size(); ++i)
        {
            MechId const id = static_cast<MechId>(i);
            nlohmann::json const& value = f.at(MechNames[i]);
            if (value.is_null())  // a field nothing wrote: na
                continue;
            if (IsRate(id))
                mech.SetRate(id, value.get<double>());
            else
                mech.Set(id, value.get<uint32_t>());
        }
        return FormatMech(U(f, "instance"), mech);
    }
    if (kind == "wipe")
    {
        WipeStim w;
        w.boss = ScBossOf(f.at("boss"));
        w.backMs = U(f, "back_ms");
        w.backDist = f.at("back_dist").get<float>();
        w.killed = f.at("killed") == 1;
        w.summonAliveBeforeMax = U(f, "summon_alive_before_max");
        w.aliveMax = U(f, "alive_max");
        if (!f.at("walls_open_ms").is_null())
            w.wallsOpenMs = U(f, "walls_open_ms");
        if (!f.at("walls_closed_at_wipe").is_null())
            w.wallsClosedAtWipe = f.at("walls_closed_at_wipe") == 1;
        return FormatWipeStim(w);
    }
    if (kind == "quickkill")
        return FormatQuickKillStim(ScBossOf(f.at("boss")), U(f, "kill_ms"),
                                   f.at("auras_left").get<std::vector<uint32_t>>(),
                                   f.at("casters").get<std::vector<uint32_t>>());
    if (kind == "restart")
    {
        RestartStim r;
        r.point = ScIntroOf(f.at("point"));
        r.bossDist = f.at("boss_dist").get<float>();
        r.attackable = f.at("attackable") == 1;
        r.doorOpen = f.at("door_open") == 1;
        if (!f.at("planned_path_yd").is_null())
            r.plannedPathYd = f.at("planned_path_yd").get<float>();
        if (!f.at("near_millhouse").is_null())
            r.nearMillhouse = f.at("near_millhouse") == 1;
        return FormatRestartStim(r);
    }
    if (kind == "softlock")
        return FormatSoftlockStim(f.at("in_box") == 1, f.at("slab_moved_before") == 1, U(f, "progress_max"),
                                  f.at("cleared") == 1, f.at("order_ok") == 1);
    if (kind == "azil-wipe")
    {
        AzilWipeStim w;
        w.intoP2Ms = U(f, "into_p2_ms");
        w.followersAtWipe = U(f, "followers_at_wipe");
        w.followersGoneMs = U(f, "followers_gone_ms");
        w.backMs = U(f, "back_ms");
        w.backDist = f.at("back_dist").get<float>();
        w.attackable = f.at("attackable") == 1;
        w.killed = f.at("killed") == 1;
        w.fixtureMaxHp = U(f, "fixture_max_hp");
        w.fixtureMinHp = U(f, "fixture_min_hp");
        w.fixtureDied = f.at("fixture_died") == 1;
        if (!f.at("evades").is_null())
            w.evades = U(f, "evades");
        return FormatAzilWipeStim(w);
    }
    if (kind == "azil-evade")
    {
        AzilEvadeStim e;
        if (!f.at("evades").is_null())
            e.evades = U(f, "evades");
        e.fixtureAlive = f.at("fixture_alive") == 1;
        e.backMs = U(f, "back_ms");
        e.backDist = f.at("back_dist").get<float>();
        e.attackable = f.at("attackable") == 1;
        e.backFull = f.at("back_full") == 1;
        return FormatAzilEvadeStim(e);
    }
    if (kind == "teleport")
        return FormatTeleportStim(U(f, "members"), U(f, "in_room"), U(f, "last_ms"), f.at("path_yd").get<float>(),
                                  f.at("straight_yd").get<float>());
    if (kind == "step")
        return FormatStep(f.at("name").get<std::string>(), f.at("step").get<std::string>(), f.at("result") == "ok",
                          f.at("forced") == 1);
    return "";
}
}  // namespace

DOJO_TEST(StonecoreLinesMatchTheGoldenFixture)
{
    std::vector<nlohmann::json> const cases = LoadScCases();
    CHECK(cases.size() >= 38u);
    for (nlohmann::json const& c : cases)
        CHECK_EQ(ScFormat(c), c.at("line").get<std::string>());
}

DOJO_TEST(StonecoreNamesEachBossIntroAndHazard)
{
    CHECK_EQ(std::string(BossName(Boss::Corborus)), std::string("corborus"));
    CHECK_EQ(std::string(BossName(Boss::Slabhide)), std::string("slabhide"));
    CHECK_EQ(std::string(BossName(Boss::Ozruk)), std::string("ozruk"));
    CHECK_EQ(std::string(BossName(Boss::Azil)), std::string("azil"));
    CHECK(BossFromName("azil") == Boss::Azil);
    CHECK(!BossFromName("millhouse").has_value());
    // The instance's encounter numbers: Corborus 0 to Azil 3 (mod-leeroy's Stonecore.h, DATA_*).
    static_assert(static_cast<int>(Boss::Corborus) == 0 && static_cast<int>(Boss::Azil) == 3, "DATA_CORBORUS 0 to 3");
    CHECK_EQ(std::string(IntroName(Intro::Slabhide)), std::string("slabhide"));
    CHECK_EQ(std::string(IntroStepName(IntroStep::Attackable)), std::string("attackable"));
    CHECK_EQ(std::string(RoleName(Role::Healer)), std::string("healer"));
    std::set<std::string> hazards;
    for (Hazard hazard : { Hazard::Charge, Hazard::Fissure, Hazard::Shade, Hazard::Well, Hazard::Shard, Hazard::Slam })
        hazards.insert(HazardName(hazard));
    CHECK(hazards == std::set<std::string>({ "charge", "fissure", "shade", "well", "shard", "slam" }));
}

DOJO_TEST(StonecoreMechNamesTheJudgesFieldsInOrder)
{
    static_assert(MechNames.size() == std::size_t(MechId::Count), "a name for every mech field");
    // Which they are, and in which order, is the golden mech line's to say: the judge's own test holds that line to its
    // fields, so a field added on one side alone is named here.
    std::string names, golden;
    for (char const* name : MechNames)
        names += std::string(name) + " ";
    for (nlohmann::json const& c : LoadScCases())
        if (golden.empty() && c.at("kind") == "mech")
        {
            std::istringstream words(c.at("line").get<std::string>());
            std::string word;
            words >> word >> word;  // past the tag and the instance
            while (words >> word)
                golden += word.substr(0, word.find('=')) + " ";
        }
    CHECK_EQ(names, golden);
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::DoneMask)]), std::string("done_mask"));
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::DeadbandS)]), std::string("deadband_s"));
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::ReentriesAzil)]), std::string("reentries_azil"));
    std::size_t rates = 0;
    for (std::size_t i = 0; i < MechNames.size(); ++i)
        rates += IsRate(static_cast<MechId>(i)) ? 1 : 0;
    CHECK_EQ(rates, std::size_t(1));  // deadband_s
    // KillOf names each kill field's boss (stonecore.KILL_FIELDS), and no run field's.
    CHECK(!KillOf(MechId::AzilPreEngageHits).has_value());
    CHECK(KillOf(MechId::CorbSubmerges) == Boss::Corborus);
    CHECK(KillOf(MechId::ReentriesCorborus) == Boss::Corborus);
    CHECK(KillOf(MechId::SlabAir) == Boss::Slabhide);
    CHECK(KillOf(MechId::ReentriesSlabhide) == Boss::Slabhide);
    CHECK(KillOf(MechId::OzrShatters) == Boss::Ozruk);
    CHECK(KillOf(MechId::DeadbandS) == Boss::Ozruk);
    CHECK(KillOf(MechId::AzilGrips) == Boss::Azil);
    CHECK(KillOf(MechId::ReentriesAzil) == Boss::Azil);
    CHECK(KillOf(MechId::AzilFollowersMax) == Boss::Azil);
    CHECK(KillOf(MechId::AzilWellsMax) == Boss::Azil);
    std::array<std::size_t, BossCount> kills{};
    for (std::size_t i = 0; i < MechNames.size(); ++i)
        if (std::optional<Boss> boss = KillOf(static_cast<MechId>(i)))
            ++kills[std::size_t(*boss)];
    CHECK(kills == (std::array<std::size_t, BossCount>{ 6, 10, 6, 12 }));
    // C5's floors are kill fields; Azil's evades are the run's (her pull has ended when the evade is seen).
    auto const bossOf = [](std::string const& name) -> std::string {
        for (std::size_t i = 0; i < MechNames.size(); ++i)
            if (name == MechNames[i])
            {
                std::optional<Boss> const boss = KillOf(static_cast<MechId>(i));
                return boss ? BossName(*boss) : "run";
            }
        return "<none>";
    };
    CHECK_EQ(bossOf("corb_borers"), std::string("corborus"));
    CHECK_EQ(bossOf("slab_stalactites"), std::string("slabhide"));
    CHECK_EQ(bossOf("azil_evades"), std::string("run"));
}

DOJO_TEST(StonecoreMechWritesNaForAFieldNothingWrote)
{
    // R9 and P3: every kill field and four run fields print na until something writes them; the other run fields keep
    // their 0. A refused write marks nothing.
    std::set<std::string> const runNa = { "intro_order_ok", "millhouse_gone_10s", "fol_deaths", "fol_wipe" };
    Mech fresh;
    std::string const line = FormatMech(7, fresh) + " ";
    CHECK_EQ(line.rfind("dojo_sc_mech instance=7 done_mask=0 intro_order_ok=na ", 0), std::size_t(0));
    for (std::size_t i = 0; i < MechNames.size(); ++i)
    {
        MechId const id = static_cast<MechId>(i);
        std::string const name = MechNames[i];
        bool const na = KillOf(id).has_value() || runNa.count(name) > 0;
        CHECK(NaUntilWritten(id) == na);
        CHECK(line.find(" " + name + "=" + (na ? "na" : "0") + " ") != std::string::npos);
    }
    Mech written;
    CHECK(written.Set(MechId::FolDeaths, 0));
    CHECK(written.Flag(MechId::IntroOrderOk, false));
    CHECK(written.SetRate(MechId::DeadbandS, 0.0));
    CHECK(written.Add(MechId::AzilEvades, 0));
    CHECK(written.Raise(MechId::AzilWellStreakSMax, 0));
    CHECK(!written.Set(MechId::DeadbandS, 5));  // a rate's count slot: refused, still na until SetRate
    std::string const after = FormatMech(7, written) + " ";
    for (char const* want : { " fol_deaths=0 ", " intro_order_ok=0 ", " deadband_s=0.00 ", " azil_evades=0 ",
                              " azil_well_streak_s_max=0 ", " fol_wipe=na ", " corb_submerges=na " })
        CHECK(after.find(want) != std::string::npos);
    Mech refused;
    CHECK(!refused.SetRate(MechId::CorbSubmerges, 1.0));
    CHECK(!refused.Add(MechId::DeadbandS));
    CHECK(!refused.Raise(MechId::DeadbandS, 2));
    CHECK(!refused.Flag(MechId::DeadbandS, true));
    CHECK(refused.written.none());
    Mech bad;
    CHECK(bad.SetRate(MechId::DeadbandS, -1.0));
    CHECK((FormatMech(7, bad) + " ").find(" deadband_s=invalid ") != std::string::npos);
    CHECK(bad.SetRate(MechId::DeadbandS, std::numeric_limits<double>::infinity()));
    CHECK((FormatMech(7, bad) + " ").find(" deadband_s=invalid ") != std::string::npos);
}

DOJO_TEST(StonecoreStepSaysWhetherAPullOfItWasForced)
{
    CHECK_EQ(FormatStep("quickkill", "quickkill-ozruk", true, true),
             std::string("dojo_sc_step name=quickkill step=quickkill-ozruk result=ok forced=1"));
    CHECK_EQ(FormatStep("wipe", "wipe-corborus", false, false),
             std::string("dojo_sc_step name=wipe step=wipe-corborus result=timeout forced=0"));
}

DOJO_TEST(StonecoreStimulusNaFieldsAreReadAtOneSideOnly)
{
    // S1's walls (both readings) are Slabhide's (S2) only; M5's planned path is the first restart's only.
    WipeStim corborus;
    corborus.boss = Boss::Corborus;
    corborus.wallsOpenMs = 900;
    corborus.wallsClosedAtWipe = true;
    CHECK(FormatWipeStim(corborus).find(" walls_open_ms=na walls_closed_at_wipe=na") != std::string::npos);
    RestartStim second;
    second.point = Intro::Slabhide;
    second.plannedPathYd = 12.0f;
    second.nearMillhouse = true;
    std::string const line = FormatRestartStim(second);
    CHECK(line.find(" planned_path_yd=na near_millhouse=na") != std::string::npos);
    CHECK_EQ(FormatGone(43391, 5403001, -1), std::string("dojo_sc_gone entry=43391 guid=5403001 ms=-1"));
    // A wall's change before Slabhide's first engage has no pull to time it from.
    CHECK_EQ(FormatDoor(204381, 5403003, 0, false, 900),
             std::string("dojo_sc_door entry=204381 guid=5403003 pull=0 state=open ms=na"));
}
