// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyStonecorePolicy.h"

#include <array>

namespace Leeroy::Stonecore
{
namespace
{
constexpr float Pi = 3.14159265f;
}

std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths)
{
    std::string line = "sc_encounter boss=";
    line += boss;
    line += " event=";
    line += event;
    line += " ms=" + std::to_string(ms);
    line += " alive=" + std::to_string(alive);
    line += " deaths=" + std::to_string(deaths);
    return line;
}

EventIndex EventIndexOf(std::uint32_t saved)
{
    return saved <= static_cast<std::uint32_t>(EventIndex::SlabhideIntro) ? static_cast<EventIndex>(saved)
        : EventIndex::None;
}

bool CorborusIntroAllowed(EventIndex index)
{
    return index < EventIndex::CorborusIntro;
}

bool SlabhideIntroAllowed(EventIndex index, bool corborusDone)
{
    return index == EventIndex::CorborusIntro || (index == EventIndex::None && corborusDone);
}

Spot BossSpot(EventIndex index, EventIndex intro)
{
    return index >= intro ? Spot::Respawn : Spot::Spawn;
}

bool SummonBoss(bool done, bool inWorld)
{
    return !done && !inWorld;
}

bool IsEventMember(std::uint32_t entry, std::uint32_t formation)
{
    return entry == MillhouseEntry || formation == MillhouseTrashFormation || formation == MillhouseLastGroupFormation;
}

bool EventMemberStaysDown(EventIndex index)
{
    return index >= EventIndex::CorborusIntro;
}

// The arrivals are tools/cata/scripts/dungeons.json's for the two triggers, 7 yd in front of the other teleporter.
std::optional<Point> TeleporterArrival(std::uint32_t trigger, bool slabhideDone)
{
    if (!slabhideDone)
        return std::nullopt;

    switch (trigger)
    {
        case 30002: // on the entrance's teleporter, to Slabhide's room
            return Point{ 1310.539f, 1230.38f, 247.286f, 4.311f };
        case 30003: // on the teleporter in Slabhide's room, to the entrance
            return Point{ 860.858f, 999.752f, 317.399f, 0.0f };
        default:
            return std::nullopt;
    }
}

std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss)
{
    static std::array<std::vector<std::uint32_t>, 4> const auras = {
        std::vector<std::uint32_t>{ 82415, 80028 },               // Corborus: Dampening Wave, the borers' Rock Bore
        std::vector<std::uint32_t>{},                             // Slabhide: its spells only strike
        std::vector<std::uint32_t>{ 78859 },                      // Ozruk: the Spike Shield's bleed
        std::vector<std::uint32_t>{ 79345, 79351, 79354, 79332 }  // Azil: Curse, Force Grip, its stun, the pull
    };
    static std::vector<std::uint32_t> const none;
    return boss < auras.size() ? auras[boss] : none;
}

std::uint32_t AirborneDamage(bool flying, std::uint32_t health, std::uint32_t damage)
{
    if (flying && damage >= health)
        return health > 0 ? health - 1 : 0;

    return damage;
}

std::array<float, BouncerSpikeCount> BouncerSpikeAngles()
{
    std::array<float, BouncerSpikeCount> angles{};
    for (std::size_t i = 0; i < BouncerSpikeCount; ++i)
        angles[i] = static_cast<float>(i) * 2.0f * Pi / BouncerSpikeCount;
    return angles;
}

GripStep ForceGripTick(bool channeling, bool victimAlive)
{
    return channeling && victimAlive ? GripStep::Squeeze : GripStep::Release;
}

bool ForceGripLost(bool holding, bool gripLive)
{
    return holding && !gripLive;
}

std::optional<std::size_t> NextShard(std::size_t launched, std::size_t risen)
{
    if (launched < risen)
        return launched;

    return std::nullopt;
}
}
