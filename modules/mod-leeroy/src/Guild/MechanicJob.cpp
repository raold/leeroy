// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "MechanicJob.h"
#include "GuildPorts.h"
#include "HazardJob.h"
#include "HumanizerJob.h"
#include "LeeroyHumanizer.h"
#include "LeeroyMechanicPolicy.h"
#include "LeeroyMechanicSpacing.h"
#include "LeeroySwitch.h"
#include "OfflineRaidJob.h"
#include "Realm/RealmPorts.h"
#include "Config.h"
#include "CellImpl.h"
#include "Creature.h"
#include "GridNotifiers.h"
#include "Group.h"
#include "Log.h"
#include "Map.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "ScriptMgr.h"
#include "Spell.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "Timer.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <unordered_map>
#include <utility>
#include <vector>

// The trigger, action and move refusal come from the local playerbots patch 0012; without it nobody moves.
#if __has_include("PlayerbotMechanicGuard.h")
#include "LastMovementValue.h"
#include "PlayerbotMechanicGuard.h"
#define LEEROY_HAS_MECHANIC_GUARD 1
#else
#define LEEROY_HAS_MECHANIC_GUARD 0
#endif

namespace Leeroy::Guild
{
namespace
{
using MapKey = std::pair<std::uint32_t, std::uint32_t>; // map id, instance id
using TableKey = std::pair<std::uint32_t, std::uint8_t>; // map id, difficulty

constexpr std::uint32_t kPassMs = 250;
constexpr std::uint32_t kPassesPerSummary = 240; // a minute
constexpr std::size_t kMaxEvents = 64;           // in force at once, every instance together
constexpr std::uint64_t kRepeatMs = 2000;        // a run out started again this soon is the same one
constexpr float kAnchorYards = 15.0f;            // a responder this far from every hazard scan centre gets its own
constexpr float kAnchorScanYards = kMechanicNearestYards + kAnchorYards; // a `nearest` anchor any responder reaches
constexpr std::uint64_t kOrderYieldMs = 10000;   // the raid lead's spread, run out or back off owns the bot this long

std::atomic<bool> enabled{false};
std::atomic<bool> spacingEnabled{false};   // Leeroy.Mechanics.Spacing
std::atomic<bool> stopCastsEnabled{false}; // Leeroy.Mechanics.StopCasts
std::uint32_t untilPass = 0;
std::uint32_t passes = 0;

// World thread: the tables the connected mind sent, and the connection that sent them.
std::map<TableKey, std::shared_ptr<MechanicTable const>> tables;
std::uint64_t tablesSerial = 0;

std::uint64_t NowMs()
{
    return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count());
}

MapKey KeyOf(WorldObject const* object) { return {object->GetMapId(), object->GetInstanceId()}; }

std::uint64_t Packed(MapKey key) { return (std::uint64_t(key.first) << 32) | key.second; }

HazardPoint PointOf(WorldObject const* object)
{
    return {object->GetPositionX(), object->GetPositionY(), object->GetPositionZ()};
}

// Written whole by the world thread each pass, read by map threads.
struct Member
{
    MapKey key;
    std::uint8_t role = 0;
};
struct Instance
{
    std::shared_ptr<MechanicTable const> table;
    std::vector<std::uint32_t> party; // every player of the group or raid there: whom spacing counts
    std::vector<HazardZone> hazards;  // the known ground hazards, while a mechanic is in force there
    std::vector<MechanicAnchor> anchors; // live creatures a `nearest` area in force names (every phase)
    std::optional<HazardPoint> spacingBoss; // the listed boss while it is alive and in combat (encounter spacing)
    float spacingBossPct = 100;            // its health then
    float spacingYards = 0;
    std::uint64_t spacingRun = 0;          // its spacing run's start (mechanic_spacing on): what a hold is stamped with
    std::uint32_t ownerTank = 0;           // the owner, in this instance, alive and tanking: a healer's leash
};
struct Snapshot
{
    std::unordered_map<std::uint32_t, Member> members;
    std::map<MapKey, Instance> instances;
};
std::mutex snapshotLock;
std::shared_ptr<Snapshot const> snapshot;
std::atomic<bool> responders{false};

// Map threads add, the world thread ends: the mechanics in force.
struct Event
{
    std::uint64_t serial = 0;
    MapKey key;
    std::shared_ptr<MechanicTable const> table;
    std::size_t rule = 0;
    std::uint32_t spell = 0;
    MechanicCast cast;
    ObjectGuid caster;
    ObjectGuid target;
    std::uint32_t debuffed = 0;
    std::uint64_t start = 0;
    std::uint64_t end = 0;
    std::uint64_t landedMs = 0;  // when it landed (landed)
    std::uint32_t startTick = 0; // getMSTime() at the start, the clock playerbots stamps its moves with
    bool fromAura = false;  // started by the debuff landing, not by a cast
    bool periodic = false;  // the cast was an aura's periodic tick (an add's burning aura): a fresh one every tick
    bool cancelled = false; // the boss stopped the cast or the channel: released early
    bool landed = false;    // the cast completed and its targets were read again
    std::uint32_t inside = 0;  // bound members standing in its area to leave when it landed
    std::uint32_t stopped = 0; // casts it stopped (Leeroy.Mechanics.StopCasts)
};
std::mutex eventLock;
std::vector<Event> events;
std::map<std::uint64_t, std::set<std::uint32_t>> moved; // by event serial: whom it sent somewhere
std::uint64_t nextSerial = 0;
std::uint64_t eventVersion = 0;
std::uint32_t droppedEvents = 0;
std::atomic<bool> anyActive{false};
// The instances with a mechanic in force, so a bot elsewhere is answered without a lock.
std::array<std::atomic<std::uint64_t>, 4> activeKeys{};
std::atomic<bool> keysOverflow{false};

// Under eventLock.
void RefreshKeys()
{
    std::set<std::uint64_t> keys;
    for (Event const& event : events)
        keys.insert(Packed(event.key));
    std::size_t slot = 0;
    for (std::uint64_t key : keys)
    {
        if (slot == activeKeys.size())
            break;
        activeKeys[slot++].store(key, std::memory_order_relaxed);
    }
    for (; slot < activeKeys.size(); ++slot)
        activeKeys[slot].store(0, std::memory_order_relaxed);
    keysOverflow.store(keys.size() > activeKeys.size(), std::memory_order_relaxed);
    anyActive.store(!events.empty(), std::memory_order_release);
}

[[maybe_unused]] bool KeyActive(MapKey key)
{
    if (!anyActive.load(std::memory_order_acquire))
        return false;
    if (keysOverflow.load(std::memory_order_relaxed))
        return true;
    std::uint64_t const packed = Packed(key);
    return std::any_of(activeKeys.begin(), activeKeys.end(), [&](auto const& slot)
        { return slot.load(std::memory_order_relaxed) == packed; });
}

// The instances whose listed boss is engaged (encounter spacing), so a bot elsewhere is answered without a lock.
// World thread writes each pass.
std::atomic<bool> anySpacing{false};
std::array<std::atomic<std::uint64_t>, 4> spacingKeys{};
std::atomic<bool> spacingOverflow{false};

void StoreSpacingKeys(std::set<std::uint64_t> const& keys)
{
    std::size_t slot = 0;
    for (std::uint64_t key : keys)
    {
        if (slot == spacingKeys.size())
            break;
        spacingKeys[slot++].store(key, std::memory_order_relaxed);
    }
    for (; slot < spacingKeys.size(); ++slot)
        spacingKeys[slot].store(0, std::memory_order_relaxed);
    spacingOverflow.store(keys.size() > spacingKeys.size(), std::memory_order_relaxed);
    anySpacing.store(!keys.empty(), std::memory_order_release);
}

[[maybe_unused]] bool SpacingKeyActive(MapKey key)
{
    if (!anySpacing.load(std::memory_order_acquire))
        return false;
    if (spacingOverflow.load(std::memory_order_relaxed))
        return true;
    std::uint64_t const packed = Packed(key);
    return std::any_of(spacingKeys.begin(), spacingKeys.end(), [&](auto const& slot)
        { return slot.load(std::memory_order_relaxed) == packed; });
}

std::shared_ptr<Snapshot const> Current()
{
    std::lock_guard<std::mutex> lock(snapshotLock);
    return snapshot;
}

// Map thread: the table of a raid instance with responders in it.
std::shared_ptr<MechanicTable const> TableFor(Map const* map)
{
    if (!enabled.load(std::memory_order_relaxed) || !responders.load(std::memory_order_relaxed) || !map
        || !map->IsRaid())
        return nullptr;
    std::shared_ptr<Snapshot const> const hold = Current();
    if (!hold)
        return nullptr;
    auto const found = hold->instances.find({map->GetId(), map->GetInstanceId()});
    return found == hold->instances.end() ? nullptr : found->second.table;
}

// Map thread.
void AddEvent(Event event)
{
    std::lock_guard<std::mutex> lock(eventLock);
    // A run out's cast and the aura it puts on the member (either may come first), or a reapplication: the same
    // run out, held longer.
    if (event.debuffed)
        for (Event& known : events)
            if (known.key == event.key && known.rule == event.rule && known.debuffed == event.debuffed
                && known.table == event.table && event.start < known.start + kRepeatMs)
            {
                known.end = std::max(known.end, event.end);
                return;
            }
    if (events.size() >= kMaxEvents)
    {
        ++droppedEvents;
        return;
    }
    event.serial = ++nextSerial;
    event.startTick = getMSTime();
    events.push_back(std::move(event));
    ++eventVersion;
    RefreshKeys();
}

void CastStart(Spell* spell, Unit* caster, SpellInfo const* info)
{
    if (!enabled.load(std::memory_order_relaxed) || !responders.load(std::memory_order_relaxed) || !spell || !caster
        || !info || !caster->IsInWorld() || !caster->ToCreature() || caster->IsControlledByPlayer())
        return;
    Map* map = caster->GetMap();
    std::shared_ptr<MechanicTable const> const table = TableFor(map);
    if (!table)
        return;
    std::vector<std::size_t> const rules = MechanicRulesFor(*table, info->Id);
    if (rules.empty())
        return;
    MechanicCast cast;
    cast.caster = PointOf(caster);
    cast.facing = caster->GetOrientation();
    Unit* target = spell->m_targets.GetUnitTarget();
    if (target && (target == caster || !target->IsInWorld() || target->GetMap() != map))
        target = nullptr;
    if (target)
        cast.target = PointOf(target);
    if (spell->m_targets.HasDst())
        if (WorldLocation const* dest = spell->m_targets.GetDstPos())
            cast.dest = HazardPoint{dest->GetPositionX(), dest->GetPositionY(), dest->GetPositionZ()};
    cast.castMs = static_cast<std::uint32_t>(std::max(0, spell->GetCastTime()));
    cast.spellDurationMs = static_cast<std::uint32_t>(std::max(0, info->GetMaxDuration()));
    // Match Spell::SelectImplicitAreaTargets. ToC's Slime Pool changes RadiusMod
    // on each 66882 tick; the summon's advertised 30yd radius is not its damage area.
    for (SpellEffectInfo const& effect : info->Effects)
        if (effect.IsTargetingArea())
            cast.effectRadius = std::max(cast.effectRadius, effect.CalcRadius(caster) * spell->GetSpellValue()->RadiusMod);
    bool const periodic = spell->GetTriggeredByAuraSpellInfo() != nullptr;
    std::uint64_t const now = NowMs();
    for (std::size_t index : rules)
    {
        MechanicRule const& rule = table->rules[index];
        Event event;
        event.key = KeyOf(caster);
        event.table = table;
        event.rule = index;
        event.spell = info->Id;
        event.cast = cast;
        event.caster = caster->GetGUID();
        event.periodic = periodic;
        if (target)
            event.target = target->GetGUID();
        if (rule.kind == MechanicKind::RunOutDebuff)
        {
            if (!target || !target->ToPlayer())
                continue; // no member named: its aura, when it lands, starts the run out
            event.debuffed = target->GetGUID().GetCounter();
        }
        event.start = now;
        event.end = now + MechanicLifetimeMs(rule, cast.castMs, cast.spellDurationMs);
        AddEvent(std::move(event));
    }
}

void AuraApplied(Unit* unit, Aura* aura)
{
    if (!enabled.load(std::memory_order_relaxed) || !responders.load(std::memory_order_relaxed) || !unit || !aura)
        return;
    Player* player = unit->ToPlayer();
    SpellInfo const* info = aura->GetSpellInfo();
    if (!player || !info || !player->IsInWorld())
        return;
    Unit* caster = aura->GetCaster();
    if (caster && (caster->IsControlledByPlayer() || !caster->ToCreature()))
        return;
    std::shared_ptr<MechanicTable const> const table = TableFor(player->GetMap());
    if (!table)
        return;
    std::uint64_t const now = NowMs();
    for (std::size_t index : MechanicRulesFor(*table, info->Id))
    {
        MechanicRule const& rule = table->rules[index];
        if (rule.kind != MechanicKind::RunOutDebuff)
            continue;
        Event event;
        event.key = KeyOf(player);
        event.table = table;
        event.rule = index;
        event.spell = info->Id;
        event.cast.caster = caster && caster->IsInWorld() && caster->GetMap() == player->GetMap() ? PointOf(caster)
            : PointOf(player);
        event.cast.facing = caster ? caster->GetOrientation() : 0.0f;
        event.cast.target = PointOf(player);
        event.cast.spellDurationMs = static_cast<std::uint32_t>(std::max(0, aura->GetMaxDuration()));
        if (caster)
            event.caster = caster->GetGUID();
        event.target = player->GetGUID();
        event.debuffed = player->GetGUID().GetCounter();
        event.start = now;
        event.end = now + MechanicLifetimeMs(rule, 0, event.cast.spellDurationMs);
        event.fromAura = true;
        AddEvent(std::move(event));
    }
}

// Map thread: the boss stopped a covered cast before it landed, or broke off a channel (Hellfire): what that cast
// started ends now. A debuff already on a member, and anything its aura started, stays.
void CastCancelled(Unit* caster, SpellInfo const* info)
{
    if (!enabled.load(std::memory_order_relaxed) || !anyActive.load(std::memory_order_acquire) || !caster || !info
        || !caster->IsInWorld() || !caster->ToCreature())
        return;
    MapKey const key = KeyOf(caster);
    std::uint64_t const now = NowMs();
    std::lock_guard<std::mutex> lock(eventLock);
    bool changed = false;
    for (Event& event : events)
        if (event.key == key && event.caster == caster->GetGUID() && event.spell == info->Id && !event.fromAura
            && event.table && event.table->rules[event.rule].kind != MechanicKind::RunOutDebuff && now < event.end)
        {
            event.end = now;
            event.cancelled = true;
            changed = true;
        }
    if (changed)
        ++eventVersion;
}

void StopCastsAtLanding(Unit* caster, std::vector<std::uint64_t> const& serials);

// Map thread: a covered cast completed. Its targets are chosen now (a destination offset from the target, as Shock
// Vortex lands 13 yards off its victim in a random direction), so the place is read again; a rule that waits for
// the landing binds from here on.
void CastLanded(Spell* spell, Unit* caster, SpellInfo const* info)
{
    if (!enabled.load(std::memory_order_relaxed) || !anyActive.load(std::memory_order_acquire) || !spell || !caster
        || !info || !caster->IsInWorld() || !caster->ToCreature())
        return;
    MapKey const key = KeyOf(caster);
    std::optional<HazardPoint> dest;
    if (spell->m_targets.HasDst())
        if (WorldLocation const* where = spell->m_targets.GetDstPos())
            dest = HazardPoint{where->GetPositionX(), where->GetPositionY(), where->GetPositionZ()};
    Unit* target = spell->m_targets.GetUnitTarget();
    std::optional<HazardPoint> at;
    if (target && target != caster && target->IsInWorld() && target->GetMap() == caster->GetMap())
        at = PointOf(target);
    std::uint64_t const now = NowMs();
    std::vector<std::uint64_t> landed;
    {
        std::lock_guard<std::mutex> lock(eventLock);
        for (Event& event : events)
            if (event.key == key && event.caster == caster->GetGUID() && event.spell == info->Id && !event.fromAura
                && !event.landed && now < event.end && now <= event.start + event.cast.castMs + 1000)
            {
                if (dest)
                    event.cast.dest = dest;
                if (at)
                    event.cast.target = at;
                event.landed = true;
                event.landedMs = now;
                landed.push_back(event.serial);
            }
        if (!landed.empty())
            ++eventVersion;
    }
    StopCastsAtLanding(caster, landed);
}

// The raid lead's own move orders, by guid: the responder leaves those bots until then (world thread writes, map
// threads read).
std::mutex yieldLock;
std::unordered_map<std::uint32_t, std::uint64_t> orderYields;

[[maybe_unused]] bool OrderYielded(std::uint32_t guid)
{
    std::lock_guard<std::mutex> lock(yieldLock);
    auto const found = orderYields.find(guid);
    return found != orderYields.end() && NowMs() < found->second;
}

// Map threads: each bot's last answer, reused while the mechanics in force and its own place hold.
struct Memo
{
    std::uint64_t version = 0;
    std::uint64_t at = 0; // when it was worked out
    HazardPoint asked;
    bool found = false;
    HazardPoint spot;
};
std::mutex memoLock;
std::unordered_map<std::uint32_t, Memo> memos;
// Under memoLock: the stamp of the last forced move the guard issued per bot, and the mechanics each bot was
// yielded from because a stock raid strategy moved it with a forced move of its own.
std::unordered_map<std::uint32_t, std::uint32_t> issued;
std::unordered_map<std::uint32_t, std::set<std::uint64_t>> yielded;
// Under memoLock: the humanizer's urgent delay, when each bot that must move sets out (until it is kept or unbound),
// and when each was last seen kept or unbound (the draw's anchor: a mechanic begun before then it walked into).
std::unordered_map<std::uint32_t, Humanizer::Hold> respondAts;
std::unordered_map<std::uint32_t, std::uint64_t> clearAts;

// Encounter spacing (under memoLock): each bot's chosen step, kept until it gets there, and when it chose it.
struct SpacingMemo
{
    HazardPoint spot;
    std::uint64_t at = 0;
    bool walking = false; // false: nothing reachable was found then
    bool sent = false;    // its first move was issued: another one to the same step is a re-issue
    std::uint64_t windowMs = kSpacingWalkMs; // how long it is walked to (SpacingWalkWindowMs)
    bool holds = true;    // reached, it is held (SpacingLandingHolds: not clipped short of clearing)
};
std::unordered_map<std::uint32_t, SpacingMemo> spacingMemos;
// Encounter spacing (under memoLock): the spot each bot holds (SpacingHoldAfter), stamped with its run and kept
// through casts and mechanic moves; a bot moved off it, or into another run, holds nothing until it gets spaced again.
std::unordered_map<std::uint32_t, SpacingHeld> spacingHolds;
// The spacing steps issued in each engaged instance, the same step sent again (a move of someone else's came between),
// and who stepped (map threads add, the world thread logs and ends).
struct SpacingCount
{
    std::uint32_t moves = 0;
    std::uint32_t reissues = 0;
    std::uint32_t cut = 0; // sent steps cut short by a move of someone else's (SpacingStepCut)
    std::set<std::uint32_t> members;
};
std::mutex spacingCountLock;
std::map<MapKey, SpacingCount> spacingCounts;

// What a bot is casting. While a cast is being prepared playerbots runs no action at all (its AI only waits for it),
// so a bot standing in an area finishes it before it walks out. During a channel its AI still runs actions, and a
// move ends the channel unless the spell allows action (SPELL_ATTR5_ALLOW_ACTION_DURING_CHANNEL).
struct CastState
{
    bool preparing = false;  // a cast being prepared
    bool channel = false;    // any channel
    bool holdsStill = false; // a cast being prepared, or a channel that keeps the bot from moving
    std::uint32_t remainingMs = 0;
};

CastState CastStateOf(Player* bot)
{
    CastState out;
    if (Spell* spell = bot->GetCurrentSpell(CURRENT_GENERIC_SPELL); spell && spell->getState() == SPELL_STATE_PREPARING)
    {
        out.preparing = out.holdsStill = true;
        out.remainingMs = static_cast<std::uint32_t>(std::max(0, spell->GetCastTimeRemaining()));
    }
    if (Spell* channel = bot->GetCurrentSpell(CURRENT_CHANNELED_SPELL))
    {
        out.channel = true;
        if (!out.holdsStill && channel->IsChannelActive() && !channel->GetSpellInfo()->IsActionAllowedChannel())
        {
            out.holdsStill = true;
            out.remainingMs = static_cast<std::uint32_t>(std::max(0, channel->GetCastTimeRemaining()));
        }
    }
    return out;
}

// The mechanic move's answer for the mechanics in force on this bot: true with the spot when it must move now and a
// reachable spot was found (the same search and memo the bot's own AI uses). Defined with the guard.
bool ExitSpotFor(Player* bot, HazardPoint& spot);

struct Body
{
    Player* player = nullptr;
    std::uint8_t role = 0;
};

struct InsideCount
{
    std::uint32_t inside = 0;
    std::uint32_t stopped = 0;
};

// The bound bodies standing in an event's area to leave. With Leeroy.Mechanics.StopCasts on, one mid-cast stops it
// now (MechanicStopsCast): the area is live, the bot can move, the mechanic move's own search found it a spot out (so
// a bot the raid lead's order or stock owns, or one with nowhere to go, is left alone), and its cast would outlast the
// walk there. playerbots interrupts on the bot's next update and it sets out after its usual react delay. With the
// humanizer (#597) merged, its urgent delay holds a bot only before a landing (its deadline), which is never live, so
// the two never meet. On the caster's map thread at the landing, on the world thread each pass; the bodies are on the
// caster's map.
InsideCount StopCastsInside(Event const& event, MechanicCast const& now, Creature const* caster,
    std::vector<Body> const& bodies, std::vector<MechanicAnchor> const& anchors)
{
    MechanicRule const& rule = event.table->rules[event.rule];
    HazardPoint const casterNow = caster ? PointOf(caster) : event.cast.caster;
    StopCastFacts facts;
    facts.on = enabled.load(std::memory_order_relaxed) && stopCastsEnabled.load(std::memory_order_relaxed);
    facts.kind = rule.kind;
    facts.live = event.landed || MechanicAreaLive(NowMs(), event.start, event.cast.castMs); // landed: it exists
    InsideCount out;
    for (Body const& body : bodies)
    {
        Player* player = body.player;
        std::uint32_t const guid = player->GetGUID().GetCounter();
        if (!player->IsInWorld() || !player->IsAlive() || !MechanicBinds(rule, body.role, guid, event.debuffed)
            || (caster && !caster->InSamePhase(player) && !MechanicBindsAcrossPhases(rule)))
            continue;
        // The body's own area, as its mechanic move resolves it (its nearest anchor for a `nearest` area).
        auto const shape = MechanicLeaveAreaFor(rule, now, casterNow, anchors, PointOf(player));
        if (!shape || !InMechanicShape(PointOf(player), *shape, player->GetCombatReach()))
            continue;
        ++out.inside;
        facts.inside = true;
        CastState const cast = CastStateOf(player);
        facts.casting = cast.holdsStill;
        facts.remainingMs = cast.remainingMs;
        PlayerbotAI* ai = GET_PLAYERBOT_AI(player);
        if (!ai || !facts.on || !facts.live || !facts.casting)
            continue; // the cheap tests first: the spot search below is the dear one
        facts.canMove = ai->CanMove() && !player->IsRooted();
        HazardPoint spot;
        facts.exitFound = facts.canMove && ExitSpotFor(player, spot);
        HazardPoint const at = PointOf(player);
        float const speed = player->GetSpeed(MOVE_RUN);
        facts.walkMs = facts.exitFound && speed > 0.1f
            ? static_cast<std::uint32_t>(std::ceil(std::hypot(spot.x - at.x, spot.y - at.y) / speed * 1000.0f)) : 0;
        if (!MechanicStopsCast(facts))
            continue;
        ai->RequestSpellInterrupt();
        ai->ResetActionDuration();
        ++out.stopped;
    }
    return out;
}

// The cast as the mechanic move reads it now (Resolve): a growing cloud's current reach; nullopt for an area that
// ends with its caster when the caster is gone. A `nearest` area's anchor is resolved per body (StopCastsInside).
std::optional<MechanicCast> CastNow(Event const& event, Creature const* caster)
{
    MechanicRule const& rule = event.table->rules[event.rule];
    if ((rule.area == MechanicArea::Caster || rule.area == MechanicArea::CasterReach
            || rule.area == MechanicArea::CastRadius) && !caster)
        return std::nullopt; // a whirl or a hellfire ends with its caster
    MechanicCast cast = event.cast;
    if (rule.area == MechanicArea::CasterReach)
        cast.casterReach = caster->GetCombatReach();
    return cast;
}

void AddStopped(std::uint64_t serial, std::optional<std::uint32_t> inside, std::uint32_t stopped)
{
    std::lock_guard<std::mutex> lock(eventLock);
    for (Event& event : events)
        if (event.serial == serial)
        {
            if (inside)
                event.inside = *inside;
            event.stopped += stopped;
        }
}

// Map thread: a covered cast landed. Counts the bound bodies standing in each area to leave that it started, and
// stops their casts.
void StopCastsAtLanding(Unit* caster, std::vector<std::uint64_t> const& serials)
{
    if (serials.empty())
        return;
    std::shared_ptr<Snapshot const> const hold = Current();
    if (!hold)
        return;
    MapKey const key = KeyOf(caster);
    std::vector<Event> landed;
    {
        std::lock_guard<std::mutex> lock(eventLock);
        for (Event const& event : events)
            if (std::find(serials.begin(), serials.end(), event.serial) != serials.end())
                landed.push_back(event);
    }
    std::vector<Body> bodies;
    for (auto const& [guid, member] : hold->members)
        if (member.key == key)
            if (Player* player =
                    ObjectAccessor::GetPlayer(caster->GetMap(), ObjectGuid::Create<HighGuid::Player>(guid)))
                bodies.push_back({player, member.role});
    if (bodies.empty())
        return;
    static std::vector<MechanicAnchor> const none;
    auto const instance = hold->instances.find(key);
    std::vector<MechanicAnchor> const& anchors = instance == hold->instances.end() ? none : instance->second.anchors;
    for (Event const& event : landed)
        if (auto const now = CastNow(event, caster->ToCreature()))
        {
            InsideCount const count = StopCastsInside(event, *now, caster->ToCreature(), bodies, anchors);
            AddStopped(event.serial, count.inside, count.stopped);
        }
}

// World thread, each pass: a bound body still inside an area to leave that is mid-cast (one it began there) stops it.
void StopCastsPass(Snapshot const& next, std::map<MapKey, std::vector<Player*>> const& responders)
{
    if (!enabled.load(std::memory_order_relaxed) || !stopCastsEnabled.load(std::memory_order_relaxed))
        return;
    std::vector<Event> leave;
    {
        std::lock_guard<std::mutex> lock(eventLock);
        std::uint64_t const now = NowMs();
        for (Event const& event : events)
            if (now < event.end && event.table && event.rule < event.table->rules.size()
                && event.table->rules[event.rule].kind == MechanicKind::AvoidGround
                && (event.landed || !event.table->rules[event.rule].landing))
                leave.push_back(event);
    }
    for (Event const& event : leave)
    {
        auto const found = responders.find(event.key);
        if (found == responders.end() || found->second.empty())
            continue;
        std::vector<Body> bodies;
        for (Player* player : found->second)
            if (auto const member = next.members.find(player->GetGUID().GetCounter()); member != next.members.end())
                bodies.push_back({player, member->second.role});
        Creature* caster = !event.caster.IsEmpty() ? ObjectAccessor::GetCreature(*found->second.front(), event.caster)
            : nullptr;
        if (caster && (!caster->IsInWorld() || !caster->IsAlive()))
            caster = nullptr;
        static std::vector<MechanicAnchor> const none;
        auto const instance = next.instances.find(event.key);
        std::vector<MechanicAnchor> const& anchors = instance == next.instances.end() ? none : instance->second.anchors;
        if (auto const now = CastNow(event, caster))
            if (std::uint32_t const stopped = StopCastsInside(event, *now, caster, bodies, anchors).stopped)
                AddStopped(event.serial, std::nullopt, stopped);
    }
}

#if LEEROY_HAS_MECHANIC_GUARD
constexpr float kOthersYards = 60.0f;  // members farther than this never crowd a spot
constexpr std::size_t kCandidates = 6; // spots tried against the navmesh per answer
constexpr float kMemoYards = 0.5f;
constexpr std::uint64_t kRetryMs = 1000; // a failed search is tried again this soon: the others and targets move

// Map thread: what the mechanics in force ask of one bot now.
struct IceCover
{
    HazardPoint boss;
    std::vector<HazardPoint> blocks;
    float width = 0, range = 0;
};
struct Plan
{
    std::vector<MechanicDuty> duties;
    std::vector<std::uint64_t> serials;
    std::vector<HazardPoint> others;
    std::vector<HazardZone> hazards;
    std::vector<Creature*> sightCasters;
    std::vector<IceCover> covers;
    std::vector<HazardPoint> preferred;
    std::uint64_t version = 0;
    // For the humanizer: the earliest landing of the mechanics bound (cast start plus cast time; past for an instant
    // or a landed cast), when each began (the urgent draw's anchor: its cast start, the debuff landing on the member
    // for one its aura started, the landing for a rule that waits for it), the bot's role, and its instance's party
    // (kept alive by `hold`).
    std::optional<std::uint64_t> deadline;
    std::vector<Humanizer::HazardAge> ages;
    std::uint8_t role = 0;
    std::shared_ptr<Snapshot const> hold;
    std::vector<std::uint32_t> const* party = nullptr;
};

bool Resolve(Player* bot, bool full, Plan& plan)
{
    if (!enabled.load(std::memory_order_relaxed) || !bot || !bot->IsInWorld() || !KeyActive(KeyOf(bot)))
        return false; // every other bot, at once
    std::uint32_t const guid = bot->GetGUID().GetCounter();
    std::shared_ptr<Snapshot const> const hold = Current();
    if (!hold)
        return false;
    auto const member = hold->members.find(guid);
    if (member == hold->members.end() || member->second.key != KeyOf(bot))
        return false;
    auto const instance = hold->instances.find(member->second.key);
    if (instance == hold->instances.end())
        return false;

    if (OrderYielded(guid))
        return false; // the raid lead's spread, run out or back off is his: never refused, never pushed back
    std::vector<Event> bound;
    {
        std::lock_guard<std::mutex> lock(eventLock);
        std::uint64_t const now = NowMs();
        plan.version = eventVersion;
        for (Event const& event : events)
            if (event.key == member->second.key && now < event.end && event.table
                && event.rule < event.table->rules.size()
                && (event.landed || !event.table->rules[event.rule].landing)
                && MechanicBinds(event.table->rules[event.rule], member->second.role, guid, event.debuffed))
                bound.push_back(event);
    }
    if (bound.empty())
        return false;
    // Never fight stock: a forced move of a stock raid strategy's own since a mechanic began yields the bot from it.
    if (PlayerbotAI* ai = GET_PLAYERBOT_AI(bot))
    {
        LastMovement const& last = ai->GetAiObjectContext()->GetValue<LastMovement&>("last movement")->Get();
        bool const forced = last.priority == MovementPriority::MOVEMENT_FORCED;
        std::lock_guard<std::mutex> lock(memoLock);
        auto const ours = issued.find(guid);
        std::set<std::uint64_t>& skip = yielded[guid];
        for (Event const& event : bound)
            if (MechanicYieldsToStock(forced, static_cast<std::int32_t>(last.msTime - event.startTick) >= 0,
                    ours != issued.end() && ours->second == last.msTime))
                skip.insert(event.serial);
        std::erase_if(bound, [&](Event const& event) { return skip.contains(event.serial); });
        if (skip.empty())
            yielded.erase(guid);
    }
    if (bound.empty())
        return false;
    if (!full)
    {
        for (Event const& event : bound)
            plan.serials.push_back(event.serial);
        return true;
    }

    bool spacing = false;
    for (Event const& event : bound)
    {
        Creature* caster = !event.caster.IsEmpty() ? ObjectAccessor::GetCreature(*bot, event.caster) : nullptr;
        if (caster && (!caster->IsInWorld() || !caster->IsAlive()))
            caster = nullptr;
        MechanicRule const& rule = event.table->rules[event.rule];
        if (caster && !caster->InSamePhase(bot) && !MechanicBindsAcrossPhases(rule))
            continue; // the other realm's mechanic (Halion): it never reaches this bot
        MechanicCast cast = event.cast;
        if (rule.area == MechanicArea::Nearest)
        {
            cast.nearest = MechanicNearestAnchor(instance->second.anchors, rule.entries, PointOf(bot));
            if (!cast.nearest)
                continue; // no refuge within reach: nothing to do
        }
        if ((rule.area == MechanicArea::Caster || rule.area == MechanicArea::CasterReach || rule.area == MechanicArea::CastRadius
                || rule.area == MechanicArea::IceBlock) && !caster)
            continue; // a whirl or a hellfire ends with its caster
        if (rule.area == MechanicArea::CasterReach)
            cast.casterReach = caster->GetCombatReach();
        if (rule.area == MechanicArea::IceBlock)
        {
            // The core's breath checks frozen PLAYERS, not the visual gameobjects or map LOS.
            // Only this encounter's own Icebolt in this instance/phase supplies cover.
            if (bot->GetMapId() != 533 || caster->GetEntry() != 15989 || bot->HasAura(28522))
                continue;
            IceCover cover{PointOf(caster), {}, rule.radius, rule.range};
            for (std::uint32_t other : instance->second.party)
            {
                Player* player = ObjectAccessor::GetPlayer(bot->GetMap(), ObjectGuid::Create<HighGuid::Player>(other));
                if (player && player->IsInWorld() && player->IsAlive() && player->InSamePhase(bot)
                    && player->GetInstanceId() == bot->GetInstanceId()
                    && player->GetAura(28522, caster->GetGUID()))
                    cover.blocks.push_back(PointOf(player));
            }
            auto spots = MechanicIceSpots(cover.boss, cover.blocks, cover.range);
            plan.preferred.insert(plan.preferred.end(), spots.begin(), spots.end());
            plan.covers.push_back(std::move(cover));
        }
        Unit* target = !event.target.IsEmpty() ? ObjectAccessor::GetUnit(*bot, event.target) : nullptr;
        std::optional<HazardPoint> targetNow;
        if (target && target->IsInWorld() && target->IsAlive())
            targetNow = PointOf(target);
        auto duty = MechanicDutyFor(rule, cast, caster ? PointOf(caster) : event.cast.caster, targetNow);
        if (!duty || !MechanicDutyReaches(*duty, PointOf(bot)))
            continue; // nothing to do, or a stack whose point lies where another fight is
        if (duty->hide && caster && rule.area != MechanicArea::IceBlock)
            plan.sightCasters.push_back(caster);
        spacing = spacing || duty->spacing > 0;
        plan.duties.push_back(*duty);
        plan.serials.push_back(event.serial);
        std::uint64_t const lands = event.start + event.cast.castMs;
        plan.deadline = plan.deadline ? std::min(*plan.deadline, lands) : lands;
        // Events bind as soon as they are added (or land), so the job knows each from its own onset.
        std::uint64_t const began = rule.landing ? event.landedMs : event.start;
        plan.ages.push_back({began, began});
    }
    if (plan.duties.empty())
        return false;
    plan.role = member->second.role;
    plan.hold = hold;
    plan.party = &instance->second.party;
    if (spacing)
        for (std::uint32_t other : instance->second.party)
        {
            if (other == guid)
                continue;
            Player* player = ObjectAccessor::GetPlayer(bot->GetMap(), ObjectGuid::Create<HighGuid::Player>(other));
            if (player && player->IsInWorld() && player->IsAlive() && player->GetInstanceId() == bot->GetInstanceId()
                && bot->GetExactDist2d(player) <= kOthersYards)
                plan.others.push_back(PointOf(player));
        }
    // The hazards of its own phases; a tank holds an add in that add's own fire.
    plan.hazards = HazardZonesFor(instance->second.hazards, bot->GetPhaseMask(), member->second.role == kMechanicTank);
    return true;
}

MechanicSightFn SightOf(Plan const& plan)
{
    if (plan.sightCasters.empty() && plan.covers.empty())
        return nullptr;
    std::vector<Creature*> const casters = plan.sightCasters;
    std::vector<IceCover> const covers = plan.covers;
    return [casters, covers](HazardPoint p)
    {
        for (Creature* caster : casters)
            if (caster->IsWithinLOS(p.x, p.y, p.z + 2.0f))
                return false;
        for (IceCover const& cover : covers)
            if (std::none_of(cover.blocks.begin(), cover.blocks.end(), [&](HazardPoint block)
                { return MechanicIceCover(cover.boss, block, p, cover.width, cover.range); }))
                return false;
        return true;
    };
}

void NoteMoved(Plan const& plan, std::uint32_t guid)
{
    std::lock_guard<std::mutex> lock(eventLock);
    for (std::uint64_t serial : plan.serials)
        if (std::any_of(events.begin(), events.end(), [&](Event const& e) { return e.serial == serial; }))
            moved[serial].insert(guid);
}

// The bot has nothing to answer now (kept, or unbound).
void Forget(std::uint32_t guid)
{
    std::optional<std::uint64_t> const clearAt = HumanizerDelayOn() ? std::optional(NowMs()) : std::nullopt;
    std::lock_guard<std::mutex> lock(memoLock);
    memos.erase(guid);
    respondAts.erase(guid);
    if (clearAt && guid)
        clearAts[guid] = *clearAt;
}

Humanizer::Role HumanizerRoleFor(std::uint8_t role)
{
    switch (role)
    {
        case kMechanicTank:
            return Humanizer::Role::Tank;
        case kMechanicHealer:
            return Humanizer::Role::Healer;
        case kMechanicMelee:
            return Humanizer::Role::Melee;
        default:
            return Humanizer::Role::Ranged;
    }
}

// The humanizer's personal space for a mechanic spot (HumanizerSpace): against the party there, where each stands and
// the spot its own answer chose. A spot the humanizer makes (its turned copy, its precision's) must still keep every
// duty with the margins the spots were offered with (MechanicSpotKeeps), else the spot as offered comes first. Standing
// in a leave area or a known hazard (MechanicStandsIn) the bot is leaving it: no farther spot and no turned one.
// memoLock not held.
void SpaceFor(Player* bot, Plan const& plan, std::uint32_t guid, HazardPoint at, float reach,
    std::vector<HazardPoint>& candidates)
{
    Humanizer::Role const role = HumanizerRoleFor(plan.role);
    if (role == Humanizer::Role::Tank || !plan.party)
        return;
    std::vector<HazardPoint> others = plan.others;
    if (others.empty())
        for (std::uint32_t other : *plan.party)
        {
            if (other == guid)
                continue;
            Player* player = ObjectAccessor::GetPlayer(bot->GetMap(), ObjectGuid::Create<HighGuid::Player>(other));
            if (player && player->IsInWorld() && player->IsAlive() && player->GetInstanceId() == bot->GetInstanceId()
                && bot->GetExactDist2d(player) <= kOthersYards)
                others.push_back(PointOf(player));
        }
    {
        std::lock_guard<std::mutex> lock(memoLock);
        for (std::uint32_t other : *plan.party)
            if (auto const found = memos.find(other); other != guid && found != memos.end() && found->second.found)
                others.push_back(found->second.spot);
    }
    std::optional<HazardPoint> const leaving =
        MechanicStandsIn(at, plan.duties, plan.hazards, reach) ? std::optional<HazardPoint>(at) : std::nullopt;
    HumanizerSpace(guid, role, at, std::nullopt, leaving, candidates, others, [&](HazardPoint const& spot)
        { return MechanicSpotKeeps(spot, plan.duties, plan.others, plan.hazards, reach); });
}

// The humanizer's urgent delay (memoLock not held): drawn when the bot first must move, run from when what binds it
// began unless the bot was seen kept or unbound since (Humanizer::ExposureOnset: it walked in, so from now), cut to the
// earliest landing of what binds it, and held only while setting out then still arrives in time with the walk it needs
// now.
bool Waits(Player* bot, std::uint32_t guid, Plan const& plan, HazardPoint at, HazardPoint spot)
{
    std::uint64_t const now = NowMs();
    std::uint32_t const travel =
        Humanizer::TravelMs(std::hypot(spot.x - at.x, spot.y - at.y), bot->GetSpeed(MOVE_RUN));
    std::optional<Humanizer::Hold> hold;
    std::optional<std::uint64_t> clear;
    {
        std::lock_guard<std::mutex> lock(memoLock);
        if (auto const found = respondAts.find(guid); found != respondAts.end())
            hold = found->second;
        else if (auto const seen = clearAts.find(guid); seen != clearAts.end())
            clear = seen->second;
    }
    if (!hold)
    {
        std::optional<std::uint64_t> const onset = Humanizer::ExposureOnset(plan.ages, clear);
        hold = Humanizer::Hold{now, now + HumanizerUrgentDelayMs(guid, now, onset, plan.deadline, travel)};
        std::lock_guard<std::mutex> lock(memoLock);
        respondAts[guid] = *hold;
    }
    return Humanizer::HoldUntil(now, hold->respondAtMs, plan.deadline, travel);
}

void ForgetSpacing(std::uint32_t guid)
{
    std::lock_guard<std::mutex> lock(memoLock);
    spacingMemos.erase(guid);
}

// A hostile creature other than the listed boss has the bot as its victim (an add chasing it): stock's add evasion
// moves it. The boss itself is left out: it chases nobody, and whoever holds its threat would never space.
bool Chased(Player* bot, std::uint32_t boss)
{
    for (Unit* attacker : bot->getAttackers())
        if (attacker && attacker->IsAlive() && attacker->GetVictim() == bot && attacker->ToCreature()
            && attacker->GetEntry() != boss)
            return true;
    return false;
}

SpacingMove SpacingMoveOf(MovementPriority priority)
{
    switch (priority)
    {
        case MovementPriority::MOVEMENT_IDLE:
            return SpacingMove::Idle;
        case MovementPriority::MOVEMENT_WANDER:
            return SpacingMove::Wander;
        case MovementPriority::MOVEMENT_NORMAL:
            return SpacingMove::Normal;
        case MovementPriority::MOVEMENT_COMBAT:
            return SpacingMove::Combat;
        case MovementPriority::MOVEMENT_FORCED:
            return SpacingMove::Forced;
    }
    return SpacingMove::Forced;
}

// Map thread, the trigger's question: the encounter spacing may move this bot now (no mechanic binds it: the caller
// asked that first). Geometry is left to SpacingSpot.
bool SpacingBinds(Player* bot)
{
    if (!enabled.load(std::memory_order_relaxed) || !spacingEnabled.load(std::memory_order_relaxed) || !bot
        || !bot->IsInWorld() || !SpacingKeyActive(KeyOf(bot)))
        return false;
    std::shared_ptr<Snapshot const> const hold = Current();
    if (!hold)
        return false;
    std::uint32_t const guid = bot->GetGUID().GetCounter();
    auto const member = hold->members.find(guid);
    if (member == hold->members.end() || member->second.key != KeyOf(bot))
        return false;
    auto const instance = hold->instances.find(member->second.key);
    auto const encounter = SpacingEncounterOn(member->second.key.first);
    SpacingFacts facts;
    facts.on = true;
    facts.engaged = instance != hold->instances.end() && instance->second.spacingBoss.has_value() && encounter;
    facts.role = member->second.role;
    facts.combat = bot->IsInCombat();
    facts.yielded = OrderYielded(guid);
    CastState const cast = CastStateOf(bot);
    facts.casting = cast.preparing || cast.channel;
    facts.chased = encounter && Chased(bot, encounter->boss);
    return SpacingApplies(facts);
}

// Map thread: where a crowded healer or ranged bot steps for the encounter spacing; false when it keeps its place.
bool SpacingSpot(Player* bot, float& x, float& y, float& z)
{
    std::uint32_t const guid = bot ? bot->GetGUID().GetCounter() : 0;
    if (!SpacingBinds(bot))
    {
        ForgetSpacing(guid);
        return false;
    }
    std::shared_ptr<Snapshot const> const hold = Current();
    if (!hold)
        return false;
    auto const member = hold->members.find(guid);
    if (member == hold->members.end())
        return false;
    auto const instance = hold->instances.find(member->second.key);
    auto const encounter = SpacingEncounterOn(member->second.key.first);
    PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
    if (instance == hold->instances.end() || !instance->second.spacingBoss || !encounter || !ai)
        return false;
    SpacingHoldStamp const stamp{member->second.key.first, member->second.key.second, instance->second.spacingRun};
    LastMovement const& last = ai->GetAiObjectContext()->GetValue<LastMovement&>("last movement")->Get();
    HazardPoint const lastDestination{last.lastMoveToX, last.lastMoveToY, last.lastMoveToZ};
    HazardPoint const at = PointOf(bot);
    std::uint64_t const now = NowMs();
    bool cut = false; // a sent step this answer finds cut short (counted once the memo lock is released)
    auto countCut = [&]
    {
        if (!cut)
            return;
        std::lock_guard<std::mutex> lock(spacingCountLock);
        ++spacingCounts[KeyOf(bot)].cut;
    };
    bool yields = false;
    {
        // Never fight stock: a move of its own a moment ago (its regroup, its add evasion, a kite) owns the bot.
        std::lock_guard<std::mutex> lock(memoLock);
        auto const ours = issued.find(guid);
        yields = SpacingYieldsToStock(SpacingMoveOf(last.priority),
            ours != issued.end() && ours->second == last.msTime, getMSTime() - last.msTime);
        if (yields)
            if (auto const found = spacingMemos.find(guid); found != spacingMemos.end())
            {
                SpacingMemo const& memo = found->second;
                cut = SpacingStepCut(memo.spot, at, lastDestination, memo.walking, memo.sent, now - memo.at,
                    memo.windowMs);
                spacingMemos.erase(found);
            }
    }
    if (yields)
    {
        countCut();
        return false;
    }
    float const reach = bot->GetCombatReach();
    std::vector<HazardZone> const hazards = HazardZonesFor(instance->second.hazards, bot->GetPhaseMask(), false);
    if (HazardAt(at, hazards, reach))
    {
        ForgetSpacing(guid); // the hazard exit comes first
        return false;
    }
    bool settling = false;
    {
        std::lock_guard<std::mutex> lock(memoLock);
        if (auto const found = spacingMemos.find(guid); found != spacingMemos.end())
        {
            SpacingMemo& memo = found->second;
            // Keep walking to the step already chosen, unless a move of someone else's took the bot elsewhere.
            if (SpacingKeepsWalking(memo.spot, at, lastDestination, memo.walking, memo.sent, now - memo.at,
                    HazardClear(memo.spot, hazards, reach), memo.windowMs))
            {
                x = memo.spot.x;
                y = memo.spot.y;
                z = memo.spot.z;
                return true;
            }
            cut = SpacingStepCut(memo.spot, at, lastDestination, memo.walking, memo.sent, now - memo.at,
                memo.windowMs);
            if (memo.holds && SpacingStepReached(memo.spot, at, memo.walking, memo.sent, now - memo.at, memo.windowMs))
                spacingHolds[guid] = {memo.spot, stamp};
            memo.walking = false;
            settling = now < memo.at + kSpacingIntervalMs;
        }
    }
    countCut();
    if (settling)
        return false;
    std::vector<HazardPoint> others;
    for (std::uint32_t other : instance->second.party)
    {
        if (other == guid)
            continue;
        Player* player = ObjectAccessor::GetPlayer(bot->GetMap(), ObjectGuid::Create<HighGuid::Player>(other));
        if (player && player->IsInWorld() && player->IsAlive() && player->GetInstanceId() == bot->GetInstanceId()
            && bot->GetExactDist2d(player) <= kOthersYards)
            others.push_back(PointOf(player));
    }
    std::optional<HazardPoint> held;
    {
        // and the steps the others are walking to, so two bots do not step into the same gap
        std::lock_guard<std::mutex> lock(memoLock);
        for (std::uint32_t other : instance->second.party)
            if (auto const found = spacingMemos.find(other); other != guid && found != spacingMemos.end()
                && SpacingStepCounts(found->second.walking, now - found->second.at, found->second.windowMs))
                others.push_back(found->second.spot);
        if (auto const found = spacingHolds.find(guid); found != spacingHolds.end())
            held = SpacingHoldIn(found->second, stamp);
    }
    float const yards = instance->second.spacingYards;
    // A bot on the spot it holds moves again only for real crowding (SpacingTriggerYards); a step still clears to
    // the full distance.
    if (!SpacingCrowded(at, others, SpacingTriggerYards(yards, held, at)))
    {
        // on its spot, or clear of everyone: never empty here (SpacingHoldAfter)
        std::optional<HazardPoint> const keep = SpacingHoldAfter(held, at, !SpacingCrowded(at, others, yards));
        std::lock_guard<std::mutex> lock(memoLock);
        spacingMemos.erase(guid);
        if (keep)
            spacingHolds[guid] = {*keep, stamp};
        return false;
    }
    // Never out of range: a ranged bot of the boss and of its own target, a healer of every tank (the owner when he
    // tanks; else the boss), and both of stock's regroup spot once the boss is low.
    SpacingLeashFacts range;
    range.role = member->second.role;
    range.boss = *instance->second.spacingBoss;
    range.bossHealthPct = instance->second.spacingBossPct;
    if (range.role == kMechanicRanged)
    {
        Unit* target = bot->GetVictim();
        if (!target)
            target = ObjectAccessor::GetUnit(*bot, bot->GetTarget());
        if (target && target != bot && target->IsInWorld() && target->IsAlive() && target->GetMap() == bot->GetMap())
            range.target = PointOf(target);
    }
    else
    {
        for (auto const& [other, info] : hold->members)
            if (info.key == member->second.key && info.role == kMechanicTank)
                if (Player* tank =
                        ObjectAccessor::GetPlayer(bot->GetMap(), ObjectGuid::Create<HighGuid::Player>(other));
                    tank && tank->IsInWorld() && tank->IsAlive())
                    range.tanks.push_back(PointOf(tank));
        if (std::uint32_t const owner = instance->second.ownerTank)
            if (Player* him = ObjectAccessor::GetPlayer(bot->GetMap(), ObjectGuid::Create<HighGuid::Player>(owner));
                him && him->IsInWorld() && him->IsAlive() && him->GetInstanceId() == bot->GetInstanceId())
                range.ownerTank = PointOf(him);
    }
    std::vector<SpacingLeash> const leashes = SpacingLeashes(*encounter, range);
    float const fallback = static_cast<float>(guid % 16) * (2.0f * 3.14159265f / 16.0f);
    for (HazardPoint const& step : SpacingSteps(at, others, yards, leashes, hazards, reach, fallback, held))
    {
        float cx = step.x;
        float cy = step.y;
        float cz = step.z;
        if (!bot->GetMap()->CheckCollisionAndGetValidCoords(bot, at.x, at.y, at.z, cx, cy, cz))
            continue;
        HazardPoint const landed{cx, cy, cz};
        float const length = std::hypot(landed.x - at.x, landed.y - at.y);
        if (length < kSpacingArriveYards || !SpacingKeepsLeashes(at, landed, leashes)
            || !HazardClear(landed, hazards, reach))
            continue;
        SpacingMemo const chosen{landed, now, true, false, SpacingWalkWindowMs(length, bot->GetSpeed(MOVE_RUN)),
            SpacingLandingHolds(step, landed, others, yards)};
        {
            std::lock_guard<std::mutex> lock(memoLock);
            spacingMemos[guid] = chosen;
            spacingHolds.erase(guid); // it leaves its spot; it holds the step once it gets there (if the step holds)
        }
        x = landed.x;
        y = landed.y;
        z = landed.z;
        return true;
    }
    std::lock_guard<std::mutex> lock(memoLock);
    spacingMemos[guid] = {at, now, false, false}; // nothing reachable: asked again after the interval
    return false;
}

// Map thread: a spacing move was issued, a new step or the same one sent again.
void NoteSpacingMoved(Player* bot)
{
    std::uint32_t const guid = bot->GetGUID().GetCounter();
    bool reissue = false;
    {
        std::lock_guard<std::mutex> lock(memoLock);
        auto const found = spacingMemos.find(guid);
        if (found == spacingMemos.end() || !found->second.walking)
            return;
        reissue = found->second.sent;
        found->second.sent = true;
    }
    std::lock_guard<std::mutex> lock(spacingCountLock);
    SpacingCount& count = spacingCounts[KeyOf(bot)];
    ++(reissue ? count.reissues : count.moves);
    count.members.insert(guid);
}

class Responder final : public PlayerbotMechanicGuard
{
public:
    bool Active() const override
    {
        return anyActive.load(std::memory_order_acquire) || anySpacing.load(std::memory_order_acquire);
    }

