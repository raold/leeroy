// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTottNazjar.h"

#include "DojoDungeon.h"

#include <algorithm>
#include <cmath>
#include <utility>

namespace Dojo::TottR8
{
namespace
{
// A percentage with two decimals, held to 0-100.
std::string Pct(double value)
{
    if (!std::isfinite(value))
        value = 0.0;
    return Dungeon::Rate(std::clamp(value, 0.0, 100.0));
}

// Yards with two decimals.
std::string Yards(double value)
{
    if (!std::isfinite(value) || value < 0.0)
        value = 0.0;
    return Dungeon::Rate(value);
}

std::string Flag(bool value) { return value ? "1" : "0"; }

std::string Event(uint64_t ms, char const* name)
{
    return "dojo_tott_nz_event ms=" + std::to_string(ms) + " event=" + name;
}

bool Has(std::vector<uint64_t> const& list, uint64_t id)
{
    return std::find(list.begin(), list.end(), id) != list.end();
}
}  // namespace

std::string CaseLine(Case kind, bool held)
{
    return std::string("dojo_tott_diag_case case=") + CaseName(kind) + " held=" + Flag(held);
}

std::string BossLine(BossSample const& sample)
{
    return "dojo_tott_nz_boss ms=" + std::to_string(sample.ms) + " hp=" + Pct(sample.hp) +
           " shield=" + Flag(sample.shield) + " casting=" + std::to_string(sample.casting);
}

std::string MemberLine(MemberSample const& sample)
{
    return "dojo_tott_nz_party ms=" + std::to_string(sample.ms) + " bot=" + std::to_string(sample.bot) +
           " role=" + std::string(1, sample.role) + " hp=" + Pct(sample.hp) + " power=" + Pct(sample.power) +
           " alive=" + Flag(sample.alive);
}

std::string AddLine(AddSample const& sample)
{
    return "dojo_tott_nz_add ms=" + std::to_string(sample.ms) + " add=" + std::to_string(sample.add) +
           " entry=" + std::to_string(sample.entry) + " hp=" + Pct(sample.hp) +
           " victim=" + std::to_string(sample.victim) + " on=" + std::to_string(sample.on);
}

std::string PullLine(uint64_t ms, bool early, double yards)
{
    return Event(ms, "pull") + " early=" + Flag(early) + " yd=" + Yards(yards);
}

std::string ShieldUpLine(uint64_t ms, uint32_t shield)
{
    return Event(ms, "shield_up") + " shield=" + std::to_string(shield);
}

std::string ShieldDownLine(uint64_t ms, uint32_t shield, uint32_t addsAlive, uint64_t heldMs, std::string const& mode)
{
    return Event(ms, "shield_down") + " shield=" + std::to_string(shield) + " adds_alive=" + std::to_string(addsAlive) +
           " held_ms=" + std::to_string(heldMs) + " mode=" + mode;
}

std::string AddDiedLine(uint64_t ms, uint64_t add, uint32_t entry, uint32_t shield, uint64_t sinceShieldMs)
{
    return Event(ms, "add_died") + " add=" + std::to_string(add) + " entry=" + std::to_string(entry) +
           " shield=" + std::to_string(shield) + " since_shield_ms=" + std::to_string(sinceShieldMs);
}

std::string ShockLine(Shock shock, uint64_t ms, uint64_t unit)
{
    switch (shock)
    {
        case Shock::Cast: return Event(ms, "shock_cast") + " victim=" + std::to_string(unit);
        case Shock::Kicked: return Event(ms, "shock_kicked") + " by=" + std::to_string(unit);
        case Shock::Done: return Event(ms, "shock_done") + " victim=" + std::to_string(unit);
    }
    return {};
}

std::string DeathLine(uint64_t ms, uint64_t bot, double nazjarHp)
{
    return Event(ms, "death") + " bot=" + std::to_string(bot) + " nazjar_hp=" + Pct(nazjarHp);
}

std::string EndLine(uint64_t ms, Ending ending)
{
    return Event(ms, "end") + " ending=" + EndingName(ending);
}

std::optional<uint32_t> ShieldClock::Applied(uint64_t ms)
{
    if (up)
        return std::nullopt;
    up = true;
    upMs = ms;
    return ++raised;
}

std::optional<ShieldClock::Drop> ShieldClock::Removed(uint64_t ms)
{
    if (!up)
        return std::nullopt;
    up = false;
    ++done;
    return Drop{ raised, ms >= upMs ? ms - upMs : 0 };
}

std::vector<AddWatch::Died> AddWatch::Tick(std::vector<Seen> const& seen)
{
    std::vector<Died> died;
    std::vector<uint64_t> now;
    for (Seen const& s : seen)
    {
        if (s.alive)
        {
            if (!Has(dead, s.add))
                now.push_back(s.add);
        }
        else if (!Has(dead, s.add))
        {
            dead.push_back(s.add);
            died.push_back(Died{ s.add, s.entry });
        }
    }
    living = std::move(now);
    return died;
}

bool Deaths::Tick(uint64_t bot, bool alive)
{
    auto const it = std::find(down.begin(), down.end(), bot);
    if (alive)
    {
        if (it != down.end())
            down.erase(it);
        return false;
    }
    if (it != down.end())
        return false;
    down.push_back(bot);
    return true;
}

std::optional<KickPairing::Kick> KickPairing::Cancelled(uint64_t ms)
{
    if (landed && landed->ms == ms)
    {
        Kick const kick{ ms, landed->by };
        landed.reset();
        return kick;
    }
    cut = ms;
    return std::nullopt;
}

std::optional<KickPairing::Kick> KickPairing::Interrupter(uint64_t by, uint64_t ms)
{
    if (cut && *cut == ms)
    {
        cut.reset();
        return Kick{ ms, by };
    }
    landed = Kick{ ms, by };
    return std::nullopt;
}

std::optional<KickPairing::Kick> KickPairing::Flush(uint64_t nowMs)
{
    if (landed && landed->ms < nowMs)  // an interrupt that cut nothing in its tick
        landed.reset();
    if (cut && *cut < nowMs)
    {
        Kick const kick{ *cut, 0 };
        cut.reset();
        return kick;
    }
    return std::nullopt;
}

bool CutByKick(uint32_t lockedSchools, uint32_t castSchools)
{
    return (lockedSchools & castSchools) != 0;
}

bool Listens(bool active, bool nazjar, bool watching)
{
    return active && nazjar && watching;
}

bool NazjarHolds(bool held, uint32_t shieldsDone)
{
    return held && shieldsDone < 2;
}

Ending NazjarEndOf(bool nazjarDead, bool nazjarInFight, bool wiped, uint64_t sincePullMs)
{
    if (nazjarDead)
        return Ending::Killed;
    if (wiped)
        return Ending::Wipe;
    if (!nazjarInFight)
        return Ending::Reset;
    if (sincePullMs >= NazjarWatchMs)
        return Ending::Deadline;
    return Ending::None;
}
}  // namespace Dojo::TottR8
