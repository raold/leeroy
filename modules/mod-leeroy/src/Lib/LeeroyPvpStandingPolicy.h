// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_PVP_STANDING_POLICY_H
#define MOD_LEEROY_PVP_STANDING_POLICY_H

#include <array>
#include <cstdint>
#include <unordered_map>
#include <vector>

namespace Leeroy::PvpStanding
{
// Vanilla brackets, indexed by rank - 1: the share of a faction's eligible characters, best first,
// that may hold at least this rank. Rank 1 is everyone ranked.
constexpr std::array<double, 14> kBracketCutoff = {
    1.0, 0.845, 0.697, 0.566, 0.436, 0.327, 0.228, 0.159, 0.10, 0.06, 0.035, 0.02, 0.008, 0.003};

// The same cutoffs in units of 0.0001, so a percentile is compared with integer math only.
constexpr std::array<std::uint32_t, 14> kBracketCutoffUnits = {
    10000, 8450, 6970, 5660, 4360, 3270, 2280, 1590, 1000, 600, 350, 200, 80, 30};

struct Entry
{
    std::uint32_t guid = 0;
    std::uint8_t team = 0; // 0 Alliance, 1 Horde
    double honor = 0.0;
    std::uint32_t kills = 0;
};

// Rank 0..14 for every input guid. Ineligible (fewer than minKills kills, or no honor) is 0.
std::unordered_map<std::uint32_t, std::uint8_t> AssignRanks(std::vector<Entry> const& entries, std::uint32_t minKills);

// Leeroy.PvpStanding.BotHonorPercent: the share of its honor a character on a random-bot account counts toward its
// standing, since random bots play battlegrounds around the clock (33: as if they played 8 hours a day). 1..100.
constexpr std::uint32_t kDefaultBotHonorPercent = 33;
constexpr std::uint32_t kMinBotHonorPercent = 1;
constexpr std::uint32_t kMaxBotHonorPercent = 100;
std::uint32_t ClampBotHonorPercent(std::uint32_t percent);
// The honor a character counts toward its standing: on a random-bot account honor x percent / 100 (the percent
// clamped), anyone else's whole. At 100 it is the honor itself, bit for bit.
double CountedHonor(double honor, bool botAccount, std::uint32_t botHonorPercent);

// CharTitles id for a rank: Alliance 1..14, Horde 15..28; 0 for rank 0.
std::uint32_t TitleId(std::uint8_t rank, std::uint8_t team);
// Client lifetime rank byte: client rank 5 is rank 1; 0 for rank 0.
std::uint8_t LifetimeRankByte(std::uint8_t rank);
std::uint8_t Highest(std::uint8_t previousHighest, std::uint8_t current);
// A chosen PvP rank title (1..28) follows the new rank (0 if unranked); any other title is kept.
std::uint32_t ChosenTitleAfter(std::uint32_t chosen, std::uint8_t rank, std::uint8_t team);

// Days since the epoch counted in local server time, where a day starts at resetHour.
std::uint32_t DayKey(std::int64_t unixTime, int resetHour);
// The same on seconds already shifted to local time (what DayKey computes after the zone offset).
std::uint32_t DayKeyFromLocalSeconds(std::int64_t localSeconds, int resetHour);
// day is one of the windowDays days ending at today (inclusive).
bool InWindow(std::uint32_t day, std::uint32_t today, std::uint32_t windowDays);
}

#endif
