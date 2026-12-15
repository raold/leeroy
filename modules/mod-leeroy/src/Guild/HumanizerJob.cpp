// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "HumanizerJob.h"
#include "GuildPorts.h"
#include "HazardJob.h"
#include "LeeroyHazardPolicy.h"
#include "LeeroyHumanizer.h"
#include "LeeroySwitch.h"
#include "Realm/RealmPorts.h"
#include "Config.h"
#include "Group.h"
#include "Log.h"
#include "Map.h"
#include "MotionMaster.h"
#include "MoveSpline.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "Spell.h"
#include "SpellInfo.h"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace Leeroy::Guild
{
namespace
{
using MapKey = std::pair<std::uint32_t, std::uint32_t>; // map id, instance id
using Humanizer::Role;

constexpr std::uint32_t kPassMs = 250;              // the facing clocks' step
constexpr std::uint32_t kSampleMs = 1000;           // the minute's sample, as the fit measured him: once a second
constexpr std::uint64_t kForgetMs = 10 * 60 * 1000; // a body nobody asked about this long is dropped
constexpr std::uint32_t kMemberLineMs = 10 * 60 * 1000; // humanizer_member: each member's counts this often
constexpr double kPi = 3.14159265358979323846;

std::atomic<bool> act{false};
std::atomic<bool> spaceKnob{false};
std::atomic<bool> delayKnob{false};
std::atomic<bool> facingKnob{false};
std::atomic<bool> measureKnob{false};
std::atomic<bool> profilesKnob{false};
// The master of the last pass's members (0: none), so map threads turn every other bot away at once.
std::atomic<std::uint32_t> passMaster{0};

// Under stateLock: one body's draws, clocks and last second. Map threads add the bodies the mechanic responder moves
// in an offline raid; the world thread's pass marks his group's.
struct Member
{
    Humanizer::Rng rng;
    Humanizer::Traits traits;
    Humanizer::Hint hint = Humanizer::Hint::None;
    Humanizer::Profile profile;   // its own (DrawProfile), whether or not the switch lets it act
    Humanizer::MemberStats stats; // since the last humanizer_member line, while Measure is on
    std::optional<Role> role; // as the pass last read it
    bool inPass = false;
    MapKey key;
    Humanizer::FollowGate follow;
    Humanizer::FacingClock clock;
    Humanizer::Track track;
    std::uint64_t trackSerial = 0; // the sample its track is from
    std::uint64_t seenMs = 0;
};
std::mutex stateLock;
std::unordered_map<std::uint32_t, Member> members;
// Under stateLock: the persona skill hints of the last play-style table, Leeroy.Humanizer.ProfileSpread and
// Leeroy.Humanizer.Seed (written by the world thread's config load, which also reads it unlocked).
std::unordered_map<std::uint32_t, Humanizer::Hint> hints;
double spread = 1.0;
std::uint32_t streamSeed = 0;

// What the hooks did, for the minute (any thread).
struct Counters
{
    std::atomic<std::uint64_t> urgentDelays{0}, urgentSkipped{0}, urgentMs{0}, followDelays{0}, followMs{0}, spaced{0},
        rotated{0}, crowded{0}, nudges{0}, castInterrupts{0}, lapses{0}, jittered{0}, urgentAbsorbed{0};
};
Counters counters;

// World thread.
std::uint64_t worldNs = 0; // the humanizer's world-thread time this minute (HumanizerWorldTimer)
std::uint32_t sincePass = 0;
std::uint32_t sinceSample = 0;
std::uint64_t summaryMs = 0;
std::uint64_t memberLineMs = 0; // since the last humanizer_member lines
std::uint64_t sampleSerial = 0;
std::size_t mostMembers = 0;
Humanizer::Minute minute;
Humanizer::Track ownerTrack;
std::uint64_t ownerSerial = 0;
std::uint32_t ownerTracked = 0;

struct Seen
{
    Player* bot = nullptr;
    std::uint32_t guid = 0;
    std::optional<Role> role; // read on a sample's pass
    Humanizer::FacingFacts facts;
    std::optional<float> toward; // in combat: the angle to the target it must keep facing
};
struct Nudge
{
    Player* bot = nullptr;
    float facing = 0;
};
std::vector<Seen> seen;
std::vector<Nudge> nudges;
std::vector<Humanizer::Pose> poses;
std::vector<Humanizer::Track> tracks;
std::vector<std::uint8_t> scratch;
std::vector<std::string> forgotten;

std::uint64_t NowMs()
{
    return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count());
}

MapKey KeyOf(Player const* player) { return {player->GetMapId(), player->GetInstanceId()}; }

// A boolean switch: unset is `def`, and a value the core cannot read as a boolean is off, where GetOption<bool> would
// take `def` for it. A config value never holds a line break, so one stands for an unset key.
SwitchValue BoolSwitch(char const* key, bool def)
{
    static std::string const unset = "\n";
    std::string const raw = sConfigMgr->GetOption<std::string>(key, unset, false);
    return ReadSwitch(raw == unset ? std::nullopt : std::optional<std::string_view>(raw), def);
}

// The switch's state; an invalid value is off and says so once per config load.
bool SwitchOn(SwitchValue const& value, std::string_view key)
{
    if (value.invalid)
        LOG_WARN("module.leeroy", "humanizer_invalid key={} reason=switch_not_boolean", key);
    return value.on;
}

// stateLock held. The persona skill hint the last table gave a member.
Humanizer::Hint HintOf(std::uint32_t guid)
{
    auto const found = hints.find(guid);
    return found == hints.end() ? Humanizer::Hint::None : found->second;
}

// stateLock held. A body's state, drawn at first sight from its own seed; its profile from its guid and hint.
Member& MemberOf(std::uint32_t guid, std::uint64_t now)
{
    auto [found, fresh] = members.try_emplace(guid);
    Member& member = found->second;
    if (fresh)
    {
        member.rng = Humanizer::Rng(Humanizer::MemberSeed(guid, Humanizer::StreamSalt(streamSeed)));
        member.traits = Humanizer::DrawTraits(member.rng);
        member.hint = HintOf(guid);
        member.profile = Humanizer::DrawProfile(guid, member.hint, spread);
    }
    member.seenMs = now;
    return member;
}

// The profile that acts: the member's own with Leeroy.Humanizer.Profiles on, else kNeutral (#597's draws exactly).
Humanizer::Profile const& InEffect(Member const& member)
{
    return profilesKnob.load(std::memory_order_relaxed) ? member.profile : Humanizer::kNeutral;
}

bool Measuring() { return measureKnob.load(std::memory_order_relaxed); }

// stateLock held. A member's counts as a humanizer_member line, and a fresh start for them.
std::string MemberLineOf(std::uint32_t guid, Member& member, std::uint64_t windowMs)
{
    Humanizer::MemberLine line;
    line.guid = guid;
    line.profiles = profilesKnob.load(std::memory_order_relaxed);
    line.hint = member.hint;
    line.profile = member.profile;
    line.stats = std::exchange(member.stats, Humanizer::MemberStats{});
    line.windowMs = windowMs;
    return Humanizer::FormatMember(line);
}

// World thread: every member with counts since the last lines gets one (ids, codes and counts only).
void EmitMembers()
{
    std::uint64_t const window = std::exchange(memberLineMs, 0);
    std::vector<std::string> lines;
    {
        std::lock_guard<std::mutex> lock(stateLock);
        for (auto& [guid, member] : members)
            if (!member.stats.Empty())
                lines.push_back(MemberLineOf(guid, member, window));
    }
    for (std::string const& line : lines)
        LOG_INFO("module.leeroy", "{}", line);
}

Role RoleOf(Player* bot)
{
    if (PlayerbotAI::IsTank(bot, true))
        return Role::Tank;
    if (PlayerbotAI::IsHeal(bot, true))
        return Role::Healer;
    return PlayerbotAI::IsRanged(bot, true) ? Role::Ranged : Role::Melee;
}

Humanizer::FacingFacts FactsOf(Player* bot, bool hazard)
{
    Humanizer::FacingFacts facts;
    facts.alive = bot->IsAlive();
    MotionMaster* motion = bot->GetMotionMaster();
    facts.standing = !bot->isMoving() && bot->IsStopped() && (!bot->movespline || bot->movespline->Finalized())
        && motion && motion->GetCurrentMovementGeneratorType() == IDLE_MOTION_TYPE;
    facts.casting = bot->IsNonMeleeSpellCast(false, false, true) || bot->HasUnitState(UNIT_STATE_CASTING);
    facts.combat = bot->IsInCombat();
    facts.hazard = hazard;
    facts.seated = !bot->IsStandState();
    facts.controlled = bot->HasUnitState(UNIT_STATE_CANNOT_TURN);
    facts.carried = bot->GetVehicle() || bot->GetTransport() || bot->IsInFlight() || bot->IsBeingTeleported();
    return facts;
}

// In combat, the target it must keep facing (its victim, else its selection).
std::optional<float> TowardTarget(Player* bot)
{
    if (!bot->IsInCombat())
        return std::nullopt;
    Unit* target = bot->GetVictim();
    if (!target && !bot->GetTarget().IsEmpty())
        target = ObjectAccessor::GetUnit(*bot, bot->GetTarget());
    if (!target || target == bot || !target->IsInWorld() || target->GetMap() != bot->GetMap())
        return std::nullopt;
    return bot->GetAngle(target);
}

Humanizer::Pose PoseOf(Player* player, bool counted, bool hazard)
{
    Humanizer::Pose pose;
    pose.map = player->GetMapId();
    pose.instance = player->GetInstanceId();
    pose.x = player->GetPositionX();
    pose.y = player->GetPositionY();
    pose.z = player->GetPositionZ();
    pose.o = player->GetOrientation();
    pose.alive = player->IsAlive();
    pose.counted = counted;
    pose.hazard = hazard;
    return pose;
}

void Summarise(std::uint64_t windowMs)
{
    auto take = [](std::atomic<std::uint64_t>& counter) { return counter.exchange(0, std::memory_order_relaxed); };
    std::uint64_t const urgentDelays = take(counters.urgentDelays), urgentSkipped = take(counters.urgentSkipped),
                        urgentMs = take(counters.urgentMs), followDelays = take(counters.followDelays),
                        followMs = take(counters.followMs), spaced = take(counters.spaced),
                        rotated = take(counters.rotated), crowded = take(counters.crowded),
                        turned = take(counters.nudges), interrupts = take(counters.castInterrupts),
                        lapses = take(counters.lapses), jittered = take(counters.jittered),
                        absorbed = take(counters.urgentAbsorbed);
    Humanizer::Minute const m = std::exchange(minute, Humanizer::Minute{});
    std::size_t const most = std::exchange(mostMembers, 0);
    std::uint64_t const world = std::exchange(worldNs, 0);
    // A minute with nothing else to say is not logged: its world time is then a pass that found no members.
    if (!m.samples && !urgentDelays && !urgentSkipped && !followDelays && !spaced && !rotated && !crowded && !turned
        && !interrupts && !lapses && !jittered && !absorbed)
        return;
    Humanizer::MinuteLine line;
    line.on = act.load();
    line.space = spaceKnob.load();
    line.delay = delayKnob.load();
    line.facing = facingKnob.load();
    line.profiles = profilesKnob.load();
    line.seed = streamSeed;
    line.members = most;
    line.minute = m;
    line.nudges = turned;
    line.urgentDelays = urgentDelays;
    line.urgentSkipped = urgentSkipped;
    line.urgentMs = urgentMs;
    line.castInterrupts = interrupts;
    line.followDelays = followDelays;
    line.followMs = followMs;
    line.lapses = lapses;
    line.spaced = spaced;
    line.rotated = rotated;
    line.crowded = crowded;
    line.jittered = jittered;
    line.worldNs = world;
    line.windowMs = windowMs;
    line.urgentAbsorbed = absorbed;
    LOG_INFO("module.leeroy", "{}", Humanizer::FormatMinute(line));
}

// World thread: his group's cast bots with him as master, as the hazard job takes them (the dojo's synthetic leader's
// in its training binary).
void Pass(std::uint32_t dtMs, bool sample)
{
    bool const acting = act.load(std::memory_order_relaxed);
    bool const facing = facingKnob.load(std::memory_order_relaxed);
    bool const measuring = measureKnob.load(std::memory_order_relaxed);
    std::uint32_t const ownerGuid = acting || measuring ? HazardContextOwner() : 0;
    Player* owner = ownerGuid ? FindOnline(ownerGuid) : nullptr;
    Group* group = owner ? owner->GetGroup() : nullptr;
    if (group && (group->isBGGroup() || group->isBFGroup()))
        group = nullptr;

    seen.clear();
    if (group)
        for (GroupReference* ref = group->GetFirstMember(); ref; ref = ref->next())
        {
            Player* bot = ref->GetSource();
            if (!bot || bot == owner || !bot->IsInWorld() || bot->IsBeingTeleported())
                continue;
            PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
            std::uint32_t const guid = bot->GetGUID().GetCounter();
            HazardMemberFacts facts;
            facts.enabled = true;
            facts.cast = HazardCastMember(bot, owner);
            facts.bot = ai && !IsSelfBot(bot);
            facts.ownerGroup = true;
            facts.ownerMaster = ai && ai->GetMaster() == owner;
            facts.fenced = Realm::RealmOwns(guid) || !Realm::NativeOwnershipReason(guid).empty();
            if (!HazardAware(facts))
                continue;
            Seen entry;
            entry.bot = bot;
            entry.guid = guid;
            if (sample)
                entry.role = RoleOf(bot);
            entry.facts = FactsOf(bot, HazardStandsIn(bot));
            entry.toward = TowardTarget(bot);
            seen.push_back(entry);
        }
    passMaster.store(owner && !seen.empty() ? ownerGuid : 0, std::memory_order_relaxed);
    mostMembers = std::max(mostMembers, seen.size());

    bool const measure = sample && measuring && !seen.empty();
    if (measure)
    {
        ++sampleSerial;
        poses.clear();
        for (Seen const& entry : seen)
            poses.push_back(PoseOf(entry.bot, true, entry.facts.hazard));
        if (owner->IsInWorld())
            poses.push_back(PoseOf(owner, false, false)); // others keep their space from him too
    }
    nudges.clear();
    {
        std::lock_guard<std::mutex> lock(stateLock);
        std::uint64_t const now = NowMs();
        for (auto& item : members)
            item.second.inPass = false;
        if (measure)
            tracks.clear();
        for (Seen& entry : seen)
        {
            Member& member = MemberOf(entry.guid, now);
            member.inPass = true;
            member.key = KeyOf(entry.bot);
            if (entry.role)
                member.role = entry.role;
            // A role not read yet counts as a tank's: never turned in combat.
            entry.facts.tank = !member.role || *member.role == Role::Tank;
            if (acting && facing
                && Humanizer::FacingDue(member.clock, Humanizer::FacingAllowed(entry.facts), dtMs,
                    Humanizer::FacingRate(InEffect(member)), member.rng))
            {
                nudges.push_back({entry.bot, Humanizer::NudgedFacing(entry.bot->GetOrientation(),
                    Humanizer::DrawFacingTurn(member.rng), entry.toward, Humanizer::kFacingCapDeg * kPi / 180.0)});
                if (measuring)
                    ++member.stats.nudges;
            }
            if (measure)
            {
                if (member.trackSerial + 1 != sampleSerial)
                    member.track = Humanizer::Track{}; // it missed a second: no step across the gap
                tracks.push_back(member.track);
            }
        }
        if (measure)
        {
            if (poses.size() > seen.size())
            {
                if (ownerTracked != ownerGuid || ownerSerial + 1 != sampleSerial)
                    ownerTrack = Humanizer::Track{};
                tracks.push_back(ownerTrack);
            }
            Humanizer::SampleSecond(poses, tracks, minute, scratch);
            for (std::size_t i = 0; i < seen.size(); ++i)
            {
                Member& member = members[seen[i].guid];
                member.track = tracks[i];
                member.trackSerial = sampleSerial;
            }
            if (poses.size() > seen.size())
            {
                ownerTrack = tracks.back();
                ownerSerial = sampleSerial;
                ownerTracked = ownerGuid;
            }
        }
        // A member dropped takes its counts with it in a line of its own.
        for (auto& [guid, member] : members)
            if (!member.inPass && now - member.seenMs > kForgetMs && !member.stats.Empty())
                forgotten.push_back(MemberLineOf(guid, member, memberLineMs));
        std::erase_if(members, [&](auto const& item)
            { return !item.second.inPass && now - item.second.seenMs > kForgetMs; });
    }
    for (std::string const& line : forgotten)
        LOG_INFO("module.leeroy", "{}", line);
    forgotten.clear();
    // A facing spline from where it stands, as playerbots turns a bot to face its target.
    for (Nudge const& nudge : nudges)
        nudge.bot->SetFacingTo(nudge.facing);
    counters.nudges.fetch_add(nudges.size(), std::memory_order_relaxed);
}
}

