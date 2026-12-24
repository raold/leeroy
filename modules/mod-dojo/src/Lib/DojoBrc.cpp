// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoBrc.h"

#include <algorithm>
#include <iterator>
#include <tuple>

namespace Dojo::Brc
{
namespace
{
constexpr std::array<char const*, BossCount> BossNames = { "romogg", "corla", "karsh", "beauty", "obsidius" };
constexpr uint64_t FlickerWindowMs = 10000;
// A zealot's beam feeds it every 0.4 s while nobody stands in it; a gap this long means somebody held it meanwhile.
constexpr uint64_t StretchGapMs = 1000;

using Dungeon::Bit;
using Dungeon::Rate;
using Dungeon::WholeSeconds;

bool GoStuck(Plan from, Plan to)
{
    return (from == Plan::Go && to == Plan::Stuck) || (from == Plan::Stuck && to == Plan::Go);
}

template <typename T>
std::string OrNone(std::optional<T> const& value)
{
    return value ? std::to_string(*value) : std::string("-1");
}

char const* EndCause(ChainLine const& line)
{
    if (line.end == ChainEnd::Death)
        return "killed";
    if (line.end == ChainEnd::Pull)
        return "other";
    return line.channelCause == ChannelCause::Expired       ? "channel_end"
           : line.channelCause == ChannelCause::Interrupted ? "interrupted"
                                                            : "other";
}

// From a chain's up time to a moment in game time; none stays none.
std::optional<uint64_t> Since(std::optional<uint64_t> const& at, uint64_t upMs)
{
    if (!at)
        return std::nullopt;
    return *at > upMs ? *at - upMs : 0;
}

std::optional<uint32_t> Read(bool snapped, uint32_t value)
{
    return snapped ? std::optional<uint32_t>(value) : std::nullopt;
}
}  // namespace

char const* BossName(Boss boss) { return BossNames[static_cast<std::size_t>(boss)]; }

std::optional<Boss> BossFromName(std::string_view name)
{
    for (std::size_t i = 0; i < BossCount; ++i)
        if (name == BossNames[i])
            return static_cast<Boss>(i);
    return std::nullopt;
}

std::string FormatFight(FightLine const& line)
{
    return std::string("dojo_brc_fight boss=") + BossName(line.boss) + " pull=" + std::to_string(line.pull) +
           " result=" + (line.kill ? "kill" : "wipe") + " ms=" + std::to_string(line.ms) +
           " tank_loss_pct_s=" + Rate(line.tankLossPctPerSecond);
}

std::string FormatMech(uint32_t instance, Mech const& mech, bool /*plansShared*/)
{
    std::string out = "dojo_brc_mech instance=" + std::to_string(instance);
    for (std::size_t i = 0; i < MechNames.size(); ++i)
        out += std::string(" ") + MechNames[i] + "=" + std::to_string(mech.values[i]);
    return out;
}

std::string FormatPool(PoolLine const& line)
{
    std::string entries;
    for (uint32_t entry : line.entries)
        entries += (entries.empty() ? "" : ",") + std::to_string(entry);
    return "dojo_brc_pool instance=" + std::to_string(line.instance) + " pool=" + std::to_string(line.pool) +
           " spawned=" + std::to_string(line.spawned) +
           " limit=" + std::to_string(line.limit) + " entries=" + entries;
}

std::string FormatFlat(uint32_t spell, int32_t amount)
{
    return "dojo_brc_flat spell=" + std::to_string(spell) + " amount=" + std::to_string(amount);
}

std::string FormatWipeStim(bool restart, bool obsidiusAttackable, bool engaged, uint32_t /*forced*/)
{
    return std::string("dojo_brc_stim name=") + (restart ? "restart" : "wipe") +
           " obsidius_attackable=" + Bit(obsidiusAttackable) + " engaged=" + Bit(engaged);
}

std::string FormatQuickKillStim(Boss boss, uint32_t aurasLeft)
{
    return std::string("dojo_brc_stim name=quickkill boss=") + BossName(boss) + " auras_left=" + std::to_string(aurasLeft);
}

std::string FormatPuppyStim(bool beautyOut, uint32_t pulls)
{
    return "dojo_brc_stim name=puppy beauty_out=" + Bit(beautyOut) + " pulls=" + std::to_string(pulls);
}

std::string FormatXpStim(uint32_t level, uint32_t gained, uint32_t needed, uint32_t /*deadKills*/)
{
    return "dojo_brc_stim name=xp level=" + std::to_string(level) + " gained=" + std::to_string(gained) +
           " needed=" + std::to_string(needed);
}

std::string FormatRomogg(RomoggLine const& line)
{
    return "dojo_brc_romogg instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " result=" + (line.kill ? "kill" : "wipe") + " ms=" + std::to_string(line.ms) +
           " clock=" + (line.clockExact ? "cfh" : "tick") + " helpers=" + std::to_string(line.helpers) +
           " helpers_fighting=" + std::to_string(line.helpersFighting) + " chains=" + std::to_string(line.chains) +
           " chains_killed=" + std::to_string(line.chainsKilled) + " skull_begun=" + std::to_string(line.skullBegun) +
           " skull_landed=" + std::to_string(line.skullLanded) + " skull_hits=" + std::to_string(line.skullHits) +
           " chain_bots=" + OrNone(line.chainBots) + " run_bots=" + OrNone(line.runBots) +
           " stuck_bots=" + OrNone(line.stuckBots);
}

std::string FormatChain(ChainLine const& line)
{
    char const* const end = line.end == ChainEnd::Death ? "death" : line.end == ChainEnd::Channel ? "channel" : "pull";
    char const* const anchor =
        line.anchor == ChainAnchor::Aura ? "aura" : line.anchor == ChainAnchor::Scan ? "scan" : "late";
    return "dojo_brc_chain instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " chain=" + std::to_string(line.chain) + " up_ms=" + std::to_string(line.upMs) +
           " end_ms=" + std::to_string(line.endMs) + " killed=" + Bit(line.end == ChainEnd::Death) + " end=" + end +
           " anchor=" + anchor + " dps_alive=" + (line.dpsAlive ? std::to_string(*line.dpsAlive) : std::string("-1")) +
           " dps_hit=" + std::to_string(line.dpsHit) + " tank_hit=" + Bit(line.tankHit) +
           " heal_hit=" + Bit(line.healHit) + " dmg_d=" + std::to_string(line.dmgDps) +
           " dmg_t=" + std::to_string(line.dmgTank) + " dmg_h=" + std::to_string(line.dmgHealer) +
           " end_cause=" + EndCause(line) + " first_d_ms=" + OrNone(line.firstDpsMs) +
           " first_t_ms=" + OrNone(line.firstTankMs) + " first_h_ms=" + OrNone(line.firstHealerMs) +
           " on_chain=" + OrNone(line.onChain) + " melee_far=" + OrNone(line.meleeFar) + " no_los=" + OrNone(line.noLos) +
           " heal_breaks=" + OrNone(line.healBreaks) + " ranged_on_chain=" + std::to_string(line.rangedOnChain) +
           " burst_on_chain=" + std::to_string(line.burstOnChain);
}

std::string FormatSkull(SkullLine const& line)
{
    return "dojo_brc_skull instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " cast=" + std::to_string(line.cast) + " at_ms=" + std::to_string(line.atMs) +
           " chains_up=" + std::to_string(line.chainsUp) + " alive=" + std::to_string(line.alive) +
           " in_reach=" + std::to_string(line.inReach) + " rooted_in_reach=" + std::to_string(line.rootedInReach) +
           " in_danger=" + std::to_string(line.inDanger);
}

uint32_t FiledUnder(uint32_t entry, std::optional<uint32_t> owner)
{
    return owner ? *owner : entry;
}

namespace
{
std::string BlowText(BlowKind kind, uint32_t spell)
{
    switch (kind)
    {
        case BlowKind::Melee:
            return "melee";
        case BlowKind::Spell:
            return "spell:" + std::to_string(spell);
        case BlowKind::Dot:
            return "dot:" + std::to_string(spell);
        default:
            return "none";
    }
}

std::string FiledText(uint32_t filedUnder)
{
    if (filedUnder == FiledEnvironment)
        return "env";
    if (filedUnder == FiledNobody)
        return "none";
    return filedUnder == 0 ? std::string("player") : std::to_string(filedUnder);
}
}  // namespace

std::string FormatDeath(DeathLine const& line)
{
    char const* const role = line.role == Role::Tank ? "t" : line.role == Role::Healer ? "h" : "d";
    std::string taken;
    for (auto const& [source, damage] : line.taken)
        taken += (taken.empty() ? "" : ",") + source + "=" + std::to_string(damage);
    if (line.takenOther > 0)
        taken += (taken.empty() ? "" : ",") + std::string("other=") + std::to_string(line.takenOther);
    return "dojo_brc_death instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " boss=" + (line.boss ? BossName(*line.boss) : "none") +
           " at_ms=" + (line.atMs ? std::to_string(*line.atMs) : std::string("-1")) +
           " player=" + std::to_string(line.player) + " role=" + role +
           " killer=" + (line.killer ? FiledText(*line.killer) : std::string("none")) +
           " blow=" + BlowText(line.blow, line.blowSpell) + " blow_dmg=" + std::to_string(line.blowDamage) +
           " overkill=" + std::to_string(line.overkill) + " taken5=" + (taken.empty() ? std::string("none") : taken) +
           " heal5=" + std::to_string(line.heal5) + " alive=" + std::to_string(line.alive);
}

bool CountsLaterSpell(uint32_t spell)
{
    return spell == Id::MagmaBlast || spell == Id::BerserkerCharge || spell == Id::PupBreath || spell == Id::HeatWave;
}

bool CountsMemberAura(uint32_t spell)
{
    return spell == Id::TerrifyingRoar || spell == Id::CrepuscularVeil;
}

std::optional<Stage> StageAt(std::vector<StageStart> const& /*starts*/, Spot const& /*arrival*/) { return std::nullopt; }
bool AtPost(Spot const& /*member*/, Spot const& /*zealot*/, Spot const& /*source*/) { return false; }
std::string FormatState(StateLine const& /*line*/) { return {}; }
std::string FormatEnd(EndLine const& /*line*/) { return {}; }
std::string FormatTrash(TrashLine const& /*line*/) { return {}; }
std::string FormatFollow(uint32_t /*instance*/, FollowNow const& /*now*/, FollowResult /*result*/) { return {}; }
FollowResult FollowWatch::See(FollowNow const& /*now*/) { return result; }

std::string FormatSkullHit(SkullHitLine const& line)
{
    char const* const role = line.role == Role::Tank ? "t" : line.role == Role::Healer ? "h" : "d";
    char const* const plan = !line.plan                        ? "none"
                             : *line.plan == Plan::Stay       ? "stay"
                             : *line.plan == Plan::Go         ? "go"
                             : *line.plan == Plan::NoPath     ? "no_path"
                             : *line.plan == Plan::Unsearched ? "unsearched"
                                                               : "stuck";
    return "dojo_brc_skull_hit instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " cast=" + std::to_string(line.cast) + " player=" + std::to_string(line.player) + " role=" + role +
           " yd=" + Rate(line.yards) + " rooted=" + Bit(line.rooted) + " plan=" + plan +
           " raw_dmg=" + std::to_string(line.rawDamage) + " hp=" + std::to_string(line.health) +
           " max_hp=" + std::to_string(line.maxHealth) +
           " free_ms=" + (line.freeMs ? std::to_string(*line.freeMs) : std::string("-1")) +
           " yd_at_free=" + (line.ydAtFree ? Rate(*line.ydAtFree) : std::string("-1"));
}

std::string FormatSkullLanded(SkullLandedLine const& line)
{
    return "dojo_brc_skull_landed instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " cast=" + std::to_string(line.cast) + " at_ms=" + std::to_string(line.atMs) +
           " alive=" + std::to_string(line.alive) + " in_reach=" + std::to_string(line.inReach) +
           " rooted_in_reach=" + std::to_string(line.rootedInReach) + " free_out=" + std::to_string(line.freeOut) +
           " rooted_out=" + std::to_string(line.rootedOut) + " hits=" + std::to_string(line.hits) +
           " killed=" + std::to_string(line.killed) + " killed_t=" + std::to_string(line.killedTank) +
           " killed_h=" + std::to_string(line.killedHealer) + " killed_d=" + std::to_string(line.killedDps) +
           " died_in_cast=" + std::to_string(line.diedInCast);
}

void Flicker::Note(uint64_t bot, uint8_t kind, Plan from, Plan to, uint64_t nowMs)
{
    if (!GoStuck(from, to))
        return;
    std::deque<uint64_t>& times = recent[{ bot, kind }];
    times.push_back(nowMs);
    while (!times.empty() && times.front() + FlickerWindowMs <= nowMs)
        times.pop_front();
    if (times.size() > most)
        most = static_cast<uint32_t>(times.size());
}

void Flicker::Clear()
{
    recent.clear();
    most = 0;
}

std::vector<std::string> Run::Tick(std::array<uint8_t, BossCount> const& states, uint32_t razArea, bool stallBesideRaz,
                                   uint64_t nowMs)
{
    std::vector<std::string> lines;
    for (auto const& [boss, event] : watch.Observe(states))
    {
        if (event == BossEvent::Engage)
        {
            pulls.Engage(boss, nowMs);
            openSince[static_cast<std::size_t>(boss)] = nowMs;
            engageOrder[static_cast<std::size_t>(boss)] = ++engages;
            ++pullsSeen[static_cast<std::size_t>(boss)];
            Later(boss) = LaterPull{};
            switch (boss)
            {
                case Boss::Romogg:
                    chainsUp.clear();
                    chainsDead.clear();
                    romoggOpen = true;
                    ++romoggPulls;
                    if (!romogg.clock)
                        romogg.clock = nowMs;  // no Call for Help began it: the tick's, up to a second late
                    break;
                case Boss::Corla:
                    kicks = 0;
                    beamHits = 0;
                    corlaFighting = true;
                    break;
                case Boss::Karsh:
                    karshArmour = 0;
                    karshStacks = 0;
                    break;
                case Boss::Obsidius:
                    transformations = 0;
                    if (!obsidiusEngaged)
                    {
                        obsidiusEngaged = true;
                        mech.Raise(MechId::WardensDeadAtEngage, static_cast<uint32_t>(wardensDead.size()));
                        mech.Flag(MechId::RazArea2, razArea == Id::RazAreaObsidius);
                    }
                    break;
                default:
                    break;
            }
            continue;
        }
        if (std::optional<FightLine> line = pulls.End(boss, event == BossEvent::Kill, nowMs))
        {
            lines.push_back(FormatFight(*line));
            if (boss == Boss::Romogg)
            {
                std::vector<std::string> const romoggLines = RomoggEnded(*line, nowMs);
                lines.insert(lines.end(), romoggLines.begin(), romoggLines.end());
            }
            if (Open(boss))
            {
                std::vector<std::string> const laterLines = LaterLines(boss, line->pull);
                lines.insert(lines.end(), laterLines.begin(), laterLines.end());
            }
        }
        if (event == BossEvent::Kill)
            KeepKillPull(boss);
        openSince[static_cast<std::size_t>(boss)].reset();
        if (boss == Boss::Corla)
        {
            StopClocks(nowMs);
            corlaFighting = false;
        }
    }
    if (stallBesideRaz)
        mech.Add(MechId::RazStallNear);
    return lines;
}

std::vector<std::string> Run::Arrived(std::vector<StageStart> const& /*starts*/, Spot const& /*arrival*/) { return {}; }
std::vector<std::string> Run::See(Boss /*boss*/, PullNow const& /*now*/, uint64_t /*nowMs*/, At /*at*/) { return {}; }
void Run::BossFights(Boss /*boss*/, uint64_t /*nowMs*/) { }
void Run::TrashFights(uint64_t /*guid*/, uint64_t /*spawn*/, uint32_t /*entry*/, uint64_t /*nowMs*/) { }
void Run::TrashHit(uint64_t /*guid*/, uint64_t /*nowMs*/) { }
void Run::TrashStanding(std::set<uint64_t> const& /*fighting*/) { }
void Run::TrashDied(uint64_t /*guid*/, uint64_t /*nowMs*/) { }
void Run::PaidKill(uint64_t /*victim*/, std::set<uint64_t> const& /*alive*/) { }

void Run::TankDamage(uint32_t damage, uint32_t health, uint32_t maxHealth)
{
    uint32_t const loss = std::min(damage, health);
    for (std::size_t i = 0; i < BossCount; ++i)
        pulls.TankLoss(static_cast<Boss>(i), loss, maxHealth);
}

// A boss's kill pull: its own counters become the run's.
void Run::KeepKillPull(Boss boss)
{
    switch (boss)
    {
        case Boss::Corla:
            mech.Raise(MechId::DarkCommandInterrupts, kicks);
            mech.Raise(MechId::BeamOnPlayer, beamHits);
            break;
        case Boss::Karsh:
            mech.Raise(MechId::KarshArmour, karshArmour);
            mech.Raise(MechId::KarshStacksMax, karshStacks);
            break;
        case Boss::Obsidius:
            mech.Flag(MechId::Obsidius69, transformations >= 1);
            mech.Flag(MechId::Obsidius34, transformations >= 2);
            break;
        default:
            break;
    }
}

void Run::Cast(uint32_t casterEntry, uint32_t spell, uint64_t nowMs)
{
    if (casterEntry == Id::Romogg && spell == Id::Skullcracker)
        mech.Add(MechId::SkullCasts);
    else if (casterEntry == Id::Obsidius && spell == Id::Transformation)
    {
        ++transformations;
        if (Open(Boss::Obsidius))
            Later(Boss::Obsidius).transformedAt.push_back(nowMs);
    }
}

namespace
{
std::size_t RoleSlot(Role role)
{
    return role == Role::Tank ? 0 : role == Role::Healer ? 1 : 2;
}

char RoleLetter(std::optional<Role> role)
{
    return !role ? '-' : *role == Role::Tank ? 't' : *role == Role::Healer ? 'h' : 'd';
}
}  // namespace

void Run::LaterSpellHit(uint32_t spell, uint64_t caster, Role role, uint64_t victim, uint32_t rawDamage)
{
    if (Open(Boss::Beauty))
    {
        LaterPull& hers = Later(Boss::Beauty);
        if (spell == Id::MagmaBlast && victim != caster)
            ++hers.splashHits;
        else if (spell == Id::BerserkerCharge)
            ++hers.charges[RoleSlot(role)];
        else if (spell == Id::PupBreath && role == Role::Tank)
            hers.breathTankRaw += rawDamage;
    }
    if (Open(Boss::Karsh) && spell == Id::HeatWave)
    {
        LaterPull& his = Later(Boss::Karsh);
        ++his.heatWaveHits;
        if (role != Role::Tank)
            ++his.heatWaveNonTank;
    }
}

void Run::MemberAura(uint32_t spell, Role role, uint32_t stacks)
{
    if (Open(Boss::Beauty) && spell == Id::TerrifyingRoar)
    {
        LaterPull& hers = Later(Boss::Beauty);
        ++hers.roarFears;
        if (role == Role::Tank)
            ++hers.roarFearsTank;
    }
    if (Open(Boss::Obsidius) && spell == Id::CrepuscularVeil)
    {
        // 76190 procs the Veil on every landed hit of a shadow, so each application or stack is one
        LaterPull& his = Later(Boss::Obsidius);
        his.veilMax[RoleSlot(role)] = std::max(his.veilMax[RoleSlot(role)], stacks);
        ++his.shadowMelee;
    }
}

void Run::ShadowStruck(uint64_t attacker, uint64_t shadow, Role role, uint64_t nowMs)
{
    if (!Open(Boss::Obsidius))
        return;
    if (nowMs != struckMs)
    {
        struckMs = nowMs;
        struckNow.clear();
    }
    if (struckNow.emplace(attacker, shadow).second)
        ++Later(Boss::Obsidius).twitchy[RoleSlot(role)];
}

void Run::ShadowVictims(std::vector<std::optional<Role>> const& victims, uint64_t nowMs)
{
    if (!Open(Boss::Obsidius))
        return;
    LaterPull& later = Later(Boss::Obsidius);
    std::string read;
    bool anyone = false;
    for (std::optional<Role> const& victim : victims)
    {
        read += (read.empty() ? "" : ",") + std::string(1, RoleLetter(victim));
        anyone = anyone || victim.has_value();
    }
    if (read.empty())
        read = "none";  // no live shadow in reach
    std::size_t const reads = std::min(later.transformedAt.size(), ShadowTransformations) + 1;
    if (later.shadowReads.size() < reads)
        later.shadowReads.resize(reads);
    if (!later.shadowReads[0] && anyone)
        later.shadowReads[0] = read;
    for (std::size_t i = 1; i < reads; ++i)
        if (!later.shadowReads[i] && nowMs >= later.transformedAt[i - 1] + ShadowReadMs)
            later.shadowReads[i] = read;
}

std::vector<std::string> Run::LaterLines(Boss boss, uint32_t pull) const
{
    LaterPull const& later = laterPulls[static_cast<std::size_t>(boss)];
    std::string const head = " instance=" + std::to_string(instance) + " pull=" + std::to_string(pull);
    auto const read = [&later](std::size_t i) {
        return i < later.shadowReads.size() && later.shadowReads[i] ? *later.shadowReads[i] : std::string("none");
    };
    switch (boss)
    {
        case Boss::Beauty:
            return { "dojo_brc_beauty" + head + " splash_hits=" + std::to_string(later.splashHits) +
                     " roar_fears=" + std::to_string(later.roarFears) +
                     " roar_fears_t=" + std::to_string(later.roarFearsTank) +
                     " charge_t=" + std::to_string(later.charges[0]) + " charge_h=" + std::to_string(later.charges[1]) +
                     " charge_d=" + std::to_string(later.charges[2]) +
                     " breath_tank_raw=" + std::to_string(later.breathTankRaw) };
        case Boss::Obsidius:
            return { "dojo_brc_obsidius" + head + " twitchy_t=" + std::to_string(later.twitchy[0]) +
                     " twitchy_h=" + std::to_string(later.twitchy[1]) + " twitchy_d=" + std::to_string(later.twitchy[2]) +
                     " veil_max_t=" + std::to_string(later.veilMax[0]) +
                     " veil_max_h=" + std::to_string(later.veilMax[1]) +
                     " veil_max_d=" + std::to_string(later.veilMax[2]) +
                     " shadow_melee=" + std::to_string(later.shadowMelee) + " shadows_engage=" + read(0) +
                     " shadows_t1=" + read(1) + " shadows_t2=" + read(2) };
        case Boss::Karsh:
        {
            std::string stacks;
            for (uint32_t reached : later.reheats)
                stacks += (stacks.empty() ? "" : ",") + std::to_string(reached);
            return { "dojo_brc_karsh" + head + " heatwave_hits=" + std::to_string(later.heatWaveHits) +
                     " heatwave_nontank=" + std::to_string(later.heatWaveNonTank) +
                     " reheat_stacks=" + (stacks.empty() ? std::string("none") : stacks) };
        }
        default:
            return {};
    }
}

void Run::Interrupted(uint32_t casterEntry, uint32_t spell)
{
    if (casterEntry == Id::Corla && spell == Id::DarkCommand)
        ++kicks;
}

std::vector<std::string> Run::SkullHit(uint64_t player, Role role, double yards, bool rooted, uint32_t rawDamage,
                                       uint32_t health, uint32_t maxHealth, uint64_t nowMs)
{
    mech.Add(MechId::SkullHits);
    ++romogg.skullHits;
    romogg.victims.emplace(player, Victim{ role, rooted, yards });
    std::optional<Plan> plan;
    if (auto const known = skullPlans.find(player); known != skullPlans.end())
        plan = known->second;
    std::optional<uint64_t> freeMs;
    std::optional<double> ydAtFree;
    if (auto const free = romogg.freed.find(player); !rooted && free != romogg.freed.end() && nowMs >= free->second.first)
    {
        freeMs = nowMs - free->second.first;
        ydAtFree = free->second.second;
    }
    return { FormatSkullHit({ instance, CurrentRomoggPull(), romogg.skullBegun, player, role, yards, rooted, plan,
                              rawDamage, health, maxHealth, freeMs, ydAtFree }) };
}

void Run::PreHit(uint64_t victim, uint64_t attacker, BlowKind kind, uint32_t spell, uint64_t nowMs)
{
    for (auto it = preHits.begin(); it != preHits.end();)
        it = it->second.ms < nowMs ? preHits.erase(it) : std::next(it);  // an earlier ms's: never taken now
    preHits[{ victim, attacker }] = { kind, spell, nowMs };
}

void Run::Damaged(uint64_t victim, uint64_t attacker, uint32_t filedUnder, uint32_t damage, uint32_t health,
                  uint64_t nowMs)
{
    BlowKind kind = BlowKind::None;
    uint32_t spell = 0;
    // The tag stays for the rest of its ms, so a two-school melee hit's second part takes it too; the next PreHit
    // sweeps it, and the member's death clears its own.
    if (auto const hook = preHits.find({ victim, attacker }); hook != preHits.end() && hook->second.ms == nowMs)
    {
        kind = hook->second.kind;
        spell = hook->second.spell;
    }
    Ledger& ledger = ledgers[victim];
    ledger.hits.push_back({ nowMs, FiledText(filedUnder) + "/" + BlowText(kind, spell), damage });
    while (!ledger.hits.empty() && ledger.hits.front().ms + DeathWindowMs < nowMs)
        ledger.hits.pop_front();
    ledger.blow = kind;
    ledger.blowSpell = spell;
    ledger.blowDamage = damage;
    ledger.overkill = damage > health ? damage - health : 0;
}

void Run::HealLanded(uint64_t member, uint64_t healer)
{
    preHits.erase({ member, healer });
}

void Run::Healed(uint64_t player, uint32_t amount, uint64_t nowMs)
{
    if (amount == 0)
        return;
    Ledger& ledger = ledgers[player];
    ledger.heals.emplace_back(nowMs, amount);
    while (!ledger.heals.empty() && ledger.heals.front().first + DeathWindowMs < nowMs)
        ledger.heals.pop_front();
}

std::vector<std::string> Run::MemberDied(uint64_t player, Role role, std::optional<uint32_t> killer, uint32_t alive,
                                         uint64_t nowMs)
{
    Ledger const ledger = ledgers[player];
    ledgers.erase(player);
    for (auto it = preHits.begin(); it != preHits.end();)
        it = it->first.first == player ? preHits.erase(it) : std::next(it);
    std::map<std::string, uint64_t> bySource;
    for (Landed const& hit : ledger.hits)
        if (hit.ms + DeathWindowMs >= nowMs && hit.ms <= nowMs)
            bySource[hit.source] += hit.damage;
    std::vector<std::pair<std::string, uint64_t>> taken(bySource.begin(), bySource.end());
    std::stable_sort(taken.begin(), taken.end(), [](auto const& a, auto const& b) { return a.second > b.second; });
    uint64_t other = 0;
    for (std::size_t i = DeathTopSources; i < taken.size(); ++i)
        other += taken[i].second;
    if (taken.size() > DeathTopSources)
        taken.resize(DeathTopSources);
    uint64_t healed = 0;
    for (auto const& [ms, amount] : ledger.heals)
        if (ms + DeathWindowMs >= nowMs && ms <= nowMs)
            healed += amount;
    DeathLine line{ instance, 0, std::nullopt, std::nullopt, player, role, killer, ledger.blow, ledger.blowSpell,
                    ledger.blowDamage, ledger.overkill, std::move(taken), other, healed, alive };
    if (std::optional<Boss> const open = LastOpen())
    {
        std::size_t const at = static_cast<std::size_t>(*open);
        line.pull = pullsSeen[at];
        line.boss = open;
        line.atMs = nowMs >= *openSince[at] ? nowMs - *openSince[at] : 0;
    }
    return { FormatDeath(line) };
}

void Run::RootDropped(uint64_t player, double yards, uint64_t nowMs, bool byDeath)
{
    if (romoggOpen && !byDeath)
        romogg.freed[player] = { nowMs, yards };
}

std::optional<Boss> Run::LastOpen() const
{
    std::optional<Boss> last;
    for (std::size_t i = 0; i < BossCount; ++i)
        if (openSince[i] && (!last || engageOrder[i] > engageOrder[static_cast<std::size_t>(*last)]))
            last = static_cast<Boss>(i);
    return last;
}

Run::Chain& Run::RomoggChain(uint64_t chain, uint64_t nowMs, ChainAnchor anchor, std::optional<uint32_t> dpsAlive)
{
    auto const known = romogg.chains.find(chain);
    if (known != romogg.chains.end())
        return known->second;
    Chain made{};
    made.number = static_cast<uint32_t>(romogg.chains.size()) + 1;
    made.upMs = nowMs;
    made.anchor = anchor;
    made.dpsAlive = dpsAlive;
    return romogg.chains.emplace(chain, std::move(made)).first->second;
}

void Run::ChainUp(uint64_t chain, uint64_t nowMs, uint32_t dpsAlive, bool exact)
{
    chainsUp.insert(chain);
    RomoggChain(chain, nowMs, exact ? ChainAnchor::Aura : ChainAnchor::Scan, dpsAlive);
}

void Run::ChainChannelEnded(uint64_t chain, uint64_t nowMs, ChannelCause cause, CutBy /*cutBy*/, uint32_t /*cutSpell*/)
{
    if (auto const known = romogg.chains.find(chain); known != romogg.chains.end() && !known->second.channelEndMs)
    {
        known->second.channelEndMs = nowMs;
        known->second.channelCause = cause;
    }
}

void Run::ChainDamaged(uint64_t chain, uint64_t player, Role role, uint32_t damage, uint64_t nowMs, bool /*byPet*/)
{
    Chain& up = RomoggChain(chain, nowMs, ChainAnchor::Late, std::nullopt);
    std::optional<uint64_t>& first =
        role == Role::Tank ? up.firstTank : role == Role::Healer ? up.firstHealer : up.firstDps;
    if (!first)
        first = nowMs;
    switch (role)
    {
        case Role::Tank:
            up.tankHit = true;
            up.dmgTank += damage;
            break;
        case Role::Healer:
            up.healHit = true;
            up.dmgHealer += damage;
            break;
        case Role::Dps:
            up.dpsHitters.insert(player);
            up.dmgDps += damage;
            break;
    }
}

std::vector<uint64_t> Run::ChainsToSnap(uint64_t nowMs) const
{
    std::vector<uint64_t> due;
    for (auto const& entry : romogg.chains)
        if (entry.second.Up() && !entry.second.snapped && nowMs >= entry.second.upMs + ChainSnapMs)
            due.push_back(entry.first);
    return due;
}

void Run::ChainSnapped(uint64_t chain, uint32_t onChain, uint32_t meleeFar, uint32_t noLos)
{
    auto const known = romogg.chains.find(chain);
    if (known == romogg.chains.end() || known->second.snapped)
        return;
    known->second.snapped = true;
    known->second.onChain = onChain;
    known->second.meleeFar = meleeFar;
    known->second.noLos = noLos;
}

void Run::ChainShot(uint64_t chain, uint64_t player)
{
    if (auto const known = romogg.chains.find(chain); known != romogg.chains.end() && known->second.Up())
        known->second.shooters.insert(player);
}

void Run::BurstCast(uint64_t player)
{
    for (auto& entry : romogg.chains)
        if (entry.second.Up())
            entry.second.bursters.insert(player);
}

void Run::CallForHelpBegins(std::vector<uint64_t> const& fightingNear, uint64_t nowMs)
{
    romogg.fightingNear.insert(fightingNear.begin(), fightingNear.end());
    if (!romoggOpen)
    {
        romogg.clock = nowMs;  // the last one before the tick sees his engage
        romogg.clockExact = true;
    }
}

void Run::CallForHelpHit(std::vector<uint64_t> const& targets)
{
    romogg.helpers.insert(targets.begin(), targets.end());
}

std::vector<std::string> Run::SkullcrackerBegins(uint32_t chainsUpNow, uint32_t alive, uint32_t inReach,
                                                 uint32_t rootedInReach, uint32_t inDanger, uint64_t nowMs)
{
    ++romogg.skullBegun;
    romogg.casting = true;
    romogg.victims.clear();
    romogg.castDeaths.clear();
    return { FormatSkull({ instance, CurrentRomoggPull(), romogg.skullBegun, RomoggMs(nowMs), chainsUpNow, alive,
                           inReach, rootedInReach, inDanger }) };
}

std::vector<std::string> Run::SkullcrackerLanded(std::vector<LandedPlayer> const& players, double reach, uint64_t nowMs)
{
    SkullLandedLine line{};
    line.instance = instance;
    line.pull = CurrentRomoggPull();
    line.cast = romogg.skullBegun;
    line.atMs = RomoggMs(nowMs);
    for (LandedPlayer const& player : players)
    {
        auto const victim = romogg.victims.find(player.guid);
        bool const hit = victim != romogg.victims.end();
        if (!hit && !player.alive)
            continue;  // dead before the blow came
        double const yards = hit ? victim->second.yards : player.yards;
        bool const rooted = hit ? victim->second.rooted : player.rooted;
        ++line.alive;
        if (yards <= reach)
        {
            ++line.inReach;
            line.rootedInReach += rooted ? 1 : 0;
        }
        else
            ++(rooted ? line.rootedOut : line.freeOut);
        if (hit && !player.alive)
        {
            ++line.killed;
            Role const role = victim->second.role;
            ++(role == Role::Tank ? line.killedTank : role == Role::Healer ? line.killedHealer : line.killedDps);
        }
    }
    line.hits = static_cast<uint32_t>(romogg.victims.size());
    line.diedInCast = static_cast<uint32_t>(std::count_if(
        romogg.castDeaths.begin(), romogg.castDeaths.end(),
        [this](uint64_t player) { return romogg.victims.count(player) == 0; }));
    ++romogg.skullLanded;
    romogg.casting = false;
    romogg.victims.clear();
    romogg.castDeaths.clear();
    return { FormatSkullLanded(line) };
}

uint32_t Run::CurrentRomoggPull() const { return romoggOpen ? romoggPulls : romoggPulls + 1; }

uint64_t Run::RomoggMs(uint64_t nowMs) const
{
    return romogg.clock && nowMs >= *romogg.clock ? nowMs - *romogg.clock : 0;
}

// His pull's round-0 lines: a chain line for each chain in the order they came, then his line. What the next pull
// does starts afresh.
std::vector<std::string> Run::RomoggEnded(FightLine const& line, uint64_t nowMs)
{
    std::vector<Chain const*> chains;
    for (auto const& entry : romogg.chains)
        chains.push_back(&entry.second);
    std::sort(chains.begin(), chains.end(), [](Chain const* a, Chain const* b) { return a->number < b->number; });
    std::vector<std::string> out;
    uint32_t killed = 0;
    for (Chain const* chain : chains)
    {
        ChainEnd const end = chain->diedMs ? ChainEnd::Death : chain->channelEndMs ? ChainEnd::Channel : ChainEnd::Pull;
        uint64_t const endAt = chain->diedMs ? *chain->diedMs : chain->channelEndMs ? *chain->channelEndMs : nowMs;
        killed += end == ChainEnd::Death ? 1 : 0;
        out.push_back(FormatChain({ instance, line.pull, chain->number, RomoggMs(chain->upMs), RomoggMs(endAt), end,
                                    chain->anchor, chain->dpsAlive, static_cast<uint32_t>(chain->dpsHitters.size()),
                                    chain->tankHit, chain->healHit, chain->dmgDps, chain->dmgTank, chain->dmgHealer,
                                    chain->channelCause, Since(chain->firstDps, chain->upMs),
                                    Since(chain->firstTank, chain->upMs), Since(chain->firstHealer, chain->upMs),
                                    Read(chain->snapped, chain->onChain), Read(chain->snapped, chain->meleeFar),
                                    Read(chain->snapped, chain->noLos), chain->healBreaks,
                                    static_cast<uint32_t>(chain->shooters.size()),
                                    static_cast<uint32_t>(chain->bursters.size()) }));
    }
    uint32_t const fighting = static_cast<uint32_t>(std::count_if(
        romogg.helpers.begin(), romogg.helpers.end(),
        [this](uint64_t helper) { return romogg.fightingNear.count(helper) > 0; }));
    out.push_back(FormatRomogg({ instance, line.pull, line.kill, line.ms, romogg.clockExact,
                                 static_cast<uint32_t>(romogg.helpers.size()), fighting,
                                 static_cast<uint32_t>(chains.size()), killed, romogg.skullBegun, romogg.skullLanded,
                                 romogg.skullHits, static_cast<uint32_t>(romogg.chainBots.size()),
                                 static_cast<uint32_t>(romogg.runBots.size()),
                                 static_cast<uint32_t>(romogg.stuckBots.size()) }));
    romogg = RomoggPull{};
    romoggOpen = false;
    return out;
}

void Run::Evolved(uint64_t zealot, uint64_t summoner, uint64_t corla)
{
    if (corlaFighting && corla != 0 && summoner == corla)
        CountEvolved(zealot);
}

void Run::CountEvolved(uint64_t zealot)
{
    if (evolved.insert(zealot).second)
        mech.Raise(MechId::ZealotsEvolved, static_cast<uint32_t>(evolved.size()));
}

void Run::Died(Who who, uint64_t nowMs)
{
    if (who.IsPlayer())
    {
        if (romogg.casting)
            romogg.castDeaths.insert(who.guid);
        return;
    }
    switch (who.entry)
    {
        case Id::Chain:
            chainsUp.insert(who.guid);
            chainsDead.insert(who.guid);
            if (Chain& chain = RomoggChain(who.guid, nowMs, ChainAnchor::Late, std::nullopt); !chain.diedMs)
                chain.diedMs = nowMs;
            break;
        case Id::Warden:
            wardensDead.insert(who.guid);
            break;
        case Id::Romogg:
        {
            bool const up = !chainsUp.empty();
            mech.Flag(MechId::ChainUp, up);
            mech.Flag(MechId::ChainFirst, up && std::all_of(chainsUp.begin(), chainsUp.end(),
                                                            [this](uint64_t chain) { return chainsDead.count(chain) > 0; }));
            break;
        }
        default:
            break;
    }
}

std::vector<std::string> Run::AuraApplied(Who who, uint32_t spell, uint32_t stacks, std::vector<int32_t> const& amounts,
                                          uint64_t nowMs, uint32_t maxStacks, bool /*atPost*/)
{
    std::vector<std::string> lines;
    if (spell == Id::Evolution)
    {
        if (who.IsPlayer())
        {
            ++beamHits;
            StopClock(who.guid, nowMs);  // back in a beam
        }
        else if (who.entry == Id::Zealot)
        {
            if (maxStacks > 0 && stacks >= maxStacks)
                CountEvolved(who.guid);  // only Corla's beams feed Evolution: her own summon
            auto [it, fresh] = stretches.try_emplace(who.guid, Stretch{ nowMs, nowMs });
            Stretch& stretch = it->second;
            if (!fresh && (nowMs < stretch.last || nowMs - stretch.last >= StretchGapMs))
                stretch.start = nowMs;
            stretch.last = nowMs;
            mech.Raise(MechId::ZealotUnbeamedSMax, WholeSeconds(stretch.last - stretch.start));
        }
    }
    else if (spell == Id::TwilightEvolution)
    {
        if (who.IsPlayer() && controlled.insert(who.guid).second)
            mech.Add(MechId::MindControlled);
    }
    else if (spell == Id::SuperheatedArmour)
    {
        if (who.entry == Id::Karsh)
        {
            if (stacks == 1)
                ++karshArmour;
            karshStacks = std::max(karshStacks, stacks);
            if (Open(Boss::Karsh))  // round 2: each reheat's last stack
            {
                LaterPull& his = Later(Boss::Karsh);
                if (!his.lastHeatMs || nowMs >= *his.lastHeatMs + ReheatGapMs)
                    his.reheats.push_back(stacks);
                else
                    his.reheats.back() = stacks;
                his.lastHeatMs = nowMs;
            }
        }
    }
    else if (who.IsPlayer() && stacks == 1 &&
             std::find(Id::FlatSpells.begin(), Id::FlatSpells.end(), spell) != Id::FlatSpells.end())
    {
        for (int32_t amount : amounts)
            if (amount != 0 && flats.emplace(spell, amount).second)
                lines.push_back(FormatFlat(spell, amount));
    }
    return lines;
}

void Run::AuraRemoved(Who who, uint32_t spell, uint32_t stacks, bool expired, uint64_t nowMs)
{
    if (!who.IsPlayer())
        return;
    if (spell == Id::TwilightEvolution)
        controlled.erase(who.guid);
    else if (spell == Id::Evolution && expired && stacks >= Id::BeamLeaveStacks)
    {
        mech.Add(MechId::BeamLeft);
        clocks[who.guid] = nowMs;
    }
}

void Run::PlanChanged(uint64_t bot, uint8_t kind, Plan from, Plan to, uint64_t nowMs, Role role)
{
    if (kind == PlanChain || kind == PlanSkull)
    {
        if (kind == PlanChain && role == Role::Healer && from == Plan::Go && to == Plan::Stay)
            for (auto& entry : romogg.chains)
                if (entry.second.Up())
                    ++entry.second.healBreaks;
        if (kind == PlanChain && to == Plan::Go)
            romogg.chainBots.insert(bot);
        else if (kind == PlanSkull && (to == Plan::Go || to == Plan::NoPath || to == Plan::Unsearched))
            romogg.runBots.insert(bot);
        else if (kind == PlanSkull && to == Plan::Stuck)
            romogg.stuckBots.insert(bot);
        if (kind == PlanSkull)
            skullPlans[bot] = to;
        return;
    }
    flicker.Note(bot, kind, from, to, nowMs);
    mech.Raise(MechId::FlickerMax10s, flicker.Max());
    if (kind == PlanKarsh && to == Plan::Stuck)
        mech.Add(MechId::TankReleased);
}

std::vector<std::string> Run::Close(std::array<uint8_t, BossCount> const& states, uint32_t razArea, uint64_t nowMs)
{
    if (closed)
        return {};
    std::vector<std::string> lines = Tick(states, razArea, false, nowMs);
    std::vector<std::string> const rest = Close(nowMs);
    lines.insert(lines.end(), rest.begin(), rest.end());
    return lines;
}

void Run::Entered(uint64_t player, uint32_t level, uint32_t needed, uint32_t cap)
{
    if (!closed)
        entrants.emplace(player, Entrant{ level, needed, cap, 0 });
}

void Run::XpGained(uint64_t player, uint32_t amount)
{
    auto const it = entrants.find(player);
    if (!closed && it != entrants.end())
        it->second.gained += amount;
}

std::vector<std::string> Run::Close(uint64_t nowMs)
{
    std::vector<std::string> lines;
    if (closed)
        return lines;
    closed = true;
    for (std::size_t i = 0; i < BossCount; ++i)
        if (std::optional<FightLine> line = pulls.End(static_cast<Boss>(i), false, nowMs))
        {
            lines.push_back(FormatFight(*line));
            if (static_cast<Boss>(i) == Boss::Romogg)
            {
                std::vector<std::string> const romoggLines = RomoggEnded(*line, nowMs);
                lines.insert(lines.end(), romoggLines.begin(), romoggLines.end());
            }
            if (Open(static_cast<Boss>(i)))
            {
                std::vector<std::string> const laterLines = LaterLines(static_cast<Boss>(i), line->pull);
                lines.insert(lines.end(), laterLines.begin(), laterLines.end());
            }
        }
    StopClocks(nowMs);
    for (auto const& [player, entrant] : entrants)
        if (entrant.level == XpStimLevel && entrant.level < entrant.cap)
            lines.push_back(FormatXpStim(entrant.level,
                                         static_cast<uint32_t>(std::min<uint64_t>(entrant.gained, UINT32_MAX)),
                                         entrant.needed, 0));
    lines.push_back(FormatMech(instance, mech, plansShared));
    return lines;
}

void Run::StopClock(uint64_t player, uint64_t nowMs)
{
    auto const it = clocks.find(player);
    if (it == clocks.end())
        return;
    mech.Raise(MechId::BeamReturnSMax, WholeSeconds(nowMs >= it->second ? nowMs - it->second : 0));
    clocks.erase(it);
}

void Run::StopClocks(uint64_t nowMs)
{
    while (!clocks.empty())
        StopClock(clocks.begin()->first, nowMs);
}
}  // namespace Dojo::Brc
