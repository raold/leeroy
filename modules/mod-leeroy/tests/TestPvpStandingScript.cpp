// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// The real Guild/PvpStanding.cpp (from its namespace on, tests/CMakeLists.txt) against strict fakes: the database
// answers only what a test hands it, synchronous calls fail outside startup, a quest rewarded twice fails.
#include "LeeroyPvpStandingPolicy.h"
#include "LeeroyPvpStandingService.h"
#include "TestHarness.h"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <type_traits>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace PvpStandingBoundary
{
using uint8 = std::uint8_t;
using uint16 = std::uint16_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;
using int32 = std::int32_t;

namespace Leeroy
{
namespace PvpStanding = ::Leeroy::PvpStanding;
}

std::vector<std::string> logs;
template <typename T>
std::string Text(T const& value)
{
    if constexpr (std::is_convertible_v<T const&, std::string_view>)
        return std::string(std::string_view(value));
    else
        return std::to_string(value);
}
inline std::string Fill(std::string_view format) { return std::string(format); }
template <typename T, typename... Rest>
std::string Fill(std::string_view format, T const& value, Rest const&... rest)
{
    std::size_t const at = format.find("{}");
    if (at == std::string_view::npos)
        return std::string(format);
    return std::string(format.substr(0, at)) + Text(value) + Fill(format.substr(at + 2), rest...);
}
template <typename... Args>
void Capture(char const* category, Args const&... args)
{
    CHECK(std::string_view(category) == "module.leeroy");
    logs.push_back(Fill(args...));
}
bool Logged(std::string const& line) { return std::find(logs.begin(), logs.end(), line) != logs.end(); }
std::size_t LoggedCount(std::string const& prefix)
{
    return std::size_t(std::count_if(logs.begin(), logs.end(),
        [&](std::string const& l) { return l.rfind(prefix, 0) == 0; }));
}

// Database.
struct Field
{
    std::string value;
    template <typename T>
    T Get() const { return T(std::stoull(value)); }
};
struct ResultSet
{
    std::vector<std::vector<Field>> rows;
    std::size_t at = 0;
    Field* Fetch() { return rows.at(at).data(); }
    bool NextRow() { return ++at < rows.size(); }
};
using QueryResult = std::shared_ptr<ResultSet>;
using Table = std::vector<std::vector<uint64>>;
QueryResult Result(Table const& rows)
{
    auto result = std::make_shared<ResultSet>();
    for (auto const& row : rows)
    {
        std::vector<Field> fields;
        for (uint64 value : row)
            fields.push_back({std::to_string(value)});
        result->rows.push_back(std::move(fields));
    }
    return result;
}
struct Transaction
{
    std::vector<std::string> statements;
    void Append(std::string const& sql) { statements.push_back(sql); }
};
using CharacterDatabaseTransaction = std::shared_ptr<Transaction>;
struct ReadJob
{
    std::string sql;
    bool done = false;
    QueryResult result;
};
struct WriteJob
{
    std::vector<std::string> statements;
    bool done = false;
    bool ok = true;
};
struct QueryCallback
{
    std::shared_ptr<ReadJob> job;
    std::function<void(QueryResult)> fn;
    QueryCallback&& WithCallback(std::function<void(QueryResult)>&& callback)
    {
        fn = std::move(callback);
        return std::move(*this);
    }
    bool InvokeIfReady()
    {
        if (!job->done)
            return false;
        CHECK(bool(fn));
        if (!fn)
            return true;
        auto callback = std::move(fn);
        fn = nullptr;
        callback(job->result);
        return true;
    }
};
struct TransactionCallback
{
    std::shared_ptr<WriteJob> job;
    std::function<void(bool)> fn;
    void AfterComplete(std::function<void(bool)> callback) & { fn = std::move(callback); }
    bool InvokeIfReady()
    {
        if (!job->done)
            return false;
        CHECK(bool(fn)); // the core calls it unconditionally
        if (!fn)
            return true;
        auto callback = std::move(fn);
        fn = nullptr;
        callback(job->ok);
        return true;
    }
};
struct Database
{
    bool startup = false;                       // synchronous calls are allowed only while starting
    std::function<QueryResult(std::string_view)> answer;
    std::vector<std::string> asked;             // synchronous queries, in order
    std::vector<std::string> direct;            // DirectExecute and DirectCommitTransaction
    std::deque<std::shared_ptr<ReadJob>> reads;
    std::deque<std::shared_ptr<WriteJob>> writes;
    std::vector<std::string> executed;          // Execute
    std::vector<std::string> committed;         // CommitTransaction (fire and forget)

    void DirectExecute(std::string_view sql) { CHECK(startup); direct.emplace_back(sql); }
    QueryResult Query(std::string_view sql)
    {
        CHECK(startup);
        asked.emplace_back(sql);
        return answer ? answer(sql) : QueryResult{};
    }
    CharacterDatabaseTransaction BeginTransaction() { return std::make_shared<Transaction>(); }
    void DirectCommitTransaction(CharacterDatabaseTransaction& transaction)
    {
        CHECK(startup);
        CHECK(!transaction->statements.empty());
        direct.insert(direct.end(), transaction->statements.begin(), transaction->statements.end());
    }
    TransactionCallback AsyncCommitTransaction(CharacterDatabaseTransaction transaction)
    {
        CHECK(!transaction->statements.empty()); // the core fails an empty transaction
        auto job = std::make_shared<WriteJob>();
        job->statements = transaction->statements;
        writes.push_back(job);
        return {job, {}};
    }
    void CommitTransaction(CharacterDatabaseTransaction transaction)
    {
        CHECK(!transaction->statements.empty());
        committed.insert(committed.end(), transaction->statements.begin(), transaction->statements.end());
    }
    QueryCallback AsyncQuery(std::string const& sql)
    {
        auto job = std::make_shared<ReadJob>();
        job->sql = sql;
        reads.push_back(job);
        return {job, {}};
    }
    void Execute(std::string const& sql) { executed.push_back(sql); }
} CharacterDatabase;

// Game objects.
enum TeamId { TEAM_ALLIANCE = 0, TEAM_HORDE = 1, TEAM_NEUTRAL = 2 };
enum QuestStatus { QUEST_STATUS_NONE = 0, QUEST_STATUS_COMPLETE = 1, QUEST_STATUS_INCOMPLETE = 3,
    QUEST_STATUS_REWARDED = 6 };
enum EUnitFields { PLAYER_FIELD_BYTES = 1153, PLAYER_CHOSEN_TITLE = 1189, PLAYER_FIELD_TODAY_CONTRIBUTION = 1206,
    PLAYER_FIELD_YESTERDAY_CONTRIBUTION = 1207 };
std::int64_t gameNow = 20786LL * 86400 + 15 * 3600; // 2026-11-29 15:00 UTC
enum PlayerFieldBytesOffsets { PLAYER_FIELD_BYTES_OFFSET_LIFETIME_MAX_PVP_RANK = 3 };
enum AchievementCriteriaTypes { ACHIEVEMENT_CRITERIA_TYPE_OWN_RANK = 44 };

struct CharTitlesEntry
{
    uint32 ID = 0;
    uint32 bit_index = 0;
};
struct TitleStore
{
    std::map<uint32, CharTitlesEntry> entries;
    CharTitlesEntry const* LookupEntry(uint32 id) const
    {
        auto found = entries.find(id);
        return found == entries.end() ? nullptr : &found->second;
    }
} sCharTitlesStore;

struct Quest
{
    uint32 id = 0;
    bool tracking = true; // 66101..66114 carry QUEST_FLAGS_TRACKING (1024)
};
struct ObjectMgr
{
    std::map<uint32, Quest> quests;
    Quest const* GetQuestTemplate(uint32 id) const
    {
        auto found = quests.find(id);
        return found == quests.end() ? nullptr : &found->second;
    }
} objectMgr;
ObjectMgr* sObjectMgr = &objectMgr;

struct ObjectGuid
{
    uint32 low = 0;
    uint32 GetCounter() const { return low; }
};
struct Object
{
};
struct Player : Object
{
    uint32 guid = 0;
    TeamId team = TEAM_ALLIANCE;
    std::set<uint32> titles; // by bit index
    uint32 chosen = 0;
    std::map<uint32, QuestStatus> quests;
    uint8 lifetime = 0;
    bool logFull = false;
    unsigned ownRankUpdates = 0;
    unsigned rewards = 0;
    uint32 todayHonor = 0;
    uint32 yesterdayHonor = 0;
    std::int64_t lastHonorUpdate = gameNow;
    unsigned honorUpdates = 0;

    // Player::UpdateHonorFields as the core has it: UTC days, rolled over lazily.
    void UpdateHonorFields()
    {
        ++honorUpdates;
        std::int64_t const today = gameNow / 86400 * 86400;
        if (lastHonorUpdate < today)
        {
            if (lastHonorUpdate >= today - 86400)
            {
                yesterdayHonor = todayHonor;
                todayHonor = 0;
            }
            else
                yesterdayHonor = 0; // the core keeps the old today value here (PlayerUpdates.cpp:1226-1231)
        }
        lastHonorUpdate = gameNow;
    }
    // What Player::RewardHonor does to the field (a kill after the split and the rate, BG bonus or quest honor).
    void Earn(uint32 honor)
    {
        UpdateHonorFields();
        todayHonor += honor;
    }

    ObjectGuid GetGUID() const { return {guid}; }
    TeamId GetTeamId(bool original) const
    {
        CHECK(original); // the race's team, not a battleground's
        return team;
    }
    bool HasTitle(CharTitlesEntry const* title) const { return titles.count(title->bit_index) != 0; }
    void SetTitle(CharTitlesEntry const* title, bool lost = false)
    {
        if (lost)
        {
            if (!titles.count(title->bit_index))
                return;
            if (chosen == title->bit_index)
                chosen = 0;
            titles.erase(title->bit_index);
        }
        else
        {
            if (titles.count(title->bit_index))
                return;
            titles.insert(title->bit_index);
        }
        ++ownRankUpdates;
    }
    uint32 GetUInt32Value(uint16 index) const
    {
        switch (index)
        {
            case PLAYER_CHOSEN_TITLE: return chosen;
            case PLAYER_FIELD_TODAY_CONTRIBUTION: return todayHonor;
            case PLAYER_FIELD_YESTERDAY_CONTRIBUTION: return yesterdayHonor;
            default: CHECK(false); return 0;
        }
    }
    void SetCurrentTitle(CharTitlesEntry const* title, bool clear = false) { chosen = clear ? 0 : title->bit_index; }
    uint8 GetByteValue(uint16 index, uint8 offset) const
    {
        CHECK(index == PLAYER_FIELD_BYTES && offset == PLAYER_FIELD_BYTES_OFFSET_LIFETIME_MAX_PVP_RANK);
        return lifetime;
    }
    void SetByteValue(uint16 index, uint8 offset, uint8 value)
    {
        CHECK(index == PLAYER_FIELD_BYTES && offset == PLAYER_FIELD_BYTES_OFFSET_LIFETIME_MAX_PVP_RANK);
        lifetime = value;
    }
    QuestStatus GetQuestStatus(uint32 id) const
    {
        auto found = quests.find(id);
        return found == quests.end() ? QUEST_STATUS_NONE : found->second;
    }
    void AddQuest(Quest const* quest, Object* /*giver*/)
    {
        if (!logFull)
            quests[quest->id] = QUEST_STATUS_INCOMPLETE;
    }
    void RewardQuest(Quest const* quest, uint32 reward, Object* giver, bool announce, bool lfg)
    {
        CHECK(GetQuestStatus(quest->id) != QUEST_STATUS_REWARDED); // never rewarded twice
        CHECK(reward == 0 && giver == this && !announce && !lfg);
        quests[quest->id] = QUEST_STATUS_REWARDED;
        ++rewards;
    }
    void CompleteQuest(uint32 id)
    {
        quests[id] = QUEST_STATUS_COMPLETE;
        Quest const* quest = objectMgr.GetQuestTemplate(id);
        if (quest && quest->tracking)
            RewardQuest(quest, 0, this, false, false);
    }
    void UpdateAchievementCriteria(AchievementCriteriaTypes type)
    {
        CHECK(type == ACHIEVEMENT_CRITERIA_TYPE_OWN_RANK);
        ++ownRankUpdates;
    }
};

// The boundary above the namespace in Guild/PvpStanding.cpp.
enum class Presence { Gone, Away, Here };
std::map<uint32, Player*> world;
std::set<uint32> away;
std::uint64_t steadyMs = 0;
Player* FindForApply(std::uint32_t guid, Presence& presence)
{
    auto found = world.find(guid);
    presence = found == world.end() ? Presence::Gone : away.count(guid) ? Presence::Away : Presence::Here;
    return presence == Presence::Here ? found->second : nullptr;
}
std::vector<std::uint32_t> OnlineGuids()
{
    std::vector<std::uint32_t> guids;
    for (auto const& [guid, player] : world)
        guids.push_back(guid);
    return guids;
}
std::uint64_t NowMs() { return steadyMs; }
std::set<uint32> botAccounts;
bool OnBotAccount(std::uint32_t guid) { return botAccounts.count(guid) != 0; }
bool ipRanksOn = false; // IndividualProgression.VanillaPvpRanks.Enable as the live conf will have it
bool IndividualProgressionRanksOn() { return ipRanksOn; }

namespace GameTime
{
struct Seconds
{
    std::int64_t value;
    std::int64_t count() const { return value; }
};
inline Seconds GetGameTime() { return {gameNow}; }
}

struct LeeroyModule
{
    bool enabled = true;
    struct Config
    {
        bool pvpStandingEnable = true;
        uint32 pvpStandingMinKills = 15;
        uint32 pvpStandingWindowDays = 7;
        uint32 pvpStandingResetHour = 6;
        uint32 pvpStandingBotHonorPercent = 33;
    } cfg;
    static LeeroyModule& Instance()
    {
        static LeeroyModule module;
        return module;
    }
    bool Enabled() const { return enabled; }
    Config const& Config() const { return cfg; }
};

enum WorldHook { WORLDHOOK_ON_UPDATE = 7, WORLDHOOK_ON_STARTUP = 8, WORLDHOOK_ON_SHUTDOWN = 9 };
enum PlayerHook { PLAYERHOOK_ON_LOGIN = 28, PLAYERHOOK_ON_LOGOUT = 30, PLAYERHOOK_ON_VICTIM_REWARD_BEFORE = 37,
    PLAYERHOOK_ON_VICTIM_REWARD_AFTER = 38 };
struct WorldScript
{
    WorldScript(char const*, std::vector<uint16> hooks)
    {
        CHECK(hooks == (std::vector<uint16>{WORLDHOOK_ON_STARTUP, WORLDHOOK_ON_UPDATE, WORLDHOOK_ON_SHUTDOWN}));
    }
    virtual ~WorldScript() = default;
    virtual void OnStartup() { }
    virtual void OnUpdate(uint32) { }
    virtual void OnShutdown() { }
};
struct PlayerScript
{
    PlayerScript(char const*, std::vector<uint16> hooks)
    {
        CHECK(hooks == (std::vector<uint16>{PLAYERHOOK_ON_LOGIN, PLAYERHOOK_ON_LOGOUT,
            PLAYERHOOK_ON_VICTIM_REWARD_BEFORE, PLAYERHOOK_ON_VICTIM_REWARD_AFTER}));
    }
    virtual ~PlayerScript() = default;
    virtual void OnPlayerLogin(Player*) { }
    virtual void OnPlayerLogout(Player*) { }
    virtual void OnPlayerVictimRewardBefore(Player*, Player*, uint32&, int32&) { }
    virtual void OnPlayerVictimRewardAfter(Player*, Player*, uint32&, int32&, float&) { }
};

#define LOG_INFO(...) PvpStandingBoundary::Capture(__VA_ARGS__)
#define LOG_WARN(...) PvpStandingBoundary::Capture(__VA_ARGS__)
#define LOG_ERROR(...) PvpStandingBoundary::Capture(__VA_ARGS__)
#include "PvpStanding.inc"
#undef LOG_INFO
#undef LOG_WARN
#undef LOG_ERROR

namespace Service = Leeroy::Guild;
namespace Policy = ::Leeroy::PvpStanding;

struct Store
{
    uint64 tables = 2;
    uint64 honorRows = 1;
    uint64 rankRows = 1;
    Table seed;
};

struct Rig
{
    Service::PvpStandingWorldScript worldScript;
    Service::PvpStandingPlayerScript hooks;
    std::vector<std::unique_ptr<Player>> players;

    Rig()
    {
        Service::pending.Take();
        Service::active.store(false);
        Service::cacheReady.store(false);
        Service::resetHour.store(6);
        Service::cache.clear();
        Service::queueOrder.clear();
        Service::queued.clear();
        Service::settings = {};
        Service::started = false;
        Service::storeFailed = false;
        Service::warnedRestart = false;
        Service::recomputeClock = {};
        Service::stage = Service::Stage::Idle;
        Service::recomputeFlushed = false;
        Service::recomputeDay = 0;
        Service::flushTimer = 0;
        Service::missingQuests.clear();
        Service::applied = {};
        Service::flushIo.reset();
        Service::rankIo.reset();
        Service::readIo.reset();
        Service::samples.clear();
        botAccounts.clear();
        ipRanksOn = false;
        CharacterDatabase = {};
        LeeroyModule::Instance() = {};
        world.clear();
        away.clear();
        logs.clear();
        steadyMs = 0;
        gameNow = 20786LL * 86400 + 15 * 3600;
        sCharTitlesStore.entries.clear();
        for (uint32 id = 1; id <= 28; ++id)
            sCharTitlesStore.entries[id] = {id, id};
        objectMgr.quests.clear();
        for (uint32 id = 66101; id <= 66114; ++id)
            objectMgr.quests[id] = {id, true};
    }

    Player& Add(uint32 guid, TeamId team, std::set<uint32> titles = {}, uint32 chosen = 0, int questsUpTo = 0,
        uint8 lifetime = 0)
    {
        auto player = std::make_unique<Player>();
        player->guid = guid;
        player->team = team;
        player->titles = std::move(titles);
        player->chosen = chosen;
        for (int rank = 1; rank <= questsUpTo; ++rank)
            player->quests[66100 + rank] = QUEST_STATUS_REWARDED;
        player->lifetime = lifetime;
        world[guid] = player.get();
        players.push_back(std::move(player));
        return *players.back();
    }

    void Start(Store store)
    {
        CharacterDatabase.answer = [store](std::string_view sql) -> QueryResult
        {
            if (sql == Policy::kTablesQuery)
                return Result({{store.tables}});
            if (sql == Policy::kCountsQuery)
                return Result({{store.honorRows, store.rankRows}});
            if (sql == Policy::kSeedQuery)
            {
                Table rows = {{0, 0, 0, 0, 0, 0}};
                rows.insert(rows.end(), store.seed.begin(), store.seed.end());
                return Result(rows);
            }
            CHECK(false);
            return {};
        };
        CharacterDatabase.startup = true;
        worldScript.OnStartup();
        CharacterDatabase.startup = false;
    }

    void Tick(uint32 diff = 50) { worldScript.OnUpdate(diff); }

    std::shared_ptr<ReadJob> Read()
    {
        CHECK(!CharacterDatabase.reads.empty());
        if (CharacterDatabase.reads.empty())
            return std::make_shared<ReadJob>();
        auto job = CharacterDatabase.reads.front();
        CharacterDatabase.reads.pop_front();
        return job;
    }
    std::shared_ptr<WriteJob> Write()
    {
        CHECK(!CharacterDatabase.writes.empty());
        if (CharacterDatabase.writes.empty())
            return std::make_shared<WriteJob>();
        auto job = CharacterDatabase.writes.front();
        CharacterDatabase.writes.pop_front();
        return job;
    }
    // Answers the next standing read: guid, race, honor, kills, stored highest per row.
    void AnswerStanding(Table rows)
    {
        auto job = Read();
        CHECK_EQ(job->sql, Policy::StandingQuery(Today(), 7));
        Table all = {{0, 0, 0, 0, 0}};
        all.insert(all.end(), rows.begin(), rows.end());
        job->result = Result(all);
        job->done = true;
        Tick();
    }
    void Commit(std::shared_ptr<WriteJob> job, bool ok = true)
    {
        job->ok = ok;
        job->done = true;
    }
    // Started, the first recompute read back and its write committed.
    void Ready(Table rows)
    {
        Start({});
        Tick();
        AnswerStanding(std::move(rows));
        if (!CharacterDatabase.writes.empty())
            Commit(Write());
        Tick();
    }

    static uint32 Today() { return Policy::DayKey(gameNow, 6); }
    int32 HkRank(Player* victim, int32 before = 18)
    {
        uint32 title = 0;
        int32 rank = before;
        hooks.OnPlayerVictimRewardBefore(nullptr, victim, title, rank);
        return rank;
    }
    // An honorable kill: the core adds the honor it really awards to the field, and the hook counts the kill
    // (the honor_f the hook passes is the unsplit per-kill value, which the service ignores).
    void Kill(Player* killer, uint32 honor)
    {
        killer->Earn(honor);
        uint32 title = 0;
        int32 rank = 0;
        float unsplit = 999.0f;
        hooks.OnPlayerVictimRewardAfter(killer, nullptr, title, rank, unsplit);
    }
    void Login(Player& player)
    {
        world[player.guid] = &player;
        hooks.OnPlayerLogin(&player);
    }
    void Logout(Player& player)
    {
        hooks.OnPlayerLogout(&player);
        world.erase(player.guid);
    }
};

// The ledger cells for one character in ledger statements: day -> honor, kills.
struct LedgerCell
{
    double honor = 0;
    uint32 kills = 0;
};
std::map<uint32, LedgerCell> CellsOf(std::vector<std::string> const& statements, uint32 guid)
{
    std::map<uint32, LedgerCell> cells;
    std::string const head = "(" + std::to_string(guid) + ", ";
    for (std::string const& sql : statements)
    {
        if (sql.find("INSERT INTO `leeroy_pvp_honor`") != 0)
            continue;
        for (std::size_t at = sql.find(head); at != std::string::npos; at = sql.find(head, at + 1))
        {
            std::size_t const close = sql.find(')', at);
            std::string const tuple = sql.substr(at + 1, close - at - 1);
            std::size_t const a = tuple.find(", "), b = tuple.find(", ", a + 2), c = tuple.find(", ", b + 2);
            LedgerCell& cell = cells[uint32(std::stoul(tuple.substr(a + 2, b - a - 2)))];
            cell.honor += std::stod(tuple.substr(b + 2, c - b - 2));
            cell.kills += uint32(std::stoul(tuple.substr(c + 2)));
        }
    }
    return cells;
}
std::vector<std::string> AllWrites(std::vector<std::shared_ptr<WriteJob>> const& jobs)
{
    std::vector<std::string> all;
    for (auto const& job : jobs)
        all.insert(all.end(), job->statements.begin(), job->statements.end());
    return all;
}
}

