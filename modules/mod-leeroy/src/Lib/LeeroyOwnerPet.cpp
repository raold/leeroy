// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyOwnerPet.h"

#include <algorithm>
#include <cmath>
#include <limits>

namespace Leeroy::Guild
{
bool IsWaterElemental(std::uint32_t entry)
{
    return entry == kWaterElementalEntry || entry == kWaterElementalPermEntry;
}

bool IsWaterbolt(std::uint32_t spell)
{
    return std::find(kWaterboltSpells.begin(), kWaterboltSpells.end(), spell) != kWaterboltSpells.end();
}

std::uint32_t PickSpellRange(std::vector<SpellRangeRow> const& rows, std::uint32_t yards)
{
    if (!yards)
        return 0;
    float const want = static_cast<float>(yards);
    std::uint32_t best = 0;
    for (SpellRangeRow const& row : rows)
        if (row.id && row.min0 == 0.0f && row.min1 == 0.0f && row.max0 == want && row.max1 == want
            && (!best || row.id < best))
            best = row.id;
    return best;
}

bool PetScaleOn(float scale)
{
    return scale > 1.0f;
}

std::int32_t PetSpellPowerCarrier(std::int32_t total, std::int32_t carrierNow, float scale)
{
    if (!PetScaleOn(scale))
        return 0;
    double const rest = static_cast<double>(total) - static_cast<double>(carrierNow);
    double const amount = rest * (static_cast<double>(scale) - 1.0);
    if (!(amount > 0.0))
        return 0;
    if (amount >= static_cast<double>(std::numeric_limits<std::int32_t>::max()))
        return std::numeric_limits<std::int32_t>::max();
    return static_cast<std::int32_t>(std::llround(amount));
}

std::int32_t PetHasteCarrier(float scale)
{
    if (!PetScaleOn(scale))
        return 0;
    double const percent = (static_cast<double>(scale) - 1.0) * 100.0;
    if (percent >= static_cast<double>(kPetHasteCarrierMax))
        return kPetHasteCarrierMax;
    return static_cast<std::int32_t>(std::llround(percent));
}

std::uint32_t PetGcdMs(std::uint32_t startRecoveryMs, float castSpeedMod, std::uint32_t floorMs)
{
    // Not a number: go by the unhasted GCD rather than the floor.
    if (std::isnan(castSpeedMod))
        return std::max(floorMs, startRecoveryMs);
    double const ms = static_cast<double>(startRecoveryMs) * static_cast<double>(castSpeedMod);
    if (!(ms > 0.0))
        return floorMs;
    if (ms >= static_cast<double>(std::numeric_limits<std::uint32_t>::max()))
        return std::numeric_limits<std::uint32_t>::max();
    return std::max(floorMs, static_cast<std::uint32_t>(std::llround(ms)));
}

std::uint32_t PetGcdToSet(std::uint32_t startRecoveryMs, float castSpeedMod, std::uint32_t activeLeftMs)
{
    if (!startRecoveryMs || !activeLeftMs)
        return 0;
    std::uint32_t const gcd = PetGcdMs(startRecoveryMs, castSpeedMod, kPetGcdFloorMs);
    return gcd < activeLeftMs ? gcd : 0;
}
}
