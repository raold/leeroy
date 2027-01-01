// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoFell.h"

#include "DojoDungeon.h"
#include "DojoStonecoreRun.h"

#include <algorithm>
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

std::string Who(char const* tag, uint32_t instance, uint32_t map, uint64_t player)
{
    return std::string(tag) + " instance=" + std::to_string(instance) + " map=" + std::to_string(map) +
           " player=" + std::to_string(player);
}

std::string What(Fall const& fall)
{
    return At("", fall.at) + At("from_", fall.from) + " off_ms=" + std::to_string(fall.offMs) +
           " dead=" + Dungeon::Bit(fall.dead) + " move=" + Stonecore::MoveWord(fall.move) +
           " move_off=" + Stonecore::MoveWord(fall.moveOff);
}
}  // namespace

DetourPoint ToDetour(Spot const& spot)
{
    return { spot.y, spot.z, spot.x };
}

Spot FromDetour(DetourPoint const& point)
{
    return { point[2], point[0], point[1] };
}

bool OnFloor(Spot const& at, std::optional<Spot> const& nearest)
{
    return nearest && std::hypot(nearest->x - at.x, nearest->y - at.y) <= FloorSideYd + 0.001f &&
           std::fabs(nearest->z - at.z) <= FloorHeightYd + 0.001f;
}

bool Watch::Mark::Hit(bool lowNow, bool alive)
{
    bool const second = low;
    low = lowNow;
    if (written || !low || (alive && !second))
        return false;
    written = true;
    return true;
}

void Watch::Count(Sample const& now)
{
    if (!seen_.readings)
    {
        seen_.fromUnixMs = now.unixMs;
        lastMs_ = toldMs_ = now.ms;
    }
    ++seen_.readings;
    seen_.toUnixMs = now.unixMs;
    seen_.gapMs = std::max(seen_.gapMs, now.ms - lastMs_);
    seen_.blindMs = std::max(seen_.blindMs, now.ms - toldMs_);
    lastMs_ = now.ms;
    if (now.onFloor || (floor_ && !now.carried))
        toldMs_ = now.ms;
}

Found Watch::See(Sample const& now)
{
    Count(now);
    if (now.onFloor)
    {
        floor_ = now;
        off_ = false;
        under_ = below_ = Mark();
        return {};
    }
    if (now.carried || !floor_)
    {
        off_ = under_.low = below_.low = false;
        return {};
    }
    if (!off_)
        moveOff_ = now.move;
    off_ = true;
    bool const under = under_.Hit(now.at.z < floor_->at.z - UnderYd, now.alive);
    bool const fell = below_.Hit(now.at.z < floor_->at.z - BelowYd, now.alive);
    Fall fall;
    fall.at = now.at;
    fall.from = floor_->at;
    fall.offMs = now.ms - floor_->ms;
    fall.dead = !now.alive;
    fall.move = floor_->move;
    fall.moveOff = moveOff_;
    Found found;
    if (under)
        found.under = fall;
    if (fell)
        found.fell = fall;
    return found;
}

std::string Format(uint32_t instance, uint32_t map, uint64_t player, Fall const& fall)
{
    return Who("dojo_fell", instance, map, player) + What(fall);
}

std::string FormatUnder(uint32_t instance, uint32_t map, uint64_t player, Fall const& fall, std::optional<float> ground)
{
    return Who("dojo_under", instance, map, player) + What(fall) + " ground_z=" + (ground ? Coord(*ground) : "na");
}

std::string FormatWatch(uint32_t instance, uint32_t map, uint64_t player, Coverage const& seen)
{
    return Who("dojo_fell_watch", instance, map, player) + " from_ms=" + std::to_string(seen.fromUnixMs) +
           " to_ms=" + std::to_string(seen.toUnixMs) + " readings=" + std::to_string(seen.readings) +
           " gap_ms=" + std::to_string(seen.gapMs) + " blind_ms=" + std::to_string(seen.blindMs);
}

std::optional<Lower> LowerWatch::See(Sample const& now)
{
    if (!left_)
        left_ = now.move;
    if (!now.onFloor || !now.alive || !now.leader ||
        std::hypot(now.leader->x - now.at.x, now.leader->y - now.at.y) > LeaderYd + 0.001f)
    {
        row_ = false;
        return {};
    }
    bool const second = row_;
    row_ = now.leader->z - now.at.z > LowerYd;
    std::optional<Lower> ask;
    if (!row_)
        stay_.reset();
    else if (!stay_ || now.at.z < stay_->top - LowerYd)
        stay_ = Stay{ last_.value_or(now), *left_, now.at.z };
    else
    {
        stay_->top = std::max(stay_->top, now.at.z);
        if (second && !stay_->asked)
        {
            stay_->asked = true;
            Lower lower;
            lower.fall.at = now.at;
            lower.fall.from = stay_->from.at;
            lower.fall.offMs = now.ms - stay_->from.ms;
            lower.fall.move = stay_->from.move;
            lower.fall.moveOff = stay_->moveOff;
            lower.leader = *now.leader;
            ask = lower;
        }
    }
    last_ = now;
    left_.reset();
    return ask;
}

std::string FormatLower(uint32_t instance, uint32_t map, uint64_t player, Lower const& lower, uint32_t path)
{
    return Who("dojo_lower", instance, map, player) + What(lower.fall) + At("leader_", lower.leader) +
           " path=" + std::to_string(path);
}

std::string FormatKill(uint32_t instance, uint32_t map, uint64_t player, char const* state, Spot const& at)
{
    return Who("dojo_killat", instance, map, player) + " state=" + state + At("", at);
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
    if (!check.named)
        return "another_instance";
    if (!check.party)
        return "no_party";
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
