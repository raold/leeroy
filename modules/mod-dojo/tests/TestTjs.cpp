// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Temple of the Jade Serpent's dojo lines, the observer's and the stimuli's: the shared fixture
// tests/fixtures/tjs_lines.jsonl, which dojo/tests/test_tjs_lines_golden.py reads back through the judge
// (realm/tjs.py), and the five-member XP share G10 reads.

#include "DojoTjs.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <cmath>
#include <fstream>
#include <limits>
#include <set>
#include <string>
#include <vector>

using namespace Dojo::Tjs;

namespace
{
std::vector<nlohmann::json> LoadTjsCases()
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/tjs_lines.jsonl", std::ios::binary);
    std::vector<nlohmann::json> cases;
    std::string line;
    while (std::getline(in, line))
        if (!line.empty())
            cases.push_back(nlohmann::json::parse(line));
    return cases;
}

Boss TjsBossOf(nlohmann::json const& value)
{
    std::optional<Boss> boss = BossFromName(value.get<std::string>());
    CHECK(boss.has_value());
    return boss.value_or(Boss::Mari);
}

LorewalkerCase TjsCaseOf(nlohmann::json const& value)
{
    std::optional<LorewalkerCase> c = LorewalkerCaseFromName(value.get<std::string>());
    CHECK(c.has_value());
    return c.value_or(LorewalkerCase::Suns2);
}

ScrollPath TjsPathOf(nlohmann::json const& value)
{
    std::string const name = value.get<std::string>();
    return name == "object" ? ScrollPath::Object : name == "spawn_id" ? ScrollPath::SpawnId : ScrollPath::None;
}

Variant TjsVariantOf(nlohmann::json const& value)
{
    std::optional<Variant> variant = VariantFromName(value.get<std::string>());
    CHECK(variant.has_value());
    return variant.value_or(Variant::None);
}

Role TjsRoleOf(nlohmann::json const& value)
{
    std::string const name = value.get<std::string>();
    return name == "tank" ? Role::Tank : name == "healer" ? Role::Healer : Role::Dps;
}

FloorBand TjsBandOf(nlohmann::json const& value)
{
    std::string const name = value.get<std::string>();
    return name == "wading" ? FloorBand::Wading : name == "lower" ? FloorBand::Lower
         : name == "unknown" ? FloorBand::Unknown : FloorBand::Dry;
}

// A reading that may be missing: null in the fixture, na on the line.
template <typename T>
std::optional<T> TjsOptional(nlohmann::json const& value)
{
    return value.is_null() ? std::nullopt : std::optional<T>(value.get<T>());
}

PullEnd TjsPullEndOf(nlohmann::json const& value)
{
    std::string const name = value.get<std::string>();
    return name == "kill" ? PullEnd::Kill : name == "wipe" ? PullEnd::Wipe : name == "reset" ? PullEnd::Reset
         : name == "lost" ? PullEnd::Lost : PullEnd::Unknown;
}

// The core's EvadeReason (CreatureAI.h) by the line's names; "other" for any past them.
std::optional<uint8_t> TjsEvadeOf(nlohmann::json const& value)
{
    std::string const name = value.get<std::string>();
    std::vector<std::string> const names = { "no_hostiles", "boundary", "sequence", "no_path", "other" };
    for (std::size_t i = 0; i < names.size(); ++i)
        if (name == names[i])
            return static_cast<uint8_t>(i);
    return std::nullopt;
}

