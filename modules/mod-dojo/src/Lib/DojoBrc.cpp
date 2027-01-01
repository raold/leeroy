// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoBrc.h"

#include "DojoTjs.h"

#include <algorithm>
#include <cmath>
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
constexpr uint64_t EndReadMs = 1000;  // a pull's end is read this late at most, on the next tick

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

// A number a run beside a second instance can't tell, and one never read: na, which no reader takes for 0.
std::string OrNa(std::optional<uint32_t> const& value)
{
    return value ? std::to_string(*value) : std::string("na");
}

std::string OrNa(std::optional<double> const& value)
{
    return value ? Rate(*value) : std::string("na");
}

char const* RoleText(Role role)
{
    return role == Role::Tank ? "t" : role == Role::Healer ? "h" : "d";
}

double Yards(Spot const& a, Spot const& b)
{
    return std::hypot(double(a.x) - b.x, double(a.y) - b.y, double(a.z) - b.z);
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

std::string FormatTank(TankLine const& line)
{
    return "dojo_brc_tank instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " boss=" + BossName(line.boss) + " swings=" + std::to_string(line.swings) + " swing_pct_s=" +
           Rate(line.swing) + " spell_pct_s=" + Rate(line.spell) + " other_swing_pct_s=" + Rate(line.otherSwing) +
           " other_spell_pct_s=" + Rate(line.otherSpell) + " untold_pct_s=" + Rate(line.untold);
}

std::string FormatMech(uint32_t instance, Mech const& mech, bool plansShared)
{
    std::string out = "dojo_brc_mech instance=" + std::to_string(instance);
    for (std::size_t i = 0; i < MechNames.size(); ++i)
    {
        MechId const id = static_cast<MechId>(i);
        bool const unknown =
            (plansShared && std::find(PlanCounters.begin(), PlanCounters.end(), id) != PlanCounters.end()) ||
            (id == MechId::DarkCommandCasts && !mech.corlaKilled);
        out += std::string(" ") + MechNames[i] + "=" + (unknown ? std::string("na") : std::to_string(mech.values[i]));
    }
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

std::string FormatWipeStim(bool restart, bool obsidiusAttackable, bool engaged, uint32_t forced)
{
    return std::string("dojo_brc_stim name=") + (restart ? "restart" : "wipe") +
           " obsidius_attackable=" + Bit(obsidiusAttackable) + " engaged=" + Bit(engaged) +
           " forced=" + std::to_string(forced);
}

std::string FormatQuickKillStim(Boss boss, uint32_t aurasLeft)
{
    return std::string("dojo_brc_stim name=quickkill boss=") + BossName(boss) + " auras_left=" + std::to_string(aurasLeft);
}

std::string FormatPuppyStim(bool beautyOut, uint32_t pulls)
{
    return "dojo_brc_stim name=puppy beauty_out=" + Bit(beautyOut) + " pulls=" + std::to_string(pulls);
}

std::string FormatXpStim(XpStimLine const& line)
{
    return "dojo_brc_stim name=xp member=" + std::to_string(line.member) + " level=" + std::to_string(line.level) +
           " gained=" + std::to_string(line.gained) +
           " gained5=" + (line.gained5 ? std::to_string(*line.gained5) : "na") +
           " needed=" + std::to_string(line.needed) + " dead_kills=" + std::to_string(line.deadKills) +
           " paying_kills=" + std::to_string(line.payingKills);
}

// How far out the counts of the bots' danger zone reach: it has moved twice, so each line with one says it.
static std::string DangerYards() { return " danger_yd=" + std::to_string(static_cast<int>(BotDangerYards)); }

std::string FormatRomogg(RomoggLine const& line)
{
    return "dojo_brc_romogg instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " result=" + (line.kill ? "kill" : "wipe") + " ms=" + std::to_string(line.ms) +
           " clock=" + (line.clockExact ? "cfh" : "tick") + " helpers=" + std::to_string(line.helpers) +
           " helpers_fighting=" + std::to_string(line.helpersFighting) + " chains=" + std::to_string(line.chains) +
           " chains_killed=" + std::to_string(line.chainsKilled) + " skull_begun=" + std::to_string(line.skullBegun) +
           " skull_landed=" + std::to_string(line.skullLanded) + " skull_hits=" + std::to_string(line.skullHits) +
           " chain_bots=" + OrNa(line.chainBots) + " run_bots=" + OrNa(line.runBots) +
           " stuck_bots=" + OrNa(line.stuckBots) + DangerYards();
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
           " heal_breaks=" + OrNa(line.healBreaks) + " ranged_on_chain=" + std::to_string(line.rangedOnChain) +
           " burst_on_chain=" + std::to_string(line.burstOnChain) + " pet_dmg=" + std::to_string(line.dmgPets) +
           " channel_end_ms=" + OrNone(line.channelEndMs) + " cut_by=" +
           (line.cutBy == CutBy::Stun      ? "stun:" + std::to_string(line.cutSpell)
            : line.cutBy == CutBy::Lockout ? std::string("lockout")
                                           : std::string("none"));
}

std::string FormatSkull(SkullLine const& line)
{
    return "dojo_brc_skull instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " cast=" + std::to_string(line.cast) + " at_ms=" + std::to_string(line.atMs) +
           " chains_up=" + std::to_string(line.chainsUp) + " alive=" + std::to_string(line.alive) +
           " in_reach=" + std::to_string(line.inReach) + " rooted_in_reach=" + std::to_string(line.rootedInReach) +
           " in_danger=" + std::to_string(line.inDanger) + DangerYards();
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
    return spell == Id::MagmaBlast || spell == Id::BerserkerCharge || spell == Id::PupBreath || spell == Id::HeatWave ||
           spell == Id::Cleave;
}

bool IsPup(uint32_t entry)
{
    return std::find(Id::Pups.begin(), Id::Pups.end(), entry) != Id::Pups.end();
}

bool CountsMemberAura(uint32_t spell)
{
    return spell == Id::TerrifyingRoar || spell == Id::CrepuscularVeil;
}

std::optional<Stage> StageAt(std::vector<StageStart> const& starts, Spot const& arrival)
{
    for (StageStart const& start : starts)
    {
        if (Yards(start.at, Entrance) <= EntranceYards || Yards(start.at, arrival) > StageYards)
            continue;
        for (Stage const& stage : Stages)
            if (start.token == stage.token)
                return stage;
    }
    return std::nullopt;
}

bool AtPost(Spot const& member, Spot const& zealot, Spot const& source)
{
    double const dx = double(source.x) - zealot.x;
    double const dy = double(source.y) - zealot.y;
    double const length = std::hypot(dx, dy);
    if (!(length > 0.0))
        return false;
    double const postX = zealot.x + dx / length * PostYards;
    double const postY = zealot.y + dy / length * PostYards;
    return std::hypot(member.x - postX, member.y - postY) <= PostReach;
}

bool ReadPost(Role role, Spot const& member, std::vector<ZealotNow> const& zealots)
{
    return role != Role::Tank && std::any_of(zealots.begin(), zealots.end(), [&](ZealotNow const& zealot) {
        return zealot.alive && zealot.source && AtPost(member, zealot.at, *zealot.source);
    });
}

PullNow ReadBoss(std::optional<BossNow> const& boss)
{
    PullNow now{};
    if (!boss)
        return now;
    if (boss->alive || boss->done)
        now.bossPct = boss->healthPct;
    now.fighting = boss->alive && boss->inCombat && !boss->evading;
    now.casting = boss->casting;
    return now;
}

std::pair<On, uint32_t> ReadTarget(std::optional<TargetNow> const& target)
{
    if (!target || target->party)
        return { On::None, 0 };
    if (target->boss)
        return { On::Boss, 0 };
    return target->entry == Id::Chain ? std::pair(On::Chain, 0u) : std::pair(On::Trash, target->entry);
}

std::pair<CutBy, uint32_t> ReadCut(ChannelCause cause, std::optional<uint32_t> stun, bool lockedOut)
{
    if (cause == ChannelCause::Expired)
        return { CutBy::None, 0 };
    if (stun)
        return { CutBy::Stun, *stun };
    return { lockedOut ? CutBy::Lockout : CutBy::None, 0 };
}

std::string FormatState(StateLine const& line)
{
    static constexpr std::array<char const*, 5> Moments = { "engage", "tick", "cast", "blow", "end" };
    static constexpr std::array<char const*, 3> Targets = { "none", "boss", "chain" };  // else the mob's entry
    std::map<uint32_t, uint32_t> counts;
    for (uint32_t entry : line.now.trash)
        ++counts[entry];
    std::string mobs;
    for (auto const& [entry, count] : counts)
        mobs += (mobs.empty() ? "" : ",") + std::to_string(entry) + ":" + std::to_string(count);
    std::string members;
    std::string places;
    for (MemberNow const& member : line.now.members)
    {
        members += (members.empty() ? "" : ";") + std::to_string(member.guid) + "/" + RoleText(member.role) + "/" +
                   Rate(member.healthPct) + "/" + OrNa(member.manaPct) + "/" + Rate(member.yards) + "/" +
                   Rate(member.z) + "/" + Bit(member.rooted) + "/" +
                   (member.on == On::Trash ? std::to_string(member.target)
                                           : Targets[static_cast<std::size_t>(member.on)]);
        places += (places.empty() ? "" : ";") + Rate(member.at.x) + "/" + Rate(member.at.y);
    }
    std::vector<ZealotSeen> zealots = line.now.zealots;  // by guid: the grid gives them in any order
    std::sort(zealots.begin(), zealots.end(), [](ZealotSeen const& a, ZealotSeen const& b) { return a.guid < b.guid; });
    std::string hers;
    for (ZealotSeen const& zealot : zealots)
        hers += (hers.empty() ? "" : ";") + std::to_string(zealot.guid) + "/" + std::to_string(zealot.entry) + "/" +
                Rate(zealot.healthPct) + "/" + Rate(zealot.at.x) + "/" + Rate(zealot.at.y) + "/" +
                std::to_string(zealot.stacks);
    return "dojo_brc_state instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " boss=" + BossName(line.boss) + " ms=" + std::to_string(line.ms) +
           " at=" + Moments[static_cast<std::size_t>(line.at)] + " boss_pct=" + OrNa(line.now.bossPct) +
           " trash=" + (mobs.empty() ? std::string("none") : mobs) +
           " m=" + (members.empty() ? std::string("none") : members) +
           " xy=" + (places.empty() ? std::string("none") : places) +
           (line.boss == Boss::Corla ? " zealots=" + (hers.empty() ? std::string("none") : hers) : std::string());
}

CastOn ReadCast(std::optional<TargetNow> const& target, bool self)
{
    if (!target)
        return CastOn::None;
    if (self)
        return CastOn::Self;
    if (target->party)
        return CastOn::Member;
    return target->boss ? CastOn::Boss : target->entry == Id::Chain ? CastOn::Chain : CastOn::Trash;
}

uint32_t ReadCasting(std::optional<SlotNow> const& cast, std::optional<SlotNow> const& channel)
{
    if (cast && cast->underWay)
        return cast->spell;
    return channel && channel->underWay ? channel->spell : 0;
}

std::string FormatWindow(WindowLine const& line)
{
    static constexpr std::array<char const*, 6> Targets = { "none", "self", "member", "boss", "chain", "trash" };
    std::string members;
    for (WindowMember const& member : line.now.members)
        members += (members.empty() ? "" : ";") + std::to_string(member.guid) + "/" + RoleText(member.role) + "/" +
                   Rate(member.yards) + "/" + Rate(member.at.x) + "/" + Rate(member.at.y) + "/" + Rate(member.at.z) +
                   "/" + Bit(member.rooted) + "/" + Bit(member.moving) + "/" + std::to_string(member.motion) + "/" +
                   std::to_string(member.casting) + "/" +
                   (member.cast ? std::to_string(member.cast->spell) + "/" +
                                      Targets[static_cast<std::size_t>(member.cast->on)] + "/" +
                                      std::to_string(member.cast->agoMs)
                                : std::string("0/none/-1"));
    return "dojo_brc_window instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " ms=" + std::to_string(line.ms) + " chains=" + std::to_string(line.chainsUp) +
           " casting=" + Bit(line.casting) + " camp_yd=" + OrNa(line.now.campYards) +
           " m=" + (members.empty() ? std::string("none") : members);
}

std::string FormatSpill(SpillLine const& line)
{
    std::vector<Spill> sources = line.by;
    std::stable_sort(sources.begin(), sources.end(),
                     [](Spill const& a, Spill const& b) { return a.damage > b.damage; });
    uint64_t total = 0;
    uint64_t early = 0;
    uint64_t pets = 0;
    std::string by;
    for (Spill const& source : sources)
    {
        total += source.damage;
        early += source.early;
        pets += source.entry ? source.damage : 0;
        by += (by.empty() ? "" : ",") + std::to_string(source.guid) + "/" + RoleText(source.role) + "/" +
              std::to_string(source.entry) + "/" + BlowText(source.kind, source.spell) + "/" +
              std::to_string(source.damage) + "/" + std::to_string(source.early);
    }
    return "dojo_brc_spill instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " chain=" + std::to_string(line.chain) + " ms=" + std::to_string(line.ms) +
           " total=" + std::to_string(total) + " early=" + std::to_string(early) + " pets=" + std::to_string(pets) +
           " by=" + (by.empty() ? std::string("none") : by);
}

std::string FormatEnd(EndLine const& line)
{
    static constexpr std::array<char const*, 5> Results = { "kill", "wipe", "reset", "lost", "unknown" };
    return "dojo_brc_end instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " boss=" + BossName(line.boss) + " result=" + Results[static_cast<std::size_t>(line.result)] +
           " ms=" + std::to_string(line.ms) + " boss_pct=" + OrNa(line.bossPct) + " alive=" + OrNa(line.alive) +
           " raz=" + std::to_string(line.razArea);
}

std::string FormatBeam(BeamLine const& line)
{
    return "dojo_brc_beam instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " member=" + std::to_string(line.member) + " post=" + Bit(line.post) +
           " stacks=" + std::to_string(line.stacks) + " left_ms=" + std::to_string(line.leftMs) +
           " back_ms=" + (line.backMs ? std::to_string(*line.backMs) : "-1") +
           " ended=" + (line.backMs ? "back" : "over") + " died=" + Bit(line.died) + " feared=" + Bit(line.feared);
}

std::string FormatUnbeamed(UnbeamedLine const& line)
{
    static constexpr std::array<char const*, 4> Ends = { "taken", "evolved", "died", "over" };
    return "dojo_brc_unbeamed instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " zealot=" + std::to_string(line.zealot) + " x=" + Rate(line.at.x) + " y=" + Rate(line.at.y) +
           " from_ms=" + std::to_string(line.fromMs) + " to_ms=" + std::to_string(line.toMs) +
           " ended=" + Ends[static_cast<std::size_t>(line.ended)];
}

std::string FormatRoar(RoarLine const& line)
{
    auto const flag = [](std::optional<bool> const& feared) { return feared ? Bit(*feared) : std::string("na"); };
    return "dojo_brc_roar instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " ms=" + std::to_string(line.ms) + " tank=" + flag(line.tank) + " heal=" + flag(line.healer);
}

std::string FormatTrash(TrashLine const& line)
{
    static constexpr std::array<char const*, 4> Reasons = { "fighting", "call_for_help", "hit", "unknown" };
    return "dojo_brc_trash instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " boss=" + BossName(line.boss) + " ms=" + std::to_string(line.ms) +
           " event=" + (line.died ? "died" : "join") + " entry=" + std::to_string(line.entry) +
           " spawn=" + std::to_string(line.spawn) + " reason=" + Reasons[static_cast<std::size_t>(line.reason)];
}

std::string FormatFollow(uint32_t instance, FollowNow const& now, FollowResult result)
{
    static constexpr std::array<char const*, 5> Results = { "walking", "pass", "teleported", "late", "died" };
    return "dojo_brc_follow instance=" + std::to_string(instance) + " ms=" + std::to_string(now.ms) +
           " yd=" + Rate(now.yards) + " moved=" + Rate(now.moved) + " past=" + Bit(now.past) +
           " alive=" + Bit(now.alive) + " result=" + Results[static_cast<std::size_t>(result)];
}

FollowResult FollowWatch::See(FollowNow const& now)
{
    if (result != FollowResult::Walking)
        return result;
    double const seconds = last && now.ms > *last + 1000 ? double(now.ms - *last) / 1000.0 : 1.0;
    last = now.ms;
    if (!now.alive)
        result = FollowResult::Died;
    else if (now.moved / seconds > FollowJump)
        result = FollowResult::Teleported;
    else if (now.ms > FollowMs)
        result = FollowResult::Late;
    else if (now.past && now.yards <= FollowYards)
        result = FollowResult::Pass;
    return result;
}

bool FollowParty::See(std::vector<FollowInstance> const& instances)
{
    pair.reset();
    if (!instance && instances.size() == 1)
        instance = instances.front().instance;
    if (gone || !instance)
        return !gone;
    auto const own = std::find_if(instances.begin(), instances.end(),
                                  [this](FollowInstance const& one) { return one.instance == instance; });
    if (own == instances.end())
    {
        gone = true;
        return false;
    }
    std::optional<uint64_t> tank;
    std::optional<uint64_t> dealer;
    for (FollowPlayer const& player : own->players)
    {
        if (!player.bot || !player.ready || player.role == Role::Healer)
            continue;
        std::optional<uint64_t>& first = player.role == Role::Tank ? tank : dealer;
        if (!first || player.guid < *first)
            first = player.guid;
    }
    if (tank && dealer)
        pair.emplace(*tank, *dealer);
    return true;
}

std::string FormatSkullHit(SkullHitLine const& line)
{
    char const* const role = line.role == Role::Tank ? "t" : line.role == Role::Healer ? "h" : "d";
    char const* const plan = line.plansShared                 ? "na"
                             : !line.plan                     ? "none"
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
    if (LastOpen())
        lines = TrashLines();  // before a pull ends; with none open, the engage below may still claim them
    for (auto const& [boss, event] : watch.Observe(states))
    {
        Reading& reading = readings[static_cast<std::size_t>(boss)];
        if (event == BossEvent::Engage)
        {
            pulls.Engage(boss, nowMs);
            reading.razArea = razArea;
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
                    darkCommands = 0;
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
        uint64_t const stateMs = PullMs(boss, nowMs);  // read before Rom'ogg's end takes his clock
        if (std::optional<FightLine> line = pulls.End(boss, event == BossEvent::Kill, nowMs))
        {
            lines.push_back(FormatFight(*line));
            std::vector<std::string> const tankLines = TankLines(*line);
            lines.insert(lines.end(), tankLines.begin(), tankLines.end());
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
            bool const anyAlive = reading.last && std::any_of(reading.last->members.begin(), reading.last->members.end(),
                                                              [](MemberNow const& member) { return member.alive; });
            PullResult const result = event == BossEvent::Kill ? PullResult::Kill
                                      : reading.wiped          ? PullResult::Wipe
                                      : !reading.last          ? PullResult::Unknown
                                      : anyAlive               ? PullResult::Reset
                                                               : PullResult::Wipe;
            if (boss == Boss::Corla)
            {
                std::vector<std::string> const hers = CorlaEnded(nowMs);
                lines.insert(lines.end(), hers.begin(), hers.end());
            }
            std::vector<std::string> const endLines = EndLines(boss, *line, result, stateMs);
            lines.insert(lines.end(), endLines.begin(), endLines.end());
        }
        if (event == BossEvent::Kill)
            KeepKillPull(boss);
        openSince[static_cast<std::size_t>(boss)].reset();
        reading = Reading{};
        if (boss == Boss::Beauty)
            pups = PupsNow{};
        for (auto& entry : trash)
            if (entry.second.lined == boss)
                entry.second.lined.reset();  // what fights on is the next pull's walk-in
        if (boss == Boss::Corla)
        {
            StopClocks(nowMs);
            corlaFighting = false;
            beamTurns.clear();
        }
    }
    std::vector<std::string> const joined = TrashLines();  // into a pull this tick opened
    lines.insert(lines.end(), joined.begin(), joined.end());
    CountPostTurns(nowMs);
    if (stallBesideRaz)
        mech.Add(MechId::RazStallNear);
    return lines;
}

std::vector<std::string> Run::Arrived(std::vector<StageStart> const& starts, Spot const& arrival)
{
    if (arrived)
        return {};
    arrived = true;
    stage = StageAt(starts, arrival);
    if (!stage)
        return {};
    return { "dojo_brc_stage instance=" + std::to_string(instance) + " from=" + stage->token };
}

uint64_t Run::PullMs(Boss boss, uint64_t nowMs) const
{
    if (boss == Boss::Romogg)
        return RomoggMs(nowMs);
    std::optional<uint64_t> const& since = openSince[static_cast<std::size_t>(boss)];
    return since && nowMs > *since ? nowMs - *since : 0;
}

std::vector<std::string> Run::See(Boss boss, PullNow const& now, uint64_t nowMs, At at)
{
    if (!Open(boss))
        return {};
    Reading& reading = readings[static_cast<std::size_t>(boss)];
    if (at == At::Tick)
    {
        if (!reading.linedMs)
            at = At::Engage;
        else if (now.casting)
            at = At::Cast;
    }
    bool const due = at != At::Tick || nowMs >= *reading.linedMs + StateMs;
    std::vector<ZealotSeen> const zealots = !now.fighting && reading.last ? reading.last->zealots : now.zealots;
    reading.last = now;
    reading.last->zealots = zealots;  // they go with her: her end line tells what they were while she fought
    if (now.fighting && now.bossPct)
        reading.bossPct = now.bossPct;
    if (!reading.wiped && !now.members.empty() &&
        std::none_of(now.members.begin(), now.members.end(), [](MemberNow const& member) { return member.alive; }))
        reading.wiped = Reading::Wipe{ nowMs, reading.bossPct };
    if (!due)
        return {};
    reading.linedMs = nowMs;
    return { FormatState({ instance, pullsSeen[static_cast<std::size_t>(boss)], boss, PullMs(boss, nowMs), at, now }) };
}

std::vector<std::string> Run::CorlaEnded(uint64_t nowMs)
{
    std::vector<std::string> lines;
    for (auto const& entry : leaves)
        lines.push_back(FormatBeam(entry.second.line));
    leaves.clear();
    for (auto& [zealot, stretch] : stretches)
    {
        BeamEnd ended = BeamEnd::Over;
        if (evolved.count(zealot) > 0)
            ended = BeamEnd::Evolved;
        else if (stretch.died)
            ended = BeamEnd::Died;
        else if (nowMs >= stretch.last + StretchGapMs + EndReadMs)
            ended = BeamEnd::Taken;
        for (std::string& line : TellUnbeamed(zealot, stretch, ended))
            lines.push_back(std::move(line));
    }
    return lines;
}

std::vector<std::string> Run::TellUnbeamed(uint64_t zealot, Stretch& stretch, BeamEnd ended)
{
    std::optional<uint64_t> const& since = openSince[static_cast<std::size_t>(Boss::Corla)];
    if (!since || stretch.lined || stretch.last < *since || stretch.last - stretch.start <= UnbeamedMs)
        return {};
    stretch.lined = true;
    return { FormatUnbeamed({ instance, pullsSeen[static_cast<std::size_t>(Boss::Corla)], zealot, stretch.at,
                              PullMs(Boss::Corla, stretch.start), PullMs(Boss::Corla, stretch.last), ended }) };
}

std::vector<std::string> Run::EndLines(Boss boss, FightLine const& line, PullResult result, uint64_t stateMs)
{
    Reading const& reading = readings[static_cast<std::size_t>(boss)];
    std::vector<std::string> lines;
    std::optional<uint32_t> alive;
    if (reading.last)
    {
        alive = static_cast<uint32_t>(std::count_if(reading.last->members.begin(), reading.last->members.end(),
                                                    [](MemberNow const& member) { return member.alive; }));
        lines.push_back(FormatState({ instance, line.pull, boss, stateMs, At::End, *reading.last }));
    }
    if (result == PullResult::Wipe && reading.wiped)
        lines.push_back(FormatEnd({ instance, line.pull, boss, result, line.ms, reading.wiped->bossPct, 0u,
                                    reading.razArea }));
    else
        lines.push_back(FormatEnd({ instance, line.pull, boss, result, line.ms, reading.bossPct, alive,
                                    reading.razArea }));
    return lines;
}

void Run::BossFights(Boss boss, uint64_t nowMs)
{
    // The core calls the hook once an engage: the first stands, unless it came to nothing (the tick, each second, saw
    // no engage).
    std::optional<uint64_t>& fought = readings[static_cast<std::size_t>(boss)].fought;
    if (!Open(boss) && (!fought || nowMs >= *fought + 2000))
        fought = nowMs;
}

void Run::PupsAtEngage(std::vector<PupNow> const& living, uint64_t nowMs)
{
    if (readings[static_cast<std::size_t>(Boss::Beauty)].fought != nowMs)
        return;  // not the engage that stands (BossFights)
    pups.atEngage = static_cast<uint32_t>(living.size());
    pups.joined.clear();
    pups.diedAt.clear();
    for (PupNow const& pup : living)
        if (pup.fighting)
            pups.joined.insert(pup.guid);
}

void Run::PupFights(uint64_t pup)
{
    if (pups.atEngage)
        pups.joined.insert(pup);
}

void Run::PupDied(uint64_t nowMs)
{
    if (pups.atEngage)
        pups.diedAt.push_back(nowMs);
}

void Run::TrashFights(uint64_t guid, uint64_t spawn, uint32_t entry, uint64_t nowMs)
{
    auto const struck = trashHits.find(guid);
    trash.try_emplace(guid, Trash{ spawn, entry, nowMs, struck != trashHits.end() && struck->second == nowMs,
                                   std::nullopt, JoinReason::Unknown, std::nullopt });
}

void Run::TrashHit(uint64_t guid, uint64_t nowMs)
{
    if (auto const known = trash.find(guid); known == trash.end())
        trashHits[guid] = nowMs;
    else if (known->second.joinedMs == nowMs)
        known->second.hit = true;
}

void Run::TrashStanding(std::set<uint64_t> const& fighting)
{
    for (auto it = trash.begin(); it != trash.end();)
        it = !it->second.diedMs && fighting.count(it->first) == 0 ? trash.erase(it) : std::next(it);
    trashHits.clear();
}

void Run::TrashDied(uint64_t guid, uint64_t nowMs)
{
    if (auto const known = trash.find(guid); known != trash.end() && !known->second.diedMs)
        known->second.diedMs = nowMs;
}

std::vector<std::string> Run::TrashLines()
{
    std::vector<std::pair<uint64_t, std::string>> events;  // each at its own ms, a join before its death
    if (std::optional<Boss> const open = LastOpen())
    {
        std::size_t const at = static_cast<std::size_t>(*open);
        uint64_t const engaged = readings[at].fought ? *readings[at].fought : *openSince[at];
        for (auto& [guid, mob] : trash)
        {
            if (mob.diedMs && *mob.diedMs < engaged)
                continue;  // dead before he fought
            TrashLine line{ instance, pullsSeen[at], *open, PullMs(*open, mob.joinedMs), false, mob.entry, mob.spawn,
                            mob.reason };
            if (!mob.lined)
            {
                bool const called = *open == Boss::Romogg && romogg.helpers.count(guid) > 0 &&
                                    romogg.fightingNear.count(guid) == 0;
                mob.reason = mob.joinedMs < engaged ? JoinReason::Fighting
                             : called               ? JoinReason::CallForHelp
                             : mob.hit              ? JoinReason::Hit
                                                    : JoinReason::Unknown;
                mob.lined = *open;
                line.reason = mob.reason;
                events.emplace_back(mob.joinedMs, FormatTrash(line));
            }
            if (mob.diedMs)
            {
                line.died = true;
                line.ms = PullMs(*open, *mob.diedMs);
                events.emplace_back(*mob.diedMs, FormatTrash(line));
            }
        }
    }
    for (auto it = trash.begin(); it != trash.end();)
        it = it->second.diedMs ? trash.erase(it) : std::next(it);
    std::stable_sort(events.begin(), events.end(), [](auto const& a, auto const& b) { return a.first < b.first; });
    std::vector<std::string> lines;
    for (auto& event : events)
        lines.push_back(std::move(event.second));
    return lines;
}

// A turn is over once no stack has come for PostGapMs: its holder is out of the beam, alive, and she fights on.
void Run::CountPostTurns(uint64_t nowMs)
{
    if (!corlaFighting)
        return;
    for (auto& entry : beamTurns)
    {
        BeamTurn& turn = entry.second;
        if (turn.over || nowMs < turn.lastMs + PostGapMs)
            continue;
        turn.over = true;
        if (turn.atPost && turn.stacks >= PostTurnStacks)
            mech.Add(MechId::PostTurns);
    }
}

void Run::PaidKill(uint64_t victim, std::set<uint64_t> const& alive)
{
    if (closed || !paidVictims.insert(victim).second)
        return;
    for (auto& [player, entrant] : entrants)
        if (alive.count(player) == 0)
            ++entrant.deadKills;
}

void Run::TankDamage(uint32_t damage, uint32_t health, uint32_t maxHealth, std::optional<Boss> from,
                     BlowKind kind)
{
    uint32_t const loss = std::min(damage, health);
    double const pct = maxHealth ? 100.0 * loss / maxHealth : 0.0;
    for (std::size_t i = 0; i < BossCount; ++i)
    {
        Boss const boss = static_cast<Boss>(i);
        pulls.TankLoss(boss, loss, maxHealth);
        if (pct <= 0.0)
            continue;
        LaterPull& pull = Later(boss);  // begun afresh at the engage: what comes between pulls is in no line
        if (kind == BlowKind::None)
            pull.tankUntold += pct;
        else if (kind == BlowKind::Melee)
        {
            (from == boss ? pull.tankSwing : pull.tankOtherSwing) += pct;
            pull.tankSwings += from == boss ? 1 : 0;
        }
        else
            (from == boss ? pull.tankSpell : pull.tankOtherSpell) += pct;
    }
}

std::vector<std::string> Run::TankLines(FightLine const& fight)
{
    LaterPull const& pull = Later(fight.boss);
    if (pull.tankSwing + pull.tankSpell + pull.tankOtherSwing + pull.tankOtherSpell + pull.tankUntold <= 0.0)
        return {};
    double const seconds = std::max<uint64_t>(fight.ms, 1) / 1000.0;  // as Pulls::End rates it
    return { FormatTank({ instance, fight.pull, fight.boss, pull.tankSwings, pull.tankSwing / seconds,
                          pull.tankSpell / seconds, pull.tankOtherSwing / seconds, pull.tankOtherSpell / seconds,
                          pull.tankUntold / seconds }) };
}

// A boss's kill pull: its own counters become the run's.
void Run::KeepKillPull(Boss boss)
{
    switch (boss)
    {
        case Boss::Corla:
            mech.Raise(MechId::DarkCommandInterrupts, kicks);
            mech.Raise(MechId::DarkCommandCasts, darkCommands);
            mech.corlaKilled = true;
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
    if (Open(Boss::Karsh) && spell == Id::Cleave && role != Role::Tank)
        ++Later(Boss::Karsh).cleaveNonTank;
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

std::vector<std::string> Run::Roared(std::vector<RoarMember> const& members, uint64_t nowMs)
{
    if (closed || !Open(Boss::Beauty))
        return {};
    RoarLine line{ instance, pullsSeen[static_cast<std::size_t>(Boss::Beauty)], PullMs(Boss::Beauty, nowMs), {}, {} };
    for (RoarMember const& member : members)
        if (member.alive && member.role != Role::Dps)
        {
            std::optional<bool>& feared = member.role == Role::Tank ? line.tank : line.healer;
            feared = feared.value_or(false) || member.feared;
        }
    return { FormatRoar(line) };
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
        {
            std::optional<uint32_t> joined;
            std::string deaths = "na";
            if (pups.atEngage)
            {
                joined = static_cast<uint32_t>(pups.joined.size());
                deaths = pups.diedAt.empty() ? "none" : "";
                for (uint64_t died : pups.diedAt)
                    deaths += (deaths.empty() ? "" : ",") + std::to_string(PullMs(Boss::Beauty, died));
            }
            return { "dojo_brc_beauty" + head + " splash_hits=" + std::to_string(later.splashHits) +
                     " roar_fears=" + std::to_string(later.roarFears) +
                     " roar_fears_t=" + std::to_string(later.roarFearsTank) +
                     " charge_t=" + std::to_string(later.charges[0]) + " charge_h=" + std::to_string(later.charges[1]) +
                     " charge_d=" + std::to_string(later.charges[2]) +
                     " breath_tank_raw=" + std::to_string(later.breathTankRaw) +
                     " pups_at_engage=" + OrNa(pups.atEngage) + " pups_joined=" + OrNa(joined) +
                     " pup_deaths_ms=" + deaths + " runty_hit=" +
                     (pups.runtyHit ? "1" : pups.atEngage ? "0" : "na") };
        }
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
                     " reheat_stacks=" + (stacks.empty() ? std::string("none") : stacks) +
                     " cleave_nontank=" + std::to_string(later.cleaveNonTank) };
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
                              rawDamage, health, maxHealth, freeMs, ydAtFree, plansShared }) };
}

void Run::PreHit(uint64_t victim, uint64_t attacker, BlowKind kind, uint32_t spell, uint64_t nowMs)
{
    for (auto it = preHits.begin(); it != preHits.end();)
        it = it->second.ms < nowMs ? preHits.erase(it) : std::next(it);  // an earlier ms's: never taken now
    preHits[{ victim, attacker }] = { kind, spell, nowMs };
}

Run::Tag Run::TagOf(uint64_t victim, uint64_t attacker, uint64_t nowMs) const
{
    auto const hook = preHits.find({ victim, attacker });
    return hook != preHits.end() && hook->second.ms == nowMs ? hook->second : Tag{ BlowKind::None, 0, nowMs };
}

BlowKind Run::Damaged(uint64_t victim, uint64_t attacker, uint32_t filedUnder, uint32_t damage, uint32_t health,
                      uint64_t nowMs)
{
    // The tag stays for the rest of its ms, so a two-school melee hit's second part takes it too; the next PreHit
    // sweeps it, and the member's death clears its own.
    Tag const tag = TagOf(victim, attacker, nowMs);
    Ledger& ledger = ledgers[victim];
    ledger.hits.push_back({ nowMs, FiledText(filedUnder) + "/" + BlowText(tag.kind, tag.spell), damage });
    while (!ledger.hits.empty() && ledger.hits.front().ms + DeathWindowMs < nowMs)
        ledger.hits.pop_front();
    ledger.blow = tag.kind;
    ledger.blowSpell = tag.spell;
    ledger.blowDamage = damage;
    ledger.overkill = damage > health ? damage - health : 0;
    return tag.kind;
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

void Run::ChainChannelEnded(uint64_t chain, uint64_t nowMs, ChannelCause cause, CutBy cutBy, uint32_t cutSpell)
{
    if (auto const known = romogg.chains.find(chain); known != romogg.chains.end() && !known->second.channelEndMs)
    {
        known->second.channelEndMs = nowMs;
        known->second.channelCause = cause;
        known->second.cutBy = cutBy;
        known->second.cutSpell = cutSpell;
    }
}

void Run::ChainDamaged(uint64_t chain, uint64_t player, Role role, uint32_t damage, uint64_t nowMs, bool byPet)
{
    Chain& up = RomoggChain(chain, nowMs, ChainAnchor::Late, std::nullopt);
    if (byPet)
        up.dmgPets += damage;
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

void Run::MemberCast(uint64_t player, uint32_t spell, CastOn on, uint64_t nowMs)
{
    casts[player] = { spell, on, nowMs };
}

void Run::Spilled(uint64_t romoggGuid, uint64_t attacker, uint64_t member, Role role, uint32_t entry, uint32_t damage,
                  uint64_t nowMs)
{
    Tag const tag = TagOf(romoggGuid, attacker, nowMs);
    for (auto& known : romogg.chains)
    {
        Chain& chain = known.second;
        if (!chain.Up())
            continue;
        auto& [all, early] = chain.spilled[{ member, role, entry, tag.kind, tag.spell }];
        all += damage;
        early += nowMs < chain.upMs + SpillEarlyMs ? damage : 0;
    }
}

uint32_t Run::ChainsUp() const
{
    return static_cast<uint32_t>(std::count_if(romogg.chains.begin(), romogg.chains.end(),
                                               [](auto const& entry) { return entry.second.Up(); }));
}

bool Run::WindowDue(uint64_t nowMs) const
{
    if (!romoggOpen || (!romogg.casting && ChainsUp() == 0))
        return false;
    return !romogg.windowMs || nowMs >= *romogg.windowMs + WindowMs;
}

std::vector<std::string> Run::Window(WindowNow now, uint64_t nowMs)
{
    if (!WindowDue(nowMs))
        return {};
    romogg.windowMs = nowMs;
    for (WindowMember& member : now.members)
        if (auto const last = casts.find(member.guid); last != casts.end())
            member.cast = CastSeen{ last->second.spell, last->second.on, nowMs - last->second.ms };
    return { FormatWindow({ instance, CurrentRomoggPull(), RomoggMs(nowMs), ChainsUp(), romogg.casting,
                            std::move(now) }) };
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
    // What the bots' plans told: nothing, once a second instance shared their hook.
    auto const Heard = [this](std::size_t count) {
        return plansShared ? std::nullopt : std::optional<uint32_t>(static_cast<uint32_t>(count));
    };
    std::vector<Chain const*> chains;
    for (auto const& entry : romogg.chains)
        chains.push_back(&entry.second);
    std::sort(chains.begin(), chains.end(), [](Chain const* a, Chain const* b) { return a->number < b->number; });
    std::vector<std::string> out;
    std::vector<std::string> spills;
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
                                    Read(chain->snapped, chain->noLos), Heard(chain->healBreaks),
                                    static_cast<uint32_t>(chain->shooters.size()),
                                    static_cast<uint32_t>(chain->bursters.size()), chain->dmgPets,
                                    chain->channelEndMs ? std::optional<uint64_t>(RomoggMs(*chain->channelEndMs))
                                                        : std::nullopt,
                                    chain->cutBy, chain->cutSpell }));
        SpillLine spill{ instance, line.pull, chain->number, endAt - chain->upMs, {} };
        for (auto const& [source, damage] : chain->spilled)
            spill.by.push_back({ std::get<0>(source), std::get<1>(source), std::get<2>(source), std::get<3>(source),
                                 std::get<4>(source), damage.first, damage.second });
        spills.push_back(FormatSpill(spill));
    }
    uint32_t const fighting = static_cast<uint32_t>(std::count_if(
        romogg.helpers.begin(), romogg.helpers.end(),
        [this](uint64_t helper) { return romogg.fightingNear.count(helper) > 0; }));
    out.push_back(FormatRomogg({ instance, line.pull, line.kill, line.ms, romogg.clockExact,
                                 static_cast<uint32_t>(romogg.helpers.size()), fighting,
                                 static_cast<uint32_t>(chains.size()), killed, romogg.skullBegun, romogg.skullLanded,
                                 romogg.skullHits, Heard(romogg.chainBots.size()), Heard(romogg.runBots.size()),
                                 Heard(romogg.stuckBots.size()) }));
    out.insert(out.end(), spills.begin(), spills.end());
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
        if (auto const turn = beamTurns.find(who.guid); turn != beamTurns.end())
            turn->second.over = true;
        if (auto const left = leaves.find(who.guid); left != leaves.end())
            left->second.line.died = true;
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
        case Id::Zealot:
            if (auto const it = stretches.find(who.guid);
                it != stretches.end() && nowMs < it->second.last + StretchGapMs)
                it->second.died = true;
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
                                          uint64_t nowMs, uint32_t maxStacks, bool atPost, Spot const& at)
{
    std::vector<std::string> lines;
    if (spell == Id::Evolution)
    {
        if (who.IsPlayer())
        {
            ++beamHits;
            StopClock(who.guid, nowMs);  // back in a beam
            if (auto const left = leaves.find(who.guid); left != leaves.end())
            {
                left->second.line.backMs = nowMs >= left->second.sinceMs ? nowMs - left->second.sinceMs : 0;
                lines.push_back(FormatBeam(left->second.line));
                leaves.erase(left);
            }
            // The stacks never fall while the aura lasts, so fewer than before is a new turn.
            auto const [it, fresh] = beamTurns.try_emplace(who.guid, BeamTurn{ stacks, nowMs, atPost, false });
            if (!fresh)
                it->second = { stacks, nowMs, atPost, it->second.over && stacks >= it->second.stacks };
        }
        else if (who.entry == Id::Zealot)
        {
            if (maxStacks > 0 && stacks >= maxStacks)
                CountEvolved(who.guid);  // only Corla's beams feed Evolution: her own summon
            auto [it, fresh] = stretches.try_emplace(who.guid, Stretch{ nowMs, nowMs, at });
            Stretch& stretch = it->second;
            if (!fresh && (nowMs < stretch.last || nowMs - stretch.last >= StretchGapMs))
            {
                lines = TellUnbeamed(who.guid, stretch, BeamEnd::Taken);
                stretch = Stretch{ nowMs, nowMs, at };
            }
            stretch.last = nowMs;
            mech.Raise(MechId::ZealotUnbeamedSMax, WholeSeconds(stretch.last - stretch.start));
        }
    }
    else if (spell == Id::TwilightEvolution)
    {
        if (who.IsPlayer() && controlled.insert(who.guid).second)
            mech.Add(MechId::MindControlled);
        if (auto const turn = beamTurns.find(who.guid); who.IsPlayer() && turn != beamTurns.end())
            turn->second.over = true;
    }
    else if (spell == Id::DarkCommand)
    {
        if (who.IsPlayer())
        {
            feared.insert(who.guid);
            if (auto const left = leaves.find(who.guid); left != leaves.end())
                left->second.line.feared = true;
        }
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
    else if (spell == Id::DarkCommand)
        feared.erase(who.guid);
    else if (spell == Id::Evolution && expired)
    {
        auto const turn = beamTurns.find(who.guid);
        bool const held = turn != beamTurns.end() && turn->second.atPost;
        if (corlaFighting && turn != beamTurns.end() && (held || stacks >= Id::BeamLeaveStacks))
            leaves[who.guid] = { nowMs, { instance, pullsSeen[static_cast<std::size_t>(Boss::Corla)], who.guid, held, stacks,
                                          PullMs(Boss::Corla, turn->second.lastMs), std::nullopt, false,
                                          feared.count(who.guid) > 0 } };
        if (stacks < Id::BeamLeaveStacks)
            return;
        mech.Add(held ? MechId::BeamLeft : MechId::BeamLeftOther);
        clocks[who.guid] = { nowMs, held };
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
    if (kind == PlanBeam || kind == PlanKarsh)
        mech.Add(kind == PlanBeam ? MechId::BeamPlans : MechId::KarshPlans);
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
    if (closed || entrants.count(player))
        return;
    bool const line = WritesXp(level, cap);
    if (line)
        ++xpMembers;
    // What was paid before it came in, it got nothing of either.
    entrants.emplace(player, Entrant{ level, needed, cap, 0, Paid(), line ? xpMembers : 0 });
}

void Run::KillRate(uint64_t player, double xpRate)
{
    if (auto const it = entrants.find(player); it != entrants.end())
        it->second.rate = xpRate;
}

void Run::XpGained(uint64_t player, uint32_t amount)
{
    auto const it = entrants.find(player);
    if (closed || it == entrants.end())
        return;
    Entrant& entrant = it->second;
    entrant.gained += amount;
    std::optional<double> const five = entrant.rate ? Tjs::Gained5(amount, *entrant.rate) : std::nullopt;
    entrant.rate.reset();  // one kill's rate pays its one amount
    if (!five)
        entrant.gained5.reset();
    else if (entrant.gained5)
        *entrant.gained5 += *five;
}

std::vector<std::string> Run::Close(uint64_t nowMs)
{
    std::vector<std::string> lines;
    if (closed)
        return lines;
    lines = TrashLines();
    closed = true;
    for (std::size_t i = 0; i < BossCount; ++i)
    {
        uint64_t const stateMs = PullMs(static_cast<Boss>(i), nowMs);
        if (std::optional<FightLine> line = pulls.End(static_cast<Boss>(i), false, nowMs))
        {
            lines.push_back(FormatFight(*line));
            std::vector<std::string> const tankLines = TankLines(*line);
            lines.insert(lines.end(), tankLines.begin(), tankLines.end());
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
            if (static_cast<Boss>(i) == Boss::Corla)
            {
                std::vector<std::string> const hers = CorlaEnded(nowMs);
                lines.insert(lines.end(), hers.begin(), hers.end());
            }
            // The encounter may stay on until the party, raised, has left: a wipe then ended with its last death.
            FightLine ended = *line;
            std::optional<Reading::Wipe> const& wiped = readings[i].wiped;
            if (wiped)
                ended.ms -= std::min(ended.ms, nowMs - std::min(nowMs, wiped->ms));
            std::vector<std::string> const endLines =
                EndLines(static_cast<Boss>(i), ended, wiped ? PullResult::Wipe : PullResult::Lost, stateMs);
            lines.insert(lines.end(), endLines.begin(), endLines.end());
        }
    }
    StopClocks(nowMs);
    for (auto const& [player, entrant] : entrants)
        if (WritesXp(entrant.level, entrant.cap))
        {
            std::optional<uint32_t> five;
            if (entrant.gained5)
                five = static_cast<uint32_t>(std::min(std::round(*entrant.gained5), double(UINT32_MAX)));
            lines.push_back(FormatXpStim({ entrant.member, entrant.level,
                                           static_cast<uint32_t>(std::min<uint64_t>(entrant.gained, UINT32_MAX)), five,
                                           entrant.needed, entrant.deadKills, Paid() }));
        }
    lines.push_back(FormatMech(instance, mech, plansShared));
    return lines;
}

void Run::StopClock(uint64_t player, uint64_t nowMs)
{
    auto const it = clocks.find(player);
    if (it == clocks.end())
        return;
    mech.Raise(it->second.held ? MechId::BeamReturnSMax : MechId::BeamReturnOtherSMax,
               WholeSeconds(nowMs >= it->second.since ? nowMs - it->second.since : 0));
    clocks.erase(it);
}

void Run::StopClocks(uint64_t nowMs)
{
    while (!clocks.empty())
        StopClock(clocks.begin()->first, nowMs);
}
}  // namespace Dojo::Brc
