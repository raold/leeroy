// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoBeside.h"

#include <cmath>
#include <cstdlib>

namespace Dojo::Beside
{
namespace
{
constexpr std::array<Plan, 6> Plans{ {
    { Case::Told, "told", { "Dojoguard", "Dojohealb", "Dojodpsa", "Dojodpsd" }, 720000 },
    { Case::Beside, "beside", { "Dojoguard", "Dojohealb", "Dojodpsa", "Dojodpsd" }, 390000 },
    { Case::Off, "off", { "Dojoguard", "Dojohealb", "Dojodpsa", "Dojodpsd" }, 310000 },
    { Case::Boss, "boss", { "Dojoguard", "Dojohealb", "Dojodpsa", "Dojodpsd" }, 390000 },
    { Case::Ankh, "ankh", { "Dojoguard", "Dojohealc", "Dojodpsa", "Dojodpsd" }, 200000 },
    { Case::Wipe, "wipe", { "Dojoguard", "Dojohealb", "Dojodpsa", "Dojodpsd" }, 310000 },
} };

// Two decimals; std::to_string has six.
std::string Yards(float value)
{
    long const hundredths = std::lround(value * 100.0f);
    std::string const part = std::to_string(std::labs(hundredths) % 100);
    return (hundredths < 0 ? "-" : "") + std::to_string(std::labs(hundredths) / 100) + "." +
           (part.size() < 2 ? "0" : "") + part;
}

std::string Line(char const* what, Member const& member, uint32_t ms)
{
    return std::string("dojo_beside ") + what + " guid=" + std::to_string(member.guid) + " ms=" + std::to_string(ms);
}
std::string At(Member const& member) { return " map=" + std::to_string(member.map); }
}  // namespace

Plan const* PlanOf(std::string_view word)
{
    for (Plan const& plan : Plans)
        if (word == plan.word)
            return &plan;
    return nullptr;
}

std::optional<Start> ParseStart(std::string const& args)
{
    std::size_t const space = args.find(' ');
    if (space == std::string::npos)
        return std::nullopt;
    Start start{ PlanOf(std::string_view(args).substr(0, space)), args.substr(space + 1) };
    if (!start.plan || start.token.empty() || start.token.size() > 64 ||
        start.token.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-") != std::string::npos)
        return std::nullopt;
    return start;
}

std::vector<std::string> Watch::Read(uint32_t ms, bool met, std::vector<Member> const& members)
{
    std::vector<std::string> lines;
    if (met != metMs.has_value())
    {
        lines.push_back(std::string("dojo_beside ") + (met ? "met" : "broken") + " ms=" + std::to_string(ms));
        metMs = met ? std::optional<uint32_t>(ms) : std::nullopt;
    }
    for (Member const& now : members)
    {
        auto const [entry, fresh] = seen.try_emplace(now.guid, now);
        Member const before = entry->second;
        entry->second = now;
        if (!fresh && !now.landed)
            entry->second.map = before.map;  // on its way: it is there once it lands
        bool& rises = rising[now.guid];
        if (!fresh && !before.alive && now.alive)
        {
            lines.push_back(Line("up", now, ms) + At(now) + " ghost=" + (before.ghost ? "1" : "0"));
            rises = true;
        }
        else if (!fresh && before.alive && !now.alive)
        {
            lines.push_back(Line("down", now, ms) + At(now));
            rises = false;
        }
        else if (!fresh && !before.ghost && now.ghost && !now.alive)
            lines.push_back(Line("released", now, ms) + At(now));
        else if (!fresh && now.alive && !rises && now.landed && before.map != now.map)
            lines.push_back(Line("moved", now, ms) + At(now));
        if (rises && now.landed)
        {
            lines.push_back(Line("stands", now, ms) + At(now) + " dist=" + Yards(now.distance) + " above=" +
                            Yards(now.above) + " hp=" + std::to_string(now.healthPct) + " mp=" +
                            std::to_string(now.manaPct));
            rises = false;
        }
    }
    return lines;
}

std::vector<std::string> Watch::Last(uint32_t ms) const
{
    std::vector<std::string> lines;
    for (auto const& [guid, member] : seen)
        lines.push_back(Line("last", member, ms) + " alive=" + (member.alive ? "1" : "0") + At(member));
    return lines;
}

bool Watch::Done(uint32_t ms) const
{
    return metMs && ms >= *metMs + plan.watchMs;
}
}  // namespace Dojo::Beside
