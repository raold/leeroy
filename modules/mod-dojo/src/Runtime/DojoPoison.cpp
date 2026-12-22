// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoPoison.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
#include "DojoHuman.h"
#include "DojoPoisonGeometry.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "Guild/HazardJob.h"
#include "Guild/RaidAssembly.h"
#include "Ai/Dungeon/DungeonClear/Util/DcRun.h"
#include "AccountMgr.h"
#include "AllSpellScript.h"
#include "AttackAction.h"
#include "MotionMaster.h"
#include "MoveSpline.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Corpse.h"
#include "Creature.h"
#include "Engine.h"
#include "Event.h"
#include "Formations.h"
#include "Group.h"
#include "GroupMgr.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "PathGenerator.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "AiObjectContext.h"
#include "PlayerScript.h"
#include "PlayerbotAIConfig.h"
#include "Spell.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "UnitScript.h"
#include "WaypointMgr.h"
#include "WorldScript.h"
#include <algorithm>
#include <array>
#include <map>
#include <cmath>
#include <list>
#include <mutex>
#include <set>
#include <sstream>
#include <utility>
#include <vector>

using nlohmann::json;
using namespace Acore::ChatCommands;
namespace
{
// The Naxxramas Construct Quarter's hall. The core's own lane table (instance_naxxramas.cpp, LivingPoisonDataList)
// summons Living Poison (16027) every 5 s at three points on the north wall, (3128.6,-3118.8), (3154.3,-3125.7) and
// (3175.4,-3134.9), and walks each south at 2.5 yards a second to (3130.3,-3156.5), (3144.8,-3158.4) and
// (3158.8,-3164.2), gone after about 15 s: the strip a clear walks through and parks in on its way from Patchwerk
// to Grobbulus, the owner's live failure (2026-12-05: dungeon-clear's target was Grobbulus, then Gluth, at each slime
// contact). Everything up to Patchwerk is set DONE and Patchwerk killed as setup, never earned, so the next boss is
// Grobbulus, beyond the hall. `cross` starts between the first two lane heads, so the clear walks the lanes' whole length;
// `rest`, `rez` and `rez-dc` start halfway down it, where the party parks. `clouds` is the humanizer's urgent case, away from the
// lanes (see CloudRounds); `follow` is its follow case, farther still (see WalkFirstMs). `lead-cross` is the
// owner's own lead with his party clamped against the trench's ledge and him across it (see LeadStandMs).
constexpr float CrossX = 3141.f, CrossY = -3121.f, CrossZ = 293.4f;  // between the first two lane heads, 8+ yards from both
constexpr float DoorX = 3149.f, DoorY = -3142.f, DoorZ = 293.4f;
constexpr float LaneEndY = -3162.f;
// `rez-solo` waits on the clear's own way out of the hall (the cross runs walked through it to (3225,-3208)), about
// 66 yards from where the rez case's body lies. Playerbots' own rez only looks for a dead member within twice its
// SpellDistance (57 yards) and in sight, and dungeon-clear is switched off once the body lies, so only group rez,
// which walks a rezzer in from up to 100 yards, can raise it. The body is the rez case's: halfway down the middle lane.
constexpr float SoloX = 3201.f, SoloY = -3190.f, SoloZ = 294.1f;
constexpr float SoloBodyX = DoorX + 2.5f, SoloBodyY = DoorY - 5.f;
constexpr float PatchwerkX = 3256.36f, PatchwerkY = -3230.33f;  // his spawn (world creature 128135)
constexpr std::array<char const*, 9> Names{"Dojotank", "Dojoguard", "Dojoheala", "Dojohealb", "Dojohealc",
    "Dojodpsa", "Dojodpsb", "Dojodpsd", "Dojodpse"};
// Case actions: the rest case wounds this member so Smart Rest latches the party where it stands; the rez case
// kills this one, so its body lies in the lane with the group's rezzers alive.
constexpr std::size_t Wounded = 5, Victim = 7;
constexpr uint32 LivingPoison = Dojo::Poison::LivingPoison;
constexpr uint32 ActionDelayMs = 1500, SetupDeadlineMs = 240000, LoginDeadlineMs = 120000;
constexpr float SlimeSpeed = 2.5f, BlastYards = 5.f;  // npc_living_poison: walks at 2.5 yd/s; Explode is 5 yd
constexpr uint32 CastGraceMs = 2000;
// `clouds`: a static ground zone with no landing deadline, the path where mod-leeroy's hazard exit waits the
// humanizer's urgent delay (HazardJob's ExitWaits) and nothing else of mod-leeroy moves the member (the run loads no
// mechanic table, poison.py). The party stands on the clear's way out of the hall (the rez-solo spot, about 50 yards
// from the lanes' ends, where no slime comes) and attacks a training dummy there under mod-leeroy's raid habits, so
// stock combat strategies compete wherever a member fights. The hazard exit needs no fight (mod-leeroy adds the
// non-combat avoid aoe to every aware member), so the case starts once every member is present, alive and placed,
// whatever the fight does (healers in Naxxramas stay out of it), and the receipt records the shares of member ticks in
// combat and fighting the dummy as covariates. From CloudFirstMs, every CloudRoundMs, Grobbulus's real poison cloud
// (Dojo::Poison::Cloud, its own script: the aura a second after it appears, a reach growing from 2 yards) is set under
// every living member, CloudRounds times; each goes CloudLifeMs after it appeared. Eight rounds of nine give the A/B
// its 30 urgent answers over 8 members in a single run.
constexpr uint32 CloudRounds = 8, CloudRoundMs = 10000, CloudLifeMs = 8000, CloudFirstMs = 3000;
constexpr uint32 PlaceDeadlineMs = 20000, SettleMs = 3000, ReengageMs = 3000;
constexpr float PlacedYards = 20.f;   // a member stands within this of the case's spot
constexpr std::size_t MaxAnswersKept = 64; // per member, for the A/B's latency quantiles
constexpr float DummyX = SoloX + 6.f, DummyY = SoloY - 2.5f;
// `follow`: the humanizer's follow delay (H2's normal class, HumanizerFollowHolds). It acts only through playerbots'
// own follow (the hazard filter's follow spot) for members whose master is the owner, and stands down while any walking
// hazard is in the member's snapshot, so neither `cross` (dungeon-clear moves the members, and the slimes walk) nor a
// spot near the lanes can show it. No clear: the members take his addN habits (mod-leeroy's RaidHabits: him as master,
// stock follow, the arrow formation), wait on the clear's way out of the hall while the setup kills Patchwerk, and are
// then set down at the walk's start in his room (DojoPoisonGeometry.h, WalkPoints, about 100 yards from every lane).
// From WalkFirstMs the owner walks a leg, stands WalkStopMs once he is there, and walks the next, WalkLegs times, as he
// moves through a dungeon. Each leg times every member at rest when he set out to its first move, from his first step
// and from its own fall-behind (the last tick stock follow's own test turned true before it: its formation spot beyond
// the formation's stop, which the humanizer's gate arms on), with what kept it busy then and the casts it began in
// between; 8 legs of 9 members give the A/B its 30 follow delays in a single run.
constexpr uint32 WalkFirstMs = 5000, WalkStopMs = 8000, LegDeadlineMs = 10000;
constexpr float LegArrivalYards = 2.f;
// `lead-cross`: the hazard filter's moving leg under the owner's own lead. On 2026-12-19 his party stood at the hall's
// ledge while the slimes walked: the spot pickers had clamped the bots onto it, and the filter held each bot on its
// spot because the navmesh cut every straight leg toward him. No clear: the members take his addN habits (as
// `follow`) and wait on the clear's way out of the hall while the setup kills Patchwerk, and on for the lanes: once a
// slime walks lane 1 where the moving leg reaches the clamps (DojoPoisonGeometry.h, LedgeSlimeDue), he is set down
// across the trench (LedgeOwner) and each member where the core's own clamp from its start (LedgeStarts) toward him
// stops, against the trench's ledge. He is made unattackable for the case, so no slime blows up on him: the
// real player dodges his own, and his party is what is judged. The lead begins on the first tick every member stands on
// its clamp: he stands LeadStandMs, then walks to his stop (MovePoint, as `follow`; a path cut short is walked on from
// where it ended, LeadMoveTries walks in all). The case records:
// - how many members stood against the ledge when the lead began (a straight raycast LedgeProbeYards toward the
//   member's own follow spot cut short, as the filter's first candidate meets it);
// - each member's longest hold (LeadHeld: no move while stock follow wants one and nothing keeps it busy);
// - when each member first came within LeadNearYards of him after his stop.
// It ends LeadNearEndMs after every living member is near him, or LeadAfterStopMs after his stop.
constexpr uint32 LeadDeadlineMs = 90000, LeadAfterStopMs = 20000, LeadNearEndMs = 3000;
// Each member's track of the lead, for reading what moves or holds it: one sample a second for the whole lead.
constexpr uint32 LeadTrackMs = 110000, LeadTrackEveryMs = 1000;
static_assert(LeadTrackMs >= LeadDeadlineMs + LeadAfterStopMs);
// Each sample's nearest living slime within LeadSlimeYards (Observe's reach) and the living slimes within the moving
// leg's reach (kHazardMovingNearYards), in the plane.
constexpr float LeadSlimeYards = 70.f, LeadSlimeNearYards = 20.f;
// The wait for the lanes before the party is set down, and how far round him it looks for their slimes from the clear's
// way out (lane 1's walk lies 78 to 100 yards off).
constexpr uint32 LeadSlimeWaitMs = 45000;
constexpr float LeadSlimeSearchYards = 110.f;
constexpr uint32 LeadMoveTries = 3, LeadMoveGraceMs = 1000;
constexpr float LeadStillYards = 0.05f; // a member with no spline that moved less than this in a tick did not move
constexpr float LedgeClampYards = 1.5f; // a member stands on its clamp within this

// The members' attack on the dummy, as mod-leeroy's dummy trials start theirs: playerbots' own attack action.
class DummyAttack : public AttackAction
{
public:
    explicit DummyAttack(PlayerbotAI* ai) : AttackAction(ai, "dojo dummy attack") { }
    bool Begin(Unit* target) { return Attack(target); }
};

// A position or distance in the lead's track, to a tenth of a yard.
double Tenth(float value)
{
    return std::round(double(value) * 10.0) / 10.0;
}

struct Death
{
    std::size_t slot;
    uint32 killer, atMs;
};
// A rez that STARTED (prepare succeeded): how near the nearest slime's walk comes to the body and to the caster, and
// when it gets there. Only the caster is judged (a raised player stands up where the caster stands); the body is
// reported.
struct RezStart
{
    uint32 id;
    std::size_t caster, target;
    uint32 spell, atMs, castMs;
    float bodyYards, casterYards;
    uint32 bodyArrivalMs, casterArrivalMs;
    bool casterUnsafe, bodyReached;
    float walked = 0.f, casterBodyYards = 0.f;  // from where it stood when the body fell; to the body at the start
};

// One cloud under one member, from its summon to its end.
struct CloudTrack
{
    ObjectGuid guid;
    std::size_t slot = 0;
    uint32 placedMs = 0;
    Dojo::Poison::CloudExposure exposure;
    // Read when its poison begins: the member's distance from the cloud's centre, its movement spline then, and the
    // walk to the reach's edge at its run speed (for the exit-based estimate of its reaction).
    float startDist = 0.f;
    uint32 startSpline = 0, walkMs = 0;
};

// One member's closed start of the follow case: its leg, how it ended, its time from his set-out (to its first move,
// or the leg's close), its own fall-behind (-1: never), whether it was carried over from the last leg, what kept it
// busy at its fall-behind and over its hold (FollowBusy bits, and the hold's last busy tick, -1: none), and the casts
// it began in that hold (the first FollowCastsKept, and how many).
struct FollowRecord
{
    uint32 leg = 0;
    Dojo::Poison::FollowMove end = Dojo::Poison::FollowMove::Moving;
    uint32 setoutMs = 0;
    int32 fallMs = -1;
    bool carried = false;
    uint8 busyFall = 0, busyHold = 0;
    int32 busyLastMs = -1;
    std::array<Dojo::Poison::FollowCast, Dojo::Poison::FollowCastsKept> casts{};
    uint32 castCount = 0;
};

char const* FollowEndName(Dojo::Poison::FollowMove end)
{
    using Dojo::Poison::FollowMove;
    switch (end)
    {
        case FollowMove::Moved: return "moved";
        case FollowMove::Still: return "still";
        case FollowMove::Arrived: return "arrived";
        case FollowMove::Lost: return "lost";
        case FollowMove::Moving: break;
    }
    return "moving";
}

struct Trial
{
    std::recursive_mutex mutex;
    std::array<ObjectGuid, Names.size()> actors{};
    ObjectGuid group;
    std::string token, scenario, state = "idle", failure;
    uint32 elapsed = 0, phaseMs = 0, observeMs = 0, samples = 0, maxGap = 0, instance = 0;
    uint32 poisonHits = 0, exposure = 0, slimeSeen = 0, parkSamples = 0, inParkSamples = 0, crossMs = 0;
    uint64 poisonDamage = 0;
    float maxSpread = 0.f, parkX = 0.f, parkY = 0.f, minSlime = 1000.f;
    bool active = false, ready = false, cleanup = false, humanGone = false, acted = false, crossed = false;
    bool wasDead[Names.size()]{}, memberCrossed[Names.size()]{}, latched = false, parkOpen = false;
    // Each member's crossing evidence, kept through cleanup for the final status: when it first reached the lanes' end
    // (observe ms, -1: never) and whether it was dead at the last observing sample.
    std::array<int32, Names.size()> crossedAtMs{};
    std::array<std::array<float, 2>, Names.size()> parkAt{}; // rest: where each member stood when the rest latched
    std::array<int, 15> setupBossStates{};
    uint32 setupMask = 0, latchMs = 0;
    std::array<uint32, Names.size()> hitsBySlot{}, raisedBySlot{};
    std::vector<Death> deaths;
    std::vector<RezStart> rezStarts;
    uint32 raised = 0, rezUnsafe = 0, raisedMs = 0, latchedSamples = 0, nextTrailMs = 0, wipedMs = 0, corridorCleared = 0;
    uint32 rezAttempts = 0, nextRezId = 1;
    bool patchwerkDead = false;
    // rez and rez-solo: dc off once the body lay; rez-solo also: every member's spot when the body fell and the
    // nearest other rezzer to the body then.
    std::array<std::array<float, 2>, Names.size()> fellAt{};
    float soloRezzerYards = 0.f;
    bool soloDcOff = false;
    // Rest: the first rest's length (observe ms from its latch to its release, or to the end while it holds) and its
    // samples; only that rest is judged.
    uint32 firstRestMs = 0, firstRestSamples = 0;
    std::vector<std::array<float, 3>> trail;
    std::map<uint32, std::pair<uint32, uint64>> damageBy;  // attacker entry (0: not a creature) -> hits, damage
    // clouds: the dummy, the clouds and each member's exposures by outcome (Dojo::Poison::CloudOutcome), how many
    // began with it inside, its answers (ms from the poison's start to the first step out: each kept, up to
    // MaxAnswersKept, and their sum and sum of squares), its walks back in, its time inside and the poison's hits on
    // it.
    // Covariates: member ticks, those in combat and those fighting the dummy (its victim).
    ObjectGuid dummy;
    std::vector<CloudTrack> clouds;
    uint32 cloudRound = 0, cloudsPlaced = 0, cloudsMissing = 0, cloudHits = 0, nextEngageMs = 0;
    uint64 cloudDamage = 0, memberTicks = 0, combatTicks = 0, dummyTicks = 0;
    bool cloudAuraSeen = false;
    std::array<uint32, Names.size()> exposures{}, answered{}, stayed{}, lost{}, died{}, clear{}, unstarted{},
        startedInside{}, entries{}, cloudHitsBySlot{}, moved{}, still{}, movingAtStart{};
    std::array<uint64, Names.size()> answerMs{}, answerMs2{}, insideMs{};
    // Per member: its exits (answers), its first movements (moves: the reaction, as his dodge is timed) and, for each
    // exit of a member that stood still at the poison's start, the exit less the walk to the edge (estimates).
    std::array<std::vector<uint32>, Names.size()> answers{}, moves{}, estimates{};
    // follow: the walk (legs set out, whether one is under way, when it set out and ended, how long each took him and
    // each closed leg's full window, from his set-out to the next) and each member's leg, where it stood, its spline
    // and its leg's number when the leg began, its starts by how they ended (Dojo::Poison::FollowMove), its first moves
    // (up to MaxAnswersKept) and a record of each closed start (FollowRecord, up to MaxAnswersKept). Covariates:
    // member ticks, those in combat.
    uint32 walkLeg = 0, legStartMs = 0, legEndMs = 0;
    bool walking = false;
    std::vector<uint32> legWalkMs, legWindowMs;
    std::array<Dojo::Poison::FollowLeg, Names.size()> legs{};
    std::array<std::array<float, 2>, Names.size()> legFrom{};
    std::array<uint32, Names.size()> legSpline{}, legIndex{}, followStarts{}, followMoved{}, followStill{},
        followArrived{}, followMoving{}, followLost{};
    std::array<std::vector<uint32>, Names.size()> followMoves{};
    std::array<std::vector<FollowRecord>, Names.size()> followRecords{};
    uint64 walkTicks = 0, walkCombatTicks = 0;
    // lead-cross: whether the lead began, when he first walked and when he stopped (observe ms, -1: not yet), his walks
    // and when the last began, how many members stood against the ledge when the lead began, and each member's: its
    // clamp, against the ledge then, its holds, where it stood last tick, where its hold under way and its longest
    // began, when it came near him after his stop (ms after it, -1: never), and how long, in the lead, stock follow
    // wanted it on while the navmesh cut short the leg toward its follow spot.
    bool leadSetOut = false, leadEnded = false;
    int32 leadStopMs = -1, leadWalkMs = -1;
    std::array<std::array<float, 3>, Names.size()> ledgeClamp{};
    uint32 leadMoves = 0, leadMoveMs = 0, ledgeMembers = 0;
    std::array<bool, Names.size()> ledgeAt{};
    std::array<Dojo::Poison::LeadHold, Names.size()> leadHolds{};
    std::array<std::array<float, 2>, Names.size()> leadLast{}, leadRunFrom{}, leadHoldAt{};
    std::array<int32, Names.size()> leadNear{};
    std::array<uint32, Names.size()> leadCutMs{};
    // Each member's combat time in the lead and when it first was in combat (observe ms, -1: never), and each creature
    // a member was in combat with: its entry, its spawn id (the world database's guid; 0 for a summon) and when a member
    // first was. A fight in the lead is the verdict's `lead_combat`, never a hold.
    struct LeadFought
    {
        uint32 entry = 0;
        ObjectGuid::LowType spawnId = 0;
        uint32 firstMs = 0;
    };
    std::array<uint32, Names.size()> leadCombatMs{};
    std::array<int32, Names.size()> leadCombatFrom{};
    std::map<ObjectGuid, LeadFought> leadFought;
    // The lead route's clear at set-down (ClearLeadRoute): his own path from his stand to his stop, its path type (-1:
    // none yet), the instance's spawn mode, every creature it killed (entry, spawn id, spawn mask) and any found alive in
    // the band when the lead was to begin (LeadRouteDead).
    std::vector<Dojo::Poison::PlanePoint> leadRoute;
    int32 leadRouteType = -1, leadRouteSpawnMode = -1;
    json leadRouteCleared = json::array(), leadRouteLive = json::array();
    // Each member's track (LeadTrackMs) and when its next sample is due (observe ms).
    std::array<json, Names.size()> leadTrack{};
    uint32 leadTrackNextMs = 0;
    // The wait for the lanes: when it set the party down (its phase's ms, -1: never), the slime's yards down lane 1
    // then (-1: none), and the most living slimes it saw at once.
    int32 leadSlimeWaitMs = -1;
    float leadSlimeAlong = -1.f;
    uint32 leadSlimesSeen = 0;

