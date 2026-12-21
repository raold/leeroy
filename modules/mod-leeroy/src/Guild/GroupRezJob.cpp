// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "GroupRezJob.h"
#include "GuildPorts.h"
#include "HazardJob.h"
#include "LeeroyGroupRezPolicy.h"
#include "Realm/RealmPorts.h"
#include "CombatManager.h"
#include "Config.h"
#include "Creature.h"
#include "Event.h"
#include "Group.h"
#include "Log.h"
#include "Map.h"
#include "MotionMaster.h"
#include "PathGenerator.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "Spell.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "WorldPacket.h"
#include "WorldSession.h"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace Leeroy::Guild
{
namespace
{
// MovePoint id of a rezzer walking in to a body ("LRZ").
constexpr std::uint32_t kApproachPointId = 0x4c525a;
// Playerbots' AI is held this long on each second of a walk-in, so its follow does not undo it.
constexpr std::uint32_t kApproachHoldMs = 1500;
// A cast spot lies this far inside the rez spell's range of the body; up to one a sector round the body
// (HazardRezSpots) is tried on the navmesh when a new one is needed.
constexpr float kSpotMarginYards = 2.0f;
constexpr std::size_t kSpotTries = kHazardRezSectors;

bool enabled = true;
std::uint64_t releaseMs = kGroupRezDefaultReleaseSeconds * 1000ull;
std::uint32_t untilPass = 0;
// World thread only. Keyed by the dead member; dropped once they stand up or release.
std::map<std::uint32_t, GroupRezMemory> memories;
// Keyed by the rezzer: refusals and drinks hold for every body.
GroupRezCasters casters;
std::map<std::uint32_t, std::uint32_t> walkingTo; // rezzer -> body it was sent toward
std::map<std::uint32_t, HazardPoint> spotsAimed;   // rezzer -> the cast spot it was sent to (CastSpot), if any
std::set<std::pair<std::uint32_t, std::uint32_t>> spotsLogged;     // (body, rezzer)
std::map<GroupRezBlock, std::uint64_t> blocksLogged;
std::set<std::pair<std::uint32_t, std::uint32_t>> approachesLogged; // (body, rezzer)
std::set<std::pair<std::uint32_t, std::uint32_t>> drinksLogged;     // (body, rezzer)
std::map<std::pair<std::uint32_t, int>, std::uint64_t> refusalsLogged; // (rezzer, result) -> when
std::map<std::uint32_t, std::uint64_t> combatClearsLogged;           // rezzer -> when
std::uint64_t scanCastLoggedMs = 0, scanHazardLoggedMs = 0;          // group_rez_scan, by reason
// Another rez's start (RezStartVerdictFor, on map threads), all under startLock: the bodies group rez holds, written
// each pass on the world thread (NoteGroupRezClaim); the cast spot each of its rezzers was last given, kept while it
// holds and that rezzer asks again within kStartSpotMs; and when each refusal was last logged.
std::mutex startLock;
GroupRezClaims claims;
struct StartSpot
{
    HazardPoint spot;
    std::uint64_t at = 0;
};
constexpr std::uint64_t kStartSpotMs = 5000;
std::map<std::uint32_t, StartSpot> startSpots;                       // rezzer -> the spot it was given, when
std::map<std::pair<std::uint32_t, int>, std::uint64_t> startsLogged; // (rezzer, verdict) -> when

std::uint64_t NowMs()
{
    return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count());
}

bool IsRez(SpellInfo const* info)
{
    return info && (info->HasEffect(SPELL_EFFECT_RESURRECT) || info->HasEffect(SPELL_EFFECT_RESURRECT_NEW));
}

bool BeingRezzed(Player* body, std::vector<Player*> const& members)
{
    for (Player* member : members)
        if (Spell* spell = member->GetCurrentSpell(CURRENT_GENERIC_SPELL))
            if (spell->m_targets.GetUnitTargetGUID() == body->GetGUID() && IsRez(spell->GetSpellInfo()))
                return true;
    return false;
}

std::uint32_t KnownRez(Player* player)
{
    if (auto const* ranks = RezRanks(player->getClass()))
        for (auto spell : *ranks)
            if (player->HasSpell(spell))
                return spell;
    return 0;
}

std::string FenceCode(std::uint32_t guid)
{
    return Realm::RealmOwns(guid) ? std::string("busy:realm_owner") : Realm::NativeOwnershipReason(guid);
}

bool Fenced(std::uint32_t guid)
{
    return !FenceCode(guid).empty();
}

bool IsGroupBot(Player* player)
{
    return GET_PLAYERBOT_AI(player) && !IsSelfBot(player);
}

bool Grounded(Player* player)
{
    if (player->IsFalling())
        return false;
    float const ground = player->GetMapHeight(player->GetPositionX(), player->GetPositionY(), player->GetPositionZ());
    return ground > INVALID_HEIGHT && player->GetPositionZ() - ground <= kGroupRezGroundYards;
}

bool InFlightForm(Player* player)
{
    return player->GetShapeshiftForm() == FORM_FLIGHT || player->GetShapeshiftForm() == FORM_FLIGHT_EPIC;
}

// The enemy this combat reference holds the member to, when it is a real fight: a living unit on
// its map within kGroupRezEngagedYards that is not evading. Inside a dungeon the core never ends
// combat by distance (Player::Update ends it beyond the visibility range only outside one), so a
// reference to a creature a wing away, a reset encounter's trigger, say, keeps the flag up.
Unit* EngagedWith(Player* member, CombatReference const* ref)
{
    if (ref->IsSuppressedFor(member))
        return nullptr;
    Unit* other = ref->GetOther(member);
    if (!other || !other->IsInWorld() || !other->IsAlive() || other->GetMap() != member->GetMap())
        return nullptr;
    if (Creature* creature = other->ToCreature(); creature && creature->IsInEvadeMode())
        return nullptr;
    return member->IsWithinDistInMap(other, kGroupRezEngagedYards) ? other : nullptr;
}

// Calls see(enemy) for each enemy the member is really fighting; stops when it returns true.
template <typename See>
bool AnyEngaged(Player* member, See see)
{
    CombatManager const& combat = member->GetCombatManager();
    for (auto const& entry : combat.GetPvECombatRefs())
        if (Unit* enemy = EngagedWith(member, entry.second); enemy && see(enemy))
            return true;
    for (auto const& entry : combat.GetPvPCombatRefs())
        if (Unit* enemy = EngagedWith(member, entry.second); enemy && see(enemy))
            return true;
    return false;
}

// Someone of his group fights near the body: a member within kGroupRezCombatYards of it engaged
// with an enemy, or any member engaged with an enemy that close to it.
bool FightNear(Player* body, std::vector<Player*> const& members)
{
    for (Player* member : members)
    {
        if (!member->IsAlive() || !member->IsInCombat() || member->GetMap() != body->GetMap())
            continue;
        bool const near_body = member->IsWithinDistInMap(body, kGroupRezCombatYards);
        if (AnyEngaged(member, [&](Unit* enemy) { return near_body || enemy->IsWithinDistInMap(body, kGroupRezCombatYards); }))
            return true;
    }
    return false;
}

// A rezzer still flagged in combat by nothing it is fighting cannot cast an out-of-combat rez or
// drink. With no fight near the body, its references beyond kGroupRezEngagedYards are ended, as
// the core itself does outside dungeons (CombatManager::EndCombatBeyondRange).
void ClearStaleCombat(Player* rezzer, std::uint64_t now)
{
    if (!rezzer->IsInCombat() || AnyEngaged(rezzer, [](Unit*) { return true; }))
        return;
    auto const before = rezzer->GetCombatManager().GetPvECombatRefs().size();
    rezzer->GetCombatManager().EndCombatBeyondRange(kGroupRezEngagedYards, false);
    auto const after = rezzer->GetCombatManager().GetPvECombatRefs().size();
    std::uint32_t const guid = rezzer->GetGUID().GetCounter();
    auto& logged = combatClearsLogged[guid];
    if (before != after && (!logged || now - logged >= kGroupRezBlockLogMs))
    {
        logged = now;
        LOG_INFO("module.leeroy", "group_rez_combat_cleared guid={} refs={} in_combat={}", guid, before - after,
            rezzer->IsInCombat() ? 1 : 0);
    }
}

// As playerbots' CheckMountStateAction::Dismount: the cancel goes through the bot's session, whose
// SMSG_DISMOUNT puts it down at its feet; flight flags the mount left behind are cleared after.
void Dismount(Player* bot)
{
    if (bot->isMoving())
        bot->StopMoving();
    if (InFlightForm(bot))
        bot->RemoveAurasByType(SPELL_AURA_MOD_SHAPESHIFT);
    if (bot->IsMounted())
    {
        WorldPacket empty;
        bot->GetSession()->HandleCancelMountAuraOpcode(empty);
    }
    if (!bot->HasIncreaseMountedFlightSpeedAura() && !bot->HasFlyAura()
        && bot->HasUnitMovementFlag(MOVEMENTFLAG_FLYING | MOVEMENTFLAG_DISABLE_GRAVITY))
    {
        bot->RemoveUnitMovementFlag(MOVEMENTFLAG_FLYING | MOVEMENTFLAG_DISABLE_GRAVITY | MOVEMENTFLAG_CAN_FLY);
        if (!bot->IsRooted())
            bot->SendMovementFlagUpdate();
    }
}

SpellCastResult StartRez(Player* caster, Player* body, std::uint32_t spell)
{
    if (caster->IsMounted() || InFlightForm(caster))
        Dismount(caster);
    if (caster->GetShapeshiftForm() != FORM_NONE) // Shadowform, Ghost Wolf, a druid's forms
        caster->RemoveAurasByType(SPELL_AURA_MOD_SHAPESHIFT);
    // Playerbots waits out a cast in progress, so nothing walks it away mid-rez.
    caster->GetMotionMaster()->Clear();
    caster->StopMoving();
    if (!caster->IsStandState())
        caster->SetStandState(UNIT_STAND_STATE_STAND);
    caster->SetSelection(body->GetGUID());
    caster->SetFacingToObject(body);
    return caster->CastSpell(body, spell, false);
}

HazardPoint PointOf(WorldObject const* object)
{
    return {object->GetPositionX(), object->GetPositionY(), object->GetPositionZ()};
}

// Where a rezzer refused for a blast may cast from. The spot it already walks to (`aimed`) while it still holds
// (HazardRezSpotHolds on this scan) and the body sees it; else, of the spots out of every lane band its scan marks
// (HazardRezSpots, one a sector round the body), the first the navmesh reaches whose path ends within the spell's
// range of the body (less kSpotMarginYards), still out of the bands, and in sight of the body. None when there is no
// such spot, or no lane walker in the scan (a circling cloud is judged by its blast alone): it then walks to the body,
// as before.
std::optional<HazardPoint> CastSpot(Player* caster, Player* body, float castRange,
    std::vector<HazardBlaster> const& npcs, std::optional<HazardPoint> aimed)
{
    std::vector<HazardLaneBand> const bands = HazardLaneBands(npcs, caster->GetCombatReach());
    if (bands.empty())
        return std::nullopt;
    float const range = castRange - kSpotMarginYards;
    HazardPoint const at = PointOf(body);
    if (aimed && HazardRezSpotHolds(*aimed, at, range, bands) && body->IsWithinLOS(aimed->x, aimed->y, aimed->z))
        return aimed;
    for (HazardPoint const& spot : HazardRezSpots(PointOf(caster), at, range, bands, kSpotTries))
    {
        PathGenerator path(caster);
        path.CalculatePath(spot.x, spot.y, spot.z, false);
        if (path.GetPathType() & (PATHFIND_NOPATH | PATHFIND_SHORTCUT))
            continue;
        G3D::Vector3 const& end = path.GetActualEndPosition();
        HazardPoint const landed{end.x, end.y, end.z};
        if (body->GetExactDist(end.x, end.y, end.z) <= range && HazardOutOfBands(landed, bands)
            && body->IsWithinLOS(end.x, end.y, end.z))
            return landed;
    }
    return std::nullopt;
}

// Walks the rezzer to the body, or to `spot` (a cast spot CastSpot found), along the navmesh; the policy casts once
// it is within range and in sight. Its AI is held a little past the next pass so playerbots' follow does not take it
// back first. False when there is no path, or the path ends out of the spell's range of the body: a point move would
// then go in a straight line through walls or off a ledge.
bool Approach(Player* caster, Player* body, float castRange, std::optional<HazardPoint> spot = std::nullopt)
{
    std::uint32_t const id = caster->GetGUID().GetCounter();
    std::uint32_t const target = body->GetGUID().GetCounter();
    MotionMaster* motion = caster->GetMotionMaster();
    auto const sent = walkingTo.find(id);
    auto const aimed = spotsAimed.find(id);
    bool const sameAim = spot
        ? aimed != spotsAimed.end() && std::hypot(aimed->second.x - spot->x, aimed->second.y - spot->y) < 1.0f
        : aimed == spotsAimed.end();
    if (sent == walkingTo.end() || sent->second != target || !sameAim || !caster->isMoving()
        || motion->GetCurrentMovementGeneratorType() != POINT_MOTION_TYPE)
    {
        G3D::Vector3 end{spot ? spot->x : 0.0f, spot ? spot->y : 0.0f, spot ? spot->z : 0.0f};
        if (!spot)
        {
            PathGenerator path(caster);
            path.CalculatePath(body->GetPositionX(), body->GetPositionY(), body->GetPositionZ(), false);
            if (path.GetPathType() & (PATHFIND_NOPATH | PATHFIND_SHORTCUT))
                return false;
            end = path.GetActualEndPosition();
            if (body->GetExactDist(end.x, end.y, end.z) > castRange)
                return false;
        }
        if (!caster->IsStandState())
            caster->SetStandState(UNIT_STAND_STATE_STAND);
        motion->MovePoint(kApproachPointId, end.x, end.y, end.z, FORCED_MOVEMENT_NONE, 0.0f, 0.0f, true, false);
        walkingTo[id] = target;
        if (spot)
            spotsAimed[id] = *spot;
        else
            spotsAimed.erase(id);
    }
    // Held (ReleaseThreatenedWalkers lets it go the moment a moving npc threatens it, for the hazard exit to step it
    // aside: left free near a lane regardless, follow took the walk back each tick and it never came into range).
    if (PlayerbotAI* ai = GET_PLAYERBOT_AI(caster))
        ai->SetNextCheckDelay(kApproachHoldMs);
    return true;
}

// Playerbots' own drink action (its food cheat sits the bot down to regain mana); a mount or form
// that forbids drinking is dropped first.
bool Drink(Player* caster)
{
    PlayerbotAI* ai = GET_PLAYERBOT_AI(caster);
    if (!ai)
        return false;
    if (caster->IsMounted() || InFlightForm(caster))
        Dismount(caster);
    if (caster->GetShapeshiftForm() != FORM_NONE)
        caster->RemoveAurasByType(SPELL_AURA_MOD_SHAPESHIFT);
    return ai->DoSpecificAction("drink", Event("leeroy"), true);
}

bool TransientRefusal(SpellCastResult result)
{
    return result == SPELL_FAILED_NOT_READY || result == SPELL_FAILED_SPELL_IN_PROGRESS
        || result == SPELL_FAILED_MOVING;
}

// As playerbots' AutoReleaseSpiritAction, which releases a bot farther than 100 yards from him.
void Release(Player* bot)
{
    bot->DurabilityRepairAll(false, 1.0f, false);
    WorldPacket packet(CMSG_REPOP_REQUEST);
    packet << uint8(0);
    bot->GetSession()->HandleRepopRequestOpcode(packet);
}

void Forget()
{
    memories.clear();
    casters.clear();
    walkingTo.clear();
    spotsAimed.clear();
    spotsLogged.clear();
    blocksLogged.clear();
    approachesLogged.clear();
    drinksLogged.clear();
    refusalsLogged.clear();
    combatClearsLogged.clear();
    scanCastLoggedMs = scanHazardLoggedMs = 0;
    std::lock_guard<std::mutex> lock(startLock);
    claims.clear();
}

struct Rezzer
{
    Player* player = nullptr;
    std::uint32_t spell = 0;
    SpellInfo const* info = nullptr;
};
}

