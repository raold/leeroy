// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoDungeon.h"

#include <algorithm>
#include <cmath>
#include <set>

namespace Dojo::Dungeon
{
std::string Rate(double value)
{
    if (!std::isfinite(value) || value < 0.0 || value > 1e12)
        return "invalid";
    uint64_t const hundredths = static_cast<uint64_t>(std::llround(value * 100.0));
    std::string fraction = std::to_string(hundredths % 100);
    if (fraction.size() < 2)
        fraction.insert(0, 1, '0');
    return std::to_string(hundredths / 100) + "." + fraction;
}

std::string Bit(bool on) { return on ? "1" : "0"; }

uint32_t WholeSeconds(uint64_t ms) { return static_cast<uint32_t>((ms + 999) / 1000); }

bool OthersRemain(std::vector<Present> const& present, uint64_t leaving)
{
    return std::any_of(present.begin(), present.end(),
                       [leaving](Present const& p) { return p.guid != leaving && p.inWorld; });
}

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
    constexpr std::size_t TokenMax = 64;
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
    std::optional<uint64_t> const ms = KillMs();
    return ms && *ms <= QuickKillLimitMs;
}

bool QuickKill::SampleDue(uint64_t nowMs) const
{
    return killed && nowMs >= *killed + QuickSampleMs;
}

std::optional<uint64_t> QuickKill::KillMs() const
{
    if (!engaged || !killed || *killed < *engaged)
        return std::nullopt;
    return *killed - *engaged;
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

std::string_view KillFailure(KillMoment const& moment)
{
    if (!moment.bossInFight)
        return "boss_left_before_kill";
    return moment.missing.empty() ? std::string_view() : "aura_not_landed";
}
}  // namespace Dojo::Dungeon
