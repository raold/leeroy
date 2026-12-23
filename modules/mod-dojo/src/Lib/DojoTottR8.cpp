// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTottR8.h"

#include "DojoDungeon.h"

#include <algorithm>
#include <cmath>
#include <cstdio>

namespace Dojo::TottR8
{
namespace
{
Parsed Refuse(char const* why)
{
    Parsed parsed;
    parsed.refusal = why;
    return parsed;
}

// A percentage with two decimals, held to 0-100.
std::string Pct(double value)
{
    if (!std::isfinite(value))
        value = 0.0;
    long long const scaled = std::llround(std::clamp(value, 0.0, 100.0) * 100.0);
    char out[16];
    std::snprintf(out, sizeof(out), "%lld.%02lld", scaled / 100, scaled % 100);
    return out;
}

std::string Flag(bool value) { return value ? "1" : "0"; }
}  // namespace

char const* CaseName(Case kind)
{
    switch (kind)
    {
        case Case::Ghursha:
            return "ghursha";
    }
    return "";
}

Parsed ParseStart(std::string_view args)
{
    std::vector<std::string_view> const words = Dungeon::Words(args);
    if (words.empty() || words[0] != CaseName(Case::Ghursha))
        return Refuse("unknown_case");
    if (words.size() < 2 || !Dungeon::ValidToken(words[1]))
        return Refuse("invalid_token");
    if (words.size() != 2)
        return Refuse("invalid_arguments");
    Parsed parsed;
    parsed.start = Start{ Case::Ghursha, std::string(words[1]) };
    return parsed;
}

std::string RosterLine(Roster const& roster)
{
    return "dojo_tott_r8_roster bot=" + std::to_string(roster.bot) + " name=" + roster.name + " role=" +
           std::string(1, roster.role);
}

std::string PartyLine(PartySample const& sample)
{
    return "dojo_tott_r8_party ms=" + std::to_string(sample.ms) + " enslaved=" + std::to_string(sample.enslaved) +
           " charmed=" + Flag(sample.charmed) + " enslaved_hp=" + Pct(sample.enslavedPct) +
           " ghursha_hp=" + Pct(sample.ghurshaPct);
}

std::string BotLine(BotSample const& sample)
{
    return "dojo_tott_r8 ms=" + std::to_string(sample.ms) + " bot=" + std::to_string(sample.bot) +
           " role=" + std::string(1, sample.role) + " alive=" + Flag(sample.alive) +
           " engine=" + std::string(1, sample.engine) + " ctarget=" + std::to_string(sample.ctarget) +
           " victim=" + std::to_string(sample.victim) + " forced=" + std::to_string(sample.forced) +
           " engaged=" + Flag(sample.engaged) + " hostile=" + Flag(sample.hostile);
}

char RoleOf(bool tank, bool healer)
{
    return healer ? 'h' : tank ? 't' : 'd';
}

char EngineOf(uint8_t state)
{
    switch (state)
    {
        case 0: return 'c';
        case 1: return 'n';
        case 2: return 'd';
        case 3: return 'r';
        default: return '?';
    }
}

bool HoldsWhole(bool alive, bool enslaved)
{
    return alive && !enslaved;
}

void Windows::Sample(uint64_t enslaved, uint64_t ms)
{
    if (open && open->enslaved != enslaved)
    {
        open->toMs = ms;
        closed.push_back(*open);
        open.reset();
    }
    if (enslaved && !open)
        open = Window{ enslaved, ms, ms };
    else if (open)
        open->toMs = ms;
}

char const* EndingName(Ending ending)
{
    switch (ending)
    {
        case Ending::None: return "none";
        case Ending::Killed: return "killed";
        case Ending::Reset: return "reset";
        case Ending::Windows: return "windows";
        case Ending::Deadline: return "deadline";
    }
    return "";
}

Ending EndOf(bool ghurshaDead, bool ghurshaInFight, uint32_t closedWindows, uint64_t sinceReleaseMs)
{
    if (ghurshaDead)
        return Ending::Killed;
    if (!ghurshaInFight)
        return Ending::Reset;
    if (closedWindows >= WindowsWanted)
        return Ending::Windows;
    if (sinceReleaseMs >= WatchMs)
        return Ending::Deadline;
    return Ending::None;
}
}  // namespace Dojo::TottR8