void ReloadGroupRez()
{
    enabled = sConfigMgr->GetOption<bool>("Leeroy.GroupRez.Enable", true);
    auto seconds = sConfigMgr->GetOption<std::uint32_t>("Leeroy.GroupRez.ReleaseSeconds",
        kGroupRezDefaultReleaseSeconds);
    releaseMs = std::min<std::uint32_t>(seconds, 600) * 1000ull;
    untilPass = 0;
}

namespace
{
// Every world tick: a walker whose AI the walk-in holds is let go once a moving npc threatens it (HazardThreatenedFor),
// so the hazard exit can step it aside before the hold runs out.
void ReleaseThreatenedWalkers()
{
    for (auto const& item : walkingTo)
        if (Player* bot = FindOnline(item.first))
            if (PlayerbotAI* ai = GET_PLAYERBOT_AI(bot); ai && ai->IsActionDurationActive() && HazardThreatenedFor(bot))
                ai->SetNextCheckDelay(0);
}
}

void TickGroupRez(std::uint32_t diffMs)
{
    if (!enabled || !GuildEnabled())
    {
        Forget();
        return;
    }
    ReleaseThreatenedWalkers();
    if (diffMs < untilPass) { untilPass -= diffMs; return; }
    untilPass = 1000;

    std::uint32_t const human = HumanGuid();
    Player* owner = human ? FindOnline(human) : nullptr;
    Group* group = owner ? owner->GetGroup() : nullptr;
    if (!group || group->isBGGroup() || group->isBFGroup())
    {
        Forget();
        return;
    }
    std::vector<Player*> members;
    for (GroupReference* ref = group->GetFirstMember(); ref; ref = ref->next())
        if (Player* member = ref->GetSource(); member && FindOnline(member->GetGUID().GetCounter()) == member)
            members.push_back(member);

    std::map<std::uint32_t, Rezzer> rezzers;
    for (Player* member : members)
        if (member->IsAlive() && IsGroupBot(member))
            if (std::uint32_t const spell = KnownRez(member))
                if (SpellInfo const* info = sSpellMgr->GetSpellInfo(spell))
                    rezzers.emplace(member->GetGUID().GetCounter(), Rezzer{member, spell, info});

    // A rezzer walking in to one body is not taken for another.
    std::map<std::uint32_t, std::uint32_t> claimed;
    for (auto const& [body, memory] : memories)
        if (memory.approachCaster)
            claimed.emplace(*memory.approachCaster, body);

    auto const now = NowMs();
    // One scan a rezzer a pass, at the moment of asking (HazardBlastersNear): what may come for it where it stands.
    std::map<std::uint32_t, std::vector<HazardBlaster>> scans;
    std::map<std::uint32_t, HazardScanSkips> skipped;
    auto const scanOf = [&](Player* rezzer) -> std::vector<HazardBlaster> const&
    {
        std::uint32_t const id = rezzer->GetGUID().GetCounter();
        auto const [found, fresh] = scans.try_emplace(id);
        if (fresh)
            found->second = HazardBlastersNear(rezzer, &skipped[id]);
        return found->second;
    };
    // What that scan held when group rez began a cast (only where it saw an npc of the proximity list) or refused one
    // for a slime, once a minute each (counts only): the counts the start check read (HazardCountScan) and the npcs
    // the scan passed over, by why. Follow logs the same counts (`hazard_follow_scan`).
    auto const noteScan = [&](char const* reason, std::uint64_t& logged, Player* rezzer, Player* body,
                              SpellInfo const* info)
    {
        std::vector<HazardBlaster> const& npcs = scanOf(rezzer);
        HazardScanSkips const& skips = skipped[rezzer->GetGUID().GetCounter()];
        bool const hazard = std::string_view(reason) == "hazard";
        if (!hazard && npcs.empty() && !skips.beyond && !skips.phase && !skips.friendly && !skips.standing)
            return;
        if (logged && now - logged < kGroupRezBlockLogMs)
            return;
        logged = now;
        HazardScanCounts const counts = HazardCountScan(PointOf(rezzer), npcs, rezzer->GetCombatReach(),
            static_cast<float>(info->CalcCastTime(rezzer)) / 1000.0f + kHazardEscapeAfterCast);
        LOG_INFO("module.leeroy",
            "group_rez_scan reason={} caster={} body={} blasters={} walkers={} lane_walkers={} refused={} blast={} "
            "band={} beyond={} phase={} friendly={} standing={}",
            reason, rezzer->GetGUID().GetCounter(), body->GetGUID().GetCounter(), counts.blasters, counts.walkers,
            counts.laneWalkers, (counts.blast || counts.band) ? 1 : 0, counts.blast ? 1 : 0, counts.band ? 1 : 0,
            skips.beyond, skips.phase, skips.friendly, skips.standing);
    };
    std::set<std::uint32_t> lying, used;
    std::set<std::uint32_t> walkingOn; // rezzers in range walking on past a slime, on no approach clock
    std::map<GroupRezBlock, std::uint32_t> blocked;
    std::set<std::string> fences;
    for (Player* body : members)
    {
        if (body->IsAlive() || body->HasPlayerFlag(PLAYER_FLAGS_GHOST) || body->InBattleground() || body->InArena())
            continue;
        std::uint32_t const guid = body->GetGUID().GetCounter();
        bool const isOwner = guid == human;
        if (!isOwner && !IsGroupBot(body))
            continue; // another real player rezzes or releases themselves
        lying.insert(guid);

        GroupRezBody state;
        state.bot = !isOwner;
        state.instance = body->GetMap()->Instanceable();
        state.requested = body->isResurrectRequested();
        state.selfRes = body->GetUInt32Value(PLAYER_SELF_RES_SPELL) != 0;
        std::string const fence = FenceCode(guid);
        state.fenced = !fence.empty();
        state.rezzing = BeingRezzed(body, members);
        bool const fight = FightNear(body, members);

        std::vector<GroupRezCandidate> candidates;
        std::map<std::uint32_t, Rezzer const*> byGuid;
        if (!fight && !state.fenced && !state.requested && !state.rezzing && !state.selfRes)
            for (auto const& [id, rezzer] : rezzers)
            {
                Player* member = rezzer.player;
                if (member->GetMap() != body->GetMap())
                    continue;
                GroupRezCandidate candidate;
                candidate.guid = id;
                candidate.distance = member->GetDistance(body);
                candidate.fenced = Fenced(id);
                if (candidate.distance <= kGroupRezReachYards && !candidate.fenced)
                    ClearStaleCombat(member, now);
                candidate.castRange = rezzer.info->GetMaxRange(true);
                candidate.los = candidate.distance <= candidate.castRange && member->IsWithinLOSInMap(body);
                candidate.mounted = member->IsMounted() || InFlightForm(member);
                candidate.grounded = !candidate.mounted || Grounded(member);
                candidate.combat = member->IsInCombat();
                auto const other = claimed.find(id);
                candidate.busy = member->IsNonMeleeSpellCast(false) || member->GetVehicle() || member->IsInFlight()
                    || member->IsBeingTeleported() || used.contains(id)
                    || (other != claimed.end() && other->second != guid);
                // It cannot move while it casts: no rez begins where a walking npc's blast reaches it before the cast
                // and the escape after it end, nor in a lane band, judged on a scan made now.
                candidate.hazard = candidate.distance <= kGroupRezReachYards
                    && HazardRezStartRefused(PointOf(member), scanOf(member), member->GetCombatReach(),
                        static_cast<float>(rezzer.info->CalcCastTime(member)) / 1000.0f + kHazardEscapeAfterCast);
                auto const power = Powers(rezzer.info->PowerType);
                if (power < MAX_POWERS)
                {
                    candidate.mana = member->GetPower(power);
                    candidate.manaCost = static_cast<std::uint32_t>(
                        std::max(0, rezzer.info->CalcPowerCost(member, rezzer.info->GetSchoolMask())));
                }
                candidates.push_back(candidate);
                byGuid.emplace(id, &rezzer);
            }

        auto decision = DecideGroupRez(state, fight, candidates, memories[guid], casters, now, releaseMs);
        if (decision.block != GroupRezBlock::None)
        {
            ++blocked[decision.block];
            if (decision.block == GroupRezBlock::Fenced)
                fences.insert(fence);
        }
        bool transient = false; // this pass's cast refused for a moment (TransientRefusal)
        switch (decision.step)
        {
            case GroupRezStep::Release:
                LOG_INFO("module.leeroy", "group_rez_released guid={} quiet_ms={}", guid,
                    now - memories[guid].quietSince.value_or(now));
                Release(body);
                memories.erase(guid);
                break;
            case GroupRezStep::Approach:
            {
                Rezzer const& rezzer = *byGuid.at(decision.caster);
                // Refused for a blast where it stands: to a spot out of the slimes' lanes, else to the body.
                std::optional<HazardPoint> aimed;
                if (auto const sent = walkingTo.find(decision.caster); sent != walkingTo.end() && sent->second == guid)
                    if (auto const spotAimed = spotsAimed.find(decision.caster); spotAimed != spotsAimed.end())
                        aimed = spotAimed->second;
                std::optional<HazardPoint> const spot = decision.block == GroupRezBlock::Hazard
                    ? CastSpot(rezzer.player, body, rezzer.info->GetMaxRange(true), scanOf(rezzer.player), aimed)
                    : std::nullopt;
                if (decision.block == GroupRezBlock::Hazard)
                    noteScan("hazard", scanHazardLoggedMs, rezzer.player, body, rezzer.info);
                bool const path = Approach(rezzer.player, body, rezzer.info->GetMaxRange(true), spot);
                if (spot && spotsLogged.emplace(guid, decision.caster).second)
                    LOG_INFO("module.leeroy", "group_rez_spot guid={} body={} yards={}", decision.caster, guid,
                        static_cast<int>(rezzer.player->GetDistance(spot->x, spot->y, spot->z)));
                used.insert(decision.caster);
                if (path)
                    claimed[decision.caster] = guid;
                if (decision.block == GroupRezBlock::Hazard) // in range, waiting out a slime: never benched
                    walkingOn.insert(decision.caster);
                else if (!path)
                    NoteGroupRezUnreachable(memories[guid], decision.caster, now);
                if (approachesLogged.emplace(guid, decision.caster).second)
                    LOG_INFO("module.leeroy", "group_rez_approach guid={} body={} yards={} path={}", decision.caster,
                        guid, static_cast<int>(rezzer.player->GetDistance(body)), path ? 1 : 0);
                break;
            }
            case GroupRezStep::Drink:
            {
                Player* caster = byGuid.at(decision.caster)->player;
                auto const& candidate = *std::find_if(candidates.begin(), candidates.end(),
                    [&](GroupRezCandidate const& c) { return c.guid == decision.caster; });
                bool const ok = Drink(caster);
                NoteGroupRezDrinkAsked(casters, decision.caster, now);
                used.insert(decision.caster);
                if (drinksLogged.emplace(guid, decision.caster).second)
                    LOG_INFO("module.leeroy", "group_rez_drink guid={} body={} mana={} cost={} ok={}", decision.caster,
                        guid, candidate.mana, candidate.manaCost, ok ? 1 : 0);
                break;
            }
            case GroupRezStep::Cast:
            {
                Rezzer const& rezzer = *byGuid.at(decision.caster);
                noteScan("cast", scanCastLoggedMs, rezzer.player, body, rezzer.info);
                auto const result = StartRez(rezzer.player, body, rezzer.spell);
                used.insert(decision.caster);
                walkingTo.erase(decision.caster);
                spotsAimed.erase(decision.caster);
                if (result == SPELL_CAST_OK)
                    LOG_INFO("module.leeroy", "group_rez_cast guid={} body={} spell={}", decision.caster, guid,
                        rezzer.spell);
                else
                {
                    transient = TransientRefusal(result);
                    NoteGroupRezRefused(casters, decision.caster, now, transient);
                    auto& logged = refusalsLogged[{decision.caster, static_cast<int>(result)}];
                    if (!logged || now - logged >= kGroupRezBlockLogMs)
                    {
                        logged = now;
                        LOG_INFO("module.leeroy", "group_rez_cast_refused guid={} body={} result={}", decision.caster,
                            guid, static_cast<int>(result));
                    }
                }
                break;
            }
            case GroupRezStep::None:
                break;
        }
        // No other rez starts on a body while group rez holds a rezzer for it (RezStartVerdictFor).
        std::lock_guard<std::mutex> lock(startLock);
        NoteGroupRezClaim(claims, guid, decision.step, state.rezzing, transient, now);
    }

    // Counts and codes only, once per reason a minute, so a body that lies there says why.
    for (auto const& [block, dead] : blocked)
    {
        if (!GroupRezBlockLogDue(blocksLogged, block, now))
            continue;
        if (block == GroupRezBlock::Fenced)
        {
            std::string codes;
            for (auto const& code : fences)
                codes += (codes.empty() ? "" : ",") + code;
            LOG_INFO("module.leeroy", "group_rez_blocked reason={} dead={} casters={} fence={}",
                GroupRezBlockCode(block), dead, rezzers.size(), codes);
        }
        else
            LOG_INFO("module.leeroy", "group_rez_blocked reason={} dead={} casters={}", GroupRezBlockCode(block), dead,
                rezzers.size());
    }

    std::erase_if(memories, [&](auto const& item) { return !lying.contains(item.first); });
    std::erase_if(approachesLogged, [&](auto const& item) { return !lying.contains(item.first); });
    std::erase_if(drinksLogged, [&](auto const& item) { return !lying.contains(item.first); });
    std::erase_if(spotsLogged, [&](auto const& item) { return !lying.contains(item.first); });
    // A walk-in given up (a fight near the body, another rezzer's cast, the body up) stops where it
    // is, out of combat, so the walker does not go on to a body it will not rez.
    std::erase_if(walkingTo, [&](auto const& item) {
        auto const memory = memories.find(item.second);
        if ((memory != memories.end() && memory->second.approachCaster == item.first) || walkingOn.contains(item.first))
            return false;
        if (auto const walker = rezzers.find(item.first); walker != rezzers.end())
            if (Player* bot = walker->second.player; !bot->IsInCombat()
                && bot->GetMotionMaster()->GetCurrentMovementGeneratorType() == POINT_MOTION_TYPE)
            {
                bot->GetMotionMaster()->Clear();
                bot->StopMoving();
            }
        return true;
    });
    std::erase_if(spotsAimed, [&](auto const& item) { return !walkingTo.contains(item.first); });
    std::erase_if(refusalsLogged, [&](auto const& item) { return now - item.second >= kGroupRezBlockLogMs; });
    std::erase_if(combatClearsLogged, [&](auto const& item) { return now - item.second >= kGroupRezBlockLogMs; });
    PruneGroupRezCasters(casters, now);
    std::lock_guard<std::mutex> lock(startLock);
    PruneGroupRezClaims(claims, now);
}

