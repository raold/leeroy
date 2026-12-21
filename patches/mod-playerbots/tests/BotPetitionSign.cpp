// Game boundaries only. PlayerbotHolder::HandleBotPackets comes from the applied module.
#include <cstdint>
#include <deque>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <vector>

using uint16 = std::uint16_t;
using uint32 = std::uint32_t;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "bot petition sign regression: " << what << "\n";
    throw std::runtime_error(what);
}

#define LOG_ERROR(...) do { } while (false)

enum OpcodeClient : uint16
{
    CMSG_PETITION_BUY = 0x1BD, CMSG_PETITION_SIGN = 0x1C0, CMSG_OFFER_PETITION = 0x1C3,
    CMSG_BATTLEFIELD_PORT = 0x2D5, CMSG_LEAVE_BATTLEFIELD = 0x2E1, CMSG_LFG_JOIN = 0x35C, UNKNOWN_OPCODE = 0x51E
};

struct WorldPacket
{
    uint16 opcode;
    uint16 GetOpcode() const { return opcode; }
};
struct WorldSession
{
    std::deque<uint16> queued;
    std::vector<uint16> handled;
    std::unique_ptr<WorldPacket> NextQueuedPacket()
    {
        if (queued.empty())
            return nullptr;
        auto packet = std::make_unique<WorldPacket>(WorldPacket{queued.front()});
        queued.pop_front();
        return packet;
    }
    uint32 GetAccountId() const { return 7; }
};
struct ClientOpcodeHandler
{
    void Call(WorldSession* session, WorldPacket& packet) const { session->handled.push_back(packet.GetOpcode()); }
} handler;
struct OpcodeTable
{
    ClientOpcodeHandler const* operator[](OpcodeClient opcode) const
    {
        return opcode == UNKNOWN_OPCODE ? nullptr : &handler;
    }
} opcodeTable;

struct ScriptMgr
{
    bool allow = true;
    std::vector<uint16> shown;
    bool CanPacketReceive(WorldSession*, WorldPacket const& packet)
    {
        shown.push_back(packet.GetOpcode());
        return allow;
    }
} scripts;
ScriptMgr* const sScriptMgr = &scripts;

struct PlayerbotHolder
{
    void HandleBotPackets(WorldSession* session);
};

#include "BotHandlePackets.inc"

std::vector<uint16> run(bool allow, std::deque<uint16> queued)
{
    scripts = {};
    scripts.allow = allow;
    WorldSession session;
    session.queued = std::move(queued);
    PlayerbotHolder().HandleBotPackets(&session);
    check(session.queued.empty(), "the whole queue must be drained");
    return session.handled;
}

int main()
{
    using Packets = std::vector<uint16>;

    check(run(false, {CMSG_PETITION_SIGN, CMSG_LFG_JOIN}) == Packets{CMSG_LFG_JOIN},
          "a signature a script has dealt with must not reach the core again, and the next packet must");
    check(scripts.shown == Packets{CMSG_PETITION_SIGN}, "the scripts must see the signature once, and nothing else");

    check(run(true, {CMSG_PETITION_SIGN}) == Packets{CMSG_PETITION_SIGN},
          "a signature no script takes goes to the core");
    check(scripts.shown == Packets{CMSG_PETITION_SIGN}, "the scripts must see every signature");

    // mod-leeroy's Realm fence refuses these for a bot it holds; a bot must still be able to leave a finished
    // battleground, so none of them may go through the scripts.
    Packets const others{CMSG_PETITION_BUY, CMSG_OFFER_PETITION, CMSG_BATTLEFIELD_PORT, CMSG_LEAVE_BATTLEFIELD,
                         CMSG_LFG_JOIN};
    check(run(false, {others.begin(), others.end()}) == others, "every other packet goes straight to the core");
    check(scripts.shown.empty(), "no other packet may be shown to the scripts");

    check(run(false, {UNKNOWN_OPCODE, CMSG_LFG_JOIN}) == Packets{CMSG_LFG_JOIN}, "an unknown packet is dropped alone");
    return 0;
}
