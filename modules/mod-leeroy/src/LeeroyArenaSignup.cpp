// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyArenaSignupPolicy.h"
#include "LeeroyModule.h"

#include "Opcodes.h"
#include "ServerScript.h"
#include "World.h"
#include "WorldPacket.h"
#include "WorldScript.h"
#include "WorldSession.h"

#include <thread>

namespace
{
static_assert(Leeroy::kArenaSignupOpcodes == std::array<std::uint16_t, 4>{
    CMSG_PETITION_BUY, CMSG_PETITION_SIGN, CMSG_OFFER_PETITION, CMSG_ARENA_TEAM_INVITE});

std::thread::id worldThread;

class ArenaSignupThread final : public WorldScript
{
public:
    ArenaSignupThread() : WorldScript("LeeroyArenaSignupThread", {WORLDHOOK_ON_UPDATE}) { }

    void OnUpdate(std::uint32_t) override { }
};

class ArenaSignupScript final : public ServerScript
{
public:
    ArenaSignupScript() : ServerScript("LeeroyArenaSignup", {SERVERHOOK_CAN_PACKET_RECEIVE}) { }

    // False when the core's own handler has run here already, with the cap read as 80.
    bool CanPacketReceive(WorldSession* session, WorldPacket const& packet) override
    {
        // The opcode comes first: this hook also runs on map threads, which must read none of the settings below.
        if (!Leeroy::IsArenaSignup(packet.GetOpcode()))
            return true;
        auto const* handler = opcodeTable[static_cast<OpcodeClient>(packet.GetOpcode())];
        // The cap is the whole server's. Lowering it is safe only because the core runs these four handlers on the
        // world thread, while no map thread is running; if that ever changes, the cap stays as it is.
        if (!handler || handler->ProcessingPlace != PROCESS_THREADUNSAFE)
            return true;
        auto& module = LeeroyModule::Instance();
        if (!module.Enabled() || !module.Config().arenaSignup)
            return true;
        std::uint32_t const cap = sWorld->getIntConfig(CONFIG_MAX_PLAYER_LEVEL);
        if (cap <= Leeroy::kArenaSignupFloor)
            return true;
        WorldPacket copy(packet);
        Leeroy::ScopedLevelCap const lowered(cap, Leeroy::kArenaSignupFloor,
            [](std::uint32_t level) { sWorld->setIntConfig(CONFIG_MAX_PLAYER_LEVEL, level); });
        handler->Call(session, copy);
        return false;
    }
};
}

void AddSC_leeroy_arena_signup()
{
    new ArenaSignupThread();
    new ArenaSignupScript();
}
