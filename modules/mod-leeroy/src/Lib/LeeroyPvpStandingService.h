// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_PVP_STANDING_SERVICE_H
#define MOD_LEEROY_PVP_STANDING_SERVICE_H

#include <array>
#include <cstdint>
#include <map>
#include <mutex>
#include <optional>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

// The standing service's decisions and SQL (Guild/PvpStanding.cpp is the adapter), on top of the bracket policy
// in LeeroyPvpStandingPolicy.h.
namespace Leeroy::PvpStanding
{
constexpr std::uint8_t kMaxRank = 14;
constexpr std::uint32_t kRankTitles = 28;      // CharTitles 1..14 Alliance, 15..28 Horde
constexpr std::uint32_t kRankQuestBase = 66100; // hidden quest kRankQuestBase + rank: that rank was reached

// 0 Alliance, 1 Horde; nothing for a race of neither.
std::optional<std::uint8_t> TeamForRace(std::uint8_t race);

// What the apply reads off a character.
struct PlayerRanks
{
    std::uint8_t team = 0;
    std::array<bool, kRankTitles + 1> knownTitle{}; // by CharTitles id 1..28
    std::uint32_t chosenTitle = 0;                  // PLAYER_CHOSEN_TITLE
    std::array<bool, kMaxRank + 1> rankQuest{};     // by rank 1..14: its hidden quest is rewarded
    std::uint8_t lifetimeByte = 0;                  // PLAYER_FIELD_BYTES_OFFSET_LIFETIME_MAX_PVP_RANK
    bool botAccount = false;                        // a random-bot account: no hidden rank quests
};

// The changes that bring a character to its standing. Titles: the current rank's title known, every other
// rank title of either team gone. Gear: the lifetime byte and the hidden quests follow the highest rank
// ever reached, which also counts the quests already rewarded (they are never taken back). The quests are only for
// characters off random-bot accounts (each reward saves the whole character, and today they gate no vendor); random
// bots get the titles, the byte and the HK rank.
struct ApplyPlan
{
    std::uint8_t highest = 0;
    std::uint32_t grantTitle = 0;
    std::vector<std::uint32_t> removeTitles;
    std::uint32_t chosenTitle = 0;
    bool setChosen = false;
    std::uint8_t lifetimeByte = 0;
    bool setLifetimeByte = false;
    std::vector<std::uint32_t> rewardQuests;

