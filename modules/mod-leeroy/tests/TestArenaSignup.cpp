// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyArenaSignupPolicy.h"
#include "TestHarness.h"

#include <cstdint>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

// Game boundaries only. The packet script comes from src/LeeroyArenaSignup.cpp.
namespace
{
enum OpcodeClient : std::uint16_t
{
    CMSG_PETITION_BUY = 0x1BD, CMSG_PETITION_SHOW_SIGNATURES = 0x1BE, CMSG_PETITION_SIGN = 0x1C0,
    CMSG_OFFER_PETITION = 0x1C3, CMSG_TURN_IN_PETITION = 0x1C4, CMSG_ARENA_TEAM_INVITE = 0x34F,
    CMSG_ARENA_TEAM_ACCEPT = 0x351
};
constexpr OpcodeClient kSignups[] = {CMSG_PETITION_BUY, CMSG_PETITION_SIGN, CMSG_OFFER_PETITION,
    CMSG_ARENA_TEAM_INVITE};
enum PacketProcessing { PROCESS_INPLACE, PROCESS_THREADUNSAFE, PROCESS_THREADSAFE };
enum ServerHook { SERVERHOOK_CAN_PACKET_RECEIVE };
enum WorldHook { WORLDHOOK_ON_UPDATE };
enum ServerConfigs { CONFIG_MAX_PLAYER_LEVEL };

struct WorldPacket
{
    OpcodeClient opcode;
    int position = 0;
    std::uint16_t GetOpcode() const { return opcode; }
};
struct WorldSession { };

struct FakeWorld
{
    std::uint32_t cap = 90;
    int reads = 0, writes = 0;
    std::uint32_t getIntConfig(ServerConfigs) { ++reads; return cap; }
    void setIntConfig(ServerConfigs, std::uint32_t value) { ++writes; cap = value; }
} world;
FakeWorld* const sWorld = &world;

struct FakeModule
{
    struct Settings { bool arenaSignup = true; } settings;
    bool enabled = true;
    int reads = 0;
    bool Enabled() { ++reads; return enabled; }
    Settings const& Config() { ++reads; return settings; }
} module_;
struct LeeroyModule { static FakeModule& Instance() { return module_; } };

struct ClientOpcodeHandler
{
    PacketProcessing ProcessingPlace = PROCESS_THREADUNSAFE;
    bool malformed = false;
    mutable std::vector<std::uint32_t> caps;
    mutable WorldSession* session = nullptr;
    void Call(WorldSession* owner, WorldPacket& packet) const
    {
        session = owner;
        caps.push_back(world.cap);
        ++packet.position;                                  // the core reads its fields off the packet
        if (malformed)
            throw std::out_of_range("read past the end of the packet");
    }
} coreHandler;
struct FakeTable { ClientOpcodeHandler const* operator[](OpcodeClient) const { return &coreHandler; } } opcodeTable;

struct ServerScript
{
    ServerScript(char const*, std::vector<int> hooks)
    {
        CHECK(hooks == std::vector<int>{SERVERHOOK_CAN_PACKET_RECEIVE});
    }
    virtual ~ServerScript() = default;
    virtual bool CanPacketReceive(WorldSession*, WorldPacket const&) { return true; }
};
struct WorldScript
{
    WorldScript(char const*, std::vector<int> hooks) { CHECK(hooks == std::vector<int>{WORLDHOOK_ON_UPDATE}); }
    virtual ~WorldScript() = default;
    virtual void OnUpdate(std::uint32_t) { }
};
}

#include "ArenaSignup.inc"

namespace
{
void Reset(std::uint32_t cap)
{
    world = {};
    world.cap = cap;
    module_ = {};
    coreHandler = {};
    worldThread = {};
    ArenaSignupThread().OnUpdate(50);       // this thread is the world's
}

void OnAnotherThread(void (*run)())
{
    std::thread(run).join();
}

// True: the core goes on to handle the packet itself.
bool Receive(OpcodeClient opcode)
{
    WorldSession session;
    WorldPacket const packet{opcode};
    ArenaSignupScript script;
    bool const passed = script.CanPacketReceive(&session, packet);
    CHECK_EQ(packet.position, 0);
    CHECK(coreHandler.caps.empty() || coreHandler.session == &session);
    return passed;
}
}

LEEROY_TEST(ArenaSignup_TheFourPacketsRunOnceWithTheFloorAt80)
{
    for (auto opcode : kSignups)
        for (std::uint32_t cap : {81u, 85u, 90u})
        {
            Reset(cap);
            CHECK(!Receive(opcode));
            CHECK(coreHandler.caps == std::vector<std::uint32_t>{80});
            CHECK_EQ(world.cap, cap);
        }
}

