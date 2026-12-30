// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoStonecore.h"

#include "DojoDungeon.h"

#include <array>

namespace Dojo::Stonecore
{
namespace
{
using Dungeon::Bit;
using Dungeon::Rate;

constexpr std::array<char const*, BossCount> BossNames = { "corborus", "slabhide", "ozruk", "azil" };
constexpr std::array<char const*, 3> RoleNames = { "tank", "healer", "dps" };
constexpr std::array<char const*, 6> HazardNames = { "charge", "fissure", "shade", "well", "shard", "slam" };
constexpr std::array<char const*, 2> IntroNames = { "corborus", "slabhide" };
constexpr std::array<char const*, 3> StepNames = { "sent", "moved", "attackable" };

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

std::string N(uint32_t value) { return std::to_string(value); }

std::string OrNa(std::optional<uint32_t> value) { return value ? N(*value) : std::string("na"); }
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

char const* HazardName(Hazard hazard) { return HazardNames[static_cast<std::size_t>(hazard)]; }

char const* IntroName(Intro intro) { return IntroNames[static_cast<std::size_t>(intro)]; }

char const* IntroStepName(IntroStep step) { return StepNames[static_cast<std::size_t>(step)]; }

std::string FormatFight(FightLine const& line)
{
    return std::string("dojo_sc_fight boss=") + BossName(line.boss) + " pull=" + N(line.pull) +
           " result=" + (line.kill ? "kill" : "wipe") + " ms=" + std::to_string(line.ms) +
           " tank_loss_pct_s=" + Rate(line.tankLossPctPerSecond);
}

std::string FormatIntro(Intro intro, IntroStep step, uint32_t ms, uint32_t progress)
{
    return std::string("dojo_sc_intro intro=") + IntroName(intro) + " step=" + IntroStepName(step) + " ms=" + N(ms) +
           " progress=" + N(progress);
}

std::string FormatGone(uint32_t entry, uint32_t guid, int64_t ms)
{
    return "dojo_sc_gone entry=" + N(entry) + " guid=" + N(guid) + " ms=" + std::to_string(ms);
}

std::string FormatDoor(uint32_t entry, uint32_t guid, uint32_t pull, bool closed, uint64_t ms)
{
    return "dojo_sc_door entry=" + N(entry) + " guid=" + N(guid) + " pull=" + N(pull) + " state=" +
           (closed ? "closed" : "open") + " ms=" + (pull ? std::to_string(ms) : std::string("na"));
}

std::string FormatHit(Hit const& h)
{
    return "dojo_sc_hit spell=" + N(h.spell) + " victim=" + N(h.victim) + " role=" + RoleName(h.role) +
           " src=" + N(h.src) + " ms=" + N(h.ms) + " pct=" + Rate(h.pct) + " dist=" + Rate(h.dist);
}

std::string FormatLoot(Boss boss, std::vector<uint32_t> const& items, uint32_t credit)
{
    return std::string("dojo_sc_loot boss=") + BossName(boss) + " items=" + Ids(items) + " credit=" + N(credit);
}

std::string FormatGold(uint32_t entry, bool summon, uint32_t copper, std::vector<uint32_t> const& items)
{
    return "dojo_sc_gold entry=" + N(entry) + " summon=" + Bit(summon) + " copper=" + N(copper) +
           " items=" + Ids(items);
}

std::string FormatXp(XpLine const& x)
{
    return "dojo_sc_xp member=" + N(x.member) + " level=" + N(x.level) + " gained=" + N(x.gained) +
           " gained5=" + N(x.gained5) + " dead_kills=" + N(x.deadKills) + " paying_kills=" + N(x.payingKills);
}

std::string FormatReentry(Reentry const& r)
{
    return std::string("dojo_sc_reentry boss=") + BossName(r.boss) + " victim=" + N(r.victim) +
           " role=" + RoleName(r.role) + " hazard=" + HazardName(r.hazard) + " out_ms=" + N(r.outMs) +
           " move=" + r.move;
}

std::string FormatM1(uint32_t entry, uint32_t ms) { return "dojo_sc_m1 entry=" + N(entry) + " ms=" + N(ms); }

std::optional<Boss> KillOf(MechId id)
{
    if (id >= MechId::AzilGrips)
        return Boss::Azil;
    if (id >= MechId::OzrShatters)
        return Boss::Ozruk;
    if (id >= MechId::SlabAir)
        return Boss::Slabhide;
    if (id >= MechId::CorbSubmerges)
        return Boss::Corborus;
    return std::nullopt;
}

std::string FormatOpen(uint32_t instance) { return "dojo_sc_open instance=" + N(instance); }

std::string FormatMech(uint32_t instance, Mech const& mech)
{
    std::string line = "dojo_sc_mech instance=" + N(instance);
    for (std::size_t i = 0; i < MechNames.size(); ++i)
    {
        MechId const id = static_cast<MechId>(i);
        line += std::string(" ") + MechNames[i] + "=";
        if (NaUntilWritten(id) && !mech.written[i])
            line += "na";
        else
            line += IsRate(id) ? Rate(mech.rates[i]) : N(mech.values[i]);
    }
    return line;
}

std::string FormatWipeStim(WipeStim const& w)
{
    return std::string("dojo_sc_stim name=wipe boss=") + BossName(w.boss) + " back_ms=" + N(w.backMs) +
           " back_dist=" + Rate(w.backDist) + " killed=" + Bit(w.killed) +
           " summon_alive_before_max=" + N(w.summonAliveBeforeMax) + " alive_max=" + N(w.aliveMax) +
           " walls_open_ms=" + (w.boss == Boss::Slabhide ? N(w.wallsOpenMs) : std::string("na")) +
           " walls_closed_at_wipe=" + (w.boss == Boss::Slabhide ? Bit(w.wallsClosedAtWipe) : std::string("na"));
}

std::string FormatQuickKillStim(Boss boss, uint32_t killMs, std::vector<uint32_t> const& aurasLeft,
                                std::vector<uint32_t> const& casters)
{
    return std::string("dojo_sc_stim name=quickkill boss=") + BossName(boss) + " kill_ms=" + N(killMs) +
           " auras_left=" + Ids(aurasLeft) + " casters=" + Ids(casters);
}

std::string FormatRestartStim(RestartStim const& r)
{
    bool const read = r.point == Intro::Corborus && r.plannedPathYd.has_value();  // M5's planned path (r1 M-5)
    return std::string("dojo_sc_stim name=restart point=") + IntroName(r.point) + " boss_dist=" + Rate(r.bossDist) +
           " attackable=" + Bit(r.attackable) + " door_open=" + Bit(r.doorOpen) +
           " planned_path_yd=" + (read ? Rate(*r.plannedPathYd) : std::string("na")) +
           " near_millhouse=" + (read ? Bit(r.nearMillhouse) : std::string("na"));
}

std::string FormatSoftlockStim(bool inBox, bool slabMovedBefore, uint32_t progressMax, bool cleared, bool orderOk)
{
    return "dojo_sc_stim name=softlock in_box=" + Bit(inBox) + " slab_moved_before=" + Bit(slabMovedBefore) +
           " progress_max=" + N(progressMax) + " cleared=" + Bit(cleared) + " order_ok=" + Bit(orderOk);
}

std::string FormatAzilWipeStim(AzilWipeStim const& w)
{
    return "dojo_sc_stim name=azil-wipe into_p2_ms=" + N(w.intoP2Ms) + " followers_at_wipe=" + N(w.followersAtWipe) +
           " followers_gone_ms=" + N(w.followersGoneMs) +
           " back_ms=" + N(w.backMs) + " back_dist=" + Rate(w.backDist) + " attackable=" + Bit(w.attackable) +
           " killed=" + Bit(w.killed) + " fixture_max_hp=" + N(w.fixtureMaxHp) +
           " fixture_min_hp=" + N(w.fixtureMinHp) + " fixture_died=" + Bit(w.fixtureDied) +
           " evades=" + OrNa(w.evades);
}

std::string FormatAzilEvadeStim(AzilEvadeStim const& e)
{
    return "dojo_sc_stim name=azil-evade evades=" + OrNa(e.evades) + " fixture_alive=" + Bit(e.fixtureAlive) +
           " back_ms=" + N(e.backMs) + " back_dist=" + Rate(e.backDist) + " attackable=" + Bit(e.attackable) +
           " back_full=" + Bit(e.backFull);
}

std::string FormatTeleportStim(uint32_t members, uint32_t inRoom, uint32_t lastMs, float pathYd, float straightYd)
{
    return "dojo_sc_stim name=teleport members=" + N(members) + " in_room=" + N(inRoom) + " last_ms=" + N(lastMs) +
           " path_yd=" + Rate(pathYd) + " straight_yd=" + Rate(straightYd);
}

std::string FormatStep(std::string_view stimulus, std::string_view step, bool ok, bool forced)
{
    return "dojo_sc_step name=" + std::string(stimulus) + " step=" + std::string(step) +
           " result=" + (ok ? "ok" : "timeout") + " forced=" + Bit(forced);
}
}  // namespace Dojo::Stonecore
