// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_OWNER_PET_H
#define MOD_LEEROY_OWNER_PET_H

// His Water Elemental. Leeroy.WaterElemental.Range: Waterbolt's range for every Water Elemental on the realm, set
// once while the spells load. Leeroy.WaterElemental.OwnerSpellPowerScale / .OwnerHasteScale: two carrier auras on
// his own Water Elemental, and a shorter GCD for its casts. Pure policy, no core types.

#include <array>
#include <cstdint>
#include <vector>

namespace Leeroy::Guild
{
inline constexpr std::uint32_t kWaterElementalEntry = 510;        // the summoned one
inline constexpr std::uint32_t kWaterElementalPermEntry = 37994;  // Glyph of Eternal Water's permanent one
inline constexpr std::array<std::uint32_t, 2> kWaterboltSpells{31707, 72898};
// "Increase Spell Dam 473": SPELL_AURA_MOD_DAMAGE_DONE, every magic school (misc 126).
inline constexpr std::uint32_t kPetSpellPowerCarrier = 43922;
// "Netherwind Presence": SPELL_AURA_MOD_CASTING_SPEED_NOT_STACK.
inline constexpr std::uint32_t kPetHasteCarrier = 44400;
inline constexpr std::uint32_t kPetGcdFloorMs = 250;
inline constexpr std::uint32_t kWaterElementalRangeDefault = 50;
inline constexpr float kPetScaleDefault = 2.0f;
// The core's casting-speed handler turns an amount of 1000 or more into instant casts, not a percentage.
inline constexpr std::int32_t kPetHasteCarrierMax = 999;

bool IsWaterElemental(std::uint32_t entry);
bool IsWaterbolt(std::uint32_t spell);

// One SpellRange.dbc row: [0] hostile, [1] friendly, as the core keeps them.
struct SpellRangeRow
{
    std::uint32_t id = 0;
    float min0 = 0.0f;
    float min1 = 0.0f;
    float max0 = 0.0f;
    float max1 = 0.0f;
};

// The lowest id with no minimum and `yards` as both maxima (50 -> 37); 0 when none does, or for 0 yards (stock).
std::uint32_t PickSpellRange(std::vector<SpellRangeRow> const& rows, std::uint32_t yards);

// A scale does something only above 1 (and never when it is not a number).
bool PetScaleOn(float scale);

// The spell-power carrier's amount: what his pet has without it (total - carrierNow) times (scale - 1), never
// below 0, so the carrier never feeds itself.
std::int32_t PetSpellPowerCarrier(std::int32_t total, std::int32_t carrierNow, float scale);

// The haste carrier's amount in percent: (scale - 1) x 100, 0 when off, at most kPetHasteCarrierMax.
std::int32_t PetHasteCarrier(float scale);

// The GCD his pet's cast speed earns: startRecoveryMs x castSpeedMod, at least floorMs.
std::uint32_t PetGcdMs(std::uint32_t startRecoveryMs, float castSpeedMod, std::uint32_t floorMs);

// The GCD to put in place of the one running now (activeLeftMs left of it, 0 when none): PetGcdMs with
// kPetGcdFloorMs when that is shorter, else 0 (keep it). Never creates a GCD and never lengthens one.
std::uint32_t PetGcdToSet(std::uint32_t startRecoveryMs, float castSpeedMod, std::uint32_t activeLeftMs);
}
#endif