void ReloadHumanizer()
{
    bool const on = SwitchOn(BoolSwitch("Leeroy.Humanizer.Enable", true), "Leeroy.Humanizer.Enable");
    bool const space = SwitchOn(BoolSwitch("Leeroy.Humanizer.Space", true), "Leeroy.Humanizer.Space");
    bool const delay = SwitchOn(BoolSwitch("Leeroy.Humanizer.Delay", true), "Leeroy.Humanizer.Delay");
    bool const facing = SwitchOn(BoolSwitch("Leeroy.Humanizer.Facing", true), "Leeroy.Humanizer.Facing");
    bool const measure = SwitchOn(BoolSwitch("Leeroy.Humanizer.Measure", true), "Leeroy.Humanizer.Measure");
    bool const profiles = SwitchOn(BoolSwitch("Leeroy.Humanizer.Profiles", true), "Leeroy.Humanizer.Profiles");
    // The spread: unset is 1; anything but a decimal from 0 to 1 turns the profiles off, as an invalid switch does.
    static std::string const unset = "\n";
    std::string const raw = sConfigMgr->GetOption<std::string>("Leeroy.Humanizer.ProfileSpread", unset, false);
    std::optional<double> const read =
        Humanizer::ReadSpread(raw == unset ? std::nullopt : std::optional<std::string_view>(raw));
    if (!read)
        LOG_WARN("module.leeroy", "humanizer_invalid key=Leeroy.Humanizer.ProfileSpread reason=spread_not_0_to_1");
    // The stream seed: a member met after a change draws from the new stream (the dojo sets it before a world boots).
    std::string const rawSeed = sConfigMgr->GetOption<std::string>("Leeroy.Humanizer.Seed", unset, false);
    std::optional<std::uint32_t> const seed =
        Humanizer::ReadSeed(rawSeed == unset ? std::nullopt : std::optional<std::string_view>(rawSeed));
    if (!seed)
        LOG_WARN("module.leeroy", "humanizer_invalid key=Leeroy.Humanizer.Seed reason=seed_not_number");
    act.store(on, std::memory_order_relaxed);
    spaceKnob.store(on && space, std::memory_order_relaxed);
    delayKnob.store(on && delay, std::memory_order_relaxed);
    facingKnob.store(on && facing, std::memory_order_relaxed);
    measureKnob.store(measure, std::memory_order_relaxed);
    profilesKnob.store(on && profiles && read, std::memory_order_relaxed);
    std::lock_guard<std::mutex> lock(stateLock);
    streamSeed = seed.value_or(0);
    if (read && *read != spread)
    {
        spread = *read;
        for (auto& [guid, member] : members)
            member.profile = Humanizer::DrawProfile(guid, member.hint, spread);
    }
}

