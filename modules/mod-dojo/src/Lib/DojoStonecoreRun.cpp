// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoStonecoreRun.h"

#include <algorithm>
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
    at = ms;
    return FormatIntro(which, IntroStep::Moved, Ms32(ms), value);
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

void WellStreak::Hit(uint64_t player, uint64_t well, uint64_t ms)
{
    auto [chain, fresh] = chains.try_emplace(player, ms, ms);
    auto& [first, last] = chain->second;
    if (fresh || ms < last || ms - last > WellGapMs)
        first = ms;
    last = ms;
    Ticks& t = wells[{ player, well }];
    if (!t.count || ms != t.last)  // a tick that hits twice counts once
    {
        if (!t.count || ms < t.last || ms - t.last > WellGapMs)
            t.count = 0;
        ++t.count;
        t.last = ms;
    }
    max = std::max<uint32_t>({ max, t.count, 1 + Ms32((last - first) / 1000) });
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
                                m.move.empty() ? std::string("unknown") : m.move });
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
        kills[i] = counts[i];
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
            if (boss == Boss::Slabhide)
                walls.Engage(ms);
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
    return intro.Sent(which, progress, Since(nowMs));
}

std::vector<std::string> Run::Progress(uint32_t value, uint64_t nowMs)
{
    std::vector<std::string> lines;
    uint64_t const ms = Since(nowMs);
    std::optional<std::string> moved = intro.Progress(value, ms);
    if (!moved)
        return lines;
    lines.push_back(std::move(*moved));
    if (value == 1)  // Corborus's: the gone lines that waited for it
        for (std::string& line : gone.Moved(ms))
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

void Run::FollowerEngaged(uint64_t guid, uint64_t nowMs) { pack.Engaged(guid, Since(nowMs)); }
void Run::FollowerDied(uint64_t guid, uint64_t nowMs) { pack.Died(guid, Since(nowMs)); }
void Run::MemberDown(uint64_t player, uint64_t nowMs) { pack.Down(player, Since(nowMs)); }
void Run::MemberUp(uint64_t player) { pack.Up(player); }
void Run::CastStarted(uint32_t, uint32_t, uint64_t) { }
void Run::CastDone(uint32_t, uint32_t, uint64_t) { }
void Run::CastInterrupted(uint32_t, uint32_t, uint64_t) { }
std::optional<std::string> Run::MemberHit(Hit, uint64_t, uint32_t, uint32_t, uint64_t) { return std::nullopt; }
void Run::AzilEvaded(uint64_t) { }
void Run::AzilLanded(uint64_t) { }
void Run::MeleeOnAzil(uint64_t) { }
std::optional<std::string> Run::PartyDamage(uint32_t, uint64_t, uint64_t) { return std::nullopt; }
void Run::PartyKill(uint32_t, bool) { }

std::vector<std::string> Run::Sample(std::set<uint32_t> const& present, std::vector<MemberSample> const& members,
                                     uint64_t nowMs)
{
    std::vector<std::string> lines;
    if (closed)
        return lines;
    uint64_t const ms = Since(nowMs);
    gone.Sample(present, ms);
    for (Reentry const& r : reentry.Sample(members, ms))
    {
        std::size_t const i = static_cast<std::size_t>(r.boss);
        if (!open[i])
            continue;
        lines.push_back(FormatReentry(r));
        ++counts[i].n[std::size_t(ReentriesOf(r.boss))];
    }
    return lines;
}

std::vector<std::string> Run::Close(std::array<uint8_t, BossCount> const& states, std::set<uint32_t> const& present,
                                    uint64_t nowMs)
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
        if (IsRate(static_cast<MechId>(id)))
            mech.SetRate(static_cast<MechId>(id), c.deadbandS);
        else
            mech.Set(static_cast<MechId>(id), c.n[id]);
    }
    if (kills[std::size_t(Boss::Slabhide)])
    {
        if (std::optional<uint64_t> const shut = walls.ClosedMs(ms))
            mech.Set(MechId::WallsClosedMs, Ms32(*shut));
        if (std::optional<uint64_t> const opened = walls.OpenAfterMs(ms))
            mech.Set(MechId::WallsOpenAfterMs, Ms32(*opened));
    }
    if (std::optional<PullCounts> const& azil = kills[std::size_t(Boss::Azil)])
        mech.Set(MechId::AzilWellStreakSMax, azil->wells.Max());
    closed = true;
    lines.push_back(FormatMech(instance, mech));
    return lines;
}

bool Run::Closed() const { return closed; }
}  // namespace Dojo::Stonecore