    bool Binds(Player* bot) override
    {
        Plan plan;
        return Resolve(bot, false, plan) || SpacingBinds(bot);
    }

    bool MechanicSpot(Player* bot, float& x, float& y, float& z) override { return Spot(bot, x, y, z, true); }

    // The mechanic move's spot; with `spacing`, a bot no mechanic binds asks the encounter spacing instead. Stop casts
    // asks without it (ExitSpotFor).
    static bool Spot(Player* bot, float& x, float& y, float& z, bool spacing)
    {
        Plan plan;
        std::uint32_t const guid = bot ? bot->GetGUID().GetCounter() : 0;
        if (!Resolve(bot, true, plan))
        {
            Forget(guid);
            return spacing && SpacingSpot(bot, x, y, z); // idle: no mechanic binds it
        }
        ForgetSpacing(guid);
        float const reach = bot->GetCombatReach();
        HazardPoint const at = PointOf(bot);
        MechanicSightFn const hidden = SightOf(plan);
        if (MechanicKept(at, plan.duties, plan.others, plan.hazards, reach, hidden))
        {
            Forget(guid);
            return false;
        }
        std::optional<HazardPoint> kept;
        {
            std::lock_guard<std::mutex> lock(memoLock);
            auto const found = memos.find(guid);
            if (found != memos.end() && found->second.version == plan.version)
            {
                Memo const& memo = found->second;
                if (!memo.found && NowMs() < memo.at + kRetryMs
                    && std::hypot(memo.asked.x - at.x, memo.asked.y - at.y) < kMemoYards)
                    return false; // nothing reachable a moment ago
                if (memo.found && std::hypot(memo.spot.x - at.x, memo.spot.y - at.y) <= kMechanicMaxShiftYards
                    && MechanicKept(memo.spot, plan.duties, plan.others, plan.hazards, reach, hidden)
                    && HazardClear(memo.spot, plan.hazards, reach))
                    kept = memo.spot; // keep walking to the spot already chosen: no new path every tick
            }
        }
        if (kept)
        {
            if (HumanizerDelayOn() && Waits(bot, guid, plan, at, *kept))
                return false;
            x = kept->x;
            y = kept->y;
            z = kept->z;
            return true;
        }
        Memo memo{plan.version, NowMs(), at, false, at};
        std::vector<HazardPoint> candidates =
            MechanicSpots(at, plan.duties, plan.others, plan.hazards, reach, kCandidates, hidden, plan.preferred);
        if (!candidates.empty() && HumanizerSpaceOn())
            SpaceFor(bot, plan, guid, at, reach, candidates);
        for (HazardPoint const& candidate : candidates)
        {
            float cx = candidate.x;
            float cy = candidate.y;
            float cz = candidate.z;
            if (!bot->GetMap()->CheckCollisionAndGetValidCoords(bot, at.x, at.y, at.z, cx, cy, cz))
                continue;
            HazardPoint const landed{cx, cy, cz};
            if (std::hypot(landed.x - at.x, landed.y - at.y) > kMechanicMaxShiftYards
                || !MechanicKept(landed, plan.duties, plan.others, plan.hazards, reach, hidden)
                || !HazardClear(landed, plan.hazards, reach))
                continue;
            memo.found = true;
            memo.spot = landed;
            break;
        }
        {
            std::lock_guard<std::mutex> lock(memoLock);
            memos[guid] = memo;
        }
        if (!memo.found)
            return false;
        if (HumanizerDelayOn() && Waits(bot, guid, plan, at, memo.spot))
            return false;
        x = memo.spot.x;
        y = memo.spot.y;
        z = memo.spot.z;
        return true;
    }

