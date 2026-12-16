// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#pragma once

#include <algorithm>
#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <set>
#include <utility>

#include <nlohmann/json.hpp>

// The offline fixture's per-spell hit readout: what a watched spell landed on each member of the measured raid
// (slots 1-10), and, for a spell that leaves an area (a persistent area aura), each cast's landing: the members it
// was applied to and the ticks it dealt. The runtime feeds it from the core's hooks; this part is pure.
namespace Dojo::SpellHits
{
// Death and Decay, Lady Deathwhisper's (SpellDifficulty 2133: 10N, 25N, 10H, 25H); Fel Lightning, Jaraxxus's (281);
// Rain of Fire, Faerlina's (world spelldifficulty_dbc: 28794, 54099); Poison, Grobbulus's cloud (28158 triggers
// 28241; its 25-man aura 54362 triggers 54363).
inline constexpr std::array<std::uint32_t, 12> Watched{71001, 72108, 72109, 72110, 66528, 67029, 67030, 67031, 28794,
    54099, 28241, 54363};
inline constexpr std::size_t Slots = 10;
inline constexpr std::size_t MaxLandings = 64;
// The members an area was applied to at its landing. In this core a persistent area aura reaches the members under it
// inside its cast, before the cast hook (Spell::_cast -> handle_immediate -> EffectPersistentAA -> _RegisterForTargets
// and _ApplyEffectForTargets -> Unit::_ApplyAura -> OnAuraApply, then OnSpellCast), in one world tick; the counter
// still joins them in either order. A member who walks in later is applied at the aura's next target update, 500 ms
// on, so the window stays under that.
inline constexpr std::uint32_t LandingWindowMs = 250;

// The boss health rows of one observation: one per creature per instance (two copies of an instance can give her the
// same guid, so a straggler's old copy must not hide the new one), at most MaxBossRows.
inline constexpr std::size_t MaxBossRows = 4;

class BossRows
{
public:
    bool Full() const { return _seen.size() >= MaxBossRows; }
    // True for a creature not yet taken in its instance, while there is room.
    bool Take(std::uint32_t instance, std::uint64_t guid) { return !Full() && _seen.insert({instance, guid}).second; }

private:
    std::set<std::pair<std::uint32_t, std::uint64_t>> _seen;
};

inline std::size_t WatchedIndex(std::uint32_t spell)
{
    return std::size_t(std::find(Watched.begin(), Watched.end(), spell) - Watched.begin());
}

inline bool IsWatched(std::uint32_t spell) { return spell && WatchedIndex(spell) < Watched.size(); }

struct Caster
{
    std::uint32_t entry = 0, health = 0, maxHealth = 0, mana = 0;
};

// One cast of an area spell, from its landing (the area's dynamic object) on.
struct Landing
{
    std::uint64_t seq = 0, key = 0;     // key: the area's dynamic object (0: its area is not known)
    std::uint32_t spell = 0, atMs = 0;
    Caster caster;                      // as it was at the landing
    bool cast = false;                  // the cast hook saw it
    std::uint32_t applications = 0, hits = 0;
    std::uint16_t bodies = 0, landed = 0;   // member slots as bits (1 << (slot - 1))
};

class Counter
{
public:
    void Reset() { *this = Counter(); }

    // A landed periodic damage tick on member `slot` (1-10), from the area `key` (0: none known).
    void Tick(std::size_t slot, std::uint32_t spell, std::uint64_t key)
    {
        if (!Member(slot) || !IsWatched(spell))
            return;
        ++_slots[slot - 1][WatchedIndex(spell)].ticks;
        if (Landing* landing = key ? Find(key) : nullptr)
            ++landing->hits;
        else
            ++_unattributed;
    }

    // A landed direct hit on member `slot` (1-10).
    void Hit(std::size_t slot, std::uint32_t spell)
    {
        if (Member(slot) && IsWatched(spell))
            ++_slots[slot - 1][WatchedIndex(spell)].hits;
    }

