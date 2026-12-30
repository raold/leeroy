// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Vortex Pinnacle's dojo lines, the observer's and the stimuli's: the shared fixture tests/fixtures/vp_lines.jsonl,
// which dojo/tests/test_vortex_pinnacle_lines_golden.py reads back through the judge (realm/vortex_pinnacle.py).

#include "DojoVortexPinnacle.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <fstream>
#include <limits>
#include <optional>
#include <string>
#include <vector>

using namespace Dojo::VortexPinnacle;

namespace
{
using Json = nlohmann::json;

std::vector<Json> LoadVpCases()
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/vp_lines.jsonl", std::ios::binary);
    std::vector<Json> cases;
    std::string line;
    while (std::getline(in, line))
        if (!line.empty())
            cases.push_back(Json::parse(line));
    return cases;
}

uint32_t Num(Json const& f, char const* name) { return f.at(name).get<uint32_t>(); }
uint64_t Long(Json const& f, char const* name) { return f.at(name).get<uint64_t>(); }
bool On(Json const& f, char const* name) { return f.at(name) == 1; }
std::vector<uint32_t> List(Json const& f, char const* name) { return f.at(name).get<std::vector<uint32_t>>(); }

template <typename T>
std::optional<T> Maybe(Json const& f, char const* name)
{
    return f.at(name).is_null() ? std::nullopt : std::optional<T>(f.at(name).get<T>());
}

// The value whose name a field holds.
template <typename T>
T Named(Json const& f, char const* name, std::vector<T> const& all, char const* (*nameOf)(T))
{
    for (T const value : all)
        if (f.at(name) == nameOf(value))
            return value;
    CHECK(false);
    return all.front();
}

Boss BossOf(Json const& f, char const* name = "boss")
{
    std::optional<Boss> const boss = BossFromName(f.at(name).get<std::string>());
    CHECK(boss.has_value());
    return boss.value_or(Boss::Ertan);
}

std::optional<Island> IslandOf(Json const& f, char const* name)
{
    if (f.at(name).is_null())
        return std::nullopt;
    return Named<Island>(f, name, { Island::A, Island::B, Island::C }, IslandName);
}

Place PlaceOf(Json const& f)
{
    return Named<Place>(f, "spot", { Place::Arrival, Place::CatchA, Place::LandingB, Place::LandingC, Place::Other },
                        PlaceName);
}

std::string VpStim(std::string const& kind, Json const& f)
{
    if (kind == "wipe")
    {
        WipeStim w;
        w.boss = BossOf(f);
        if (!f.at("by").is_null())
            w.by = f.at("by") == "blow" ? WipeBy::Blow : WipeBy::Boss;
        w.intoMs = Num(f, "into_ms");
        if (w.boss == Boss::Asaad)
        {
            w.inSupremacy = On(f, "in_supremacy");
            w.supremacyHits = Num(f, "supremacy_hits");
        }
        w.backMs = Maybe<uint32_t>(f, "back_ms");
        w.backDist = Maybe<float>(f, "back_dist");
        w.attackable = On(f, "attackable");
        w.forced = On(f, "forced");
        w.killed = On(f, "killed");
        w.summonAliveBeforeMax = Num(f, "summon_alive_before_max");
        w.aliveMax = Num(f, "alive_max");
        w.summonsSeen = Num(f, "summons_seen");
        return FormatWipeStim(w);
    }
    if (kind == "quickkill")
        return FormatQuickKillStim({ BossOf(f), Num(f, "kill_ms"), On(f, "forced"), List(f, "held"),
                                     List(f, "auras_left") });
    if (kind == "restart")
        return FormatRestartStim({ BossOf(f, "point"), Num(f, "trigger"), IslandOf(f, "landed"),
                                   Maybe<float>(f, "dist"), Num(f, "misplaced"), Num(f, "relocated"),
                                   Maybe<float>(f, "relocated_dist"), Num(f, "trash_dead"), Num(f, "trash_alive"),
                                   Num(f, "trash_up"), Num(f, "late_dead"), Num(f, "late_due") });
    if (kind == "followers")
        return FormatFollowersStim({ Num(f, "members"), Num(f, "box_bots"), Num(f, "first_ports"),
                                     Num(f, "first_moves"), Num(f, "on_b"), Maybe<uint32_t>(f, "last_ms") });
    if (kind == "gale")
        return FormatGaleStim({ Num(f, "spot"),
                                Named<Phase>(f, "phase", { Phase::Quiet, Phase::Weak, Phase::Strong }, PhaseName),
                                On(f, "hit"), On(f, "over_void"), Maybe<uint32_t>(f, "caught_ms"),
                                IslandOf(f, "island"), Maybe<float>(f, "dist") });
    if (kind == "reentry")
        return FormatReentryStim(Num(f, "members"), Num(f, "on_c"), On(f, "killed"), On(f, "manual"));
    if (kind == "box")
    {
        BoxStim b;
        b.trigger = Num(f, "trigger");
        b.client = f.at("path") == "client";
        b.guid = Num(f, "guid");
        b.inBox = On(f, "in_box");
        b.handled = On(f, "handled");
        b.live = On(f, "live");
        b.inCall = On(f, "in_call");
        b.caughtMs = Maybe<uint32_t>(f, "caught_ms");
        b.voidMs = Num(f, "void_ms");
        b.island = IslandOf(f, "island");
        b.dist = Maybe<float>(f, "dist");
        return FormatBoxStim(b);
    }
    if (kind == "step")
        return FormatStep(f.at("name").get<std::string>(), f.at("step").get<std::string>(), f.at("result") == "ok");
    return "";
}

