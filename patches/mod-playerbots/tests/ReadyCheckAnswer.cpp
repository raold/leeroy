// Game boundaries only. SendReadyConfirm comes from the applied module.
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <vector>

using uint8 = std::uint8_t;
using uint16 = std::uint16_t;
using uint64 = std::uint64_t;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "ready check answer regression: " << what << "\n";
    throw std::runtime_error(what);
}

enum Opcodes : uint16
{
    MSG_RAID_READY_CHECK = 0x322
};

struct ObjectGuid
{
    uint64 raw = 0;
};

// Little-endian, as ByteBuffer writes it.
struct WorldPacket
{
    explicit WorldPacket(uint16 opcode, std::size_t = 200) : opcode(opcode) {}
    WorldPacket& operator<<(uint8 value)
    {
        bytes.push_back(value);
        return *this;
    }
    WorldPacket& operator<<(ObjectGuid guid)
    {
        for (int i = 0; i < 8; ++i)
            bytes.push_back(static_cast<uint8>(guid.raw >> (8 * i)));
        return *this;
    }

    uint16 opcode;
    std::vector<uint8> bytes;
};

struct WorldSession
{
    // WorldSession::HandleRaidReadyCheckOpcode takes an empty packet as a request, and reads one uint8 from any other.
    void HandleRaidReadyCheckOpcode(WorldPacket& packet)
    {
        ++calls;
        opcode = packet.opcode;
        size = packet.bytes.size();
        state = packet.bytes.empty() ? -1 : packet.bytes.front();
    }

    int calls = 0;
    int state = -1;
    uint16 opcode = 0;
    std::size_t size = 0;
};

struct Player
{
    ObjectGuid GetGUID() const { return guid; }
    WorldSession* GetSession() { return &session; }

    ObjectGuid guid;
    WorldSession session;
};

#include "SendReadyConfirm.inc"

int main()
{
    // GUIDs whose low byte is 0 (read as "not ready"), 1 (read as "ready" by accident) and anything else.
    for (uint64 guid : {uint64(0x100), uint64(0x101), uint64(0x1A7)})
    {
        Player bot;
        bot.guid.raw = guid;
        SendReadyConfirm(&bot);
        check(bot.session.calls == 1, "a bot must answer once");
        check(bot.session.opcode == MSG_RAID_READY_CHECK, "the answer must be a ready check packet");
        check(bot.session.state == 1, "the state the core reads must be ready, whatever the bot's GUID");
        check(bot.session.size == 1, "the answer must be the state byte alone, as the client sends it");
    }
    return 0;
}
