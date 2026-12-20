// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LevelFollow.h"
#include "GuildPorts.h"
#include "LeeroyLevelFollowPolicy.h"
#include "LeeroySwitch.h"
#include "Realm/RealmPorts.h"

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

// Her first old level stays; only the new one moves with each lift.
bool RecordLift(std::uint32_t guid, std::uint32_t from, std::uint32_t to)
{
    if (!EnsureJournal())
        return false;
    CharacterDatabase.DirectExecute("INSERT INTO `leeroy_level_journal` "
        "(`guid`, `old_level`, `new_level`, `lifted_ts`) VALUES ({}, {}, {}, {}) "
        "ON DUPLICATE KEY UPDATE `new_level` = {}, `lifted_ts` = {}",
        guid, from, to, NowUnixMs(), to, NowUnixMs());
    auto const stored = CharacterDatabase.Query(
        "SELECT `old_level`, `new_level` FROM `leeroy_level_journal` WHERE `guid` = {}", guid);
    if (stored && stored->Fetch()[1].Get<uint8>() == to)
        return true;
    LOG_ERROR("module.leeroy", "level_follow_unrecorded guid={} from={} to={}", guid, from, to);
    journalReady = false; // tried again in a minute
    return false;
}

std::vector<JournalRow> ReadJournal()
{
    std::vector<JournalRow> rows;
    if (!EnsureJournal())
        return rows;
    if (auto result = CharacterDatabase.Query(
            "SELECT `guid`, `old_level`, `new_level`, `lifted_ts` FROM `leeroy_level_journal` ORDER BY `guid`"))
    {
        do
        {
            Field const* fields = result->Fetch();
            rows.push_back({fields[0].Get<uint32>(), fields[1].Get<uint8>(), fields[2].Get<uint8>(),
                fields[3].Get<uint64>()});
        } while (result->NextRow());
    }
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
    if (refusal.empty() && !SetLevelTo(member, row.oldLevel))
        return "refused";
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
        if (!journalReady)
        {
            handler->SendErrorMessage("The level journal cannot be read now.");
            return false;
        }
        for (auto const& row : rows)
            handler->PSendSysMessage("{}: {} -> {}", NameOf(row.guid), row.oldLevel, row.newLevel);
        handler->PSendSysMessage("{} lifted member(s).", rows.size());
        return true;
    }

    static bool HandleRestore(ChatHandler* handler, std::string who)
    {
        auto const rows = ReadJournal();
        if (!journalReady)
        {
            handler->SendErrorMessage("The level journal cannot be read now.");
            return false;
        }
        bool const all = who == "all";
        std::uint32_t only = 0;
        if (!all && normalizePlayerName(who))
            only = sCharacterCache->GetCharacterGuidByName(who).GetCounter();
        std::uint32_t found = 0, restored = 0;
        for (auto const& row : rows)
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
    auto parsed = ParseLevelFollowMaps(sConfigMgr->GetOption<std::string>("Leeroy.LevelFollow.Maps", "960,645"));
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
        auto const lift = LiftToHisLevel(state,
            [guid](std::uint32_t from, std::uint32_t to) { return RecordLift(guid, from, to); },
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
            LOG_WARN("module.leeroy", "level_follow_refused guid={} level={}", guid, state.level);
        }
    }
}

void AddLevelFollowScripts()
{
    new LeeroyLevelCommandScript();
}
}
