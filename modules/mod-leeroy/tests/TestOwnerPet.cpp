// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include <cstdint>
#include <limits>
#include <vector>
// The worldserver includes windows.h before this header; its macros must not break it.
#define near
#define far
#define small char
#define IN
#define OUT
#define OPTIONAL
#define ERROR 0
#define DELETE (0x00010000L)
#define interface struct
#include "LeeroyOwnerPet.h"
#undef near
#undef far
#undef small
#undef IN
#undef OUT
#undef OPTIONAL
#undef ERROR
#undef DELETE
#undef interface
#include "TestHarness.h"

using namespace Leeroy::Guild;

namespace
{
// SpellRange.dbc rows (id, min hostile, min friendly, max hostile, max friendly): the first six as the 3.3.5a
// client ships them, the last two made up.
std::vector<SpellRangeRow> Ranges()
{
    return {
        {1, 0.0f, 0.0f, 0.0f, 0.0f},          // Self Only
        {36, 0.0f, 0.0f, 45.0f, 45.0f},       // Longer Range: Waterbolt's
        {139, 5.0f, 5.0f, 45.0f, 45.0f},      // Long Range Hunter Shoot
        {155, 0.0f, 0.0f, 45.0f, 45.0f},      // Hunter Range (Long)
        {37, 0.0f, 0.0f, 50.0f, 50.0f},       // Extended Range
        {13, 0.0f, 0.0f, 50000.0f, 50000.0f}, // Anywhere
        {200, 0.0f, 5.0f, 60.0f, 60.0f},
        {201, 0.0f, 0.0f, 60.0f, 40.0f},
    };
}

// UNIT_MOD_CAST_SPEED after positive cast-speed percents, as Unit::ApplyCastTimePercentMod multiplies it.
float CastSpeed(std::vector<float> const& percents)
{
    float mod = 1.0f;
    for (float percent : percents)
        mod *= 100.0f / (100.0f + percent);
    return mod;
}
}

LEEROY_TEST(OwnerPet_KnowsHisWaterElementalAndItsWaterbolts)
{
    CHECK(IsWaterElemental(510));
    CHECK(IsWaterElemental(37994));
    CHECK(!IsWaterElemental(0));
    CHECK(!IsWaterElemental(416));      // an imp
    CHECK(!IsWaterElemental(31216));    // a Mirror Image
    CHECK(IsWaterbolt(31707));
    CHECK(IsWaterbolt(72898));
    CHECK(!IsWaterbolt(33395));         // Freeze
    CHECK(!IsWaterbolt(0));
}

LEEROY_TEST(OwnerPet_PicksTheRangeWithNoMinimumAndBothMaxima)
{
    CHECK_EQ(PickSpellRange(Ranges(), 50), 37u);
    // Two rows fit 45 yards; the lower id wins, and 139 has a minimum.
    CHECK_EQ(PickSpellRange(Ranges(), 45), 36u);
    // A row whose friendly side differs, or that has a friendly minimum, never fits.
    CHECK_EQ(PickSpellRange(Ranges(), 60), 0u);
    CHECK_EQ(PickSpellRange(Ranges(), 55), 0u);
    // 0 is stock: no row, even the self-only one with all zeros.
    CHECK_EQ(PickSpellRange(Ranges(), 0), 0u);
    CHECK_EQ(PickSpellRange({}, 50), 0u);
    // An id 0 row is never picked.
    CHECK_EQ(PickSpellRange({{0, 0.0f, 0.0f, 50.0f, 50.0f}}, 50), 0u);
}

LEEROY_TEST(OwnerPet_ScaleIsOnOnlyAboveOne)
{
    CHECK(PetScaleOn(2.0f));
    CHECK(PetScaleOn(1.01f));
    CHECK(!PetScaleOn(1.0f));
    CHECK(!PetScaleOn(0.0f));
    CHECK(!PetScaleOn(-3.0f));
    CHECK(!PetScaleOn(std::numeric_limits<float>::quiet_NaN()));
}

LEEROY_TEST(OwnerPet_SpellPowerCarrierDoublesWhatThePetHasWithoutIt)
{
    // 33% of his 3000 frost spell power (990) plus the keeper's 3000 flat: the carrier adds the same again.
    CHECK_EQ(PetSpellPowerCarrier(3990, 0, 2.0f), 3990);
    // The carrier already on counts out of the total, so it never feeds itself and a stable pet stays put.
    CHECK_EQ(PetSpellPowerCarrier(3990 + 473, 473, 2.0f), 3990);
    CHECK_EQ(PetSpellPowerCarrier(7980, 3990, 2.0f), 3990);
    // His spell power moved: the carrier follows.
    CHECK_EQ(PetSpellPowerCarrier(8100, 3990, 2.0f), 4110);
    CHECK_EQ(PetSpellPowerCarrier(1000, 0, 1.5f), 500);
    CHECK_EQ(PetSpellPowerCarrier(3, 0, 1.5f), 2);      // 1.5 rounds half away from zero
    CHECK_EQ(PetSpellPowerCarrier(1000, 0, 3.0f), 2000);
    // Off, or nothing to scale: 0, never negative.
    CHECK_EQ(PetSpellPowerCarrier(3990, 0, 1.0f), 0);
    CHECK_EQ(PetSpellPowerCarrier(3990, 0, 0.5f), 0);
    CHECK_EQ(PetSpellPowerCarrier(3990, 0, std::numeric_limits<float>::quiet_NaN()), 0);
    CHECK_EQ(PetSpellPowerCarrier(0, 0, 2.0f), 0);
    CHECK_EQ(PetSpellPowerCarrier(-200, 0, 2.0f), 0);   // a debuff outweighs his spell power
    CHECK_EQ(PetSpellPowerCarrier(100, 473, 2.0f), 0);
    // Never past int32.
    CHECK_EQ(PetSpellPowerCarrier(std::numeric_limits<std::int32_t>::max(), std::numeric_limits<std::int32_t>::min(),
        2.0f), std::numeric_limits<std::int32_t>::max());
    CHECK_EQ(PetSpellPowerCarrier(1000, 0, std::numeric_limits<float>::infinity()),
        std::numeric_limits<std::int32_t>::max());
}

