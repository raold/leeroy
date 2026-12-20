// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyLevelFollowPolicy.h"
#include "LeeroySwitch.h"
#include "TestHarness.h"

#include <cstdint>
#include <cstdio>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

// Game, config and database boundaries only. The journal, the restore and the reload come from src/Guild/LevelFollow.cpp.
using uint8 = std::uint8_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace LevelFollowAdapter
{
using namespace Leeroy;
using namespace Leeroy::Guild;

std::string Fill(std::string text) { return text; }
template <typename First, typename... Rest>
std::string Fill(std::string text, First const& first, Rest const&... rest)
{
    auto const at = text.find("{}");
    CHECK(at != std::string::npos);
    auto tail = Fill(text.substr(at + 2), rest...);
    return text.substr(0, at) + std::to_string(first) + tail;
}

struct Journal { std::uint32_t oldLevel = 0, newLevel = 0; std::uint64_t liftedTs = 0; };
struct Stored
{
    std::map<std::uint32_t, Journal> journal;
    std::map<std::uint32_t, std::uint32_t> level;
} stored;

void Run(std::string const& sql)
{
    unsigned guid = 0;
    unsigned long long ts = 0;
    int const read = std::sscanf(sql.c_str(),
        "DELETE FROM `leeroy_level_journal` WHERE `guid` = %u AND `lifted_ts` = %llu", &guid, &ts);
    CHECK(read >= 1);
    auto const row = stored.journal.find(guid);
    if (row != stored.journal.end() && (read == 1 || row->second.liftedTs == ts))
        stored.journal.erase(row);
}

struct Field
{
    std::uint64_t value = 0;
    template <typename T> T Get() const { return static_cast<T>(value); }
};
struct Result
{
    std::vector<std::vector<Field>> rows;
    std::size_t at = 0;
    Field const* Fetch() const { return rows[at].data(); }
    bool NextRow() { return ++at < rows.size(); }
};
struct Transaction
{
    std::vector<std::function<void()>> steps;
    template <typename... Args> void Append(std::string const& sql, Args const&... args)
    {
        steps.push_back([text = Fill(sql, args...)] { Run(text); });
    }
};
using CharacterDatabaseTransaction = std::shared_ptr<Transaction>;
struct FakeDatabase
{
    std::vector<CharacterDatabaseTransaction> queue;
    CharacterDatabaseTransaction BeginTransaction() { return std::make_shared<Transaction>(); }
    void CommitTransaction(CharacterDatabaseTransaction transaction) { queue.push_back(std::move(transaction)); }
    template <typename... Args> void DirectExecute(std::string const& sql, Args const&... args)
    {
        Run(Fill(sql, args...));
    }
    std::unique_ptr<Result> Query(std::string const&)
    {
        auto result = std::make_unique<Result>();
        for (auto const& [guid, row] : stored.journal)
            result->rows.push_back({{guid}, {row.oldLevel}, {row.newLevel}, {row.liftedTs}});
        return result->rows.empty() ? nullptr : std::move(result);
    }
    void Work()
    {
        for (auto const& transaction : std::exchange(queue, {}))
            for (auto const& step : transaction->steps)
                step();
    }
    void Crash() { queue.clear(); }
} CharacterDatabase;

struct Player
{
    std::uint32_t guid = 42, level = 85;
    bool IsAlive() const { return true; }
    bool IsInCombat() const { return false; }
    bool IsBeingTeleported() const { return false; }
    std::uint32_t GetLevel() const { return level; }
    void SaveToDB(CharacterDatabaseTransaction const& transaction, bool, bool) const
    {
        transaction->steps.push_back([id = guid, now = level] { stored.level[id] = now; });
    }
    void SaveToDB(bool create, bool logout) const
    {
        auto transaction = CharacterDatabase.BeginTransaction();
        SaveToDB(transaction, create, logout);
        CharacterDatabase.CommitTransaction(transaction);
    }
} member;

Player* FindOnline(std::uint32_t guid) { return guid == member.guid ? &member : nullptr; }
Player* FollowedHuman() { return nullptr; }
bool WithHim(Player*, Player*) { return false; }
bool EnsureJournal() { return true; }
bool SetLevelTo(Player* player, std::uint32_t level) { player->level = level; return true; }

struct FakeConfig
{
    std::map<std::string, std::string> values;
    template <typename T> T GetOption(std::string const& key, T const& fallback, bool = true) const
    {
        auto const found = values.find(key);
        if (found == values.end())
            return fallback;
        if constexpr (std::is_same_v<T, bool>)
        {
            auto const read = Leeroy::ReadSwitch(found->second, fallback);
            return read.invalid ? fallback : read.on;   // as the core's own GetOption<bool>
        }
        else
            return found->second;
    }
} config;
FakeConfig* const sConfigMgr = &config;

int warnings = 0;
#define LOG_INFO(...) do { } while (false)
#define LOG_WARN(...) do { ++warnings; } while (false)

bool enabled = false;
std::set<std::uint32_t> maps, refused;
std::uint32_t untilPass = 0;

#include "LevelFollowJournalRow.inc"
#include "LevelFollowReadJournal.inc"
#include "LevelFollowRestore.inc"
#include "LevelFollowReload.inc"

void Lifted(std::uint64_t ts)
{
    stored = {};
    CharacterDatabase.queue.clear();
    member = {};
    stored.level[42] = 85;
    stored.journal[42] = {80, 85, ts};
}
}