LEEROY_TEST(ArenaSignup_AMalformedPacketThrowsToTheCoreWithTheCapRestored)
{
    for (auto opcode : kSignups)
    {
        Reset(90);
        coreHandler.malformed = true;
        bool thrown = false;
        try { Receive(opcode); } catch (std::out_of_range const&) { thrown = true; }
        CHECK(thrown);
        CHECK_EQ(world.cap, 90u);
    }
}

LEEROY_TEST(ArenaSignup_TheGuardRestoresOnAnEarlyReturn)
{
    std::uint32_t cap = 90, inside = 0;
    auto write = [&cap](std::uint32_t value) { cap = value; };
    auto leave = [&]
    {
        Leeroy::ScopedLevelCap const lowered(90, 80, write);
        inside = cap;
        if (inside)
            return 1;
        return 2;
    };
    CHECK_EQ(leave(), 1);
    CHECK_EQ(inside, 80u);
    CHECK_EQ(cap, 90u);
}

LEEROY_TEST(ArenaSignup_AtACapOf80OrLessTheCoreDecidesAlone)
{
    for (auto opcode : kSignups)
        for (std::uint32_t cap : {60u, 70u, 80u})
        {
            Reset(cap);
            CHECK(Receive(opcode));
            CHECK(coreHandler.caps.empty());
            CHECK_EQ(world.writes, 0);
        }
}

LEEROY_TEST(ArenaSignup_TheSwitchAndTheModuleTurnItOff)
{
    for (bool byModule : {true, false})
    {
        Reset(90);
        (byModule ? module_.enabled : module_.settings.arenaSignup) = false;
        CHECK(Receive(CMSG_PETITION_SIGN));
        CHECK(coreHandler.caps.empty());
        CHECK_EQ(world.writes, 0);
    }
}

// The hook also runs on map threads, for the packets the core handles there.
LEEROY_TEST(ArenaSignup_AnyOtherPacketReadsNoSetting)
{
    for (auto opcode : {CMSG_PETITION_SHOW_SIGNATURES, CMSG_TURN_IN_PETITION, CMSG_ARENA_TEAM_ACCEPT})
    {
        Reset(90);
        CHECK(Receive(opcode));
        CHECK(coreHandler.caps.empty());
        CHECK_EQ(world.reads + world.writes + module_.reads, 0);
    }
}

// If the core ever moves one of them to a map thread, lowering the cap there would be a data race.
LEEROY_TEST(ArenaSignup_APacketOffTheWorldThreadIsLeftAlone)
{
    for (auto place : {PROCESS_INPLACE, PROCESS_THREADSAFE})
    {
        Reset(90);
        coreHandler.ProcessingPlace = place;
        CHECK(Receive(CMSG_ARENA_TEAM_INVITE));
        CHECK(coreHandler.caps.empty());
        CHECK_EQ(world.reads + world.writes + module_.reads, 0);
    }
}

// Where the core means an opcode to run says nothing of who calls: a bot's packets could be drained on a map thread,
// while other map threads read the cap.
LEEROY_TEST(ArenaSignup_OnAnyOtherThreadTheCoreDecidesAlone)
{
    for (int pass = 0; pass < 2; ++pass)
    {
        Reset(90);
        OnAnotherThread([]
        {
            for (auto opcode : kSignups)
                CHECK(Receive(opcode));
        });
        CHECK(coreHandler.caps.empty());
        CHECK_EQ(world.reads + world.writes + module_.reads, 0);
        CHECK(!Receive(CMSG_PETITION_SIGN));        // and the world thread still may
    }
}

LEEROY_TEST(ArenaSignup_BeforeTheFirstWorldUpdateNoThreadMay)
{
    Reset(90);
    worldThread = {};
    CHECK(Receive(CMSG_PETITION_SIGN));
    CHECK(coreHandler.caps.empty());
    CHECK_EQ(world.writes, 0);
}

LEEROY_TEST(ArenaSignup_TheFirstWorldUpdateSettlesWhichThread)
{
    Reset(90);
    OnAnotherThread([] { ArenaSignupThread().OnUpdate(50); });
    CHECK(!Receive(CMSG_PETITION_SIGN));
}

// It handles the packet itself, so the two fences that may refuse one must see it first (hooks run in this order).
LEEROY_TEST(ArenaSignup_IsRegisteredAfterTheRealmAndQueueFences)
{
    std::ifstream file(LEEROY_SOURCE "/mod_leeroy_loader.cpp");
    std::string const text{std::istreambuf_iterator<char>(file), {}};
    auto const body = text.find("void Addmod_leeroyScripts()");
    CHECK(body != std::string::npos);
    auto const at = [&](char const* call) { return text.find(call, body); };
    auto const signup = at("AddSC_leeroy_arena_signup();");
    CHECK(signup != std::string::npos);
    CHECK(at("AddSC_leeroy_realm();") < signup);
    CHECK(at("AddSC_leeroy_queue_fence();") < signup);
}