void HumanizerHints(std::vector<std::pair<std::uint32_t, Humanizer::Hint>> const& next)
{
    HumanizerWorldTimer const timed; // the humanizer's world-thread time (world_us)
    std::lock_guard<std::mutex> lock(stateLock);
    hints.clear();
    for (auto const& [guid, hint] : next)
        if (hint != Humanizer::Hint::None)
            hints[guid] = hint;
    for (auto& [guid, member] : members)
        if (Humanizer::Hint const hint = HintOf(guid); hint != member.hint)
        {
            member.hint = hint;
            member.profile = Humanizer::DrawProfile(guid, hint, spread);
        }
}

void TickHumanizer(std::uint32_t diffMs)
{
    summaryMs += diffMs;
    if (summaryMs >= 60000)
    {
        Summarise(summaryMs);
        summaryMs = 0;
    }
    memberLineMs += diffMs;
    if (memberLineMs >= kMemberLineMs)
    {
        HumanizerWorldTimer const timed;
        EmitMembers();
    }
    sincePass += diffMs;
    if (sincePass < kPassMs)
        return;
    std::uint32_t const dt = std::exchange(sincePass, 0);
    sinceSample += dt;
    bool const sample = sinceSample >= kSampleMs;
    if (sample)
        sinceSample = 0;
    HumanizerWorldTimer const timed;
    Pass(dt, sample);
}