using namespace PvpStandingBoundary;

LEEROY_TEST(PvpStandingScript_StartupSeedsRanksThenAppliesToPlayersAndBots)
{
    Rig rig;
    uint32 const today = Rig::Today();
    Store store;
    store.honorRows = 0;
    store.rankRows = 0;
    store.seed = {{1, 300, 100, 20, 5, uint64(gameNow - 60)}, {2, 500, 500, 30, 30, uint64(gameNow - 3 * 86400)}};
    rig.Start(store);
    CHECK(CharacterDatabase.asked == (std::vector<std::string>{Policy::kTablesQuery, Policy::kCountsQuery,
        Policy::kSeedQuery}));
    CHECK_EQ(CharacterDatabase.direct.size(), std::size_t(3));
    CHECK_EQ(CharacterDatabase.direct[0], std::string(Policy::kCreateHonorTable));
    CHECK_EQ(CharacterDatabase.direct[1], std::string(Policy::kCreateRankTable));
    CHECK_EQ(CharacterDatabase.direct[2],
        Policy::LedgerStatements({{1, today, 300, 20}, {1, today - 1, 100, 5}}).at(0));
    CHECK(Logged("pvp_standing_seeded characters=2 rows=2"));

    // The owner's High Warlord from the kill-count ladder, and two bots on playerbots accounts.
    Player& owner = rig.Add(1, TEAM_HORDE, {28}, 28, 14, 0);
    Player& scout = rig.Add(3, TEAM_ALLIANCE);
    Player& faded = rig.Add(2, TEAM_ALLIANCE, {5}, 5, 5, 9);
    botAccounts = {2, 3};
    rig.hooks.OnPlayerLogin(&owner);
    CHECK_EQ(rig.HkRank(&owner), 18); // no ranks read yet: the core's line stands
    rig.Tick();
    CHECK(owner.titles == std::set<uint32>{28}); // nothing applied before the first recompute
    CHECK(CharacterDatabase.writes.empty());

    rig.AnswerStanding({{1, 2, 400, 25, 0}, {3, 1, 50, 15, 0}, {2, 1, 0, 0, 5}});
    CHECK(Logged("pvp_standing_recomputed alliance_ranked=1 horde_ranked=1 unranked=1 top14=0 bot_honor_pct=33"));
    auto ranks = rig.Write();
    // honor7 is the counted honor: the bot's 50 at 33%.
    std::vector<std::string> expected = Policy::RankStatements(
        {{1, 1, 1, 1, 400, 25}, {3, 0, 1, 1, 16.5, 15}, {2, 0, 0, 5, 0, 0}}, uint32(gameNow));
    expected.push_back(Policy::PruneStatement(today, 7));
    CHECK(ranks->statements == expected);

    // Horde rank 1 (Scout, 15) shown, every other rank title gone; gear rights from his 14 quests.
    CHECK(owner.titles == std::set<uint32>{15});
    CHECK_EQ(owner.chosen, 15u);
    CHECK_EQ(owner.lifetime, uint8(18));
    CHECK_EQ(owner.rewards, 0u);
    CHECK(owner.ownRankUpdates > 0);
    CHECK(CharacterDatabase.executed == (std::vector<std::string>{
        Policy::RaiseHighestStatement(1, {1, 1, 14}, uint32(gameNow))}));
    CHECK_EQ(Service::cache.at(1).highest, uint8(14));
    // An Alliance bot at rank 1: Private and its byte, no chosen title, no rank quest (bot account).
    CHECK(scout.titles == std::set<uint32>{1});
    CHECK_EQ(scout.chosen, 0u);
    CHECK_EQ(scout.lifetime, uint8(5));
    CHECK_EQ(scout.GetQuestStatus(66101), QUEST_STATUS_NONE);
    CHECK_EQ(scout.rewards, 0u);
    // Unranked now: the title goes, the gear rights stay.
    CHECK(faded.titles.empty());
    CHECK_EQ(faded.chosen, 0u);
    CHECK_EQ(faded.lifetime, uint8(9));
    CHECK_EQ(faded.rewards, 0u);

    // The HK line names the victim's current rank.
    CHECK_EQ(rig.HkRank(&owner), 5);
    CHECK_EQ(rig.HkRank(&faded), 0);
    Player stranger;
    stranger.guid = 99;
    CHECK_EQ(rig.HkRank(&stranger), 0);

    // Kills and the honor really awarded (here 12 each after the split) are flushed once a minute.
    rig.Kill(&scout, 12);
    rig.Kill(&scout, 12);
    rig.Tick(60000);
    auto flush = rig.Write();
    CHECK(flush->statements == Policy::LedgerStatements({{3, today, 24, 2}}));
    CHECK(Logged("pvp_standing_applied players=3 titles=3 quests=0 highest_raised=1"));
    rig.Commit(ranks);
    rig.Commit(flush);
    rig.Tick();
    CHECK(Service::stage == Service::Stage::Idle);
    CHECK(!Service::flushIo);
}

