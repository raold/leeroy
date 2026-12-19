// Game boundaries only. PendingBotLogin and PlayerbotHolder::AddPlayerBot come from the applied module.
#include <cstdint>
#include <ctime>
#include <functional>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "add bot regression: " << what << "\n";
    throw std::runtime_error(what);
}

constexpr auto MINUTE = 60;
constexpr auto IN_MILLISECONDS = 1000;
uint32 now = 1000;
uint32 getMSTime() { return now; }
uint32 GetMSTimeDiffToNow(uint32 then) { return now - then; }

std::vector<std::string> infoLines;
template <typename... Args>
std::string render(std::string format, Args const&... args)
{
    auto const put = [&format](auto const& value)
    {
        std::ostringstream text;
        text << value;
        format.replace(format.find("{}"), 2, text.str());
    };
    (put(args), ...);
    return format;
}
#define LOG_INFO(channel, ...) infoLines.push_back(render(__VA_ARGS__))
#define LOG_DEBUG(channel, ...) static_cast<void>(0)

struct ObjectGuid
{
    uint32 raw = 0;
    uint32 GetCounter() const { return raw; }
    uint64 GetRawValue() const { return raw; }
    bool operator==(ObjectGuid const& other) const { return raw == other.raw; }
};
namespace std
{
template <>
struct hash<ObjectGuid>
{
    size_t operator()(ObjectGuid const& guid) const { return guid.raw; }
};
}

struct Player
{
    bool inWorld = true;
    bool IsInWorld() const { return inWorld; }
    uint32 GetGuildId() const { return 0; }
    ObjectGuid GetGUID() const { return {}; }
};

// One Player per guid, and a later login replaces the earlier one, as HashMapHolder<Player> does.
namespace ObjectAccessor
{
std::unordered_map<ObjectGuid, Player*> connected;
Player* FindConnectedPlayer(ObjectGuid guid)
{
    auto const itr = connected.find(guid);
    return itr == connected.end() ? nullptr : itr->second;
}
}

struct SQLQueryHolderBase
{
    virtual ~SQLQueryHolderBase() = default;
};
struct PlayerbotLoginQueryHolder : SQLQueryHolderBase
{
    PlayerbotLoginQueryHolder(uint32 master, uint32, ObjectGuid guid) : master(master), guid(guid) {}
    bool Initialize() { return true; }
    uint32 GetMasterAccountId() const { return master; }
    ObjectGuid GetGuid() const { return guid; }
    uint32 master;
    ObjectGuid guid;
};
struct
{
    std::shared_ptr<SQLQueryHolderBase> DelayQueryHolder(std::shared_ptr<SQLQueryHolderBase> holder) { return holder; }
} CharacterDatabase;

enum { SEC_PLAYER, EXPANSION_WRATH_OF_THE_LICH_KING };
struct QueryCallback
{
    void AfterComplete(std::function<void(SQLQueryHolderBase const&)>) {}
};
int sessionsCreated = 0;
struct WorldSession
{
    template <typename... Args>
    explicit WorldSession(uint32, Args&&...) { ++sessionsCreated; }
    Player* GetPlayer() const { return nullptr; }
    QueryCallback AddQueryHolderCallback(std::shared_ptr<SQLQueryHolderBase>) { return {}; }
};

struct Guild
{
    bool GetMember(ObjectGuid) const { return false; }
};
struct ChatHandler
{
    explicit ChatHandler(WorldSession*) {}
    void SendSysMessage(std::string const&) {}
};
struct
{
    uint32 GetCharacterAccountIdByGuid(ObjectGuid) { return 7; }
    bool GetCharacterNameByGuid(ObjectGuid, std::string&) { return true; }
} characterCache;
struct { WorldSession* FindSession(uint32) { return nullptr; } } sessionMgr;
struct { Guild* GetGuildById(uint32) { return nullptr; } } guildMgr;
struct { int GetDefaultDbcLocale() { return 0; } } world;
auto* sCharacterCache = &characterCache;
auto* sWorldSessionMgr = &sessionMgr;
auto* sGuildMgr = &guildMgr;
auto* sWorld = &world;
struct PlayerbotAIConfig
{
    bool AllowAccountBots = false, AllowGuildBots = false, AllowTrustedAccountBots = false;
    int MaxAddedBots = 40;
    static PlayerbotAIConfig& Instance()
    {
        static PlayerbotAIConfig config;
        return config;
    }
} sPlayerbotAIConfig;