std::string TjsFormat(nlohmann::json const& c)
{
    std::string const kind = c.at("kind").get<std::string>();
    nlohmann::json const& f = c.at("fields");
    if (kind == "open")
        return FormatOpen(f.at("instance").get<uint32_t>(), TjsVariantOf(f.at("forced")));
    if (kind == "fight")
        return FormatFight({ TjsBossOf(f.at("boss")), f.at("pull").get<uint32_t>(), f.at("result") == "kill",
                             f.at("ms").get<uint64_t>(), f.at("tank_loss_pct_s").get<double>() },
                           TjsVariantOf(f.at("variant")));
    if (kind == "end")
        return FormatEnd({ f.at("instance").get<uint32_t>(), f.at("pull").get<uint32_t>(), TjsBossOf(f.at("boss")),
                           TjsPullEndOf(f.at("result")), f.at("ms").get<uint64_t>(),
                           TjsOptional<double>(f.at("boss_pct")), TjsOptional<uint32_t>(f.at("alive")),
                           TjsOptional<double>(f.at("home_yd")), TjsEvadeOf(f.at("evade")) });
    if (kind == "hit")
        return FormatHit({ f.at("spell").get<uint32_t>(), f.at("victim").get<uint32_t>(), TjsRoleOf(f.at("role")),
                           f.at("src").get<uint32_t>(), f.at("ms").get<uint32_t>(), TjsBandOf(f.at("floor_band")),
                           f.at("pct").get<double>() });
    if (kind == "xp")
        return FormatXp({ f.at("member").get<uint32_t>(), f.at("level").get<uint32_t>(), f.at("gained").get<uint32_t>(),
                          f.at("needed").get<uint32_t>(), f.at("lib_elites_killed").get<uint32_t>(),
                          TjsVariantOf(f.at("variant")), f.at("gained5").get<uint32_t>(),
                          f.at("dead_kills").get<uint32_t>(), f.at("paying_kills").get<uint32_t>() });
    if (kind == "mech")
    {
        Mech mech;
        for (std::size_t i = 0; i < MechNames.size(); ++i)
        {
            MechId const id = static_cast<MechId>(i);
            nlohmann::json const& value = f.at(MechNames[i]);
            if (value.is_null())  // a kill field nothing wrote: na
                continue;
            if (IsRate(id))
                mech.SetRate(id, value.get<double>());
            else if (id == MechId::Variant)
                mech.SetVariant(TjsVariantOf(value));
            else
                mech.Set(id, value.get<uint32_t>());
        }
        return FormatMech(f.at("instance").get<uint32_t>(), mech);
    }
    if (kind == "wipe")
        return FormatWipeStim(f.at("phase3") == 1, f.at("summons_left").get<uint32_t>(),
                              f.at("liu_back_ms").get<uint32_t>(), f.at("phase2_again") == 1);
    if (kind == "quickkill")
        return FormatQuickKillStim(TjsBossOf(f.at("boss")), f.at("kill_ms").get<uint32_t>(),
                                   f.at("auras_left").get<std::vector<uint32_t>>(),
                                   f.at("casters").get<std::vector<uint32_t>>());
    if (kind == "lorewalker-wipe")
    {
        LorewalkerWipe w;
        w.lorewalkerCase = TjsCaseOf(f.at("case"));
        w.trial = f.at("variant") == "trial";
        w.scrollBackMs = f.at("scroll_back_ms").get<uint32_t>();
        w.scrollPath = TjsPathOf(f.at("scroll_path"));
        w.scrollBacks = f.at("scroll_backs").get<uint32_t>();
        w.foesLeft = f.at("foes_left").get<uint32_t>();
        w.foesGoneMs = f.at("foes_gone_ms").get<uint32_t>();
        w.sunsNext = f.at("suns_next").get<uint32_t>();
        w.doneAtDeath = f.at("done_at_death").get<uint32_t>();
        w.nextDone = f.at("next_done") == 1;
        if (w.lorewalkerCase == LorewalkerCase::ScrollDecay)
        {
            w.scrollDeadS = f.at("scroll_dead_s").get<uint32_t>();
            w.scrollLooted = f.at("scroll_looted") == 1;
            w.storyAgain = f.at("story_again") == 1;
        }
        return FormatLorewalkerWipeStim(w);
    }
    if (kind == "s7" && f.at("s7_part") == "a")
        return FormatS7aStim(f.at("stack10_ms").get<uint32_t>(), f.at("ultimate_ms").get<uint32_t>(),
                             f.at("intensity_after").get<uint32_t>(), f.at("ultimate_casts").get<uint32_t>(),
                             f.at("ultimate_aura") == 1,
                             f.at("intensity_on").is_null() ? std::nullopt
                                                            : std::optional<bool>(f.at("intensity_on") == 1),
                             f.at("blows_landed").get<uint32_t>(),
                             f.at("since_blow_ms").is_null()
                                 ? std::nullopt
                                 : std::optional<uint32_t>(f.at("since_blow_ms").get<uint32_t>()));
    if (kind == "s7")
        return FormatS7bStim(f.at("release_heals").get<uint32_t>(), f.at("figment_dead_ms").get<uint32_t>());
    if (kind == "restart")
        return FormatRestartStim(f.at("kills_saved").get<uint32_t>(), f.at("twin_open") == 1, f.at("exits_open") == 1,
                                 f.at("liu_ms").get<uint32_t>());
    if (kind == "bounds")
    {
        auto const some = [&f](char const* key)
        { return f.at(key).is_null() ? std::nullopt : std::optional<uint32_t>(f.at(key).get<uint32_t>()); };
        return FormatBoundsStim(f.at("living").get<uint32_t>(), f.at("figments_made").get<uint32_t>(),
                                f.at("held") == 1, some("back_ms"), some("fights_ms"),
                                f.at("reason").get<std::string>());
    }
    if (kind == "figments")
        return FormatFigmentsStim(f.at("living").get<uint32_t>(), f.at("figments_made").get<uint32_t>(),
                                  f.at("killed_before_ms").get<uint32_t>(), f.at("touch_applications").get<uint32_t>(),
                                  f.at("touch_holders_max").get<uint32_t>());
    if (kind == "entrance")
        return FormatEntranceStim(f.at("arrived") == 1, f.at("arrival_dist").get<float>(), f.at("bots").get<uint32_t>(),
                                  f.at("bots_ms_max").get<uint32_t>(), f.at("exit_dist").get<float>(),
                                  f.at("refused79") == 1);
    return "";
}
}  // namespace