    // An area aura applied to member `slot` (1-10). In this core a landing's own applications come before its cast
    // hook; whichever arrives first opens its record.
    void Applied(std::size_t slot, std::uint32_t spell, std::uint64_t key, Caster const& caster, std::uint32_t nowMs)
    {
        if (!Member(slot) || !IsWatched(spell) || !key)
            return;
        Landing* landing = Find(key);
        if (!landing)
            landing = &Add(spell, key, caster, nowMs);
        std::uint16_t const bit = std::uint16_t(1u << (slot - 1));
        ++landing->applications;
        landing->bodies |= bit;
        if (nowMs - landing->atMs <= LandingWindowMs)
            landing->landed |= bit;
    }

    // A completed cast. `area`: the spell leaves one; `key` is that area (0: not found). A cast whose area cannot
    // be told apart from an earlier cast's is kept as a landing of its own with no area, and counted.
    void Casted(std::uint32_t spell, bool area, std::uint64_t key, Caster const& caster, std::uint32_t nowMs)
    {
        if (!IsWatched(spell))
            return;
        ++_casts[WatchedIndex(spell)];
        if (!area)
            return;
        Landing* landing = key ? Find(key) : nullptr;
        if (key && !landing)
            landing = &Add(spell, key, caster, nowMs);
        else if (!landing || landing->cast)
        {
            ++_unjoined;
            landing = &Add(spell, 0, caster, nowMs);
        }
        landing->cast = true;
    }

    nlohmann::json Snapshot(std::uint32_t nowMs) const
    {
        nlohmann::json slots = nlohmann::json::array(), casts = nlohmann::json::array();
        nlohmann::json landings = nlohmann::json::array(), watched = nlohmann::json::array();
        for (std::size_t s = 0; s < Slots; ++s)
            for (std::size_t w = 0; w < Watched.size(); ++w)
                if (_slots[s][w].ticks || _slots[s][w].hits)
                    slots.push_back({{"slot", s + 1}, {"spell", Watched[w]}, {"ticks", _slots[s][w].ticks},
                        {"hits", _slots[s][w].hits}});
        for (std::size_t w = 0; w < Watched.size(); ++w)
        {
            watched.push_back(Watched[w]);
            if (_casts[w])
                casts.push_back({{"spell", Watched[w]}, {"casts", _casts[w]}});
        }
        for (Landing const& l : _landings)
            landings.push_back({{"seq", l.seq}, {"spell", l.spell}, {"at_ms", l.atMs},
                {"caster_entry", l.caster.entry}, {"caster_health", l.caster.health},
                {"caster_max_health", l.caster.maxHealth}, {"caster_mana", l.caster.mana}, {"cast", l.cast},
                {"applications", l.applications}, {"bodies", std::popcount(l.bodies)},
                {"landed", std::popcount(l.landed)}, {"hits", l.hits}});
        return {{"format", 1}, {"clock_ms", nowMs}, {"watched", watched}, {"slots", slots}, {"casts", casts},
            {"landings", landings}, {"landings_dropped", _dropped}, {"unjoined_casts", _unjoined},
            {"unattributed_ticks", _unattributed}};
    }

private:
    struct Count
    {
        std::uint32_t ticks = 0, hits = 0;
    };

    static bool Member(std::size_t slot) { return slot >= 1 && slot <= Slots; }

    Landing* Find(std::uint64_t key)
    {
        auto found = std::find_if(_landings.begin(), _landings.end(), [&](Landing const& l) { return l.key == key; });
        return found == _landings.end() ? nullptr : &*found;
    }

    Landing& Add(std::uint32_t spell, std::uint64_t key, Caster const& caster, std::uint32_t nowMs)
    {
        if (_landings.size() == MaxLandings)
        {
            _landings.pop_front();
            ++_dropped;
        }
        Landing landing;
        landing.seq = ++_seq;
        landing.key = key;
        landing.spell = spell;
        landing.atMs = nowMs;
        landing.caster = caster;
        _landings.push_back(landing);
        return _landings.back();
    }

    std::array<std::array<Count, Watched.size()>, Slots> _slots{};
    std::array<std::uint32_t, Watched.size()> _casts{};
    std::deque<Landing> _landings;
    std::uint64_t _seq = 0;
    std::uint32_t _dropped = 0, _unjoined = 0, _unattributed = 0;
};
}
