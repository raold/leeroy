// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyArenaSignupPolicy.h"
#include "LeeroyModule.h"

#include "Opcodes.h"
#include "ServerScript.h"
#include "World.h"
#include "WorldPacket.h"
#include "WorldSession.h"

namespace
{
class ArenaSignupScript final : public ServerScript
{
public:
    ArenaSignupScript() : ServerScript("LeeroyArenaSignup", {SERVERHOOK_CAN_PACKET_RECEIVE}) { }
    bool CanPacketReceive(WorldSession*, WorldPacket const&) override { return true; }
};
}

void AddSC_leeroy_arena_signup()
{
    new ArenaSignupScript();
}
