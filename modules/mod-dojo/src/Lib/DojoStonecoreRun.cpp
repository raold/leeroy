// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoStonecoreRun.h"

#include <algorithm>
#include <limits>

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

Run::Run(uint32_t, uint64_t) { }
uint32_t Run::Instance() const { return 0; }
std::string Run::Opened() const { return {}; }
std::vector<std::string> Run::BossStates(std::array<uint8_t, BossCount> const&, uint64_t) { return {}; }
void Run::TankLoss(uint32_t, uint32_t) { }
std::string Run::IntroSent(Intro, uint32_t, uint64_t) { return {}; }
std::vector<std::string> Run::Progress(uint32_t, uint64_t) { return {}; }
std::optional<std::string> Run::Attackable(Intro, uint32_t, uint64_t) { return std::nullopt; }
std::optional<std::string> Run::Removed(uint32_t, uint32_t, uint64_t) { return std::nullopt; }
std::optional<std::string> Run::WallChanged(uint32_t, uint32_t, bool, uint64_t) { return std::nullopt; }
void Run::FollowerEngaged(uint64_t, uint64_t) { }
void Run::FollowerDied(uint64_t, uint64_t) { }
void Run::MemberDown(uint64_t, uint64_t) { }
void Run::MemberUp(uint64_t) { }
std::vector<std::string> Run::Sample(std::set<uint32_t> const&, std::vector<MemberSample> const&, uint64_t)
{
    return {};
}
std::vector<std::string> Run::Close(std::array<uint8_t, BossCount> const&, std::set<uint32_t> const&, uint64_t)
{
    return {};
}
bool Run::Closed() const { return false; }
}  // namespace Dojo::Stonecore
