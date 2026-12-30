// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoTottOzumat.h"

#include "DojoTott.h"

#include <algorithm>
#include <array>
#include <cstddef>

namespace Dojo::Tott
{
namespace
{
uint64_t Into(uint64_t since, uint64_t nowMs) { return nowMs >= since ? nowMs - since : 0; }

std::string Start(char const* tag, uint32_t instance, uint32_t pull)
{
    return std::string("dojo_tott_") + tag + " instance=" + std::to_string(instance) + " pull=" + std::to_string(pull);
}

template <typename T>
std::string OrNa(std::optional<T> const& value)
{
    return value ? std::to_string(*value) : "na";
}
}  // namespace

std::string FormatHurt(HurtLine const& line)
{
    return Start("hurt", line.instance, line.pull) + " phase=" + std::to_string(static_cast<uint32_t>(line.phase)) +
           " player=" + std::to_string(line.player) + " from=" + std::to_string(line.from) +
           " spell=" + OrNa(line.spell) + " hits=" + std::to_string(line.hits) +
           " damage=" + std::to_string(line.damage) + " hit_max=" + std::to_string(line.hitMax);
}

std::string FormatDealt(DealtLine const& /*line*/) { return {}; }

std::string FormatPace(PaceLine const& /*line*/) { return {}; }

std::string FormatSapper(SapperLine const& line)
{
    return Start("sapper", line.instance, line.pull) + " sapper=" + std::to_string(line.sapper) +
           " event=" + (line.died ? "died" : "alive") + " pct=" + Dungeon::Rate(line.pct) +
           " ms=" + std::to_string(line.ms);
}

std::string FormatBeast(BeastLine const& line)
{
    static constexpr std::array<char const*, 4> Events = { "comes", "turns", "died", "gone" };
    return Start("beast", line.instance, line.pull) + " beast=" + std::to_string(line.beast) +
           " event=" + Events[static_cast<std::size_t>(line.event)] + " after=" + OrNa(line.after) +
           " alive=" + std::to_string(line.alive) + " ms=" + std::to_string(line.ms);
}

std::string FormatPuddle(uint32_t instance, uint32_t pull, uint64_t player, uint32_t seconds)
{
    return Start("puddle", instance, pull) + " player=" + std::to_string(player) + " s=" + std::to_string(seconds);
}

std::vector<std::string> OzumatWatch::Read(bool fighting, OzumatNow const& now, uint64_t nowMs)
{
    if (!fighting)
        return End(nowMs);
    if (!open)
    {
        open.emplace();
        open->since = nowMs;
        ++pulls;
    }
    Pull& pull = *open;
    if (now.there)
        pull.phase = std::max(pull.phase, now.attackable ? OzumatPhase::Three : OzumatPhase::Two);
    for (auto const& [guid, pct] : now.sappers)
    {
        Sapper& sapper = pull.sappers[guid];
        if (!sapper.number)
            sapper.number = static_cast<uint32_t>(pull.sappers.size());
        sapper.pct = pct;
    }
    for (uint64_t const player : now.inBlight)
        ++pull.blightS[player];

    std::vector<std::string> lines;
    uint64_t const ms = Into(pull.since, nowMs);
    for (auto it = pull.beasts.begin(); it != pull.beasts.end();)
    {
        if (now.beasts.count(it->first))
        {
            ++it;
            continue;
        }
        Beast const gone = it->second;
        it = pull.beasts.erase(it);
        lines.push_back(FormatBeast({ instance, pulls, gone.number, BeastEvent::Gone, gone.after,
                                      static_cast<uint32_t>(pull.beasts.size()), ms }));
    }
    std::vector<BeastLine> changed;
    for (auto const& [guid, after] : now.beasts)
    {
        auto const [it, fresh] = pull.beasts.try_emplace(guid);
        Beast& beast = it->second;
        if (fresh)
            beast.number = ++pull.beastsSeen;
        else if (beast.after == after)
            continue;
        beast.after = after;
        changed.push_back({ instance, pulls, beast.number, fresh ? BeastEvent::Comes : BeastEvent::Turns, after, 0,
                            ms });
    }
    for (BeastLine& line : changed)
    {
        line.alive = static_cast<uint32_t>(pull.beasts.size());
        lines.push_back(FormatBeast(line));
    }
    return lines;
}

void OzumatWatch::Struck(uint64_t player, uint64_t attacker, uint32_t spell, uint64_t nowMs)
{
    if (open)
        notes[player] = Note{ attacker, spell, nowMs };
}

void OzumatWatch::Hurt(uint64_t player, uint64_t attacker, uint32_t from, uint32_t damage, uint32_t health,
                       uint64_t nowMs)
{
    if (!open)
        return;
    std::optional<uint32_t> spell;
    if (auto const note = notes.find(player); note != notes.end())
    {
        if (note->second.attacker == attacker && note->second.atMs == nowMs)
            spell = note->second.spell;
        notes.erase(note);
    }
    if (!damage)
        return;
    Tally& tally = open->hurt[{ open->phase, player, from, spell }];
    ++tally.hits;
    tally.damage += std::min(damage, health);
    tally.hitMax = std::max(tally.hitMax, damage);
}

void OzumatWatch::Dealt(uint64_t /*player*/, uint32_t /*to*/, uint32_t /*damage*/, uint32_t /*health*/) { }

void OzumatWatch::Acted(uint64_t /*player*/) { }

std::vector<std::string> OzumatWatch::Died(uint64_t guid, uint32_t entry, uint64_t nowMs)
{
    if (!open)
        return {};
    Pull& pull = *open;
    uint64_t const ms = Into(pull.since, nowMs);
    if (entry == Id::Sapper)
    {
        Sapper& sapper = pull.sappers[guid];
        if (sapper.died)
            return {};
        if (!sapper.number)
            sapper.number = static_cast<uint32_t>(pull.sappers.size());
        sapper.died = true;
        return { FormatSapper({ instance, pulls, sapper.number, true, 0.0, ms }) };
    }
    if (entry != Id::BlightBeast)
        return {};
    auto const it = pull.beasts.find(guid);
    if (it == pull.beasts.end())
        return {};
    Beast const beast = it->second;
    pull.beasts.erase(it);
    return { FormatBeast({ instance, pulls, beast.number, BeastEvent::Died, beast.after,
                           static_cast<uint32_t>(pull.beasts.size()), ms }) };
}

std::vector<std::string> OzumatWatch::Close(uint64_t nowMs) { return End(nowMs); }

std::vector<std::string> OzumatWatch::End(uint64_t nowMs)
{
    if (!open)
        return {};
    std::vector<std::string> lines;
    for (auto const& [source, tally] : open->hurt)
    {
        auto const& [phase, player, from, spell] = source;
        lines.push_back(FormatHurt({ instance, pulls, phase, player, from, spell, tally.hits, tally.damage,
                                     tally.hitMax }));
    }
    for (auto const& [player, seconds] : open->blightS)
        lines.push_back(FormatPuddle(instance, pulls, player, seconds));
    for (auto const& entry : open->sappers)
        if (!entry.second.died)
            lines.push_back(FormatSapper({ instance, pulls, entry.second.number, false, entry.second.pct,
                                           Into(open->since, nowMs) }));
    open.reset();
    notes.clear();
    return lines;
}
}  // namespace Dojo::Tott