    // Counted for mechanic_response only once the move was issued; its stamp tells our forced moves from stock's.
    void MechanicMoved(Player* bot) override
    {
        if (PlayerbotAI* ai = GET_PLAYERBOT_AI(bot))
        {
            LastMovement const& last = ai->GetAiObjectContext()->GetValue<LastMovement&>("last movement")->Get();
            std::lock_guard<std::mutex> lock(memoLock);
            issued[bot->GetGUID().GetCounter()] = last.msTime;
        }
        Plan plan;
        if (Resolve(bot, false, plan))
            NoteMoved(plan, bot->GetGUID().GetCounter());
        else
            NoteSpacingMoved(bot);
    }

    bool MechanicRefuses(Player* bot, float x, float y, float z) override
    {
        Plan plan;
        return Resolve(bot, true, plan) && MechanicRefusesMove(PointOf(bot), HazardPoint{x, y, z}, plan.duties,
            plan.hazards, bot->GetCombatReach(), SightOf(plan));
    }
};

bool ExitSpotFor(Player* bot, HazardPoint& spot)
{
    float x = 0;
    float y = 0;
    float z = 0;
    if (!Responder::Spot(bot, x, y, z, false))
        return false;
    spot = {x, y, z};
    return true;
}
#else
bool ExitSpotFor(Player*, HazardPoint&)
{
    return false; // without the guard nobody moves, so no cast is stopped either
}
#endif

// World thread. Whether a body holding an offline raid's lease is fenced by anything but that raid: its own
// training DC job and its training run's journals are the raid's.
bool OfflineFenced(std::uint32_t guid, std::uint32_t raidLeader)
{
    MechanicOfflineFence fence;
    fence.realm = Realm::RealmOwns(guid);
    fence.dummy = Training::DummyTrialOwns(guid);
    fence.cleanup = Training::TrainingCleanupPending();
    fence.pendingJob = HasPendingBotCommands({guid});
    fence.dcOwners = Training::TrainingDcOwners(guid);
    fence.raidLeader = raidLeader;
    return MechanicOfflineFenced(fence);
}

struct Collected
{
    std::map<MapKey, std::vector<Player*>> responders;
    std::map<std::string_view, std::uint32_t> skipped;
};

void Consider(Player* player, bool ownerGroup, std::uint32_t offlineLeader, Snapshot& next, Collected& out)
{
    std::uint32_t const guid = player->GetGUID().GetCounter();
    PlayerbotAI* ai = GET_PLAYERBOT_AI(player);
    Map* map = player->GetMap();
    MechanicMemberFacts facts;
    facts.enabled = true;
    facts.cast = guid != HumanGuid() && IsCast(guid);
    facts.bot = ai && !IsSelfBot(player);
    facts.ownerGroup = ownerGroup;
    facts.offlineRaid = offlineLeader != 0;
    facts.fenced = offlineLeader ? OfflineFenced(guid, offlineLeader)
        : Realm::RealmOwns(guid) || !Realm::NativeOwnershipReason(guid).empty();
    facts.held = ai && (ai->HasStrategy("stay", BOT_STATE_COMBAT) || ai->HasStrategy("passive", BOT_STATE_COMBAT));
    facts.alive = player->IsAlive();
    facts.free = !player->IsBeingTeleported() && !player->GetVehicle() && !player->GetTransport();
    auto const table = map && map->IsRaid()
        ? tables.find({map->GetId(), static_cast<std::uint8_t>(map->GetDifficulty())}) : tables.end();
    facts.covered = table != tables.end();
    if (std::string_view const reason = MechanicSkipReason(facts); !reason.empty())
    {
        ++out.skipped[reason];
        return;
    }
    MapKey const key = KeyOf(player);
    next.members[guid] = {key, MechanicRole(PlayerbotAI::IsTank(player, true), PlayerbotAI::IsHeal(player, true),
                                   PlayerbotAI::IsRanged(player, true))};
    next.instances[key].table = table->second;
    out.responders[key].push_back(player);
}

void Collect(Snapshot& next, Collected& out)
{
    std::uint32_t const human = HumanGuid();
    Player* owner = human ? FindOnline(human) : nullptr;
    Group* group = owner ? owner->GetGroup() : nullptr;
    if (group && (group->isBGGroup() || group->isBFGroup()))
        group = nullptr;
    std::map<MapKey, std::set<std::uint32_t>> party;
    if (group)
        for (GroupReference* ref = group->GetFirstMember(); ref; ref = ref->next())
        {
            Player* member = ref->GetSource();
            if (!member || !member->IsInWorld())
                continue;
            party[KeyOf(member)].insert(member->GetGUID().GetCounter());
            if (member != owner)
                Consider(member, true, 0, next, out);
        }
    OfflineFighters const fighters = OfflineRaidFighters();
    for (std::uint32_t guid : fighters.guids)
        if (Player* player = FindOnline(guid))
        {
            party[KeyOf(player)].insert(guid);
            Consider(player, false, fighters.leader, next, out);
        }
    for (auto& [key, instance] : next.instances)
        if (auto const found = party.find(key); found != party.end())
            instance.party.assign(found->second.begin(), found->second.end());
}

// The live creatures of the wanted entries round each scan centre, in every phase (a bot hidden in a black hole's
// phase still needs the hole it stands in). World thread.
struct AnchorScanner
{
    float x;
    float y;
    std::set<std::uint32_t> const& wanted;
    std::set<ObjectGuid>& seen;
    std::vector<MechanicAnchor>& out;

