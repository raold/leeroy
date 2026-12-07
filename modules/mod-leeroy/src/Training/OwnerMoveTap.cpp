// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyCommands.h"
#include "LeeroyModule.h"
#include "LeeroyOwnerMove.h"
#include "LeeroyProtocol.h"
#include "LeeroySwitch.h"

#include "Config.h"
#include "Log.h"
#include "ObjectAccessor.h"
#include "Opcodes.h"
#include "Player.h"
#include "ScriptMgr.h"
#include "Spell.h"
#include "SpellInfo.h"
#include "UnitDefines.h"

#include <atomic>
#include <chrono>
#include <cstdint>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>

// The owner movement tap's game side (pure policy: Lib/LeeroyOwnerMove.h). It samples only Leeroy.HumanGuid, on every
// map: his own movement packets (MovementHandlerScript::OnPlayerMove, his map's thread), the only place the server
// learns where he is, and a world-tick read of him for the rest (still, target, cast, combat, mount, run speed). One
// owner_move event a second goes to the mind that armed it, while that mind is connected.
namespace Leeroy::OwnerMove
{
namespace
{
constexpr std::uint32_t Flag(MovementFlags flag) { return static_cast<std::uint32_t>(flag); }
constexpr std::uint16_t Op(Opcodes opcode) { return static_cast<std::uint16_t>(opcode); }
}
static_assert(Core::Forward == Flag(MOVEMENTFLAG_FORWARD) && Core::Backward == Flag(MOVEMENTFLAG_BACKWARD)
    && Core::StrafeLeft == Flag(MOVEMENTFLAG_STRAFE_LEFT) && Core::StrafeRight == Flag(MOVEMENTFLAG_STRAFE_RIGHT)
    && Core::Left == Flag(MOVEMENTFLAG_LEFT) && Core::Right == Flag(MOVEMENTFLAG_RIGHT)
    && Core::Walking == Flag(MOVEMENTFLAG_WALKING) && Core::Falling == Flag(MOVEMENTFLAG_FALLING)
    && Core::FallingFar == Flag(MOVEMENTFLAG_FALLING_FAR) && Core::Swimming == Flag(MOVEMENTFLAG_SWIMMING)
    && Core::Flying == Flag(MOVEMENTFLAG_FLYING),
    "the core's movement flags moved: update Lib/LeeroyOwnerMove.h");
static_assert(Core::OpJump == Op(MSG_MOVE_JUMP) && Core::OpSetFacing == Op(MSG_MOVE_SET_FACING),
    "the core's movement opcodes moved: update Lib/LeeroyOwnerMove.h");

namespace
{
// The sampler: packets on his map's thread, reads and batches on the world thread (which never runs while the maps
// update); the lock orders them all the same.
std::mutex tapLock;
Sampler sampler;
std::atomic<bool> tapActive{false};
std::atomic<std::uint32_t> tapOwner{0};
// World thread only.
bool tapEnabled = true;
std::uint32_t tapHz = kDefaultHz;
std::uint64_t armedSerial = 0;
bool configLoaded = false;

std::uint64_t SteadyMs()
{
    return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count());
}

// A boolean switch: unset is `def`, and a value the core cannot read as a boolean is off, where GetOption<bool> would
// take `def` for it. A config value never holds a line break, so one stands for an unset key.
SwitchValue BoolSwitch(char const* key, bool def)
{
    static std::string const unset = "\n";
    std::string const raw = sConfigMgr->GetOption<std::string>(key, unset, false);
    return ReadSwitch(raw == unset ? std::nullopt : std::optional<std::string_view>(raw), def);
}

// The spell on his cast bar or channel: a finished one still in flight (a Fireball's missile) is no longer his cast.
std::uint32_t CastingSpell(Player const* player)
{
    for (CurrentSpellTypes type : {CURRENT_GENERIC_SPELL, CURRENT_CHANNELED_SPELL})
        if (Spell const* spell = player->GetCurrentSpell(type))
            if (SpellInfo const* info = spell->GetSpellInfo();
                info && (spell->getState() == SPELL_STATE_PREPARING || spell->getState() == SPELL_STATE_CASTING))
                return info->Id;
    return 0;
}

// His state now, at `at` with these movement flags: from a movement packet (`opcode`, his client's own ms) or a
// world-tick read (opcode 0).
Sample Read(Player const* player, Position const& at, std::uint32_t coreFlags, std::uint16_t opcode,
    std::uint32_t clientMs, bool packet)
{
    Sample s;
    s.t = NowUnixMs();
    s.ct = clientMs;
    s.map = player->GetMapId();
    s.x = Centi(at.GetPositionX());
    s.y = Centi(at.GetPositionY());
    s.z = Centi(at.GetPositionZ());
    s.o = Milliradians(at.GetOrientation());
    s.f = MovementBits(coreFlags, opcode);
    if (packet) s.f |= Packet;
    if (player->IsMounted()) s.f |= Mounted;
    if (player->IsInCombat()) s.f |= Combat;
    if (!player->IsAlive()) s.f |= Dead;
    if (player->IsInFlight()) s.f |= Taxi;
    s.speed = CentiSpeed(player->GetSpeed(MOVE_RUN));
    ObjectGuid const target = player->GetTarget();
    s.target = target.GetCounter();
    s.targetEntry = target.GetEntry();
    s.spell = CastingSpell(player);
    return s;
}

void LoadConfig()
{
    SwitchValue const value = BoolSwitch("Leeroy.OwnerMove.Enable", true);
    if (value.invalid)
        LOG_WARN("module.leeroy", "owner_move_invalid reason=switch_not_boolean");
    std::int32_t const configured = sConfigMgr->GetOption<std::int32_t>("Leeroy.OwnerMove.Hz",
        static_cast<std::int32_t>(kDefaultHz));
    std::uint32_t const hz = ClampHz(configured);
    if (static_cast<std::int64_t>(hz) != configured)
        LOG_WARN("module.leeroy", "owner_move_hz_clamped configured={} hz={}", configured, hz);
    bool const changed = !configLoaded || value.on != tapEnabled || hz != tapHz;
    configLoaded = true;
    tapEnabled = value.on;
    tapHz = hz;
    {
        std::lock_guard<std::mutex> guard(tapLock);
        sampler.Configure(hz);
    }
    if (changed)
        LOG_INFO("module.leeroy", "owner_move {} hz={}", tapEnabled ? "on" : "off", tapHz);
}

// owner_move {"on": bool}: held for the connection that sent it whatever the switch, so a reload that turns the
// switch on starts sampling for the connected mind at once.
LeeroyCommandResult HandleArm(nlohmann::json const& message)
{
    std::string error;
    auto const command = ParseArm(message, error);
    if (!command)
        return {false, std::move(error)};
    LeeroyModule& module = LeeroyModule::Instance();
    if (!module.Enabled())
        return {false, "disabled"};
    std::uint64_t const serial = LeeroyCommandSerial();
    if (!serial || !module.Bridge().Connected() || module.Bridge().ConnectionSerial() != serial)
        return {false, "not_connected"};
    armedSerial = command->on ? serial : 0;
    LOG_INFO("module.leeroy", "owner_move_armed on={} switch={} hz={}", command->on ? 1 : 0, tapEnabled ? 1 : 0,
        tapHz);
    return {true, {}};
}

void Tick()
{
    LeeroyModule& module = LeeroyModule::Instance();
    ArmState state;
    state.enabled = tapEnabled;
    state.moduleOn = module.Enabled();
    state.owner = module.HumanGuid();
    state.armedSerial = armedSerial;
    state.connected = module.Bridge().Connected();
    state.serial = module.Bridge().ConnectionSerial();
    std::string_view const reason = InactiveReason(state);
    bool const on = reason.empty();
    if (armedSerial && (!state.connected || state.serial != armedSerial))
        armedSerial = 0;   // its mind has gone; the next one arms it again after its hello
    if (on != tapActive.load() || (on && state.owner != tapOwner.load()))
    {
        {
            std::lock_guard<std::mutex> guard(tapLock);
            sampler.Reset();
        }
        tapOwner.store(state.owner);
        if (on != tapActive.load())
        {
            if (on)
                LOG_INFO("module.leeroy", "owner_move_active hz={}", tapHz);
            else
                LOG_INFO("module.leeroy", "owner_move_inactive reason={}", reason);
        }
        tapActive.store(on);
    }
    if (!on)
        return;
    std::optional<Sample> read;
    Player* player = ObjectAccessor::FindConnectedPlayer(ObjectGuid::Create<HighGuid::Player>(state.owner));
    if (player && player->IsInWorld())
        read = Read(player, *player, player->m_movementInfo.GetMovementFlags(), 0, 0, false);
    std::optional<Batch> batch;
    {
        std::lock_guard<std::mutex> guard(tapLock);
        std::uint64_t const now = SteadyMs();
        sampler.Tick(read, now);
        batch = sampler.TakeBatch(now);
    }
    if (batch)
        module.Publish(EncodeBatch(NowUnixMs(), state.owner, tapHz, *batch), true);
}

class OwnerMoveWorldScript final : public WorldScript
{
public:
    OwnerMoveWorldScript() : WorldScript("LeeroyOwnerMoveWorldScript",
        { WORLDHOOK_ON_AFTER_CONFIG_LOAD, WORLDHOOK_ON_STARTUP, WORLDHOOK_ON_UPDATE }) { }

