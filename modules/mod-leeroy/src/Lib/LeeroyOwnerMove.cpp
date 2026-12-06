// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyOwnerMove.h"
#include "LeeroyProtocol.h"

#include <algorithm>
#include <cmath>
#include <limits>

namespace Leeroy::OwnerMove
{
namespace
{
using json = nlohmann::json;
constexpr double kTwoPi = 6.283185307179586476925;

std::uint64_t Elapsed(std::uint64_t now, std::uint64_t then)
{
    return now >= then ? now - then : 0;
}

// What a world-tick read adds that his packets do not carry.
bool ContextChanged(Sample const& a, Sample const& b)
{
    return a.map != b.map || a.target != b.target || a.targetEntry != b.targetEntry || a.spell != b.spell
        || a.speed != b.speed || (a.f & kContextBits) != (b.f & kContextBits);
}

template <typename Field>
json Column(Batch const& batch, Field field)
{
    auto out = json::array();
    for (auto const& s : batch.samples)
        out.push_back(field(s));
    return out;
}
}

std::uint32_t MovementBits(std::uint32_t coreFlags, std::uint16_t opcode)
{
    std::uint32_t f = 0;
    if (coreFlags & Core::Forward) f |= Forward;
    if (coreFlags & Core::Backward) f |= Backward;
    if (coreFlags & Core::StrafeLeft) f |= StrafeLeft;
    if (coreFlags & Core::StrafeRight) f |= StrafeRight;
    if (coreFlags & Core::Left) f |= TurnLeft;
    if (coreFlags & Core::Right) f |= TurnRight;
    if (coreFlags & (Core::Falling | Core::FallingFar)) f |= Falling;
    if (coreFlags & Core::Swimming) f |= Swimming;
    if (coreFlags & Core::Flying) f |= Flying;
    if (coreFlags & Core::Walking) f |= Walking;
    if (opcode == Core::OpJump) f |= Jump;
    if (opcode == Core::OpSetFacing) f |= Facing;
    return f;
}

std::int32_t Centi(float value)
{
    double const scaled = std::round(double(value) * 100.0);
    if (!std::isfinite(scaled))
        return 0;
    return static_cast<std::int32_t>(std::clamp(scaled, double(std::numeric_limits<std::int32_t>::min()),
        double(std::numeric_limits<std::int32_t>::max())));
}

std::uint16_t Milliradians(float orientation)
{
    double o = double(orientation);
    if (!std::isfinite(o))
        return 0;
    o = std::fmod(o, kTwoPi);
    if (o < 0)
        o += kTwoPi;
    return static_cast<std::uint16_t>(std::clamp(std::round(o * 1000.0), 0.0, 6283.0));
}

std::uint16_t CentiSpeed(float yardsPerSecond)
{
    double const scaled = std::round(double(yardsPerSecond) * 100.0);
    if (!std::isfinite(scaled) || scaled <= 0)
        return 0;
    return static_cast<std::uint16_t>(std::min(scaled, 65535.0));
}

std::uint32_t ClampHz(std::int64_t configured)
{
    if (configured < std::int64_t(kMinHz))
        return kMinHz;
    if (configured > std::int64_t(kMaxHz))
        return kMaxHz;
    return static_cast<std::uint32_t>(configured);
}

void Sampler::Configure(std::uint32_t hz)
{
    _hz = ClampHz(hz);
    _spacing = 1000 / _hz;
    _batch.reserve(kMaxBatch);
}

void Sampler::Keep(Sample const& s, std::uint64_t nowMs)
{
    if (_batch.size() < kMaxBatch)
        _batch.push_back(s);
    else if (_dropped < std::numeric_limits<std::uint32_t>::max())
        ++_dropped;
    _last = s;
    _any = true;
    _lastKept = nowMs;
}

void Sampler::Packet(Sample s, std::uint64_t nowMs)
{
    bool const change = !_any || (s.f & Jump) || (s.f & kStateBits) != (_last.f & kStateBits);
    if (change)
    {
        if (_held)
        {
            _held = false;
            Keep(_hold, nowMs);
        }
        Keep(s, nowMs);
        return;
    }
    if (_held)
        s.f |= _hold.f & Facing;
    if (Elapsed(nowMs, _lastKept) >= _spacing)
    {
        _held = false;
        Keep(s, nowMs);
        return;
    }
    _hold = s;
    _held = true;
}

void Sampler::Tick(std::optional<Sample> const& read, std::uint64_t nowMs)
{
    auto const since = Elapsed(nowMs, _lastKept);
    if (_held)
    {
        if (since >= _spacing)
        {
            _held = false;
            Keep(_hold, nowMs);
        }
        return;
    }
    if (read && (!_any || since >= kStillMs || (since >= _spacing && ContextChanged(*read, _last))))
        Keep(*read, nowMs);
}

std::optional<Batch> Sampler::TakeBatch(std::uint64_t nowMs)
{
    if ((_batch.empty() && !_dropped) || Elapsed(nowMs, _lastBatch) < kBatchMs)
        return std::nullopt;
    Batch out;
    out.seq = ++_seq;
    out.dropped = _dropped;
    out.samples.assign(_batch.begin(), _batch.end());
    _batch.clear();   // keeps its capacity: Keep never allocates on his map's thread
    _dropped = 0;
    _lastBatch = nowMs;
    return out;
}

void Sampler::Reset()
{
    _held = false;
    _any = false;
    _last = {};
    _lastKept = 0;
    _batch.clear();
    _dropped = 0;
}

std::string EncodeBatch(std::int64_t ts, std::uint32_t guid, std::uint32_t hz, Batch const& batch)
{
    return EncodeEvent(ts, {{"type", "owner_move"}, {"guid", guid}, {"seq", batch.seq}, {"hz", hz},
        {"dropped", batch.dropped},
        {"t", Column(batch, [](Sample const& s) { return s.t; })},
        {"ct", Column(batch, [](Sample const& s) { return s.ct; })},
        {"map", Column(batch, [](Sample const& s) { return s.map; })},
        {"x", Column(batch, [](Sample const& s) { return s.x; })},
        {"y", Column(batch, [](Sample const& s) { return s.y; })},
        {"z", Column(batch, [](Sample const& s) { return s.z; })},
        {"o", Column(batch, [](Sample const& s) { return s.o; })},
        {"f", Column(batch, [](Sample const& s) { return s.f; })},
        {"speed", Column(batch, [](Sample const& s) { return s.speed; })},
        {"target", Column(batch, [](Sample const& s) { return s.target; })},
        {"target_entry", Column(batch, [](Sample const& s) { return s.targetEntry; })},
        {"spell", Column(batch, [](Sample const& s) { return s.spell; })}});
}

std::optional<ArmCmd> ParseArm(nlohmann::json const& message, std::string& error)
{
    error.clear();
    if (!message.is_object() || !message.contains("on") || !message.at("on").is_boolean())
    {
        error = std::string(Err::BadField) + "on";
        return std::nullopt;
    }
    return ArmCmd{message.at("on").get<bool>()};
}

std::string_view InactiveReason(ArmState const& state)
{
    if (!state.moduleOn)
        return "disabled";
    if (!state.enabled)
        return "off";
    if (!state.owner)
        return "no_owner";
    if (!state.armedSerial || !state.connected || state.serial != state.armedSerial)
        return "mind";
    return "";
}
}
