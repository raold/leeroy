// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoBrc.h"

#include <algorithm>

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

std::string FormatMech(uint32_t instance, Mech const& mech)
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

std::string FormatWipeStim(bool restart, bool obsidiusAttackable, bool engaged)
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

std::string FormatXpStim(uint32_t level, uint32_t gained, uint32_t needed)
{
    return "dojo_brc_stim name=xp level=" + std::to_string(level) + " gained=" + std::to_string(gained) +
           " needed=" + std::to_string(needed);
}

std::string FormatRomogg(RomoggLine const& line)
{
    std::string kills;
    for (uint64_t ms : line.chainKillMs)
        kills += (kills.empty() ? "" : ",") + std::to_string(ms);
    return "dojo_brc_romogg instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " result=" + (line.kill ? "kill" : "wipe") + " ms=" + std::to_string(line.ms) +
           " helpers=" + std::to_string(line.helpers) + " helpers_fighting=" + std::to_string(line.helpersFighting) +
           " chains=" + std::to_string(line.chains) + " chains_killed=" + std::to_string(line.chainsKilled) +
           " chain_kill_ms=" + kills + " skull_begun=" + std::to_string(line.skullBegun) +
           " skull_hits=" + std::to_string(line.skullHits) + " chain_bots=" + std::to_string(line.chainBots) +
           " run_bots=" + std::to_string(line.runBots) + " stuck_bots=" + std::to_string(line.stuckBots);
}

std::string FormatSkull(SkullLine const& line)
{
    return "dojo_brc_skull instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " cast=" + std::to_string(line.cast) + " at_ms=" + std::to_string(line.atMs) +
           " chains_up=" + std::to_string(line.chainsUp) + " in_reach=" + std::to_string(line.inReach) +
           " rooted=" + std::to_string(line.rootedInReach);
}

std::string FormatSkullHit(SkullHitLine const& line)
{
    return "dojo_brc_skull_hit instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " cast=" + std::to_string(line.cast) + " player=" + std::to_string(line.player) + " yd=" + Rate(line.yards) +
           " rooted=" + Bit(line.rooted) + " dmg=" + std::to_string(line.damage) + " hp=" + std::to_string(line.health) +
           " max_hp=" + std::to_string(line.maxHealth);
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
            switch (boss)
            {
                case Boss::Romogg:
                    chainsUp.clear();
                    chainsDead.clear();
                    romoggOpen = true;
                    ++romoggPulls;
                    romoggStart = nowMs;
                    break;
                case Boss::Corla:
                    kicks = 0;
                    beamHits = 0;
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
                lines.push_back(RomoggEnded(*line));
        }
        if (event == BossEvent::Kill)
            KeepKillPull(boss);
        if (boss == Boss::Corla)
            StopClocks(nowMs);
    }
    if (stallBesideRaz)
        mech.Add(MechId::RazStallNear);
    return lines;
}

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

void Run::Cast(uint32_t casterEntry, uint32_t spell)
{
    if (casterEntry == Id::Romogg && spell == Id::Skullcracker)
        mech.Add(MechId::SkullCasts);
    else if (casterEntry == Id::Obsidius && spell == Id::Transformation)
        ++transformations;
}

void Run::Interrupted(uint32_t casterEntry, uint32_t spell)
{
    if (casterEntry == Id::Corla && spell == Id::DarkCommand)
        ++kicks;
}

std::vector<std::string> Run::SkullHit(uint64_t player, double yards, bool rooted, uint32_t damage, uint32_t health,
                                       uint32_t maxHealth)
{
    mech.Add(MechId::SkullHits);
    ++romogg.skullHits;
    return { FormatSkullHit({ instance, CurrentRomoggPull(), romogg.skullBegun, player, yards, rooted, damage, health,
                              maxHealth }) };
}

void Run::ChainUp(uint64_t chain, uint64_t nowMs)
{
    chainsUp.insert(chain);
    if (!romogg.chainsDead.count(chain))
        romogg.chainSeen.emplace(chain, nowMs);
}

