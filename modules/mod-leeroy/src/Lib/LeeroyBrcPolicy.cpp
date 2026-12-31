// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyBrcPolicy.h"

#include <array>
#include <cmath>

namespace Leeroy::Brc
{
namespace
{
// How far from the middle of the beam a player still stands in it: about a player's own reach.
constexpr float BeamHalfWidth = 1.5f;
}

std::string_view EncounterEvent(State from, State to)
{
    if (from == to || from == State::Loading)
        return {};
    if (to == State::InProgress)
        return "engage";
    if (to == State::Done)
        return "done";
    return from == State::InProgress ? "wipe" : std::string_view{};
}

std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths)
{
    std::string line = "brc_encounter boss=";
    line += boss;
    line += " event=";
    line += event;
    line += " ms=" + std::to_string(ms);
    line += " alive=" + std::to_string(alive);
    line += " deaths=" + std::to_string(deaths);
    return line;
}

std::uint32_t RazArea(std::uint32_t saved)
{
    return saved <= 2 ? saved : 0;
}

bool RazMayMove(std::uint32_t from, std::uint32_t to, bool bossDone)
{
    return bossDone && to == from + 1 && to <= 2;
}

Spot ChainLanding(Spot romogg, Point place, float floor)
{
    float const furthestOff = 3.0f;
    if (std::abs(floor - romogg.z) > furthestOff)
        return romogg;
    return { place.x, place.y, floor };
}

std::optional<std::size_t> BeamTarget(Point source, Point zealot, std::vector<Point> const& players)
{
    float const dx = zealot.x - source.x;
    float const dy = zealot.y - source.y;
    float const length = std::hypot(dx, dy);
    if (length <= 0.0f)
        return std::nullopt;

    std::optional<std::size_t> found;
    float nearest = length;
    for (std::size_t i = 0; i < players.size(); ++i)
    {
        float const px = players[i].x - source.x;
        float const py = players[i].y - source.y;
        float const along = (px * dx + py * dy) / length;
        float const aside = std::abs(px * dy - py * dx) / length;
        if (along <= 0.0f || along >= nearest || aside > BeamHalfWidth)
            continue;
        nearest = along;
        found = i;
    }
    return found;
}

bool ObsidiusLocked(unsigned livingWardens, std::uint32_t razArea)
{
    return livingWardens > 0 && razArea < 2;
}

bool CycloneOfPost(Point cyclone, Point post)
{
    float const reach = 40.0f;
    float const dx = cyclone.x - post.x;
    float const dy = cyclone.y - post.y;
    return dx * dx + dy * dy <= reach * reach;
}

std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss)
{
    static std::array<std::vector<std::uint32_t>, 6> const auras = { {
        { 82192 },               // Rom'ogg: Chains of Woe's root
        { 75697, 75732, 75823 }, // Corla: Evolution, Twilight Evolution, Dark Command
        {},                      // Karsh
        { 76031, 76628 },        // Beauty: Magma Spit, Lava Drool
        { 76188, 76189 },        // Obsidius: Twilight Corruption, Crepuscular Veil
        {}                       // no such boss
    } };
    return auras[boss < auras.size() ? boss : auras.size() - 1];
}
}
