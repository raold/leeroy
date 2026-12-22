// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoBrcStim.h"

#include <algorithm>
#include <cmath>
#include <iterator>
#include <utility>

namespace Dojo::BrcStim
{
namespace
{
using Dungeon::InstanceId;
using Dungeon::ValidToken;
using Dungeon::Words;

constexpr Kind Kinds[] = { Kind::Wipe, Kind::RestartPrep, Kind::Restart, Kind::QuickKill, Kind::Puppy };

Parsed Refuse(char const* why)
{
    Parsed parsed;
    parsed.refusal = why;
    return parsed;
}
}  // namespace

char const* KindName(Kind kind)
{
    switch (kind)
    {
        case Kind::Wipe: return "wipe";
        case Kind::RestartPrep: return "restart-prep";
        case Kind::Restart: return "restart";
        case Kind::QuickKill: return "quickkill";
        case Kind::Puppy: return "puppy";
    }
    return "";
}

Parsed ParseStart(std::string_view args)
{
    std::vector<std::string_view> const words = Words(args);
    if (words.empty())
        return Refuse("unknown_stimulus");
    auto const kind = std::find_if(std::begin(Kinds), std::end(Kinds),
                                   [&](Kind k) { return words[0] == KindName(k); });
    if (kind == std::end(Kinds))
        return Refuse("unknown_stimulus");
    if (words.size() < 2 || !ValidToken(words[1]))
        return Refuse("invalid_token");
    bool const takesOne = *kind == Kind::QuickKill || *kind == Kind::Restart;
    if (words.size() != (takesOne ? 3u : 2u))
        return Refuse("invalid_arguments");

    Start start;
    start.kind = *kind;
    start.token = std::string(words[1]);
    if (*kind == Kind::QuickKill)
    {
        std::optional<Brc::Boss> const boss = Brc::BossFromName(words[2]);
        if (!boss)
            return Refuse("unknown_boss");
        start.boss = *boss;
    }
    else if (*kind == Kind::Restart)
    {
        std::optional<uint32_t> const instance = InstanceId(words[2]);
        if (!instance)
            return Refuse("invalid_instance");
        start.instance = *instance;
    }
    Parsed parsed;
    parsed.start = std::move(start);
    return parsed;
}

std::vector<Spot> Ring(Spot center, float radius, unsigned count)
{
    std::vector<Spot> ring;
    ring.reserve(count);
    double const step = count ? 2.0 * 3.14159265358979323846 / count : 0.0;
    for (unsigned i = 0; i < count; ++i)
    {
        double const angle = step * i;
        ring.push_back({ static_cast<float>(center.x + radius * std::cos(angle)),
                         static_cast<float>(center.y + radius * std::sin(angle)), center.z });
    }
    return ring;
}

std::optional<std::size_t> PullSpot(std::vector<Candidate> const& candidates, std::vector<Watcher> const& watchers,
                                    float margin)
{
    for (std::size_t i = 0; i < candidates.size(); ++i)
    {
        Candidate const& c = candidates[i];
        if (!c.reachable)
            continue;
        bool const clear = std::all_of(watchers.begin(), watchers.end(), [&](Watcher const& w) {
            double const dx = c.at.x - w.at.x, dy = c.at.y - w.at.y, dz = c.at.z - w.at.z;
            double const reach = static_cast<double>(w.aggro) + margin;
            return dx * dx + dy * dy + dz * dz > reach * reach;
        });
        if (clear)
            return i;
    }
    return std::nullopt;
}

std::optional<std::size_t> ExitSpot(std::vector<Candidate> const& candidates, std::vector<Pool> const& pools,
                                    float margin)
{
    for (std::size_t i = 0; i < candidates.size(); ++i)
    {
        Candidate const& c = candidates[i];
        if (!c.reachable)
            continue;
        bool const clear = std::all_of(pools.begin(), pools.end(), [&](Pool const& pool) {
            double const dx = c.at.x - pool.at.x, dy = c.at.y - pool.at.y;
            double const reach = static_cast<double>(pool.radius) + margin;
            return dx * dx + dy * dy >= reach * reach;
        });
        if (clear)
            return i;
    }
    return std::nullopt;
}

void PuppyWatch::Pulled(bool puppyEngaged)
{
    if (puppyEngaged)
        ++pulls;
}

void PuppyWatch::SawBeauty(bool engaged)
{
    if (engaged)
        out = false;
}

std::string_view PullFailure(Kind kind, bool wiped, bool engaged)
{
    return kind == Kind::Wipe && !wiped && !engaged ? "first_pull_failed" : std::string_view();
}

std::string_view ReturnFailure(bool gone, bool settled, bool inFight)
{
    return gone && settled && !inFight ? std::string_view() : "obsidius_not_back";
}

std::string_view HomeFailure(bool inFight, bool evading)
{
    return inFight || evading ? "lucky_not_home" : std::string_view();
}

std::string_view PuppyPullFailure(uint32_t pull, bool answered)
{
    if (answered)
        return {};
    return pull == 1 ? "puppy_pull1_unanswered" : "puppy_pull2_unanswered";
}

std::string_view KillFailure(KillMoment const& moment)
{
    if (!moment.bossInFight)
        return "boss_left_before_kill";
    return moment.missing.empty() ? std::string_view() : "aura_not_landed";
}
}  // namespace Dojo::BrcStim
