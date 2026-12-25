// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTjsStim.h"

#include <algorithm>
#include <cmath>
#include <iterator>
#include <limits>
#include <utility>
#include <vector>

namespace Dojo::TjsStim
{
namespace
{
using Dungeon::InstanceId;
using Dungeon::ValidToken;
using Dungeon::WholeSeconds;
using Dungeon::Words;

constexpr Kind Kinds[] = { Kind::Wipe,        Kind::QuickKill, Kind::LorewalkerWipe, Kind::S7,
                           Kind::RestartPrep, Kind::Restart,   Kind::Figments,       Kind::Entrance };

Parsed Refuse(char const* why)
{
    Parsed parsed;
    parsed.refusal = why;
    return parsed;
}

uint32_t Ms(uint64_t ms)
{
    return static_cast<uint32_t>(std::min<uint64_t>(ms, std::numeric_limits<uint32_t>::max()));
}

// From `from` to the reading, or to now when it never came; past every bar if the clock went back (R4 reads long).
uint32_t Read(uint64_t fromMs, std::optional<uint64_t> atMs, uint64_t nowMs)
{
    uint64_t const end = atMs.value_or(nowMs);
    return end < fromMs ? std::numeric_limits<uint32_t>::max() : Ms(end - fromMs);
}

bool Over(uint64_t fromMs, uint64_t nowMs, uint64_t waitMs) { return nowMs >= fromMs && nowMs - fromMs >= waitMs; }

constexpr float Pi = 3.14159265f;
constexpr float Degree = Pi / 180.0f;
}  // namespace

char const* KindName(Kind kind)
{
    switch (kind)
    {
        case Kind::Wipe: return "wipe";
        case Kind::QuickKill: return "quickkill";
        case Kind::LorewalkerWipe: return "lorewalker-wipe";
        case Kind::S7: return "s7";
        case Kind::RestartPrep: return "restart-prep";
        case Kind::Restart: return "restart";
        case Kind::Figments: return "figments";
        case Kind::Entrance: return "entrance";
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
    bool const takesOne = *kind == Kind::QuickKill || *kind == Kind::LorewalkerWipe || *kind == Kind::S7 ||
                          *kind == Kind::Restart;
    if (words.size() != (takesOne ? 3u : 2u))
        return Refuse("invalid_arguments");

    Start start;
    start.kind = *kind;
    start.token = std::string(words[1]);
    switch (*kind)
    {
        case Kind::QuickKill:
        {
            std::optional<Tjs::Boss> const boss = Tjs::BossFromName(words[2]);
            if (!boss)
                return Refuse("unknown_boss");
            start.boss = *boss;
            break;
        }
        case Kind::LorewalkerWipe:
        {
            std::optional<Tjs::LorewalkerCase> const lorewalkerCase = Tjs::LorewalkerCaseFromName(words[2]);
            if (!lorewalkerCase)
                return Refuse("unknown_case");
            start.lorewalkerCase = *lorewalkerCase;
            break;
        }
        case Kind::S7:
            if (words[2] != "a" && words[2] != "b")
                return Refuse("unknown_part");
            start.part = words[2] == "a" ? S7Part::A : S7Part::B;
            break;
        case Kind::Restart:
        {
            std::optional<uint32_t> const instance = InstanceId(words[2]);
            if (!instance)
                return Refuse("invalid_instance");
            start.instance = *instance;
            break;
        }
        default:
            break;
    }
    Parsed parsed;
    parsed.start = std::move(start);
    return parsed;
}

uint32_t LiuBackMs(uint64_t wipedMs, std::optional<uint64_t> backMs, uint64_t nowMs)
{
    return Read(wipedMs, backMs, nowMs);
}

bool LiuBackWaitOver(uint64_t wipedMs, uint64_t nowMs) { return Over(wipedMs, nowMs, LiuBackWaitMs); }

std::string_view WipeFailure(bool phase3Reached) { return phase3Reached ? "" : "phase3_not_reached"; }

bool LiuIsBack(LiuHome const& liu)
{
    return liu.alive && !liu.evading && !liu.notSelectable && !liu.nonAttackable && liu.homeYards <= LiuHomeYards &&
           liu.notStarted;
}

std::string_view AfterLiuPhase3(Kind kind, Tjs::Boss boss)
{
    if (kind == Kind::Wipe)
        return "wipe";
    if (kind == Kind::QuickKill && boss == Tjs::Boss::Liu)
        return "kill";
    return "liu_beaten";
}

std::vector<Zone> HydroZones(Volleys const& v)
{
    std::vector<Zone> zones;
    for (Point const& trigger : v.triggers)
        zones.push_back({ trigger, BottomRadius });
    for (Point const& spot : v.sideSpots)
        zones.push_back({ spot, SideRadius });
    for (float facing : v.facings)
        for (uint32_t tick = 0; tick < PulseTicks; ++tick)
        {
            float const along = v.reach + PulseStep * float(tick);
            zones.push_back({ { v.mari.x + along * std::cos(facing), v.mari.y + along * std::sin(facing), v.mari.z },
                              PulseRadius });
        }
    return zones;
}

float Clearance(Point at, std::vector<Zone> const& zones)
{
    float clear = std::numeric_limits<float>::infinity();
    for (Zone const& zone : zones)
        clear = std::min(clear, std::hypot(at.x - zone.at.x, at.y - zone.at.y) - zone.radius - StandMargin);
    return clear;
}

std::vector<StandSpot> StandCandidates(float mariReach)
{
    std::vector<int> offsets{ 0 };
    for (int degrees = StandStepDegrees; degrees < 180; degrees += StandStepDegrees)
    {
        offsets.push_back(degrees);
        offsets.push_back(-degrees);
    }
    offsets.push_back(180);
    std::vector<StandSpot> out;
    float const nearest = mariReach + StandPastReach;
    for (int ring = 0; nearest + StandRingYards * float(ring) <= StandFarYards + 0.001f; ++ring)
        for (int offset : offsets)
            out.push_back({ offset, nearest + StandRingYards * float(ring) });
    return out;
}

std::optional<Stand> MariStand(Volleys const& v, float facing, Land const& land)
{
    if (v.triggers.empty())
        return std::nullopt;
    std::vector<Zone> const zones = HydroZones(v);
    std::optional<Stand> best;
    for (StandSpot const& c : StandCandidates(v.reach))
    {
        float const angle = facing + float(c.offsetDegrees) * Degree;
        Point const flat{ v.mari.x + c.distance * std::cos(angle), v.mari.y + c.distance * std::sin(angle), v.mari.z };
        std::optional<Point> const landed = land(flat);
        if (!landed)
            continue;
        float const clear = Clearance(*landed, zones);
        if (clear >= 0.0f && (!best || clear > best->clear))
            best = Stand{ c.offsetDegrees, c.distance, *landed, clear };
    }
    return best;
}

std::string_view MariLoss(bool pulled, bool fixtureAlive)
{
    if (!pulled)
        return "mari_no_pull";
    return fixtureAlive ? "mari_wiped" : "fixture_died";
}

std::string_view MomentFailure(Tjs::Boss boss)
{
    switch (boss)
    {
        case Tjs::Boss::Mari: return "burst_not_seen";
        case Tjs::Boss::Lorewalker: return "zao_not_corrupted";
        case Tjs::Boss::Liu: return "yulon_not_summoned";
        case Tjs::Boss::Sha: return "bounds_not_seen";
    }
    return "";
}

std::optional<std::size_t> NearestPool(Point at, std::vector<Pool> const& pools)
{
    std::optional<std::size_t> nearest;
    float best = 0.0f;
    for (std::size_t i = 0; i < pools.size(); ++i)
    {
        float const flat = std::hypot(pools[i].at.x - at.x, pools[i].at.y - at.y);
        if (nearest && flat >= best)
            continue;
        nearest = i;
        best = flat;
    }
    return nearest;
}

std::string_view PoolFailure(bool poolSeen, bool auraOn, uint64_t waitedMs)
{
    if (auraOn || waitedMs < QuickKillLimitMs)
        return "";
    return poolSeen ? "aura_not_landed" : "residue_pool_missing";
}

uint32_t ResetReadMs(uint64_t wipedMs, std::optional<uint64_t> backMs, uint64_t nowMs)
{
    return Read(wipedMs, backMs, nowMs);
}

bool DecayWaitOver(uint64_t diedMs, uint64_t nowMs) { return nowMs >= diedMs && nowMs - diedMs > ScrollDecayMs; }

uint32_t DeadSeconds(uint64_t ms) { return WholeSeconds(ms); }

std::string_view LorewalkerFailure(bool storyStarted, bool stateReached, bool scrollObjectLeft)
{
    if (!storyStarted)
        return "story_not_started";
    if (!stateReached)
        return "state_not_reached";
    return scrollObjectLeft ? "scroll_object_left" : "";
}

bool StacksStalled(uint64_t lastRiseMs, uint64_t nowMs) { return Over(lastRiseMs, nowMs, StacksStalledMs); }

uint32_t UltimateMs(uint64_t stack10Ms, std::optional<uint64_t> castMs, uint64_t nowMs)
{
    return Read(stack10Ms, castMs, nowMs);
}

bool IntensityDue(std::optional<uint64_t> firstBlowMs, uint64_t nowMs)
{
    return firstBlowMs && Over(*firstBlowMs, nowMs, IntensityReadMs);
}

void IntensityWatch::Blow(bool landed, bool inFight, uint64_t nowMs)
{
    if (!landed || !inFight)
        return;
    ++blows;
    if (!firstMs)
        firstMs = nowMs;
}

void IntensityWatch::Sample(bool on, bool inFight)
{
    seen = seen || on;
    left = left || (firstMs && !inFight);
}

std::optional<uint32_t> IntensityWatch::SinceFirstMs(uint64_t nowMs) const
{
    return firstMs ? std::optional<uint32_t>(Read(*firstMs, nowMs, nowMs)) : std::nullopt;
}

std::string_view IntensityWatch::StallFailure() const
{
    if (!blows)
        return "no_blow_landed";
    if (left)
        return "strife_left";
    return seen ? S7Failure(S7Part::A, true, true) : "";
}

std::string_view S7Failure(S7Part part, bool started, bool missing)
{
    if (part == S7Part::A)
        return !started ? "trial_not_started" : missing ? "stacks_stalled" : "";
    return !started ? "bounds_not_seen" : missing ? "no_figment" : "";
}

float MeleeRange(float fixtureReach, float foeReach)
{
    return std::max(fixtureReach + foeReach + 4.0f / 3.0f, NominalMeleeRange);
}

float MeleeNear(float fixtureReach, float foeReach) { return MeleeRange(fixtureReach, foeReach) - MeleeInside - foeReach; }

float MeleeAngle(float foeFacing, uint32_t placement) { return foeFacing + float(placement) * 2.0f * Pi / 3.0f; }

std::string_view MeleeFailure(uint32_t placements, bool reached)
{
    if (placements < MeleeTries)
        return "";
    return reached ? "strife_out_of_reach" : "melee_not_reached";
}

Arrival ArrivalOf(Point target, Point at, uint64_t sentMs, uint64_t nowMs)
{
    if (nowMs <= sentMs)
        return Arrival::Waiting;
    uint64_t const waited = nowMs - sentMs;
    if (waited > ArriveWaitMs)
        return Arrival::NotReached;
    if (std::hypot(at.x - target.x, at.y - target.y) <= ArriveYards)
        return Arrival::Arrived;
    return waited == ArriveWaitMs ? Arrival::NotReached : Arrival::Waiting;
}

std::string_view PrepFailure(uint32_t courtyardKills)
{
    return courtyardKills == CourtyardPrepKills ? "" : "count_not_saved";
}

bool CountLost(uint32_t killsSaved) { return killsSaved != CourtyardPrepKills; }

uint32_t LiuMs(uint64_t lastKillMs, std::optional<uint64_t> summonedMs, uint64_t nowMs)
{
    return Read(lastKillMs, summonedMs, nowMs);
}

std::string_view FigmentsFailure(bool secondBoundsSeen, bool killInTime, bool partyLost)
{
    if (!secondBoundsSeen)
        return "second_bounds_not_seen";
    if (!killInTime)
        return "kill_late";
    return partyLost ? "party_lost" : "";
}

std::string_view ReasonName(std::optional<BoundsReason> reason)
{
    if (!reason)
        return "na";
    switch (*reason)
    {
        case BoundsReason::Figments:
            return "figments";
        case BoundsReason::Expired:
            return "expired";
        case BoundsReason::Reset:
            return "reset";
        case BoundsReason::Early:
            return "early";
    }
    return "na";
}

BoundsEnd::Step BoundsEnd::Next(uint64_t nowMs, BoundsSeen const& seen)
{
    if (state == State::Settled || state == State::Gone)
        return Step::None;
    auto const enter = [this, nowMs](State next)
    {
        state = next;
        since = nowMs;
    };
    uint64_t const waited = nowMs - since;
    // A death settles only what was read against him before it: a wipe takes his Bounds off as well.
    if (seen.lost)
    {
        if (state == State::Last && waited > BoundsSoonMs)
        {
            backMs = static_cast<uint32_t>(waited);
            enter(State::Settled);
        }
        else if (state == State::Back && *backMs > BoundsSoonMs)
            enter(State::Settled);
        return Step::None;
    }
    // Before the figments are looked at: his evade takes them with the aura, and they would read as killed.
    if (seen.evaded || seen.expired)
    {
        reason = seen.evaded ? BoundsReason::Reset : BoundsReason::Expired;
        if (state == State::Last)
            backMs = static_cast<uint32_t>(waited);
        enter(State::Settled);
        return Step::None;
    }
    switch (state)
    {
        case State::Waiting:
            if (seen.auraUp)
            {
                enter(State::All);
                break;
            }
            [[fallthrough]];  // over before a tick saw it up
        case State::All:
        case State::One:
            if (!seen.auraUp && (seen.figmentsAlive || !seen.figmentsMade))
            {
                reason = BoundsReason::Early;
                enter(State::Settled);
            }
            else if (!seen.figmentsAlive)
            {
                otherHand = seen.figmentsMade > 0;
                held = true;
                enter(seen.auraUp ? State::Last : State::Gone);
            }
            else if (state == State::All && waited >= BoundsKillMs)
            {
                enter(State::One);
                return Step::KillAllButOne;
            }
            else if (state == State::One && waited >= BoundsHoldMs)
            {
                held = true;
                enter(State::Last);
                return Step::KillLast;
            }
            break;
        case State::Last:
            if (seen.auraUp && waited < BoundsBackMs)
                break;
            if (otherHand && !seen.auraUp && waited <= BoundsSoonMs)
            {
                enter(State::Gone);
                break;
            }
            backMs = static_cast<uint32_t>(waited);
            if (!seen.auraUp)
                reason = seen.figmentsMade ? BoundsReason::Figments : BoundsReason::Early;
            enter(seen.auraUp ? State::Settled : State::Back);
            break;
        case State::Back:
            if (waited > BoundsFightMs)
                enter(State::Settled);
            break;
        case State::Settled:
        case State::Gone:
            break;
    }
    if (seen.fought && state == State::Back)
    {
        fightsMs = static_cast<uint32_t>(nowMs - since);
        enter(State::Settled);
    }
    return Step::None;
}

void BoundsFigments::Cast(uint32_t living)
{
    livingAtCast = living;
    made = 0;
}

void BoundsFigments::Up() { ++count; }

void BoundsFigments::Figment(uint64_t guid)
{
    if (seen.insert(guid).second)
        ++made;
}

bool InsideRoom(Point at, Point door, Point home)
{
    float const dx = home.x - door.x, dy = home.y - door.y;
    float const length = std::hypot(dx, dy);
    if (length <= 0.0f)
        return false;
    float const past = ((at.x - door.x) * dx + (at.y - door.y) * dy) / length;
    return past >= DoorInsideYards && Yards(at, home) <= ShaLeashYards;
}

std::string_view RoomFailure(uint32_t outside, bool doorShut)
{
    if (outside > 0)
        return "party_outside_room";
    return doorShut ? "" : "sha_door_open";
}

void TouchCount::Application(uint32_t holders)
{
    ++applications;
    Sample(holders);
}

void TouchCount::Sample(uint32_t holders) { holdersMax = std::max(holdersMax, holders); }

bool StayedPut(Point from, Point now) { return Yards(from, now) <= StayYards; }

std::optional<PathSpot> AlongPath(std::vector<Point> const& path, float yards)
{
    if (path.size() < 2)
        return std::nullopt;
    PathSpot spot;
    spot.at = path.back();
    for (std::size_t i = 1; i < path.size(); ++i)
    {
        Point const& a = path[i - 1];
        Point const& b = path[i];
        float const leg = Yards(a, b);
        if (leg <= 0.0f)
            continue;
        if (spot.walked + leg >= yards)
        {
            float const t = (yards - spot.walked) / leg;
            spot.at = Point{ a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, a.z + (b.z - a.z) * t };
            spot.walked = yards;
            break;
        }
        spot.walked += leg;
    }
    spot.straight = Yards(path.front(), spot.at);
    return spot;
}

std::string_view EntranceFailure(bool triggersFound, uint32_t members)
{
    if (!triggersFound)
        return "trigger_missing";
    return members == 0 ? "no_party" : "";
}
}  // namespace Dojo::TjsStim
