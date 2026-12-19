// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_HUMANIZER_H
#define MOD_LEEROY_HUMANIZER_H

#include "LeeroyHazardPolicy.h"

#include <cstddef>
#include <cstdint>
#include <functional>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

// The humanizer (Leeroy.Humanizer.*): small departures from the bots' machine precision, fitted to the owner's own
// movement (his tap and the training ground's tracks, 2026-12-12). Three knobs:
// - H1 personal space: where the hazard exit, a follow spot moved off a hazard or the mechanic responder picks a spot
//   for a member, a spot outside every other member's personal space (its position and the spot it is walking to)
//   comes first; the spot still passes every check the job runs, and a bot leaving an area it stands in never gets a
//   farther or a turned one.
// - H2 two reaction delays, drawn once per answer from ex-Gaussians: urgent (a hazard exit, a mechanic spot) and
//   normal (a follow start from rest). An urgent draw runs from the exposure's onset where the job knows it, and a
//   mechanic's delay never outlasts its deadline.
// - H3 standing facing nudges: a Poisson clock over the seconds a member stands free, turning it by a draw from his
//   own standing turns, never away from a target it must face.
// Skill profiles set how each member's draws sit within those knobs (Profile).
// Pure: draws, clocks, the spacing order, the profiles and the counters. Guild/HumanizerJob.cpp and the hazard and
// mechanic jobs apply them.
namespace Leeroy::Humanizer
{
using Guild::HazardPoint;

// A small seeded generator (splitmix64): one stream per member, so a run with the same members repeats itself.
class Rng
{
public:
    explicit Rng(std::uint64_t seed = 0) : _state(seed) { }
    std::uint64_t Next();
    double Uniform();                    // in (0, 1)
    double Uniform(double lo, double hi);
    double Normal();                     // standard normal
    double Exponential(double mean);
    std::uint64_t State() const { return _state; }

private:
    std::uint64_t _state;
};

// A member's seed: its guid mixed with a fixed salt, so a member keeps its traits across restarts.
inline constexpr std::uint64_t kSalt = 0x6875'6d61'6e69'7a65ull;
std::uint64_t MemberSeed(std::uint32_t guid, std::uint64_t salt = kSalt);
// The salt for Leeroy.Humanizer.SeedSalt (dojo-only): 0 is kSalt itself, so every member keeps today's stream bit for
// bit; any other value is kSalt mixed with it, so the dojo's A/B pairs draw independent streams. A member's skill
// profile never depends on it (StartMember).
std::uint64_t SaltFor(std::uint32_t value);

enum class Role : std::uint8_t
{
    Tank,
    Healer,
    Melee,
    Ranged,
};

// What a member draws once, at first sight, from its own stream.
struct Traits
{
    double spaceU = 0;        // where its personal space falls in its role's range, 0..1
    double urgentOffsetS = 0; // added to the urgent class's mu (sd kUrgent.memberSd, within 2 sd)
    double normalOffsetS = 0; // added to the normal class's mu (sd kNormal.memberSd, within 2 sd)
};

// An ex-Gaussian delay class, in seconds: mu and sigma of the normal part, tau the exponential tail's mean, the member
// offset's sd, and the bounds of every draw (#597 clamps to them; a skill profile draws again instead). With skill
// profiles, a late answer (a lapse) adds U(lapseMinS, lapseMaxS), still within maxS.
struct DelayClass
{
    double mu, sigma, tau, memberSd, minS, maxS, lapseMinS, lapseMaxS;
};
// A hazard exit or a mechanic spot: the literature prior (WPI's 325-350 ms means), mean 0.50 s, at most 1 s. The 1 s
// ceiling holds for every profile: the delay a bot adds never exceeds 1 s, under his median cue-to-start in his ICC log
// (2026-12-12: 1.02 s, 0.45-1.69, n 8, from the cue to his first key-driven start). Scaled or lapsed, a draw is a
// reaction time from the exposure's onset: where the job knows the onset the jobs' latency comes off it
// (UrgentWaitFor), and only a draw run from first sight comes on top of the bot's own detection lag (inside Death and
// Decay the bots already took a median 1.15 s); the ceiling bounds only what the humanizer adds.
inline constexpr DelayClass kUrgent{0.35, 0.06, 0.15, 0.10, 0.15, 1.00, 0.20, 0.40};
// A follow start from rest: the herd simulation's class (herd 1.49x chance), mean 1.5 s, at most 4 s.
inline constexpr DelayClass kNormal{0.50, 0.10, 1.00, 0.15, 0.15, 4.00, 0.50, 1.50};

Traits DrawTraits(Rng& rng);

// Skill profiles (Leeroy.Humanizer.Profiles): each member's own stable competence on top of the knobs, so members
// differ from each other the way people in a raid do, and not only from one answer to the next. Drawn once from the
// guid on a stream of its own (kProfileSalt: the member's own draws above are untouched), so a random bot has one too
// and a member keeps it across restarts. A latent skill g, N(0, 1) (a persona the mind calls clutch: -1 + 0.6 N, one
// it calls sloppy: +1 + 0.6 N; one it calls solid: N(0, 1) capped at kSolidCapSd on the sloppy side), loads
// kSkillLoading on reaction, awareness and precision, each with noise of its own; restlessness is a trait apart. Each
// knob's z is clamped within kKnobLimitSd (a solid persona's competence knobs within kSolidCapSd on the sloppy side)
// and scaled by the spread (0: everyone at the centre, 1: the full population). Every knob is bounded: the class
// bounds, the deadline rule and the jobs' own checks hold for the worst profile as for any.
enum class Hint : std::uint8_t
{
    None,   // no persona (a random bot): the population's own spread
    Sharp,  // a clutch persona
    Sloppy, // a sloppy persona
    Solid,  // a solid persona: the population's spread, never its sloppiest
};
struct Profile
{
    double skill = 0;         // g, within kSkillLimitSd: below 0 sharper, above sloppier
    double reactionScale = 1; // reaction: multiplies every H2 draw, within its class's bounds
    double lapseChance = 0;   // awareness: the chance an H2 answer comes late (its class's lapse)
    double jitterYards = 0;   // precision: a spot H1 settles on is placed up to this far off it
    double facingScale = 1;   // restlessness: multiplies H3's rate
    // A draw outside its class's bounds is drawn again (a truncated distribution, so answers near a bound stay
    // spread) where #597 clamps it (a share of its answers lands on exactly the bound). Every drawn profile truncates.
    bool truncate = false;
};
// Profiles off: #597's draws exactly (the same values from the same stream, clamped as #597 clamps).
inline constexpr Profile kNeutral{};
// A truncated draw tries this often; should every try fall outside (about 3e-6 for the quickest profile at the
// quickest offset, where 45% of draws fall below the floor: 0.454^16; far less for any other), it takes a uniform
// point within kBoundBandFraction of the class's range at the bound it passed.
inline constexpr int kTruncateTries = 16;
inline constexpr double kBoundBandFraction = 0.1;
// A solid persona plays anywhere in the population but its sloppiest tail.
inline constexpr double kSolidCapSd = 1.5;
inline constexpr std::uint64_t kProfileSalt = 0x7072'6f66'696c'6573ull;
inline constexpr double kSkillLimitSd = 2.5;
inline constexpr double kKnobLimitSd = 2.0;
inline constexpr double kSkillLoading = 0.8;
inline constexpr double kHintShiftSd = 1.0, kHintSd = 0.6;
// Reaction: 0.2 a sd, clamped to 0.6-1.3: the sharp side reaches further than the sloppy one (some are sharp, a few
// are sloppy), so the population's mean stays at 1 (0.995).
inline constexpr double kReactionPerSd = 0.20, kReactionMin = 0.60, kReactionMax = 1.30;
// Awareness: a lapse in 4% of answers at the centre, 0-8% across the population.
inline constexpr double kLapseCentre = 0.04, kLapsePerSd = 0.02;
// Precision: 0.6 yards at the centre, 0.1-1.1 across the population (a spot's own checks still decide).
inline constexpr double kJitterCentreYards = 0.6, kJitterPerSd = 0.25;
// Restlessness: H3's rate times 0.5-1.5.
inline constexpr double kFacingPerSd = 0.25;
Profile DrawProfile(std::uint32_t guid, Hint hint, double spread);
// A member at first sight (the job's MemberOf): its stream, seeded from its guid and Leeroy.Humanizer.SeedSalt
// (SaltFor: 0 is today's stream bit for bit), the traits it draws from it, and its skill profile, from its guid, hint
// and spread alone. The salt never reaches the profile, so a dojo pair's salt changes every draw but not who is sharp
// or sloppy.
struct MemberStart
{
    Rng rng;
    Traits traits;
    Profile profile;
};
MemberStart StartMember(std::uint32_t guid, std::uint32_t seedSalt, Hint hint, double spread);
// The profile's tier, for the logs: sharp at g -1 or below, sloppy at +1 or above (about 16% each without hints).
enum class Tier : std::uint8_t
{
    Average,
    Sharp,
    Sloppy,
};
Tier TierOf(Profile const& profile);
// Leeroy.Humanizer.ProfileSpread: unset is 1; a decimal from 0 to 1 ("0", "0.5", "1.0"); anything else is invalid
// (nullopt), which turns the profiles off.
std::optional<double> ReadSpread(std::optional<std::string_view> raw);

// Personal space by role: ranged and healers U(2.5, 4.0) yards, melee U(1.0, 2.0), a tank none.
float SpaceRadius(Role role, double spaceU);

// One draw of a class for a member: mu + offset + sigma N(0, 1) + Exp(tau), clamped to [minS, maxS], in ms.
std::uint32_t DrawDelayMs(DelayClass const& delay, double memberOffsetS, Rng& rng);
// One draw with a profile: the draw above with mu, sigma, tau and the offset times its reaction scale (the whole draw
// scaled), within the class's bounds (drawn again with `truncate`, clamped without); then, with its lapse chance, a
// late answer's extra (`lapseMs`): U(lapseMinS, lapseMaxS), or, where that would pass maxS, a uniform point between
// the delay (at least maxS less the bound band) and maxS, so lapses never pile onto the ceiling. kNeutral draws
// exactly DrawDelayMs's value from the same stream, and no lapse.
struct Draw
{
    std::uint32_t ms = 0;
    std::uint32_t lapseMs = 0;
};
Draw DrawDelay(DelayClass const& delay, double memberOffsetS, Profile const& profile, Rng& rng);
// H3's rate for a profile (kFacingRatePerS for kNeutral).
double FacingRate(Profile const& profile);

// The deadline rule: a bot that waits must still set out kDeadlineMarginMs before it would arrive too late. Its AI
// asks again only on its next update (0.1 s under him, 0.25 s in combat under a bot master), so the margin covers two.
inline constexpr std::uint32_t kDeadlineMarginMs = 500;
// The delay to wait: `sampledMs`, or 0 when setting out after it the bot would not arrive by the deadline (less the
// margin). No deadline: the whole delay.
std::uint32_t DelayWithin(std::uint32_t sampledMs, std::uint64_t nowMs, std::optional<std::uint64_t> deadlineMs,
    std::uint32_t travelMs);
// A profiled draw: DelayWithin of its delay, then its lapse only as far as the deadline leaves room (the bot still
// sets out kDeadlineMarginMs before it would arrive late); 0 when the delay itself does not fit. A draw without a
// lapse gives DelayWithin's value; one with no delay left (what the onset anchor leaves, UrgentWaitFor) only its
// lapse, as far as there is room.
std::uint32_t DelayWithin(Draw draw, std::uint64_t nowMs, std::optional<std::uint64_t> deadlineMs,
    std::uint32_t travelMs);
// Whether to keep waiting now: before `respondAtMs`, and setting out then would still arrive by the deadline with the
// walk the bot needs now (its spot may have moved since the draw).
bool HoldUntil(std::uint64_t nowMs, std::uint64_t respondAtMs, std::optional<std::uint64_t> deadlineMs,
    std::uint32_t travelMs);
// A walk's time at run speed, in ms (0 for no walk or no speed).
std::uint32_t TravelMs(float yards, float runSpeed);

// The urgent draw's anchor. A reaction time runs from the moment a hazard comes up, not from the moment a job first
// sees the bot in it, so the bot answers at the exposure's onset plus its draw where that onset is known, and waits
// only what the jobs' own latency (a hazard pass, an AI update) has not spent already.
struct HazardAge
{
    std::optional<std::uint64_t> onsetMs; // the hazard's own onset, as far as the core exposes its age
    std::uint64_t knownMs = 0;            // when the job first knew it
};
// A hazard's age as the core keeps it, in ms: an aura's whole duration less what is left (none for a permanent aura or
// a duration it cannot read), and a stamp on the core's 32-bit ms clock (a DynamicObject's cast time against
// GameTime's ms now), wrapping as that clock does.
std::optional<std::uint32_t> AuraAgeMs(std::int32_t maxDurationMs, std::int32_t durationMs);
std::uint32_t StampAgeMs(std::uint32_t stampMs, std::uint32_t clockMs);
// The exposure's onset: the earliest onset among `ages` whose hazard the bot was not seen clear of since the job knew
// it (`clearMs`: the last time the job saw it with nothing to answer), so it came up under the bot. A hazard the bot
// stood clear of after that it walked into, and one of unknown age, keep its first sight as the anchor (none).
std::optional<std::uint64_t> ExposureOnset(std::span<HazardAge const> ages, std::optional<std::uint64_t> clearMs);
enum class UrgentOutcome : std::uint8_t
{
    Waits,    // the rest of the draw is held
    Absorbed, // the jobs' latency spent the whole draw already: the bot sets out at once
    Skipped,  // setting out after the rest would miss the deadline (DelayWithin)
};
struct UrgentWait
{
    std::uint32_t waitMs = 0;
    UrgentOutcome outcome = UrgentOutcome::Waits;
    bool lapsed = false; // a profiled draw's lapse held at least part of its extra
};
// What is left of a draw anchored at `onsetMs`: onset + sampled - now, at least 0; the whole draw without an onset (or
// one not yet past); then DelayWithin's deadline rule on that rest.
UrgentWait UrgentWaitFor(std::uint32_t sampledMs, std::uint64_t nowMs, std::optional<std::uint64_t> onsetMs,
    std::optional<std::uint64_t> deadlineMs, std::uint32_t travelMs);
// The same for a profiled draw: the profile set the draw (its reaction scale, a lapse lengthening it), and the whole of
// it is still a reaction time from the onset. The latency spent comes off its front (the delay, then the lapse), a
// draw it spent whole (lapse and all) is absorbed, and DelayWithin(Draw)'s rule judges the rest: the delay left must
// fit the deadline, the lapse left only as far as there is room. Without a lapse, the call above.
UrgentWait UrgentWaitFor(Draw draw, std::uint64_t nowMs, std::optional<std::uint64_t> onsetMs,
    std::optional<std::uint64_t> deadlineMs, std::uint32_t travelMs);

// An urgent wait under way: when it began and when the bot sets out.
struct Hold
{
    std::uint64_t startMs = 0;
    std::uint64_t respondAtMs = 0;
};
// A wait lets the bot's AI act meanwhile, and playerbots runs no action while a cast is prepared (nor in a channel
// that stops movement): a cast begun during the wait and ending after it would keep the bot standing past its
// reaction. True for such a cast (`castMs` its whole time, `remainingMs` what is left), so the job interrupts it. One
// begun before the wait (kHoldCastSlackMs early still counts: a channel's whole time is read from its spell) or after
// it ended is the bot's own.
inline constexpr std::uint32_t kHoldCastSlackMs = 300;
bool InterruptForHold(std::uint64_t nowMs, Hold const& hold, std::uint32_t castMs, std::uint32_t remainingMs);

// H2's normal class on follow: a start from rest waits its draw; a walk under way, or a short stop while the goal is
// still far, never does. Arriving (the goal within where follow stops) ends the episode.
struct FollowGate
{
    bool armed = false;    // a start from rest was seen and its delay drawn
    bool released = false; // that delay has passed, or the bot was already walking
    std::uint64_t respondAtMs = 0;
};
// `walking`: its own movement runs. `away`: its follow goal lies beyond where follow stops. Draws (and sets *drawnMs)
// only when a start from rest begins. True while follow must wait.
bool FollowHolds(FollowGate& gate, bool walking, bool away, std::uint64_t nowMs, double memberOffsetS, Rng& rng,
    std::uint32_t* drawnMs = nullptr);
// The same with a profile (DrawDelay): *drawn gets the draw (its wait is ms + lapseMs). kNeutral is the call above.
bool FollowHolds(FollowGate& gate, bool walking, bool away, std::uint64_t nowMs, double memberOffsetS,
    Profile const& profile, Rng& rng, Draw* drawn);

// H1. A spot is crowded when another member stands, or walks to, within r of it on its floor (kHazardHeightYards).
bool Crowded(HazardPoint spot, std::span<HazardPoint const> others, float r);
// A spot is promoted over the first only when it lies at most this much farther from the bot and from its goal.
inline constexpr float kSpaceSlackYards = 3.0f;
// Leaving an area it stands in, only this much farther from the bot (float ties).
inline constexpr float kSpaceTieYards = 0.25f;
inline constexpr double kSpaceTurnMinDeg = 30.0, kSpaceTurnMaxDeg = 90.0;
enum class SpaceResult : std::uint8_t
{
    Kept,      // the first was not crowded, or r is 0, or nothing to choose from
    Reordered, // an uncrowded candidate was put first
    Rotated,   // every candidate was crowded: the first, turned round `from` by 30-90 degrees, was put in front
    Crowded,   // no uncrowded candidate could go first, and no turned one (crowded, lost a margin, or the bot is
               // leaving an area): order unchanged
};
// The margins a job made its spots with, for a spot the humanizer makes from one of them: a mechanic spot's
// MechanicSpotKeeps (the hazard job's own check already carries its margin).
using SpotCheck = std::function<bool(HazardPoint const&)>;
// Reorders `candidates` (ranked best first by the job) so those outside every other member's personal space come
// first, each group in its own order. A candidate more than kSpaceSlackYards farther from `from` than the first (or,
// given `toward`, from it) is never promoted. When all are crowded, a copy of the first turned round `from` by a
// random 30-90 degrees either way is put in front if it is not crowded and passes `keeps`: a turn can carry a spot
// into the margin round an area, which the job's own later check may not hold. Every candidate stays: the job's
// checks decide.
// `leaving`: the bot's position when it is leaving an area it stands in (a hazard exit, a follow spot off a hazard it
// stands in, a mechanic area or hazard it is inside). A farther spot keeps it inside longer, and a turned exit by
// about 1/cos(turn) out of a cone or a line, so then a candidate is promoted only when it lies no farther from the bot
// than the first (within kSpaceTieYards), and the first is never turned. The turn is drawn either way, so the
// member's stream does not move with the rule.
SpaceResult SpaceOrder(std::vector<HazardPoint>& candidates, HazardPoint from, std::optional<HazardPoint> toward,
    std::optional<HazardPoint> leaving, std::span<HazardPoint const> others, float r, Rng& rng,
    SpotCheck const& keeps = {});
HazardPoint TurnAround(HazardPoint anchor, HazardPoint spot, double radians);
// A profile's precision, after SpaceOrder: a copy of the first candidate moved to a uniform point within `yards` of
// it (same height) is put in front, unless it falls in another member's space (r) or fails `keeps` (the margins the
// job generated its spots with: a mechanic spot's MechanicSpotKeeps; the hazard job's own check already carries its
// margin). Every candidate stays, so the job's checks (navmesh, hazards, a mechanic's duties) still decide, and the
// spot as SpaceOrder left it comes next. No draw and nothing changed for 0 yards. True when a copy was put in front.
// `leaving` (as SpaceOrder's): a bot leaving an area it stands in is given no copy, since a point off the exit may be
// farther; the two draws are made all the same, so the member's stream does not move with the rule.
bool JitterFront(std::vector<HazardPoint>& candidates, std::span<HazardPoint const> others, float r, double yards,
    Rng& rng, SpotCheck const& keeps = {}, bool leaving = false);

// H3. His standing turns (13.7% of standing seconds turn 5 degrees or more): a Poisson clock at kFacingRatePerS over
// the seconds a member may turn, and a log-normal size (median 29 degrees, p10 6, p90 114), signed at random.
inline constexpr double kFacingRatePerS = 0.14;
inline constexpr double kFacingMedianDeg = 29.0;
inline constexpr double kFacingSigma = 1.15; // log-space sd: p10 and p90 of his turns average 1.15
inline constexpr double kFacingMinDeg = 3.0, kFacingMaxDeg = 150.0;
// With a target it must face, the turn keeps it within this of facing the target: a melee swing needs 60 degrees
// either side, a cast 90.
inline constexpr double kFacingCapDeg = 45.0;
struct FacingClock
{
    bool armed = false;
    double leftS = 0; // eligible seconds until the next turn
};
// Runs the clock over `dtMs` while the member may turn (it stands still otherwise); true when a turn falls due, and
// the next is drawn.
bool FacingDue(FacingClock& clock, bool eligible, std::uint32_t dtMs, double ratePerS, Rng& rng);
// A signed turn, in radians.
double DrawFacingTurn(Rng& rng);
// `current` turned by `turn`, kept within `capRad` of `towardTarget` when it has a target to face; in [0, 2 pi).
float NudgedFacing(float current, double turn, std::optional<float> towardTarget, double capRad);
struct FacingFacts
{
    bool alive = false;
    bool standing = false;   // no walk of its own and its motion is idle
    bool casting = false;    // a cast-time spell or a channel
    bool combat = false;
    bool tank = false;
    bool hazard = false;     // inside a ground hazard the hazard job knows
    bool seated = false;
    bool controlled = false; // stunned, rooted or otherwise unable to turn
    bool carried = false;    // a vehicle, a transport, a flight or a teleport
};
// Standing still and free, out of a known hazard, and never a tank in combat (it faces the boss for the raid).
bool FacingAllowed(FacingFacts const& facts);

// The minute's counters (humanizer_minute), from one sample a second of the members, as the fit measured them.
inline constexpr float kMovingYards = 1.0f;   // a step over this in a second is moving
inline constexpr float kStillYards = 0.05f;   // a step of at most this is standing
inline constexpr float kNearYards = 1.0f;     // within this of another member
inline constexpr double kTurnDeg = 5.0;       // a standing facing change this large counts
struct Pose
{
    std::uint32_t map = 0, instance = 0;
    float x = 0, y = 0, z = 0, o = 0;
    bool alive = false;
    bool counted = true; // a member's own sample; false: only another body others are near (the owner)
    bool hazard = false; // stands in a known ground hazard
};
// A body's last second (the caller resets it when the body missed a second).
struct Track
{
    bool known = false;      // alive at the last second, at x, y facing o
    float x = 0, y = 0, o = 0;
    bool stepKnown = false;  // the step into the last second is known
    bool lastMoving = false; // and it was moving
};
struct Minute
{
    std::uint64_t samples = 0, within1 = 0, exact = 0, moving = 0, standing = 0, defined = 0, starts = 0,
                  herdMilli = 0, facingTurns = 0, inHazard = 0;
};
// One second: poses[i] is the body whose last second is tracks[i], and tracks[i] becomes this second. Counted, alive
// poses are sampled: within1 and exact against every other alive pose of their instance (the owner included), a
// standing second turning kTurnDeg or more, a step known with the one before it (defined), and a start (a moving step
// after one that was not), as the play panel defines them. herdMilli adds, per instance, starts * (starts - 1) /
// (defined - 1) * 1000: divided by starts it is the observed herd share, and chance is starts / defined.
void SampleSecond(std::span<Pose const> poses, std::span<Track> tracks, Minute& minute,
    std::vector<std::uint8_t>& scratch);

// The minute's line (humanizer_minute): the switches, the sample's counters, what each knob did, and `worldNs`, the
// humanizer's own world-thread time in the minute (its pass and the hazard and mechanic jobs' held-cast scans), which
// playerbots' pmon never times. The dojo's A/B amortises it over the bots' AI updates.
struct MinuteLine
{
    bool on = false, space = false, delay = false, facing = false, profiles = false;
    std::uint64_t members = 0;
    Minute minute;
    std::uint64_t nudges = 0, urgentDelays = 0, urgentSkipped = 0, urgentMs = 0, castInterrupts = 0, followDelays = 0,
                  followMs = 0, lapses = 0, spaced = 0, rotated = 0, crowded = 0, jittered = 0, worldNs = 0,
                  windowMs = 0, urgentAbsorbed = 0;
};
// "humanizer_minute on= ... window_ms= urgent_absorbed=": every field, always in this order; world_us is worldNs to the
// nearest microsecond.
std::string FormatMinute(MinuteLine const& line);

// A member's own counts between two humanizer_member lines, for the spread between members: the urgent and follow
// delays it drew (each whole, delay plus lapse as sampled, with its sum and sum of squares, in ms), its lapses, the
// spots its precision moved, and its facing nudges.
struct MemberStats
{
    std::uint64_t urgent = 0, urgentMs = 0, urgentMs2 = 0, follow = 0, followMs = 0, followMs2 = 0, lapses = 0,
                  jittered = 0, nudges = 0;
    void AddUrgent(std::uint32_t ms);
    void AddFollow(std::uint32_t ms);
    bool Empty() const;
};
// A member's urgent answer: UrgentWaitFor's wait, and its draw whole into `stats` (delay plus lapse as sampled, its
// lapse counted) whatever the anchor leaves of it to wait (a draw the latency absorbed or a deadline skipped
// included), so the spread between members reads the profiles' own draws, the quantity the dojo's profiles A/B
// registered while every draw was waited in full. No stats (Measure off): the wait alone.
UrgentWait AnswerUrgent(Draw draw, std::uint64_t nowMs, std::optional<std::uint64_t> onsetMs,
    std::optional<std::uint64_t> deadlineMs, std::uint32_t travelMs, MemberStats* stats);
struct MemberLine
{
    std::uint32_t guid = 0;
    bool profiles = false; // whether its profile acted (Leeroy.Humanizer.Profiles with Enable)
    Hint hint = Hint::None;
    Profile profile;       // its own, whether or not it acted
    MemberStats stats;
    std::uint64_t windowMs = 0;
};
// "humanizer_member guid= profiles= hint= tier= skill_milli= reaction_milli= lapse_milli= jitter_milli=
// facing_milli= urgent= urgent_ms= urgent_ms2= follow= follow_ms= follow_ms2= lapses= jittered= nudges= window_ms=":
// ids, codes and counts, every field in this order; hint 0 none, 1 sharp, 2 sloppy, 3 solid; tier 0 average, 1 sharp,
// 2 sloppy; the profile's knobs in thousandths (skill signed). The profile is the member's at the line: a line that
// spans a hint or spread change carries counts drawn under both.
std::string FormatMember(MemberLine const& line);
}

#endif