    void Visit(CreatureMapType& m)
    {
        for (auto itr = m.begin(); itr != m.end(); ++itr)
        {
            Creature* unit = itr->GetSource();
            if (!unit || !unit->IsInWorld() || !unit->IsAlive() || !wanted.contains(unit->GetEntry())
                || unit->GetExactDist2d(x, y) > kAnchorScanYards || !seen.insert(unit->GetGUID()).second)
                continue;
            out.push_back({unit->GetEntry(), PointOf(unit)});
        }
    }

    template <class NotInterested>
    void Visit(GridRefMgr<NotInterested>&)
    {
    }
};

std::vector<MechanicAnchor> ScanAnchors(Map* map, std::vector<HazardPoint> const& centres,
    std::set<std::uint32_t> const& wanted)
{
    std::vector<MechanicAnchor> out;
    if (!map)
        return out;
    std::set<ObjectGuid> seen;
    for (HazardPoint const& centre : centres)
    {
        AnchorScanner scanner{centre.x, centre.y, wanted, seen, out};
        Cell::VisitObjects(centre.x, centre.y, map, scanner, kAnchorScanYards);
    }
    return out;
}

// The listed boss of an encounter spacing, alive and in combat, round the responders, and its health. World thread.
constexpr float kSpacingBossYards = 80.0f;
struct SpacingBoss
{
    HazardPoint at;
    float healthPct = 100;
};
struct SpacingBossScanner
{
    float x;
    float y;
    std::uint32_t entry;
    std::optional<SpacingBoss>& out;

