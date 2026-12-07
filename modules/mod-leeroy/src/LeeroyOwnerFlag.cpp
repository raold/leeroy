// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyBattleground.h"
#include "LeeroyModule.h"
#include "LeeroyProtocol.h"

#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Log.h"
#include "ObjectMgr.h"
#include "Player.h"

#include <optional>
#include <string>

using namespace Acore::ChatCommands;

// His `.bot [name]`: the owner marks the moment a member just sounded like a bot. One owner_flag event (the member he
// named, 0 for none) goes to the mind, which matches it to the member's recent line (or counts it unmatched) and
// keeps it in owner_flag only. The game cannot know what the mind will find, so a sent flag always answers "Noted."
//
// Only Leeroy.HumanGuid may use it. Anyone else gets nothing at all: the handler sets the core's error flag and
// returns false, so the core prints neither a reply nor the command's syntax help (a false return without that flag
// prints the help). The core's own "no such command" cannot be had for a command that exists; a player without the
// command-not-found permission never sees that line anyway. Every refusal of his is a system message to him alone:
// more than one word (the usage), a name that is no cast member ("No guild member by that name.", nothing sent), and
// the module switched off (nothing would reach the mind).
namespace
{
class LeeroyOwnerFlagCommandScript final : public CommandScript
{
public:
    LeeroyOwnerFlagCommandScript() : CommandScript("LeeroyOwnerFlagCommandScript") { }

    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commandTable =
        {
            { "bot", HandleBotMoment, SEC_PLAYER, Console::No },
        };
        return commandTable;
    }

    static bool HandleBotMoment(ChatHandler* handler, Tail args)
    {
        LeeroyModule& module = LeeroyModule::Instance();
        Player* player = handler->GetPlayer();
        if (!player || player->GetGUID().GetCounter() != module.HumanGuid())
        {
            handler->SetSentErrorMessage(true);
            return false;
        }
        if (!module.Enabled())
        {
            handler->SendErrorMessage("Not noted: mod-leeroy is off.");
            return false;
        }
        std::optional<std::string> const name = Leeroy::Battleground::ParseBotMomentArgs(args);
        if (!name)
        {
            handler->SendErrorMessage("Usage: .bot [name]");
            return false;
        }
        uint32 guid = 0;
        if (!name->empty())
        {
            std::string normalized = *name;
            ObjectGuid const found = normalizePlayerName(normalized)
                ? sCharacterCache->GetCharacterGuidByName(normalized) : ObjectGuid::Empty;
            if (found.IsEmpty() || !module.Cast().IsCast(found.GetCounter()))
            {
                handler->SendErrorMessage("No guild member by that name.");
                return false;
            }
            guid = found.GetCounter();
        }
        module.Publish(Leeroy::EncodeOwnerFlag(Leeroy::NowUnixMs(), guid), false);
        LOG_INFO("module.leeroy", "owner_flag_sent guid={}", guid);
        handler->SendSysMessage("Noted.");
        return true;
    }
};
}

void AddSC_leeroy_owner_flag()
{
    new LeeroyOwnerFlagCommandScript();
}
