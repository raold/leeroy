// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LevelFollow.h"
#include "GuildPorts.h"
#include "LeeroyLevelFollowPolicy.h"
#include "LeeroySwitch.h"
#include "Realm/RealmPorts.h"

#include "AiFactory.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Config.h"
#include "DatabaseEnv.h"
#include "Group.h"
#include "Log.h"
#include "Map.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "PlayerbotFactory.h"
#include "Playerbots.h"
#include "QueryResult.h"
#include "World.h"

#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace Acore::ChatCommands;

namespace Leeroy::Guild
{
namespace
{
constexpr std::uint32_t kPassMs = 1000, kLiftsPerPass = 5;
constexpr std::uint64_t kJournalRetryMs = 60000;
constexpr std::uint32_t kThickHide = 16931, kCatTemplate = 3; // how playerbots tells a bear from a cat

// Created by the module on first use, not by the core's updater: while nobody is lifted the characters DB stays
// exactly as it was. One row per lifted member, with the level she had before her first lift.
constexpr char const* kCreateJournal =
    "CREATE TABLE IF NOT EXISTS `leeroy_level_journal` ("
    "`guid` INT UNSIGNED NOT NULL, "
    "`old_level` TINYINT UNSIGNED NOT NULL, "
    "`new_level` TINYINT UNSIGNED NOT NULL, "
    "`lifted_ts` BIGINT UNSIGNED NOT NULL, "
    "PRIMARY KEY (`guid`)"
    ") ENGINE=InnoDB COMMENT='mod-leeroy: levels of members raised to his, for .leeroy level restore'";

struct JournalRow
{
    std::uint32_t guid = 0, oldLevel = 0, newLevel = 0;
    std::uint64_t liftedTs = 0;
};

// World thread only.
bool enabled = false;
std::set<std::uint32_t> maps;
std::uint32_t untilPass = 0;
bool journalReady = false;
std::uint64_t journalRetryAt = 0;
std::set<std::uint32_t> refused; // another module's hook refused the level; asked again after a reload

bool EnsureJournal()
{
    if (journalReady)
        return true;
    auto const now = Realm::NowMs();
    if (now < journalRetryAt)
        return false;
    journalRetryAt = now + kJournalRetryMs;
    CharacterDatabase.DirectExecute(kCreateJournal);
    // COUNT(*) always has a row: no result is a failed read, not an empty table.
    journalReady = CharacterDatabase.Query("SELECT COUNT(*) FROM `leeroy_level_journal`") != nullptr;
    if (!journalReady)
        LOG_ERROR("module.leeroy", "level_follow_journal_unreadable");
    return journalReady;
}

// Her first old level stays; only the new one moves with each lift. Gives the record's time, 0 when there is none.
std::uint64_t RecordLift(std::uint32_t guid, std::uint32_t from, std::uint32_t to)
{
    if (!EnsureJournal())
        return 0;
    std::uint64_t const now = NowUnixMs();
    CharacterDatabase.DirectExecute("INSERT INTO `leeroy_level_journal` "
        "(`guid`, `old_level`, `new_level`, `lifted_ts`) VALUES ({}, {}, {}, {}) "
        "ON DUPLICATE KEY UPDATE `new_level` = {}, `lifted_ts` = {}",
        guid, from, to, now, to, now);
    auto const stored = CharacterDatabase.Query(
        "SELECT `old_level`, `new_level` FROM `leeroy_level_journal` WHERE `guid` = {}", guid);
    if (stored && stored->Fetch()[1].Get<uint8>() == to)
        return now;
    LOG_ERROR("module.leeroy", "level_follow_unrecorded guid={} from={} to={}", guid, from, to);
    journalReady = false; // tried again in a minute
    return 0;
}

// The lift of that record did not happen. An earlier lift keeps its record, at the level she still has; without one
// the record goes. Her save commits with it, as in Restore.
void RecordRefusal(Player* member, std::uint64_t liftedTs)
{
    std::uint32_t const guid = member->GetGUID().GetCounter();
    auto transaction = CharacterDatabase.BeginTransaction();
    member->SaveToDB(transaction, false, false);
    transaction->Append("UPDATE `leeroy_level_journal` SET `new_level` = {} WHERE `guid` = {} AND `lifted_ts` = {}",
        std::uint32_t(member->GetLevel()), guid, liftedTs);
    transaction->Append("DELETE FROM `leeroy_level_journal` WHERE `guid` = {} AND `lifted_ts` = {} "
        "AND `old_level` = `new_level`", guid, liftedTs);
    CharacterDatabase.CommitTransaction(transaction);
}

// Nothing when the journal cannot be read. The join has a row even for an empty table, so no result is a failed read.
std::optional<std::vector<JournalRow>> ReadJournal()
{
    if (!EnsureJournal())
        return std::nullopt;
    auto const result = CharacterDatabase.Query(
        "SELECT j.`guid`, j.`old_level`, j.`new_level`, j.`lifted_ts` FROM (SELECT 1) AS one "
        "LEFT JOIN `leeroy_level_journal` AS j ON TRUE ORDER BY j.`guid`");
    if (!result)
    {
        LOG_ERROR("module.leeroy", "level_follow_journal_unreadable");
        journalReady = false; // tried again in a minute
        return std::nullopt;
    }
    std::vector<JournalRow> rows;
    do
    {
        Field const* fields = result->Fetch();
        if (!fields[0].IsNull())
            rows.push_back({fields[0].Get<uint32>(), fields[1].Get<uint8>(), fields[2].Get<uint8>(),
                fields[3].Get<uint64>()});
    } while (result->NextRow());
    return rows;
}

// A boolean switch: unset is `def`, and a value the core cannot read as a boolean is off, where GetOption<bool> would
// take `def` for it. A config value never holds a line break, so one stands for an unset key.
SwitchValue BoolSwitch(char const* key, bool def)
{
    static std::string const unset = "\n";
    std::string const raw = sConfigMgr->GetOption<std::string>(key, unset, false);
    return ReadSwitch(raw == unset ? std::nullopt : std::optional<std::string_view>(raw), def);
}

// The owner while the rule can apply to his group: in the world, grouped, on a listed map.
Player* FollowedHuman()
{
    if (!enabled || !GuildEnabled())
        return nullptr;
    Player* human = FindOnline(HumanGuid());
    return human && human->GetGroup() && !human->IsBeingTeleported() && maps.contains(human->GetMapId())
        ? human : nullptr;
}

bool WithHim(Player* member, Player* human)
{
    return human && member != human && member->GetGroup() == human->GetGroup()
        && member->GetMap() == human->GetMap();
}

// Weapon and defence skills stop at the old level's cap otherwise; professions and riding are left alone.
bool SetLevelTo(Player* member, std::uint32_t level)
{
    member->GiveLevel(static_cast<uint8>(level));
    if (member->GetLevel() != level)
        return false;
    member->UpdateSkillsToMaxSkillsForLevel();
    return true;
}

std::uint32_t TalentsSpent(Player* member)
{
    std::uint32_t spent = 0;
    for (auto const& [tab, points] : AiFactory::GetPlayerSpecTabs(member))
        spent += points;
    return spent;
}

// The template playerbots has for the tree she put most points in. None without talents, nor on a player's account,
// where the player picks them.
std::optional<std::uint32_t> TalentTemplate(Player* member)
{
    if (!Realm::IsOnRandomBotAccount(member->GetGUID().GetCounter()) || !TalentsSpent(member))
        return std::nullopt;
    std::uint32_t tree = AiFactory::GetPlayerSpecTab(member);
    if (member->getClass() == CLASS_DRUID && tree == DRUID_TAB_FERAL && !member->HasAura(kThickHide))
        tree = kCatTemplate;
    return sPlayerbotAIConfig.RandomClassSpecIndex[member->getClass()][tree];
}

// Empty when her old level is back.
std::string Restore(JournalRow const& row)
{
    Player* member = FindOnline(row.guid);
    LevelRestoreState state;
    state.oldLevel = row.oldLevel;
    if (member)
    {
        state.online = true;
        state.withHim = WithHim(member, FollowedHuman());
        state.alive = member->IsAlive();
        state.inCombat = member->IsInCombat();
        state.teleporting = member->IsBeingTeleported();
        state.level = member->GetLevel();
    }
    auto const refusal = LevelRestoreRefusal(state);
    if (!refusal.empty() && refusal != "not_above")
        return std::string(refusal);
    if (refusal.empty())
    {
        // With more talents spent than the old level has, the core takes them all. The template is read before that:
        // without talents playerbots picks a tree at random, and it does not refill them itself past a lowered level.
        auto const talents = TalentTemplate(member);
        if (!SetLevelTo(member, row.oldLevel))
            return "refused";
        if (talents && !TalentsSpent(member))
        {
            PlayerbotFactory::InitTalentsBySpecNo(member, static_cast<int>(*talents), true);
            if (member->GetFreeTalentPoints())
                PlayerbotFactory(member, member->GetLevel()).InitTalentsTree(true);
            LOG_INFO("module.leeroy", "level_follow_talents guid={} spec={}", row.guid, *talents);
        }
    }
    // Her save and the end of its record commit together, later and off this thread: a crash before that keeps the
    // record. A lift in between writes a newer one, which this must not take away.
    auto transaction = CharacterDatabase.BeginTransaction();
    member->SaveToDB(transaction, false, false);
    transaction->Append("DELETE FROM `leeroy_level_journal` WHERE `guid` = {} AND `lifted_ts` = {}", row.guid,
        row.liftedTs);
    CharacterDatabase.CommitTransaction(transaction);
    if (refusal.empty())
        LOG_INFO("module.leeroy", "level_follow_restored guid={} from={} to={}", row.guid, state.level,
            row.oldLevel);
    return {};
}

std::string NameOf(std::uint32_t guid)
{
    std::string name;
    if (!sCharacterCache->GetCharacterNameByGuid(Realm::PlayerGuid(guid), name))
        name = "?";
    return name + " (" + std::to_string(guid) + ")";
}

class LeeroyLevelCommandScript final : public CommandScript
{
public:
    LeeroyLevelCommandScript() : CommandScript("LeeroyLevelCommandScript") { }

    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable levelTable =
        {
            { "list", HandleList, SEC_GAMEMASTER, Console::Yes },
            { "restore", HandleRestore, SEC_GAMEMASTER, Console::Yes },
        };
        static ChatCommandTable leeroyTable =
        {
            { "level", levelTable },
        };
        static ChatCommandTable commandTable =
        {
            { "leeroy", leeroyTable },
        };
        return commandTable;
    }

