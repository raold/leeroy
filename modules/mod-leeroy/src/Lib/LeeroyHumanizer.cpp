// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyHumanizer.h"

#include <algorithm>
#include <cmath>

namespace Leeroy::Humanizer
{
namespace
{
constexpr double kPi = 3.14159265358979323846;
constexpr double kTwoPi = 2.0 * kPi;

double Radians(double degrees) { return degrees * kPi / 180.0; }

float Distance2d(HazardPoint a, HazardPoint b) { return std::hypot(a.x - b.x, a.y - b.y); }

// The signed difference a - b, in (-pi, pi].
double AngleBetween(double a, double b)
{
    double d = std::remainder(a - b, kTwoPi);
    if (d <= -kPi)
        d += kTwoPi;
    return d;
}

double Offset(double sd, Rng& rng) { return std::clamp(sd * rng.Normal(), -2.0 * sd, 2.0 * sd); }
}

std::uint64_t Rng::Next()
{
    std::uint64_t z = (_state += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

double Rng::Uniform()
{
    return (static_cast<double>(Next() >> 11) + 0.5) * (1.0 / 9007199254740992.0);
}

double Rng::Uniform(double lo, double hi) { return lo + (hi - lo) * Uniform(); }

double Rng::Normal()
{
    double const u = Uniform();
    double const v = Uniform();
    return std::sqrt(-2.0 * std::log(u)) * std::cos(kTwoPi * v);
}

double Rng::Exponential(double mean) { return mean > 0 ? -mean * std::log(Uniform()) : 0.0; }

std::uint64_t MemberSeed(std::uint32_t guid, std::uint64_t salt)
{
    Rng mix(salt ^ (static_cast<std::uint64_t>(guid) * 0xD1B54A32D192ED03ull));
    return mix.Next();
}

std::uint64_t SaltFor(std::uint32_t value)
{
    if (!value)
        return kSalt;
    Rng mix(kSalt ^ (static_cast<std::uint64_t>(value) * 0x9E3779B97F4A7C15ull));
    return mix.Next();
}

Traits DrawTraits(Rng& rng)
{
    Traits traits;
    traits.spaceU = rng.Uniform();
    traits.urgentOffsetS = Offset(kUrgent.memberSd, rng);
    traits.normalOffsetS = Offset(kNormal.memberSd, rng);
    return traits;
}

float SpaceRadius(Role role, double spaceU)
{
    double const u = std::clamp(spaceU, 0.0, 1.0);
    switch (role)
    {
        case Role::Tank:
            return 0.0f;
        case Role::Melee:
            return static_cast<float>(1.0 + 1.0 * u);
        case Role::Healer:
        case Role::Ranged:
            return static_cast<float>(2.5 + 1.5 * u);
    }
    return 0.0f;
}

std::uint32_t DrawDelayMs(DelayClass const& delay, double memberOffsetS, Rng& rng)
{
    // The normal part, then the tail: two statements, since the order of two draws within one expression is
    // unspecified and a compiler may pick either per inlined copy, which would break a seed's stream.
    double const normal = rng.Normal();
    double const tail = rng.Exponential(delay.tau);
    double const s = delay.mu + memberOffsetS + delay.sigma * normal + tail;
    return static_cast<std::uint32_t>(std::lround(std::clamp(s, delay.minS, delay.maxS) * 1000.0));
}

std::uint32_t DelayWithin(std::uint32_t sampledMs, std::uint64_t nowMs, std::optional<std::uint64_t> deadlineMs,
    std::uint32_t travelMs)
{
    if (!deadlineMs || !sampledMs)
        return sampledMs;
    return nowMs + sampledMs + travelMs + kDeadlineMarginMs <= *deadlineMs ? sampledMs : 0;
}

bool HoldUntil(std::uint64_t nowMs, std::uint64_t respondAtMs, std::optional<std::uint64_t> deadlineMs,
    std::uint32_t travelMs)
{
    if (nowMs >= respondAtMs)
        return false;
    return !deadlineMs || respondAtMs + travelMs + kDeadlineMarginMs <= *deadlineMs;
}

std::uint32_t TravelMs(float yards, float runSpeed)
{
    if (!(yards > 0.0f) || !(runSpeed > 0.1f))
        return 0;
    return static_cast<std::uint32_t>(std::ceil(static_cast<double>(yards) / runSpeed * 1000.0));
}

std::optional<std::uint32_t> AuraAgeMs(std::int32_t maxDurationMs, std::int32_t durationMs)
{
    if (maxDurationMs <= 0 || durationMs < 0 || durationMs > maxDurationMs)
        return std::nullopt;
    return static_cast<std::uint32_t>(maxDurationMs - durationMs);
}

std::uint32_t StampAgeMs(std::uint32_t stampMs, std::uint32_t clockMs) { return clockMs - stampMs; }

std::optional<std::uint64_t> ExposureOnset(std::span<HazardAge const> ages, std::optional<std::uint64_t> clearMs)
{
    std::optional<std::uint64_t> onset;
    for (HazardAge const& age : ages)
        if (age.onsetMs && !(clearMs && *clearMs >= age.knownMs))
            onset = onset ? std::min(*onset, *age.onsetMs) : *age.onsetMs;
    return onset;
}

UrgentWait UrgentWaitFor(std::uint32_t sampledMs, std::uint64_t nowMs, std::optional<std::uint64_t> onsetMs,
    std::optional<std::uint64_t> deadlineMs, std::uint32_t travelMs)
{
    std::uint64_t const spent = onsetMs && *onsetMs < nowMs ? nowMs - *onsetMs : 0;
    if (spent >= sampledMs)
        return {0, UrgentOutcome::Absorbed};
    std::uint32_t const wait =
        DelayWithin(static_cast<std::uint32_t>(sampledMs - spent), nowMs, deadlineMs, travelMs);
    return {wait, wait ? UrgentOutcome::Waits : UrgentOutcome::Skipped};
}

bool InterruptForHold(std::uint64_t nowMs, Hold const& hold, std::uint32_t castMs, std::uint32_t remainingMs)
{
    if (!remainingMs)
        return false;
    std::uint64_t const elapsed = castMs > remainingMs ? castMs - remainingMs : 0;
    std::uint64_t const began = nowMs > elapsed ? nowMs - elapsed : 0;
    return began + kHoldCastSlackMs >= hold.startMs && began < hold.respondAtMs
        && nowMs + remainingMs > hold.respondAtMs;
}

bool FollowHolds(FollowGate& gate, bool walking, bool away, std::uint64_t nowMs, double memberOffsetS, Rng& rng,
    std::uint32_t* drawnMs)
{
    if (!away)
    {
        gate = FollowGate{}; // arrived, or nothing to follow: the next start from rest is a new one
        return false;
    }
    if (walking)
    {
        gate.armed = true; // under way already: a short stop on the way is no start from rest
        gate.released = true;
        return false;
    }
    if (!gate.armed)
    {
        std::uint32_t const drawn = DrawDelayMs(kNormal, memberOffsetS, rng);
        gate.armed = true;
        gate.released = false;
        gate.respondAtMs = nowMs + drawn;
        if (drawnMs)
            *drawnMs = drawn;
    }
    if (gate.released)
        return false;
    if (nowMs < gate.respondAtMs)
        return true;
    gate.released = true;
    return false;
}

bool Crowded(HazardPoint spot, std::span<HazardPoint const> others, float r)
{
    if (!(r > 0.0f))
        return false;
    return std::any_of(others.begin(), others.end(), [&](HazardPoint const& other)
        { return std::fabs(other.z - spot.z) <= Guild::kHazardHeightYards && Distance2d(spot, other) < r; });
}

HazardPoint TurnAround(HazardPoint anchor, HazardPoint spot, double radians)
{
    double const c = std::cos(radians);
    double const s = std::sin(radians);
    double const dx = spot.x - anchor.x;
    double const dy = spot.y - anchor.y;
    return {static_cast<float>(anchor.x + dx * c - dy * s), static_cast<float>(anchor.y + dx * s + dy * c), spot.z};
}

SpaceResult SpaceOrder(std::vector<HazardPoint>& candidates, HazardPoint from, std::optional<HazardPoint> toward,
    std::optional<HazardPoint> leaving, std::span<HazardPoint const> others, float r, Rng& rng,
    SpotCheck const& keeps)
{
    if (!(r > 0.0f) || candidates.empty() || !Crowded(candidates.front(), others, r))
        return SpaceResult::Kept;
    HazardPoint const first = candidates.front();
    float const fromLimit = Distance2d(from, first) + kSpaceSlackYards;
    float const towardLimit = toward ? Distance2d(*toward, first) + kSpaceSlackYards : 0.0f;
    float const leavingLimit = leaving ? Distance2d(*leaving, first) + kSpaceTieYards : 0.0f;
    std::size_t front = 0;
    for (std::size_t i = 1; i < candidates.size(); ++i)
    {
        HazardPoint const& c = candidates[i];
        if (Crowded(c, others, r) || Distance2d(from, c) > fromLimit
            || (toward && Distance2d(*toward, c) > towardLimit)
            || (leaving && Distance2d(*leaving, c) > leavingLimit))
            continue;
        // Stable: the uncrowded keep their order in front, the crowded theirs behind.
        auto const at = candidates.begin() + static_cast<std::ptrdiff_t>(i);
        std::rotate(candidates.begin() + static_cast<std::ptrdiff_t>(front), at, at + 1);
        ++front;
    }
    if (front)
        return SpaceResult::Reordered;
    double const size = Radians(rng.Uniform(kSpaceTurnMinDeg, kSpaceTurnMaxDeg)); // then its side: one draw each
    double const turn = size * (rng.Uniform() < 0.5 ? -1.0 : 1.0);
    if (leaving)
        return SpaceResult::Crowded; // drawn all the same: the member's later draws do not move with the rule
    for (double const way : {turn, -turn})
    {
        HazardPoint const turned = TurnAround(from, first, way);
        if (!Crowded(turned, others, r) && (!keeps || keeps(turned)))
        {
            candidates.insert(candidates.begin(), turned);
            return SpaceResult::Rotated;
        }
    }
    return SpaceResult::Crowded;
}

bool FacingDue(FacingClock& clock, bool eligible, std::uint32_t dtMs, double ratePerS, Rng& rng)
{
    if (!(ratePerS > 0.0))
        return false;
    if (!clock.armed)
    {
        clock.leftS = rng.Exponential(1.0 / ratePerS);
        clock.armed = true;
    }
    if (!eligible)
        return false;
    clock.leftS -= dtMs / 1000.0;
    if (clock.leftS > 0.0)
        return false;
    clock.leftS += rng.Exponential(1.0 / ratePerS); // the overshoot carries over: the rate stays exact
    return true;
}

double DrawFacingTurn(Rng& rng)
{
    double const degrees = std::clamp(std::exp(std::log(kFacingMedianDeg) + kFacingSigma * rng.Normal()),
        kFacingMinDeg, kFacingMaxDeg);
    return Radians(degrees) * (rng.Uniform() < 0.5 ? -1.0 : 1.0);
}

float NudgedFacing(float current, double turn, std::optional<float> towardTarget, double capRad)
{
    double o = static_cast<double>(current) + turn;
    if (towardTarget)
        o = *towardTarget + std::clamp(AngleBetween(o, *towardTarget), -capRad, capRad);
    o = std::fmod(o, kTwoPi);
    if (o < 0.0)
        o += kTwoPi;
    return static_cast<float>(o >= kTwoPi ? 0.0 : o);
}

bool FacingAllowed(FacingFacts const& facts)
{
    return facts.alive && facts.standing && !facts.casting && !facts.seated && !facts.controlled && !facts.carried
        && !facts.hazard && !(facts.combat && facts.tank);
}

std::string FormatMinute(MinuteLine const& line)
{
    std::string out = "humanizer_minute";
    auto field = [&out](char const* key, std::uint64_t value)
    {
        out += ' ';
        out += key;
        out += '=';
        out += std::to_string(value);
    };
    Minute const& m = line.minute;
    field("on", line.on);
    field("space", line.space);
    field("delay", line.delay);
    field("facing", line.facing);
    field("members", line.members);
    field("samples", m.samples);
    field("within1", m.within1);
    field("exact", m.exact);
    field("moving", m.moving);
    field("standing", m.standing);
    field("defined", m.defined);
    field("starts", m.starts);
    field("herd_milli", m.herdMilli);
    field("facing_turns", m.facingTurns);
    field("nudges", line.nudges);
    field("in_hazard", m.inHazard);
    field("urgent_delays", line.urgentDelays);
    field("urgent_skipped", line.urgentSkipped);
    field("urgent_ms", line.urgentMs);
    field("cast_interrupts", line.castInterrupts);
    field("follow_delays", line.followDelays);
    field("follow_ms", line.followMs);
    field("spaced", line.spaced);
    field("rotated", line.rotated);
    field("crowded", line.crowded);
    field("world_us", (line.worldNs + 500) / 1000);
    field("window_ms", line.windowMs);
    field("urgent_absorbed", line.urgentAbsorbed);
    return out;
}

void SampleSecond(std::span<Pose const> poses, std::span<Track> tracks, Minute& minute,
    std::vector<std::uint8_t>& scratch)
{
    constexpr std::uint8_t kDefined = 1, kStart = 2, kSeen = 4;
    std::size_t const n = std::min(poses.size(), tracks.size());
    scratch.assign(n, 0);
    double const turnRad = Radians(kTurnDeg);
    for (std::size_t i = 0; i < n; ++i)
    {
        Pose const& p = poses[i];
        Track& t = tracks[i];
        bool const sampled = p.counted && p.alive;
        if (p.alive && t.known)
        {
            float const step = std::hypot(p.x - t.x, p.y - t.y);
            bool const moving = step > kMovingYards;
            if (sampled)
            {
                minute.moving += moving;
                if (step <= kStillYards)
                {
                    ++minute.standing;
                    minute.facingTurns += std::fabs(AngleBetween(p.o, t.o)) >= turnRad;
                }
                if (t.stepKnown)
                {
                    ++minute.defined;
                    scratch[i] |= kDefined;
                    if (moving && !t.lastMoving)
                    {
                        ++minute.starts;
                        scratch[i] |= kStart;
                    }
                }
            }
            t.stepKnown = true;
            t.lastMoving = moving;
        }
        else
        {
            t.stepKnown = false;
            t.lastMoving = false;
        }
        if (sampled)
        {
            ++minute.samples;
            minute.inHazard += p.hazard;
            bool within = false;
            bool exact = false;
            long const gx = std::lround(p.x * 10.0f);
            long const gy = std::lround(p.y * 10.0f);
            for (std::size_t j = 0; j < poses.size() && !(within && exact); ++j)
            {
                Pose const& q = poses[j];
                if (j == i || !q.alive || q.map != p.map || q.instance != p.instance)
                    continue;
                within = within || std::hypot(q.x - p.x, q.y - p.y) <= kNearYards;
                exact = exact || (std::lround(q.x * 10.0f) == gx && std::lround(q.y * 10.0f) == gy);
            }
            minute.within1 += within;
            minute.exact += exact;
        }
        t.known = p.alive;
        t.x = p.x;
        t.y = p.y;
        t.o = p.o;
    }
    // The herd, per instance: of the members with a defined step, the starts falling in the same second.
    for (std::size_t i = 0; i < n; ++i)
    {
        if (!(scratch[i] & kDefined) || (scratch[i] & kSeen))
            continue;
        std::uint64_t defined = 0;
        std::uint64_t starting = 0;
        for (std::size_t j = i; j < n; ++j)
            if ((scratch[j] & kDefined) && !(scratch[j] & kSeen) && poses[j].map == poses[i].map
                && poses[j].instance == poses[i].instance)
            {
                scratch[j] |= kSeen;
                ++defined;
                starting += (scratch[j] & kStart) ? 1 : 0;
            }
        if (starting > 1 && defined > 1)
            minute.herdMilli += starting * (starting - 1) * 1000 / (defined - 1);
    }
}
}