LEEROY_TEST(PvpStandingScript_BotHonorCountsAtThePercentFromTheNextRanking)
{
    // 2026-12-12's shape: the owner's 242066 against a random bot's 698845 on the same faction.
    Rig rig;
    Player& owner = rig.Add(1, TEAM_HORDE);
    Player& bot = rig.Add(2, TEAM_HORDE);
    botAccounts = {2};
    rig.Start({});
    rig.Tick();
    rig.AnswerStanding({{1, 2, 242066, 40, 0}, {2, 2, 698845, 900, 0}});
    CHECK(Logged("pvp_standing_recomputed alliance_ranked=0 horde_ranked=2 unranked=0 top14=0 bot_honor_pct=33"));
    auto ranks = rig.Write();
    std::vector<std::string> expected = Policy::RankStatements(
        {{1, 1, 4, 4, 242066, 40}, {2, 1, 1, 1, 698845 * 33 / 100.0, 900}}, uint32(gameNow));
    expected.push_back(Policy::PruneStatement(Rig::Today(), 7));
    CHECK(ranks->statements == expected);
    CHECK_EQ(rig.HkRank(&owner), 8); // the better of two: rank 4
    CHECK_EQ(rig.HkRank(&bot), 5);
    rig.Commit(ranks);
    rig.Tick();

    // The ledger keeps raw honor: a bot's kill goes in whole.
    rig.Kill(&bot, 12);
    rig.Tick(60000);
    auto flush = rig.Write();
    CHECK(flush->statements == Policy::LedgerStatements({{2, Rig::Today(), 12, 1}}));
    rig.Commit(flush);

    // A reload to 100 changes nothing until the next ranking, which then counts the whole window raw.
    LeeroyModule::Instance().cfg.pvpStandingBotHonorPercent = 100;
    rig.Tick();
    CHECK(CharacterDatabase.reads.empty());
    CHECK_EQ(rig.HkRank(&owner), 8);
    gameNow += 86400;
    rig.Tick();
    rig.AnswerStanding({{1, 2, 242066, 40, 4}, {2, 2, 698857, 901, 1}});
    CHECK(Logged("pvp_standing_recomputed alliance_ranked=0 horde_ranked=2 unranked=0 top14=0 bot_honor_pct=100"));
    ranks = rig.Write();
    expected = Policy::RankStatements({{1, 1, 1, 4, 242066, 40}, {2, 1, 4, 4, 698857, 901}}, uint32(gameNow));
    expected.push_back(Policy::PruneStatement(Rig::Today(), 7));
    CHECK(ranks->statements == expected);
    CHECK_EQ(rig.HkRank(&owner), 5);
    CHECK_EQ(rig.HkRank(&bot), 8);
}