    Player* Actor(std::size_t i) const
    {
        auto* p = ObjectAccessor::FindConnectedPlayer(actors[i]);
        return p && p->IsInWorld() && !p->IsDuringRemoveFromWorld() && GET_PLAYERBOT_AI(p) ? p : nullptr;
    }
    int Slot(ObjectGuid guid) const
    {
        auto found = std::find(actors.begin(), actors.end(), guid);
        return found == actors.end() ? -1 : int(found - actors.begin());
    }
    void Phase(std::string const& next)
    {
        if (leadSetOut && !leadEnded && next == "cleanup") { leadEnded = true; LeadMark("end"); }
        state = next; phaseMs = 0;
    }
    void Fail(std::string const& why) { if (failure.empty()) failure = why; Phase("cleanup"); }

    std::string Start(std::string const& id, std::string const& how)
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        if (active || state == "cleanup_failed") return "fixture_busy";
        if (Dojo::State().plan.state != Dojo::RuntimeState::Armed || Dojo::State().manifest) return "fixture_not_armed";
        if (id.empty() || id.size() > 64 || id.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-") != std::string::npos)
            return "invalid_token";
        if (how != "cross" && how != "rest" && how != "rez" && how != "rez-dc" && how != "rez-solo" && how != "clouds" && how != "follow"
            && how != "lead-cross")
            return "invalid_case";
        uint32 const account = AccountMgr::GetId("RNDBOTDOJO");
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            actors[i] = sCharacterCache->GetCharacterGuidByName(Names[i]);
            if (!account || !actors[i] || sCharacterCache->GetCharacterAccountIdByGuid(actors[i]) != account)
                return "fixture_account_mismatch";
            if (ObjectAccessor::FindConnectedPlayer(actors[i])) return "fixture_already_online";
        }
        auto why = Dojo::BeginHumanFixture(id);
        if (!why.empty()) return why;
        token = id; scenario = how; failure.clear(); group.Clear();
        elapsed = phaseMs = observeMs = samples = maxGap = instance = 0;
        poisonHits = exposure = slimeSeen = parkSamples = inParkSamples = crossMs = raised = rezUnsafe = raisedMs = latchedSamples = 0;
        rezAttempts = 0; nextRezId = 1; crossedAtMs.fill(-1); patchwerkDead = false; firstRestMs = firstRestSamples = 0;
        poisonDamage = 0; corridorCleared = 0; damageBy.clear(); nextTrailMs = wipedMs = 0; trail.clear(); maxSpread = parkX = parkY = 0.f; minSlime = 1000.f;
        ready = cleanup = humanGone = acted = crossed = false;
        std::fill(std::begin(wasDead), std::end(wasDead), false);
        std::fill(std::begin(memberCrossed), std::end(memberCrossed), false);
        latched = parkOpen = false; parkAt = {}; latchMs = 0; setupBossStates.fill(-1); setupMask = 0;
        hitsBySlot = {}; raisedBySlot = {}; deaths.clear(); rezStarts.clear();
        fellAt = {}; soloRezzerYards = 0.f; soloDcOff = false;
        dummy.Clear(); clouds.clear(); cloudRound = cloudsPlaced = cloudsMissing = cloudHits = 0;
        nextEngageMs = 0; cloudDamage = memberTicks = combatTicks = dummyTicks = 0; cloudAuraSeen = false;
        exposures = {}; answered = {}; stayed = {}; lost = {}; died = {}; clear = {}; unstarted = {};
        startedInside = {}; entries = {}; cloudHitsBySlot = {}; answerMs = {}; answerMs2 = {}; insideMs = {};
        moved = {}; still = {}; movingAtStart = {};
        for (auto* lists : {&answers, &moves, &estimates, &followMoves})
            for (auto& list : *lists) list.clear();
        for (auto& list : followRecords) list.clear();
        walkLeg = legStartMs = legEndMs = 0; walking = false; legWalkMs.clear(); legWindowMs.clear(); legs = {};
        legFrom = {};
        legSpline = {}; legIndex = {}; followStarts = {}; followMoved = {}; followStill = {}; followArrived = {};
        followMoving = {}; followLost = {};
        walkTicks = walkCombatTicks = 0;
        leadSetOut = false; leadEnded = false; leadStopMs = leadWalkMs = -1; leadMoves = leadMoveMs = ledgeMembers = 0;
        ledgeAt = {}; ledgeClamp = {}; leadHolds = {};
        leadLast = {}; leadRunFrom = {}; leadHoldAt = {}; leadNear.fill(-1); leadCutMs = {};
        leadCombatMs = {}; leadCombatFrom.fill(-1); leadFought.clear();
        leadRoute.clear(); leadRouteType = leadRouteSpawnMode = -1;
        leadRouteCleared = json::array(); leadRouteLive = json::array();
        leadTrack.fill(json::array()); leadTrackNextMs = 0;
        leadSlimeWaitMs = -1; leadSlimeAlong = -1.f; leadSlimesSeen = 0;
        active = true;
        for (auto guid : actors) Dojo::LoginRaidFixture(guid);
        Phase("login");
        return "started";
    }