DOJO_TEST(TjsLinesMatchTheGoldenFixture)
{
    std::vector<nlohmann::json> const cases = LoadTjsCases();
    CHECK(cases.size() >= 28u);
    for (nlohmann::json const& c : cases)
        CHECK_EQ(TjsFormat(c), c.at("line").get<std::string>());
}

DOJO_TEST(TjsNamesEachBossAndCase)
{
    CHECK_EQ(std::string(BossName(Boss::Mari)), std::string("mari"));
    CHECK_EQ(std::string(BossName(Boss::Lorewalker)), std::string("lorewalker"));
    CHECK_EQ(std::string(BossName(Boss::Liu)), std::string("liu"));
    CHECK_EQ(std::string(BossName(Boss::Sha)), std::string("sha"));
    CHECK(!BossFromName("ozumat").has_value());
    CHECK_EQ(std::string(LorewalkerCaseName(LorewalkerCase::PerilDead)), std::string("peril-dead"));
    CHECK_EQ(std::string(LorewalkerCaseName(LorewalkerCase::ScrollDecay)), std::string("scroll-decay"));
    CHECK(!LorewalkerCaseFromName("peril_dead").has_value());
    // The instance's encounter numbers: Mari 0, Lorewalker 1, Liu 2, the Sha 3 (mod-leeroy's DATA_* and TjsPolicy).
    static_assert(static_cast<int>(Boss::Mari) == 0 && static_cast<int>(Boss::Sha) == 3, "DATA_WISE_MARI 0 to 3");
}

DOJO_TEST(TjsStimEntranceDistancesKeepTwoDecimals)
{
    CHECK_EQ(FormatEntranceStim(true, 0.4f, 4, 0, 12.3456f, false),
             std::string("dojo_tjs_stim name=entrance arrived=1 arrival_dist=0.40 bots=4 bots_ms_max=0 exit_dist=12.35 "
                         "refused79=0"));
}

