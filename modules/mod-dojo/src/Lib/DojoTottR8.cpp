// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTottR8.h"

#include "DojoDungeon.h"

#include <algorithm>
#include <cmath>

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
    return Dungeon::Rate(std::clamp(value, 0.0, 100.0));
}

std::string Flag(bool value) { return value ? "1" : "0"; }
}  // namespace

char const* CaseName(Case kind)
{
    switch (kind)
    {
        case Case::Ghursha:
            return "ghursha";
        case Case::Nazjar:
            return "nazjar";
    }
    return "";
}

Parsed ParseStart(std::string_view args)
{
    std::vector<std::string_view> const words = Dungeon::Words(args);
    std::optional<Case> kind;
    for (Case c : { Case::Ghursha, Case::Nazjar })
        if (!words.empty() && words[0] == CaseName(c))
            kind = c;
    if (!kind)
        return Refuse("unknown_case");
    if (words.size() < 2 || !Dungeon::ValidToken(words[1]))
        return Refuse("invalid_token");
    bool const held = *kind == Case::Nazjar && words.size() == 3 && words[2] == "held";
    if (words.size() != (held ? 3u : 2u))
        return Refuse("invalid_arguments");
    Parsed parsed;
    parsed.start = Start{ *kind, std::string(words[1]), held };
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
           " engaged=" + Flag(sample.engaged) + " hostile=" + Flag(sample.hostile) + " range=" + Flag(sample.range) +
           " los=" + Flag(sample.los) + " sel=" + Flag(sample.sel);
}

std::string ReleaseLine(Release const& release)
{
    return "dojo_tott_r8_release ms=" + std::to_string(release.ms) + " enslaved=" + std::to_string(release.enslaved) +
           " held_ms=" + std::to_string(release.heldMs) + " hp=" + Pct(release.hp) +
           " max=" + std::to_string(release.maxHealth) + " alive=" + Flag(release.alive) +
           " by=" + std::to_string(release.by) + " by_role=" + std::string(1, release.byRole) +
           " cut=" + Flag(release.cut);
}

std::string DamageLine(DamageSource const& hit)
{
    return "dojo_tott_r8_damage ms=" + std::to_string(hit.ms) + " enslaved=" + std::to_string(hit.enslaved) +
           " by=" + std::to_string(hit.by) + " role=" + std::string(1, hit.role) +
           " amount=" + std::to_string(hit.amount) + " hits=" + std::to_string(hit.hits);
}