    bool Arrived(Player* human) const
    {
        if (!human || human->IsBeingTeleported() || human->GetMapId() != 533) return false;
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            auto* p = Actor(i);
            if (!p || p->IsBeingTeleported() || p->GetMap() != human->GetMap()) return false;
        }
        return true;
    }

    // What mod-leeroy gives a bot it fills a raid with (OfflineRaidJob's ApplyRaidHabits).
    static void RaidHabits(Player* p)
    {
        PlayerbotAI* ai = GET_PLAYERBOT_AI(p);
        ai->ResetStrategies();
        ai->ChangeStrategy("-follow", BOT_STATE_NON_COMBAT);
        ai->ChangeStrategy("-follow", BOT_STATE_COMBAT);
        if (!PlayerbotAI::IsTank(p, true) && !PlayerbotAI::IsHeal(p, true))
        {
            ai->ChangeStrategy("+wait for attack", BOT_STATE_COMBAT);
            ai->GetAiObjectContext()->GetValue<uint8>("wait for attack time")->Set(4);
        }
        if (sPlayerbotAIConfig.AutoAvoidAoe) ai->ChangeStrategy("+avoid aoe", BOT_STATE_COMBAT);
        // The live install runs Playerbots.BotCheats = "food,taxi,raid"; the isolated config keeps stock rules, so the
        // fixture gives its bots the two cheats that matter here: a bot never waits on a drink, and a taunt holds.
        ai->SetCheat(BotCheatMask(uint32(BotCheatMask::raid) | uint32(BotCheatMask::food)));
    }

    // The same message party chat sends: every member hears it, the elected tank leads.
    void DungeonClear(Player* human, bool on)
    {
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = Actor(i))
                GET_PLAYERBOT_AI(p)->DoSpecificAction(on ? "dc on" : "dc off", Event("dc", "", human), true);
    }

    Player* Leader() const
    {
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = Actor(i); p && p->IsAlive() && DcRun::Of(GET_PLAYERBOT_AI(p)).enabled) return p;
        return nullptr;
    }

    void WorldUpdate(uint32 diff)
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        if (!active) return;
        elapsed += diff; phaseMs += diff;
        if (state != "cleanup" && state != "logout" && elapsed > SetupDeadlineMs + 330000) Fail("poison_fixture_deadline");
        auto* human = Dojo::HumanFixture(token);
        if (state == "login")
        {
            auto why = Dojo::HumanFixtureError(token);
            if (!why.empty()) { Fail(why); return; }
            if (phaseMs > LoginDeadlineMs) { Fail("poison_login_timeout"); return; }
            if (!human) return;
            for (std::size_t i = 0; i < actors.size(); ++i) if (!Actor(i)) return;
            if (human->GetGroup() || human->GetLevel() != 80 || !human->IsAlive()) { Fail("unclean_human_fixture"); return; }
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (Actor(i)->GetGroup() || Actor(i)->GetLevel() != 80 || !Actor(i)->IsAlive())
                { Fail("unclean_poison_fixture"); return; }
            auto* party = new Group();
            if (!party->Create(human)) { delete party; Fail("fixture_group_creation"); return; }
            sGroupMgr->AddGroup(party); party->ConvertToRaid(); group = party->GetGUID();
            party->SetRaidDifficulty(RAID_DIFFICULTY_10MAN_NORMAL);
            human->SetRaidDifficulty(RAID_DIFFICULTY_10MAN_NORMAL);
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                auto* p = Actor(i);
                if (!party->AddMember(p)) { Fail("fixture_group_join"); return; }
                GET_PLAYERBOT_AI(p)->SetMaster(human);
                // The follow and lead-cross cases' party is his own addN group, as live forms it (GuildAdd: stock
                // follow under him); the others are a filled raid's.
                if (scenario == "follow" || scenario == "lead-cross") Leeroy::Guild::RaidHabits(p, human);
                else RaidHabits(p);
                p->SetRaidDifficulty(RAID_DIFFICULTY_10MAN_NORMAL);
                p->SetFullHealth();
                if (p->getPowerType() == POWER_MANA) p->SetPower(POWER_MANA, p->GetMaxPower(POWER_MANA));
            }
            // The raid's main tank is the leader the clear elects, as the offline job designates it.
            party->SetGroupMemberFlag(actors[0], true, MEMBER_FLAG_MAINTANK);
            bool const solo = scenario == "rez-solo" || scenario == "clouds" || scenario == "follow"
                || scenario == "lead-cross";
            float const startX = scenario == "cross" ? CrossX : solo ? SoloX : DoorX;
            float const startY = scenario == "cross" ? CrossY : solo ? SoloY : DoorY;
            float const startZ = scenario == "cross" ? CrossZ : solo ? SoloZ : DoorZ;
            parkX = startX; parkY = startY;
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (!Actor(i)->TeleportTo(533, startX + float(i % 3) * 2.5f, startY - float(i / 3) * 2.5f, startZ, 0.f))
                { Fail("fixture_teleport_refused"); return; }
            // The owner stands with his party, as he does live; he is a real player, so he is made unkillable here
            // and never counted: the finding is about his bots.
            human->SetMaxHealth(1000000); human->SetFullHealth();
            if (!human->TeleportTo(533, startX - 3.f, startY, startZ, 0.f)) { Fail("human_teleport_refused"); return; }
            Phase("arrive");
        }
        else if (state == "arrive")
        {
            if (!Arrived(human)) { if (phaseMs > 60000) Fail("poison_arrival_timeout"); return; }
            auto* instanceScript = human->GetInstanceScript();
            if (!instanceScript || instanceScript->GetEncounterCount() != 15) { Fail("naxx_instance_missing"); return; }
            // Setup, never earned kills: the encounters before Patchwerk's wing, as DojoNaxxPass sets them (script
            // indices Noth, Heigan, Loatheb, Anub'Rekhan, Faerlina, Maexxna, Razuvious) plus Gothik (11), so dc does
            // not detour to him, and Patchwerk (0), dead as he is when a live clear crosses the hall for Grobbulus.
            patchwerkDead = KillPatchwerk(human->GetMap());
            for (uint32 boss : {0u, 3u, 4u, 5u, 6u, 7u, 8u, 10u, 11u}) instanceScript->SetBossState(boss, DONE);
            // The clear reads the completed-encounter mask, in DBC order: Anub'Rekhan..Razuvious, Gothik and Patchwerk
            // (bit 9).
            instanceScript->SetCompletedEncountersMask(0x2ff, false);
            ClearCorridor(human->GetMap());
            instance = human->GetInstanceId();
            // What the setup left: the verdict requires exactly the intended encounters DONE, so a boss killed as
            // "trash" shows here.
            for (uint32 boss = 0; boss < 15; ++boss) setupBossStates[boss] = int(instanceScript->GetBossState(boss));
            setupMask = instanceScript->GetCompletedEncounterMask();
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                auto* p = Actor(i);
                if (p->GetInstanceId() != instance) { Fail("fixture_instance_mismatch"); return; }
            }
            if (phaseMs < 3000) return;  // let the grid, the hall's slimes and the members' own AI settle
            // A bot that fell a few yards in or buffed itself below Smart Rest's triggers would latch the party at once.
            TopUp();
            if (scenario == "clouds")
            {
                // No clear: the party fights the dummy where it stands, under its owner.
                Creature* target = human->SummonCreature(Dojo::Poison::TrainingDummy, DummyX, DummyY, SoloZ, 0.f,
                    TEMPSUMMON_MANUAL_DESPAWN);
                if (!target) { Fail("clouds_dummy_summon_failed"); return; }
                dummy = target->GetGUID();
                Phase("engage");
                return;
            }
            if (scenario == "follow")
            {
                // No clear: with Patchwerk dead, the party is set down at the walk's start in his room.
                PlaceWalk(human);
                Phase("gather");
                return;
            }
            if (scenario == "lead-cross")
            {
                // No clear: with Patchwerk dead, the party waits for the lanes where it stands; then he is set down
                // across the trench and the party against its ledge.
                Phase("stream");
                return;
            }
            DungeonClear(human, true);
            Phase("primed");
        }
        else if (state == "gather")
        {
            // The walk starts once he stands at its start and every member is there too, alive (after SettleMs), as
            // the clouds case starts on its spot.
            if (phaseMs >= PlaceDeadlineMs) { Fail("follow_party_not_placed"); return; }
            if (phaseMs < SettleMs) return;
            auto const& start = Dojo::Poison::WalkPoints[0];
            if (!human || human->IsBeingTeleported() || human->GetExactDist2d(start.x, start.y) > LegArrivalYards)
                return;
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                auto* p = Actor(i);
                if (!p || !p->IsAlive() || p->IsBeingTeleported() || p->GetInstanceId() != instance
                    || p->GetExactDist2d(start.x, start.y) > PlacedYards)
                    return;
            }
            ready = true; acted = true; observeMs = 0;
            Phase("observe");
        }
        else if (state == "stream")
        {
            // The lead waits for the lanes (DojoPoisonGeometry.h, LedgeSlimeDue): the party stays on the clear's way
            // out until a living slime walks lane 1 where the moving leg reaches the clamps, is topped up again as the
            // setup left it, and is set down. None within LeadSlimeWaitMs fails the run, with the most slimes it saw.
            if (phaseMs >= LeadSlimeWaitMs) { Fail("lead_slime_not_seen"); return; }
            if (!human || human->IsBeingTeleported()) return;
            std::list<Creature*> slimes;
            human->GetCreatureListWithEntryInGrid(slimes, LivingPoison, LeadSlimeSearchYards);
            uint32 alive = 0;
            Creature* due = nullptr;
            for (Creature* slime : slimes)
                if (slime && slime->IsAlive())
                {
                    ++alive;
                    if (!due && Dojo::Poison::LedgeSlimeDue(slime->GetPositionX(), slime->GetPositionY()))
                        due = slime;
                }
            leadSlimesSeen = std::max(leadSlimesSeen, alive);
            if (!due) return;
            leadSlimeWaitMs = int32(phaseMs);
            leadSlimeAlong = Dojo::Poison::LaneAt(due->GetPositionX(), due->GetPositionY(), 0).along;
            TopUp();
            if (!ClearLeadRoute(human)) return;
            if (!PlaceLedge(human)) return;
            Phase("ledge");
        }
        else if (state == "ledge")
        {
            // The lead begins on the first tick he stands across the trench and every member on its clamp, alive: with
            // him across it from the start, follow wants every member on at once, so there is no settle.
            if (phaseMs >= PlaceDeadlineMs) { Fail("lead_party_not_placed"); return; }
            auto const& owner = Dojo::Poison::LedgeOwner;
            if (!human || human->IsBeingTeleported() || human->GetExactDist2d(owner.x, owner.y) > LegArrivalYards)
                return;
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                auto* p = Actor(i);
                if (!p || !p->IsAlive() || p->IsBeingTeleported() || p->GetInstanceId() != instance
                    || p->GetExactDist2d(ledgeClamp[i][0], ledgeClamp[i][1]) > LedgeClampYards)
                    return;
            }
            if (!LeadRouteDead(human)) return;
            ready = true; acted = true; observeMs = 0;
            LeadBegin();
            Phase("observe");
        }
        else if (state == "engage")
        {
            // Every member attacks the dummy with playerbots' own attack, again every ReengageMs while out of combat.
            // The case starts after SettleMs once every member is present, alive and placed (within PlacedYards of
            // the spot); the fight itself is a covariate, never a gate.
            Creature* target = FindCreature(human, dummy);
            if (!target) { Fail("clouds_dummy_missing"); return; }
            if (phaseMs >= PlaceDeadlineMs) { Fail("clouds_party_not_placed"); return; }
            Engage(target, phaseMs);
            if (phaseMs < SettleMs) return;
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                auto* p = Actor(i);
                if (!p || !p->IsAlive() || p->IsBeingTeleported() || p->GetInstanceId() != instance
                    || p->GetExactDist2d(SoloX, SoloY) > PlacedYards)
                    return;
            }
            ready = true; acted = true; observeMs = 0; nextEngageMs = 0;
            Phase("observe");
        }
        else if (state == "primed")
        {
            if (!Leader()) { if (phaseMs > 5000) Fail("dungeon_clear_leader_missing"); return; }
            if (phaseMs < ActionDelayMs) return;
            // The case's stimulus comes after dc is leading, as it does when a member is hurt or dies on the road.
            if (scenario == "rest")
            {
                // Four members hurt and every caster dry, so Smart Rest holds the party in the lane for minutes.
                for (std::size_t i : {Wounded, std::size_t(1), std::size_t(3), std::size_t(6)})
                    if (auto* p = Actor(i)) p->SetHealth(std::max<uint32>(1, p->GetMaxHealth() * 3 / 10));
                for (std::size_t i = 0; i < actors.size(); ++i)
                    if (auto* p = Actor(i); p && p->getPowerType() == POWER_MANA) p->SetPower(POWER_MANA, p->GetMaxPower(POWER_MANA) / 20);
            }
            else if (scenario == "rez" || scenario == "rez-dc")
            {
                auto* p = Actor(Victim);
                if (p) { wasDead[Victim] = false; p->KillPlayer(); }
                // rez: dungeon-clear's own rez is switched off with the clear once the body lies, as in rez-solo, so it
                // cannot reach the body before group rez. rez-dc keeps the clear leading throughout (outcome only).
                if (scenario == "rez")
                {
                    DungeonClear(human, false);
                    soloDcOff = Leader() == nullptr;
                }
            }
            else if (scenario == "rez-solo")
            {
                // The member goes down in the middle lane, where the rez case's body lies, far from the party.
                auto* p = Actor(Victim);
                if (!p || !p->IsAlive()) { Fail("rez_solo_victim_missing"); return; }
                p->NearTeleportTo(SoloBodyX, SoloBodyY, DoorZ, 0.f);
                Phase("stage");
                return;
            }
            ready = true; acted = true; observeMs = 0;
            Phase("observe");
        }
        else if (state == "stage")
        {
            auto* p = Actor(Victim);
            if (!p || !p->IsAlive()) { Fail("rez_solo_victim_missing"); return; }
            if (p->IsBeingTeleported() || p->GetExactDist2d(SoloBodyX, SoloBodyY) > 3.f)
            {
                if (phaseMs > 10000) Fail("rez_solo_staging_timeout");
                return;
            }
            wasDead[Victim] = false;
            p->KillPlayer();
            // dungeon-clear's own rez is switched off with the clear (the party-chat `dc off`), once the body lies.
            DungeonClear(human, false);
            soloDcOff = Leader() == nullptr;
            // Where each member stood when the body fell, and the nearest other rezzer's distance to it as playerbots
            // measures its own rez's reach (Player::GetDistance).
            soloRezzerYards = 1000.f;
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (auto* member = Actor(i))
                {
                    fellAt[i] = {member->GetPositionX(), member->GetPositionY()};
                    uint8 const cls = member->getClass();
                    if (i != Victim && member->IsAlive()
                        && (cls == CLASS_PALADIN || cls == CLASS_PRIEST || cls == CLASS_SHAMAN || cls == CLASS_DRUID))
                        soloRezzerYards = std::min(soloRezzerYards, member->GetDistance(p));
                }
            ready = true; acted = true; observeMs = 0;
            Phase("observe");
        }
        else if (state == "observe")
        {
            FollowOwner(human);
            Observe(human, diff);
            if (scenario == "clouds" && state == "observe") CloudTick(human, diff);
            if (scenario == "follow" && state == "observe") WalkTick(human, diff);
            if (scenario == "lead-cross" && state == "observe") LeadTick(human, diff);
        }
        else if (state == "cleanup")
        {
            CloseClouds(human);
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                auto* p = Actor(i);
                CloseLeg(i, !p || !p->IsAlive());
            }
            if (human) DungeonClear(human, false);
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (auto* p = Actor(i))
                {
                    p->CombatStop(true);
                    GET_PLAYERBOT_AI(p)->SetMaster(nullptr);
                    GET_PLAYERBOT_AI(p)->ChangeStrategy("+passive,+stay", BOT_STATE_NON_COMBAT);
                    if (Group* g = p->GetGroup()) g->Disband();
                    if (!p->IsAlive()) { p->ResurrectPlayer(1.f); p->SpawnCorpseBones(); }
                    p->TeleportTo(0, -8949.95f, -132.493f, 83.5312f, 0.f);
                }
            if (human)
            {
                if (scenario == "lead-cross") human->RemoveUnitFlag(UNIT_FLAG_NON_ATTACKABLE);
                human->CombatStop(true);
                if (!human->IsAlive()) { human->ResurrectPlayer(1.f); human->SpawnCorpseBones(); }
                human->TeleportTo(0, -8949.95f, -132.493f, 83.5312f, 0.f);
            }
            Phase("logout");
        }
        else if (state == "logout")
        {
            bool online = false;
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (ObjectAccessor::FindConnectedPlayer(actors[i]))
                {
                    online = true;
                    auto* p = Actor(i);
                    if (p && !p->IsBeingTeleported() && p->GetMapId() == 0) Dojo::LogoutRaidFixture(actors[i]);
                }
            if (!humanGone && human && !human->IsBeingTeleported() && human->GetMapId() == 0)
                humanGone = Dojo::EndHumanFixture(token);
            if (!online && humanGone) { cleanup = true; active = false; Phase("done"); }
            else if (phaseMs >= 90000) { failure += "; fixture_cleanup_failed"; active = false; Phase("cleanup_failed"); }
        }
    }

    // Patchwerk, killed as setup (never credit): a live clear has killed him before it crosses the hall for Grobbulus.
    // True once his spawn is loaded and no living Patchwerk is left in the instance.
    static bool KillPatchwerk(Map* map)
    {
        map->LoadGrid(PatchwerkX, PatchwerkY);
        bool seen = false, alive = false;
        for (auto const& [spawnId, creature] : map->GetCreatureBySpawnIdStore())
            if (creature && creature->GetEntry() == Dojo::Poison::Patchwerk)
            {
                seen = true;
                if (creature->IsAlive())
                    Unit::Kill(creature, creature, false);
                alive = alive || creature->IsAlive();
            }
        return seen && !alive;
    }

    // The corridor from the south end to Patchwerk's door is what a live clear has already fought through when it
    // reaches the door; the party stands in it unarmed by nothing else here. Setup deaths, never credit.
    void ClearCorridor(Map* map)
    {
        using namespace Dojo::Poison;
        for (float x = CorridorMinX + 5.f; x <= CorridorMaxX; x += 40.f)
            for (float y = CorridorMinY + 10.f; y <= CorridorMaxY; y += 40.f) map->LoadGrid(x, y);
        for (auto const& [spawnId, creature] : map->GetCreatureBySpawnIdStore())
        {
            if (!creature || !creature->IsAlive() || creature->IsPet() || creature->IsTotem() || creature->IsTrigger()
                || creature->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE)  // the hall's spawner of the slimes is one
                || !creature->IsHostileToPlayers()
                || !KillableAsTrash(creature->GetEntry(), creature->IsDungeonBoss(), creature->GetPositionX(),
                    creature->GetPositionY()))
                continue;
            Unit::Kill(creature, creature, false);
            ++corridorCleared;
        }
    }

    // A creature of the fixture's instance by guid, looked up from the owner or any member still in it.
    Creature* FindCreature(Player* human, ObjectGuid guid) const
    {
        if (guid.IsEmpty()) return nullptr;
        WorldObject const* anchor = human && human->IsInWorld() && human->GetMapId() == 533 ? human : nullptr;
        for (std::size_t i = 0; !anchor && i < actors.size(); ++i)
            if (auto* p = Actor(i); p && p->GetMapId() == 533) anchor = p;
        Creature* found = anchor ? ObjectAccessor::GetCreature(*anchor, guid) : nullptr;
        return found && found->IsInWorld() ? found : nullptr;
    }

    // Members out of combat attack the dummy again (at most every ReengageMs of `clockMs`).
    void Engage(Creature* target, uint32 clockMs)
    {
        if (clockMs < nextEngageMs) return;
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = Actor(i); p && p->IsAlive() && !p->IsInCombat())
                DummyAttack(GET_PLAYERBOT_AI(p)).Begin(target);
        nextEngageMs = clockMs + ReengageMs;
    }

    // A cloud's exposure is over (`why`): its member's counts take it, by its outcome.
    void CloseCloud(CloudTrack& track, Dojo::Poison::CloudClose why)
    {
        using Dojo::Poison::CloudOutcome;
        if (track.exposure.ended) return;
        CloudOutcome const outcome = Dojo::Poison::CloudEnd(track.exposure, why);
        auto const& e = track.exposure;
        std::size_t const slot = track.slot;
        // Only the judged exposures (begun inside, not lost) give time inside, entries and reactions, so every count
        // the judge divides covers the same exposures.
        if (Dojo::Poison::CloudJudged(e, outcome))
        {
            insideMs[slot] += e.insideMs;
            entries[slot] += e.entries;
            switch (Dojo::Poison::CloudMoveOf(e))
            {
                case Dojo::Poison::CloudMove::Moving: ++movingAtStart[slot]; break;
                case Dojo::Poison::CloudMove::Moved:
                    ++moved[slot];
                    if (moves[slot].size() < MaxAnswersKept) moves[slot].push_back(e.moveMs);
                    break;
                case Dojo::Poison::CloudMove::Still: ++still[slot]; break;
            }
            if (outcome == CloudOutcome::Answered && !e.movingAtStart && estimates[slot].size() < MaxAnswersKept)
                estimates[slot].push_back(e.leaveMs > track.walkMs ? e.leaveMs - track.walkMs : 0);
        }
        startedInside[slot] += e.startedInside ? 1 : 0;
        switch (outcome)
        {
            case CloudOutcome::Answered:
                ++answered[slot];
                answerMs[slot] += e.leaveMs;
                answerMs2[slot] += uint64(e.leaveMs) * e.leaveMs;
                if (answers[slot].size() < MaxAnswersKept) answers[slot].push_back(e.leaveMs);
                break;
            case CloudOutcome::Stayed: ++stayed[slot]; break;
            case CloudOutcome::Lost: ++lost[slot]; break;
            case CloudOutcome::Died: ++died[slot]; break;
            case CloudOutcome::Clear: ++clear[slot]; break;
            case CloudOutcome::Unstarted: ++unstarted[slot]; break;
        }
    }

    // The case ends: every cloud and the dummy go, and every open exposure is counted.
    void CloseClouds(Player* human)
    {
        for (auto& track : clouds)
        {
            CloseCloud(track, Dojo::Poison::CloudClose::Expired);
            if (Creature* cloud = FindCreature(human, track.guid)) cloud->DespawnOrUnsummon();
        }
        if (Creature* target = FindCreature(human, dummy)) target->DespawnOrUnsummon();
        dummy.Clear();
    }

    // The clouds case's own tick, while it observes: the fight kept up, a round of clouds when due, every open
    // exposure sampled (inside: the cloud's own hit test, IsWithinDist3d with no extra distance, as its spell script's
    // target filter), and the end once the last round's clouds are gone.
    void CloudTick(Player* human, uint32 diff)
    {
        Creature* target = FindCreature(human, dummy);
        if (!target) { Fail("clouds_dummy_missing"); return; }
        Engage(target, observeMs);
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = Actor(i); p && p->IsAlive())
            {
                ++memberTicks;
                combatTicks += p->IsInCombat() ? 1 : 0;
                dummyTicks += p->GetVictim() == target ? 1 : 0;
            }
        if (cloudRound < CloudRounds && observeMs >= CloudFirstMs + cloudRound * CloudRoundMs)
        {
            ++cloudRound;
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (auto* p = Actor(i); p && p->IsAlive())
                {
                    Creature* cloud = target->SummonCreature(Dojo::Poison::Cloud, p->GetPositionX(), p->GetPositionY(),
                        p->GetPositionZ(), 0.f, TEMPSUMMON_TIMED_DESPAWN, CloudLifeMs);
                    if (!cloud) { ++cloudsMissing; continue; }
                    clouds.push_back({cloud->GetGUID(), i, observeMs, {}});
                    ++cloudsPlaced;
                    ++exposures[i];
                }
        }
        bool open = false;
        for (auto& track : clouds)
        {
            if (track.exposure.ended) continue;
            Creature* cloud = FindCreature(human, track.guid);
            auto* p = Actor(track.slot);
            if (!p || !p->IsAlive())
            {
                CloseCloud(track, Dojo::Poison::CloudClose::MemberDied);
                continue;
            }
            if (observeMs >= track.placedMs + CloudLifeMs)
            {
                CloseCloud(track, Dojo::Poison::CloudClose::Expired);
                continue;
            }
            if (!cloud || !cloud->IsAlive())
            {
                CloseCloud(track, Dojo::Poison::CloudClose::CloudGone);
                continue;
            }
            bool const poisonOn = cloud->HasAura(Dojo::Poison::CloudAura);
            cloudAuraSeen = cloudAuraSeen || poisonOn;
            float const reach = cloud->GetObjectSize(), nowDist = cloud->GetExactDist(p);
            if (poisonOn && !track.exposure.started)
            {
                // The poison begins: the member's distance from the centre, its spline, and its walk out (the reach
                // less that distance, at its run speed).
                track.startDist = nowDist;
                track.startSpline = p->movespline->GetId();
                float const speed = p->GetSpeed(MOVE_RUN);
                track.walkMs = speed > 0.f ? uint32(1000.f * std::max(0.f, reach - nowDist) / speed) : 0;
            }
            // A move out of the cloud (Dojo::Poison::MovesOut): a spline begun since the poison began that ends outside
            // the current reach, or MoveYards farther from the centre than at the start.
            bool const splineActive = !p->movespline->Finalized();
            Movement::Vector3 const dest = p->movespline->FinalDestination();
            float const destDist = splineActive ? cloud->GetExactDist(dest.x, dest.y, dest.z) : 0.f;
            bool const movedNow = track.exposure.started
                && Dojo::Poison::MovesOut(track.startDist, nowDist,
                    splineActive && p->movespline->GetId() != track.startSpline, destDist, reach);
            Dojo::Poison::CloudSample(track.exposure, poisonOn, cloud->IsWithinDist3d(p, 0.f), movedNow,
                Dojo::Poison::MovingOut(splineActive, destDist, reach), diff);
            open = true;
        }
        if (cloudRound >= CloudRounds && !open) Phase("cleanup");
    }

    // The follow case: the owner at the walk's start facing his first leg, his party a few yards behind him.
    void PlaceWalk(Player* human)
    {
        auto const& start = Dojo::Poison::WalkPoints[0];
        auto const& next = Dojo::Poison::WalkPoints[1];
        float const facing = Position::NormalizeOrientation(std::atan2(next.y - start.y, next.x - start.x));
        human->NearTeleportTo(start.x, start.y, start.z, facing);
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = Actor(i))
                p->NearTeleportTo(start.x - 3.f - float(i / 3) * 2.5f, start.y + float(int(i % 3) - 1) * 2.5f, start.z,
                    facing);
    }

    // A member's open leg ends (Dojo::Poison::FollowEnd): its counts and its record take it.
    void CloseLeg(std::size_t i, bool died)
    {
        using Dojo::Poison::FollowMove;
        if (!legs[i].open) return;
        auto const& leg = legs[i];
        FollowMove const end = Dojo::Poison::FollowEnd(legs[i], died);
        switch (end)
        {
            case FollowMove::Moved:
                ++followMoved[i];
                if (followMoves[i].size() < MaxAnswersKept) followMoves[i].push_back(leg.moveMs);
                break;
            case FollowMove::Still: ++followStill[i]; break;
            case FollowMove::Arrived: ++followArrived[i]; break;
            case FollowMove::Moving: ++followMoving[i]; break;
            case FollowMove::Lost: ++followLost[i]; break;
        }
        if (followRecords[i].size() < MaxAnswersKept)
            followRecords[i].push_back({legIndex[i], end, leg.moveMs, leg.fallMs, leg.carried, leg.busyFall,
                leg.busyHold, leg.busyLastMs, leg.casts, leg.castCount});
    }

    // Stock follow's own test (FollowAction::isUseful's, which the humanizer's FollowWaits mirrors): the member's
    // formation spot, as the formation gives it (no hazard filter: none is near the walk, and the filter's call would
    // arm the humanizer's gate), lies farther from it than the formation's stop distance, measured as stock measures it
    // (WorldObject::GetDistance, from the member's edge). A formation that follows a named target has no spot: never
    // away.
    // Stock follow's spot for a member: its formation's location under its master (none while the formation follows a
    // named target, or on another map). Playerbots asks mod-leeroy's hazard filter about this spot.
    static bool FollowSpot(Player* p, Position& spot)
    {
        PlayerbotAI* ai = GET_PLAYERBOT_AI(p);
        Formation* formation = ai ? ai->GetAiObjectContext()->GetValue<Formation*>("formation")->Get() : nullptr;
        if (!formation || !formation->GetTargetName().empty())
            return false;
        WorldLocation const loc = formation->GetLocation();
        if (Formation::IsNullLocation(loc) || loc.GetMapId() != p->GetMapId())
            return false;
        spot.Relocate(loc.GetPositionX(), loc.GetPositionY(), loc.GetPositionZ());
        return true;
    }

    static bool FollowAway(Player* p)
    {
        PlayerbotAI* ai = GET_PLAYERBOT_AI(p);
        Formation* formation = ai ? ai->GetAiObjectContext()->GetValue<Formation*>("formation")->Get() : nullptr;
        if (!formation || !formation->GetTargetName().empty())
            return false;
        WorldLocation const loc = formation->GetLocation();
        if (Formation::IsNullLocation(loc) || loc.GetMapId() != p->GetMapId())
            return false;
        return p->GetDistance(loc.GetPositionX(), loc.GetPositionY(), loc.GetPositionZ()) > formation->GetMaxDistance();
    }

    // What the walk's tick sees of a member: `moved` (FollowMoves), stock follow's test, what keeps it busy (seated, a
    // drink's regeneration aura, which a stand removes, a cast-time spell being cast, a channel) and the spell under way.
    static Dojo::Poison::FollowTick FollowNow(Player* p, bool moved)
    {
        bool drinking = false;
        for (AuraEffect const* effect : p->GetAuraEffectsByType(SPELL_AURA_MOD_POWER_REGEN))
            if (effect->GetSpellInfo()->AuraInterruptFlags & AURA_INTERRUPT_FLAG_NOT_SEATED)
            {
                drinking = true;
                break;
            }
        bool const casting = p->IsNonMeleeSpellCast(false, true, true);
        Spell const* const cast = casting ? p->GetCurrentSpell(CURRENT_GENERIC_SPELL) : nullptr;
        Spell const* const channel = p->GetCurrentSpell(CURRENT_CHANNELED_SPELL);
        Dojo::Poison::FollowTick tick;
        tick.moved = moved;
        tick.away = FollowAway(p);
        tick.busy = Dojo::Poison::FollowBusy(!p->IsStandState(), drinking, casting, channel != nullptr);
        tick.spell = cast ? cast->GetSpellInfo()->Id : channel ? channel->GetSpellInfo()->Id : 0;
        return tick;
    }

    // The follow case's own tick, while it observes: every open leg sampled (the member's first move since he set
    // out: a new spline that goes somewhere, or a step away from where it stood; a facing turn is neither; and, until
    // that move, stock follow's own test, what keeps it busy and the cast under way), the leg under way watched until
    // he stands at its end, the next set out once he has stood WalkStopMs, and the end after the last.
    void WalkTick(Player* human, uint32 diff)
    {
        using namespace Dojo::Poison;
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            auto* p = Actor(i);
            if (!p || !p->IsAlive())
            {
                CloseLeg(i, true);
                continue;
            }
            ++walkTicks;
            walkCombatTicks += p->IsInCombat() ? 1 : 0;
            if (!legs[i].open) continue;
            auto const& from = legFrom[i];
            bool const splineActive = !p->movespline->Finalized();
            Movement::Vector3 const dest = p->movespline->FinalDestination();
            float const destYards = splineActive ? std::hypot(dest.x - from[0], dest.y - from[1]) : 0.f;
            float const displaced = std::hypot(p->GetPositionX() - from[0], p->GetPositionY() - from[1]);
            if (!legs[i].atRest || legs[i].moved) continue;
            FollowSample(legs[i], FollowNow(p, FollowMoves(splineActive && p->movespline->GetId() != legSpline[i],
                destYards, displaced)), diff);
        }
        if (walking)
        {
            WalkPoint const& to = WalkPoints[WalkTarget(walkLeg - 1)];
            if (!human->movespline->Finalized())
            {
                if (observeMs > legStartMs + LegDeadlineMs) Fail("follow_leg_timeout");
                return;
            }
            if (human->GetExactDist2d(to.x, to.y) > LegArrivalYards) { Fail("follow_leg_unreached"); return; }
            walking = false;
            legEndMs = observeMs;
            legWalkMs.push_back(observeMs - legStartMs);
            return;
        }
        if (observeMs < (walkLeg ? legEndMs + WalkStopMs : WalkFirstMs)) return;
        // The leg that ends here: its whole window, the most any of its starts can measure (a member that never moved
        // has exactly this).
        if (walkLeg) legWindowMs.push_back(observeMs - legStartMs);
        for (std::size_t i = 0; i < actors.size(); ++i) CloseLeg(i, false);
        if (walkLeg >= WalkLegs) { Phase("cleanup"); return; }
        // He sets out: every living member's leg begins where it stands, at rest or still walking in, with what this
        // tick sees of it (a member already beyond its stop falls behind at his set-out).
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = Actor(i); p && p->IsAlive())
            {
                bool const splineActive = !p->movespline->Finalized();
                Movement::Vector3 const dest = p->movespline->FinalDestination();
                FollowTick const now = FollowNow(p, false);
                legs[i] = FollowBegin(FollowAtRest(splineActive, p->GetExactDist2d(dest.x, dest.y)), now.away, now.busy,
                    now.spell);
                legFrom[i] = {p->GetPositionX(), p->GetPositionY()};
                legSpline[i] = p->movespline->GetId();
                legIndex[i] = walkLeg;
                ++followStarts[i];
            }
        WalkPoint const& to = WalkPoints[WalkTarget(walkLeg)];
        human->GetMotionMaster()->MovePoint(0, to.x, to.y, to.z, FORCED_MOVEMENT_RUN);
        ++walkLeg;
        walking = true;
        legStartMs = observeMs;
    }

    // Every member at full health and mana.
    void TopUp()
    {
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = Actor(i))
            {
                p->SetFullHealth();
                if (p->getPowerType() == POWER_MANA) p->SetPower(POWER_MANA, p->GetMaxPower(POWER_MANA));
            }
    }

    // The lead-cross case: he stands across the trench, unattackable, and each member where the core's own clamp from
    // its start toward him stops (Map::CheckCollisionAndGetValidCoords, as live's spot pickers clamped them), facing
    // him. False, with the run failed, when a member is off his map, a clamp fails, or one lands out of the lanes' rule.
    bool PlaceLedge(Player* human)
    {
        using namespace Dojo::Poison;
        human->SetUnitFlag(UNIT_FLAG_NON_ATTACKABLE);
        float const rowX = (LedgeStarts.front().x + LedgeStarts.back().x) * 0.5f;
        human->NearTeleportTo(LedgeOwner.x, LedgeOwner.y, LedgeOwner.z,
            Position::NormalizeOrientation(std::atan2(LedgeStarts.front().y - LedgeOwner.y, rowX - LedgeOwner.x)));
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            auto* p = Actor(i);
            if (!p || p->GetMap() != human->GetMap()) { Fail("lead_party_not_placed"); return false; }
            WalkPoint const& start = LedgeStarts[i];
            float x = LedgeOwner.x, y = LedgeOwner.y, z = LedgeOwner.z;
            if (!human->GetMap()->CheckCollisionAndGetValidCoords(p, start.x, start.y, start.z, x, y, z))
            {
                Fail("lead_clamp_failed");
                return false;
            }
            if (!LedgeClampOk(x, y)) { Fail("lead_clamp_unsafe"); return false; }
            ledgeClamp[i] = {x, y, z};
            p->NearTeleportTo(x, y, z, Position::NormalizeOrientation(std::atan2(LedgeOwner.y - y, LedgeOwner.x - x)));
        }
        return true;
    }

    // Where a creature stands, where it spawned and every waypoint of its path, in the plane: a patrol is in the lead's
    // band if its walk ever brings it there.
    static std::vector<Dojo::Poison::PlanePoint> CreaturePlaces(Creature* c)
    {
        std::vector<Dojo::Poison::PlanePoint> places{{c->GetPositionX(), c->GetPositionY()}};
        if (CreatureData const* data = sObjectMgr->GetCreatureData(c->GetSpawnId()))
            places.push_back({data->posX, data->posY});
        if (uint32 const pathId = c->GetWaypointPath())
            if (WaypointPath const* path = sWaypointMgr->GetPath(pathId))
                for (WaypointNode const& node : path->Nodes)
                    places.push_back({node.X, node.Y});
        return places;
    }

    // Trash for the lead's route: alive, hostile to players and selectable, no pet, totem or trigger (the hall's
    // spawner of the slimes is not selectable), never a boss or a slime (DojoPoisonGeometry.h, KillableOnRoute).
    static bool RouteTrash(Creature* c)
    {
        return c && c->IsAlive() && !c->IsPet() && !c->IsTotem() && !c->IsTrigger()
            && !c->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE) && c->IsHostileToPlayers()
            && Dojo::Poison::KillableOnRoute(c->GetEntry(), c->IsDungeonBoss());
    }

    // At set-down, before the party is placed: his own path from his stand to his stop, as his MovePoint's
    // PathGenerator will give it, and every trash creature of the instance in the band round it (InLeadBand) killed,
    // patrols by their whole path, each kill listed. 2026-12-22: 05b95829's lead crossed the Construct quarter's trash
    // west of the corridor ClearCorridor clears, and its 0/3 judged the fight.
    bool ClearLeadRoute(Player* human)
    {
        using namespace Dojo::Poison;
        Map* map = human->GetMap();
        leadRouteSpawnMode = int32(map->GetSpawnMode());
        float minX = std::min(LedgeOwner.x, LedgeStop.x), maxX = std::max(LedgeOwner.x, LedgeStop.x);
        float minY = std::min(LedgeOwner.y, LedgeStop.y), maxY = std::max(LedgeOwner.y, LedgeStop.y);
        LoadBox(map, minX, maxX, minY, maxY);
        PathGenerator path(human);
        path.CalculatePath(LedgeOwner.x, LedgeOwner.y, LedgeOwner.z, LedgeStop.x, LedgeStop.y, LedgeStop.z, false);
        leadRouteType = int32(path.GetPathType());
        if (path.GetPathType() != PATHFIND_NORMAL || path.GetPath().size() < 2) { Fail("lead_route_path"); return false; }
        leadRoute.clear();
        for (auto const& point : path.GetPath())
        {
            leadRoute.push_back({point.x, point.y});
            minX = std::min(minX, point.x); maxX = std::max(maxX, point.x);
            minY = std::min(minY, point.y); maxY = std::max(maxY, point.y);
        }
        LoadBox(map, minX, maxX, minY, maxY);
        for (auto const& [spawnId, c] : map->GetCreatureBySpawnIdStore())
        {
            if (!(RouteTrash(c) && AnyInLeadBand(CreaturePlaces(c), leadRoute)))
                continue;
            CreatureData const* data = sObjectMgr->GetCreatureData(c->GetSpawnId());
            leadRouteCleared.push_back({{"entry", c->GetEntry()}, {"guid", c->GetSpawnId()},
                {"spawn_mask", data ? int(data->spawnMask) : 0}});
            Unit::Kill(c, c, false);
        }
        return true;
    }

    // Every grid (and its navmesh tile) within the stop's reach of a box, so its creatures are in the spawn store.
    static void LoadBox(Map* map, float minX, float maxX, float minY, float maxY)
    {
        using namespace Dojo::Poison;
        for (float x = minX - LeadStopClearYards; x <= maxX + LeadStopClearYards + 40.f; x += 40.f)
            for (float y = minY - LeadStopClearYards; y <= maxY + LeadStopClearYards + 40.f; y += 40.f) map->LoadGrid(x, y);
    }

    // On the tick the lead is to begin: no trash creature alive in the band. One alive (a respawn, a patrol the clear
    // missed) fails the run with what lived: plumbing, never a verdict.
    bool LeadRouteDead(Player* human)
    {
        for (auto const& [spawnId, c] : human->GetMap()->GetCreatureBySpawnIdStore())
            if (RouteTrash(c) && Dojo::Poison::AnyInLeadBand(CreaturePlaces(c), leadRoute))
                leadRouteLive.push_back({{"entry", c->GetEntry()}, {"guid", c->GetSpawnId()}});
        if (leadRouteLive.empty())
            return true;
        Fail("lead_route_live");
        return false;
    }

    // The hazard filter's first candidate, checked as the filter checks it: the leg LedgeProbeYards toward the
    // member's own follow spot (the spot playerbots asks the hazard filter about), a straight navmesh raycast. Cut short
    // (PATHFIND_INCOMPLETE), the member stands against the ledge. No follow spot, or one within the leg: it does not.
    static bool AgainstLedge(Player* p)
    {
        using namespace Dojo::Poison;
        Position spot;
        if (!FollowSpot(p, spot))
            return false;
        float const dx = spot.GetPositionX() - p->GetPositionX(), dy = spot.GetPositionY() - p->GetPositionY();
        float const yards = std::hypot(dx, dy);
        if (yards <= LedgeProbeYards)
            return false;
        float const part = LedgeProbeYards / yards;
        PathGenerator path(p);
        path.SetUseRaycast(true);
        path.CalculatePath(p->GetPositionX() + dx * part, p->GetPositionY() + dy * part, p->GetPositionZ());
        return (path.GetPathType() & PATHFIND_INCOMPLETE) != 0;
    }

    // The lead begins: the members against the ledge are counted, and each member's last spot is where it stands. He
    // walks LeadStandMs later (LeadTick).
    void LeadBegin()
    {
        ledgeMembers = 0;
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = Actor(i))
            {
                ledgeAt[i] = AgainstLedge(p);
                ledgeMembers += ledgeAt[i] ? 1 : 0;
                leadLast[i] = {p->GetPositionX(), p->GetPositionY()};
            }
        leadSetOut = true;
        LeadMark("begin");
    }

    // mod-leeroy logs its routes per minute, on one timer for every instance: flushed at each edge of the lead, with
    // the mark logged after the flush, its lines between this instance's begin and end marks count the lead alone
    // (the verdict's lead-scoped routes, no setup or cleanup in them). An early flush changes no hold: a member's hold
    // clock lives outside the window and survives it.
    void LeadMark(char const* at)
    {
        Leeroy::Guild::FlushHazardSummary();
        LOG_INFO("module.dojo", "dojo_poison_lead_mark map=533 instance={} at={}", instance, at);
    }

    // He walks for his stop (the server's own movement), from where he stands.
    void LeadWalk(Player* human)
    {
        using namespace Dojo::Poison;
        human->GetMotionMaster()->MovePoint(0, LedgeStop.x, LedgeStop.y, LedgeStop.z, FORCED_MOVEMENT_RUN);
        if (leadWalkMs < 0)
            leadWalkMs = int32(observeMs);
        ++leadMoves;
        leadMoveMs = observeMs;
    }

    // The lead-cross case's own tick, while it observes:
    // - each living member's hold (LeadHeld), where it began, and its first tick near him after his stop;
    // - his stand across the trench, then his walk watched to his stop, walked on from where it ended short;
    // - the end.
    void LeadTick(Player* human, uint32 diff)
    {
        using namespace Dojo::Poison;
        if (!human->HasUnitFlag(UNIT_FLAG_NON_ATTACKABLE))
            human->SetUnitFlag(UNIT_FLAG_NON_ATTACKABLE);
        bool everyone = true;
        bool const track = leadTrackNextMs <= LeadTrackMs && observeMs >= leadTrackNextMs;
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            auto* p = Actor(i);
            if (!p || !p->IsAlive())
            {
                leadHolds[i].runMs = 0;
                continue;
            }
            float const step = std::hypot(p->GetPositionX() - leadLast[i][0], p->GetPositionY() - leadLast[i][1]);
            leadLast[i] = {p->GetPositionX(), p->GetPositionY()};
            FollowTick const now = FollowNow(p, false);
            bool const moving = !p->movespline->Finalized() || step > LeadStillYards;
            if (track)
            {
                // Where it stands, its spline and where that goes, its motion type, what keeps it busy and stock
                // follow's test, as this tick sees them; the nearest living slime (its lane by the walk it stands on)
                // and the living slimes within the moving leg's reach in the plane, as the filter reads them.
                bool const spline = !p->movespline->Finalized();
                json dest = nullptr;
                if (spline)
                {
                    auto const to = p->movespline->FinalDestination();
                    dest = {Tenth(to.x), Tenth(to.y)};
                }
                json nearest = nullptr;
                int lane = 0;
                if (Creature* slime = p->FindNearestCreature(LivingPoison, LeadSlimeYards))
                {
                    nearest = Tenth(p->GetExactDist2d(slime));
                    lane = Dojo::Poison::SlimeLane(slime->GetPositionX(), slime->GetPositionY()) + 1;
                }
                std::list<Creature*> within;
                p->GetCreatureListWithEntryInGrid(within, LivingPoison, LeadSlimeNearYards + 1.f);
                uint32 const slimesNear = uint32(std::count_if(within.begin(), within.end(), [p](Creature* c)
                    { return c && c->IsAlive() && p->GetExactDist2d(c) <= LeadSlimeNearYards; }));
                leadTrack[i].push_back({{"ms", observeMs},
                    {"at", {Tenth(p->GetPositionX()), Tenth(p->GetPositionY())}}, {"spline", spline}, {"dest", dest},
                    {"motion", int(p->GetMotionMaster()->GetCurrentMovementGeneratorType())},
                    {"busy", now.busy}, {"away", now.away}, {"slime", nearest}, {"lane", lane},
                    {"slimes_near", slimesNear}});
            }
            // The navmesh's refusal met in the lead itself (review r1fix M11): stock follow wants the member on, and
            // the filter's straight candidate toward its follow spot is cut short.
            if (now.away && AgainstLedge(p))
                leadCutMs[i] += diff;
            if (p->IsInCombat())
            {
                leadCombatMs[i] += diff;
                if (leadCombatFrom[i] < 0) leadCombatFrom[i] = int32(observeMs);
                for (auto const& [other, ref] : p->GetCombatManager().GetPvECombatRefs())
                    if (Unit* unit = ref ? ref->GetOther(p) : nullptr)
                        if (Creature* c = unit->ToCreature())
                            leadFought.try_emplace(other, LeadFought{c->GetEntry(), c->GetSpawnId(), observeMs});
            }
            if (LeadSample(leadHolds[i], LeadHeld(moving, now.away, now.busy), diff))
                leadRunFrom[i] = leadLast[i];
            if (leadHolds[i].runMs && leadHolds[i].runMs == leadHolds[i].maxMs)
                leadHoldAt[i] = leadRunFrom[i];
            if (leadStopMs >= 0)
                LeadNear(leadNear[i], observeMs - uint32(leadStopMs), p->GetExactDist2d(human));
            everyone = everyone && leadNear[i] >= 0;
        }
        if (track)
            leadTrackNextMs += LeadTrackEveryMs;
        if (leadStopMs < 0)
        {
            if (observeMs > LeadDeadlineMs) { Fail("lead_owner_timeout"); return; }
            if (leadMoves == 0)
            {
                // He stands across the trench LeadStandMs before he walks.
                if (observeMs < LeadStandMs) return;
                LeadWalk(human);
                return;
            }
            // His spline starts on a later tick than the MovePoint that asks for it.
            if (observeMs < leadMoveMs + LeadMoveGraceMs || !human->movespline->Finalized())
                return;
            if (human->GetExactDist2d(LedgeStop.x, LedgeStop.y) <= LegArrivalYards)
            {
                leadStopMs = int32(observeMs);
                return;
            }
            if (leadMoves >= LeadMoveTries) { Fail("lead_owner_unreached"); return; }
            // A path cut at the pathfinder's length limit ends short: on from where he stands.
            LeadWalk(human);
            return;
        }
        uint32 const since = observeMs - uint32(leadStopMs);
        if ((everyone && since >= LeadNearEndMs) || since >= LeadAfterStopMs)
            Phase("cleanup");
    }

    // The owner walks with his party; the fixture's player has no client, so he is set down beside the leader.
    void FollowOwner(Player* human)
    {
        auto* leader = Leader();
        if (!human || !leader || human->IsBeingTeleported() || leader->IsBeingTeleported()) return;
        if (human->GetExactDist2d(leader) > 30.f)
            human->NearTeleportTo(leader->GetPositionX() - 2.f, leader->GetPositionY(), leader->GetPositionZ(), 0.f);
    }

    void Observe(Player* human, uint32 diff)
    {
        // A map change recalculates his health; the real player in this fixture is never what is measured.
        if (human && human->IsAlive() && human->GetMaxHealth() < 1000000) { human->SetMaxHealth(1000000); human->SetFullHealth(); }
        if (!human || !human->IsAlive()) { Fail("owner_lost"); return; }
        observeMs += diff; ++samples; maxGap = std::max(maxGap, diff);
        std::vector<Player*> living;
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            auto* p = Actor(i);
            if (!p) { Fail("fixture_disconnected"); return; }
            bool const dead = !p->IsAlive();
            if (wasDead[i] && !dead) { ++raised; ++raisedBySlot[i]; raisedMs = observeMs; }
            wasDead[i] = dead;
            if (!dead) living.push_back(p);
            if (p->GetMapId() != 533 || p->GetInstanceId() != instance) { if (!dead) { Fail("fixture_left_instance"); return; } }
            if (!dead && !memberCrossed[i] && p->GetPositionY() <= LaneEndY && p->GetPositionX() > 3100.f)
            {
                memberCrossed[i] = true;
                crossedAtMs[i] = int32(observeMs);
            }
            if (!dead && p->FindNearestCreature(LivingPoison, 5.f)) ++exposure;
            if (!dead) if (Creature* seen = p->FindNearestCreature(LivingPoison, 70.f))
            {
                ++slimeSeen;
                minSlime = std::min(minSlime, p->GetExactDist2d(seen));
            }
        }
        if (living.empty() && !wipedMs) wipedMs = observeMs;
        if (wipedMs && observeMs >= wipedMs + 20000) { Phase("cleanup"); return; }
        auto* leader = Leader();
        if (leader)
        {
            for (Player* p : living) maxSpread = std::max(maxSpread, p->GetExactDist2d(leader));
            if (!crossed && leader->GetPositionY() <= LaneEndY && leader->GetPositionX() > 3100.f) { crossed = true; crossMs = observeMs; }
            if (observeMs >= nextTrailMs && trail.size() < 160)
            {
                nextTrailMs = observeMs + 5000;
                trail.push_back({float(observeMs), leader->GetPositionX(), leader->GetPositionY()});
            }
        }
        // The rest case's park is where each member stood when the party latched Smart Rest (dc walks a little before
        // it latches, and the party is spread round its leader then), and only the first rest is judged: once it
        // releases, dc walks the party on and later rests are elsewhere. The other cases are judged against their start.
        bool const restHolds = scenario == "rest" && leader && DcRun::Of(GET_PLAYERBOT_AI(leader)).smartRestLatched;
        if (restHolds)
        {
            ++latchedSamples;
            if (!latched)
            {
                latched = parkOpen = true; latchMs = observeMs;
                parkX = leader->GetPositionX(); parkY = leader->GetPositionY();
                for (std::size_t i = 0; i < actors.size(); ++i)
                    if (auto* p = Actor(i)) parkAt[i] = {p->GetPositionX(), p->GetPositionY()};
                parkSamples = inParkSamples = 0;
            }
        }
        else if (latched)
            parkOpen = false;
        if (parkOpen)
        {
            ++firstRestSamples;
            firstRestMs = observeMs - latchMs;
        }
        if (scenario == "rest" && !parkOpen) living.clear();
        for (Player* p : living)
        {
            int const slot = Slot(p->GetGUID());
            float const x = scenario == "rest" && slot >= 0 ? parkAt[std::size_t(slot)][0] : parkX;
            float const y = scenario == "rest" && slot >= 0 ? parkAt[std::size_t(slot)][1] : parkY;
            ++parkSamples;
            if (std::hypot(p->GetPositionX() - x, p->GetPositionY() - y) <= 12.f) ++inParkSamples;
        }
        // Each case ends on its own evidence, then on a deadline. A crossing ends 5 s after every living member is past
        // the lanes' end, or when the completion window after the leader closes.
        if (scenario == "cross")
        {
            bool everyone = crossed;
            uint32 last = crossMs;
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (!wasDead[i])
                {
                    everyone = everyone && memberCrossed[i];
                    last = std::max(last, uint32(std::max<int32>(0, crossedAtMs[i])));
                }
            if (crossed ? (everyone ? observeMs >= last + 5000 : observeMs >= crossMs + Dojo::Poison::CrossWindowMs)
                        : observeMs >= 300000)
                Phase("cleanup");
        }
        else if (scenario == "rest" && observeMs >= 120000) Phase("cleanup");
        else if ((scenario == "rez" || scenario == "rez-dc" || scenario == "rez-solo") && (observeMs >= 200000 || (raised && observeMs > raisedMs + 8000
                && std::none_of(wasDead, wasDead + Names.size(), [](bool d) { return d; })))) Phase("cleanup");
    }

    json Status()
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        json bodies = json::array(), killed = json::array(), rez = json::array(), members = json::array();
        // Kept through cleanup: the final (`done`) status has no bodies, since the members are logged out by then.
        for (std::size_t i = 0; i < actors.size(); ++i)
            members.push_back({{"slot", i}, {"crossed", memberCrossed[i]}, {"crossed_ms", crossedAtMs[i]},
                {"dead_at_end", wasDead[i]}, {"guid", actors[i].GetCounter()}});
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = ObjectAccessor::FindConnectedPlayer(actors[i]))
            {
                bodies.push_back({{"slot", i}, {"name", Names[i]}, {"map", p->GetMapId()}, {"instance", p->GetInstanceId()},
                    {"alive", p->IsAlive()}, {"x", p->GetPositionX()}, {"y", p->GetPositionY()}, {"z", p->GetPositionZ()},
                    {"health_pct", p->GetHealthPct()}, {"mana_pct", p->getPowerType() == POWER_MANA ? p->GetPowerPct(POWER_MANA) : -1.f},
                    {"combat", p->IsInCombat()},
                    {"poison_hits", hitsBySlot[i]}, {"raised", raisedBySlot[i]}, {"crossed", memberCrossed[i]}});
                if (PlayerbotAI* ai = GET_PLAYERBOT_AI(p); ai && p->IsInWorld())
                {
                    json& row = bodies.back();
                    row["dc_enabled"] = DcRun::Of(ai).enabled;
                    row["stall"] = ai->GetAiObjectContext()->GetValue<std::string&>(DcKey::StallReason)->Get();
                    row["phase"] = ai->GetAiObjectContext()->GetValue<std::string&>(DcKey::Phase)->Get();
                    row["last_action"] = ai->GetCurrentEngine()
                        ? Dojo::Poison::LastActionTail(ai->GetCurrentEngine()->GetLastAction(), 80) : std::string();
                    row["moving"] = p->isMoving();
                    row["master"] = ai->GetMaster() ? ai->GetMaster()->GetName() : std::string("-");
                }
            }
        for (auto const& d : deaths)
            killed.push_back({{"slot", d.slot}, {"killer_entry", d.killer}, {"at_ms", d.atMs},
                {"by_living_poison", d.killer == LivingPoison}});
        for (auto const& c : rezStarts)
            rez.push_back({{"id", c.id}, {"caster", c.caster}, {"target", c.target}, {"spell", c.spell}, {"at_ms", c.atMs},
                {"cast_ms", c.castMs}, {"body_slime_yards", c.bodyYards}, {"caster_slime_yards", c.casterYards},
                {"body_slime_arrival_ms", c.bodyArrivalMs}, {"caster_slime_arrival_ms", c.casterArrivalMs},
                {"caster_unsafe", c.casterUnsafe}, {"body_reached", c.bodyReached},
                {"walked_yards", c.walked}, {"caster_body_yards", c.casterBodyYards}});
        json damageJson = json::array();
        for (auto const& [entry, hit] : damageBy) damageJson.push_back({{"entry", entry}, {"hits", hit.first}, {"damage", hit.second}});
        json cloudMembers = json::array();
        for (std::size_t i = 0; i < actors.size(); ++i)
            cloudMembers.push_back({{"slot", i}, {"guid", actors[i].GetCounter()}, {"exposures", exposures[i]},
                {"answered", answered[i]}, {"stayed", stayed[i]}, {"lost", lost[i]}, {"died", died[i]},
                {"clear", clear[i]}, {"unstarted", unstarted[i]}, {"started_inside", startedInside[i]},
                {"entries", entries[i]},
                {"answer_ms", answerMs[i]}, {"answer_ms2", answerMs2[i]}, {"answers", answers[i]},
                {"moved", moved[i]}, {"still", still[i]}, {"moving_at_start", movingAtStart[i]}, {"moves", moves[i]},
                {"estimates", estimates[i]},
                {"inside_ms", insideMs[i]}, {"hits", cloudHitsBySlot[i]}});
        json cloudsJson = {{"rounds", cloudRound}, {"placed", cloudsPlaced}, {"missing", cloudsMissing},
            {"aura_seen", cloudAuraSeen}, {"hits", cloudHits}, {"damage", cloudDamage},
            {"member_ticks", memberTicks}, {"combat_ticks", combatTicks}, {"dummy_ticks", dummyTicks},
            {"round_ms", CloudRoundMs}, {"life_ms", CloudLifeMs}, {"members", cloudMembers}};
        json followMembers = json::array();
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            json records = json::array();
            for (FollowRecord const& r : followRecords[i])
            {
                json casts = json::array();
                for (uint32 c = 0; c < std::min<uint32>(r.castCount, uint32(r.casts.size())); ++c)
                    casts.push_back({{"spell", r.casts[c].spell}, {"at_ms", r.casts[c].atMs}});
                records.push_back({{"leg", r.leg}, {"end", FollowEndName(r.end)}, {"setout_ms", r.setoutMs},
                    {"fall_ms", r.fallMs}, {"carried", r.carried}, {"busy_fall", r.busyFall},
                    {"busy_hold", r.busyHold}, {"busy_last_ms", r.busyLastMs}, {"casts", casts},
                    {"cast_count", r.castCount}});
            }
            followMembers.push_back({{"slot", i}, {"guid", actors[i].GetCounter()}, {"starts", followStarts[i]},
                {"moved", followMoved[i]}, {"still", followStill[i]}, {"arrived", followArrived[i]},
                {"moving", followMoving[i]}, {"lost", followLost[i]}, {"open", legs[i].open}, {"moves", followMoves[i]},
                {"records", records}});
        }
        json leadMembers = json::array();
        for (std::size_t i = 0; i < actors.size(); ++i)
            leadMembers.push_back({{"slot", i}, {"guid", actors[i].GetCounter()}, {"ledge", ledgeAt[i]},
                {"hold_max_ms", leadHolds[i].maxMs}, {"hold_at", leadHoldAt[i]}, {"near_ms", leadNear[i]},
                {"cut_ms", leadCutMs[i]}, {"combat_ms", leadCombatMs[i]}, {"combat_from_ms", leadCombatFrom[i]},
                {"track", leadTrack[i]}});
        std::vector<LeadFought> fought;
        for (auto const& [guid, f] : leadFought) fought.push_back(f);
        std::sort(fought.begin(), fought.end(), [](LeadFought const& a, LeadFought const& b)
            { return a.firstMs != b.firstMs ? a.firstMs < b.firstMs : a.spawnId < b.spawnId; });
        json leadRouteJson = {{"band_yards", Dojo::Poison::LeadRouteClearYards},
            {"stop_yards", Dojo::Poison::LeadStopClearYards}, {"path_type", leadRouteType},
            {"path_points", leadRoute.size()}, {"spawn_mode", leadRouteSpawnMode}, {"cleared", leadRouteCleared},
            {"live", leadRouteLive}};
        json leadFoughtJson = json::array();
        for (auto const& f : fought)
            leadFoughtJson.push_back({{"entry", f.entry}, {"guid", f.spawnId}, {"first_ms", f.firstMs}});
        json leadJson = {{"set_out", leadSetOut}, {"stop_ms", leadStopMs}, {"moves", leadMoves}, {"walk_ms", leadWalkMs},
            {"ledge_members", ledgeMembers}, {"stop", {Dojo::Poison::LedgeStop.x, Dojo::Poison::LedgeStop.y}},
            {"probe_yards", Dojo::Poison::LedgeProbeYards}, {"hold_limit_ms", Dojo::Poison::LeadHoldLimitMs},
            {"near_yards", Dojo::Poison::LeadNearYards}, {"near_within_ms", Dojo::Poison::LeadNearWithinMs},
            {"slime_wait_ms", leadSlimeWaitMs}, {"slime_along", leadSlimeAlong}, {"slimes_seen", leadSlimesSeen},
            {"slime_from_yards", Dojo::Poison::LedgeSlimeFromYards},
            {"slime_to_yards", Dojo::Poison::LedgeSlimeToYards}, {"combat", leadFoughtJson}, {"route", leadRouteJson},
            {"members", leadMembers}};
        json followJson = {{"legs", walkLeg}, {"planned", Dojo::Poison::WalkLegs}, {"leg_walk_ms", legWalkMs},
            {"leg_window_ms", legWindowMs}, {"stop_ms", WalkStopMs}, {"member_ticks", walkTicks},
            {"combat_ticks", walkCombatTicks}, {"members", followMembers}};
        return {{"kind", "dojo-poison-observation"}, {"format", 1}, {"token", token}, {"state", state},
            {"case", scenario}, {"failure", failure}, {"ready", ready}, {"cleanup", cleanup}, {"acted", acted},
            {"elapsed_ms", elapsed}, {"observe_ms", observeMs}, {"samples", samples}, {"max_gap_ms", maxGap},
            {"instance", instance}, {"poison_hit_events", poisonHits}, {"poison_damage", poisonDamage},
            {"exposure_samples", exposure}, {"slime_seen_samples", slimeSeen}, {"min_slime_yards", minSlime},
            {"crossed", crossed}, {"cross_ms", crossMs}, {"corridor_cleared", corridorCleared}, {"setup_boss_states", setupBossStates}, {"setup_completed_mask", setupMask},
            {"rest_latched", latched}, {"rest_latch_ms", latchMs}, {"latched_samples", latchedSamples},
            {"first_rest_ms", firstRestMs}, {"first_rest_samples", firstRestSamples}, {"patchwerk_dead", patchwerkDead}, {"trail", trail}, {"damage_by_entry", damageJson}, {"wiped_ms", wipedMs}, {"max_spread", maxSpread},
            {"park", {parkX, parkY}}, {"park_samples", parkSamples}, {"in_park_samples", inParkSamples},
            {"raised", raised}, {"raised_ms", raisedMs}, {"rez_starts_unsafe", rezUnsafe},
            {"solo", {{"dc_off", soloDcOff}, {"rezzer_yards", soloRezzerYards},
                {"stock_rez_reach", sPlayerbotAIConfig.SpellDistance * 2}, {"body", {SoloBodyX, SoloBodyY}},
                {"party", {SoloX, SoloY}}}}, {"rez_starts", rez}, {"rez_attempts", rezAttempts},
            {"deaths", killed}, {"bodies", bodies}, {"members", members}, {"clouds", cloudsJson},
            {"follow", followJson}, {"lead", leadJson}};
    }
};
Trial trial;
class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoPoisonCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{{"start", Start, SEC_CONSOLE, Console::Yes},
            {"status", Status, SEC_CONSOLE, Console::Yes}, {"abort", Abort, SEC_CONSOLE, Console::Yes}};
        static ChatCommandTable dojo{{"poison", commands}};
        return {{"dojo", dojo}};
    }
    static bool Start(ChatHandler* h, Tail args)
    {
        std::istringstream in{std::string(args)};
        std::string token, how, extra; in >> token >> how >> extra;
        if (!extra.empty())
            h->SendSysMessage("dojo poison: expected token cross|rest|rez|rez-dc|rez-solo|clouds|follow|lead-cross");
        else h->SendSysMessage("dojo poison: " + trial.Start(token, how));
        return true;
    }
    static bool Status(ChatHandler* h) { h->SendSysMessage("dojo-poison " + trial.Status().dump()); return true; }
    static bool Abort(ChatHandler* h)
    {
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.active) trial.Fail("aborted");
        h->SendSysMessage("dojo poison: cleanup requested");
        return true;
    }
};
class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoPoisonTicks", {WORLDHOOK_ON_UPDATE}) { }
    void OnUpdate(uint32 diff) override { trial.WorldUpdate(diff); }
};
class Effects : public UnitScript
{
public:
    Effects() : UnitScript("DojoPoisonEffects", true, {UNITHOOK_ON_DAMAGE, UNITHOOK_ON_UNIT_DEATH}) { }
    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override
    {
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.state != "observe" || !attacker || !victim || !damage) return;
        int const slot = trial.Slot(victim->GetGUID());
        if (slot < 0) return;
        auto& other = trial.damageBy[attacker->IsCreature() ? attacker->GetEntry() : 0u];
        ++other.first; other.second += damage;
        if (attacker->IsCreature() && attacker->GetEntry() == Dojo::Poison::Cloud)
        {
            ++trial.cloudHits; trial.cloudDamage += damage; ++trial.cloudHitsBySlot[slot];
        }
        if (!attacker->IsCreature() || attacker->GetEntry() != LivingPoison) return;
        ++trial.poisonHits; trial.poisonDamage += damage; ++trial.hitsBySlot[slot];
    }
    void OnUnitDeath(Unit* unit, Unit* killer) override
    {
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.state != "observe" || !unit) return;
        int const slot = trial.Slot(unit->GetGUID());
        if (slot < 0) return;
        trial.deaths.push_back({std::size_t(slot), killer && killer->IsCreature() ? killer->GetEntry() : 0u, trial.observeMs});
    }
};
// A rez is judged when it STARTS: a prepare that succeeded (OnSpellPrepare, after the spell computed its cast time). A
// prepare that is refused (CanPrepare seen, no OnSpellPrepare) is counted as an attempt only: a refusal never puts a
// caster in a slime's way. Each start is logged with its id, so the verdict can tell group rez's casts (its own
// `group_rez_cast` line follows at once, on the same thread) from dungeon-clear's and playerbots' own.
class Casts : public AllSpellScript
{
public:
    Casts() : AllSpellScript("DojoPoisonCasts", {ALLSPELLHOOK_CAN_PREPARE, ALLSPELLHOOK_ON_PREPARE}) { }