DOJO_TEST(TjsEndLineNamesAnEvadeReasonPastTheCoresAsOther)
{
    EndLine line;
    line.instance = 7;
    line.pull = 2;
    line.boss = Boss::Sha;
    line.result = PullEnd::Reset;
    line.ms = 21500;
    line.evade = static_cast<uint8_t>(9);
    CHECK_EQ(FormatEnd(line), std::string("dojo_tjs_end instance=7 pull=2 boss=sha result=reset ms=21500 boss_pct=na "
                                          "alive=na home_yd=na evade=other"));
}

DOJO_TEST(TjsMechCountsEachDoorsSamplesBesideItsWrongOnes)
{
    // The gate audit: a door the run never read in its boss's fight must not read as a door that was right.
    for (char const* name : { "door_mari", "door_sha" })
    {
        std::string const door = name;
        std::size_t at = 0;
        while (at < MechNames.size() && door + "_wrong" != MechNames[at])
            ++at;
        CHECK_EQ(std::string(at + 1 < MechNames.size() ? MechNames[at + 1] : ""), door + "_samples");
    }
}

DOJO_TEST(TjsMechNamesTheJudgesFieldsInOrder)
{
    static_assert(MechNames.size() == std::size_t(MechId::Count), "a name for every mech field");
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::DoneMask)]), std::string("done_mask"));
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::NothingnessHits)]), std::string("nothingness_hits"));
    std::size_t rates = 0;
    for (std::size_t i = 0; i < MechNames.size(); ++i)
        rates += IsRate(static_cast<MechId>(i)) ? 1 : 0;
    CHECK_EQ(rates, std::size_t(3));  // essence_pct, yulon_pct, mari_reach
    CHECK(IsRate(MechId::EssencePct) && IsRate(MechId::YulonPct) && IsRate(MechId::MariReach));
    Mech mech;
    mech.SetRate(MechId::EssencePct, -1.0);
    mech.SetVariant(Variant::Trial);
    std::string const line = FormatMech(7, mech);
    CHECK(line.find(" essence_pct=invalid ") != std::string::npos);
    CHECK(line.find(" variant=trial ") != std::string::npos);
    CHECK_EQ(line.rfind("dojo_tjs_mech instance=7 done_mask=0 ", 0), std::size_t(0));
    // #710 review r1 A19 M3 and M10, A20: each new field sits beside its row.
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::DoorsEarly)]), std::string("doors_early"));
    CHECK_EQ(std::size_t(MechId::DoorsEarly), std::size_t(MechId::ExitsAfterMs) + 1);
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::FigmentsWrong)]), std::string("figments_wrong"));
    CHECK_EQ(std::size_t(MechId::FigmentsWrong), std::size_t(MechId::FigmentsMade) + 1);
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::BubbleStuckPulls)]), std::string("bubble_stuck_pulls"));
    CHECK_EQ(std::size_t(MechId::BubbleStuckPulls), std::size_t(MechId::BurstEndToBubbleGoneMs) + 1);
    // A22 N1: bubble_gone_seen follows the stuck pulls.
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::BubbleGoneSeen)]), std::string("bubble_gone_seen"));
    CHECK_EQ(std::size_t(MechId::BubbleGoneSeen), std::size_t(MechId::BubbleStuckPulls) + 1);
    // A21: hydro_rearms left the line (Q5) and lethal_seen follows Liu's first time (Q17).
    CHECK_EQ(std::size_t(MechId::HydroPairs), std::size_t(MechId::HydroVolleys) + 1);
    CHECK_EQ(std::string(MechNames[std::size_t(MechId::LethalSeen)]), std::string("lethal_seen"));
    CHECK_EQ(std::size_t(MechId::LethalSeen), std::size_t(MechId::LethalToBreathMs) + 1);
}