void FlushHumanizerSummary()
{
    if (summaryMs)
        Summarise(summaryMs);
    summaryMs = 0;
    EmitMembers();
}

HumanizerWorldTimer::~HumanizerWorldTimer()
{
    worldNs += static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - _start).count());
}

bool HumanizerSpaceOn() { return spaceKnob.load(std::memory_order_relaxed); }
bool HumanizerDelayOn() { return delayKnob.load(std::memory_order_relaxed); }

void HumanizerSpace(std::uint32_t guid, Role role, HazardPoint from, std::optional<HazardPoint> toward,
    std::optional<HazardPoint> leaving, std::vector<HazardPoint>& candidates, std::vector<HazardPoint> const& others,
    Humanizer::SpotCheck const& keeps)
{
    if (!HumanizerSpaceOn() || candidates.empty())
        return;
    Humanizer::SpaceResult result = Humanizer::SpaceResult::Kept;
    bool jittered = false;
    {
        std::lock_guard<std::mutex> lock(stateLock);
        Member& member = MemberOf(guid, NowMs());
        float const r = Humanizer::SpaceRadius(role, member.traits.spaceU);
        result = Humanizer::SpaceOrder(candidates, from, toward, leaving, others, r, member.rng, keeps);
        // Its precision: the spot it settles on, a little off where the order put it (kNeutral: none, no draw).
        jittered = Humanizer::JitterFront(
            candidates, others, r, InEffect(member).jitterYards, member.rng, keeps, leaving.has_value());
        if (jittered && Measuring())
            ++member.stats.jittered;
    }
    if (jittered)
        counters.jittered.fetch_add(1, std::memory_order_relaxed);
    switch (result)
    {
        case Humanizer::SpaceResult::Reordered:
            counters.spaced.fetch_add(1, std::memory_order_relaxed);
            break;
        case Humanizer::SpaceResult::Rotated:
            counters.rotated.fetch_add(1, std::memory_order_relaxed);
            break;
        case Humanizer::SpaceResult::Crowded:
            counters.crowded.fetch_add(1, std::memory_order_relaxed);
            break;
        case Humanizer::SpaceResult::Kept:
            break;
    }
}

