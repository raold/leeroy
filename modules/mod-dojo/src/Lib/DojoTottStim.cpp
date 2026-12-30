// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTottStim.h"

#include <algorithm>
#include <cmath>
#include <iterator>
#include <limits>
#include <utility>

namespace Dojo::TottStim
{
namespace
{
using Dungeon::InstanceId;
using Dungeon::ValidToken;
using Dungeon::Words;

constexpr Kind Kinds[] = { Kind::Wipe,    Kind::QuickKill,    Kind::Elevator, Kind::RestartPrep,
                           Kind::Restart, Kind::SentriesPrep, Kind::Sentries };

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

bool Within(Point a, Point b, float yards)
{
    double const dx = double(a.x) - b.x, dy = double(a.y) - b.y, dz = double(a.z) - b.z;
    return dx * dx + dy * dy + dz * dz <= double(yards) * yards;
}
}  // namespace

char const* KindName(Kind kind)
{
    switch (kind)
    {
        case Kind::Wipe: return "wipe";
        case Kind::QuickKill: return "quickkill";
        case Kind::Elevator: return "elevator";
        case Kind::RestartPrep: return "restart-prep";
        case Kind::Restart: return "restart";
        case Kind::SentriesPrep: return "sentries-prep";
        case Kind::Sentries: return "sentries";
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
    bool const takesInstance = *kind == Kind::Restart || *kind == Kind::Sentries;
    bool const takesOne = *kind == Kind::QuickKill || takesInstance;
    if (words.size() != (takesOne ? 3u : 2u))
        return Refuse("invalid_arguments");

    Start start;
    start.kind = *kind;
    start.token = std::string(words[1]);
    if (*kind == Kind::QuickKill)
    {
        std::optional<Tott::Boss> const boss = Tott::BossFromName(words[2]);
        if (!boss)
            return Refuse("unknown_boss");
        start.boss = *boss;
    }
    else if (takesInstance)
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

std::vector<Pool> ExitPools(std::vector<Pool> const& hazards)
{
    std::vector<Pool> pools;
    std::copy_if(hazards.begin(), hazards.end(), std::back_inserter(pools),
                 [](Pool const& pool) { return pool.radius < ScanYards; });
    return pools;
}

std::array<float, 3> ExitRings(std::vector<Pool> const& pools)
{
    float reach = 0.0f;
    for (Pool const& pool : pools)
        reach = std::max(reach, pool.radius);
    reach += PoolMargin;
    return { { reach + 2.0f, reach + 8.0f, reach + 14.0f } };
}

std::optional<float> PulseReach(std::vector<float> const& radii)
{
    float reach = 0.0f;
    for (float radius : radii)
        reach = std::max(reach, radius);
    if (reach <= 0.0f)
        return std::nullopt;
    return reach;
}

char const* SappersCallName(SappersCall call)
{
    switch (call)
    {
        case SappersCall::Wait: return "wait";
        case SappersCall::Blight: return "blight";
        case SappersCall::Fallback: return "fallback";
    }
    return "";
}

SappersCall SappersDue(bool ozumatBlight, uint64_t sinceAllUpMs)
{
    if (ozumatBlight)
        return SappersCall::Blight;
    return sinceAllUpMs >= BlightWaitMs ? SappersCall::Fallback : SappersCall::Wait;
}

uint32_t GossipBackMs(uint64_t wipedMs, std::optional<uint64_t> backMs, uint64_t nowMs)
{
    uint64_t const end = backMs.value_or(nowMs);
    return end > wipedMs ? Ms(end - wipedMs) : 0;
}

bool GossipWaitOver(uint64_t wipedMs, uint64_t nowMs) { return nowMs >= wipedMs + GossipWaitMs; }

std::string_view WipeFailure(bool phase2Reached) { return phase2Reached ? std::string_view() : "phase2_not_reached"; }

PhaseTwo PhaseTwoAgain(bool ozumatAlive, uint64_t sinceStartMs, bool leftOver)
{
    if (leftOver || (ozumatAlive && sinceStartMs < PhaseTwoMinMs))
        return PhaseTwo::Missed;
    if (ozumatAlive)
        return PhaseTwo::Reached;
    return sinceStartMs >= PhaseTwoWaitMs ? PhaseTwo::Missed : PhaseTwo::Wait;
}

bool GossipSettled(uint64_t sinceLoadMs, uint32_t ticksSinceLoad)
{
    return sinceLoadMs >= GossipSettleMs && ticksSinceLoad >= GossipSettleTicks;
}

std::string_view StartHeldFailure(bool inProgress, bool fixtureAlive)
{
    return !inProgress && fixtureAlive ? "neptulon_reset_after_start" : std::string_view();
}

char const* EncounterStateName(uint32_t state)
{
    static constexpr std::array<char const*, 6> Names = {
        "not_started", "in_progress", "fail", "done", "special", "to_be_decided" };
    return state < Names.size() ? Names[state] : "unknown";
}

bool ReleaseGivenUp(uint64_t sinceBlowMs, uint32_t ticksSinceBlow)
{
    return sinceBlowMs >= ReleaseWaitMs && ticksSinceBlow >= ReleaseWaitTicks;
}

std::string_view ReleaseFailure(ReleaseMoment const& moment)
{
    bool const lost = moment.ghurshaPresent && moment.ghurshaUnselectable && moment.erunakAlive &&
        !moment.erunakEvading && moment.blowLanded;
    return lost ? "erunak_release_lost" : "ghursha_not_released";
}

std::string_view UlthokTriggerFailure(bool inTrigger)
{
    return inTrigger ? std::string_view() : "ulthok_trigger_not_entered";
}

bool FightBegan(FixtureDeath const& /*death*/) { return false; }

std::string FixtureDied(FixtureDeath const& /*death*/) { return {}; }

std::vector<uint8_t> OpenLockCast(uint8_t castCount, uint32_t spell, uint64_t gameObjectGuid)
{
    std::vector<uint8_t> body{ castCount };
    for (int shift = 0; shift < 32; shift += 8)
        body.push_back(uint8_t(spell >> shift));
    body.push_back(0);  // cast flags
    for (int shift = 0; shift < 32; shift += 8)
        body.push_back(uint8_t(TargetGameObject >> shift));
    std::size_t const mask = body.size();
    body.push_back(0);
    for (int i = 0; i < 8; ++i)
        if (uint8_t const part = uint8_t(gameObjectGuid >> (8 * i)))
        {
            body[mask] = uint8_t(body[mask] | (1u << i));
            body.push_back(part);
        }
    return body;
}

DefenseWait DefenseWaitState(uint32_t progress, uint64_t sinceCastMs)
{
    if (progress == Tott::Id::DefenseSystemUsed)
        return DefenseWait::Used;
    return sinceCastMs < DefenseWaitMs ? DefenseWait::Wait : DefenseWait::NotUsed;
}

char const* DestinationName(Destination to)
{
    switch (to)
    {
        case Destination::Trigger: return "trigger";
        case Destination::Leader: return "leader";
        case Destination::Other: return "other";
    }
    return "";
}

Destination DestinationOf(Point to, Point triggerTarget, Point leader)
{
    if (Within(to, triggerTarget, TargetYards))
        return Destination::Trigger;
    return Within(to, leader, LeaderYards) ? Destination::Leader : Destination::Other;
}

float Yards(Point a, Point b)
{
    double const dx = double(a.x) - b.x, dy = double(a.y) - b.y, dz = double(a.z) - b.z;
    return static_cast<float>(std::sqrt(dx * dx + dy * dy + dz * dz));
}

char const* MoverName(Mover mover)
{
    switch (mover)
    {
        case Mover::None: return "none";
        case Mover::FarFollow: return "far-follow";
        case Mover::TriggerWalk: return "trigger-walk";
        case Mover::TriggerTeleport: return "trigger-teleport";
        case Mover::Other: return "other";
    }
    return "";
}

ElevatorWatch::ElevatorWatch(std::vector<uint64_t> guids)
{
    for (uint64_t guid : guids)
    {
        Member member;
        member.guid = guid;
        members.push_back(member);
    }
}

ElevatorWatch::Member* ElevatorWatch::Find(uint64_t member)
{
    auto const it =
        std::find_if(members.begin(), members.end(), [member](Member const& m) { return m.guid == member; });
    return it == members.end() ? nullptr : &*it;
}

void ElevatorWatch::LeaderUp(uint64_t nowMs)
{
    if (!leaderUp)
        leaderUp = nowMs;
}

void ElevatorWatch::Outside(uint64_t member)
{
    Member* m = leaderUp ? Find(member) : nullptr;
    if (m && !m->up)
        m->outside = true;
}

void ElevatorWatch::Teleported(uint64_t member, Destination to)
{
    Member* m = Find(member);
    if (m && !m->up)
    {
        m->to = to;
        m->targetYards.reset();
        m->leaderYards.reset();
    }
}

void ElevatorWatch::Teleported(uint64_t member, Point to, Point triggerTarget, Point leader)
{
    Member* m = Find(member);
    if (!m || m->up)
        return;
    m->to = DestinationOf(to, triggerTarget, leader);
    m->targetYards = Yards(to, triggerTarget);
    m->leaderYards = Yards(to, leader);
}

void ElevatorWatch::Upstairs(uint64_t member, uint64_t nowMs)
{
    Member* m = leaderUp ? Find(member) : nullptr;
    if (m && !m->up)
        m->up = std::max(nowMs, leaderUp.value_or(nowMs));
}

bool ElevatorWatch::Done(uint64_t nowMs) const
{
    if (!leaderUp)
        return false;
    return Reached() == Members() || nowMs >= *leaderUp + ElevatorWatchMs;
}

uint32_t ElevatorWatch::Members() const { return static_cast<uint32_t>(members.size()); }

uint32_t ElevatorWatch::Reached() const
{
    auto const up = [](Member const& m) { return m.up.has_value(); };
    return static_cast<uint32_t>(std::count_if(members.begin(), members.end(), up));
}

uint32_t ElevatorWatch::SlowestMs() const
{
    uint64_t const from = leaderUp.value_or(0);
    uint64_t slowest = 0;
    for (Member const& m : members)
        if (m.up)
            slowest = std::max(slowest, m.up.value_or(from) - from);
    return Ms(slowest);
}

std::vector<ElevatorWatch::Fact> ElevatorWatch::Facts() const
{
    uint64_t const from = leaderUp.value_or(0);
    std::vector<Fact> facts;
    for (Member const& m : members)
    {
        Fact fact;
        fact.member = m.guid;
        fact.to = m.to;
        fact.targetYards = m.targetYards;
        fact.leaderYards = m.leaderYards;
        fact.outside = m.outside;
        if (m.up)
        {
            fact.afterMs = Ms(m.up.value_or(from) - from);
            if (m.to == Destination::Leader)
                fact.mover = Mover::FarFollow;
            else if (m.to == Destination::Trigger)
                fact.mover = m.outside ? Mover::TriggerWalk : Mover::TriggerTeleport;
            else
                fact.mover = Mover::Other;
        }
        facts.push_back(fact);
    }
    return facts;
}

bool Upstairs(float z, float topZ)
{
    return topZ - z <= FloorGapYards;
}

std::string_view ElevatorFailure(uint32_t members, bool inTrigger)
{
    if (members == 0)
        return "no_party";
    return inTrigger ? std::string_view() : "elevator_trigger_not_entered";
}

PartyLogout PartyLogoutState(bool anyOnline, uint64_t sinceLoginMs, uint64_t sinceLogoutMs)
{
    if (sinceLoginMs < PartyLoginMs)
        return PartyLogout::Wait;
    if (!anyOnline)
        return PartyLogout::Done;
    uint64_t const waited = std::min(sinceLogoutMs, sinceLoginMs - PartyLoginMs);
    return waited >= PartyLogoutMs ? PartyLogout::Failed : PartyLogout::Wait;
}

PartyStep PartyStepOf(bool inWorld, bool teleporting, bool home, bool bound)
{
    if (!inWorld || teleporting)
        return PartyStep::Skip;
    if (!home)
        return PartyStep::Home;
    return bound ? PartyStep::UnbindAndLogout : PartyStep::Logout;
}
}  // namespace Dojo::TottStim
