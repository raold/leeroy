// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyInstanceMapPolicy.h"
#include "LeeroyModule.h"

#include "Chat.h"
#include "Group.h"
#include "Map.h"
#include "Player.h"
#include "PlayerScript.h"
#include "WorldPacket.h"

#include <cstdint>
#include <mutex>
#include <optional>
#include <string>
#include <vector>

namespace Leeroy::InstanceMap
{
// His position feed for the InstanceMapM addon (Contract A, pure policy Lib/LeeroyInstanceMapPolicy). His update runs
// on his map's thread, so only players on that same Map object are read.
class FeedScript final : public PlayerScript
{
public:
    FeedScript() : PlayerScript("LeeroyInstanceMapFeed", {PLAYERHOOK_ON_UPDATE}) { }

    void OnPlayerUpdate(Player* player, uint32 diff) override
    {
        LeeroyModule& module = LeeroyModule::Instance();
        if (!player || player->GetGUID().GetCounter() != module.HumanGuid())
            return;
        Map* map = player->IsInWorld() ? player->FindMap() : nullptr;
        Where where;
        where.session = reinterpret_cast<std::uintptr_t>(player->GetSession());
        where.guid = player->GetGUID().GetCounter();
        where.active = module.Enabled() && module.InstanceMapEnabled() && map && map->IsDungeon();
        if (where.active)
        {
            where.map = reinterpret_cast<std::uintptr_t>(map);
            where.mapId = map->GetId();
            where.instanceId = map->GetInstanceId();
        }
        std::optional<uint32> tick;
        {
            // Only his update gets here, but a reload can hand Leeroy.HumanGuid to a character on another map.
            std::lock_guard<std::mutex> lock(_mutex);
            tick = Step(_state, where, diff, module.InstanceMapIntervalMs());
        }
        if (!tick)
            return;

        Send(player, FormatSelf(*tick, where.mapId, player->GetPositionX(), player->GetPositionY(),
            player->GetPositionZ()));
        std::vector<GroupEntry> members;
        if (Group* group = player->GetGroup())
            for (GroupReference* ref = group->GetFirstMember(); ref; ref = ref->next())
            {
                Player* member = ref->GetSource();
                if (!member || member == player || !member->IsInWorld() || member->FindMap() != map)
                    continue;
                GroupEntry entry;
                entry.guidLow = member->GetGUID().GetCounter();
                entry.x = member->GetPositionX();
                entry.y = member->GetPositionY();
                entry.dead = !member->IsAlive();
                members.push_back(entry);
            }
        for (std::string const& body : FormatGroup(*tick, members))
            Send(player, body);
    }

private:
    // An addon whisper from him to himself: the client fires CHAT_MSG_ADDON("LIM1", body, "WHISPER", his name).
    // The GUID overload with no chat tag and no GM flag: the WorldObject one sends a GM's whisper as
    // SMSG_GM_MESSAGECHAT, and the owner is a GM; this is always SMSG_MESSAGECHAT.
    static void Send(Player* player, std::string const& body)
    {
        WorldPacket data;
        ObjectGuid const guid = player->GetGUID();
        std::string const& name = player->GetName();
        ChatHandler::BuildChatPacket(data, CHAT_MSG_WHISPER, LANG_ADDON, guid, guid, AddonText(body), uint8(0), name,
            name, 0, false);
        player->SendDirectMessage(&data);
    }

    std::mutex _mutex;
    FeedState _state;   // his login's feed
};
}

void AddSC_leeroy_instance_map()
{
    new Leeroy::InstanceMap::FeedScript();
}
