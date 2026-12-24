// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTott.h"

#include <algorithm>
#include <limits>

namespace Dojo::Tott
{
namespace
{
constexpr std::array<char const*, BossCount> BossNames = { "nazjar", "ulthok", "ghursha", "ozumat" };

// Each Dark Fissure ticks each second as its own caster. A player's streak is the larger of two readings, each a run of
// hits within this of the one before: one fissure's ticks on him, which one clock's jitter cannot cut, and the whole
// seconds his hits from any fissure span, plus the first, which carries the streak from one fissure into the next and
// counts a second spent in two overlapping fissures once, whatever their offset (PM ruling, #688 review r2).
constexpr uint64_t FissureGapMs = 1500;
// C3's corruption readings, after door 4 opened: Unstable Corruption's 60 s timer, its 3 s despawn and 2 s slack, then
// the time a respawn would take.
constexpr uint64_t CorruptionFirstMs = 65000;
constexpr uint64_t CorruptionLastMs = 120000;

using Dungeon::Bit;
using Dungeon::Rate;
namespace Encounter = Dungeon::Encounter;

std::size_t Index(Boss boss) { return static_cast<std::size_t>(boss); }

uint32_t Ms(uint64_t ms) { return static_cast<uint32_t>(std::min<uint64_t>(ms, std::numeric_limits<uint32_t>::max())); }

uint64_t Since(uint64_t from, uint64_t nowMs) { return nowMs >= from ? nowMs - from : 0; }

// A unit's health in whole percent, to the nearest: Erunak is let go at ceil(max / 2), a hair over half of an odd
// maximum, which reads 50. A unit with any health reads at least 1, so 0 means none (or never).
uint32_t NearestPct(uint32_t health, uint32_t maxHealth)
{
    if (health == 0 || maxHealth == 0)
        return 0;
    uint64_t const pct = (uint64_t(health) * 200 + maxHealth) / (uint64_t(maxHealth) * 2);
    return static_cast<uint32_t>(std::max<uint64_t>(pct, 1));
}

// Rounded down, as a floor bar reads it: Neptulon's 29.96% is under 30.
uint32_t FloorPct(uint32_t health, uint32_t maxHealth)
{
    return maxHealth == 0 ? 0 : static_cast<uint32_t>(std::min<uint64_t>(uint64_t(health) * 100 / maxHealth, 100));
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
    return std::string("dojo_tott_fight boss=") + BossName(line.boss) + " pull=" + std::to_string(line.pull) +
           " result=" + (line.kill ? "kill" : "wipe") + " ms=" + std::to_string(line.ms) +
           " tank_loss_pct_s=" + Rate(line.tankLossPctPerSecond);
}

std::string FormatEnd(EndLine const& /*line*/) { return {}; }

std::string FormatNeptulon(uint32_t pull, bool kill, uint32_t minPct)
{
    return "dojo_tott_neptulon pull=" + std::to_string(pull) + " result=" + (kill ? "kill" : "wipe") +
           " min_pct=" + std::to_string(minPct);
}

std::string FormatOpen(uint32_t instance) { return "dojo_tott_open instance=" + std::to_string(instance); }

std::string FormatMech(uint32_t instance, Mech const& mech)
{
    std::string line = "dojo_tott_mech instance=" + std::to_string(instance);
    for (std::size_t i = 0; i < MechNames.size(); ++i)
    {
        MechId const id = static_cast<MechId>(i);
        line += std::string(" ") + MechNames[i] + "=" +
                (IsRate(id) ? Rate(mech.rates[i]) : std::to_string(mech.values[i]));
    }
    return line;
}

std::string FormatFlat(uint32_t spell, int32_t amount)
{
    return "dojo_tott_flat spell=" + std::to_string(spell) + " amount=" + std::to_string(amount);
}

std::string FormatEnslave(EnslaveLine const& /*line*/) { return {}; }

std::string FormatXpStim(uint32_t level, uint32_t gained, uint32_t needed, uint32_t /*missed*/)
{
    return "dojo_tott_stim name=xp level=" + std::to_string(level) + " gained=" + std::to_string(gained) +
           " needed=" + std::to_string(needed);
}

std::string FormatWipeStim(uint32_t gossipBackMs, bool phase2, bool /*leftOver*/)
{
    return "dojo_tott_stim name=wipe gossip_back_ms=" + std::to_string(gossipBackMs) + " phase2=" + Bit(phase2);
}

std::string FormatRestartStim(bool ulthokSummoned, bool engaged, bool /*forced*/)
{
    return "dojo_tott_stim name=restart ulthok_summoned=" + Bit(ulthokSummoned) + " engaged=" + Bit(engaged);
}

std::string FormatQuickKillStim(Boss boss, uint32_t killMs, uint32_t aurasLeft)
{
    return std::string("dojo_tott_stim name=quickkill boss=") + BossName(boss) + " kill_ms=" + std::to_string(killMs) +
           " auras_left=" + std::to_string(aurasLeft);
}

std::string FormatSentriesStim(bool door4Open, uint32_t corruptions)
{
    return "dojo_tott_stim name=sentries door4_open=" + Bit(door4Open) + " corruptions=" + std::to_string(corruptions);
}

std::string FormatElevatorStim(uint32_t members, uint32_t reached, uint32_t slowestMs)
{
    return "dojo_tott_stim name=elevator members=" + std::to_string(members) + " reached=" + std::to_string(reached) +
           " slowest_ms=" + std::to_string(slowestMs);
}

std::string FormatRegen(RegenUnit /*unit*/, uint64_t /*maxHealth*/, uint64_t /*half*/, uint64_t /*after*/,
                        uint64_t /*ms*/)
{
    return {};
}

void Run::Engage(Boss boss, uint64_t nowMs)
{
    pulls.Engage(boss, nowMs);
    open[Index(boss)] = true;
    counts[Index(boss)] = PullCounts{};
    if (boss == Boss::Ulthok)
        ulthokEngaged = true;
}

std::vector<std::string> Run::End(Boss boss, bool kill, Sample const& sample, uint64_t nowMs)
{
    std::vector<std::string> lines;
    open[Index(boss)] = false;
    PullCounts const& c = Of(boss);
    std::optional<FightLine> const line = pulls.End(boss, kill, nowMs);
    if (line)
        lines.push_back(FormatFight(*line));
    if (boss == Boss::Ozumat && line)
        lines.push_back(FormatNeptulon(line->pull, kill, c.neptulonMinPct));
    if (boss == Boss::Ghursha)
    {
        // Errs long: from his death, or the second before a wipe was seen, to the first second a player is seen free.
        charmFrom = (kill && c.died) ? *c.died : lastRead.value_or(nowMs);
        charmWatch = sample.charmed;
    }
    if (!kill)
        return lines;
    switch (boss)
    {
        case Boss::Nazjar:
            mech.Set(MechId::NazjarShields, c.shields);
            mech.Set(MechId::GeyserHits, c.geyserHits);
            mech.Set(MechId::ShockInterrupts, c.shockKicks);
            break;
        case Boss::Ulthok:
            ulthokDone = true;
            mech.Set(MechId::FissureStreakSMax, c.fissureMax);
            break;
        case Boss::Ghursha:
            mech.Set(MechId::ErunakReleasePct, c.releasePct);
            mech.Flag(MechId::ErunakFriendly, sample.erunakFriendly);
            mech.SetRate(MechId::AbsorbHealPct, c.absorbPct);
            mech.Set(MechId::AgonyInterrupts, c.agonyKicks);
            break;
        case Boss::Ozumat:
        {
            mech.Flag(MechId::NeptulonAlive, c.neptulonAlive);
            mech.Flag(MechId::SurgeAll, c.surgeAll);
            mech.Set(MechId::SappersKilled, c.sappers);
            mech.Set(MechId::P3Ms, c.phase3 ? Ms(Since(*c.phase3, c.blow.value_or(nowMs))) : 0);
            mech.Set(MechId::P3Dealers, static_cast<uint32_t>(c.dealers.size()));
            mech.Set(MechId::P3DealersHit, static_cast<uint32_t>(std::count_if(
                c.dealers.begin(), c.dealers.end(), [&c](uint64_t dealer) { return c.hitters.count(dealer) > 0; })));
            mech.SetRate(MechId::OzumatReach, c.reach);
            break;
        }
    }
    return lines;
}

std::vector<std::string> Run::Tick(std::array<uint8_t, BossCount> const& states, Sample const& sample, uint64_t nowMs)
{
    std::vector<std::string> lines;
    if (closed)
        return lines;
    for (auto const& [boss, event] : watch.Observe(states))
    {
        if (event == BossEvent::Engage)
        {
            Engage(boss, nowMs);
            continue;
        }
        std::vector<std::string> const ended = End(boss, event == BossEvent::Kill, sample, nowMs);
        lines.insert(lines.end(), ended.begin(), ended.end());
    }
    lastStates = states;
    Read(sample, nowMs);
    return lines;
}

void Run::Read(Sample const& sample, uint64_t nowMs)
{
    bool const first = !started;
    bool useSeen = false;
    started = true;
    if (first)
    {
        defenseBefore = sample.progress >= Id::DefenseSystemUsed;
        ulthokBefore = sample.progress >= Id::UlthokArrived;
    }
    else
    {
        if (!defenseBefore && !defenseAt && sample.progress >= Id::DefenseSystemUsed)
        {
            defenseAt = lastRead.value_or(nowMs);  // C2 errs long: from the second before its use was seen
            useSeen = true;
            mech.Flag(MechId::DefenseUsed, true);
        }
        if (!ulthokBefore && defenseAt && !ulthokSeen && sample.progress >= Id::UlthokArrived)
        {
            ulthokSeen = true;
            mech.Flag(MechId::UlthokSummoned, true);
            mech.Set(MechId::UlthokAfterDefenseMs, Ms(Since(*defenseAt, nowMs)));
        }
    }
    if (defenseAt && !ulthokSeen && sample.stalled && (!wasStalled || useSeen))  // a stall already on counts too
        mech.Add(MechId::StallsBeforeUlthok);
    wasStalled = sample.stalled;

    if (sample.progress >= Id::FirstInvaders && (!ulthokEngaged || ulthokDone))
    {
        mech.Add(MechId::Door1Samples);
        if (!sample.door1Open)
            mech.Add(MechId::Door1Shut);
    }

    if (door4OpenAt)
    {
        for (uint64_t corruption : sample.corruptions)
            if (!lastCorruptions.count(corruption))
                mech.Add(MechId::CorruptionsNew);
        lastCorruptions = sample.corruptions;
        uint64_t const since = Since(*door4OpenAt, nowMs);
        if (!read65 && since >= CorruptionFirstMs)
        {
            read65 = true;
            mech.Set(MechId::Corruptions65s, static_cast<uint32_t>(sample.corruptions.size()));
        }
        if (mech.values[std::size_t(MechId::CorruptionsRead)] == 0 && since >= CorruptionLastMs)
        {
            mech.Set(MechId::Corruptions120s, static_cast<uint32_t>(sample.corruptions.size()));
            mech.Flag(MechId::CorruptionsRead, true);
        }
    }
    else if (fourthSentryAt && door4ShutBefore && sample.door4Open)
    {
        door4OpenAt = nowMs;
        mech.Flag(MechId::Door4Opened, true);
        mech.Set(MechId::Door4AfterMs, Ms(Since(*fourthSentryAt, nowMs)));
        lastCorruptions = sample.corruptions;
    }
    lastDoor4Open = sample.door4Open;

    if (charmFrom)
    {
        for (auto it = charmWatch.begin(); it != charmWatch.end();)
            if (sample.charmed.count(*it))
                ++it;
            else
            {
                mech.Raise(MechId::CharmAfterMsMax, Ms(Since(*charmFrom, nowMs)));
                it = charmWatch.erase(it);
            }
    }

    if (Open(Boss::Ozumat))
    {
        PullCounts& c = Of(Boss::Ozumat);
        if (!c.blow && sample.ozumatBeaten)
            c.blow = nowMs;
        if (!c.blow)
        {
            uint32_t const neptulon =
                sample.neptulonAlive ? FloorPct(sample.neptulonHealth, sample.neptulonMaxHealth) : 0;
            c.neptulonMinPct = std::min(c.neptulonMinPct, neptulon);
            c.neptulonAlive = sample.neptulonAlive;
            c.surgeAll = sample.surgeAll;
            if (sample.ozumatAttackable)
                c.dealers = sample.dealers;
        }
        if (sample.ozumatAttackable)
        {
            if (!c.phase3)
                c.phase3 = lastRead.value_or(nowMs);  // errs long: from the second before it was seen
            c.reach = std::max(c.reach, sample.ozumatReach);
        }
    }
    lastRead = nowMs;
}

void Run::TankDamage(uint32_t damage, uint32_t health, uint32_t maxHealth)
{
    uint32_t const loss = std::min(damage, health);
    for (std::size_t i = 0; i < BossCount; ++i)
        pulls.TankLoss(static_cast<Boss>(i), loss, maxHealth);
}

void Run::Cast(uint32_t casterEntry, uint32_t spell)
{
    if (casterEntry == Id::Nazjar && spell == Id::WaterspoutShield && Open(Boss::Nazjar))
        ++Of(Boss::Nazjar).shields;
}

void Run::CastBegun(uint32_t /*spell*/) { }

void Run::Interrupted(uint32_t casterEntry, uint32_t spell)
{
    if (casterEntry == Id::Nazjar && spell == Id::ShockBlast && Open(Boss::Nazjar))
        ++Of(Boss::Nazjar).shockKicks;
}

void Run::InterruptHit(uint32_t victimEntry, uint64_t nowMs)
{
    if (victimEntry != Id::Ghursha || agonyEnded != nowMs)
        return;
    agonyEnded.reset();
    if (Open(Boss::Ghursha))
        ++Of(Boss::Ghursha).agonyKicks;
}

void Run::Updated(uint32_t entry, uint32_t diff)
{
    if (entry == Id::Ghursha)
        ghurshaUpdateMs = diff;
}

void Run::SpellHit(Who victim, uint32_t spell, uint64_t nowMs, uint64_t caster)
{
    if (!victim.IsPlayer())
        return;
    if (spell == Id::GeyserEruption && Open(Boss::Nazjar))
        ++Of(Boss::Nazjar).geyserHits;
    else if (spell == Id::FissureDamage && Open(Boss::Ulthok))
    {
        PullCounts& c = Of(Boss::Ulthok);
        auto [chain, fresh] = c.fissureChain.try_emplace(victim.guid, nowMs, nowMs);
        auto& [first, last] = chain->second;
        if (fresh || nowMs < last || nowMs - last > FissureGapMs)
            first = nowMs;
        last = nowMs;
        PullCounts::Streak& s = c.fissure[{ victim.guid, caster }];
        if (!s.ticks || nowMs != s.last)  // a tick that hits twice counts once
        {
            if (!s.ticks || nowMs < s.last || nowMs - s.last > FissureGapMs)
                s.ticks = 0;
            ++s.ticks;
            s.last = nowMs;
        }
        c.fissureMax = std::max<uint32_t>({ c.fissureMax, s.ticks, 1 + Ms((last - first) / 1000) });
    }
}

void Run::Heal(uint32_t targetEntry, uint32_t spell, uint32_t amount, uint32_t maxHealth)
{
    if (targetEntry == Id::Ghursha && spell == Id::AbsorbMagicHeal && maxHealth > 0 && Open(Boss::Ghursha))
        Of(Boss::Ghursha).absorbPct += 100.0 * amount / maxHealth;
}

void Run::Damage(uint64_t attacker, uint32_t victimEntry)
{
    if (victimEntry == Id::Ozumat && Open(Boss::Ozumat))
        Of(Boss::Ozumat).hitters.insert(attacker);
}

std::vector<std::string> Run::AuraApplied(Who who, uint32_t spell, uint32_t stacks,
                                          std::vector<int32_t> const& amounts, uint64_t nowMs)
{
    std::vector<std::string> lines;
    if (!who.IsPlayer() || closed)
        return lines;
    if (spell == Id::Enslave)
        enslaved.try_emplace(who.guid, Hold{ nowMs, {} });
    if (stacks <= 1 && std::find(FlatSpells.begin(), FlatSpells.end(), spell) != FlatSpells.end())
        for (int32_t amount : amounts)
            if (flats.emplace(spell, amount).second)
                lines.push_back(FormatFlat(spell, amount));
    return lines;
}

std::vector<std::string> Run::AuraRemoved(Who who, uint32_t spell, uint64_t nowMs, uint32_t /*health*/,
                                          uint32_t /*maxHealth*/)
{
    if (spell == Id::UnrelentingAgony && who.entry == Id::Ghursha)
        agonyEnded = nowMs;
    if (spell != Id::Enslave || !who.IsPlayer())
        return {};
    auto const it = enslaved.find(who.guid);
    if (it == enslaved.end())
        return {};
    EnslaveEnded(Ms(Since(it->second.since, nowMs)), ghurshaUpdateMs);
    enslaved.erase(it);
    return {};
}

void Run::EnslaveEnded(uint32_t ms, uint32_t updateMs)
{
    if (ms <= mech.values[std::size_t(MechId::EnslaveMsMax)])
        return;
    mech.Set(MechId::EnslaveMsMax, ms);
    mech.Set(MechId::EnslaveUpdateMs, updateMs);
}

void Run::Died(Who who, uint64_t nowMs)
{
    if (who.entry == Id::Sapper && Open(Boss::Ozumat))
        ++Of(Boss::Ozumat).sappers;
    if (who.entry == Id::Neptulon && Open(Boss::Ozumat) && !Of(Boss::Ozumat).blow)
        Of(Boss::Ozumat).neptulonMinPct = 0;  // his death fails the attempt before a sample can read it
    if (who.entry == Id::Ghursha && Open(Boss::Ghursha))
        Of(Boss::Ghursha).died = nowMs;
    if (who.entry != Id::Sentry || ++sentriesDead != 4)
        return;
    fourthSentryAt = nowMs;
    door4ShutBefore = started && !lastDoor4Open;
    mech.Flag(MechId::Sentry4Dead, true);
}

void Run::Entered(uint64_t player, uint32_t level, uint32_t needed, uint32_t cap)
{
    if (!closed)
        entrants.emplace(player, Entrant{ level, needed, cap, 0, 0 });
}

void Run::XpGained(uint64_t player, uint32_t amount, uint64_t /*victim*/, std::set<uint64_t> const& /*living*/,
                   uint64_t /*nowMs*/)
{
    auto const it = entrants.find(player);
    if (!closed && it != entrants.end())
        it->second.gained += amount;
}

std::vector<std::string> Run::CloseEnslaves(uint64_t nowMs)
{
    for (auto const& [player, hold] : enslaved)
        EnslaveEnded(Ms(Since(hold.since, nowMs)), 0);  // the run ended it, not his update
    enslaved.clear();
    return {};
}

void Run::CountFree(Hold& /*hold*/) const { }

std::vector<std::string> Run::Close(std::array<uint8_t, BossCount> const& states, Sample const& sample, uint64_t nowMs)
{
    if (closed)
        return {};
    std::vector<std::string> lines = Tick(states, sample, nowMs);
    std::vector<std::string> const rest = Close(nowMs);
    lines.insert(lines.end(), rest.begin(), rest.end());
    return lines;
}

std::vector<std::string> Run::Close(uint64_t nowMs)
{
    std::vector<std::string> lines;
    if (closed)
        return lines;
    for (std::size_t i = 0; i < BossCount; ++i)
        if (open[i])
        {
            std::vector<std::string> const lost = End(static_cast<Boss>(i), false, Sample{}, nowMs);
            lines.insert(lines.end(), lost.begin(), lost.end());
        }
    closed = true;
    if (charmFrom && !charmWatch.empty())  // still charmed as the run closes: read to its close
        mech.Raise(MechId::CharmAfterMsMax, Ms(Since(*charmFrom, nowMs)));
    charmWatch.clear();
    CloseEnslaves(nowMs);
    for (auto const& [player, entrant] : entrants)
        if (entrant.level == XpStimLevel && entrant.level < entrant.cap)
            lines.push_back(FormatXpStim(entrant.level, Ms(entrant.gained), entrant.needed, entrant.missed));
    uint32_t mask = 0;
    for (std::size_t i = 0; i < BossCount; ++i)
        if (lastStates[i] == Encounter::Done)
            mask |= 1u << i;
    mech.Set(MechId::DoneMask, mask);
    lines.push_back(FormatMech(instance, mech));
    return lines;
}
}  // namespace Dojo::Tott