    void Visit(CreatureMapType& m)
    {
        for (auto itr = m.begin(); itr != m.end() && !out; ++itr)
        {
            Creature* unit = itr->GetSource();
            if (unit && unit->IsInWorld() && unit->GetEntry() == entry && unit->IsAlive() && unit->IsInCombat()
                && unit->GetExactDist2d(x, y) <= kSpacingBossYards)
                out = SpacingBoss{PointOf(unit), unit->GetHealthPct()};
        }
    }

    template <class NotInterested>
    void Visit(GridRefMgr<NotInterested>&)
    {
    }
};

std::optional<SpacingBoss> FindSpacingBoss(Map* map, std::vector<HazardPoint> const& centres, std::uint32_t entry)
{
    std::optional<SpacingBoss> out;
    if (!map)
        return out;
    for (HazardPoint const& centre : centres)
    {
        if (out)
            break;
        SpacingBossScanner scanner{centre.x, centre.y, entry, out};
        Cell::VisitObjects(centre.x, centre.y, map, scanner, kSpacingBossYards);
    }
    return out;
}

// One scan centre per cluster of bodies.
std::vector<HazardPoint> ScanCentres(std::vector<Player*> const& bodies)
{
    std::vector<HazardPoint> anchors;
    for (Player* body : bodies)
    {
        HazardPoint const at = PointOf(body);
        if (std::none_of(anchors.begin(), anchors.end(), [&](HazardPoint const& anchor)
                { return std::hypot(anchor.x - at.x, anchor.y - at.y) <= kAnchorYards; }))
            anchors.push_back(at);
    }
    return anchors;
}

// World thread: an engaged encounter spacing, from its first pass to its last (mechanic_spacing on/off).
struct SpacingRun
{
    std::uint64_t start = 0;
    std::uint32_t boss = 0;
    bool spacing = false;          // Leeroy.Mechanics.Spacing when it engaged
    bool regroup = false;          // the boss went low enough for stock's regroup (mechanic_spacing regroup, once)
    std::uint64_t regroupAt = 0;
    std::uint32_t bots = 0;        // the most healer and ranged responders seen there, phase one
    std::uint32_t botsLate = 0;    // and in phase two
    std::uint32_t movesAt = 0;     // the counts at the regroup line
    std::uint32_t reissuesAt = 0;
    std::uint32_t cutAt = 0;
};
std::map<MapKey, SpacingRun> spacingRuns;

void Summarise(std::size_t members, std::size_t instances, Collected const& last)
{
    std::uint32_t dropped = 0;
    {
        std::lock_guard<std::mutex> lock(eventLock);
        std::swap(dropped, droppedEvents);
    }
    if (!members && !dropped)
        return;
    auto skipped = [&](std::string_view reason)
    {
        auto const found = last.skipped.find(reason);
        return found == last.skipped.end() ? 0u : found->second;
    };
    LOG_INFO("module.leeroy", "mechanics_minute responders={} instances={} held={} fenced={} dropped={}", members,
        instances, skipped("held"), skipped("fenced"), dropped);
}
}

