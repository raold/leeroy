// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoPatrol.h"
#include "DojoDungeon.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>

namespace Dojo::Patrol
{
namespace
{
constexpr double StepYd = 0.05;
constexpr double PackYd = 150.0;
constexpr std::array<uint32_t, 5> Packs{ 39708, 39978, 39980, 39982, 39985 };

// The three recorded bodies of B's failed gate and its controls, a place no cast from outside his disc reaches, and a
// node of his round.
constexpr std::array<Setup, 5> Setups{ {
    { "H", { 218.372f, 911.096f, 191.022f }, true, 2.0, 5.0, 240000, false },
    { "R1", { 212.1f, 921.2f, 191.0f }, false, 20.0, 1000.0, 240000, false },
    { "R2", { 206.0f, 951.0f, 190.9f }, false, 20.0, 1000.0, 240000, false },
    { "R3", { 191.06f, 918.82f, 191.41f }, false, 20.0, 1000.0, 240000, false },
    { "R4", { 234.2f, 904.2f, 191.4f }, false, 20.0, 1000.0, 610000, true },
} };

double Yards(Spot const& a, Spot const& b)
{
    double const x = double(a.x) - b.x;
    double const y = double(a.y) - b.y;
    double const z = double(a.z) - b.z;
    return std::sqrt(x * x + y * y + z * z);
}

Spot Between(Spot const& a, Spot const& b, double share)
{
    float const f = float(share);
    return { a.x + (b.x - a.x) * f, a.y + (b.y - a.y) * f, a.z + (b.z - a.z) * f };
}

// Where on the way from a to b the spot is nearest, 0 to 1.
double NearestShare(Spot const& a, Spot const& b, Spot const& spot)
{
    double const x = double(b.x) - a.x;
    double const y = double(b.y) - a.y;
    double const z = double(b.z) - a.z;
    double const length = x * x + y * y + z * z;
    if (length <= 0.0)
        return 0.0;
    double const along = (double(spot.x) - a.x) * x + (double(spot.y) - a.y) * y + (double(spot.z) - a.z) * z;
    return std::clamp(along / length, 0.0, 1.0);
}

std::string Number(double value) { return (value < 0.0 ? "-" : "") + Dungeon::Rate(std::fabs(value)); }

std::string Place(Spot const& at)
{
    return " x=" + Number(at.x) + " y=" + Number(at.y) + " z=" + Number(at.z);
}

std::string Head(char const* tag, uint32_t instance, char const* name, uint64_t ms)
{
    return std::string(tag) + " instance=" + std::to_string(instance) + " case=" + name + " ms=" + std::to_string(ms);
}
}  // namespace

std::optional<double> SecondsAway(std::vector<Node> const& round, Spot const& at, std::size_t last, double ydPerS,
                                  Spot const& spot, double yd)
{
    if (last >= round.size() || ydPerS <= 0.0)
        return std::nullopt;
    if (Yards(at, spot) < yd)
        return 0.0;
    double seconds = 0.0;
    Spot from = at;
    for (std::size_t n = 1; n <= round.size() + 1; ++n)
    {
        Node const& next = round[(last + n) % round.size()];
        double const length = Yards(from, next.at);
        int const steps = std::max(1, int(std::ceil(length / StepYd)));
        for (int i = 1; i <= steps; ++i)
        {
            double const share = double(i) / steps;
            if (Yards(Between(from, next.at, share), spot) < yd)
                return seconds + length * share / ydPerS;
        }
        seconds += length / ydPerS + next.delayMs / 1000.0;
        from = next.at;
    }
    return std::nullopt;
}

std::optional<double> PathYd(std::vector<Node> const& round, Spot const& spot)
{
    std::optional<double> nearest;
    for (std::size_t i = 0; i < round.size(); ++i)
    {
        Spot const& a = round[i].at;
        Spot const& b = round[(i + 1) % round.size()].at;
        double const yards = Yards(Between(a, b, NearestShare(a, b, spot)), spot);
        if (!nearest || yards < *nearest)
            nearest = yards;
    }
    return nearest;
}

bool IsPack(std::vector<Node> const& round, uint32_t entry, Spot const& spawn)
{
    std::optional<double> const yards = PathYd(round, spawn);
    return yards && *yards < PackYd && std::find(Packs.begin(), Packs.end(), entry) != Packs.end();
}

Setup const* Find(std::string_view name)
{
    for (Setup const& setup : Setups)
        if (name == setup.name)
            return &setup;
    return nullptr;
}

bool InPlace(Setup const& setup, std::optional<double> away)
{
    return away && *away >= setup.fromS && *away <= setup.toS;
}

Order Drive::Enter(char const* next, uint64_t ms, Order order)
{
    state = next;
    since = ms;
    return order;
}

Order Drive::End(char const* how, char const* reason)
{
    state = how;
    why = reason;
    return Order::End;
}

Order Drive::See(Now const& now)
{
    if (!since)
        since = now.ms;
    uint64_t const passed = now.ms - *since;
    auto const in = [&](char const* name) { return std::strcmp(state, name) == 0; };
    if (in("done") || in("failed"))
        return Order::None;
    if (in("watching"))
    {
        if (!now.anybody)
            return End("done", "party_gone");
        if (setup->untilPull && now.bossFighting && !pulled)
            pulled = now.ms;
        bool const over = passed >= setup->watchMs || (pulled && now.ms - *pulled >= PullMs);
        return over ? End("done", "") : Order::None;
    }

    // Up to the blow anything that isn't the case ends it.
    if (!now.bossAlive)
        return End("failed", "boss_gone");
    if (now.bossFighting)
        return End("failed", "boss_pulled");
    if (in("waiting"))
    {
        if (passed >= WaitMs)
            return End("failed", "party_not_ready");
        if (!now.party || !now.runOn || now.anyFighting || !now.allAlive)
            return Order::None;
        return now.member ? Enter("gathering", now.ms, Order::Gather) : End("failed", "no_member");
    }
    if (!now.party)
        return End("failed", "party_gone");
    if (now.anyFighting && !now.killed)
        return End("failed", "party_fighting");
    if (in("striking"))
    {
        if (now.killed)
            return Enter("watching", now.ms, Order::None);
        return passed >= StrikeMs ? End("failed", "no_death") : Order::None;
    }
    if (!now.allAlive)
        return End("failed", "member_dead");
    if (in("gathering"))
    {
        if (!now.gathered || !now.roomClear)
        {
            char const* reason = now.roomClear ? "not_gathered" : "room_not_clear";
            return passed < GatherMs ? Order::None : End("failed", reason);
        }
        Enter("ready", now.ms, Order::None);
    }
    else if (passed >= ReadyMs)
        return End("failed", "boss_never_in_place");
    if (now.gathered && InPlace(*setup, now.away))
        return Enter("striking", now.ms, Order::Strike);
    return Order::None;
}

std::string FormatMember(uint32_t instance, char const* name, uint64_t ms, MemberNow const& member)
{
    std::string const mana = member.manaPct < 0.0f ? "na" : Number(member.manaPct);
    std::string const pathYd = member.pathYd ? Number(*member.pathYd) : "na";
    return Head("dojo_patrolrez", instance, name, ms) + " player=" + std::to_string(member.player) +
           " alive=" + Dungeon::Bit(member.alive) + " spirit=" + Dungeon::Bit(member.spirit) +
           " hp=" + Number(member.hpPct) + " mana=" + mana + Place(member.at) + " path_yd=" + pathYd +
           " fighting=" + Dungeon::Bit(member.fighting);
}

std::string FormatBoss(uint32_t instance, char const* name, uint64_t ms, bool alive, Spot const& at, uint32_t node,
                       uint64_t victim, bool victimPlayer)
{
    return Head("dojo_patrolrez_boss", instance, name, ms) + " alive=" + Dungeon::Bit(alive) + Place(at) +
           " node=" + std::to_string(node) + " victim=" + std::to_string(victim) +
           " victim_player=" + Dungeon::Bit(victimPlayer);
}

std::string FormatStep(uint32_t instance, char const* name, uint64_t ms, uint64_t unixMs, char const* state,
                       char const* why)
{
    return Head("dojo_patrolrez_step", instance, name, ms) + " unix_ms=" + std::to_string(unixMs) +
           " state=" + state + " why=" + (*why ? why : "none");
}
}  // namespace Dojo::Patrol
