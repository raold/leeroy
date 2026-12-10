// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_OWNER_AURAS_JOB_H
#define MOD_LEEROY_OWNER_AURAS_JOB_H
#include <cstdint>
namespace Leeroy::Guild
{
// Leeroy.OwnerAuras: the owner's character keeps the listed auras; Leeroy.OwnerPetAuras: his pet and his
// guardians keep theirs (pure policy: LeeroyOwnerAuras). Leeroy.WaterElemental.*: Waterbolt's range, and his Water
// Elemental's spell power, haste and GCD (pure policy: LeeroyOwnerPet). Leeroy.Owner.InstantBolts: his Fireball,
// Frostbolt and Frostfire Bolt cast instantly (pure policy: LeeroyOwnerBolts).
void ReloadOwnerAuras();
void TickOwnerAuras(std::uint32_t diffMs);
// At startup, once the spells are loaded: the one water_elemental_range line.
void ReportWaterElementalRange();
// At startup, once the spells are loaded: the one owner_instant_bolts_carrier (or _invalid) line.
void ReportInstantBolts();
void AddOwnerAuraScripts();
}
#endif
