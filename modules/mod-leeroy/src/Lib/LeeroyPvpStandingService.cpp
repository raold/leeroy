// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyPvpStandingService.h"
#include "LeeroyPvpStandingPolicy.h"

#include <algorithm>
#include <charconv>
#include <cmath>
#include <system_error>
#include <unordered_set>

namespace Leeroy::PvpStanding
{
namespace
{
std::string Join(std::vector<std::string> const& values)
{
    std::string out;
    for (std::string const& value : values)
        out += (out.empty() ? "" : ", ") + value;
    return out;
}

template <typename Row, typename Format>
std::vector<std::string> Batches(std::vector<Row> const& rows, std::size_t rowsPerStatement, std::string const& head,
    std::string const& tail, Format format)
{
    std::vector<std::string> statements;
    std::size_t const size = std::max<std::size_t>(rowsPerStatement, 1);
    for (std::size_t begin = 0; begin < rows.size(); begin += size)
    {
        std::vector<std::string> values;
        for (std::size_t i = begin; i < std::min(rows.size(), begin + size); ++i)
            values.push_back("(" + format(rows[i]) + ")");
        statements.push_back(head + Join(values) + tail);
    }
    return statements;
}
}

std::int64_t UtcDay(std::int64_t unixTime)
{
    std::int64_t day = unixTime / 86400;
    if (unixTime % 86400 < 0)
        --day;
    return day;
}

std::uint32_t HonorEarned(HonorSample const& last, std::uint32_t today, std::uint32_t yesterday, std::int64_t utcDay)
{
    if (utcDay <= last.utcDay)
        return today >= last.today ? today - last.today : today;
    if (utcDay == last.utcDay + 1)
        return (yesterday >= last.today ? yesterday - last.today : 0) + today;
    return today;
}

std::optional<std::uint8_t> TeamForRace(std::uint8_t race)
{
    switch (race)
    {
        case 1: case 3: case 4: case 7: case 11:
            return std::uint8_t(0);
        case 2: case 5: case 6: case 8: case 10:
            return std::uint8_t(1);
        default:
            return std::nullopt;
    }
}

std::uint8_t HighestRankQuest(PlayerRanks const& player)
{
    for (std::uint8_t rank = kMaxRank; rank >= 1; --rank)
        if (player.rankQuest[rank])
            return rank;
    return 0;
}

ApplyPlan PlanApply(PlayerRanks const& player, std::uint8_t rank, std::uint8_t storedHighest)
{
    rank = std::min(rank, kMaxRank);
    ApplyPlan plan;
    plan.highest = Highest(Highest(std::min(storedHighest, kMaxRank), HighestRankQuest(player)), rank);

    std::uint32_t const title = TitleId(rank, player.team);
    if (title && !player.knownTitle[title])
        plan.grantTitle = title;
    for (std::uint32_t id = 1; id <= kRankTitles; ++id)
        if (id != title && player.knownTitle[id])
            plan.removeTitles.push_back(id);

    plan.chosenTitle = ChosenTitleAfter(player.chosenTitle, rank, player.team);
    plan.setChosen = plan.chosenTitle != player.chosenTitle;
    plan.lifetimeByte = LifetimeRankByte(plan.highest);
    plan.setLifetimeByte = plan.lifetimeByte != player.lifetimeByte;
    for (std::uint8_t reached = 1; reached <= plan.highest && !player.botAccount; ++reached)
        if (!player.rankQuest[reached])
            plan.rewardQuests.push_back(kRankQuestBase + reached);
    return plan;
}

void PendingLedger::Add(std::uint32_t guid, std::uint32_t day, double honor, std::uint32_t kills)
{
    if (!std::isfinite(honor) || honor < 0.0)
        honor = 0.0;
    std::lock_guard<std::mutex> guard(_lock);
    Cell& cell = _cells[{guid, day}];
    cell.honor += honor;
    cell.kills += kills;
}

std::vector<LedgerRow> PendingLedger::Take()
{
    std::map<std::pair<std::uint32_t, std::uint32_t>, Cell> cells;
    {
        std::lock_guard<std::mutex> guard(_lock);
        cells.swap(_cells);
    }
    std::vector<LedgerRow> rows;
    rows.reserve(cells.size());
    for (auto const& [key, cell] : cells)
        rows.push_back({key.first, key.second, cell.honor, cell.kills});
    return rows;
}

bool PendingLedger::Empty()
{
    std::lock_guard<std::mutex> guard(_lock);
    return _cells.empty();
}

std::vector<LedgerRow> SeedRows(std::vector<CharacterHonor> const& characters, std::int64_t now, std::uint32_t today)
{
    std::vector<LedgerRow> rows;
    std::unordered_set<std::uint32_t> seen;
    std::int64_t const nowDay = UtcDay(now);
    for (CharacterHonor const& c : characters)
    {
        if (!c.guid || !seen.insert(c.guid).second)
            continue;
        // Back after two or more UTC days, Player::UpdateHonorFields zeroes the kills and yesterday's honor but keeps
        // the old day's today honor, which later saves write with a current logout_time: today's honor with nothing
        // else is that stale value (or pure battleground or quest honor, which goes with it).
        if (c.todayHonor && !c.todayKills && !c.yesterdayKills && !c.yesterdayHonor)
            continue;
        std::int64_t const savedDay = UtcDay(c.logoutTime);
        std::uint32_t honor = 0, kills = 0, yesterdayHonor = 0, yesterdayKills = 0;
        if (savedDay >= nowDay)
        {
            honor = c.todayHonor;
            kills = c.todayKills;
            yesterdayHonor = c.yesterdayHonor;
            yesterdayKills = c.yesterdayKills;
        }
        else if (savedDay == nowDay - 1)
        {
            yesterdayHonor = c.todayHonor;
            yesterdayKills = c.todayKills;
        }
        else
            continue;
        if (honor || kills)
            rows.push_back({c.guid, today, double(honor), kills});
        if ((yesterdayHonor || yesterdayKills) && today > 0)
            rows.push_back({c.guid, today - 1, double(yesterdayHonor), yesterdayKills});
    }
    return rows;
}

Recomputed Recompute(std::vector<StandingRow> const& rows,
    std::unordered_map<std::uint32_t, Standing> const& previous, std::uint32_t minKills,
    std::uint32_t botHonorPercent)
{
    Recomputed out;
    std::vector<Entry> entries;
    std::vector<std::uint8_t> stored;
    std::unordered_set<std::uint32_t> seen;
    for (StandingRow const& row : rows)
    {
        std::optional<std::uint8_t> const team = TeamForRace(row.race);
        if (!row.guid || !team || !seen.insert(row.guid).second)
            continue;
        entries.push_back({row.guid, *team, CountedHonor(row.honor, row.botAccount, botHonorPercent), row.kills});
        stored.push_back(std::min(row.storedHighest, kMaxRank));
    }

    auto const ranks = AssignRanks(entries, minKills);
    for (std::size_t i = 0; i < entries.size(); ++i)
    {
        Entry const& e = entries[i];
        std::uint8_t const rank = std::min(ranks.at(e.guid), kMaxRank);
        std::uint8_t highest = stored[i];
        if (auto const found = previous.find(e.guid); found != previous.end())
            highest = Highest(highest, std::min(found->second.highest, kMaxRank));
        highest = Highest(highest, rank);
        out.standings[e.guid] = {e.team, rank, highest};
        out.rows.push_back({e.guid, e.team, rank, highest, e.honor, e.kills});
        if (rank == 0)
            ++out.unranked;
        else if (e.team)
            ++out.hordeRanked;
        else
            ++out.allianceRanked;
        if (rank == kMaxRank)
            ++out.top14;
    }
    for (auto const& [guid, standing] : previous)
        if (!out.standings.count(guid))
            out.standings[guid] = {standing.team, 0, standing.highest};
    return out;
}

std::uint32_t WindowStart(std::uint32_t today, std::uint32_t windowDays)
{
    std::uint64_t const span = std::max<std::uint32_t>(windowDays, 1);
    std::uint64_t const end = std::uint64_t(today) + 1;
    return end >= span ? std::uint32_t(end - span) : 0;
}

std::uint32_t KeepFrom(std::uint32_t today, std::uint32_t windowDays)
{
    std::uint64_t const span = 2 * std::uint64_t(std::max<std::uint32_t>(windowDays, 1));
    std::uint64_t const end = std::uint64_t(today) + 1;
    return end >= span ? std::uint32_t(end - span) : 0;
}

char const* const kCreateHonorTable =
    "CREATE TABLE IF NOT EXISTS `leeroy_pvp_honor` ("
    "`guid` INT UNSIGNED NOT NULL, "
    "`day` INT UNSIGNED NOT NULL, "
    "`honor` DOUBLE NOT NULL DEFAULT 0, "
    "`kills` INT UNSIGNED NOT NULL DEFAULT 0, "
    "PRIMARY KEY (`guid`, `day`)"
    ") ENGINE=InnoDB COMMENT='mod-leeroy: honor from honorable kills by character and day'";

char const* const kCreateRankTable =
    "CREATE TABLE IF NOT EXISTS `leeroy_pvp_rank` ("
    "`guid` INT UNSIGNED NOT NULL, "
    "`team` TINYINT UNSIGNED NOT NULL DEFAULT 0, "
    "`rank` TINYINT UNSIGNED NOT NULL DEFAULT 0, "
    "`highest` TINYINT UNSIGNED NOT NULL DEFAULT 0, "
    "`honor7` DOUBLE NOT NULL DEFAULT 0, "
    "`kills7` INT UNSIGNED NOT NULL DEFAULT 0, "
    "`computed_at` INT UNSIGNED NOT NULL DEFAULT 0, "
    "PRIMARY KEY (`guid`)"
    ") ENGINE=InnoDB COMMENT='mod-leeroy: PvP rank by standing'";

char const* const kTablesQuery =
    "SELECT COUNT(*) AS `found` FROM information_schema.tables "
    "WHERE table_schema = DATABASE() AND table_name IN ('leeroy_pvp_honor', 'leeroy_pvp_rank')";

char const* const kCountsQuery =
    "SELECT (SELECT COUNT(*) FROM `leeroy_pvp_honor`) AS `honor_rows`, "
    "(SELECT COUNT(*) FROM `leeroy_pvp_rank`) AS `rank_rows`";

char const* const kSeedQuery =
    "SELECT CAST(0 AS UNSIGNED) AS `guid`, CAST(0 AS UNSIGNED) AS `today_honor`, "
    "CAST(0 AS UNSIGNED) AS `yesterday_honor`, CAST(0 AS UNSIGNED) AS `today_kills`, "
    "CAST(0 AS UNSIGNED) AS `yesterday_kills`, CAST(0 AS UNSIGNED) AS `saved_at` "
    "UNION ALL "
    "SELECT CAST(`guid` AS UNSIGNED), CAST(`todayHonorPoints` AS UNSIGNED), CAST(`yesterdayHonorPoints` AS UNSIGNED), "
    "CAST(`todayKills` AS UNSIGNED), CAST(`yesterdayKills` AS UNSIGNED), CAST(`logout_time` AS UNSIGNED) "
    "FROM `characters` WHERE `todayHonorPoints` > 0 OR `todayKills` > 0 "
    "OR `yesterdayHonorPoints` > 0 OR `yesterdayKills` > 0";

std::string FormatHonor(double honor)
{
    if (!std::isfinite(honor) || honor <= 0.0)
        return "0";
    char buffer[64];
    auto const [end, error] = std::to_chars(buffer, buffer + sizeof(buffer), honor);
    if (error != std::errc())
        return "0";
    return std::string(buffer, end);
}

std::vector<std::string> LedgerStatements(std::vector<LedgerRow> const& rows, std::size_t rowsPerStatement)
{
    return Batches(rows, rowsPerStatement,
        "INSERT INTO `leeroy_pvp_honor` (`guid`, `day`, `honor`, `kills`) VALUES ",
        " ON DUPLICATE KEY UPDATE `honor` = `honor` + VALUES(`honor`), `kills` = `kills` + VALUES(`kills`)",
        [](LedgerRow const& row)
        {
            return std::to_string(row.guid) + ", " + std::to_string(row.day) + ", " + FormatHonor(row.honor) + ", "
                + std::to_string(row.kills);
        });
}

std::string StandingQuery(std::uint32_t today, std::uint32_t windowDays)
{
    // The windowDays complete days before today plus today so far: at the reset hour today is seconds old.
    std::uint32_t const from = WindowStart(today, std::max<std::uint32_t>(windowDays, 1) + 1);
    return "SELECT CAST(0 AS UNSIGNED) AS `guid`, CAST(0 AS UNSIGNED) AS `race`, CAST(0 AS UNSIGNED) AS `honor7`, "
        "CAST(0 AS UNSIGNED) AS `kills7`, CAST(0 AS UNSIGNED) AS `highest` "
        "UNION ALL "
        "SELECT CAST(c.`guid` AS UNSIGNED), CAST(c.`race` AS UNSIGNED), "
        "CAST(GREATEST(0, ROUND(COALESCE(h.`honor`, 0))) AS UNSIGNED), CAST(COALESCE(h.`kills`, 0) AS UNSIGNED), "
        "CAST(COALESCE(p.`highest`, 0) AS UNSIGNED) "
        "FROM `characters` c "
        "LEFT JOIN (SELECT `guid`, SUM(`honor`) AS `honor`, SUM(`kills`) AS `kills` FROM `leeroy_pvp_honor` "
        "WHERE `day` >= " + std::to_string(from) + " AND `day` <= " + std::to_string(today)
        + " GROUP BY `guid`) h ON h.`guid` = c.`guid` "
        "LEFT JOIN `leeroy_pvp_rank` p ON p.`guid` = c.`guid` "
        "WHERE h.`guid` IS NOT NULL OR p.`guid` IS NOT NULL";
}

std::vector<std::string> RankStatements(std::vector<RankRow> const& rows, std::uint32_t computedAt,
    std::size_t rowsPerStatement)
{
    return Batches(rows, rowsPerStatement,
        "INSERT INTO `leeroy_pvp_rank` (`guid`, `team`, `rank`, `highest`, `honor7`, `kills7`, `computed_at`) VALUES ",
        " ON DUPLICATE KEY UPDATE `team` = VALUES(`team`), `rank` = VALUES(`rank`), "
        "`highest` = GREATEST(`highest`, VALUES(`highest`)), `honor7` = VALUES(`honor7`), "
        "`kills7` = VALUES(`kills7`), `computed_at` = VALUES(`computed_at`)",
        [computedAt](RankRow const& row)
        {
            return std::to_string(row.guid) + ", " + std::to_string(row.team) + ", " + std::to_string(row.rank) + ", "
                + std::to_string(row.highest) + ", " + FormatHonor(row.honor) + ", " + std::to_string(row.kills) + ", "
                + std::to_string(computedAt);
        });
}

std::string RaiseHighestStatement(std::uint32_t guid, Standing const& standing, std::uint32_t computedAt)
{
    return "INSERT INTO `leeroy_pvp_rank` (`guid`, `team`, `rank`, `highest`, `honor7`, `kills7`, `computed_at`) "
        "VALUES (" + std::to_string(guid) + ", " + std::to_string(standing.team) + ", " + std::to_string(standing.rank)
        + ", " + std::to_string(standing.highest) + ", 0, 0, " + std::to_string(computedAt) + ") "
        "ON DUPLICATE KEY UPDATE `highest` = GREATEST(`highest`, VALUES(`highest`))";
}

std::string PruneStatement(std::uint32_t today, std::uint32_t windowDays)
{
    std::uint32_t const keep = KeepFrom(today, windowDays);
    if (!keep)
        return {};
    return "DELETE FROM `leeroy_pvp_honor` WHERE `day` < " + std::to_string(keep);
}
}
