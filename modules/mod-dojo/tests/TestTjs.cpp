// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Temple of the Jade Serpent's dojo lines, the stimuli's for now: the shared fixture
// tests/fixtures/tjs_lines.jsonl, which dojo/tests/test_tjs_lines_golden.py reads back through the judge
// (realm/tjs.py).

#include "DojoTjs.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <fstream>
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

std::string TjsFormat(nlohmann::json const& c)
{
    std::string const kind = c.at("kind").get<std::string>();
    nlohmann::json const& f = c.at("fields");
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
                             f.at("intensity_after").get<uint32_t>(), f.at("ultimate_casts").get<uint32_t>());
    if (kind == "s7")
        return FormatS7bStim(f.at("release_heals").get<uint32_t>(), f.at("figment_dead_ms").get<uint32_t>());
    if (kind == "restart")
        return FormatRestartStim(f.at("kills_saved").get<uint32_t>(), f.at("twin_open") == 1, f.at("exits_open") == 1,
                                 f.at("liu_ms").get<uint32_t>());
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

DOJO_TEST(TjsStimLinesMatchTheGoldenFixture)
{
    std::vector<nlohmann::json> const cases = LoadTjsCases();
    CHECK(cases.size() >= 8u);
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
