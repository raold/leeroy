// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTjs.h"

#include "DojoDungeon.h"

#include <algorithm>
#include <array>
#include <cmath>

namespace Dojo::Tjs
{
namespace
{
using Dungeon::Bit;
using Dungeon::Rate;

constexpr std::array<char const*, BossCount> BossNames = { "mari", "lorewalker", "liu", "sha" };
constexpr std::array<char const*, LorewalkerCaseCount> CaseNames = { "suns2", "strife6", "peril-dead",
                                                                     "scroll-decay" };
constexpr std::array<char const*, 3> VariantNames = { "none", "suns", "trial" };
constexpr std::array<char const*, 3> RoleNames = { "tank", "healer", "dps" };
constexpr std::array<char const*, 4> BandNames = { "wading", "lower", "dry", "unknown" };
constexpr std::array<char const*, 5> PullEndNames = { "kill", "wipe", "reset", "lost", "unknown" };
constexpr std::array<char const*, 5> EvadeNames = { "no_hostiles", "boundary", "sequence", "no_path", "other" };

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
}  // namespace

char const* BossName(Boss boss) { return BossNames[static_cast<std::size_t>(boss)]; }

std::optional<Boss> BossFromName(std::string_view name)
{
    for (std::size_t i = 0; i < BossCount; ++i)
        if (name == BossNames[i])
            return static_cast<Boss>(i);
    return std::nullopt;
}

char const* VariantName(Variant variant) { return VariantNames[static_cast<std::size_t>(variant)]; }

std::optional<Variant> VariantFromName(std::string_view name)
{
    for (std::size_t i = 0; i < VariantNames.size(); ++i)
        if (name == VariantNames[i])
            return static_cast<Variant>(i);
    return std::nullopt;
}

char const* RoleName(Role role) { return RoleNames[static_cast<std::size_t>(role)]; }

char const* FloorBandName(FloorBand band) { return BandNames[static_cast<std::size_t>(band)]; }

std::string FormatFight(FightLine const& line, Variant variant)
{
    return std::string("dojo_tjs_fight boss=") + BossName(line.boss) + " pull=" + N(line.pull) +
           " result=" + (line.kill ? "kill" : "wipe") + " ms=" + std::to_string(line.ms) +
           " tank_loss_pct_s=" + Rate(line.tankLossPctPerSecond) + " variant=" + VariantName(variant);
}

std::string FormatEnd(EndLine const& line)
{
    return "dojo_tjs_end instance=" + N(line.instance) + " pull=" + N(line.pull) + " boss=" + BossName(line.boss) +
           " result=" + PullEndNames[static_cast<std::size_t>(line.result)] + " ms=" + std::to_string(line.ms) +
           " boss_pct=" + (line.bossPct ? Rate(*line.bossPct) : "na") +
           " alive=" + (line.alive ? N(*line.alive) : "na") +
           " home_yd=" + (line.homeYards ? Rate(*line.homeYards) : "na") + " evade=" +
           (line.evade ? EvadeNames[std::min<std::size_t>(*line.evade, EvadeNames.size() - 1)] : "none");
}

std::string FormatHit(Hit const& h)
{
    return "dojo_tjs_hit spell=" + N(h.spell) + " victim=" + N(h.victim) + " role=" + RoleName(h.role) +
           " src=" + N(h.src) + " ms=" + N(h.ms) + " floor_band=" + FloorBandName(h.band) + " pct=" + Rate(h.pct);
}

std::string FormatXp(XpLine const& x)
{
    return "dojo_tjs_xp member=" + N(x.member) + " level=" + N(x.level) + " gained=" + N(x.gained) +
           " needed=" + N(x.needed) + " lib_elites_killed=" + N(x.libElitesKilled) +
           " variant=" + VariantName(x.variant) + " gained5=" + N(x.gained5) + " dead_kills=" + N(x.deadKills) +
           " paying_kills=" + N(x.payingKills);
}

std::optional<double> Gained5(uint32_t amount, double xpRate)
{
    if (!std::isfinite(xpRate) || xpRate <= 0.0)
        return std::nullopt;
    return amount * FiveMemberRate / xpRate;
}

std::string FormatOpen(uint32_t instance, Variant forced)
{
    return "dojo_tjs_open instance=" + N(instance) + " forced=" + VariantName(forced);
}

std::string FormatMech(uint32_t instance, Mech const& mech)
{
    std::string line = "dojo_tjs_mech instance=" + N(instance);
    for (std::size_t i = 0; i < MechNames.size(); ++i)
    {
        MechId const id = static_cast<MechId>(i);
        line += std::string(" ") + MechNames[i] + "=";
        if (id == MechId::Variant)
            line += VariantName(mech.variant);
        else if (KillOnly(id) && !mech.written[i])
            line += "na";
        else
            line += IsRate(id) ? Rate(mech.rates[i]) : N(mech.values[i]);
    }
    return line;
}

char const* LorewalkerCaseName(LorewalkerCase lorewalkerCase)
{
    return CaseNames[static_cast<std::size_t>(lorewalkerCase)];
}

std::optional<LorewalkerCase> LorewalkerCaseFromName(std::string_view name)
{
    for (std::size_t i = 0; i < LorewalkerCaseCount; ++i)
        if (name == CaseNames[i])
            return static_cast<LorewalkerCase>(i);
    return std::nullopt;
}

char const* ScrollPathName(ScrollPath path)
{
    switch (path)
    {
        case ScrollPath::Object: return "object";
        case ScrollPath::SpawnId: return "spawn_id";
        case ScrollPath::None: break;
    }
    return "none";
}

std::string FormatWipeStim(bool phase3, uint32_t summonsLeft, uint32_t liuBackMs, bool phase2Again)
{
    return "dojo_tjs_stim name=wipe phase3=" + Bit(phase3) + " summons_left=" + N(summonsLeft) +
           " liu_back_ms=" + N(liuBackMs) + " phase2_again=" + Bit(phase2Again);
}

std::string FormatQuickKillStim(Boss boss, uint32_t killMs, std::vector<uint32_t> const& aurasLeft,
                                std::vector<uint32_t> const& casters)
{
    return std::string("dojo_tjs_stim name=quickkill boss=") + BossName(boss) + " kill_ms=" + N(killMs) +
           " auras_left=" + Ids(aurasLeft) + " casters=" + Ids(casters);
}

std::string FormatLorewalkerWipeStim(LorewalkerWipe const& w)
{
    std::string line = std::string("dojo_tjs_stim name=lorewalker-wipe case=") + LorewalkerCaseName(w.lorewalkerCase) +
                       " variant=" + (w.trial ? "trial" : "suns") + " scroll_back_ms=" + N(w.scrollBackMs) +
                       " scroll_path=" + ScrollPathName(w.scrollPath) + " scroll_backs=" + N(w.scrollBacks) +
                       " foes_left=" + N(w.foesLeft) + " foes_gone_ms=" + N(w.foesGoneMs) +
                       " suns_next=" + N(w.sunsNext) + " done_at_death=" + N(w.doneAtDeath) +
                       " next_done=" + Bit(w.nextDone);
    if (w.lorewalkerCase == LorewalkerCase::ScrollDecay)
        line += " scroll_dead_s=" + N(w.scrollDeadS) + " scroll_looted=" + Bit(w.scrollLooted) +
                " story_again=" + Bit(w.storyAgain);
    return line;
}

std::string FormatS7aStim(uint32_t stack10Ms, uint32_t ultimateMs, uint32_t intensityAfter, uint32_t ultimateCasts,
                          bool ultimateAura, std::optional<bool> intensityOn, uint32_t blowsLanded,
                          std::optional<uint32_t> sinceBlowMs)
{
    return "dojo_tjs_stim name=s7 s7_part=a stack10_ms=" + N(stack10Ms) + " ultimate_ms=" + N(ultimateMs) +
           " intensity_after=" + N(intensityAfter) + " ultimate_casts=" + N(ultimateCasts) +
           " ultimate_aura=" + Bit(ultimateAura) + " intensity_on=" + (intensityOn ? Bit(*intensityOn) : "na") +
           " blows_landed=" + N(blowsLanded) + " since_blow_ms=" + (sinceBlowMs ? N(*sinceBlowMs) : "na");
}

std::string FormatS7bStim(uint32_t releaseHeals, uint32_t figmentDeadMs)
{
    return "dojo_tjs_stim name=s7 s7_part=b release_heals=" + N(releaseHeals) + " figment_dead_ms=" + N(figmentDeadMs);
}

std::string FormatRestartStim(uint32_t killsSaved, bool twinOpen, bool exitsOpen, uint32_t liuMs)
{
    return "dojo_tjs_stim name=restart kills_saved=" + N(killsSaved) + " twin_open=" + Bit(twinOpen) +
           " exits_open=" + Bit(exitsOpen) + " liu_ms=" + N(liuMs);
}

std::string FormatBoundsStim(uint32_t living, uint32_t figmentsMade, bool held, std::optional<uint32_t> backMs,
                             std::optional<uint32_t> fightsMs, std::string_view reason)
{
    return "dojo_tjs_stim name=bounds living=" + N(living) + " figments_made=" + N(figmentsMade) + " held=" +
           Bit(held) + " back_ms=" + (backMs ? N(*backMs) : "na") + " fights_ms=" + (fightsMs ? N(*fightsMs) : "na") +
           " reason=" + std::string(reason);
}

std::string FormatFigmentsStim(uint32_t living, uint32_t figmentsMade, uint32_t killedBeforeMs,
                               uint32_t touchApplications, uint32_t touchHoldersMax)
{
    return "dojo_tjs_stim name=figments living=" + N(living) + " figments_made=" + N(figmentsMade) +
           " killed_before_ms=" + N(killedBeforeMs) + " touch_applications=" + N(touchApplications) +
           " touch_holders_max=" + N(touchHoldersMax);
}

std::string FormatEntranceStim(bool arrived, float arrivalDist, uint32_t bots, uint32_t botsMsMax, float exitDist,
                               bool refused79)
{
    return "dojo_tjs_stim name=entrance arrived=" + Bit(arrived) + " arrival_dist=" + Rate(arrivalDist) +
           " bots=" + N(bots) + " bots_ms_max=" + N(botsMsMax) + " exit_dist=" + Rate(exitDist) +
           " refused79=" + Bit(refused79);
}
}  // namespace Dojo::Tjs
