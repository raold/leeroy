// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_LEEROY_MODULE_H
#define MOD_LEEROY_LEEROY_MODULE_H

#include "Define.h"
#include "LeeroyBridge.h"
#include "LeeroyCast.h"

#include <atomic>
#include <string>

struct LeeroyConfig
{
    bool enable = true;
    uint32 guildId = 21;
    uint32 humanGuid = 1;
    std::string bridgeHost = "127.0.0.1";
    uint16 bridgePort = 7878;
    bool keepCast = true;
    bool bringCastOnline = true;
    bool excludeFromOllamaChat = true;
    bool realmEnable = false;
    bool bankMailEnable = false;
    bool bankRestockEnable = false;
    bool dayPlans = false;
    bool lootReceipts = false;
    bool worldEnable = false;
    bool playStyleEnable = false;
    bool playStyleTable = true;
    bool raidLeadEnable = false;
    uint32 realmMaxActionsPerTick = 5;
    bool realmAnnounce = true;
    bool castGuard = true;
    bool queueFence = true;
    bool arenaSignup = true;
    bool castArenaTeamsLeave = true;
    bool pvpStandingEnable = true;
    uint32 pvpStandingMinKills = 15;
    uint32 pvpStandingWindowDays = 7;
    uint32 pvpStandingResetHour = 6;
    uint32 pvpStandingBotHonorPercent = 33;
    bool instanceMapEnable = true;
    uint32 instanceMapIntervalMs = 500;
    bool battlegroundEnable = true;
    uint32 battlegroundUpdateMs = 5000;   // 0: out of range, no bg_update
    std::string realmPlacesFile = "leeroy_places.csv";
    std::string realmItemsFile = "leeroy_items.csv";
};

class LeeroyModule
{
public:
    static LeeroyModule& Instance();

    void LoadConfig(bool reload);
    LeeroyConfig const& Config() const { return _config; }

    bool Enabled() const { return _enabled.load(); }
    bool WorldEnabled() const { return _worldEnabled.load(); }
    uint32 GuildId() const { return _guildId.load(); }
    uint32 HumanGuid() const { return _humanGuid.load(); }
    bool ExcludeFromOllama() const { return _excludeFromOllama.load(); }
    bool InstanceMapEnabled() const { return _instanceMapEnabled.load(); }       // any thread
    uint32 InstanceMapIntervalMs() const { return _instanceMapIntervalMs.load(); }
    bool BattlegroundEnabled() const { return _battlegroundEnabled.load(); }          // any thread
    uint32 BattlegroundUpdateMs() const { return _battlegroundUpdateMs.load(); }      // any thread; 0: no bg_update

    LeeroyCastRegistry& Cast() { return _cast; }
    Leeroy::Bridge& Bridge() { return _bridge; }
    bool IsTracked(uint32 lowGuid) const;               // human or cast, any thread
    void Publish(std::string line, bool droppable);     // any thread; no-op when disabled

    // OnShutdown, after Bridge().Stop(): from here on the bridge logs nothing, so a late Stop (~Bridge during
    // static destruction) cannot reach a core logger that may already be gone.
    void CloseLog() { _logClosed.store(true); }

private:
    LeeroyModule();
    ~LeeroyModule();

    void BridgeLog(Leeroy::Bridge::LogLevel level, std::string const& message) const;

    std::atomic<bool> _logClosed{false};   // declared before _bridge, so it outlives it
    LeeroyConfig _config;
    std::atomic<bool> _enabled{true};
    std::atomic<bool> _worldEnabled{false};
    std::atomic<uint32> _guildId{21};
    std::atomic<uint32> _humanGuid{1};
    std::atomic<bool> _excludeFromOllama{true};
    std::atomic<bool> _instanceMapEnabled{true};
    std::atomic<uint32> _instanceMapIntervalMs{500};
    std::atomic<bool> _battlegroundEnabled{true};
    std::atomic<uint32> _battlegroundUpdateMs{5000};
    LeeroyCastRegistry _cast;
    Leeroy::Bridge _bridge;
};

#endif