std::uint32_t HumanizerUrgentDelayMs(std::uint32_t guid, std::uint64_t nowMs, std::optional<std::uint64_t> onsetMs,
    std::optional<std::uint64_t> deadlineMs, std::uint32_t travelMs)
{
    if (!HumanizerDelayOn())
        return 0;
    Humanizer::UrgentWait wait;
    {
        std::lock_guard<std::mutex> lock(stateLock);
        Member& member = MemberOf(guid, nowMs);
        Humanizer::Draw const draw =
            Humanizer::DrawDelay(Humanizer::kUrgent, member.traits.urgentOffsetS, InEffect(member), member.rng);
        wait = Humanizer::UrgentWaitFor(draw, nowMs, onsetMs, deadlineMs, travelMs);
        if (wait.outcome == Humanizer::UrgentOutcome::Waits && Measuring())
        {
            member.stats.AddUrgent(wait.waitMs);
            member.stats.lapses += wait.lapsed;
        }
    }
    switch (wait.outcome)
    {
        case Humanizer::UrgentOutcome::Waits:
            counters.urgentDelays.fetch_add(1, std::memory_order_relaxed);
            counters.urgentMs.fetch_add(wait.waitMs, std::memory_order_relaxed);
            if (wait.lapsed)
                counters.lapses.fetch_add(1, std::memory_order_relaxed);
            break;
        case Humanizer::UrgentOutcome::Absorbed:
            counters.urgentAbsorbed.fetch_add(1, std::memory_order_relaxed);
            break;
        case Humanizer::UrgentOutcome::Skipped:
            counters.urgentSkipped.fetch_add(1, std::memory_order_relaxed);
            break;
    }
    return wait.waitMs;
}