RezStartVerdict RezStartVerdictFor(Player* bot, Player* body, std::uint32_t castMs, float range, bool handled,
    std::optional<HazardPoint>& spot)
{
    spot.reset();
    std::uint32_t const rezzer = bot->GetGUID().GetCounter();
    std::uint32_t const target = body->GetGUID().GetCounter();
    auto const now = NowMs();
    bool claimed = false;
    std::optional<HazardPoint> aimed;
    {
        std::lock_guard<std::mutex> lock(startLock);
        claimed = GroupRezClaimed(claims, target, now);
        auto const given = startSpots.find(rezzer);
        if (given != startSpots.end() && now - given->second.at < kStartSpotMs)
            aimed = given->second.spot;
    }
    // As group rez judges its own start: a scan made now, the cast and the escape after it.
    std::vector<HazardBlaster> npcs;
    bool hazard = false;
    if (!claimed && handled)
    {
        npcs = HazardBlastersNear(bot);
        hazard = HazardRezStartRefused(PointOf(bot), npcs, bot->GetCombatReach(),
            static_cast<float>(castMs) / 1000.0f + kHazardEscapeAfterCast);
    }
    RezStartVerdict const verdict = DecideRezStart(claimed, handled, hazard);
    if (verdict == RezStartVerdict::Hazard)
        spot = CastSpot(bot, body, range, npcs, aimed);
    bool due = false; // a refusal to log
    {
        std::lock_guard<std::mutex> lock(startLock);
        std::erase_if(startSpots, [&](auto const& item) { return now - item.second.at >= kStartSpotMs; });
        if (spot)
            startSpots[rezzer] = StartSpot{*spot, now};
        else
            startSpots.erase(rezzer);
        if (verdict != RezStartVerdict::Allow)
        {
            std::erase_if(startsLogged, [&](auto const& item) { return now - item.second >= kGroupRezBlockLogMs; });
            due = startsLogged.emplace(std::make_pair(rezzer, static_cast<int>(verdict)), now).second;
        }
    }
    if (due)
        LOG_INFO("module.leeroy", "group_rez_start_refused caster={} body={} verdict={} spot={}", rezzer, target,
            RezStartVerdictCode(verdict), spot ? 1 : 0);
    return verdict;
}
}
