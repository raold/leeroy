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

nlohmann::json EngagedFacts(std::vector<Engager> engaged, std::vector<Watcher> const& watchers)
{
    std::sort(engaged.begin(), engaged.end(), [](Engager const& a, Engager const& b) {
        if (a.distance < b.distance)
            return true;
        if (b.distance < a.distance)
            return false;
        return a.guid < b.guid;
    });
    nlohmann::json out = nlohmann::json::array();
    for (Engager const& e : engaged)
    {
        bool const watcher = std::any_of(watchers.begin(), watchers.end(),
                                         [&](Watcher const& w) { return w.guid != 0 && w.guid == e.guid; });
        out.push_back(nlohmann::json{ { "entry", e.entry }, { "guid", e.guid }, { "distance", e.distance },
                                      { "aggro", e.aggro }, { "in_los", e.inLos }, { "watcher", watcher } });
    }
    return out;
}

bool LuckyLate(uint32_t waitedMs)
{
    return waitedMs >= LuckyWaitMs;
}

std::vector<Spot> GridProbes(Spot centre, float radius)
{
    return { centre,
             { centre.x - radius, centre.y - radius, centre.z },
             { centre.x - radius, centre.y + radius, centre.z },
             { centre.x + radius, centre.y - radius, centre.z },
             { centre.x + radius, centre.y + radius, centre.z } };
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

PullMove NextPullMove(uint64_t ms, bool stepped, bool pressing)
{
    if (pressing)
        return PullMove::Swing;
    if (ms >= ForceAfterMs)
        return PullMove::Press;
    return ms >= StepAfterMs && !stepped ? PullMove::Step : PullMove::Wait;
}

std::string_view PullAnswer(bool engaged, bool stepped, bool pressed)
{
    if (!engaged)
        return "none";
    return pressed ? "press" : stepped ? "step" : "standing";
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

bool AttackableAtDeath(bool read, bool reading, bool now)
{
    return now && (!read || reading);
}

DeathReads ReadDeath(Kind kind, bool tested, bool attackable, bool beautyIn, Dungeon::FixtureDeath const& death)
{
    switch (kind)
    {
        case Kind::Wipe:
        case Kind::Restart:
            if (death.by == Brc::Id::Obsidius)
                return DeathReads::Fought;
            return tested && !attackable && death.by == Brc::Id::Warden ? DeathReads::Locked : DeathReads::Nothing;
        case Kind::Puppy:
            if (!tested)
                return DeathReads::Nothing;
            if (beautyIn || death.by == BeautyEntry)
                return DeathReads::BeautyCame;
            return death.by == Brc::Id::PupLucky ? DeathReads::Answered : DeathReads::Nothing;
        default:
            return DeathReads::Nothing;
    }
}

bool TestBegun(Kind kind, bool wiped, uint32_t pulls)
{
    switch (kind)
    {
        case Kind::Wipe: return wiped;
        case Kind::Restart: return true;
        case Kind::Puppy: return pulls > 0;
        default: return false;
    }
}

bool StagedWait::Over(uint64_t ms)
{
    return ms >= SettleMs && ++_ticks >= SettleTicks;
}

bool NoSpotReadsLocked(Kind kind, uint32_t livingWardens, bool obsidiusAlive)
{
    return kind == Kind::Restart && (livingWardens > 0 || !obsidiusAlive);
}

bool EndingWritesLine(Kind kind, bool tested, bool beautyIn, bool locked, std::string_view failure)
{
    bool const failSeen = kind == Kind::Puppy ? beautyIn : (kind == Kind::Wipe || kind == Kind::Restart) && locked;
    return failSeen || FailureWritesLine(kind, tested, failure);
}

bool FailureWritesLine(Kind kind, bool tested, std::string_view failure)
{
    if (!tested)
        return false;
    switch (kind)
    {
        case Kind::Wipe:
            return failure == "obsidius_not_back" || failure == "obsidius_missing";
        case Kind::Restart:
            return failure == "obsidius_missing";
        case Kind::Puppy:
            return failure == "lucky_not_home" || failure == "lucky_missing" || failure == "puppy_pull2_unanswered";
        default:
            return false;
    }
}
}  // namespace Dojo::BrcStim