DOJO_TEST(TjsMechWritesNaForAKillFieldNothingWrote)
{
    // PM 2026-12-23 (three's finding): the 47 fields a boss's kill writes print na until something writes them, so a
    // run without that kill never reads as a measured 0. Every other field keeps its 0. A refused write marks nothing.
    std::set<std::string> const killOnly = {
        "waters", "burst", "bubble_dmg", "phase1_ms", "hydro_volleys", "hydro_pairs", "hydro_members_max", "wash_seen",
        "wash_ticks", "wash_hits_max", "mari_reach", "mari_loot", "mari_credit", "water4_to_burst_ms",
        "burst_end_to_bubble_gone_ms",
        "suns_dead", "zao_corrupted", "intensity_max_59051", "intensity_max_59726", "ultimate_casts", "suns_selectable",
        "sun_ms_max", "shas_released", "sha_ms_max", "shas_melee_hit", "lore_credit", "lore_holder", "lore_loot",
        "first_loot_empty",
        "essence_pct", "yulon_pct", "jade_fire_puddles", "jade_fire_streak_s_max", "liu_loot", "liu_credit",
        "lethal_to_breath_ms", "lethal_seen", "breath_to_done_ms",
        "bounds_casts", "bounds_by_figments", "bounds_expired", "gathering_doubt_seen", "release_heals",
        "touch_dispels", "figments_expected", "figments_made", "figments_wrong" };
    CHECK_EQ(killOnly.size(), std::size_t(47));
    std::set<std::string> flagged;
    for (std::size_t i = 0; i < MechNames.size(); ++i)
        if (KillOnly(static_cast<MechId>(i)))
            flagged.insert(MechNames[i]);
    CHECK(flagged == killOnly);
    Mech fresh;
    std::string const line = FormatMech(7, fresh) + " ";
    for (std::size_t i = 0; i < MechNames.size(); ++i)
    {
        std::string const name = MechNames[i];
        if (name == "variant")
            continue;
        std::string const want = " " + name + "=" + (killOnly.count(name) ? "na" : "0") + " ";
        CHECK(line.find(want) != std::string::npos);
    }
    Mech written;
    CHECK(written.Set(MechId::Waters, 0));
    CHECK(written.Flag(MechId::MariCredit, false));
    CHECK(written.SetRate(MechId::EssencePct, 0.0));
    CHECK(written.Add(MechId::BoundsCasts, 0));
    CHECK(written.Raise(MechId::HydroMembersMax, 0));
    CHECK(!written.Set(MechId::YulonPct, 5));  // a rate's count slot: refused, still na
    std::string const after = FormatMech(7, written) + " ";
    for (char const* want : { " waters=0 ", " mari_credit=0 ", " essence_pct=0.00 ", " bounds_casts=0 ",
                              " hydro_members_max=0 ", " yulon_pct=na ", " burst=na " })
        CHECK(after.find(want) != std::string::npos);
    // #726 r1 M1: every writer's refusal marks nothing.
    Mech refused;
    CHECK(!refused.SetRate(MechId::Waters, 1.0));
    CHECK(!refused.Add(MechId::EssencePct));
    CHECK(!refused.Raise(MechId::YulonPct, 2));
    CHECK(!refused.Flag(MechId::MariReach, true));
    CHECK(!refused.Set(MechId::EssencePct, 3));
    CHECK(refused.written.none());
    std::string const none = FormatMech(7, refused) + " ";
    for (char const* want : { " waters=na ", " essence_pct=na ", " yulon_pct=na ", " mari_reach=na " })
        CHECK(none.find(want) != std::string::npos);
}

DOJO_TEST(TjsMechSettersRefuseTheWrongSlot)
{
    // #710 review r1 M9 (A19): FormatMech reads a rate's slot for a rate field and the count slot for every other, so a
    // value set into the wrong one would be lost without a sign.
    Mech mech;
    CHECK(mech.Set(MechId::Waters, 4));
    CHECK(!mech.Set(MechId::EssencePct, 68));
    CHECK(!mech.Set(MechId::Variant, 1));
    CHECK(mech.SetRate(MechId::MariReach, 5.0));
    CHECK(!mech.SetRate(MechId::Waters, 9.0));
    CHECK(!mech.SetRate(MechId::Variant, 1.0));
    CHECK_EQ(mech.values[std::size_t(MechId::Waters)], uint32_t(4));
    CHECK_EQ(mech.values[std::size_t(MechId::EssencePct)], uint32_t(0));
    CHECK_EQ(mech.values[std::size_t(MechId::Variant)], uint32_t(0));
    CHECK(mech.rates[std::size_t(MechId::Waters)] == 0.0);
    CHECK(mech.rates[std::size_t(MechId::MariReach)] == 5.0);
}

