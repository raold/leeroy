// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_OWNER_BOLTS_H
#define MOD_LEEROY_OWNER_BOLTS_H

// Leeroy.Owner.InstantBolts: Fireball, Frostbolt and Frostfire Bolt (every rank) cast instantly for the owner's
// character, and only for him, so he can cast them on the move. A hidden passive aura on him carries a -100%
// casting-time spell modifier on the three spells' mage family bits; the core sends that modifier to his client, so
// both sides take the cast as instant. Pure policy, no core types.

#include "LeeroyOwnerAuras.h"

#include <array>
#include <cstdint>
#include <string_view>

namespace Leeroy::Guild
{
// 45365 "Mod Crowd Damage Test": a mage-family test aura, passive (so never sent to a client and never saved),
// hidden and permanent, that nothing on the realm gives anyone (no item, trainer, talent, glyph, item set, script or
// world database row). While the spells load, its one effect becomes the modifier below.
inline constexpr std::uint32_t kInstantBoltsCarrier = 45365;
inline constexpr std::uint32_t kSpellFamilyMage = 3;        // SPELLFAMILY_MAGE
inline constexpr std::uint32_t kEffectApplyAura = 6;        // SPELL_EFFECT_APPLY_AURA
inline constexpr std::uint32_t kAuraAddPctModifier = 108;   // SPELL_AURA_ADD_PCT_MODIFIER
inline constexpr std::uint32_t kTargetUnitCaster = 1;       // TARGET_UNIT_CASTER
inline constexpr std::int32_t kSpellModCastingTime = 10;    // SPELLMOD_CASTING_TIME
inline constexpr std::int32_t kInstantBoltsPct = -100;
// Spell.dbc keeps an amount as base points plus a one-sided die: -101 + 1 = -100.
inline constexpr std::int32_t kInstantBoltsDieSides = 1;
inline constexpr std::int32_t kInstantBoltsBasePoints = kInstantBoltsPct - kInstantBoltsDieSides;

using SpellFamilyFlags = std::array<std::uint32_t, 3>;
// Fireball 0x1 and Frostbolt 0x20 of the first word, Frostfire Bolt 0x1000 of the second. Never 0x8 of the third,
// which Fireball and Frostfire Bolt share with Pyroblast, Presence of Mind and most other mage spells.
inline constexpr SpellFamilyFlags kInstantBoltsMask{0x00000021, 0x00001000, 0x00000000};

// Every rank a mage learns: Fireball 1-16, Frostbolt 1-16, Frostfire Bolt 1-2.
inline constexpr std::array<std::uint32_t, 34> kInstantBoltSpells{
    133, 143, 145, 3140, 8400, 8401, 8402, 10148, 10149, 10150, 10151, 25306, 27070, 38692, 42832, 42833,
    116, 205, 837, 7322, 8406, 8407, 8408, 10179, 10180, 10181, 25304, 27071, 27072, 38697, 42841, 42842,
    44614, 47610};

bool IsInstantBolt(std::uint32_t spell);

// Whether the carrier's modifier reaches a spell of this family and these family flags, as SpellInfo::IsAffected
// decides it for the mage family and kInstantBoltsMask: same family and one shared bit.
bool InstantBoltsReach(std::uint32_t family, SpellFamilyFlags const& flags);

// The carrier as the spell store loaded it, before it is rewritten.
struct CarrierFacts
{
    bool found = false;
    bool passive = false;
    bool permanent = false;         // no duration entry, or an infinite one
    std::uint32_t family = 0;
    std::uint32_t effects = 0;      // effects in use
    std::uint32_t effect = 0;       // the first one's
    std::uint32_t aura = 0;
    std::uint32_t target = 0;       // its first implicit target
    std::uint32_t procFlags = 0;
    std::uint32_t charges = 0;
};

// Why the carrier cannot carry the modifier ("no_carrier", "not_passive", "not_permanent", "not_mage",
// "not_one_modifier", "procs"), or empty when it can: a passive, permanent mage spell whose one effect applies an
// ADD_PCT_MODIFIER aura to its caster and that never procs.
std::string_view InstantBoltsCarrierProblem(CarrierFacts const& facts);

// The unit is his character: a player whose guid counter is Leeroy.HumanGuid (0 names nobody).
bool IsOwnerCharacter(bool player, std::uint64_t counter, std::uint32_t humanGuid);

enum class InstantBoltsStep { None, Apply, Remove };

struct InstantBoltsPlan
{
    InstantBoltsStep step = InstantBoltsStep::None;
    std::string_view reason;   // Remove: "off" or "not_mage"; None: what blocks him, if anything
    // The pass saw him in the world, or logged out (a passive aura goes with the character), so a switch-off sweep is
    // done. Connected but not in the world (a loading screen) is neither: the carrier survives the map change, so the
    // sweep must wait for the next pass.
    bool settled = false;
};

// One pass over his character (`connected`: his character exists, in the world or not). On, a mage, nothing blocking
// him (OwnerAuraBlock) and without the carrier: Apply. With the carrier while off or not a mage: Remove, whatever
// blocks him (out of the world excepted). Else None.
InstantBoltsPlan InstantBoltsNext(bool on, OwnerAuraState const& state, bool connected, bool mage, bool has);

enum class InstantBoltsStray { Drop, Wait, Remove };

// A player queued for getting the carrier who is not him. Logged out (the passive went with the character), him, or
// without it: Drop. Connected but not in the world: Wait, still queued. Else Remove.
InstantBoltsStray InstantBoltsStrayStep(bool connected, bool inWorld, bool his, bool has);

// Leeroy.OwnerAuras and Leeroy.OwnerPetAuras never keep the carrier: with Leeroy.Owner.InstantBolts off, that keeper
// would put back what this one takes off.
OwnerAuraSpell ReserveInstantBoltsCarrier(std::uint32_t spell, OwnerAuraSpell found);
}
#endif