    static bool HandleList(ChatHandler* handler)
    {
        auto const rows = ReadJournal();
        if (!rows)
        {
            handler->SendErrorMessage("The level journal cannot be read now.");
            return false;
        }
        for (auto const& row : *rows)
            handler->PSendSysMessage("{}: {} -> {}", NameOf(row.guid), row.oldLevel, row.newLevel);
        handler->PSendSysMessage("{} lifted member(s).", rows->size());
        return true;
    }

    static bool HandleRestore(ChatHandler* handler, std::string who)
    {
        auto const rows = ReadJournal();
        if (!rows)
        {
            handler->SendErrorMessage("The level journal cannot be read now.");
            return false;
        }
        bool const all = who == "all";
        std::uint32_t only = 0;
        if (!all && normalizePlayerName(who))
            only = sCharacterCache->GetCharacterGuidByName(who).GetCounter();
        std::uint32_t found = 0, restored = 0;
        for (auto const& row : *rows)
        {
            if (!all && row.guid != only)
                continue;
            ++found;
            auto const refusal = Restore(row);
            if (refusal.empty())
            {
                ++restored;
                handler->PSendSysMessage("{}: back to {}.", NameOf(row.guid), row.oldLevel);
            }
            else
                handler->PSendSysMessage("{}: not now ({}).", NameOf(row.guid), refusal);
        }
        if (!found && !all)
        {
            handler->SendErrorMessage("No lifted member by that name.");
            return false;
        }
        handler->PSendSysMessage("{} of {} restored.", restored, found);
        return true;
    }
};
}

