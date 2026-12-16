// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "MechanicJob.h"
#include "GuildPorts.h"
#include "HazardJob.h"
#include "HumanizerJob.h"
#include "LeeroyHumanizer.h"
#include "LeeroyMechanicPolicy.h"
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
    std::lock_guard<std::mutex> lock(eventLock);
    bool changed = false;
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
            changed = true;
        }
    if (changed)
        ++eventVersion;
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

class Responder final : public PlayerbotMechanicGuard
{
public:
    bool Active() const override { return anyActive.load(std::memory_order_acquire); }

    bool Binds(Player* bot) override
    {
        Plan plan;
        return Resolve(bot, false, plan);
    }

    bool MechanicSpot(Player* bot, float& x, float& y, float& z) override
    {
        Plan plan;
        std::uint32_t const guid = bot ? bot->GetGUID().GetCounter() : 0;
        if (!Resolve(bot, true, plan))
        {
            Forget(guid);
            return false;
        }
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
    }

    bool MechanicRefuses(Player* bot, float x, float y, float z) override
    {
        Plan plan;
        return Resolve(bot, true, plan) && MechanicRefusesMove(PointOf(bot), HazardPoint{x, y, z}, plan.duties,
            plan.hazards, bot->GetCombatReach(), SightOf(plan));
    }
};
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

void ReloadMechanics()
{
    enabled.store(sConfigMgr->GetOption<bool>("Leeroy.Mechanics.Enable", true), std::memory_order_relaxed);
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
                event.key, event.cancelled, event.periodic});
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
                "mechanic_response id={} spell={} kind={} members={} map={} instance={} cancelled={}", end.id,
                end.spell, MechanicKindName(end.kind), end.members, end.key.first, end.key.second,
                end.cancelled ? 1 : 0);

    // Spots keep clear of the ground hazards there while a mechanic is in force.
    for (MapKey const& key : inForce)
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

    std::size_t const members = next->members.size();
    std::size_t const instances = next->instances.size();
    {
        std::lock_guard<std::mutex> lock(memoLock);
        std::erase_if(memos, [&](auto const& item) { return !next->members.contains(item.first); });
        std::erase_if(issued, [&](auto const& item) { return !next->members.contains(item.first); });
        std::erase_if(yielded, [&](auto const& item) { return !next->members.contains(item.first); });
        std::erase_if(respondAts, [&](auto const& item) { return !next->members.contains(item.first); });
        std::erase_if(clearAts, [&](auto const& item) { return !next->members.contains(item.first); });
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
