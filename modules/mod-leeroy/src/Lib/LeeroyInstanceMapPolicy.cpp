// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyInstanceMapPolicy.h"

#include <algorithm>
#include <charconv>
#include <cmath>
#include <initializer_list>

namespace Leeroy::InstanceMap
{
namespace
{
// Far beyond any world coordinate; keeps llround defined.
constexpr double kMaxMagnitude = 1e15;

void AppendUnsigned(std::string& out, std::uint64_t value)
{
    char buffer[24];
    auto const result = std::to_chars(buffer, buffer + sizeof(buffer), value);
    out.append(buffer, result.ptr);
}

std::string Entry(GroupEntry const& m)
{
    std::string entry;
    AppendUnsigned(entry, m.guidLow);
    entry += ',';
    entry += FormatNumber(m.x);
    entry += ',';
    entry += FormatNumber(m.y);
    entry += m.dead ? ",1" : ",0";
    return entry;
}
}

std::uint32_t ClampIntervalMs(std::uint32_t ms)
{
    return std::clamp(ms, kMinIntervalMs, kMaxIntervalMs);
}

bool Due(std::uint32_t& accumulatedMs, std::uint32_t elapsedMs, std::uint32_t intervalMs)
{
    std::uint64_t const interval = std::max<std::uint32_t>(intervalMs, 1);
    std::uint64_t const total = std::uint64_t(accumulatedMs) + elapsedMs;
    if (total < interval)
    {
        accumulatedMs = std::uint32_t(total);
        return false;
    }
    accumulatedMs = std::uint32_t(total % interval);
    return true;
}

std::string FormatNumber(double value)
{
    if (!std::isfinite(value))
        value = 0;
    value = std::clamp(value, -kMaxMagnitude, kMaxMagnitude);
    long long const tenths = std::llround(value * 10.0); // halves away from zero
    std::uint64_t const magnitude = tenths < 0 ? std::uint64_t(-tenths) : std::uint64_t(tenths);
    std::string out;
    if (tenths < 0)
        out += '-';
    AppendUnsigned(out, magnitude / 10);
    out += '.';
    out += char('0' + magnitude % 10);
    return out;
}

std::string AddonText(std::string_view body)
{
    std::string text(kPrefix);
    text += body;
    return text;
}

std::string FormatSelf(std::uint32_t tick, std::uint32_t mapId, float x, float y, float z)
{
    std::string body = "P ";
    AppendUnsigned(body, tick);
    body += ' ';
    AppendUnsigned(body, mapId);
    for (float v : {x, y, z})
    {
        body += ' ';
        body += FormatNumber(v);
    }
    return body;
}

std::vector<std::string> FormatGroup(std::uint32_t tick, std::vector<GroupEntry> const& members)
{
    std::vector<std::string> bodies;
    if (members.empty())
        return bodies;
    std::string header = "G ";
    AppendUnsigned(header, tick);
    header += ' ';
    std::size_t const limit = kMaxTextBytes - kPrefix.size();
    std::string body;
    for (GroupEntry const& member : members)
    {
        std::string const entry = Entry(member);
        if (!body.empty() && body.size() + 1 + entry.size() > limit)
        {
            bodies.push_back(std::move(body));
            body.clear();
        }
        if (body.empty())
            body = header;
        else
            body += ';';
        body += entry;
    }
    bodies.push_back(std::move(body));
    return bodies;
}

std::optional<std::uint32_t> Step(FeedState& state, Where const& where, std::uint32_t elapsedMs,
    std::uint32_t intervalMs)
{
    if (state.session != where.session || state.guid != where.guid)
    {
        state = FeedState{};
        state.session = where.session;
        state.guid = where.guid;
    }
    if (!where.active)
    {
        state.inside = false;
        state.accumulatedMs = 0;
        return std::nullopt;
    }
    bool const fresh = !state.inside || state.map != where.map || state.mapId != where.mapId
        || state.instanceId != where.instanceId;
    if (fresh)
    {
        state.inside = true;
        state.map = where.map;
        state.mapId = where.mapId;
        state.instanceId = where.instanceId;
        state.accumulatedMs = 0;
    }
    else if (!Due(state.accumulatedMs, elapsedMs, intervalMs))
        return std::nullopt;
    return ++state.tick; // wraps
}
}