    bool TitlesChange() const { return grantTitle != 0 || !removeTitles.empty(); }
    bool Empty() const { return !TitlesChange() && !setChosen && !setLifetimeByte && rewardQuests.empty(); }
};

std::uint8_t HighestRankQuest(PlayerRanks const& player);
ApplyPlan PlanApply(PlayerRanks const& player, std::uint8_t rank, std::uint8_t storedHighest);

// One ledger cell: honor and honorable kills of one character on one day key.
struct LedgerRow
{
    std::uint32_t guid = 0;
    std::uint32_t day = 0;
    double honor = 0.0;
    std::uint32_t kills = 0;
};

// Kills (map threads) and sampled honor (the world thread, logouts), taken whole by the world thread's flush. An
// addition made while a flush takes the cells lands either in the taken batch or in the next one, never in both and
// never in neither.
class PendingLedger
{
public:
    void Add(std::uint32_t guid, std::uint32_t day, double honor, std::uint32_t kills);
    std::vector<LedgerRow> Take();
    bool Empty();

private:
    struct Cell
    {
        double honor = 0.0;
        std::uint32_t kills = 0;
    };
    std::mutex _lock;
    std::map<std::pair<std::uint32_t, std::uint32_t>, Cell> _cells;
};

// When the next recompute is due: at once until one succeeded, then whenever the day key moves on (the clock
// passed the reset hour). A failed read waits retryMs before the next try.
class RecomputeClock
{
public:
    bool Due(std::uint32_t today, std::uint64_t nowMs) const { return (!_done || _day != today) && nowMs >= _retryAt; }
    void Done(std::uint32_t day) { _done = true; _day = day; _retryAt = 0; }
    void Failed(std::uint64_t nowMs, std::uint64_t retryMs) { _retryAt = nowMs + retryMs; }

private:
    bool _done = false;
    std::uint32_t _day = 0;
    std::uint64_t _retryAt = 0;
};

// The honor a character really earned, as the core awards it (kills after the group split and the rate, battleground
// bonus honor, quest honor): PLAYER_FIELD_TODAY_CONTRIBUTION, sampled right after Player::UpdateHonorFields so the
// core's own UTC day rollover (today's value moved into yesterday's, today's reset) has already happened.
std::int64_t UtcDay(std::int64_t unixTime);
struct HonorSample
{
    std::uint32_t today = 0;  // PLAYER_FIELD_TODAY_CONTRIBUTION at the sample
    std::int64_t utcDay = 0;  // the core's UTC day that value belongs to
};
// Earned since last: the same UTC day, the growth (a drop is a reset: the new value is new); the next UTC day, what
// the old day still gained (now in yesterday's field) plus today's; later than that, today's only.
std::uint32_t HonorEarned(HonorSample const& last, std::uint32_t today, std::uint32_t yesterday, std::int64_t utcDay);

// characters' own honor columns as saved, for the one-time seed.
struct CharacterHonor
{
    std::uint32_t guid = 0;
    std::uint32_t todayHonor = 0;
    std::uint32_t yesterdayHonor = 0;
    std::uint32_t todayKills = 0;
    std::uint32_t yesterdayKills = 0;
    std::int64_t logoutTime = 0; // written at every save
};

// The core's own rule (Player::UpdateHonorFields, on UTC days): saved in the current UTC day, the columns are
// today's and yesterday's; saved the day before, the today columns are yesterday's; earlier, nothing counts.
// Today's values go on today's day key, yesterday's on the key before; zero rows are skipped, and so is today's honor
// with no kills and nothing yesterday (the stale value the core keeps after two or more UTC days away).
std::vector<LedgerRow> SeedRows(std::vector<CharacterHonor> const& characters, std::int64_t now, std::uint32_t today);

// A character's window as read back for a recompute.
struct StandingRow
{
    std::uint32_t guid = 0;
    std::uint8_t race = 0;
    double honor = 0.0;
    std::uint32_t kills = 0;
    std::uint8_t storedHighest = 0;
    bool botAccount = false; // on a random-bot account: its honor counts at the bot percent
};

struct Standing
{
    std::uint8_t team = 0;
    std::uint8_t rank = 0;
    std::uint8_t highest = 0;
};

struct RankRow
{
    std::uint32_t guid = 0;
    std::uint8_t team = 0;
    std::uint8_t rank = 0;
    std::uint8_t highest = 0;
    double honor = 0.0; // the counted honor (CountedHonor), as ranked
    std::uint32_t kills = 0;
};

struct Recomputed
{
    std::unordered_map<std::uint32_t, Standing> standings;
    std::vector<RankRow> rows;
    std::uint32_t allianceRanked = 0;
    std::uint32_t hordeRanked = 0;
    std::uint32_t unranked = 0;
    std::uint32_t top14 = 0;
};

// Ranks every row on its counted honor (a random-bot account's at botHonorPercent, CountedHonor; kills unscaled, they
// only gate minKills). Guid 0, a race of neither team and a repeated guid are skipped, so AssignRanks sees each guid
// once. Each guid keeps its highest as the best of the stored one, the previous standing's and the new rank; a
// previous standing the rows no longer name keeps its highest at rank 0.
Recomputed Recompute(std::vector<StandingRow> const& rows,
    std::unordered_map<std::uint32_t, Standing> const& previous, std::uint32_t minKills,
    std::uint32_t botHonorPercent);

// The day keys a window of windowDays ending at today starts at, and the first one the ledger keeps (two windows).
std::uint32_t WindowStart(std::uint32_t today, std::uint32_t windowDays);
std::uint32_t KeepFrom(std::uint32_t today, std::uint32_t windowDays);

// SQL. Every statement is plain text with numbers only; statements are split at rowsPerStatement rows.
extern char const* const kCreateHonorTable;
extern char const* const kCreateRankTable;
extern char const* const kTablesQuery;   // one row: how many of the two tables exist
extern char const* const kCountsQuery;   // one row: ledger rows, rank rows
extern char const* const kSeedQuery;     // a guid 0 row first, so an empty result is a failed read
std::string FormatHonor(double honor);
std::vector<std::string> LedgerStatements(std::vector<LedgerRow> const& rows, std::size_t rowsPerStatement = 500);
// The windowDays complete day keys before today plus today itself (WindowStart(today, windowDays + 1)), so a ranking
// at the reset hour still counts windowDays whole days; a guid 0 row first, likewise.
std::string StandingQuery(std::uint32_t today, std::uint32_t windowDays);
std::vector<std::string> RankStatements(std::vector<RankRow> const& rows, std::uint32_t computedAt,
    std::size_t rowsPerStatement = 500);
std::string RaiseHighestStatement(std::uint32_t guid, Standing const& standing, std::uint32_t computedAt);
std::string PruneStatement(std::uint32_t today, std::uint32_t windowDays); // empty when nothing is old enough
}

#endif