bool HumanizerFollowing(PlayerbotAI* ai)
{
    if (!HumanizerDelayOn() || !ai)
        return false;
    std::uint32_t const master = passMaster.load(std::memory_order_relaxed);
    Player* const following = master ? ai->GetMaster() : nullptr;
    return following && following->GetGUID().GetCounter() == master;
}

bool HumanizerFollowHolds(Player* bot, PlayerbotAI* ai, bool walking, bool away)
{
    if (!bot || !HumanizerFollowing(ai))
        return false; // every other bot, at once
    Humanizer::Draw drawn;
    bool hold = false;
    {
        std::lock_guard<std::mutex> lock(stateLock);
        auto const found = members.find(bot->GetGUID().GetCounter());
        if (found == members.end() || !found->second.inPass || found->second.key != KeyOf(bot))
            return false;
        Member& member = found->second;
        hold = Humanizer::FollowHolds(member.follow, walking, away, NowMs(), member.traits.normalOffsetS,
            InEffect(member), member.rng, &drawn);
        if (drawn.ms && Measuring())
        {
            member.stats.AddFollow(drawn.ms + drawn.lapseMs);
            member.stats.lapses += drawn.lapseMs > 0;
        }
    }
    if (drawn.ms)
    {
        counters.followDelays.fetch_add(1, std::memory_order_relaxed);
        counters.followMs.fetch_add(drawn.ms + drawn.lapseMs, std::memory_order_relaxed);
        if (drawn.lapseMs)
            counters.lapses.fetch_add(1, std::memory_order_relaxed);
    }
    return hold;
}

