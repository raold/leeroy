// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoBrc.h"

#include <cmath>

namespace Dojo::Brc
{
namespace
{
constexpr std::array<char const*, BossCount> BossNames = { "romogg", "corla", "karsh", "beauty", "obsidius" };
constexpr uint64_t FlickerWindowMs = 10000;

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
}  // namespace Dojo::Brc