std::string AfterLine(Aftermath const& after)
{
    return "dojo_tott_r8_after ms=" + std::to_string(after.ms) + " enslaved=" + std::to_string(after.enslaved) +
           " after_ms=" + std::to_string(after.afterMs) + " alive=" + Flag(after.alive) +
           " low_hp=" + Pct(after.lowPct) + " lost=" + std::to_string(after.lost) +
           " party=" + std::to_string(after.party);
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

bool HoldsWhole(bool alive, bool enslaved, bool freed)
{
    return alive && !enslaved && !freed;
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

std::optional<EnslaveClock::Ended> EnslaveClock::Tick(uint64_t enslaved, uint64_t ms)
{
    std::optional<Ended> ended;
    if (held && held->enslaved != enslaved)
    {
        held->toMs = ms;
        ended = held;
        held.reset();
    }
    if (enslaved && !held)
        held = Ended{ enslaved, ms, ms };
    return ended;
}

std::optional<EnslaveClock::Ended> EnslaveClock::Cut(uint64_t ms)
{
    std::optional<Ended> ended;
    if (held)
    {
        held->toMs = ms;
        ended = held;
        held.reset();
    }
    return ended;
}

void Tally::Hit(uint64_t by, char role, uint64_t damage, uint64_t healthBefore, uint64_t maxHealth)
{
    if (!damage)  // a full absorb or a no-damage call: no hit
        return;
    auto it = std::find_if(sources.begin(), sources.end(), [by](Source const& s) { return s.by == by; });
    if (it == sources.end())
        it = sources.insert(sources.end(), Source{ by, role, 0, 0 });
    it->amount += damage;
    ++it->hits;
    uint64_t const after = damage >= healthBefore ? 0 : healthBefore - damage;
    if (maxHealth && healthBefore * 2 > maxHealth && after * 2 <= maxHealth)
    {
        crossedBy = by;
        crossedRole = role;
    }
}

void Tally::Reset()
{
    sources.clear();
    crossedBy = 0;
    crossedRole = '-';
}

std::optional<Aftermath> AfterWatch::Held(uint64_t member, uint64_t ms)
{
    auto const it = watches.find(member);
    if (it != watches.end() && !it->second.freedMs)
        return std::nullopt;  // armed already
    std::optional<Aftermath> ended;
    if (it != watches.end())
        ended = Read(it->first, it->second, ms);
    watches[member] = Watch{};
    return ended;
}

void AfterWatch::Hit(uint64_t member, bool fromParty, uint64_t damage, uint64_t healthBefore, uint64_t maxHealth)
{
    auto const it = watches.find(member);
    if (it == watches.end())
        return;
    Watch& watch = it->second;
    uint64_t const taken = std::min(damage, healthBefore);
    watch.lost += taken;
    watch.party += fromParty ? taken : 0;
    if (taken && maxHealth)
        watch.lowPct = std::min(watch.lowPct, 100.0 * double(healthBefore - taken) / double(maxHealth));
}

void AfterWatch::Freed(uint64_t member, uint64_t ms) { watches[member].freedMs = ms; }

std::optional<Aftermath> AfterWatch::See(uint64_t member, uint64_t ms, bool alive, double pct)
{
    auto const it = watches.find(member);
    if (it == watches.end() || !it->second.freedMs)
        return std::nullopt;
    Watch& watch = it->second;
    watch.alive = alive;
    watch.lowPct = std::min(watch.lowPct, alive ? pct : 0.0);
    if (alive && ms < *watch.freedMs + AfterMs)
        return std::nullopt;
    Aftermath const read = Read(member, watch, ms);
    watches.erase(it);
    return read;
}

std::vector<Aftermath> AfterWatch::Cut(uint64_t ms)
{
    std::vector<Aftermath> cut;
    for (auto const& [member, watch] : watches)
        if (watch.freedMs)
            cut.push_back(Read(member, watch, ms));
    watches.clear();
    return cut;
}

bool AfterWatch::Watches(uint64_t member) const
{
    auto const it = watches.find(member);
    return it != watches.end() && it->second.freedMs;
}

bool AfterWatch::Open() const
{
    return std::any_of(watches.begin(), watches.end(),
                       [](auto const& watch) { return watch.second.freedMs.has_value(); });
}

Aftermath AfterWatch::Read(uint64_t member, Watch const& watch, uint64_t ms)
{
    uint64_t const freed = watch.freedMs.value_or(ms);
    return { ms, member, ms > freed ? ms - freed : 0, watch.alive, watch.lowPct, watch.lost, watch.party };
}

bool Counts(bool watching, bool sameInstance, bool partyMember, bool enslaved)
{
    return watching && sameInstance && partyMember && enslaved;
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
        case Ending::Wipe: return "wipe";
    }
    return "";
}

Ending EndOf(bool ghurshaDead, bool ghurshaInFight, uint32_t closedWindows, uint64_t sinceReleaseMs,
             bool afterOpen)
{
    if (ghurshaDead)
        return Ending::Killed;
    if (!ghurshaInFight)
        return Ending::Reset;
    if (afterOpen && sinceReleaseMs < WatchMs + AfterMs)
        return Ending::None;
    if (closedWindows >= WindowsWanted)
        return Ending::Windows;
    return sinceReleaseMs >= WatchMs ? Ending::Deadline : Ending::None;
}
}  // namespace Dojo::TottR8