bool HumanizerInterruptHeldCast(Player* bot, Humanizer::Hold const& hold)
{
    PlayerbotAI* ai = bot && HumanizerDelayOn() ? GET_PLAYERBOT_AI(bot) : nullptr;
    if (!ai)
        return false;
    std::uint32_t castMs = 0;
    std::uint32_t remainingMs = 0;
    if (Spell* spell = bot->GetCurrentSpell(CURRENT_GENERIC_SPELL); spell && spell->getState() == SPELL_STATE_PREPARING)
    {
        castMs = static_cast<std::uint32_t>(std::max(0, spell->GetCastTime()));
        remainingMs = static_cast<std::uint32_t>(std::max(0, spell->GetCastTimeRemaining()));
    }
    else if (Spell* channel = bot->GetCurrentSpell(CURRENT_CHANNELED_SPELL);
             channel && channel->IsChannelActive() && !channel->GetSpellInfo()->IsActionAllowedChannel())
    {
        castMs = static_cast<std::uint32_t>(std::max(0, channel->GetSpellInfo()->GetDuration()));
        remainingMs = static_cast<std::uint32_t>(std::max(0, channel->GetCastTimeRemaining()));
    }
    if (!Humanizer::InterruptForHold(NowMs(), hold, castMs, remainingMs))
        return false;
    ai->RequestSpellInterrupt();
    ai->ResetActionDuration();
    counters.castInterrupts.fetch_add(1, std::memory_order_relaxed);
    return true;
}

std::optional<Role> HumanizerRoleOf(std::uint32_t guid)
{
    std::lock_guard<std::mutex> lock(stateLock);
    auto const found = members.find(guid);
    return found == members.end() ? std::nullopt : found->second.role;
}
}