DOJO_TEST(TjsMechWritersRefuseTheWrongSlot)
{
    // #710 review r2 (A22): Add, Raise and Flag refuse a rate's slot and the variant's, as Set and SetRate do. A Raise
    // below the slot's value is accepted and keeps the higher one.
    Mech mech;
    CHECK(mech.Add(MechId::Waters));
    CHECK(mech.Add(MechId::Waters, 2));
    CHECK(!mech.Add(MechId::EssencePct));
    CHECK(!mech.Add(MechId::Variant));
    CHECK(mech.Raise(MechId::HydroMembersMax, 3));
    CHECK(mech.Raise(MechId::HydroMembersMax, 2));
    CHECK(!mech.Raise(MechId::YulonPct, 5));
    CHECK(!mech.Raise(MechId::Variant, 2));
    CHECK(mech.Flag(MechId::DoorsEarly, true));
    CHECK(!mech.Flag(MechId::MariReach, true));
    CHECK(!mech.Flag(MechId::Variant, true));
    CHECK_EQ(mech.values[std::size_t(MechId::Waters)], uint32_t(3));
    CHECK_EQ(mech.values[std::size_t(MechId::HydroMembersMax)], uint32_t(3));
    CHECK_EQ(mech.values[std::size_t(MechId::DoorsEarly)], uint32_t(1));
    CHECK_EQ(mech.values[std::size_t(MechId::EssencePct)], uint32_t(0));
    CHECK_EQ(mech.values[std::size_t(MechId::YulonPct)], uint32_t(0));
    CHECK_EQ(mech.values[std::size_t(MechId::MariReach)], uint32_t(0));
    CHECK_EQ(mech.values[std::size_t(MechId::Variant)], uint32_t(0));
}

DOJO_TEST(TjsNamesEachVariantRoleAndBand)
{
    CHECK_EQ(std::string(VariantName(Variant::None)), std::string("none"));
    CHECK_EQ(std::string(VariantName(Variant::Suns)), std::string("suns"));
    CHECK_EQ(std::string(VariantName(Variant::Trial)), std::string("trial"));
    CHECK(!VariantFromName("story").has_value());
    // GetData(DATA_LOREWALKER_VARIANT): 0 none, 1 suns, 2 trial (plan review r1, M6).
    static_assert(static_cast<int>(Variant::Suns) == 1 && static_cast<int>(Variant::Trial) == 2, "the instance's data");
    CHECK_EQ(std::string(RoleName(Role::Healer)), std::string("healer"));
    CHECK_EQ(std::string(FloorBandName(FloorBand::Wading)), std::string("wading"));
    CHECK_EQ(std::string(FloorBandName(FloorBand::Unknown)), std::string("unknown"));
}

DOJO_TEST(TjsGained5ScalesAKillToTheFiveMemberShare)
{
    // The core pays xp_in_group_rate(n) x level / living level sum (KillRewarder.cpp:226, 261); five living members of
    // one level get 1.4 / 5 = 0.28, so gained5 = amount x 0.28 / xpRate (plan r3, N3-M3).
    static_assert(FiveMemberRate == 0.28, "1.4 x L / 5L");
    std::optional<double> const four = Gained5(1000, 0.325);  // 4 living: 1.3 / 4
    CHECK(four.has_value() && std::fabs(*four - 861.538) < 0.01);
    std::optional<double> const five = Gained5(1000, 0.28);
    CHECK(five.has_value() && std::fabs(*five - 1000.0) < 1e-9);
    CHECK(!Gained5(1000, 0.0).has_value());
    CHECK(!Gained5(1000, -0.28).has_value());
    CHECK(!Gained5(1000, std::numeric_limits<double>::quiet_NaN()).has_value());
    CHECK(!Gained5(1000, std::numeric_limits<double>::infinity()).has_value());
}