    void OnAfterConfigLoad(bool /*reload*/) override { LoadConfig(); }
    void OnStartup() override { LeeroyRegisterCommand(std::string(kOwnerMoveType), HandleArm); }
    void OnUpdate(uint32 /*diff*/) override { Tick(); }
};

// His map's thread. Every player's movement packet passes here: anyone but him costs two relaxed loads.
class OwnerMoveMovementScript final : public MovementHandlerScript
{
public:
    OwnerMoveMovementScript() : MovementHandlerScript("LeeroyOwnerMoveMovementScript",
        { MOVEMENTHOOK_ON_PLAYER_MOVE }) { }

    void OnPlayerMove(Player* player, MovementInfo movementInfo, uint32 opcode) override
    {
        if (!tapActive.load(std::memory_order_relaxed) || !player
            || player->GetGUID().GetCounter() != tapOwner.load(std::memory_order_relaxed))
            return;
        // The packet's own position and flags, and his client's clock, before the core moves him to them.
        Sample const sample = Read(player, movementInfo.pos, movementInfo.GetMovementFlags(),
            static_cast<std::uint16_t>(opcode), movementInfo.time, true);
        std::lock_guard<std::mutex> guard(tapLock);
        sampler.Packet(sample, SteadyMs());
    }
};
}
}

void AddSC_leeroy_owner_move()
{
    new Leeroy::OwnerMove::OwnerMoveWorldScript();
    new Leeroy::OwnerMove::OwnerMoveMovementScript();
}