namespace
{
// A boolean switch: unset is `def`, and a value the core cannot read as a boolean is off (with a warning), where
// GetOption<bool> would take `def` for it. A config value never holds a line break, so one stands for an unset key.
bool BoolSwitch(char const* key, bool def)
{
    static std::string const unset = "\n";
    std::string const raw = sConfigMgr->GetOption<std::string>(key, unset, false);
    SwitchValue const value = ReadSwitch(raw == unset ? std::nullopt : std::optional<std::string_view>(raw), def);
    if (value.invalid)
        LOG_WARN("module.leeroy", "mechanic_switch_invalid key={} reason=switch_not_boolean", key);
    return value.on;
}
}

void ReloadMechanics()
{
    enabled.store(sConfigMgr->GetOption<bool>("Leeroy.Mechanics.Enable", true), std::memory_order_relaxed);
    spacingEnabled.store(BoolSwitch("Leeroy.Mechanics.Spacing", true), std::memory_order_relaxed);
    stopCastsEnabled.store(BoolSwitch("Leeroy.Mechanics.StopCasts", true), std::memory_order_relaxed);
    untilPass = 0;
}

void InstallMechanicGuard()
{
#if LEEROY_HAS_MECHANIC_GUARD
    static Responder guard;
    PlayerbotMechanicGuard::Set(&guard);
    LOG_INFO("module.leeroy", "mod-leeroy: mechanic guard installed");
#else
    LOG_INFO("module.leeroy", "mod-leeroy: mechanic guard unavailable: playerbots lacks PlayerbotMechanicGuard");
#endif
}

