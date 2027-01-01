// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyLevelFollowPolicy.h"
#include "LeeroySwitch.h"
#include "TestHarness.h"

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <functional>
#include <map>
#include <memory>
#include <numeric>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <type_traits>
#include <utility>
#include <vector>

// Game, config and database boundaries only. The rule, the journal, the restore, the commands and the reload come from
// src/Guild/LevelFollow.cpp.
using uint8 = std::uint8_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace LevelFollowAdapter
{
using namespace Leeroy;
using namespace Leeroy::Guild;

template <typename T> std::string Text(T const& value)
{
    if constexpr (std::is_convertible_v<T, std::string_view>)
        return std::string(std::string_view(value));
    else
        return std::to_string(value);
}
std::string Fill(std::string text) { return text; }
template <typename First, typename... Rest>
std::string Fill(std::string text, First const& first, Rest const&... rest)
{
    auto const at = text.find("{}");
    CHECK(at != std::string::npos);
    auto tail = Fill(text.substr(at + 2), rest...);
    return text.substr(0, at) + Text(first) + tail;
}

struct Journal { std::uint32_t oldLevel = 0, newLevel = 0; std::uint64_t liftedTs = 0; };
struct Saved
{
    std::map<std::uint32_t, Journal> journal;
    std::map<std::uint32_t, std::uint32_t> level, talents;
} saved;

// The statements LevelFollow.cpp writes, and no other.
void Run(std::string const& sql)
{
    unsigned guid = 0, from = 0, to = 0;
    unsigned long long ts = 0;
    if (sql.starts_with("CREATE TABLE IF NOT EXISTS"))
        return;
    if (std::sscanf(sql.c_str(), "INSERT INTO `leeroy_level_journal` (`guid`, `old_level`, `new_level`, `lifted_ts`) "
            "VALUES (%u, %u, %u, %llu)", &guid, &from, &to, &ts) == 4)
    {
        auto const [row, fresh] = saved.journal.try_emplace(guid, Journal{from, to, ts});
        if (!fresh)
            row->second.newLevel = to, row->second.liftedTs = ts;
    }
    else if (std::sscanf(sql.c_str(), "DELETE FROM `leeroy_level_journal` WHERE `guid` = %u AND `lifted_ts` = %llu",
            &guid, &ts) == 2)
        std::erase_if(saved.journal, [&](auto const& row)
        {
            return row.first == guid && row.second.liftedTs == ts
                && (sql.find("AND `old_level` = `new_level`") == std::string::npos
                    || row.second.oldLevel == row.second.newLevel);
        });
    else if (std::sscanf(sql.c_str(), "UPDATE `leeroy_level_journal` SET `new_level` = %u WHERE `guid` = %u "
            "AND `lifted_ts` = %llu", &to, &guid, &ts) == 3)
    {
        auto const row = saved.journal.find(guid);
        if (row != saved.journal.end() && row->second.liftedTs == ts)
            row->second.newLevel = to;
    }
    else
        CHECK(!"a statement this test does not know");
}

struct Field
{
    std::optional<std::uint64_t> value;
    bool IsNull() const { return !value; }
    template <typename T> T Get() const { return static_cast<T>(value.value_or(0)); }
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
    bool down = false;
    CharacterDatabaseTransaction BeginTransaction() { return std::make_shared<Transaction>(); }
    void CommitTransaction(CharacterDatabaseTransaction transaction) { queue.push_back(std::move(transaction)); }
    template <typename... Args> void DirectExecute(std::string const& sql, Args const&... args)
    {
        if (!down)
            Run(Fill(sql, args...));
    }
    // As the core's: no result for a failed read and for one without rows.
    template <typename... Args> std::unique_ptr<Result> Query(std::string const& sql, Args const&... args)
    {
        if (down)
            return nullptr;
        auto const text = Fill(sql, args...);
        auto result = std::make_unique<Result>();
        unsigned guid = 0;
        if (text.starts_with("SELECT COUNT(*)"))
            result->rows.push_back({{saved.journal.size()}});
        else if (std::sscanf(text.c_str(), "SELECT `old_level`, `new_level` FROM `leeroy_level_journal` "
                "WHERE `guid` = %u", &guid) == 1)
        {
            if (auto const row = saved.journal.find(guid); row != saved.journal.end())
                result->rows.push_back({{row->second.oldLevel}, {row->second.newLevel}});
        }
        else
        {
            for (auto const& [id, row] : saved.journal)
                result->rows.push_back({{id}, {row.oldLevel}, {row.newLevel}, {row.liftedTs}});
            if (result->rows.empty() && text.find("LEFT JOIN `leeroy_level_journal`") != std::string::npos)
                result->rows.push_back({{}, {}, {}, {}});
        }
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

enum { CLASS_WARRIOR = 1, CLASS_DRUID = 11, MAX_CLASSES = 12, MAX_SPECNO = 20 };
enum { DRUID_TAB_FERAL = 1 };
constexpr int kOwnBuild = 1000, kRolled = 2000; // a build no template made; one playerbots picked at random

struct Player;
struct GroupReference
{
    Player* member = nullptr;
    GroupReference* after = nullptr;
    Player* GetSource() const { return member; }
    GroupReference* next() const { return after; }
};
struct Group
{
    GroupReference refs[2];
    GroupReference* GetFirstMember() { return &refs[0]; }
};
struct Map { } zone, elsewhere;
struct Guid { std::uint32_t low; std::uint32_t GetCounter() const { return low; } };

struct Player
{
    std::uint32_t guid = 0, level = 80, guildId = 7, mapId = 960;
    bool alive = true, inCombat = false, teleporting = false, inWorld = true;
    bool cast = true, randomAccount = true, ai = true, selfBot = false, levelRefused = false;
    Group* group = nullptr;
    Map* map = &zone;
    uint8 cls = CLASS_WARRIOR;
    bool bear = false;
    int build = kOwnBuild;
    std::array<std::uint32_t, 3> points{51, 20, 0};

    Guid GetGUID() const { return {guid}; }
    std::uint32_t GetLevel() const { return level; }
    std::uint32_t GetGuildId() const { return guildId; }
    std::uint32_t GetMapId() const { return mapId; }
    Map* GetMap() const { return map; }
    Group* GetGroup() const { return group; }
    uint8 getClass() const { return cls; }
    bool IsInWorld() const { return inWorld; }
    bool IsAlive() const { return alive; }
    bool IsInCombat() const { return inCombat; }
    bool IsBeingTeleported() const { return teleporting; }
    bool HasAura(std::uint32_t spell) const { CHECK_EQ(spell, 16931u); return bear; }
    std::uint32_t Spent() const { return std::accumulate(points.begin(), points.end(), 0u); }
    std::uint32_t GetFreeTalentPoints() const { return level - 9 - Spent(); }
    void UpdateSkillsToMaxSkillsForLevel() { }
    void GiveLevel(uint8 now)
    {
        if (levelRefused)
            return;
        level = now;
        if (Spent() > level - 9)    // Player::InitTalentForLevel
            points = {}, build = 0;
    }
    void SaveToDB(CharacterDatabaseTransaction const& transaction, bool, bool) const
    {
        transaction->steps.push_back([id = guid, now = level, spent = Spent()]
        {
            saved.level[id] = now;
            saved.talents[id] = spent;
        });
    }
} him, her;
Group party;

struct FakePlayerbotConfig { std::array<std::array<std::uint32_t, MAX_SPECNO>, MAX_CLASSES> RandomClassSpecIndex{}; }
    sPlayerbotAIConfig;
struct AiFactory
{
    static uint8 GetPlayerSpecTab(Player* bot)
    {
        return static_cast<uint8>(std::max_element(bot->points.begin(), bot->points.end()) - bot->points.begin());
    }
    static std::map<uint8, std::uint32_t> GetPlayerSpecTabs(Player* bot)
    {
        return {{uint8(0), bot->points[0]}, {uint8(1), bot->points[1]}, {uint8(2), bot->points[2]}};
    }
};
// A template spends the 71 points of level 80; with none spent yet, the tree is picked at random (InitTalentsTree).
struct PlayerbotFactory
{
    Player* bot;
    PlayerbotFactory(Player* player, std::uint32_t level) : bot(player) { CHECK_EQ(level, player->GetLevel()); }
    static void InitTalentsBySpecNo(Player* bot, int specNo, bool reset)
    {
        if (reset)
            bot->points = {};
        bot->points[0] += std::min(71u, bot->GetFreeTalentPoints());
        bot->build = specNo;
    }
    std::uint32_t InitTalentsTree(bool increment = false, bool = true, bool reset = false)
    {
        int const build = increment && bot->Spent() ? bot->build : kRolled;
        if (reset)
            bot->points = {};
        bot->points[2] += bot->GetFreeTalentPoints();
        bot->build = build;
        return 0;
    }
    void InitPetTalents() { }
};

struct PlayerbotAI { } brain;
PlayerbotAI* AiOf(Player* player) { return player->ai ? &brain : nullptr; }
#define GET_PLAYERBOT_AI(player) AiOf(player)
bool IsSelfBot(Player* player) { return player->selfBot; }
bool IsCast(std::uint32_t guid) { return guid == her.guid ? her.cast : guid == him.guid; }
Player* FindOnline(std::uint32_t guid) { return guid == her.guid ? &her : guid == him.guid ? &him : nullptr; }
std::uint32_t HumanGuid() { return him.guid; }
bool GuildEnabled() { return true; }
std::uint64_t clockMs = 0;
std::uint64_t NowUnixMs() { return ++clockMs; }
namespace Realm
{
std::uint64_t NowMs() { return 100000; }
bool IsOnRandomBotAccount(std::uint32_t guid) { return guid == her.guid && her.randomAccount; }
}
struct LeeroyModule
{
    std::uint32_t guild = 7;
    static LeeroyModule& Instance() { static LeeroyModule module; return module; }
    std::uint32_t GuildId() const { return guild; }
};
enum { CONFIG_MAX_PLAYER_LEVEL };
struct FakeWorld { std::uint32_t cap = 90; std::uint32_t getIntConfig(int) const { return cap; } } world;
FakeWorld* const sWorld = &world;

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
#define LOG_ERROR(...) do { } while (false)

struct ChatHandler
{
    std::vector<std::string> lines, errors;
    template <typename... Args> void PSendSysMessage(std::string const& text, Args const&... args)
    {
        lines.push_back(Fill(text, args...));
    }
    void SendErrorMessage(std::string const& text) { errors.push_back(text); }
};
bool normalizePlayerName(std::string const&) { return true; }
struct FakeCharacterCache
{
    Guid GetCharacterGuidByName(std::string const&) const { return {her.guid}; }
} characterCache;
FakeCharacterCache* const sCharacterCache = &characterCache;
std::string NameOf(std::uint32_t guid) { return std::to_string(guid); }

namespace
{
#include "BoolSwitch.inc"
#include "LevelFollowRule.inc"

// The commands are members of the command script. Its end and the namespace's are in the file.
struct Commands
{
#include "LevelFollowCommands.inc"

// Both at 80, in one group on a listed map, with a cap of 90. Tests change what they are about.
void Start()
{
    saved = {};
    CharacterDatabase = {};
    him = {};
    her = {};
    him.guid = 1;
    her.guid = 42;
    party = {};
    party.refs[0] = {&him, &party.refs[1]};
    party.refs[1] = {&her, nullptr};
    him.group = her.group = &party;
    him.randomAccount = him.ai = false;
    world = {};
    LeeroyModule::Instance() = {};
    config.values.clear();
    journalReady = false;
    journalRetryAt = 0;
    ReloadLevelFollow();
    warnings = 0;
}

// She was lifted from 80 to 85 and has left his group since.
void Lifted()
{
    Start();
    her.group = nullptr;
    her.level = 85;
    saved.level[42] = 85;
    saved.journal[42] = {80, 85, 1000};
}

std::string RestoreAll()
{
    ChatHandler handler;
    Commands::HandleRestore(&handler, "all");
    return handler.lines.empty() ? handler.errors.at(0) : handler.lines.front();
}
}

using namespace LevelFollowAdapter;

LEEROY_TEST(LevelFollowRestore_ACrashBeforeTheSaveKeepsTheRecordOfHerOldLevel)
{
    Lifted();
    CHECK_EQ(RestoreAll(), "42: back to 80.");
    CHECK_EQ(her.level, 80u);
    CharacterDatabase.Crash();
    CHECK_EQ(saved.level.at(42), 85u);
    CHECK_EQ(saved.journal.count(42), 1u);
}

LEEROY_TEST(LevelFollowRestore_OnceTheSaveIsInTheRecordIsGone)
{
    Lifted();
    CHECK_EQ(RestoreAll(), "42: back to 80.");
    CharacterDatabase.Work();
    CHECK_EQ(saved.level.at(42), 80u);
    CHECK_EQ(saved.journal.count(42), 0u);
}

// Asked twice before the first save is in: she is back at 80 in the game, but not yet in the database.
LEEROY_TEST(LevelFollowRestore_AskingAgainDoesNotDropTheRecordEarly)
{
    Lifted();
    CHECK_EQ(RestoreAll(), "42: back to 80.");
    CHECK_EQ(RestoreAll(), "42: back to 80.");
    CharacterDatabase.Crash();
    CHECK_EQ(saved.level.at(42), 85u);
    CHECK_EQ(saved.journal.count(42), 1u);
}

LEEROY_TEST(LevelFollowRestore_ALiftBeforeTheSaveKeepsItsOwnRecord)
{
    Lifted();
    CHECK_EQ(RestoreAll(), "42: back to 80.");
    saved.journal.at(42).liftedTs = 2000;      // RecordLift writes at once, with the same old level
    CharacterDatabase.Work();
    CHECK_EQ(saved.journal.count(42), 1u);
}

// "maintenance" at 85 spends the five points past 80 too, and the core wipes a build the lower level cannot pay for.
LEEROY_TEST(LevelFollowRestore_ABuildSpentPast80ComesBackAsThatTreesTemplate)
{
    Lifted();
    sPlayerbotAIConfig.RandomClassSpecIndex[CLASS_WARRIOR] = {10, 11, 12, 13};
    her.points = {5, 0, 71};
    CHECK_EQ(RestoreAll(), "42: back to 80.");
    CHECK_EQ(her.build, 12);
    CHECK_EQ(her.GetFreeTalentPoints(), 0u);
    CharacterDatabase.Work();
    CHECK_EQ(saved.talents.at(42), 71u);
}

LEEROY_TEST(LevelFollowRestore_ADruidComesBackAsTheCatOrTheBearSheWas)
{
    for (bool const bear : {false, true})
    {
        Lifted();
        sPlayerbotAIConfig.RandomClassSpecIndex[CLASS_DRUID] = {20, 21, 22, 23};
        her.cls = CLASS_DRUID;
        her.bear = bear;
        her.points = {0, 71, 5};
        CHECK_EQ(RestoreAll(), "42: back to 80.");
        CHECK_EQ(her.build, bear ? 21 : 23);
    }
}

LEEROY_TEST(LevelFollowRestore_ABuildThatStillFitsIsLeftAlone)
{
    Lifted();
    CHECK_EQ(RestoreAll(), "42: back to 80.");
    CHECK_EQ(her.build, kOwnBuild);
    CHECK_EQ(her.Spent(), 71u);
}

LEEROY_TEST(LevelFollowRestore_ACharacterOnAPlayersAccountPicksHerOwnTalents)
{
    Lifted();
    her.randomAccount = false;
    her.points = {71, 5, 0};
    CHECK_EQ(RestoreAll(), "42: back to 80.");
    CHECK_EQ(her.Spent(), 0u);
}

LEEROY_TEST(LevelFollowCommands_AFailedReadIsNotAnEmptyJournal)
{
    Lifted();
    ChatHandler handler;
    CHECK(Commands::HandleList(&handler));
    CHECK(handler.lines == std::vector<std::string>({"42: 80 -> 85", "1 lifted member(s)."}));

    saved.journal.clear();
    handler = {};
    CHECK(Commands::HandleList(&handler));
    CHECK(handler.lines == std::vector<std::string>({"0 lifted member(s)."}));

    CharacterDatabase.down = true;              // the journal was readable a moment ago
    handler = {};
    CHECK(!Commands::HandleList(&handler));
    CHECK(handler.lines.empty());
    CHECK_EQ(handler.errors.size(), std::size_t(1));

    Lifted();
    ReadJournal();
    CharacterDatabase.down = true;
    handler = {};
    CHECK(!Commands::HandleRestore(&handler, "all"));
    CHECK(handler.lines.empty());
    CHECK_EQ(handler.errors.size(), std::size_t(1));
}

LEEROY_TEST(LevelFollowTick_LiftsAMemberOfHisGuildsCastAndRecordsHerOldLevel)
{
    Start();
    him.level = 85;
    TickLevelFollow(1000);
    CHECK_EQ(her.level, 85u);
    CHECK_EQ(saved.journal.at(42).oldLevel, 80u);
    CHECK_EQ(saved.journal.at(42).newLevel, 85u);
    CHECK_EQ(him.level, 85u);
}

// Each case changes one thing about the member, the guild or the server that the rule reads from the game.
LEEROY_TEST(LevelFollowTick_ReadsWhoSheIsAndWhatSheIsDoingFromTheGame)
{
    struct { char const* what; void (*change)(); } const cases[] = {
        {"not of the cast", [] { her.cast = false; }},
        {"of the cast, but in another guild now", [] { her.guildId = 8; }},
        {"no guild set, and she has none", [] { her.guildId = 0; LeeroyModule::Instance().guild = 0; }},
        {"on a player's account", [] { her.randomAccount = false; }},
        {"no bot", [] { her.ai = false; }},
        {"played by a person with the bot's help", [] { her.selfBot = true; }},
        {"dead", [] { her.alive = false; }},
        {"in combat", [] { her.inCombat = true; }},
        {"being teleported", [] { her.teleporting = true; }},
        {"not in the world", [] { her.inWorld = false; }},
        {"in another copy of the map", [] { her.map = &elsewhere; }},
        {"he is on a map that is not listed", [] { him.mapId = her.mapId = 571; }},
        {"a cap of 80", [] { world.cap = 80; }},
        {"at his level already", [] { him.level = 80; }}};
    for (auto const& one : cases)
    {
        Start();
        him.level = 85;
        one.change();
        TickLevelFollow(1000);
        if (her.level != 80 || !saved.journal.empty())
            std::printf("    lifted: %s\n", one.what);
        CHECK_EQ(her.level, 80u);
        CHECK(saved.journal.empty());
    }
}

LEEROY_TEST(LevelFollowTick_ARefusedLevelLeavesNoRecord)
{
    Start();
    him.level = 85;
    her.levelRefused = true;
    TickLevelFollow(1000);
    CharacterDatabase.Work();
    CHECK_EQ(her.level, 80u);
    CHECK(saved.journal.empty());
}

LEEROY_TEST(LevelFollowTick_ARefusedSecondLiftKeepsTheRecordOfTheFirst)
{
    Start();
    him.level = 85;
    her.level = 83;
    her.levelRefused = true;
    saved.journal[42] = {80, 83, 500};
    TickLevelFollow(1000);
    CharacterDatabase.Work();
    CHECK_EQ(saved.journal.at(42).oldLevel, 80u);
    CHECK_EQ(saved.journal.at(42).newLevel, 83u);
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
        CHECK(maps == std::set<std::uint32_t>({643, 645, 657, 725, 960}));
    }
}

// Playerbots' level reset rerolls a bot it finds above its top level, which is never more than 80.
LEEROY_TEST(LevelFollowReload_WarnsWhilePlayerbotsWouldResetALiftedMember)
{
    struct { char const *follow, *reset, *spareGuild; int warned; } const cases[] = {
        {"1", "0", "0", 0}, {"1", "1", "0", 1}, {"1", "1", "1", 0}, {"0", "1", "0", 0}};
    for (auto const& one : cases)
    {
        config.values = {{"Leeroy.LevelFollow.Enable", one.follow}, {"Playerbots.ResetBotLevel.Enabled", one.reset},
            {"Playerbots.ResetBotLevel.IgnoreGuildBotsWithRealPlayers", one.spareGuild}};
        warnings = 0;
        ReloadLevelFollow();
        CHECK_EQ(warnings, one.warned);
    }
}