std::string VpFormat(std::string const& kind, Json const& f)
{
    if (kind == "open")
        return FormatOpen(Num(f, "instance"));
    if (kind == "fight")
        return FormatFight({ BossOf(f), Num(f, "pull"), f.at("result") == "kill", Long(f, "ms"),
                             f.at("tank_loss_pct_s").get<double>() });
    if (kind == "island")
        return FormatIsland(Num(f, "guid"), IslandOf(f, "island").value_or(Island::A), On(f, "live"), Long(f, "ms"));
    if (kind == "port")
        return FormatPort({ Num(f, "guid"), IslandOf(f, "from"), IslandOf(f, "box"), PlaceOf(f), Long(f, "ms") });
    if (kind == "land")
        return FormatLand(Num(f, "guid"), PlaceOf(f), Maybe<float>(f, "dist"), Long(f, "ms"));
    if (kind == "back")
        return FormatBack(BossOf(f), Num(f, "guid"), Long(f, "ms"));
    if (kind == "currents")
        return FormatCurrents(Num(f, "pull"), f.at("result") == "kill", Num(f, "carrying"), Num(f, "changed"));
    if (kind == "end")
    {
        std::string const word = f.at("result").get<std::string>();
        Result const result = word == "kill"    ? Result::Kill
                              : word == "wipe"  ? Result::Wipe
                              : word == "reset" ? Result::Reset
                              : word == "lost"  ? Result::Lost
                                                : Result::Unknown;
        return FormatEnd({ BossOf(f), Num(f, "pull"), result, Long(f, "ms"), Maybe<double>(f, "hp_pct"),
                           Maybe<uint32_t>(f, "alive") });
    }
    if (kind == "hit")
        return FormatHit({ Num(f, "spell"), Num(f, "victim"),
                           Named<Role>(f, "role", { Role::Tank, Role::Healer, Role::Dps }, RoleName), Num(f, "src"),
                           Num(f, "ms"), f.at("pct").get<double>() });
    if (kind == "loot")
        return FormatLoot(BossOf(f), List(f, "items"), Num(f, "credit"));
    if (kind == "gold")
        return FormatGold(Num(f, "entry"), On(f, "summon"), Num(f, "copper"), List(f, "items"));
    if (kind == "xp")
        return FormatXp({ Num(f, "member"), Num(f, "level"), Num(f, "gained"), Num(f, "gained5"),
                          Num(f, "dead_kills"), Num(f, "paying_kills") });
    if (kind == "mech")
    {
        Mech mech;
        for (std::size_t i = 0; i < MechNames.size(); ++i)
            if (!f.at(MechNames[i]).is_null())  // null: a kill field nothing wrote, na
                mech.Set(static_cast<MechId>(i), Num(f, MechNames[i]));
        return FormatMech(Num(f, "instance"), mech);
    }
    return VpStim(kind, f);
}
}  // namespace

DOJO_TEST(VortexPinnacleLinesMatchTheGoldenFixture)
{
    std::vector<Json> const cases = LoadVpCases();
    CHECK(cases.size() >= 52u);
    for (Json const& c : cases)
        CHECK_EQ(VpFormat(c.at("kind").get<std::string>(), c.at("fields")), c.at("line").get<std::string>());
}

DOJO_TEST(VortexPinnacleNamesEachBossInTheInstancesOrder)
{
    CHECK_EQ(std::string(BossName(Boss::Ertan)), std::string("ertan"));
    CHECK_EQ(std::string(BossName(Boss::Altairus)), std::string("altairus"));
    CHECK_EQ(std::string(BossName(Boss::Asaad)), std::string("asaad"));
    CHECK(BossFromName("asaad") == Boss::Asaad);
    CHECK(!BossFromName("slipstream").has_value());
    static_assert(static_cast<int>(Boss::Ertan) == 0 && static_cast<int>(Boss::Asaad) == 2, "DATA_* 0 to 2");
}

DOJO_TEST(VortexPinnacleKillFieldsBelongToTheirBoss)
{
    CHECK_EQ(MechNames.size(), std::size_t(36));
    CHECK(!KillOf(MechId::DoneMask).has_value() && !KillOf(MechId::TrashDueEnd).has_value());
    CHECK(KillOf(MechId::ErtVisuals) == Boss::Ertan && KillOf(MechId::TrashDueErtan) == Boss::Ertan);
    CHECK(KillOf(MechId::AltSafe10s) == Boss::Altairus && KillOf(MechId::TrashDueAltairus) == Boss::Altairus);
    CHECK(KillOf(MechId::AsaFields) == Boss::Asaad && KillOf(MechId::TrashDueAsaad) == Boss::Asaad);
    // A run field starts at 0; a kill field a zero was written to reads 0, and na when nothing was.
    Mech mech;
    mech.Set(MechId::ErtChecks, 0);
    std::string const line = FormatMech(5, mech);
    CHECK(line.find(" done_mask=0 ") != std::string::npos);
    CHECK(line.find(" ert_visuals=na ") != std::string::npos);
    CHECK(line.find(" ert_checks=0 ") != std::string::npos);
}

DOJO_TEST(VortexPinnacleARateThatIsNoRateReadsInvalid)
{
    double const nan = std::numeric_limits<double>::quiet_NaN();
    CHECK_EQ(FormatFight({ Boss::Ertan, 1, false, 5, nan }),
             std::string("dojo_vp_fight boss=ertan pull=1 result=wipe ms=5 tank_loss_pct_s=invalid"));
    CHECK_EQ(FormatLand(101, Place::LandingB, -1.0f, 5),
             std::string("dojo_vp_land guid=101 spot=l1 dist=invalid ms=5"));
}