void TickMechanics(std::uint32_t diffMs)
{
    if (diffMs < untilPass)
    {
        untilPass -= diffMs;
        return;
    }
    untilPass = kPassMs;

    // A table belongs to the mind connection that sent it: a new mind sends its own at hello, or none when its
    // [raidplay] respond is off.
    Bridge& bridge = LeeroyModule::Instance().Bridge();
    if (!tables.empty() && (!bridge.Connected() || bridge.ConnectionSerial() != tablesSerial))
    {
        LOG_INFO("module.leeroy", "mechanic_tables_dropped tables={}", tables.size());
        tables.clear();
    }
    bool const on = enabled.load(std::memory_order_relaxed) && GuildEnabled() && !tables.empty();
    auto next = std::make_shared<Snapshot>();
    Collected collected;
    if (on)
        Collect(*next, collected);

    // A listed encounter is engaged where its boss is alive and in combat round the responders (scanned only while one
    // of them fights). That is observed whatever Leeroy.Mechanics.Spacing says, so both arms of an A/B log the same
    // run and phase lines; the encounter spacing itself runs only with the switch on, where the owner's tanking (a
    // healer's leash) is read too.
    std::set<MapKey> engaged;
    std::set<MapKey> spacing;
    bool const spacingOn = spacingEnabled.load(std::memory_order_relaxed);
    if (on)
        for (auto& [key, instance] : next->instances)
            if (auto const encounter = SpacingEncounterOn(key.first))
                if (auto const bodies = collected.responders.find(key); bodies != collected.responders.end()
                    && std::any_of(bodies->second.begin(), bodies->second.end(), [](Player* body)
                        { return body->IsInCombat(); }))
                    if (auto const boss = FindSpacingBoss(bodies->second.front()->GetMap(), ScanCentres(bodies->second),
                            encounter->boss))
                    {
                        SpacingEngagement const engagement = SpacingEngagementFor(on, true, spacingOn);
                        if (!engagement.observe)
                            continue;
                        instance.spacingBoss = boss->at;
                        instance.spacingBossPct = boss->healthPct;
                        instance.spacingYards = encounter->yards;
                        engaged.insert(key);
                        if (!engagement.space)
                            continue;
                        if (std::uint32_t const human = HumanGuid())
                            if (Player* owner = FindOnline(human); owner && owner->IsInWorld() && owner->IsAlive()
                                && KeyOf(owner) == key && PlayerbotAI::IsTank(owner, true))
                                instance.ownerTank = human;
                        spacing.insert(key);
                    }

    // End the mechanics whose time is up, and every one in an instance nobody responds in any more.
    struct Ended
    {
        std::string id;
        std::uint32_t spell;
        MechanicKind kind;
        std::size_t members;
        MapKey key;
        bool cancelled;
        bool periodic;
        std::uint32_t inside;
        std::uint32_t stopped;
    };
    std::vector<Ended> ended;
    std::set<MapKey> inForce;
    std::map<MapKey, std::set<std::uint32_t>> anchorEntries; // the creatures `nearest` areas in force name
    {
        std::lock_guard<std::mutex> lock(eventLock);
        std::uint64_t const now = NowMs();
        auto const before = events.size();
        std::erase_if(events, [&](Event const& event)
        {
            if (now < event.end && next->instances.contains(event.key))
            {
                inForce.insert(event.key);
                if (MechanicRule const& rule = event.table->rules[event.rule]; rule.area == MechanicArea::Nearest)
                    anchorEntries[event.key].insert(rule.entries.begin(), rule.entries.end());
                return false;
            }
            MechanicRule const& rule = event.table->rules[event.rule];
            auto const found = moved.find(event.serial);
            ended.push_back({rule.id, event.spell, rule.kind, found == moved.end() ? 0 : found->second.size(),
                event.key, event.cancelled, event.periodic, event.inside, event.stopped});
            moved.erase(event.serial);
            return true;
        });
        if (events.size() != before)
        {
            ++eventVersion;
            RefreshKeys();
        }
    }
    for (Ended const& end : ended)
        if (MechanicEndLogged(end.periodic, end.members, end.cancelled))
            LOG_INFO("module.leeroy",
                "mechanic_response id={} spell={} kind={} members={} map={} instance={} cancelled={} inside={} "
                "stopped={}", end.id, end.spell, MechanicKindName(end.kind), end.members, end.key.first,
                end.key.second, end.cancelled ? 1 : 0, end.inside, end.stopped);

    // Spots keep clear of the ground hazards there while a mechanic is in force, and spacing steps while an
    // encounter spacing is engaged.
    std::set<MapKey> scanned = inForce;
    scanned.insert(spacing.begin(), spacing.end());
    for (MapKey const& key : scanned)
    {
        auto const bodies = collected.responders.find(key);
        if (bodies == collected.responders.end() || bodies->second.empty())
            continue;
        std::vector<HazardPoint> anchors;
        for (Player* body : bodies->second)
        {
            HazardPoint const at = PointOf(body);
            if (std::none_of(anchors.begin(), anchors.end(), [&](HazardPoint const& anchor)
                    { return std::hypot(anchor.x - at.x, anchor.y - at.y) <= kAnchorYards; }))
                anchors.push_back(at);
        }
        next->instances[key].hazards = ScanHazardZones(bodies->second.front(), anchors);
        if (auto const wanted = anchorEntries.find(key); wanted != anchorEntries.end())
            next->instances[key].anchors = ScanAnchors(bodies->second.front()->GetMap(), anchors, wanted->second);
    }

    // A bound body that began a cast inside an area it must leave stops it too.
    StopCastsPass(*next, collected.responders);

    // mechanic_spacing on/regroup/off: each engaged listed encounter from its first pass to its last, in both arms. The
    // regroup line carries the running counts at stock's phase-two line, so phase two is the end line's less those;
    // per_bot_min is steps per healer or ranged responder per minute (the churn rate the dojo gate bounds).
    std::set<MapKey> runsEnded;
    {
        std::uint64_t const now = NowMs();
        auto spacers = [&](MapKey const& key)
        {
            auto const bodies = collected.responders.find(key);
            if (bodies == collected.responders.end())
                return std::uint32_t(0);
            return static_cast<std::uint32_t>(std::count_if(bodies->second.begin(), bodies->second.end(),
                [&](Player* body)
                {
                    auto const member = next->members.find(body->GetGUID().GetCounter());
                    return member != next->members.end()
                        && SpacingCountsBot(member->second.role, body->IsAlive(), body->IsInCombat());
                }));
        };
        for (MapKey const& key : engaged)
        {
            auto const encounter = SpacingEncounterOn(key.first);
            if (!spacingRuns.contains(key))
            {
                SpacingRun run;
                run.start = now;
                run.boss = encounter ? encounter->boss : 0;
                run.spacing = spacing.contains(key);
                spacingRuns[key] = run;
                LOG_INFO("module.leeroy", "mechanic_spacing on map={} instance={} boss={} responders={} spacing={}",
                    key.first, key.second, run.boss, collected.responders[key].size(), run.spacing ? 1 : 0);
            }
            SpacingRun& run = spacingRuns[key];
            next->instances[key].spacingRun = run.start; // what this pass's holds are stamped with
            std::uint32_t& bots = run.regroup ? run.botsLate : run.bots;
            bots = std::max(bots, spacers(key));
            // The phase line: readouts before it are phase one, after it stock's regroup phase.
            if (!run.regroup && encounter && SpacingRegroups(*encounter, next->instances[key].spacingBossPct))
            {
                SpacingCount sofar;
                {
                    std::lock_guard<std::mutex> lock(spacingCountLock);
                    if (auto const found = spacingCounts.find(key); found != spacingCounts.end())
                        sofar = found->second;
                }
                run.regroup = true;
                run.regroupAt = now;
                run.movesAt = sofar.moves;
                run.reissuesAt = sofar.reissues;
                run.cutAt = sofar.cut;
                run.botsLate = spacers(key);
                LOG_INFO("module.leeroy",
                    "mechanic_spacing regroup map={} instance={} seconds={} moves={} reissues={} cut={} members={} "
                    "bots={} per_bot_min={:.1f}", key.first, key.second, (now - run.start) / 1000, sofar.moves,
                    sofar.reissues, sofar.cut, sofar.members.size(), run.bots,
                    SpacingStepsPerBotMinute(sofar.moves, run.bots, now - run.start));
            }
        }
        std::lock_guard<std::mutex> lock(spacingCountLock);
        for (auto run = spacingRuns.begin(); run != spacingRuns.end();)
        {
            if (engaged.contains(run->first))
            {
                ++run;
                continue;
            }
            SpacingCount count;
            if (auto const found = spacingCounts.find(run->first); found != spacingCounts.end())
                count = std::move(found->second);
            SpacingRun const& ended = run->second;
            std::uint32_t const bots = std::max(ended.bots, ended.botsLate);
            std::uint32_t const lateMoves = ended.regroup ? count.moves - ended.movesAt : 0;
            std::uint32_t const lateCut = ended.regroup ? count.cut - ended.cutAt : 0;
            std::uint64_t const lateMs = ended.regroup ? now - ended.regroupAt : 0;
            std::uint32_t const lateReissues = ended.regroup ? count.reissues - ended.reissuesAt : 0;
            float const rate = SpacingStepsPerBotMinute(count.moves, bots, now - ended.start);
            float const lateRate = SpacingStepsPerBotMinute(lateMoves, ended.botsLate, lateMs);
            LOG_INFO("module.leeroy",
                "mechanic_spacing off map={} instance={} moves={} reissues={} members={} seconds={} cut={} bots={} "
                "per_bot_min={:.1f} p2_seconds={} p2_moves={} p2_reissues={} p2_cut={} p2_bots={} "
                "p2_per_bot_min={:.1f}", run->first.first, run->first.second, count.moves, count.reissues,
                count.members.size(), (now - ended.start) / 1000, count.cut, bots, rate, lateMs / 1000, lateMoves,
                lateReissues, lateCut, ended.botsLate, lateRate);
            runsEnded.insert(run->first);
            run = spacingRuns.erase(run);
        }
        std::erase_if(spacingCounts, [&](auto const& item) { return !spacingRuns.contains(item.first); });
    }
    if (!runsEnded.empty())
    {
        // A run's steps and holds end with it: none counts as a body, or holds, in the next pull. A hold goes by the
        // run it was taken in, wherever its bot is now.
        std::lock_guard<std::mutex> lock(memoLock);
        std::erase_if(spacingMemos, [&](auto const& item)
        {
            auto const member = next->members.find(item.first);
            return member == next->members.end() || runsEnded.contains(member->second.key);
        });
        std::erase_if(spacingHolds, [&](auto const& item)
        {
            return !next->members.contains(item.first)
                || std::any_of(runsEnded.begin(), runsEnded.end(), [&](MapKey const& key)
                    { return SpacingHoldEndsWith(item.second.stamp, key.first, key.second); });
        });
    }

    std::size_t const members = next->members.size();
    std::size_t const instances = next->instances.size();
    {
        std::lock_guard<std::mutex> lock(memoLock);
        std::erase_if(memos, [&](auto const& item) { return !next->members.contains(item.first); });
        std::erase_if(issued, [&](auto const& item) { return !next->members.contains(item.first); });
        std::erase_if(yielded, [&](auto const& item) { return !next->members.contains(item.first); });
        std::erase_if(respondAts, [&](auto const& item) { return !next->members.contains(item.first); });
        std::erase_if(clearAts, [&](auto const& item) { return !next->members.contains(item.first); });
        std::erase_if(spacingMemos, [&](auto const& item) { return !next->members.contains(item.first); });
        std::erase_if(spacingHolds, [&](auto const& item) { return !next->members.contains(item.first); });
    }
    // A responder waiting out the humanizer's delay acts meanwhile: a cast it began then that would outlast the wait
    // is interrupted, so it sets out on time (playerbots moves nobody while a cast is prepared).
    if (HumanizerDelayOn())
    {
        HumanizerWorldTimer const timed; // the humanizer's world-thread time (world_us)
        std::vector<std::pair<Player*, Humanizer::Hold>> holding;
        {
            std::lock_guard<std::mutex> lock(memoLock);
            for (auto const& [key, bodies] : collected.responders)
                for (Player* body : bodies)
                    if (auto const found = respondAts.find(body->GetGUID().GetCounter()); found != respondAts.end())
                        holding.emplace_back(body, found->second);
        }
        for (auto const& [body, hold] : holding)
            HumanizerInterruptHeldCast(body, hold);
    }
    {
        std::lock_guard<std::mutex> lock(yieldLock);
        std::uint64_t const now = NowMs();
        std::erase_if(orderYields, [&](auto const& item) { return now >= item.second; });
    }
    responders.store(!next->instances.empty(), std::memory_order_relaxed);
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        snapshot = std::move(next);
    }
    std::set<std::uint64_t> spacingPacked;
    for (MapKey const& key : spacing)
        spacingPacked.insert(Packed(key));
    StoreSpacingKeys(spacingPacked);

    if (++passes >= kPassesPerSummary)
    {
        passes = 0;
        Summarise(members, instances, collected);
    }
}

