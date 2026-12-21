// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoBrcStim.h"

#include <algorithm>
#include <cmath>
#include <iterator>
#include <set>
#include <utility>

namespace Dojo::BrcStim
{
namespace
{
constexpr std::size_t TokenMax = 64;

std::vector<std::string_view> Words(std::string_view args)
{
    std::vector<std::string_view> words;
    std::size_t i = 0;
    while (i < args.size())
    {
        while (i < args.size() && (args[i] == ' ' || args[i] == '\t'))
            ++i;
        std::size_t const begin = i;
        while (i < args.size() && args[i] != ' ' && args[i] != '\t')
            ++i;
        if (i > begin)
            words.push_back(args.substr(begin, i - begin));
    }
    return words;
}

bool ValidToken(std::string_view token)
{
    if (token.empty() || token.size() > TokenMax)
        return false;
    return std::all_of(token.begin(), token.end(),
                       [](char c) { return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-'; });
}

std::optional<uint32_t> InstanceId(std::string_view text)
{
    if (text.empty() || text.size() > 10)
        return std::nullopt;
    uint64_t value = 0;
    for (char const c : text)
    {
        if (c < '0' || c > '9')
            return std::nullopt;
        value = value * 10 + static_cast<uint64_t>(c - '0');
    }
    if (value == 0 || value > UINT32_MAX)
        return std::nullopt;
    return static_cast<uint32_t>(value);
}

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

void QuickKill::Engaged(uint64_t nowMs)
{
    if (!engaged)
        engaged = nowMs;
}

bool QuickKill::KillDue(uint64_t nowMs) const
{
    return engaged && !killed && nowMs >= *engaged + QuickKillAfterMs;
}

void QuickKill::Killed(uint64_t nowMs)
{
    if (!killed)
        killed = nowMs;
}

bool QuickKill::InTime() const
{
    return engaged && killed && *killed >= *engaged && *killed - *engaged <= QuickKillLimitMs;
}

bool QuickKill::SampleDue(uint64_t nowMs) const
{
    return killed && nowMs >= *killed + QuickSampleMs;
}

uint32_t AurasLeft(std::vector<std::vector<uint32_t>> const& players, std::vector<uint32_t> const& bossAuras)
{
    std::set<uint32_t> const boss(bossAuras.begin(), bossAuras.end());
    uint32_t left = 0;
    for (std::vector<uint32_t> const& auras : players)
        for (uint32_t const aura : std::set<uint32_t>(auras.begin(), auras.end()))
            left += boss.count(aura) ? 1 : 0;
    return left;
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