LEEROY_TEST(PvpStandingScript_BotHonorPercentOutOfRangeIsClamped)
{
    for (auto const& [configured, effective] : std::vector<std::pair<uint32, uint32>>{
             {0, 1}, {1, 1}, {101, 100}, {500, 100}, {0xFFFFFFFFu, 100}})
    {
        Rig rig;
        LeeroyModule::Instance().cfg.pvpStandingBotHonorPercent = configured;
        botAccounts = {2};
        rig.Start({});
        rig.Tick();
        rig.AnswerStanding({{1, 2, 300, 20, 0}, {2, 2, 1000, 20, 0}});
        CHECK(Logged("pvp_standing_recomputed alliance_ranked=0 horde_ranked=2 unranked=0 top14=0 bot_honor_pct="
            + std::to_string(effective)));
        auto ranks = rig.Write();
        double const counted = 1000.0 * effective / 100.0;
        std::uint8_t const human = counted < 300 ? 4 : 1;
        std::uint8_t const botRank = counted < 300 ? 1 : 4;
        CHECK(ranks->statements.at(0) == Policy::RankStatements(
            {{1, 1, human, human, 300, 20}, {2, 1, botRank, botRank, counted, 20}}, uint32(gameNow)).at(0));
    }
}

LEEROY_TEST(PvpStandingScript_HonorDuringTheDailyRecomputeIsNeitherLostNorDoubled)
{
    Rig rig;
    Player& bot = rig.Add(3, TEAM_ALLIANCE, {1}, 0, 1, 5);
    rig.Ready({{3, 1, 50, 15, 1}});
    CHECK(CharacterDatabase.writes.empty() && CharacterDatabase.reads.empty());
    uint32 const day1 = Rig::Today();

    // A periodic flush is still writing when the reset hour passes.
    rig.Kill(&bot, 10);
    rig.Tick(60000);
    auto periodic = rig.Write();
    gameNow += 86400;
    uint32 const day2 = Rig::Today();
    CHECK_EQ(day2, day1 + 1);
    rig.Kill(&bot, 10); // the core rolls its UTC day over here: 10 moves to yesterday's field
    rig.Kill(&bot, 10);
    rig.Tick();
    CHECK(CharacterDatabase.reads.empty()); // waits for the flush already writing
    CHECK(CharacterDatabase.writes.empty());
    rig.Commit(periodic);
    rig.Tick();
    auto own = rig.Write();                 // then samples and flushes what is pending now
    CHECK(CharacterDatabase.reads.empty());
    rig.Kill(&bot, 10);                     // earned while that flush writes
    rig.Tick();
    CHECK(CharacterDatabase.reads.empty());
    rig.Commit(own);
    rig.Tick();
    CHECK_EQ(CharacterDatabase.reads.size(), std::size_t(1)); // the read only after the honor is written
    CHECK(CharacterDatabase.writes.empty());
    rig.AnswerStanding({{3, 1, 80, 18, 1}});
    rig.Commit(rig.Write());
    rig.Tick(60000);
    auto later = rig.Write();

    auto const cells = CellsOf(AllWrites({periodic, own, later}), 3);
    CHECK_EQ(cells.size(), std::size_t(2));
    CHECK(cells.at(day1).honor == 10.0);
    CHECK_EQ(cells.at(day1).kills, 1u);
    CHECK(cells.at(day2).honor == 30.0);
    CHECK_EQ(cells.at(day2).kills, 3u);
    CHECK(CellsOf(own->statements, 3).at(day2).honor == 20.0);
    CHECK(CellsOf(later->statements, 3).at(day2).honor == 10.0);
    CHECK(Service::pending.Empty());
}

