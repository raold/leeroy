// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoVortexPinnacle.h"

#include "DojoDungeon.h"

#include <array>

namespace Dojo::VortexPinnacle
{
namespace
{
using Dungeon::Bit;
using Dungeon::Rate;

constexpr std::array<char const*, BossCount> BossNames = { "ertan", "altairus", "asaad" };
constexpr std::array<char const*, 3> RoleNames = { "tank", "healer", "dps" };
constexpr std::array<char const*, IslandCount> IslandNames = { "a", "b", "c" };
constexpr std::array<char const*, 5> PlaceNames = { "arrival", "a", "l1", "l2", "other" };
constexpr std::array<char const*, 3> PhaseNames = { "quiet", "weak", "strong" };
constexpr std::array<char const*, 5> ResultNames = { "kill", "wipe", "reset", "lost", "unknown" };

std::string N(uint32_t value) { return std::to_string(value); }
std::string Ms(uint64_t value) { return std::to_string(value); }
std::string OrNa(std::optional<uint32_t> const& value) { return value ? N(*value) : std::string("na"); }
std::string OrNa(std::optional<float> const& value) { return value ? Rate(*value) : std::string("na"); }
std::string OrNa(std::optional<double> const& value) { return value ? Rate(*value) : std::string("na"); }
std::string OrNa(std::optional<Island> const& value) { return value ? IslandName(*value) : "na"; }

std::string Ids(std::vector<uint32_t> const& ids)
{
    std::string out;
    for (uint32_t const id : ids)
    {
        if (!out.empty())
            out += ',';
        out += std::to_string(id);
    }
    return out;
}

std::string Stim(char const* name) { return std::string("dojo_vp_stim name=") + name; }
}  // namespace

char const* BossName(Boss boss) { return BossNames[static_cast<std::size_t>(boss)]; }

std::optional<Boss> BossFromName(std::string_view name)
{
    for (std::size_t i = 0; i < BossCount; ++i)
        if (name == BossNames[i])
            return static_cast<Boss>(i);
    return std::nullopt;
}

char const* RoleName(Role role) { return RoleNames[static_cast<std::size_t>(role)]; }

char const* IslandName(Island island) { return IslandNames[static_cast<std::size_t>(island)]; }

char const* PlaceName(Place place) { return PlaceNames[static_cast<std::size_t>(place)]; }

char const* PhaseName(Phase phase) { return PhaseNames[static_cast<std::size_t>(phase)]; }

std::string FormatOpen(uint32_t instance) { return "dojo_vp_open instance=" + N(instance); }

std::string FormatFight(FightLine const& line)
{
    return std::string("dojo_vp_fight boss=") + BossName(line.boss) + " pull=" + N(line.pull) +
           " result=" + (line.kill ? "kill" : "wipe") + " ms=" + Ms(line.ms) +
           " tank_loss_pct_s=" + Rate(line.tankLossPctPerSecond);
}

std::string FormatIsland(uint32_t guid, Island island, bool live, uint64_t ms)
{
    return "dojo_vp_island guid=" + N(guid) + " island=" + IslandName(island) + " live=" + Bit(live) + " ms=" + Ms(ms);
}

std::string FormatPort(PortLine const& p)
{
    return "dojo_vp_port guid=" + N(p.guid) + " from=" + OrNa(p.from) + " box=" + OrNa(p.box) +
           " spot=" + PlaceName(p.spot) + " ms=" + Ms(p.ms);
}

std::string FormatLand(uint32_t guid, Place spot, std::optional<float> dist, uint64_t ms)
{
    return "dojo_vp_land guid=" + N(guid) + " spot=" + PlaceName(spot) + " dist=" + OrNa(dist) + " ms=" + Ms(ms);
}

std::string FormatBack(Boss boss, uint32_t guid, uint64_t ms)
{
    return std::string("dojo_vp_back boss=") + BossName(boss) + " guid=" + N(guid) + " ms=" + Ms(ms);
}

std::string FormatCurrents(uint32_t pull, bool kill, uint32_t carrying, uint32_t changed)
{
    return "dojo_vp_currents pull=" + N(pull) + " result=" + (kill ? "kill" : "wipe") + " carrying=" + N(carrying) +
           " changed=" + N(changed);
}

std::string FormatEnd(EndLine const& e)
{
    return std::string("dojo_vp_end boss=") + BossName(e.boss) + " pull=" + N(e.pull) +
           " result=" + ResultNames[static_cast<std::size_t>(e.result)] + " ms=" + Ms(e.ms) +
           " hp_pct=" + OrNa(e.hpPct) + " alive=" + OrNa(e.alive);
}

std::string FormatHit(Hit const& h)
{
    return "dojo_vp_hit spell=" + N(h.spell) + " victim=" + N(h.victim) + " role=" + RoleName(h.role) +
           " src=" + N(h.src) + " ms=" + N(h.ms) + " pct=" + Rate(h.pct);
}

std::string FormatLoot(Boss boss, std::vector<uint32_t> const& items, uint32_t credit)
{
    return std::string("dojo_vp_loot boss=") + BossName(boss) + " items=" + Ids(items) + " credit=" + N(credit);
}

std::string FormatGold(uint32_t entry, bool summon, uint32_t copper, std::vector<uint32_t> const& items)
{
    return "dojo_vp_gold entry=" + N(entry) + " summon=" + Bit(summon) + " copper=" + N(copper) +
           " items=" + Ids(items);
}

std::string FormatXp(XpLine const& x)
{
    return "dojo_vp_xp member=" + N(x.member) + " level=" + N(x.level) + " gained=" + N(x.gained) +
           " gained5=" + N(x.gained5) + " dead_kills=" + N(x.deadKills) + " paying_kills=" + N(x.payingKills);
}

std::optional<Boss> KillOf(MechId id)
{
    if (id >= MechId::AsaFields)
        return Boss::Asaad;
    if (id >= MechId::AltSafe10s)
        return Boss::Altairus;
    if (id >= MechId::ErtVisuals)
        return Boss::Ertan;
    return std::nullopt;
}

std::string FormatMech(uint32_t instance, Mech const& mech)
{
    std::string line = "dojo_vp_mech instance=" + N(instance);
    for (std::size_t i = 0; i < MechNames.size(); ++i)
    {
        bool const na = KillOf(static_cast<MechId>(i)).has_value() && !mech.written[i];
        line += std::string(" ") + MechNames[i] + "=" + (na ? std::string("na") : N(mech.values[i]));
    }
    return line;
}

std::string FormatWipeStim(WipeStim const& w)
{
    bool const asaad = w.boss == Boss::Asaad;
    return Stim("wipe") + " boss=" + BossName(w.boss) +
           " by=" + (!w.by ? "na" : *w.by == WipeBy::Blow ? "blow" : "boss") + " into_ms=" + N(w.intoMs) +
           " in_supremacy=" + (asaad ? Bit(w.inSupremacy) : std::string("na")) +
           " supremacy_hits=" + (asaad ? N(w.supremacyHits) : std::string("na")) + " back_ms=" + OrNa(w.backMs) +
           " back_dist=" + OrNa(w.backDist) + " attackable=" + Bit(w.attackable) + " forced=" + Bit(w.forced) +
           " killed=" + Bit(w.killed) + " summon_alive_before_max=" + N(w.summonAliveBeforeMax) +
           " alive_max=" + N(w.aliveMax) + " summons_seen=" + N(w.summonsSeen);
}

std::string FormatQuickKillStim(QuickKillStim const& k)
{
    return Stim("quickkill") + " boss=" + BossName(k.boss) + " kill_ms=" + N(k.killMs) + " forced=" + Bit(k.forced) +
           " held=" + Ids(k.held) + " auras_left=" + Ids(k.aurasLeft);
}

std::string FormatRestartStim(RestartStim const& r)
{
    return Stim("restart") + " point=" + BossName(r.point) + " trigger=" + N(r.trigger) + " landed=" + OrNa(r.landed) +
           " dist=" + OrNa(r.dist) + " misplaced=" + N(r.misplaced) + " relocated=" + N(r.relocated) +
           " relocated_dist=" + OrNa(r.relocatedDist) + " trash_dead=" + N(r.trashDead) +
           " trash_alive=" + N(r.trashAlive) + " trash_up=" + N(r.trashUp) + " late_dead=" + N(r.lateDead) +
           " late_due=" + N(r.lateDue);
}

std::string FormatFollowersStim(FollowersStim const& f)
{
    return Stim("followers") + " members=" + N(f.members) + " box_bots=" + N(f.boxBots) +
           " first_ports=" + N(f.firstPorts) + " first_moves=" + N(f.firstMoves) + " on_b=" + N(f.onB) +
           " last_ms=" + OrNa(f.lastMs);
}

std::string FormatGaleStim(GaleStim const& gale)
{
    return Stim("gale") + " spot=" + N(gale.spot) + " phase=" + PhaseName(gale.phase) + " hit=" + Bit(gale.hit) +
           " over_void=" + Bit(gale.overVoid) + " caught_ms=" + OrNa(gale.caughtMs) + " island=" + OrNa(gale.island) +
           " dist=" + OrNa(gale.dist);
}

std::string FormatReentryStim(uint32_t members, uint32_t onC, bool killed, bool manual)
{
    return Stim("reentry") + " members=" + N(members) + " on_c=" + N(onC) + " killed=" + Bit(killed) +
           " manual=" + Bit(manual);
}

std::string FormatBoxStim(BoxStim const& b)
{
    return Stim("box") + " trigger=" + N(b.trigger) + " path=" + (b.client ? "client" : "poll") + " guid=" + N(b.guid) +
           " in_box=" + Bit(b.inBox) + " handled=" + Bit(b.handled) + " live=" + Bit(b.live) +
           " in_call=" + (b.client ? Bit(b.inCall) : std::string("na")) + " caught_ms=" + OrNa(b.caughtMs) +
           " void_ms=" + N(b.voidMs) + " island=" + OrNa(b.island) + " dist=" + OrNa(b.dist);
}

std::string FormatStep(std::string_view stimulus, std::string_view step, bool ok)
{
    return "dojo_vp_step name=" + std::string(stimulus) + " step=" + std::string(step) +
           " result=" + (ok ? "ok" : "timeout");
}
}  // namespace Dojo::VortexPinnacle
