// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoBrc.h"

#include <algorithm>
#include <cmath>

namespace Dojo::Brc
{
namespace
{
constexpr std::array<char const*, BossCount> BossNames = { "romogg", "corla", "karsh", "beauty", "obsidius" };
constexpr uint64_t FlickerWindowMs = 10000;
// A zealot's beam feeds it every 0.4 s while nobody stands in it; a gap this long means somebody held it meanwhile.
constexpr uint64_t StretchGapMs = 1000;

// The *_s_max counters' whole seconds, rounded up: a bar on them never passes a time over it.
uint32_t WholeSeconds(uint64_t ms) { return static_cast<uint32_t>((ms + 999) / 1000); }

std::string Rate(double value)
{
    if (!std::isfinite(value) || value < 0.0 || value > 1e12)
        return "invalid";
    uint64_t const hundredths = static_cast<uint64_t>(std::llround(value * 100.0));
    std::string fraction = std::to_string(hundredths % 100);
    if (fraction.size() < 2)
        fraction.insert(0, 1, '0');
    return std::to_string(hundredths / 100) + "." + fraction;
}

std::string Bit(bool on) { return on ? "1" : "0"; }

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

bool Pulls::Engage(Boss boss, uint64_t nowMs)
{
    State& state = bosses[static_cast<std::size_t>(boss)];
    if (state.open)
        return false;
    state.open = true;
    state.start = nowMs;
    state.lossPct = 0.0;
    ++state.pulls;
    return true;
}

void Pulls::TankLoss(Boss boss, uint32_t damage, uint32_t maxHealth)
{
    State& state = bosses[static_cast<std::size_t>(boss)];
    if (state.open && maxHealth > 0)
        state.lossPct += 100.0 * damage / maxHealth;
}

std::optional<FightLine> Pulls::End(Boss boss, bool kill, uint64_t nowMs)
{
    State& state = bosses[static_cast<std::size_t>(boss)];
    if (!state.open)
        return std::nullopt;
    state.open = false;
    uint64_t const ms = nowMs >= state.start ? nowMs - state.start : 0;
    double const seconds = static_cast<double>(ms > 0 ? ms : 1) / 1000.0;
    return FightLine{ boss, state.pulls, kill, ms, state.lossPct / seconds };
}

void Pulls::Clear() { bosses = {}; }

std::vector<std::pair<Boss, BossEvent>> BossWatch::Observe(std::array<uint8_t, BossCount> const& states)
{
    constexpr uint8_t NotStarted = 0, InProgress = 1, Fail = 2, Done = 3;
    std::vector<std::pair<Boss, BossEvent>> events;
    if (!started)
    {
        started = true;
        for (std::size_t i = 0; i < BossCount; ++i)
            ignoring[i] = states[i] != NotStarted && states[i] != Fail && states[i] != Done;
        return events;
    }
    for (std::size_t i = 0; i < BossCount; ++i)
    {
        Boss const boss = static_cast<Boss>(i);
        uint8_t const state = states[i];
        if (ignoring[i])
            ignoring[i] = state != NotStarted && state != Fail && state != Done;
        else if (!open[i])
        {
            if (state == InProgress)
            {
                open[i] = true;
                events.emplace_back(boss, BossEvent::Engage);
            }
        }
        else if (state == Done)
        {
            open[i] = false;
            events.emplace_back(boss, BossEvent::Kill);
        }
        else if (state == NotStarted || state == Fail)
        {
            open[i] = false;
            events.emplace_back(boss, BossEvent::Wipe);
        }
    }
    return events;
}

void BossWatch::Clear()
{
    started = false;
    open = {};
    ignoring = {};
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
            lines.push_back(FormatFight(*line));
        if (event == BossEvent::Kill)
            KeepKillPull(boss);
        if (boss == Boss::Corla)
            StopClocks(nowMs);
    }
    if (stallBesideRaz)
        mech.Add(MechId::RazStallNear);
    return lines;
}

bool OthersRemain(std::vector<Present> const& present, uint64_t leaving)
{
    return std::any_of(present.begin(), present.end(),
                       [leaving](Present const& p) { return p.guid != leaving && p.inWorld; });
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

void Run::SkullHit() { mech.Add(MechId::SkullHits); }

void Run::ChainUp(uint64_t chain) { chainsUp.insert(chain); }

void Run::Evolved(uint64_t zealot)
{
    if (evolved.insert(zealot).second)
        mech.Raise(MechId::ZealotsEvolved, static_cast<uint32_t>(evolved.size()));
}

void Run::Died(Who who, uint64_t /*nowMs*/)
{
    if (who.IsPlayer())
        return;
    switch (who.entry)
    {
        case Id::Chain:
            chainsUp.insert(who.guid);
            chainsDead.insert(who.guid);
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
            lines.push_back(FormatFight(*line));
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