using namespace LevelFollowAdapter;

LEEROY_TEST(LevelFollowRestore_ACrashBeforeTheSaveKeepsTheRecordOfHerOldLevel)
{
    Lifted(1000);
    CHECK_EQ(Restore(ReadJournal().at(0)), "");
    CHECK_EQ(member.level, 80u);
    CharacterDatabase.Crash();
    CHECK_EQ(stored.level.at(42), 85u);
    CHECK_EQ(stored.journal.count(42), 1u);
}

LEEROY_TEST(LevelFollowRestore_OnceTheSaveIsInTheRecordIsGone)
{
    Lifted(1000);
    CHECK_EQ(Restore(ReadJournal().at(0)), "");
    CharacterDatabase.Work();
    CHECK_EQ(stored.level.at(42), 80u);
    CHECK_EQ(stored.journal.count(42), 0u);
}

// Asked twice before the first save is in: she is back at 80 in the game, but not yet in the database.
LEEROY_TEST(LevelFollowRestore_AskingAgainDoesNotDropTheRecordEarly)
{
    Lifted(1000);
    auto const row = ReadJournal().at(0);
    CHECK_EQ(Restore(row), "");
    CHECK_EQ(Restore(row), "");
    CharacterDatabase.Crash();
    CHECK_EQ(stored.level.at(42), 85u);
    CHECK_EQ(stored.journal.count(42), 1u);
}

LEEROY_TEST(LevelFollowRestore_ALiftBeforeTheSaveKeepsItsOwnRecord)
{
    Lifted(1000);
    CHECK_EQ(Restore(ReadJournal().at(0)), "");
    stored.journal.at(42).liftedTs = 2000;      // RecordLift writes at once, with the same old level
    CharacterDatabase.Work();
    CHECK_EQ(stored.journal.count(42), 1u);
}

LEEROY_TEST(LevelFollowReload_OnlyAReadableValueOrNoValueTurnsItOn)
{
    struct { std::optional<std::string> value; bool on; int warned; } const cases[] = {
        {std::nullopt, true, 0}, {"1", true, 0}, {"0", false, 0}, {"", false, 1}, {"2", false, 1}, {"maybe", false, 1}};
    for (auto const& one : cases)
    {
        config.values.clear();
        if (one.value)
            config.values["Leeroy.LevelFollow.Enable"] = *one.value;
        warnings = 0;
        ReloadLevelFollow();
        CHECK_EQ(enabled, one.on);
        CHECK_EQ(warnings, one.warned);
        CHECK(maps == std::set<std::uint32_t>({645, 960}));
    }
}
