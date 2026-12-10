// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#pragma once

// Pure rules of the Living Poison hall gate (DojoPoison.cpp): which creatures the setup may kill, and whether a slime
// walking to its end point reaches a spot while a cast is under way. No game types, so the dojo tests pin them.

#include <algorithm>
#include <cmath>
#include <cstdint>

namespace Dojo::Poison
{
// The corridor of the Construct Quarter between the hall's north wall and the south end the party starts from: the
// trash a live clear has fought through when it reaches the lanes. Patchwerk's room (south of y -3258), Grobbulus
// (3227,-3378) and Gluth (3293,-3142) lie outside it, and no boss is ever inside the rule.
inline constexpr float CorridorMinX = 3085.f, CorridorMaxX = 3225.f;
inline constexpr float CorridorMinY = -3330.f, CorridorMaxY = -3080.f;
inline constexpr std::uint32_t Patchwerk = 16028, Grobbulus = 15931, Gluth = 15932, LivingPoison = 16027;

inline bool InCorridor(float x, float y)
{
    return x >= CorridorMinX && x <= CorridorMaxX && y >= CorridorMinY && y <= CorridorMaxY;
}

// `dungeonBoss` is the core's own flag; the entries are named as well so that a creature template that lacks it
// can never be killed as trash.
inline bool KillableAsTrash(std::uint32_t entry, bool dungeonBoss, float x, float y)
{
    if (dungeonBoss || entry == Patchwerk || entry == Grobbulus || entry == Gluth || entry == LivingPoison)
        return false;
    return InCorridor(x, y);
}

struct SlimeThreat
{
    bool reaches = false;
    float yards = 1000.f;           // the closest the slime's remaining walk comes to the spot
    std::uint32_t arrivalMs = 0;    // when it is there, at its walking speed
};

// A slime at (sx,sy) walking straight to (dx,dy) at `speed` yards a second, against a spot (px,py) a cast of
// `castMs` is aimed at or standing on. It threatens the spot when its remaining walk passes within `blast` yards of
// it before the cast ends (plus `graceMs`). A slime that is not walking threatens only a spot within `blast`.
// The crossing case's completion window: every living member must reach the lanes' end no later than this after the
// leader does (a 20 s food-cheat drink, the walk and a margin). `crossedAtMs` < 0: it never did. poison.py mirrors it.
inline constexpr std::uint32_t CrossWindowMs = 45000;
inline bool FinishedInWindow(std::int32_t crossedAtMs, std::uint32_t leaderMs, std::uint32_t windowMs = CrossWindowMs)
{
    return crossedAtMs >= 0 && std::uint64_t(std::uint32_t(crossedAtMs)) <= std::uint64_t(leaderMs) + windowMs;
}

inline SlimeThreat Threat(float px, float py, float sx, float sy, float dx, float dy, float speed,
    std::uint32_t castMs, float blast, std::uint32_t graceMs)
{
    SlimeThreat out;
    float const vx = dx - sx, vy = dy - sy;
    float const length = std::hypot(vx, vy);
    float along = 0.f;
    if (length > 0.01f)
    {
        along = ((px - sx) * vx + (py - sy) * vy) / length;  // yards along the walk of the closest point
        along = std::clamp(along, 0.f, length);
    }
    float const cx = length > 0.01f ? sx + vx / length * along : sx;
    float const cy = length > 0.01f ? sy + vy / length * along : sy;
    out.yards = std::hypot(px - cx, py - cy);
    out.arrivalMs = speed > 0.f ? std::uint32_t(along / speed * 1000.f) : 0u;
    out.reaches = out.yards <= blast && out.arrivalMs <= castMs + graceMs;
    return out;
}
}
