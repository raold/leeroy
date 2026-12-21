// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Throne of the Tides observer's pure parts: the lines the gate's judge (dojo/leeroy_dojo/realm/tott.py) reads.
// The pull tracker and the boss watch are DojoDungeon's.

#ifndef MOD_DOJO_TOTT_H
#define MOD_DOJO_TOTT_H

#include "DojoDungeon.h"

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>

namespace Dojo::Tott
{
// The bosses, in the instance's encounter order (mod-leeroy's ThroneOfTheTides.h: DATA_LADY_NAZJAR 0 to DATA_OZUMAT
// 3).
enum class Boss : uint8_t
{
    Nazjar,
    Ulthok,
    Ghursha,
    Ozumat
};
inline constexpr std::size_t BossCount = 4;

// S5: the level whose XP a clear is judged by, the judge's XP_LEVEL.
inline constexpr uint32_t XpStimLevel = 81;

char const* BossName(Boss boss);
std::optional<Boss> BossFromName(std::string_view name);

using FightLine = Dungeon::FightLine<Boss>;
std::string FormatFight(FightLine const& line);
// One Ozumat pull: Neptulon's lowest health in it, in percent.
std::string FormatNeptulon(uint32_t pull, bool kill, uint32_t minPct);

// The judge's MECH fields, in its order. Two are rates (IsRate); the rest are counts and flags.
enum class MechId : std::size_t
{
    DoneMask,
    NazjarShields,
    GeyserHits,
    ShockInterrupts,
    FissureStreakSMax,
    ErunakReleasePct,
    ErunakFriendly,
    AbsorbHealPct,
    EnslaveMsMax,
    AgonyInterrupts,
    NeptulonAlive,
    SappersKilled,
    SurgeAll,
    P3Ms,
    P3Dealers,
    P3DealersHit,
    OzumatReach,
    Door1Samples,
    Door1Shut,
    DefenseUsed,
    UlthokSummoned,
    UlthokAfterDefenseMs,
    StallsBeforeUlthok,
    Sentry4Dead,
    Door4Opened,
    Door4AfterMs,
    CorruptionsRead,
    Corruptions65s,
    Corruptions120s,
    CorruptionsNew,
    CharmAfterMsMax,
    Count
};

inline constexpr std::array<char const*, std::size_t(MechId::Count)> MechNames = {
    "done_mask", "nazjar_shields", "geyser_hits", "shock_interrupts", "fissure_streak_s_max", "erunak_release_pct",
    "erunak_friendly", "absorb_heal_pct", "enslave_ms_max", "agony_interrupts", "neptulon_alive", "sappers_killed",
    "surge_all", "p3_ms", "p3_dealers", "p3_dealers_hit", "ozumat_reach", "door1_samples", "door1_shut",
    "defense_used", "ulthok_summoned", "ulthok_after_defense_ms", "stalls_before_ulthok", "sentry4_dead",
    "door4_opened", "door4_after_ms", "corruptions_read", "corruptions_65s", "corruptions_120s", "corruptions_new",
    "charm_after_ms_max"
};
static_assert(
    [] {
        for (char const* name : MechNames)
            if (!name)
                return false;
        return true;
    }(),
    "every mech field has a name");

constexpr bool IsRate(MechId id) { return id == MechId::AbsorbHealPct || id == MechId::OzumatReach; }

struct Mech
{
    std::array<uint32_t, std::size_t(MechId::Count)> values{};  // a rate's slot stays 0: see rates
    std::array<double, std::size_t(MechId::Count)> rates{};

    void Add(MechId id, uint32_t n = 1) { values[std::size_t(id)] += n; }
    void Raise(MechId id, uint32_t value)
    {
        if (value > values[std::size_t(id)])
            values[std::size_t(id)] = value;
    }
    void Set(MechId id, uint32_t value) { values[std::size_t(id)] = value; }
    void Flag(MechId id, bool on) { values[std::size_t(id)] = on ? 1 : 0; }
    void SetRate(MechId id, double value) { rates[std::size_t(id)] = value; }
};

// The mech line closes a run's span and names its instance, which the runner pairs with the dc record (the judge does
// not read it). A rate below zero, not finite or too large is written "invalid", which the judge reads as no data.
std::string FormatMech(uint32_t instance, Mech const& mech);
std::string FormatFlat(uint32_t spell, int32_t amount);
std::string FormatXpStim(uint32_t level, uint32_t gained, uint32_t needed);
}  // namespace Dojo::Tott

#endif
