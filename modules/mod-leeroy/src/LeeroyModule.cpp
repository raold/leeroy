// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyModule.h"
#include "LeeroyBattleground.h"
#include "LeeroyConfigSwitch.h"
#include "LeeroyInstanceMapPolicy.h"
#include "LeeroyPvpStandingPolicy.h"
#include "LeeroyRealmCommands.h"

#include "Config.h"
#include "Log.h"

#include <utility>
#include <algorithm>

namespace
{
uint32 ClampedOption(char const* key, uint32 fallback, uint32 low, uint32 high)
{
    uint32 const value = sConfigMgr->GetOption<uint32>(key, fallback);
    if (value >= low && value <= high)
        return value;
    uint32 const kept = std::clamp(value, low, high);
    LOG_ERROR("module.leeroy", "mod-leeroy: {} {} is out of range {}..{}, using {}", key, value, low, high, kept);
    return kept;
}
}

LeeroyModule& LeeroyModule::Instance()
{
    static LeeroyModule instance;
    return instance;
}

LeeroyModule::LeeroyModule()
    : _bridge([this](Leeroy::Bridge::LogLevel level, std::string const& message) { BridgeLog(level, message); })
{
}

LeeroyModule::~LeeroyModule()
{
    CloseLog();   // before _bridge's destructor runs Stop()
}