LEEROY_TEST(PvpStandingScript_FailedReadKeepsTheRanksAndRetriesLater)
{
    Rig rig;
    Player& bot = rig.Add(3, TEAM_ALLIANCE, {}, 0, 0, 0);
    rig.Ready({{3, 1, 50, 15, 0}});
    CHECK_EQ(rig.HkRank(&bot), 5);
    gameNow += 86400;
    rig.Tick();
    auto job = rig.Read();
    job->done = true; // a null result: the database failed
    rig.Tick();
    CHECK(Logged("pvp_standing_recompute_failed stage=read retry_s=300"));
    CHECK_EQ(rig.HkRank(&bot), 5);
    CHECK(CharacterDatabase.writes.empty());
    steadyMs = 299999;
    rig.Tick();
    CHECK(CharacterDatabase.reads.empty());
    steadyMs = 300000;
    rig.Tick();
    CHECK_EQ(CharacterDatabase.reads.size(), std::size_t(1));
    rig.AnswerStanding({{3, 1, 0, 0, 1}}); // a week without kills
    CHECK_EQ(rig.HkRank(&bot), 0);
    auto write = rig.Write();
    rig.Commit(write, false);
    rig.Tick();
    CHECK(Logged("pvp_standing_recompute_failed stage=write rows=1"));
    CHECK(Service::stage == Service::Stage::Idle);
    rig.Tick();
    CHECK(CharacterDatabase.reads.empty()); // the read succeeded: no retry for a failed write
}