void MechanicYield(std::uint32_t guid)
{
    std::lock_guard<std::mutex> lock(yieldLock);
    orderYields[guid] = NowMs() + kOrderYieldMs;
}

void RegisterMechanicsHandler()
{
    RegisterCommand("raid_mechanics", [](nlohmann::json const& message) -> LeeroyCommandResult
    {
        std::string error;
        auto table = ParseRaidMechanics(message, error);
        if (!table)
            return {false, error};
        TableKey const key{table->map, table->difficulty};
        std::uint64_t const serial = LeeroyModule::Instance().Bridge().ConnectionSerial();
        if (serial != tablesSerial)
        {
            tables.clear(); // the last mind's tables never mix with this one's
            tablesSerial = serial;
        }
        if (!tables.contains(key) && tables.size() >= kMechanicMaxTables)
            return {false, "too_many_tables"};
        std::size_t const rules = table->rules.size();
        tables[key] = std::make_shared<MechanicTable const>(std::move(*table));
        LOG_INFO("module.leeroy", "mechanic_table map={} difficulty={} rules={}", key.first, uint32(key.second),
            rules);
        return {true, {}};
    });
}

namespace
{
class MechanicSpellScript : public AllSpellScript
{
public:
    MechanicSpellScript()
        : AllSpellScript("LeeroyMechanicSpellScript",
              {ALLSPELLHOOK_ON_PREPARE, ALLSPELLHOOK_ON_CAST, ALLSPELLHOOK_ON_CAST_CANCEL}) { }

    void OnSpellPrepare(Spell* spell, Unit* caster, SpellInfo const* info) override { CastStart(spell, caster, info); }

    void OnSpellCast(Spell* spell, Unit* caster, SpellInfo const* info, bool /*skipCheck*/) override
    {
        CastLanded(spell, caster, info);
    }

    void OnSpellCastCancel(Spell* /*spell*/, Unit* caster, SpellInfo const* info, bool /*bySelf*/) override
    {
        CastCancelled(caster, info);
    }
};

class MechanicUnitScript : public UnitScript
{
public:
    MechanicUnitScript() : UnitScript("LeeroyMechanicUnitScript", true, {UNITHOOK_ON_AURA_APPLY}) { }

    void OnAuraApply(Unit* unit, Aura* aura) override { AuraApplied(unit, aura); }
};
}

void AddMechanicScripts()
{
    new MechanicSpellScript();
    new MechanicUnitScript();
}
}