void LeeroyModule::LoadConfig(bool /*reload*/)
{
    LeeroyConfig cfg;
    cfg.enable = Leeroy::GuardOn("Leeroy.Enable", true, "the whole guild from playerbots' housekeeping");
    cfg.guildId = sConfigMgr->GetOption<uint32>("Leeroy.GuildId", 21);
    cfg.humanGuid = sConfigMgr->GetOption<uint32>("Leeroy.HumanGuid", 1);
    cfg.bridgeHost = sConfigMgr->GetOption<std::string>("Leeroy.Bridge.Host", "127.0.0.1");

    uint32 port = sConfigMgr->GetOption<uint32>("Leeroy.Bridge.Port", 7878);
    if (port < 1 || port > 65535)
    {
        LOG_ERROR("module.leeroy", "mod-leeroy: Leeroy.Bridge.Port {} is out of range 1..65535, keeping 7878", port);
        port = 7878;
    }
    cfg.bridgePort = static_cast<uint16>(port);

    cfg.keepCast = Leeroy::GuardOn("Leeroy.KeepCast", true, "the members from playerbots' housekeeping");
    cfg.bringCastOnline = Leeroy::FeatureOn("Leeroy.BringCastOnline", true);
    cfg.excludeFromOllamaChat = Leeroy::GuardOn("Leeroy.ExcludeFromOllamaChat", true,
        "the members from a second voice");
    cfg.bankRestockEnable = Leeroy::FeatureOn("Leeroy.Decisions.BankRestock.Enable", true);
    cfg.bankMailEnable = Leeroy::FeatureOn("Leeroy.Decisions.BankMail.Enable", true);
    cfg.realmEnable = Leeroy::FeatureOn("Leeroy.Realm.Enable", true);
    cfg.dayPlans = Leeroy::FeatureOn("Leeroy.DayPlans.Enable", true);
    cfg.lootReceipts = Leeroy::FeatureOn("Leeroy.LootReceipts.Enable", true);
    cfg.worldEnable = Leeroy::FeatureOn("Leeroy.World.Enable", true);
    cfg.playStyleEnable = Leeroy::FeatureOn("Leeroy.PlayStyle.Enable", true);
    cfg.playStyleTable = Leeroy::FeatureOn("Leeroy.PlayStyle.Table", true);
    cfg.raidLeadEnable = Leeroy::FeatureOn("Leeroy.RaidLead.Enable", true);
    cfg.realmMaxActionsPerTick = std::clamp(sConfigMgr->GetOption<uint32>("Leeroy.Realm.MaxActionsPerTick", 5), 1u, 20u);
    cfg.realmAnnounce = Leeroy::FeatureOn("Leeroy.Realm.Announce", true);
    cfg.castGuard = Leeroy::GuardOn("Leeroy.CastGuard", true, "the guild from losing members");
    cfg.queueFence = Leeroy::GuardOn("Leeroy.QueueFence.Enable", true, "his group from random queues");
    Leeroy::SwitchValue const arenaSignup = Leeroy::BoolSwitch("Leeroy.ArenaSignup.Enable", true);
    if (arenaSignup.invalid)
        LOG_WARN("module.leeroy", "arena_signup_invalid reason=switch_not_boolean");
    cfg.arenaSignup = arenaSignup.on;
    cfg.castArenaTeamsLeave = Leeroy::FeatureOn("Leeroy.CastArenaTeams.Leave", true);
    cfg.pvpStandingEnable = Leeroy::FeatureOn("Leeroy.PvpStanding.Enable", true);
    cfg.pvpStandingMinKills = ClampedOption("Leeroy.PvpStanding.MinKills", 15, 1, 1000);
    cfg.pvpStandingWindowDays = ClampedOption("Leeroy.PvpStanding.WindowDays", 7, 1, 60);
    cfg.pvpStandingResetHour = ClampedOption("Leeroy.PvpStanding.ResetHour", 6, 0, 23);
    cfg.pvpStandingBotHonorPercent = ClampedOption("Leeroy.PvpStanding.BotHonorPercent",
        Leeroy::PvpStanding::kDefaultBotHonorPercent, Leeroy::PvpStanding::kMinBotHonorPercent,
        Leeroy::PvpStanding::kMaxBotHonorPercent);
    cfg.instanceMapEnable = Leeroy::FeatureOn("Leeroy.InstanceMap.Enable", true);
    cfg.instanceMapIntervalMs = Leeroy::InstanceMap::ClampIntervalMs(
        sConfigMgr->GetOption<uint32>("Leeroy.InstanceMap.IntervalMs", Leeroy::InstanceMap::kDefaultIntervalMs));
    // The battleground capture (LeeroyEvents.cpp): a value that is not a boolean is off, and an update period outside
    // its range sends no bg_update; each says so once per config load.
    Leeroy::SwitchValue const battleground = Leeroy::BoolSwitch("Leeroy.Battleground.Enable", true);
    if (battleground.invalid)
        LOG_WARN("module.leeroy", "battleground_invalid reason=switch_not_boolean");
    cfg.battlegroundEnable = battleground.on;
    uint32 const updateMs = sConfigMgr->GetOption<uint32>("Leeroy.Battleground.UpdateMs",
        Leeroy::Battleground::kDefaultUpdateMs);
    bool const updateInRange = updateMs >= Leeroy::Battleground::kMinUpdateMs
        && updateMs <= Leeroy::Battleground::kMaxUpdateMs;
    if (!updateInRange)
        LOG_WARN("module.leeroy", "battleground_update_invalid update_ms={} reason=out_of_range", updateMs);
    cfg.battlegroundUpdateMs = updateInRange ? updateMs : 0;
    // Relative whitelist paths name files beside mod_leeroy.conf, where the core loads module configs from.
    std::string const moduleConfigDir = sConfigMgr->GetConfigPath() + "modules/";
    cfg.realmPlacesFile = Leeroy::Realm::ResolveCsvPath(moduleConfigDir,
        sConfigMgr->GetOption<std::string>("Leeroy.Realm.PlacesFile", "leeroy_places.csv"));
    cfg.realmItemsFile = Leeroy::Realm::ResolveCsvPath(moduleConfigDir,
        sConfigMgr->GetOption<std::string>("Leeroy.Realm.ItemsFile", "leeroy_items.csv"));

    _config = cfg;
    _enabled = cfg.enable;
    _worldEnabled = cfg.worldEnable;
    _guildId = cfg.guildId;
    _humanGuid = cfg.humanGuid;
    _excludeFromOllama = cfg.excludeFromOllamaChat;
    _instanceMapEnabled = cfg.instanceMapEnable;
    _instanceMapIntervalMs = cfg.instanceMapIntervalMs;
    _battlegroundEnabled = cfg.battlegroundEnable;
    _battlegroundUpdateMs = cfg.battlegroundUpdateMs;
}

bool LeeroyModule::IsTracked(uint32 lowGuid) const
{
    return lowGuid == HumanGuid() || _cast.IsCast(lowGuid);
}

void LeeroyModule::Publish(std::string line, bool droppable)
{
    if (!Enabled())
        return;
    _bridge.PublishEvent(std::move(line), droppable);
}

// The bridge calls this from its io thread as well as from the world thread; the core logger is thread-safe.
void LeeroyModule::BridgeLog(Leeroy::Bridge::LogLevel level, std::string const& message) const
{
    if (_logClosed.load())
        return;
    switch (level)
    {
        case Leeroy::Bridge::LogLevel::Info:
            LOG_INFO("module.leeroy", "mod-leeroy: {}", message);
            break;
        case Leeroy::Bridge::LogLevel::Warn:
            LOG_WARN("module.leeroy", "mod-leeroy: {}", message);
            break;
        case Leeroy::Bridge::LogLevel::Error:
            LOG_ERROR("module.leeroy", "mod-leeroy: {}", message);
            break;
    }
}