LEEROY_TEST(PvpStandingScript_OffRecordsNothingAndLeavesTheHkLine)
{
    {
        Rig rig;
        LeeroyModule::Instance().cfg.pvpStandingEnable = false;
        Player& bot = rig.Add(3, TEAM_ALLIANCE, {6}, 6, 0, 0);
        rig.Start({});
        CHECK(Logged("pvp_standing off"));
        CHECK(CharacterDatabase.direct.empty() && CharacterDatabase.asked.empty());
        rig.Kill(&bot, 10);
        rig.hooks.OnPlayerLogin(&bot);
        CHECK_EQ(rig.HkRank(&bot), 18);
        rig.Tick(60000);
        CHECK(CharacterDatabase.writes.empty() && CharacterDatabase.reads.empty());
        CHECK(bot.titles == std::set<uint32>{6});
        LeeroyModule::Instance().cfg.pvpStandingEnable = true; // .reload config
        rig.Tick();
        rig.Tick();
        CHECK_EQ(LoggedCount("pvp_standing_needs_restart"), std::size_t(1));
        CHECK(CharacterDatabase.reads.empty());
        CHECK_EQ(rig.HkRank(&bot), 18);
    }
    {
        Rig rig;
        Player& bot = rig.Add(3, TEAM_ALLIANCE, {}, 0, 0, 0);
        rig.Ready({{3, 1, 50, 15, 0}});
        CHECK(bot.titles == std::set<uint32>{1});
        LeeroyModule::Instance().enabled = false; // Leeroy.Enable = 0 stops it too
        rig.Tick();
        CHECK_EQ(rig.HkRank(&bot), 18);
        rig.Kill(&bot, 10);
        CHECK(Service::pending.Empty());
        bot.titles = {6};
        rig.hooks.OnPlayerLogin(&bot);
        gameNow += 86400;
        rig.Tick(60000);
        CHECK(CharacterDatabase.reads.empty() && CharacterDatabase.writes.empty());
        CHECK(bot.titles == std::set<uint32>{6});
        LeeroyModule::Instance().enabled = true; // back on: everyone online is applied again
        rig.Tick();
        CHECK(bot.titles == std::set<uint32>{1});
        CHECK_EQ(CharacterDatabase.reads.size(), std::size_t(1)); // and the missed day is ranked
        CHECK(CharacterDatabase.writes.empty()); // the honor earned while off was not recorded
        rig.Kill(&bot, 4);
        rig.Tick(60000);
        auto const cells = CellsOf(rig.Write()->statements, 3);
        CHECK(cells.at(Rig::Today()).honor == 4.0);
    }
}

