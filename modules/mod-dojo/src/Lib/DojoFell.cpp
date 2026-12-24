// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoFell.h"

#include "DojoDungeon.h"
#include "DojoStonecoreRun.h"

#include <cmath>

namespace Dojo::Fell
{
namespace
{
std::string Coord(float value)
{
    return (value < 0.0f ? "-" : "") + Dungeon::Rate(std::fabs(static_cast<double>(value)));
}

std::string At(char const* prefix, Spot const& spot)
{
    std::string const p(prefix);
    return " " + p + "x=" + Coord(spot.x) + " " + p + "y=" + Coord(spot.y) + " " + p + "z=" + Coord(spot.z);
}
}  // namespace

bool OnFloor(Spot const& at, std::optional<Spot> const& nearest)
{
    return nearest && std::hypot(nearest->x - at.x, nearest->y - at.y) <= FloorSideYd + 0.001f &&
           std::fabs(nearest->z - at.z) <= FloorHeightYd + 0.001f;
}

std::optional<Fall> Watch::See(Sample const& now)
{
    if (now.onFloor)
    {
        floor_ = now;
        off_ = below_ = written_ = false;
        return std::nullopt;
    }
    if (now.carried || !floor_)
    {
        off_ = below_ = false;
        return std::nullopt;
    }
    if (!off_)
        moveOff_ = now.move;
    bool const second = below_;
    off_ = true;
    below_ = now.at.z < floor_->at.z - BelowYd;
    if (written_ || !below_ || (now.alive && !second))
        return std::nullopt;
    written_ = true;
    Fall fall;
    fall.at = now.at;
    fall.from = floor_->at;
    fall.offMs = now.ms - floor_->ms;
    fall.dead = !now.alive;
    fall.move = floor_->move;
    fall.moveOff = moveOff_;
    return fall;
}

std::string Format(uint32_t instance, uint32_t map, uint64_t player, Fall const& fall)
{
    return "dojo_fell instance=" + std::to_string(instance) + " map=" + std::to_string(map) +
           " player=" + std::to_string(player) + At("", fall.at) + At("from_", fall.from) +
           " off_ms=" + std::to_string(fall.offMs) + " dead=" + Dungeon::Bit(fall.dead) +
           " move=" + Stonecore::MoveWord(fall.move) + " move_off=" + Stonecore::MoveWord(fall.moveOff);
}

std::string Refusal(KillCheck const& check)
{
    if (check.busy)
        return "busy";
    if (!check.spotValid)
        return "bad_spot";
    if (!check.online)
        return "no_player";
    if (!check.bot)
        return "not_a_bot";
    if (!check.dungeon)
        return "not_in_a_dungeon";
    return check.alive ? "" : "dead";
}

KillStep NextStep(bool here, bool teleporting, float yards, uint32_t sinceMs)
{
    if (!here)
        return KillStep::Gone;
    if (!teleporting && yards <= PutDownYd)
        return KillStep::Strike;
    return sinceMs >= PutDownMs ? KillStep::Late : KillStep::Wait;
}
}  // namespace Dojo::Fell
