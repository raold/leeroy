// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_DOJO_COOLDOWNS_H
#define MOD_DOJO_COOLDOWNS_H

// The cooldown reads and resets the runtime makes, on either core. AzerothCore #28578 (in the mod-playerbots fork
// since 2026-11-27) moved a unit's spell, category and global cooldowns into its SpellHistory; an older core keeps
// them on Player and Creature, with a GlobalCooldownMgr. The guard follows mod-leeroy's OwnerAuras port.

#include "Player.h"
#include "SpellInfo.h"
#include "Unit.h"
#if __has_include("SpellHistory.h")
#include "SpellHistory.h"
#define DOJO_SPELL_HISTORY 1
#else
#define DOJO_SPELL_HISTORY 0
#endif

#include <chrono>
#include <cstddef>
#include <cstdint>

namespace Dojo::Cooldowns
{
inline bool HasGcd(Player* player, SpellInfo const* info)
{
#if DOJO_SPELL_HISTORY
    return player->GetSpellHistory()->HasGlobalCooldown(info);
#else
    return player->GetGlobalCooldownMgr().HasGlobalCooldown(info);
#endif
}

// Milliseconds left on the global cooldown of info's category; 0 when none.
inline std::uint32_t GcdMs(Player* player, SpellInfo const* info)
{
#if DOJO_SPELL_HISTORY
    return player->GetSpellHistory()->GetRemainingGlobalCooldown(info);
#else
    return player->GetGlobalCooldownMgr().GetGlobalCooldown(info);
#endif
}

inline void CancelGcd(Player* player, SpellInfo const* info)
{
#if DOJO_SPELL_HISTORY
    player->GetSpellHistory()->CancelGlobalCooldown(info);
#else
    player->GetGlobalCooldownMgr().CancelGlobalCooldown(info);
#endif
}

// Every spell and category cooldown goes, and the client is told.
inline void ClearAll(Player* player)
{
#if DOJO_SPELL_HISTORY
    player->GetSpellHistory()->ResetAllCooldowns();
#else
    player->RemoveAllSpellCooldown();
#endif
}

// The cooldown entries the player holds, one per spell.
inline std::size_t Count(Player const* player)
{
#if DOJO_SPELL_HISTORY
    return player->GetSpellHistory()->GetSpellCooldowns().size();
#else
    return player->GetSpellCooldownMap().size();
#endif
}

// fn(spellId, end, category) for each entry. end is only comparable with another end from the same core: game-time
// milliseconds on an older core, system-clock milliseconds since the epoch with SpellHistory.
template <typename Fn>
inline void ForEach(Player const* player, Fn&& fn)
{
#if DOJO_SPELL_HISTORY
    for (auto const& [spellId, entry] : player->GetSpellHistory()->GetSpellCooldowns())
        fn(spellId, std::uint64_t(std::chrono::duration_cast<std::chrono::milliseconds>(
            entry.CooldownEnd.time_since_epoch()).count()), std::uint32_t(entry.CategoryId));
#else
    for (auto const& [spellId, entry] : player->GetSpellCooldownMap())
        fn(spellId, std::uint64_t(entry.end), std::uint32_t(entry.category));
#endif
}

// Milliseconds before info can be cast again for its own or its category's cooldown; 0 when ready.
inline std::uint32_t RemainingMs(Player const* player, SpellInfo const* info)
{
#if DOJO_SPELL_HISTORY
    return player->GetSpellHistory()->GetRemainingCooldown(info);
#else
    return player->GetSpellCooldownDelay(info->Id);
#endif
}

// Whether a unit (a vehicle base, say) has spellId on cooldown.
inline bool Has(Unit const* unit, std::uint32_t spellId)
{
#if DOJO_SPELL_HISTORY
    return unit->GetSpellHistory()->HasCooldown(spellId);
#else
    return unit->HasSpellCooldown(spellId);
#endif
}
}

#endif