LEEROY_TEST(OwnerPet_HasteCarrierIsThePercentAboveOne)
{
    CHECK_EQ(PetHasteCarrier(2.0f), 100);
    CHECK_EQ(PetHasteCarrier(1.5f), 50);
    CHECK_EQ(PetHasteCarrier(3.0f), 200);
    CHECK_EQ(PetHasteCarrier(1.0f), 0);
    CHECK_EQ(PetHasteCarrier(0.0f), 0);
    CHECK_EQ(PetHasteCarrier(std::numeric_limits<float>::quiet_NaN()), 0);
    // 1000 and up would make the core cast instantly instead: capped just under.
    CHECK_EQ(PetHasteCarrier(11.0f), kPetHasteCarrierMax);
    CHECK_EQ(PetHasteCarrier(std::numeric_limits<float>::infinity()), kPetHasteCarrierMax);
}

LEEROY_TEST(OwnerPet_GcdFollowsCastSpeedDownToTheFloor)
{
    // 6560 (+200%) and the doubled haste (+100%): a sixth of Waterbolt's 1.5 s, which is the floor.
    float const both = CastSpeed({200.0f, 100.0f});
    CHECK_EQ(PetGcdMs(1500, both, kPetGcdFloorMs), 250u);
    CHECK_EQ(static_cast<int>(2500.0f * both), 416);   // Waterbolt's 2.5 s cast
    // 6560 alone: 500 ms (the core clamps it to 1000).
    CHECK_EQ(PetGcdMs(1500, CastSpeed({200.0f}), kPetGcdFloorMs), 500u);
    // The doubled haste alone: 750 ms.
    CHECK_EQ(PetGcdMs(1500, CastSpeed({100.0f}), kPetGcdFloorMs), 750u);
    CHECK_EQ(PetGcdMs(1500, 1.0f, kPetGcdFloorMs), 1500u);
    // Faster than the floor still stops at it.
    CHECK_EQ(PetGcdMs(1500, CastSpeed({900.0f, 100.0f}), kPetGcdFloorMs), 250u);
    CHECK_EQ(PetGcdMs(1500, 0.0f, kPetGcdFloorMs), 250u);
    CHECK_EQ(PetGcdMs(1500, -1.0f, kPetGcdFloorMs), 250u);
    // Not a number: the unhasted GCD.
    CHECK_EQ(PetGcdMs(1500, std::numeric_limits<float>::quiet_NaN(), kPetGcdFloorMs), 1500u);
    // A slowed pet gets a longer value (which PetGcdToSet then refuses).
    CHECK_EQ(PetGcdMs(1500, 1.5f, kPetGcdFloorMs), 2250u);
    CHECK_EQ(PetGcdMs(4000000000u, 2.0f, kPetGcdFloorMs), std::numeric_limits<std::uint32_t>::max());
}

LEEROY_TEST(OwnerPet_GcdIsOnlyEverShortened)
{
    float const both = CastSpeed({200.0f, 100.0f});
    // The core just set 1000 (its 1 s minimum): 250 replaces it.
    CHECK_EQ(PetGcdToSet(1500, both, 1000), 250u);
    // A few milliseconds of it already ran: still shorter.
    CHECK_EQ(PetGcdToSet(1500, both, 990), 250u);
    // No GCD running: never creates one.
    CHECK_EQ(PetGcdToSet(1500, both, 0), 0u);
    // Already as short or shorter: kept.
    CHECK_EQ(PetGcdToSet(1500, both, 250), 0u);
    CHECK_EQ(PetGcdToSet(1500, both, 100), 0u);
    // Never lengthens: a slowed pet keeps the core's value.
    CHECK_EQ(PetGcdToSet(1500, 1.5f, 1500), 0u);
    CHECK_EQ(PetGcdToSet(1500, 1.0f, 1000), 0u);
    // A spell with no GCD of its own is left alone.
    CHECK_EQ(PetGcdToSet(0, both, 1000), 0u);
    // 6560 alone: 500 under the core's 1000.
    CHECK_EQ(PetGcdToSet(1500, CastSpeed({200.0f}), 1000), 500u);
}
