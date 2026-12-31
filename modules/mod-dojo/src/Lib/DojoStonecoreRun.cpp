// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoStonecoreRun.h"

#include "DojoTjs.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <utility>

namespace Dojo::Stonecore
{
namespace
{
uint32_t Ms32(uint64_t ms)
{
    return static_cast<uint32_t>(std::min<uint64_t>(ms, std::numeric_limits<uint32_t>::max()));
}
std::size_t Index(Intro which) { return static_cast<std::size_t>(which); }
}  // namespace

std::string IntroWatch::Sent(Intro which, uint32_t progress, uint64_t ms)
{
    return FormatIntro(which, IntroStep::Sent, Ms32(ms), progress);
}

std::optional<std::string> IntroWatch::Progress(uint32_t value, uint64_t ms)
{
    std::optional<uint64_t> const before = previous;
    previous = ms;
    if (value > 2)  // none of the intros' indexes
        return std::nullopt;
    if (!baseline)
    {
        baseline = true;
        last = value;
        return std::nullopt;
    }
    bool const rise = value > last;
    last = value;
    if (!rise)
        return std::nullopt;
    Intro const which = value == 1 ? Intro::Corborus : Intro::Slabhide;
    std::optional<uint64_t>& at = moved[Index(which)];
    if (at)
        return std::nullopt;
    at = before.value_or(ms);  // R4: the sample before (a rise always has one: the baseline's)
    return FormatIntro(which, IntroStep::Moved, Ms32(*at), value);
}

std::optional<std::string> IntroWatch::Attackable(Intro which, uint32_t progress, uint64_t ms)
{
    if (attackable[Index(which)])
        return std::nullopt;
    attackable[Index(which)] = true;
    return FormatIntro(which, IntroStep::Attackable, Ms32(ms), progress);
}

std::optional<uint64_t> IntroWatch::Moved(Intro which) const { return moved[Index(which)]; }

std::optional<bool> IntroWatch::OrderOk() const
{
    std::optional<uint64_t> const corborus = moved[Index(Intro::Corborus)];
    std::optional<uint64_t> const slabhide = moved[Index(Intro::Slabhide)];
    if (!slabhide)
        return std::nullopt;
    return corborus && *corborus < *slabhide;
}

std::vector<std::string> GoneWatch::Moved(uint64_t ms)
{
    std::vector<std::string> lines;
    if (moved)
        return lines;
    moved = ms;
    for (auto const& [entry, guid, at] : waiting)
        lines.push_back(FormatGone(entry, guid, static_cast<int64_t>(at) - static_cast<int64_t>(ms)));
    waiting.clear();
    return lines;
}

std::optional<std::string> GoneWatch::Removed(uint32_t entry, uint32_t guid, uint64_t ms)
{
    bool const member = std::any_of(GoneMembers.begin(), GoneMembers.end(),
                                    [&](Member const& m) { return m.guid == guid && m.entry == entry; });
    if (!member || !seen.insert(guid).second)
        return std::nullopt;
    if (!moved)
    {
        waiting.emplace_back(entry, guid, ms);
        return std::nullopt;
    }
    return FormatGone(entry, guid, static_cast<int64_t>(ms) - static_cast<int64_t>(*moved));
}

void GoneWatch::Sample(std::set<uint32_t> const& present, uint64_t ms, bool closing)
{
    if (!moved || gone10s || (!closing && ms < *moved + GoneSampleMs))
        return;
    gone10s = std::none_of(GoneMembers.begin(), GoneMembers.end(),
                           [&](Member const& m) { return present.count(m.guid) > 0; });
}

std::optional<bool> GoneWatch::Gone10s() const { return gone10s; }

void WallWatch::Engage(uint64_t ms)
{
    ++pull;
    engaged = ms;
}

void WallWatch::Ended(bool kill, uint64_t ms)
{
    if (!kill || !pull)
        return;
    killPull = pull;
    killEngaged = engaged;
    done = ms;
}

std::optional<std::string> WallWatch::Changed(uint32_t entry, uint32_t guid, bool closed, uint64_t ms)
{
    if (entry != WallEntry || std::find(WallGuids.begin(), WallGuids.end(), guid) == WallGuids.end())
        return std::nullopt;
    changes[guid].push_back({ pull, closed, ms });
    return FormatDoor(entry, guid, pull, closed, pull && ms > engaged ? ms - engaged : 0);
}

std::optional<uint64_t> WallWatch::First(uint32_t guid, bool closed, uint64_t from) const
{
    auto const it = changes.find(guid);
    if (it == changes.end())
        return std::nullopt;
    for (Change const& c : it->second)
        if (c.pull == *killPull && c.closed == closed && c.ms >= from)
            return c.ms;
    return std::nullopt;
}

std::optional<uint64_t> WallWatch::ClosedMs(uint64_t closeMs) const
{
    if (!killPull)
        return std::nullopt;
    uint64_t longest = 0;
    for (uint32_t guid : WallGuids)
        longest = std::max(longest, First(guid, true, 0).value_or(std::max(closeMs, killEngaged)) - killEngaged);
    return longest;
}

std::optional<uint64_t> WallWatch::OpenAfterMs(uint64_t closeMs) const
{
    if (!killPull)
        return std::nullopt;
    uint64_t longest = 0;
    for (uint32_t guid : WallGuids)
        longest = std::max(longest, First(guid, false, done).value_or(std::max(closeMs, done)) - done);
    return longest;
}

void WellStreak::Hit(uint64_t player, uint64_t, uint64_t ms)
{
    auto [chain, fresh] = chains.try_emplace(player, ms, ms);
    auto& [first, last] = chain->second;
    if (fresh || ms < last || ms - last > WellGapMs)
        first = ms;
    last = ms;
    uint64_t const ticks = (last - first + WellTickMs / 2) / WellTickMs + 1;
    max = std::max(max, Ms32(ticks * WellTickMs / 1000));
}

uint32_t WellStreak::Max() const { return max; }

void FollowerPack::Engaged(uint64_t guid, uint64_t ms)
{
    if (!first)
        first = ms;
    engaged.insert(guid);
}

void FollowerPack::Died(uint64_t guid, uint64_t ms)
{
    Engaged(guid, ms);  // a member that dies unseen was in the fight
    dead.insert(guid);
    lastDeath = std::max(lastDeath, ms);
}

void FollowerPack::Down(uint64_t player, uint64_t ms)
{
    if (!down.insert(player).second)
        return;
    deaths.push_back(ms);
    if (down.size() >= PartySize)
        wipes.push_back(ms);
}

void FollowerPack::Up(uint64_t player) { down.erase(player); }

uint32_t FollowerPack::EngagedCount() const { return static_cast<uint32_t>(engaged.size()); }

std::optional<std::pair<uint32_t, bool>> FollowerPack::DeathsAndWipe(uint64_t closeMs) const
{
    if (!first)
        return std::nullopt;
    uint64_t const end = dead.size() == engaged.size() ? lastDeath : closeMs;
    auto const inside = [&](uint64_t t) { return t >= *first && t <= end; };
    uint32_t const count = static_cast<uint32_t>(std::count_if(deaths.begin(), deaths.end(), inside));
    return std::make_pair(count, std::any_of(wipes.begin(), wipes.end(), inside));
}

std::string MoveWord(std::string_view action)
{
    std::string word;
    for (char const c : action)
    {
        char const lower = (c >= 'A' && c <= 'Z') ? static_cast<char>(c - 'A' + 'a') : c;
        bool const kept = (lower >= 'a' && lower <= 'z') || (lower >= '0' && lower <= '9') || lower == '_';
        if (word.empty() && !(lower >= 'a' && lower <= 'z'))
            continue;  // it starts with a letter
        word += kept ? lower : '_';
    }
    return word.empty() ? std::string("unknown") : word;
}

std::string LastExecuted(std::string_view trail)
{
    constexpr std::string_view Ok = " - OK";
    std::string_view rest = trail;
    std::string_view found;
    while (!rest.empty())
    {
        std::size_t const bar = rest.find('|');
        std::string_view const entry = rest.substr(0, bar);
        if (entry.size() > 2 + Ok.size() && entry.substr(0, 2) == "A:" && entry.substr(entry.size() - Ok.size()) == Ok)
            found = entry.substr(2, entry.size() - 2 - Ok.size());
        if (bar == std::string_view::npos)
            break;
        rest = rest.substr(bar + 1);
    }
    return std::string(found);
}

Boss HazardBoss(Hazard kind)
{
    switch (kind)
    {
        case Hazard::Charge:
            return Boss::Corborus;
        case Hazard::Fissure:
        case Hazard::Shade:
            return Boss::Slabhide;
        case Hazard::Slam:
            return Boss::Ozruk;
        case Hazard::Well:
        case Hazard::Shard:
            return Boss::Azil;
    }
    return Boss::Azil;
}

std::vector<Reentry> ReentryWatch::Sample(std::vector<MemberSample> const& members, uint64_t ms)
{
    std::vector<Reentry> out;
    for (MemberSample const& m : members)
    {
        std::set<std::pair<Hazard, uint64_t>> now;
        for (InHazard const& h : m.inside)
            now.emplace(h.kind, h.id);
        for (auto& [key, state] : states)
            if (std::get<0>(key) == m.number && !now.count({ std::get<1>(key), std::get<2>(key) }))
                state.in = false;
        for (auto const& [kind, id] : now)
        {
            auto [it, fresh] = states.try_emplace({ m.number, kind, id });
            State& s = it->second;
            if (!fresh && !s.in && ms >= s.lastIn && ms - s.lastIn <= ReentryMs)
                out.push_back({ HazardBoss(kind), m.number, m.role, kind, Ms32(ms - s.lastIn),
                                MoveWord(m.move) });
            s.in = true;
            s.lastIn = ms;
        }
    }
    return out;
}

namespace
{
MechId ReentriesOf(Boss boss)
{
    switch (boss)
    {
        case Boss::Corborus:
            return MechId::ReentriesCorborus;
        case Boss::Slabhide:
            return MechId::ReentriesSlabhide;
        case Boss::Ozruk:
            return MechId::ReentriesOzruk;
        case Boss::Azil:
            return MechId::ReentriesAzil;
    }
    return MechId::ReentriesAzil;
}

constexpr uint64_t M1Ms = 10000;

struct Cast
{
    uint32_t caster;
    uint32_t spell;
    MechId field;
};
constexpr std::array<Cast, 9> CastsDone = { {
    { CorborusEntry, 81629, MechId::CorbSubmerges },
    { ChargeStalker, 81828, MechId::CorbCharges },
    { LavaFissure, 80800, MechId::SlabFissures },
    { SlabhideEntry, 80807, MechId::SlabSandblasts },
    { SlabhideEntry, 80656, MechId::SlabAir },
    { OzrukEntry, 78807, MechId::OzrShatters },
    { OzrukEntry, 78903, MechId::OzrSlams },
    { SeismicShard, ShardMissile, MechId::AzilShards },
    { AzilEntry, 79340, MechId::AzilWells } } };
constexpr Cast GripBegun{ AzilEntry, 79351, MechId::AzilGrips };
constexpr Cast GripInterrupted{ AzilEntry, 79351, MechId::AzilGripInterrupts };

// HIT_SPELLS, each with its boss and the field it counts in (Count: a line only).
struct HitRule
{
    uint32_t spell;
    Boss boss;
    MechId field;
    bool nonTanks;
};
constexpr std::array<HitRule, 8> HitRules = { {
    { 81828, Boss::Corborus, MechId::CorbChargeHits, false },
    { 80800, Boss::Slabhide, MechId::SlabFissureHits, false },
    { 80807, Boss::Slabhide, MechId::SlabSandblastNontankHits, true },
    { 78807, Boss::Ozruk, MechId::OzrShatterHits, false },
    { 78903, Boss::Ozruk, MechId::OzrSlamNontankHits, true },
    { ShardDamage, Boss::Azil, MechId::AzilShardHits, false },
    { WellDamage, Boss::Azil, MechId::Count, false },
    { 79358, Boss::Azil, MechId::Count, false } } };

// C5's summons, each with its boss.
struct Summon
{
    uint32_t entry;
    Boss boss;
};
constexpr std::array<Summon, 8> Summoned = { {
    { RockBorer, Boss::Corborus },
    { ChargeStalker, Boss::Corborus },
    { LavaFissure, Boss::Slabhide },
    { StalactiteTrigger, Boss::Slabhide },
    { 43357, Boss::Slabhide },
    { DevoutFollower, Boss::Azil },
    { GravityWell, Boss::Azil },
    { SeismicShard, Boss::Azil } } };

std::optional<Boss> BossOfEntry(uint32_t entry)
{
    switch (entry)
    {
        case CorborusEntry:
            return Boss::Corborus;
        case SlabhideEntry:
            return Boss::Slabhide;
        case OzrukEntry:
            return Boss::Ozruk;
        case AzilEntry:
            return Boss::Azil;
        default:
            return std::nullopt;
    }
}

bool OfTheFourteen(uint32_t entry, uint64_t guid)
{
    return std::any_of(GoneMembers.begin(), GoneMembers.end(),
                       [&](Member const& m) { return m.entry == entry && m.guid == guid; });
}

bool OfTheLastGroup(uint32_t entry, uint64_t guid)
{
    return guid >= LastGroupFirst && guid <= LastGroupLast && OfTheFourteen(entry, guid);
}

}  // namespace

Run::Run(uint32_t instance, uint64_t openMs) : instance(instance), openMs(openMs) { }

uint32_t Run::Instance() const { return instance; }

std::string Run::Opened() const { return FormatOpen(instance); }

uint64_t Run::Since(uint64_t nowMs) const { return nowMs > openMs ? nowMs - openMs : 0; }

std::optional<std::string> Run::End(Boss boss, bool kill, uint64_t ms)
{
    std::size_t const i = static_cast<std::size_t>(boss);
    std::optional<FightLine> const line = pulls.End(boss, kill, ms);
    open[i] = false;
    if (boss == Boss::Slabhide)
        walls.Ended(kill, ms);
    if (!line)
        return std::nullopt;
    if (kill)
    {
        kills[i] = counts[i];
        doneMs[i] = ms;
    }
    return FormatFight(*line);
}

std::vector<std::string> Run::Apply(std::array<uint8_t, BossCount> const& states, uint64_t ms)
{
    std::vector<std::string> lines;
    for (auto const& [boss, event] : watch.Observe(states))
    {
        std::size_t const i = static_cast<std::size_t>(boss);
        if (event == Dungeon::BossEvent::Engage)
        {
            if (!pulls.Engage(boss, ms))
                continue;
            open[i] = true;
            counts[i] = PullCounts{};
            counts[i].engaged = ms;
            if (boss == Boss::Slabhide)
                walls.Engage(ms);
            if (boss == Boss::Azil)
            {
                azilEngaged = true;
                for (auto& [player, entrant] : entrants)
                    entrant.diedSinceAzil = entrant.down;
            }
        }
        else if (std::optional<std::string> line = End(boss, event == Dungeon::BossEvent::Kill, ms))
            lines.push_back(std::move(*line));
    }
    return lines;
}

std::vector<std::string> Run::BossStates(std::array<uint8_t, BossCount> const& states, uint64_t nowMs)
{
    if (closed)
        return {};
    return Apply(states, Since(nowMs));
}

void Run::TankLoss(uint32_t damage, uint32_t maxHealth)
{
    for (std::size_t i = 0; i < BossCount; ++i)
        pulls.TankLoss(static_cast<Boss>(i), damage, maxHealth);
}

std::string Run::IntroSent(Intro which, uint32_t progress, uint64_t nowMs)
{
    uint64_t const ms = Since(nowMs);
    if (which == Intro::Corborus && !firstSent)
        firstSent = ms;
    return intro.Sent(which, progress, ms);
}

std::vector<std::string> Run::Progress(uint32_t value, uint64_t nowMs)
{
    std::vector<std::string> lines;
    uint64_t const ms = Since(nowMs);
    std::optional<std::string> moved = intro.Progress(value, ms);
    if (!moved)
        return lines;
    lines.push_back(std::move(*moved));
    if (value == 1)  // Corborus's: the gone lines that waited for it, from its moved
        for (std::string& line : gone.Moved(intro.Moved(Intro::Corborus).value_or(ms)))
            lines.push_back(std::move(line));
    return lines;
}

std::optional<std::string> Run::Attackable(Intro which, uint32_t progress, uint64_t nowMs)
{
    return intro.Attackable(which, progress, Since(nowMs));
}

std::optional<std::string> Run::Removed(uint32_t entry, uint32_t guid, uint64_t nowMs)
{
    return gone.Removed(entry, guid, Since(nowMs));
}

std::optional<std::string> Run::WallChanged(uint32_t entry, uint32_t guid, bool closedNow, uint64_t nowMs)
{
    return walls.Changed(entry, guid, closedNow, Since(nowMs));
}

void Run::FollowerEngaged(uint64_t guid, uint64_t nowMs)
{
    packEngaged = true;
    pack.Engaged(guid, Since(nowMs));
}
void Run::FollowerDied(uint64_t guid, uint64_t nowMs) { pack.Died(guid, Since(nowMs)); }
void Run::MemberDown(uint64_t player, uint64_t nowMs)
{
    auto const entrant = entrants.find(player);
    if (entrant == entrants.end())
        return;  // the hook tells every open run of every death: one outside it is no member's (Codex P2, #733)
    pack.Down(player, Since(nowMs));
    entrant->second.down = true;
    entrant->second.diedSinceAzil = true;
}

void Run::MemberUp(uint64_t player)
{
    auto const entrant = entrants.find(player);
    if (entrant == entrants.end())
        return;
    pack.Up(player);
    entrant->second.down = false;
}
void Run::Count(MechId field)
{
    std::optional<Boss> const boss = KillOf(field);
    if (!closed && boss && open[std::size_t(*boss)])
        ++counts[std::size_t(*boss)].n[std::size_t(field)];
}

void Run::CastStarted(uint32_t casterEntry, uint32_t spell, uint64_t)
{
    if (casterEntry == GripBegun.caster && spell == GripBegun.spell)
        Count(GripBegun.field);
}

void Run::CastDone(uint32_t casterEntry, uint32_t spell, uint64_t nowMs)
{
    for (Cast const& cast : CastsDone)
        if (cast.caster == casterEntry && cast.spell == spell)
            Count(cast.field);
    if (!closed && casterEntry == OzrukEntry && spell == GroundSlam && open[std::size_t(Boss::Ozruk)])
        counts[std::size_t(Boss::Ozruk)].slamEnd = Since(nowMs);
}

void Run::CastInterrupted(uint32_t casterEntry, uint32_t spell, uint64_t)
{
    if (casterEntry == GripInterrupted.caster && spell == GripInterrupted.spell)
        Count(GripInterrupted.field);
}

std::optional<std::string> Run::MemberHit(Hit hit, uint64_t wellGuid, uint32_t damage, uint32_t maxHealth,
                                          uint64_t nowMs)
{
    auto const rule = std::find_if(HitRules.begin(), HitRules.end(),
                                   [&hit](HitRule const& r) { return r.spell == hit.spell; });
    if (closed || rule == HitRules.end() || !open[std::size_t(rule->boss)])
        return std::nullopt;
    uint64_t const ms = Since(nowMs);
    PullCounts& c = counts[std::size_t(rule->boss)];
    if (rule->field != MechId::Count && (!rule->nonTanks || hit.role != Role::Tank))
        ++c.n[std::size_t(rule->field)];
    if (hit.spell == WellDamage)
        c.wells.Hit(hit.victim, wellGuid, ms);
    if (maxHealth == 0)
        return std::nullopt;
    hit.ms = Ms32(ms > c.engaged ? ms - c.engaged : 0);
    hit.pct = 100.0 * damage / maxHealth;
    return FormatHit(hit);
}

void Run::AzilEvaded(std::vector<uint64_t> const& living, uint64_t)
{
    if (closed || !azilEngaged)
        return;
    bool const stood = std::any_of(living.begin(), living.end(), [this](uint64_t player) {
        auto const entrant = entrants.find(player);
        return entrant != entrants.end() && !entrant->second.diedSinceAzil;
    });
    if (stood)
        ++azilEvades;
}

uint32_t Run::AzilEvades() const { return azilEvades; }

void Run::SummonSeen(uint32_t entry, uint64_t)
{
    if (entry == RockBorer)
        Count(MechId::CorbBorers);
    else if (entry == StalactiteTrigger)
        Count(MechId::SlabStalactites);
}

void Run::AzilLanded(uint64_t nowMs)
{
    PullCounts& c = counts[std::size_t(Boss::Azil)];
    uint64_t const ms = Since(nowMs);
    if (!closed && open[std::size_t(Boss::Azil)] && !c.landMs)
        c.landMs = Ms32(ms > c.engaged ? ms - c.engaged : 0);
}

void Run::MeleeOnAzil(uint64_t)
{
    if (counts[std::size_t(Boss::Azil)].landMs)
        Count(MechId::AzilP3MeleeHits);
}

std::optional<std::string> Run::PartyDamage(uint32_t victimEntry, uint64_t victimGuid, uint64_t nowMs)
{
    if (closed)
        return std::nullopt;
    uint64_t const ms = Since(nowMs);
    if (victimEntry == AzilEntry && packEngaged && !azilEngaged)
        ++preEngageHits;
    if (!firstSent || ms < *firstSent || ms - *firstSent > M1Ms)
        return std::nullopt;
    if (!OfTheFourteen(victimEntry, victimGuid) || !m1Seen.insert(victimGuid).second)
        return std::nullopt;
    return FormatM1(victimEntry, Ms32(ms - *firstSent));
}

void Run::PartyKill(uint32_t entry, uint64_t guid)
{
    if (!closed && OfTheLastGroup(entry, guid))
        ++lastGroupKills;
}

std::vector<std::string> Run::Sample(std::set<uint32_t> const& present, std::vector<MemberSample> const& members,
                                     uint64_t nowMs)
{
    std::vector<std::string> lines;
    if (closed)
        return lines;
    uint64_t const ms = Since(nowMs);
    std::optional<uint64_t> const before = lastSample;
    lastSample = ms;
    gone.Sample(present, ms);
    for (Reentry const& r : reentry.Sample(members, ms))
    {
        std::size_t const i = static_cast<std::size_t>(r.boss);
        if (!open[i])
            continue;
        lines.push_back(FormatReentry(r));
        ++counts[i].n[std::size_t(ReentriesOf(r.boss))];
    }
    PullCounts& ozruk = counts[std::size_t(Boss::Ozruk)];
    if (open[std::size_t(Boss::Ozruk)] && ozruk.slamEnd && ms >= *ozruk.slamEnd &&
        ms - *ozruk.slamEnd <= DeadbandWindowMs)
    {
        uint64_t const from = before ? std::max(*before, *ozruk.slamEnd) : *ozruk.slamEnd;
        for (MemberSample const& m : members)
            if (m.deadband)
                ozruk.deadbandMs += ms > from ? ms - from : 0;
    }
    return lines;
}

std::vector<std::string> Run::Close(std::array<uint8_t, BossCount> const& states, std::set<uint32_t> const& present,
                                    std::optional<std::vector<uint32_t>> const& aliveEntries, uint64_t nowMs)
{
    if (closed)
        return {};
    uint64_t const ms = Since(nowMs);
    std::vector<std::string> lines = Apply(states, ms);
    for (std::size_t i = 0; i < BossCount; ++i)
        if (open[i])
            if (std::optional<std::string> line = End(static_cast<Boss>(i), false, ms))
                lines.push_back(std::move(*line));
    gone.Sample(present, ms, true);
    if (aliveEntries)
        Summons(*aliveEntries, nowMs);

    Mech mech;
    uint32_t mask = 0;
    for (std::size_t i = 0; i < BossCount; ++i)
        if (states[i] == Dungeon::Encounter::Done)
            mask |= 1u << i;
    mech.Set(MechId::DoneMask, mask);
    if (std::optional<bool> const order = intro.OrderOk())
        mech.Flag(MechId::IntroOrderOk, *order);
    if (std::optional<bool> const goneBy = gone.Gone10s())
        mech.Flag(MechId::MillhouseGone10s, *goneBy);
    mech.Set(MechId::LastGroupPartyKills, lastGroupKills);
    mech.Set(MechId::AzilPreEngageHits, preEngageHits);
    mech.Set(MechId::AzilEvades, azilEvades);
    mech.Set(MechId::FolEngaged, pack.EngagedCount());
    if (std::optional<std::pair<uint32_t, bool>> const window = pack.DeathsAndWipe(ms))
    {
        mech.Set(MechId::FolDeaths, window->first);
        mech.Flag(MechId::FolWipe, window->second);
    }
    for (std::size_t id = 0; id < std::size_t(MechId::Count); ++id)
    {
        std::optional<Boss> const boss = KillOf(static_cast<MechId>(id));
        if (!boss || !kills[std::size_t(*boss)])
            continue;
        PullCounts const& c = *kills[std::size_t(*boss)];
        switch (static_cast<MechId>(id))
        {
            case MechId::WallsClosedMs:
            case MechId::WallsOpenAfterMs:
                break;  // from the walls, below
            case MechId::AzilLandMs:
                if (c.landMs)
                    mech.Set(MechId::AzilLandMs, *c.landMs);
                break;
            case MechId::AzilWellStreakSMax:
                mech.Set(MechId::AzilWellStreakSMax, c.wells.Max());
                break;
            case MechId::DeadbandS:
                mech.SetRate(MechId::DeadbandS, static_cast<double>(c.deadbandMs) / 1000.0);
                break;
            case MechId::SummonsAlive5sCorborus:
            case MechId::SummonsAlive5sSlabhide:
            case MechId::SummonsAlive5sAzil:
                if (c.summonsAlive)
                    mech.Set(static_cast<MechId>(id), *c.summonsAlive);
                break;
            case MechId::AzilFollowersMax:
            case MechId::AzilWellsMax:
                if (c.summonsRead)
                    mech.Set(static_cast<MechId>(id), c.n[id]);
                break;
            default:
                mech.Set(static_cast<MechId>(id), c.n[id]);
                break;
        }
    }
    if (kills[std::size_t(Boss::Slabhide)])
    {
        if (std::optional<uint64_t> const shut = walls.ClosedMs(ms))
            mech.Set(MechId::WallsClosedMs, Ms32(*shut));
        if (std::optional<uint64_t> const opened = walls.OpenAfterMs(ms))
            mech.Set(MechId::WallsOpenAfterMs, Ms32(*opened));
    }
    closed = true;
    for (std::size_t i = 0; i < BossCount; ++i)
        if (bossLoot[i])
            lines.push_back(FormatLoot(static_cast<Boss>(i), *bossLoot[i], credit[i]));
    std::vector<Entrant const*> order;
    for (auto const& [player, entrant] : entrants)
        order.push_back(&entrant);
    std::sort(order.begin(), order.end(), [](Entrant const* a, Entrant const* b) { return a->number < b->number; });
    for (Entrant const* entrant : order)
    {
        XpLine line;
        line.member = entrant->number;
        line.level = entrant->level;
        line.gained = Ms32(entrant->gained);
        line.gained5 = Ms32(static_cast<uint64_t>(std::llround(std::max(0.0, entrant->gained5))));
        line.deadKills = entrant->deadKills;
        line.payingKills = payingKills;
        lines.push_back(FormatXp(line));
    }
    lines.push_back(FormatMech(instance, mech));
    return lines;
}

void Run::Entered(uint64_t player, uint32_t level, bool alive)
{
    if (closed)
        return;
    if (auto const known = entrants.find(player); known != entrants.end())
    {
        known->second.down = !alive;
        known->second.diedSinceAzil = known->second.diedSinceAzil || !alive;
        return;
    }
    Entrant entrant;
    entrant.number = static_cast<uint32_t>(entrants.size() + 1);
    entrant.level = level;
    entrant.down = !alive;
    entrant.diedSinceAzil = !alive;
    entrants.emplace(player, entrant);
}

std::optional<uint32_t> Run::Number(uint64_t player) const
{
    auto const entrant = entrants.find(player);
    if (entrant == entrants.end())
        return std::nullopt;
    return entrant->second.number;
}

void Run::KillRate(uint64_t player, double xpRate)
{
    if (auto const entrant = entrants.find(player); entrant != entrants.end())
        entrant->second.rate = xpRate;
}

void Run::XpGained(uint64_t player, uint32_t amount)
{
    auto const found = entrants.find(player);
    if (closed || found == entrants.end())
        return;
    Entrant& entrant = found->second;
    entrant.gained += amount;
    if (entrant.rate)
        if (std::optional<double> const five = Tjs::Gained5(amount, *entrant.rate))
            entrant.gained5 += *five;
    entrant.rate.reset();  // one kill's rate pays its one amount
}

void Run::Credited(uint32_t creditEntry, uint32_t members)
{
    if (std::optional<Boss> const boss = BossOfEntry(creditEntry); boss && !closed)
        credit[std::size_t(*boss)] = members;
}

std::optional<std::string> Run::Died(CreatureDeath const& death)
{
    if (closed)
        return std::nullopt;
    if (death.recipient && death.xp)
    {
        ++payingKills;
        for (auto& [player, entrant] : entrants)
            if (entrant.down)
                ++entrant.deadKills;
    }
    if (std::optional<Boss> const boss = BossOfEntry(death.entry))
    {
        if (!bossLoot[std::size_t(*boss)])
            bossLoot[std::size_t(*boss)] = death.items;
        return std::nullopt;
    }
    if (death.elite && death.recipient)
        return FormatGold(death.entry, death.summon, death.copper, death.items);
    return std::nullopt;
}

void Run::Summons(std::vector<uint32_t> const& aliveEntries, uint64_t nowMs)
{
    if (closed)
        return;
    uint64_t const ms = Since(nowMs);
    if (std::size_t const azil = std::size_t(Boss::Azil); open[azil])
    {
        auto const keepMost = [&](MechId field, uint32_t entry) {
            uint32_t& most = counts[azil].n[std::size_t(field)];
            most = std::max(most, static_cast<uint32_t>(std::count(aliveEntries.begin(), aliveEntries.end(), entry)));
        };
        keepMost(MechId::AzilFollowersMax, DevoutFollower);
        keepMost(MechId::AzilWellsMax, GravityWell);
        counts[azil].summonsRead = true;
    }
    for (std::size_t i = 0; i < BossCount; ++i)
    {
        std::optional<PullCounts>& kill = kills[i];
        if (!kill || kill->summonsAlive || ms < doneMs[i] + SummonsSampleMs)
            continue;
        uint32_t alive = 0;
        for (uint32_t entry : aliveEntries)
            for (Summon const& summon : Summoned)
                if (summon.entry == entry && std::size_t(summon.boss) == i)
                    ++alive;
        kill->summonsAlive = alive;
    }
}

bool Run::Closed() const { return closed; }
}  // namespace Dojo::Stonecore
