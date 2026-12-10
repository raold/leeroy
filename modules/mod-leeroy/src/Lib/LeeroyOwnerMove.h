// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_OWNER_MOVE_H
#define MOD_LEEROY_OWNER_MOVE_H

#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>
#include <nlohmann/json.hpp>

// The owner movement tap: his own movement, finely enough for a later model of how he moves (turn rate, reaction lag,
// strafing and jumping, spacing). Pure policy, no core types. Training/OwnerMoveTap.cpp feeds it his movement packets
// (his map's thread, under its lock) and a world-tick read of him, and publishes one owner_move event a second while
// the mind that armed it (the owner_move command) is connected. Positions and ids only: never any text.
namespace Leeroy::OwnerMove
{
inline constexpr std::string_view kOwnerMoveType = "owner_move";
inline constexpr std::uint32_t kDefaultHz = 10, kMinHz = 2, kMaxHz = 20;
inline constexpr std::uint64_t kStillMs = 1000;   // while nothing changes: one read a second
inline constexpr std::uint64_t kBatchMs = 1000;   // at most one event a second
inline constexpr std::size_t kMaxBatch = 48;      // a second holds at most 21 at 20 Hz plus his key changes

// The 3.3.5 core's MovementFlags (UnitDefines.h) and opcodes (Opcodes.h) read here; OwnerMoveTap.cpp static_asserts
// each against the core's own.
namespace Core
{
inline constexpr std::uint32_t Forward = 0x1, Backward = 0x2, StrafeLeft = 0x4, StrafeRight = 0x8, Left = 0x10,
    Right = 0x20, Walking = 0x100, Falling = 0x1000, FallingFar = 0x2000, Swimming = 0x200000, Flying = 0x2000000;
inline constexpr std::uint16_t OpJump = 0x0BB, OpSetFacing = 0x0DA;
}

// A sample's flag bits (`f` on the wire and in move.db).
enum Bit : std::uint32_t
{
    Forward = 1u << 0,
    Backward = 1u << 1,
    StrafeLeft = 1u << 2,
    StrafeRight = 1u << 3,
    TurnLeft = 1u << 4,      // turning on his keys
    TurnRight = 1u << 5,
    Jump = 1u << 6,          // a jump packet (MSG_MOVE_JUMP) in this sample
    Falling = 1u << 7,       // airborne: a jump's arc or a fall
    Swimming = 1u << 8,
    Flying = 1u << 9,
    Walking = 1u << 10,
    Facing = 1u << 11,       // a mouse turn (MSG_MOVE_SET_FACING) in this sample or one it replaced
    Mounted = 1u << 12,
    Combat = 1u << 13,
    Packet = 1u << 14,       // from his client's movement packet; 0: read on the world tick
    Dead = 1u << 15,
    Taxi = 1u << 16,         // on a flight path: the server moves him
};
// His movement state: a change is kept at its own time, whatever the rate.
inline constexpr std::uint32_t kStateBits = Forward | Backward | StrafeLeft | StrafeRight | TurnLeft | TurnRight
    | Falling | Swimming | Flying | Walking;
// What a world-tick read adds: a change is kept at the rate.
inline constexpr std::uint32_t kContextBits = Mounted | Combat | Dead | Taxi;

struct Sample
{
    std::int64_t t = 0;            // server Unix ms when it was read
    std::uint32_t ct = 0;          // his client's own ms of a movement packet; 0 when read on the world tick
    std::uint32_t map = 0;
    std::int32_t x = 0, y = 0, z = 0;   // centi-yards
    std::uint16_t o = 0;           // milliradians, 0..6283
    std::uint32_t f = 0;
    std::uint16_t speed = 0;       // his run speed, centi-yards a second
    std::uint32_t target = 0;      // his target's guid counter, 0 for none
    std::uint32_t targetEntry = 0; // its creature entry, 0 for a player or none
    std::uint32_t spell = 0;       // the spell he is casting or channelling, 0 for none
};

// The core's movement flags, and a packet's opcode (0 for a world-tick read), as sample bits.
std::uint32_t MovementBits(std::uint32_t coreFlags, std::uint16_t opcode);
std::int32_t Centi(float value);
std::uint16_t Milliradians(float orientation);
std::uint16_t CentiSpeed(float yardsPerSecond);
std::uint32_t ClampHz(std::int64_t configured);

struct Batch
{
    std::uint64_t seq = 0;        // 1, 2, ... for each batch this process sends
    std::uint32_t dropped = 0;    // samples kept since the last batch that did not fit in it
    std::vector<Sample> samples;
};

// One owner at a time; the caller serializes. `nowMs` is a steady clock.
// - Packet: every change of his movement state (and every jump) is kept at once, with any held sample before it;
//   between changes at most Hz samples a second, the newest held until its spacing has passed (a mouse turn it
//   replaced stays marked Facing).
// - Tick: the held packet goes once its spacing has passed. With none held, the read is kept when nothing was kept
//   for kStillMs, or at the rate when his map, target, cast, run speed or context bits changed. A read's position
//   is never a change: the server learns his position only from his packets.
class Sampler
{
public:
    void Configure(std::uint32_t hz);
    std::uint32_t Hz() const { return _hz; }
    void Packet(Sample s, std::uint64_t nowMs);
    void Tick(std::optional<Sample> const& read, std::uint64_t nowMs);
    // The kept samples, at most once every kBatchMs; nothing when nothing was kept.
    std::optional<Batch> TakeBatch(std::uint64_t nowMs);
    // Drops the held sample and the unsent batch. The sequence and the batch clock go on.
    void Reset();

private:
    void Keep(Sample const& s, std::uint64_t nowMs);
    std::uint32_t _hz = kDefaultHz;
    std::uint64_t _spacing = 1000 / kDefaultHz, _lastKept = 0, _lastBatch = 0, _seq = 0;
    std::uint32_t _dropped = 0;
    bool _any = false, _held = false;
    Sample _last{}, _hold{};
    std::vector<Sample> _batch;
};

// The owner_move event: the batch's samples as one array per field.
std::string EncodeBatch(std::int64_t ts, std::uint32_t guid, std::uint32_t hz, Batch const& batch);

// owner_move {"on": bool}: the mind's arm for its own connection.
struct ArmCmd
{
    bool on = false;
};
std::optional<ArmCmd> ParseArm(nlohmann::json const& message, std::string& error);

struct ArmState
{
    bool enabled = false;           // Leeroy.OwnerMove.Enable
    bool moduleOn = false;          // Leeroy.Enable
    std::uint32_t owner = 0;        // Leeroy.HumanGuid
    std::uint64_t armedSerial = 0;  // the connection that armed it, 0 for none
    bool connected = false;
    std::uint64_t serial = 0;       // the bridge's current connection
};
// Empty while it samples; otherwise why not: off, disabled, no_owner or mind.
std::string_view InactiveReason(ArmState const& state);
}
#endif