    static bool IsRez(SpellInfo const* info)
    {
        return info && (info->HasEffect(SPELL_EFFECT_RESURRECT) || info->HasEffect(SPELL_EFFECT_RESURRECT_NEW));
    }

    // The fixture's caster and body for a rez aimed at a fixture member, or none.
    static std::pair<Player*, Player*> Parties(Spell* spell, SpellCastTargets const& targets)
    {
        Player* player = spell->GetCaster() ? spell->GetCaster()->ToPlayer() : nullptr;
        if (!player || trial.Slot(player->GetGUID()) < 0) return {nullptr, nullptr};
        ObjectGuid targetGuid;
        if (Unit* unit = targets.GetUnitTarget()) targetGuid = unit->GetGUID();
        else if (Corpse* corpse = targets.GetCorpseTarget()) targetGuid = corpse->GetOwnerGUID();
        int const target = trial.Slot(targetGuid);
        return {player, target < 0 ? nullptr : trial.Actor(std::size_t(target))};
    }

    bool CanPrepare(Spell* spell, SpellCastTargets const* targets, AuraEffect const*) override
    {
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.state == "observe" && spell && targets && IsRez(spell->GetSpellInfo()) && Parties(spell, *targets).second)
            ++trial.rezAttempts;
        return true;
    }

    void OnSpellPrepare(Spell* spell, Unit*, SpellInfo const* info) override
    {
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.state != "observe" || !spell || !IsRez(info)) return;
        auto const [player, body] = Parties(spell, spell->m_targets);
        if (!player || !body) return;
        // The spell's own cast time, as CanPrepare would read it before Spell::prepare computes m_casttime.
        uint32 const castMs = info->CalcCastTime(spell->GetCaster(), spell);
        RezStart start{trial.nextRezId++, std::size_t(trial.Slot(player->GetGUID())), std::size_t(trial.Slot(body->GetGUID())),
            info->Id, trial.observeMs, castMs, 1000.f, 1000.f, 0, 0, false, false};
        std::list<Creature*> slimes;
        body->GetCreatureListWithEntryInGrid(slimes, LivingPoison, 60.f);
        player->GetCreatureListWithEntryInGrid(slimes, LivingPoison, 60.f);
        // The distinct live slimes it judged by, and how many were walking: the count to set beside group rez's own
        // scan line (`group_rez_scan`) for the same cast. Each round both bodies, so a slime may be listed twice.
        std::set<ObjectGuid> counted;
        uint32 slimesSeen = 0, slimesWalking = 0;
        for (Creature* slime : slimes)
        {
            if (!slime->IsAlive()) continue;
            if (counted.insert(slime->GetGUID()).second)
            {
                ++slimesSeen;
                if (slime->movespline && slime->movespline->Initialized() && !slime->movespline->Finalized())
                    ++slimesWalking;
            }
            float dx = slime->GetPositionX(), dy = slime->GetPositionY(), dz = 0.f;
            if (!slime->GetMotionMaster()->GetDestination(dx, dy, dz)) { dx = slime->GetPositionX(); dy = slime->GetPositionY(); }
            auto const atBody = Dojo::Poison::Threat(body->GetPositionX(), body->GetPositionY(), slime->GetPositionX(),
                slime->GetPositionY(), dx, dy, SlimeSpeed, castMs, BlastYards, CastGraceMs);
            auto const atCaster = Dojo::Poison::Threat(player->GetPositionX(), player->GetPositionY(), slime->GetPositionX(),
                slime->GetPositionY(), dx, dy, SlimeSpeed, castMs, BlastYards, CastGraceMs);
            if (atBody.yards < start.bodyYards) { start.bodyYards = atBody.yards; start.bodyArrivalMs = atBody.arrivalMs; }
            if (atCaster.yards < start.casterYards) { start.casterYards = atCaster.yards; start.casterArrivalMs = atCaster.arrivalMs; }
            start.casterUnsafe = start.casterUnsafe || atCaster.reaches;
            start.bodyReached = start.bodyReached || atBody.reaches;
        }
        auto const& fell = trial.fellAt[start.caster];
        start.walked = trial.scenario == "rez-solo"
            ? std::hypot(player->GetPositionX() - fell[0], player->GetPositionY() - fell[1]) : 0.f;
        start.casterBodyYards = player->GetExactDist2d(body);
        trial.rezStarts.push_back(start);
        if (start.casterUnsafe) ++trial.rezUnsafe;
        LOG_INFO("module.dojo", "dojo_poison_rez_start id={} caster_guid={} body_guid={} spell={} caster_unsafe={} slimes={} walking={}",
            start.id, player->GetGUID().GetCounter(), body->GetGUID().GetCounter(), info->Id, start.casterUnsafe ? 1 : 0,
            slimesSeen, slimesWalking);
    }
};
}
void AddSC_dojo_poison() { new Commands(); new Ticks(); new Effects(); new Casts(); }
#else
void AddSC_dojo_poison() { }
#endif
#else
void AddSC_dojo_poison() { }
#endif
