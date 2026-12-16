// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyPvpStandingPolicy.h"

#include <algorithm>
#include <ctime>

namespace Leeroy::PvpStanding
{
namespace
{
std::uint8_t RankForPosition(std::uint64_t position, std::uint64_t count)
{
    for (int rank = 14; rank >= 2; --rank)
        if (position * 10000 <= std::uint64_t(kBracketCutoffUnits[rank - 1]) * count)
            return std::uint8_t(rank);
    return 1;
}

// Days from 1970-01-01 to a civil date (proleptic Gregorian).
std::int64_t DaysFromCivil(std::int64_t y, unsigned m, unsigned d)
{
    y -= m <= 2;
    std::int64_t const era = (y >= 0 ? y : y - 399) / 400;
    unsigned const yoe = unsigned(y - era * 400);
    unsigned const doy = (153 * (m > 2 ? m - 3 : m + 9) + 2) / 5 + d - 1;
    unsigned const doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + std::int64_t(doe) - 719468;
}
}

std::unordered_map<std::uint32_t, std::uint8_t> AssignRanks(std::vector<Entry> const& entries, std::uint32_t minKills)
{
    std::unordered_map<std::uint32_t, std::uint8_t> ranks;
    ranks.reserve(entries.size());
    std::vector<Entry const*> teams[2];
    for (Entry const& e : entries)
    {
        ranks[e.guid] = 0;
        if (e.kills >= minKills && e.honor > 0.0)
            teams[e.team ? 1 : 0].push_back(&e);
    }
    for (auto& team : teams)
    {
        std::sort(team.begin(), team.end(), [](Entry const* a, Entry const* b) {
            if (a->honor != b->honor)
                return a->honor > b->honor;
            return a->guid < b->guid;
        });
        std::uint64_t const count = team.size();
        std::uint8_t rank = 0;
        for (std::uint64_t i = 0; i < count; ++i)
        {
            if (i == 0 || team[i]->honor != team[i - 1]->honor)
                rank = RankForPosition(i + 1, count);
            ranks[team[i]->guid] = rank;
        }
    }
    return ranks;
}

std::uint32_t ClampBotHonorPercent(std::uint32_t percent)
{
    return std::clamp(percent, kMinBotHonorPercent, kMaxBotHonorPercent);
}

double CountedHonor(double honor, bool botAccount, std::uint32_t botHonorPercent)
{
    std::uint32_t const percent = ClampBotHonorPercent(botHonorPercent);
    if (!botAccount || percent == kMaxBotHonorPercent)
        return honor;
    return honor * percent / 100.0;
}

std::uint32_t TitleId(std::uint8_t rank, std::uint8_t team)
{
    if (rank == 0)
        return 0;
    return std::uint32_t(rank) + (team ? 14u : 0u);
}

std::uint8_t LifetimeRankByte(std::uint8_t rank)
{
    return rank == 0 ? std::uint8_t(0) : std::uint8_t(rank + 4);
}

std::uint8_t Highest(std::uint8_t previousHighest, std::uint8_t current)
{
    return std::max(previousHighest, current);
}

std::uint32_t ChosenTitleAfter(std::uint32_t chosen, std::uint8_t rank, std::uint8_t team)
{
    if (chosen >= 1 && chosen <= 28)
        return TitleId(rank, team);
    return chosen;
}

std::uint32_t DayKeyFromLocalSeconds(std::int64_t localSeconds, int resetHour)
{
    std::int64_t const shifted = localSeconds - std::int64_t(resetHour) * 3600;
    std::int64_t day = shifted / 86400;
    if (shifted % 86400 < 0)
        --day;
    return day < 0 ? 0 : std::uint32_t(day);
}

std::uint32_t DayKey(std::int64_t unixTime, int resetHour)
{
    std::time_t const t = std::time_t(unixTime);
    std::tm local{};
#ifdef _WIN32
    if (localtime_s(&local, &t) != 0)
        return DayKeyFromLocalSeconds(unixTime, resetHour);
#else
    if (!localtime_r(&t, &local))
        return DayKeyFromLocalSeconds(unixTime, resetHour);
#endif
    std::int64_t const localSeconds =
        DaysFromCivil(std::int64_t(local.tm_year) + 1900, unsigned(local.tm_mon + 1), unsigned(local.tm_mday)) * 86400
        + local.tm_hour * 3600 + local.tm_min * 60 + local.tm_sec;
    return DayKeyFromLocalSeconds(localSeconds, resetHour);
}

bool InWindow(std::uint32_t day, std::uint32_t today, std::uint32_t windowDays)
{
    return day <= today && std::uint64_t(today) - day < windowDays;
}
}