LEEROY_TEST(PvpStandingScript_RankQuestsSpreadOverTicksAndNeverTwice)
{
    Rig rig;
    objectMgr.quests.erase(66107);           // a quest missing from the world database
    objectMgr.quests[66101].tracking = false; // a quest CompleteQuest does not reward by itself
    Player& a = rig.Add(10, TEAM_ALLIANCE);
    Player& b = rig.Add(11, TEAM_ALLIANCE);
    Player& c = rig.Add(12, TEAM_HORDE);
    Player& bot = rig.Add(13, TEAM_HORDE);
    botAccounts = {13};
    c.logFull = true;
    rig.Start({});
    rig.Tick();
    rig.AnswerStanding({{10, 1, 0, 0, 14}, {11, 1, 0, 0, 14}, {12, 2, 0, 0, 14}, {13, 2, 0, 0, 14}});
    CHECK_EQ(bot.rewards, 0u); // bots get the byte, never the quests
    CHECK_EQ(bot.lifetime, uint8(18));
    CHECK_EQ(bot.GetQuestStatus(66101), QUEST_STATUS_NONE);
    CHECK_EQ(a.rewards, 13u);
    CHECK_EQ(b.rewards, 12u); // the tick's 25 rewards ran out
    CHECK_EQ(c.rewards, 0u);
    CHECK_EQ(LoggedCount("pvp_standing_rank_quest_missing quest=66107"), std::size_t(1));
    rig.Tick();
    CHECK_EQ(b.rewards, 13u);
    CHECK_EQ(c.rewards, 13u);
    for (Player* p : {&a, &b, &c})
    {
        for (uint32 id = 66101; id <= 66114; ++id)
            CHECK_EQ(p->GetQuestStatus(id), id == 66107 ? QUEST_STATUS_NONE : QUEST_STATUS_REWARDED);
        CHECK_EQ(p->lifetime, uint8(18));
        CHECK(p->titles.empty());
    }
    rig.Tick();
    CHECK_EQ(LoggedCount("pvp_standing_rank_quest_missing"), std::size_t(1));
    CHECK(CharacterDatabase.executed.empty()); // the stored highest already was 14
}

LEEROY_TEST(PvpStandingScript_TeleportingWaitsAndAReturnAfterWeeksIsCorrected)
{
    Rig rig;
    Player& moving = rig.Add(20, TEAM_ALLIANCE);
    away.insert(20);
    rig.Ready({{20, 1, 50, 15, 0}, {30, 1, 0, 0, 9}});
    CHECK(moving.titles.empty());
    rig.Tick();
    CHECK(moving.titles.empty());
    away.clear();
    rig.Tick();
    CHECK(moving.titles == std::set<uint32>{1});

    // Offline for weeks: still showing Knight-Champion (9) from when he was ranked; corrected at login.
    Player& back = rig.Add(30, TEAM_ALLIANCE, {9}, 9, 0, 0);
    rig.hooks.OnPlayerLogin(&back);
    rig.Tick();
    CHECK(back.titles.empty());
    CHECK_EQ(back.chosen, 0u);
    CHECK_EQ(back.lifetime, uint8(13));
    CHECK_EQ(back.rewards, 9u);

    // A login that is gone again by the next tick is dropped.
    Player gone;
    gone.guid = 40;
    rig.hooks.OnPlayerLogin(&gone);
    rig.Tick();
    CHECK(Service::queued.empty());
}

LEEROY_TEST(PvpStandingScript_StartupReadsOnlyTablesItHasSeen)
{
    {
        Rig rig;
        Store store;
        store.tables = 1;
        rig.Start(store);
        CHECK(Logged("pvp_standing_unavailable reason=tables"));
        CHECK(CharacterDatabase.asked == std::vector<std::string>{Policy::kTablesQuery});
        Player& bot = rig.Add(3, TEAM_ALLIANCE);
        rig.Kill(&bot, 10);
        CHECK(Service::pending.Empty());
        CHECK_EQ(rig.HkRank(&bot), 18);
        rig.Tick();
        rig.Tick();
        CHECK(CharacterDatabase.reads.empty());
        CHECK_EQ(LoggedCount("pvp_standing_needs_restart"), std::size_t(0)); // it was on: the store failed
    }
    {
        Rig rig;
        Store store;
        store.honorRows = 0; // the ledger was pruned empty, but ranks were written before: no second seed
        rig.Start(store);
        CHECK(CharacterDatabase.asked == (std::vector<std::string>{Policy::kTablesQuery, Policy::kCountsQuery}));
        CHECK_EQ(CharacterDatabase.direct.size(), std::size_t(2));
        rig.Tick();
        CHECK_EQ(CharacterDatabase.reads.size(), std::size_t(1));
    }
    {
        Rig rig;
        Store store;
        store.honorRows = 0;
        store.rankRows = 0;
        rig.Start(store); // nobody has honor: seeds nothing, still starts
        CHECK(Logged("pvp_standing_seeded characters=0 rows=0"));
        CHECK_EQ(CharacterDatabase.direct.size(), std::size_t(2));
        rig.Tick();
        CHECK_EQ(CharacterDatabase.reads.size(), std::size_t(1));
    }
}

LEEROY_TEST(PvpStandingScript_ShutdownWritesWhatIsPendingBehindAWritingFlush)
{
    Rig rig;
    Player& bot = rig.Add(3, TEAM_ALLIANCE);
    rig.Ready({{3, 1, 50, 15, 0}});
    rig.Kill(&bot, 7);
    rig.Tick(60000);
    auto writing = rig.Write();
    rig.Kill(&bot, 5);
    rig.worldScript.OnShutdown();
    CHECK(CharacterDatabase.committed == Policy::LedgerStatements({{3, Rig::Today(), 5, 1}}));
    CHECK(writing->statements == Policy::LedgerStatements({{3, Rig::Today(), 7, 1}}));
    CHECK(Service::pending.Empty());
}

LEEROY_TEST(PvpStandingScript_HonorAcrossTheCoreUtcRolloverIsCountedOnce)
{
    Rig rig;
    gameNow = 20786LL * 86400 + 23 * 3600 + 58 * 60; // 23:58 UTC
    Player& late = rig.Add(3, TEAM_ALLIANCE);
    Player& quiet = rig.Add(4, TEAM_HORDE);
    rig.Ready({{3, 1, 50, 15, 0}, {4, 2, 50, 15, 0}});
    std::vector<std::shared_ptr<WriteJob>> flushes;
    auto tick = [&]()
    {
        rig.Tick(60000);
        while (!CharacterDatabase.writes.empty())
        {
            flushes.push_back(rig.Write());
            rig.Commit(flushes.back());
            rig.Tick();
        }
    };
    late.Earn(100);  // a battleground's bonus honor: no kill
    quiet.Earn(40);
    tick();          // sampled at 23:58
    late.Earn(20);   // still the old UTC day, after the sample
    quiet.Earn(5);
    gameNow += 180;  // 00:01 UTC: the core's day changed
    late.Earn(30);   // its UpdateHonorFields moves 120 into yesterday's field, today's starts at 30
    tick();          // quiet has earned nothing since midnight: the sample's own update rolls it over
    CHECK_EQ(quiet.yesterdayHonor, 45u);
    CHECK_EQ(quiet.todayHonor, 0u);
    gameNow += 120;
    tick();          // nothing new

    auto const all = AllWrites(flushes);
    double lateTotal = 0, quietTotal = 0;
    uint32 kills = 0;
    for (auto const& [day, cell] : CellsOf(all, 3))
    {
        lateTotal += cell.honor;
        kills += cell.kills;
    }
    for (auto const& [day, cell] : CellsOf(all, 4))
        quietTotal += cell.honor;
    CHECK(lateTotal == 150.0);
    CHECK(quietTotal == 45.0);
    CHECK_EQ(kills, 0u); // honor without kills: the kill count comes from the HK hook only
    CHECK(late.honorUpdates > 0);
}