void ReloadLevelFollow()
{
    SwitchValue const value = BoolSwitch("Leeroy.LevelFollow.Enable", true);
    enabled = value.on;
    if (value.invalid)
        LOG_WARN("module.leeroy", "level_follow_invalid reason=switch_not_boolean");
    // Playerbots' level reset rerolls a bot it finds above its top level, 80 at most. Its own settings may load after
    // this module, so they are read from the file.
    if (enabled && sConfigMgr->GetOption<bool>("Playerbots.ResetBotLevel.Enabled", false, false)
        && !sConfigMgr->GetOption<bool>("Playerbots.ResetBotLevel.IgnoreGuildBotsWithRealPlayers", false, false))
        LOG_WARN("module.leeroy", "level_follow_conflict key=Playerbots.ResetBotLevel.Enabled");
    auto parsed = ParseLevelFollowMaps(
        sConfigMgr->GetOption<std::string>("Leeroy.LevelFollow.Maps", std::string(kLevelFollowMapsDefault)));
    if (parsed.bad)
        LOG_WARN("module.leeroy", "Leeroy.LevelFollow.Maps: {} entries are no map id and were left out", parsed.bad);
    maps = std::move(parsed.ids);
    refused.clear();
    untilPass = 0;
}

void TickLevelFollow(std::uint32_t diffMs)
{
    if (diffMs < untilPass)
    {
        untilPass -= diffMs;
        return;
    }
    untilPass = kPassMs;
    Player* human = FollowedHuman();
    if (!human)
        return;
    std::uint32_t const cap = sWorld->getIntConfig(CONFIG_MAX_PLAYER_LEVEL);
    std::uint32_t const guild = LeeroyModule::Instance().GuildId();
    std::uint32_t lifts = 0;
    for (GroupReference* ref = human->GetGroup()->GetFirstMember(); ref && lifts < kLiftsPerPass; ref = ref->next())
    {
        Player* member = ref->GetSource();
        if (!member || !member->IsInWorld() || !WithHim(member, human))
            continue;
        std::uint32_t const guid = member->GetGUID().GetCounter();
        if (refused.contains(guid))
            continue;
        LevelFollowState state;
        state.cast = IsCast(guid) && guild && member->GetGuildId() == guild;
        state.randomAccount = Realm::IsOnRandomBotAccount(guid);
        state.bot = GET_PLAYERBOT_AI(member) && !IsSelfBot(member);
        state.withHim = true;
        state.alive = member->IsAlive();
        state.inCombat = member->IsInCombat();
        state.teleporting = member->IsBeingTeleported();
        state.level = member->GetLevel();
        state.humanLevel = human->GetLevel();
        state.cap = cap;
        bool given = false;
        std::uint64_t liftedTs = 0;
        auto const lift = LiftToHisLevel(state,
            [guid, &liftedTs](std::uint32_t from, std::uint32_t to) { return liftedTs = RecordLift(guid, from, to); },
            [member, &given](std::uint32_t to) { given = SetLevelTo(member, to); });
        if (lift == LevelLift::Unrecorded)
            return; // the journal is down: nobody's level changes until it is back
        if (lift != LevelLift::Lifted)
            continue;
        ++lifts;
        if (given)
            LOG_INFO("module.leeroy", "level_follow_lifted guid={} from={} to={} map={}", guid, state.level,
                std::uint32_t(member->GetLevel()), member->GetMapId());
        else
        {
            refused.insert(guid);
            RecordRefusal(member, liftedTs);
            LOG_WARN("module.leeroy", "level_follow_refused guid={} level={}", guid, state.level);
        }
    }
}

void AddLevelFollowScripts()
{
    new LeeroyLevelCommandScript();
}
}