void Run::CallForHelpBegins(std::vector<uint64_t> const& fightingNear)
{
    romogg.fightingNear.insert(fightingNear.begin(), fightingNear.end());
}

void Run::CallForHelpHit(std::vector<uint64_t> const& targets)
{
    romogg.helpers.insert(targets.begin(), targets.end());
}

std::vector<std::string> Run::SkullcrackerBegins(uint32_t chainsUpNow, uint32_t inReach, uint32_t rootedInReach,
                                                 uint64_t nowMs)
{
    ++romogg.skullBegun;
    uint64_t const atMs = romoggOpen && nowMs >= romoggStart ? nowMs - romoggStart : 0;
    return { FormatSkull({ instance, CurrentRomoggPull(), romogg.skullBegun, atMs, chainsUpNow, inReach, rootedInReach }) };
}

uint32_t Run::CurrentRomoggPull() const { return romoggOpen ? romoggPulls : romoggPulls + 1; }

// His pull's round-0 line; what the next pull does starts afresh.
std::string Run::RomoggEnded(FightLine const& line)
{
    std::set<uint64_t> chains = romogg.chainsDead;
    for (auto const& sighting : romogg.chainSeen)
        chains.insert(sighting.first);
    uint32_t const fighting = static_cast<uint32_t>(std::count_if(
        romogg.helpers.begin(), romogg.helpers.end(),
        [this](uint64_t helper) { return romogg.fightingNear.count(helper) > 0; }));
    std::string const out = FormatRomogg({ instance, line.pull, line.kill, line.ms,
                                           static_cast<uint32_t>(romogg.helpers.size()), fighting,
                                           static_cast<uint32_t>(chains.size()),
                                           static_cast<uint32_t>(romogg.chainsDead.size()), romogg.chainKillMs,
                                           romogg.skullBegun, romogg.skullHits,
                                           static_cast<uint32_t>(romogg.chainBots.size()),
                                           static_cast<uint32_t>(romogg.runBots.size()),
                                           static_cast<uint32_t>(romogg.stuckBots.size()) });
    romogg = RomoggPull{};
    romoggOpen = false;
    return out;
}

void Run::Evolved(uint64_t zealot)
{
    if (evolved.insert(zealot).second)
        mech.Raise(MechId::ZealotsEvolved, static_cast<uint32_t>(evolved.size()));
}

void Run::Died(Who who, uint64_t nowMs)
{
    if (who.IsPlayer())
        return;
    switch (who.entry)
    {
        case Id::Chain:
            chainsUp.insert(who.guid);
            chainsDead.insert(who.guid);
            if (romogg.chainsDead.insert(who.guid).second)
                if (auto const seen = romogg.chainSeen.find(who.guid); seen != romogg.chainSeen.end())
                    romogg.chainKillMs.push_back(nowMs >= seen->second ? nowMs - seen->second : 0);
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
                                          uint64_t nowMs, uint32_t maxStacks)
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
                Evolved(who.guid);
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

void Run::PlanChanged(uint64_t bot, uint8_t kind, Plan from, Plan to, uint64_t nowMs)
{
    if (kind == PlanChain || kind == PlanSkull)
    {
        if (kind == PlanChain && to == Plan::Go)
            romogg.chainBots.insert(bot);
        else if (kind == PlanSkull && to == Plan::Go)
            romogg.runBots.insert(bot);
        else if (kind == PlanSkull && to == Plan::Stuck)
            romogg.stuckBots.insert(bot);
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
                lines.push_back(RomoggEnded(*line));
        }
    StopClocks(nowMs);
    for (auto const& [player, entrant] : entrants)
        if (entrant.level == XpStimLevel && entrant.level < entrant.cap)
            lines.push_back(FormatXpStim(entrant.level,
                                         static_cast<uint32_t>(std::min<uint64_t>(entrant.gained, UINT32_MAX)),
                                         entrant.needed));
    lines.push_back(FormatMech(instance, mech));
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