#include "PendingBotLogin.inc"
;
struct PlayerbotHolder
{
    void AddPlayerBot(ObjectGuid playerGuid, uint32 masterAccountId);
    bool IsAccountLinked(uint32, uint32) { return false; }
    void HandlePlayerBotLoginCallback(PlayerbotLoginQueryHolder const&, WorldSession*) {}
    uint32 GetPlayerbotsCount() { return 0; }
    static void AbandonPendingLogin(ObjectGuid) {}
    static std::unordered_map<ObjectGuid, PendingBotLogin> botLoading;
};
std::unordered_map<ObjectGuid, PendingBotLogin> PlayerbotHolder::botLoading;
using PlayerbotMgr = PlayerbotHolder;
PlayerbotMgr* GET_PLAYERBOT_MGR(Player*) { return nullptr; }
struct PlayerbotsMgr
{
    static PlayerbotsMgr& instance()
    {
        static PlayerbotsMgr mgr;
        return mgr;
    }
    PlayerbotHolder* GetPlayerbotMgr(Player*) { return nullptr; }
};
struct RandomPlayerbotMgr : PlayerbotHolder
{
    static RandomPlayerbotMgr& instance()
    {
        static RandomPlayerbotMgr mgr;
        return mgr;
    }
    bool IsAddclassBot(uint32) { return false; }
};
#define sRandomPlayerbotMgr RandomPlayerbotMgr::instance()

#include "AddPlayerBot.inc"

ObjectGuid const BOT{2697};
void reset()
{
    for (auto& [guid, pending] : PlayerbotHolder::botLoading)
        delete pending.session;
    PlayerbotHolder::botLoading.clear();
    ObjectAccessor::connected.clear();
    sessionsCreated = 0;
    infoLines.clear();
    now += 60 * MINUTE * IN_MILLISECONDS;
}
// What HandlePlayerBotLoginCallback leaves behind: the Player is connected and its login is no longer pending.
// playerBots gets it only in a later queued operation, so the schedulers still count the bot as offline.
void finishLogin(Player& player)
{
    ObjectAccessor::connected[BOT] = &player;
    delete PlayerbotHolder::botLoading.at(BOT).session;
    PlayerbotHolder::botLoading.erase(BOT);
}

void offlineBotIsLoadedOnce()
{
    reset();
    sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    check(sessionsCreated == 1 && PlayerbotHolder::botLoading.count(BOT) == 1, "an offline bot must start loading");
    sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    check(sessionsCreated == 1, "a bot whose login is pending must not load again");
}
void connectedBotInWorldIsNotLoadedAgain()
{
    reset();
    Player player;
    sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    finishLogin(player);
    sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    check(sessionsCreated == 1, "a connected bot in the world must not load again");
    check(infoLines.empty(), "the ordinary refusal stays silent");
}
// The crash of 2026-12-19: loaded inside a raid without its group, the bot was being teleported out when the
// scheduler asked for it again. Two Players then shared its guid, and a battleground invite got the wrong one.
void connectedBotLeavingItsInstanceIsNotLoadedAgain()
{
    reset();
    Player player;
    sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    finishLogin(player);
    player.inWorld = false;
    sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    check(sessionsCreated == 1, "a connected bot out of the world must not load again");
    check(ObjectAccessor::FindConnectedPlayer(BOT) == &player, "the first Player keeps the guid");
}
void disconnectedBotLoadsAgain()
{
    reset();
    Player player;
    player.inWorld = false;
    sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    finishLogin(player);
    sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    check(sessionsCreated == 1, "it is refused while the Player is connected");
    ObjectAccessor::connected.clear();
    sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    check(sessionsCreated == 2, "a refusal must not outlive the connection");
}
void outOfWorldRefusalIsLoggedOnceAMinute()
{
    reset();
    Player player;
    player.inWorld = false;
    ObjectAccessor::connected[BOT] = &player;
    for (int i = 0; i < 4; ++i)
        sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    check(infoLines.size() == 1, "a burst of refusals logs one line");
    check(infoLines[0] == "bot_add_refused guid=2697 reason=out_of_world skipped=0", "the line carries id and code");
    now += MINUTE * IN_MILLISECONDS;
    sRandomPlayerbotMgr.AddPlayerBot(BOT, 0);
    check(infoLines.size() == 2, "the next minute logs again");
    check(infoLines[1] == "bot_add_refused guid=2697 reason=out_of_world skipped=3", "and counts what it left out");
}

int main()
{
    int failed = 0;
    for (auto* test : {offlineBotIsLoadedOnce, connectedBotInWorldIsNotLoadedAgain,
                       connectedBotLeavingItsInstanceIsNotLoadedAgain, disconnectedBotLoadsAgain,
                       outOfWorldRefusalIsLoggedOnceAMinute})
    {
        try
        {
            test();
        }
        catch (std::exception const&)
        {
            ++failed;
        }
    }
    return failed ? 1 : 0;
}