LEEROY_TEST(PvpStandingScript_LoginsNeverCountHonorTwice)
{
    Rig rig;
    uint32 const today = Rig::Today();
    Store store;
    store.honorRows = 0;
    store.rankRows = 0;
    store.seed = {{1, 300, 0, 20, 0, uint64(gameNow - 60)}};
    rig.Start(store);
    CHECK_EQ(CharacterDatabase.direct.at(2), Policy::LedgerStatements({{1, today, 300, 20}}).at(0));
    rig.Tick();
    rig.AnswerStanding({{1, 2, 300, 20, 0}});
    rig.Commit(rig.Write());
    rig.Tick();
    std::vector<std::shared_ptr<WriteJob>> flushes;
    auto tick = [&]()
    {
        rig.Tick(60000);
        while (!CharacterDatabase.writes.empty())
        {
            flushes.push_back(rig.Write());
            rig.Commit(flushes.back());
            rig.Tick();
        }
        while (!CharacterDatabase.reads.empty()) // a ranking the day change started
            rig.AnswerStanding({{1, 2, 300, 20, 0}});
        while (!CharacterDatabase.writes.empty())
        {
            rig.Commit(rig.Write());
            rig.Tick();
        }
    };

    // Login on the seed's day: the 300 the seed counted is the baseline.
    Player& owner = rig.Add(1, TEAM_HORDE);
    owner.todayHonor = 300;
    rig.Login(owner);
    owner.Earn(50);
    tick();
    CHECK(CellsOf(AllWrites(flushes), 1).at(today).honor == 50.0);

    // Logout takes what was earned since the last sample; the relog's 360 is only the baseline.
    owner.Earn(10);
    rig.Logout(owner);
    rig.Login(owner);
    tick();
    CHECK(CellsOf(AllWrites(flushes), 1).at(today).honor == 60.0);

    // Back on a later UTC day: the core's login rollover leaves 0 in today's field.
    rig.Logout(owner);
    gameNow += 86400;
    owner.UpdateHonorFields(); // Player::LoadFromDB
    CHECK_EQ(owner.todayHonor, 0u);
    rig.Login(owner);
    owner.Earn(5);
    tick();
    auto const cells = CellsOf(AllWrites(flushes), 1);
    CHECK(cells.at(today).honor == 60.0);
    CHECK(cells.at(Rig::Today()).honor == 5.0);
    CHECK(Service::samples.count(1) == 1);
    rig.Logout(owner);
    CHECK(Service::samples.count(1) == 0);
}

LEEROY_TEST(PvpStandingScript_StaleTodayHonorAfterDaysAwayIsOnlyTheBaseline)
{
    Rig rig;
    rig.Ready({});
    uint32 const today = Rig::Today();
    std::vector<std::shared_ptr<WriteJob>> flushes;
    auto tick = [&]()
    {
        rig.Tick(60000);
        while (!CharacterDatabase.writes.empty())
        {
            flushes.push_back(rig.Write());
            rig.Commit(flushes.back());
            rig.Tick();
        }
        while (!CharacterDatabase.reads.empty()) // a ranking the day change started
            rig.AnswerStanding({});
        while (!CharacterDatabase.writes.empty())
        {
            rig.Commit(rig.Write());
            rig.Tick();
        }
    };

    // Last saved three UTC days ago with 500 honor that day: Player::LoadFromDB's update takes the else branch.
    Player& back = rig.Add(1, TEAM_HORDE);
    back.todayHonor = 500;
    back.lastHonorUpdate = gameNow - 3 * 86400;
    back.UpdateHonorFields();
    CHECK_EQ(back.todayHonor, 500u); // stale, as the core leaves it
    CHECK_EQ(back.yesterdayHonor, 0u);
    rig.Login(back);
    back.Earn(20);
    tick();
    CHECK(CellsOf(AllWrites(flushes), 1).at(today).honor == 20.0);

    // Its next UTC day: the core moves the stale value with the new 20 into yesterday's field.
    gameNow += 86400;
    back.Earn(7);
    CHECK_EQ(back.yesterdayHonor, 520u);
    tick();
    double total = 0;
    for (auto const& [day, cell] : CellsOf(AllWrites(flushes), 1))
        total += cell.honor;
    CHECK(total == 27.0);
    CHECK(CellsOf(AllWrites(flushes), 1).at(Rig::Today()).honor == 7.0);
}

LEEROY_TEST(PvpStandingScript_WarnsOnceWhenIndividualProgressionStillRanks)
{
    {
        Rig rig;
        ipRanksOn = true; // its live conf still at the dist default 1 (or the key missing)
        rig.Start({});
        CHECK_EQ(LoggedCount("pvp_standing_ipp_ranks_still_on"), std::size_t(1));
        rig.Tick();
        rig.Tick(60000);
        CHECK_EQ(LoggedCount("pvp_standing_ipp_ranks_still_on"), std::size_t(1));
        CHECK_EQ(CharacterDatabase.reads.size(), std::size_t(1)); // it still runs
    }
    {
        Rig rig;
        rig.Start({}); // the key at 0
        rig.Tick();
        CHECK_EQ(LoggedCount("pvp_standing_ipp_ranks_still_on"), std::size_t(0));
    }
    {
        Rig rig;
        ipRanksOn = true;
        LeeroyModule::Instance().cfg.pvpStandingEnable = false; // off: nothing to fight over
        rig.Start({});
        CHECK_EQ(LoggedCount("pvp_standing_ipp_ranks_still_on"), std::size_t(0));
    }
    {
        Rig rig;
        ipRanksOn = true;
        Store store;
        store.tables = 1; // the store failed: off until a restart
        rig.Start(store);
        CHECK_EQ(LoggedCount("pvp_standing_ipp_ranks_still_on"), std::size_t(0));
    }
}
