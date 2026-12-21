// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "HazardJob.h"
#include "GroupRezJob.h"
#include "GuildPorts.h"
#include "HumanizerJob.h"
#include "LeeroyHazardPolicy.h"
#include "LeeroyHumanizer.h"
#include "OfflineRaidJob.h"
#include "Realm/RealmPorts.h"
#include "CellImpl.h"
#include "Config.h"
#include "Creature.h"
#include "DBCStores.h"
#include "DynamicObject.h"
#include "Formations.h"
#include "GameObject.h"
#include "GameTime.h"
#include "GridNotifiers.h"
#include "Group.h"
#include "Log.h"
#include "Map.h"
#include "MoveSpline.h"
#include "ObjectAccessor.h"
#include "PathGenerator.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "PlayerbotAIConfig.h"
#include "Playerbots.h"
#include "ScriptMgr.h"
#include "Spell.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "WorldSession.h"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

// The follow-spot and exit hook comes from the local playerbots patch; without it only the non-combat avoid aoe
// part works.
#if __has_include("PlayerbotHazardFilter.h")
#include "PlayerbotHazardFilter.h"
#define LEEROY_HAS_HAZARD_FILTER 1
#else
#define LEEROY_HAS_HAZARD_FILTER 0
#endif

namespace Leeroy::Guild
{
namespace
{
using MapKey = std::pair<std::uint32_t, std::uint32_t>; // map id, instance id

constexpr std::uint32_t kPassMs = 500;
constexpr float kScanYards = 70.0f;              // zones that can reach a spot moved the most
constexpr float kAnchorYards = 15.0f;            // a member this far from every scan centre gets its own

std::atomic<bool> enabled{false};
#if defined(DOJO_RAID_ACCEPTANCE) && DOJO_RAID_ACCEPTANCE
std::uint32_t dojoOwner = 0;
bool dojoWasEnabled = false;
#endif

bool ContextEnabled()
{
#if defined(DOJO_RAID_ACCEPTANCE) && DOJO_RAID_ACCEPTANCE
    if (dojoOwner) return true;
#endif
    return enabled.load(std::memory_order_relaxed) && GuildEnabled();
}

std::uint32_t ContextOwner()
{
#if defined(DOJO_RAID_ACCEPTANCE) && DOJO_RAID_ACCEPTANCE
    if (dojoOwner) return dojoOwner;
#endif
    return HumanGuid();
}

bool ContextMember(Player* bot, Player* owner)
{
#if defined(DOJO_RAID_ACCEPTANCE) && DOJO_RAID_ACCEPTANCE
    if (dojoOwner && owner && bot->GetSession() && owner->GetSession())
        return bot != owner && bot->GetSession()->GetAccountId() == owner->GetSession()->GetAccountId();
#endif
    (void)owner;
    return bot->GetGUID().GetCounter() != HumanGuid() && IsCast(bot->GetGUID().GetCounter());
}
// The masters whose bots the last pass made aware (0: none), so map threads turn every other bot away at once: the
// owner, and the running offline raid's driver (HazardAwareMaster).
std::atomic<std::uint32_t> awareMaster{0};
std::atomic<std::uint32_t> awareDriver{0};
std::uint32_t untilPass = 0;
std::uint64_t summaryMs = 0;
std::uint64_t version = 0;

// World thread: the bodies whose non-combat avoid aoe this job added, by the life it was added to.
struct Owned
{
    Player* player = nullptr;
    PlayerbotAI* ai = nullptr;
    WorldSession* session = nullptr;
    std::uint32_t readds = 0;
};
std::map<std::uint32_t, Owned> owned;

// Written whole by the world thread each pass, read by map threads.
using HazardAges = std::unordered_map<std::uint64_t, Humanizer::HazardAge>; // by zone id
struct Snapshot
{
    std::uint64_t version = 0;
    std::unordered_map<std::uint32_t, MapKey> aware;
    std::unordered_set<std::uint32_t> tanks; // aware members playerbots reads as tanks: they hold an add in its fire
    std::map<MapKey, std::vector<HazardZone>> zones;
    std::size_t zoneCount = 0;
    // While the humanizer's delay is on: each zone's own onset as the core exposes its age, and the pass that first
    // published it (kept from pass to pass), for the urgent draw's anchor (ExitWaits). Not part of the version.
    std::map<MapKey, HazardAges> ages;
};
std::mutex snapshotLock;
std::shared_ptr<Snapshot const> snapshot;

struct PoisonRoutes
{
    std::uint64_t attempts = 0, pathRejected = 0, endRejected = 0, collisionRejected = 0, budgetRejected = 0, waits = 0;
    std::uint32_t rejectedTypes = 0, maxHeightErrorMm = 0;
    // The waits that held the bot's own spot, by why (HazardLegReason; in combat a navmesh refusal holds too), and the
    // answers that gave the walk back to follow's own path because only the navmesh refused it (Refused or
    // RefusedShut with no leg), of them those where a moving npc shut the straight walk farther on (RefusedShut).
    std::uint64_t heldShut = 0, heldRefused = 0, heldThreat = 0, yielded = 0, yieldedShut = 0;
    // Candidates refused with no path check: farther along a ray the navmesh already cut short (HazardOnCutRay).
    std::uint64_t raySkipped = 0;
};

struct PoisonWindow
{
    std::uint64_t hitEvents = 0;
    std::uint64_t botSamples = 0;
    std::uint64_t hazardSamples = 0;
    PoisonRoutes routes;
    // The longest hold a member was in (HazardHoldFor), where it stood, and every member held in the window.
    std::uint64_t holdMaxMs = 0;
    HazardPoint holdAt;
    std::unordered_set<std::uint32_t> heldMembers;
};
std::mutex poisonLock;
std::map<MapKey, PoisonWindow> poisonWindows;
std::uint64_t poisonOverflow = 0;
constexpr std::size_t kPoisonWindows = 64;
// Each member's hold under way in the Living Poison hall, by guid (poisonLock held): gone with its next answer that
// does not hold, and in Summarise once it has not held for a minute (a member gone from the hall).
std::unordered_map<std::uint32_t, HazardHoldClock> followHolds;
constexpr std::uint64_t kHoldForgetMs = 60000;

PoisonWindow* PoisonCounter(MapKey key) // poisonLock held
{
    auto const found = poisonWindows.find(key);
    if (found != poisonWindows.end()) return &found->second;
    if (poisonWindows.size() >= kPoisonWindows)
    {
        ++poisonOverflow;
        return nullptr;
    }
    return &poisonWindows[key];
}

std::uint64_t NowMs();

// One follow answer's routes; `held`: it held the bot `guid` on its own spot there.
void NotePoisonRoutes(MapKey key, PoisonRoutes const& routes, std::uint32_t guid, std::optional<HazardPoint> held)
{
    if (key.first != 533) return;
    std::uint64_t const now = NowMs();
    std::lock_guard<std::mutex> lock(poisonLock);
    std::uint64_t heldMs = 0;
    if (held)
        heldMs = HazardHoldFor(followHolds[guid], now);
    else
        followHolds.erase(guid);
    if (!routes.attempts && !routes.waits && !routes.yielded) return;
    auto* counter = PoisonCounter(key);
    if (!counter) return;
    if (held)
    {
        counter->heldMembers.insert(guid);
        if (heldMs >= counter->holdMaxMs)
        {
            counter->holdMaxMs = heldMs;
            counter->holdAt = *held;
        }
    }
    auto& total = counter->routes;
    total.heldShut += routes.heldShut;
    total.heldRefused += routes.heldRefused;
    total.heldThreat += routes.heldThreat;
    total.yielded += routes.yielded;
    total.yieldedShut += routes.yieldedShut;
    total.raySkipped += routes.raySkipped;
    total.attempts += routes.attempts;
    total.pathRejected += routes.pathRejected;
    total.endRejected += routes.endRejected;
    total.collisionRejected += routes.collisionRejected;
    total.budgetRejected += routes.budgetRejected;
    total.waits += routes.waits;
    total.rejectedTypes |= routes.rejectedTypes;
    total.maxHeightErrorMm = std::max(total.maxHeightErrorMm, routes.maxHeightErrorMm);
}

class HazardDamage final : public UnitScript
{
public:
    HazardDamage() : UnitScript("LeeroyHazardDamage", true, {UNITHOOK_ON_DAMAGE}) { }

    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override
    {
        if (!damage || !attacker || !attacker->IsCreature() || attacker->GetEntry() != 16027
            || !victim || !victim->IsPlayer() || victim->GetMapId() != 533
            || victim->ToPlayer()->GetCommandStatus(CHEAT_GOD))
            return;
        std::shared_ptr<Snapshot const> current;
        {
            std::lock_guard<std::mutex> lock(snapshotLock);
            current = snapshot;
        }
        if (!current) return;
        auto const member = current->aware.find(victim->GetGUID().GetCounter());
        MapKey const key{victim->GetMapId(), victim->GetInstanceId()};
        if (member == current->aware.end() || member->second != key) return;
        std::lock_guard<std::mutex> lock(poisonLock);
        if (auto* counter = PoisonCounter(key)) ++counter->hitEvents;
    }
};

// Map threads: each member's last answer, reused while the question barely moved.
struct Memo
{
    std::uint64_t version = 0;
    HazardPoint asked;
    bool moved = false;
    HazardPoint answer;
    std::uint64_t askedMs = 0; // the exit's: when it last gave this answer (NowMs)
};
std::mutex memoLock;
std::unordered_map<std::uint32_t, Memo> spotMemo;
std::unordered_map<std::uint32_t, Memo> exitMemo;
std::unordered_map<std::uint32_t, Memo> detourMemo; // asked: the follow goal; answer: the waypoint
std::unordered_map<std::uint32_t, HazardExitGuard> exitGuards;
std::unordered_map<std::uint32_t, HazardDetourTrack> detourTracks;
std::unordered_map<std::uint32_t, Humanizer::Hold> exitDelays; // the humanizer's: when a bot that stepped in sets out
std::unordered_map<std::uint32_t, std::uint64_t> exitClear; // the humanizer's: when the exit last saw it stand clear
std::set<std::uint32_t> spotMembers; // members whose follow spot moved, for the minute's summary
std::set<std::uint32_t> exitMembers;
std::set<std::uint32_t> detourMembers;
std::set<std::uint32_t> escapeMembers; // members an exit took off a moving npc's way
std::set<std::uint32_t> interruptMembers; // world thread: members whose cast a moving npc would have ended
std::set<std::uint32_t> wakeMembers; // world thread: members whose held AI a moving npc woke

MapKey KeyOf(Player* player) { return {player->GetMapId(), player->GetInstanceId()}; }

HazardPoint PointOf(WorldObject const* object)
{
    return {object->GetPositionX(), object->GetPositionY(), object->GetPositionZ()};
}

std::uint64_t NowMs()
{
    return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count());
}

bool SameLife(Owned const& life, Player* bot, PlayerbotAI* ai)
{
    return life.player == bot && life.ai == ai && life.session == bot->GetSession();
}

HazardMemberFacts ReadFacts(Player* bot, PlayerbotAI* ai, Player* owner, Group* group, bool on,
    OfflineFighters const& offline)
{
    std::uint32_t const guid = bot->GetGUID().GetCounter();
    HazardMemberFacts facts;
    facts.enabled = on;
    facts.cast = ContextMember(bot, owner);
    facts.bot = ai && !IsSelfBot(bot);
    facts.ownerGroup = group && bot->GetGroup() == group;
    facts.ownerMaster = ai && owner && ai->GetMaster() == owner;
    facts.fenced = Realm::RealmOwns(guid) || !Realm::NativeOwnershipReason(guid).empty();
    facts.offlineFighter = std::find(offline.guids.begin(), offline.guids.end(), guid) != offline.guids.end();
    Player* master = ai ? ai->GetMaster() : nullptr;
    facts.driverMaster = master && offline.driver && master->GetGUID().GetCounter() == offline.driver;
    return facts;
}

// Adds or removes this job's non-combat avoid aoe on one body; true when its spots and exits use the zones. An
// offline raid's fighter is fenced, so its strategies stay its job's (DecideHazardStrategy).
bool Reconcile(Player* bot, Player* owner, Group* group, bool on, OfflineFighters const& offline = {})
{
    std::uint32_t const guid = bot->GetGUID().GetCounter();
    PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
    HazardMemberFacts const facts = ReadFacts(bot, ai, owner, group, on, offline);
    auto found = owned.find(guid);
    HazardHold hold;
    hold.journaled = found != owned.end();
    hold.present = ai && ai->HasStrategy("avoid aoe", BOT_STATE_NON_COMBAT);
    hold.sameLife = !hold.journaled || SameLife(found->second, bot, ai);
    switch (DecideHazardStrategy(facts, hold))
    {
        case HazardStep::Add:
            ai->ChangeStrategy("+avoid aoe", BOT_STATE_NON_COMBAT);
            if (!ai->HasStrategy("avoid aoe", BOT_STATE_NON_COMBAT))
                break;
            if (found == owned.end())
            {
                owned.emplace(guid, Owned{bot, ai, bot->GetSession(), 0});
                LOG_INFO("module.leeroy", "hazard_avoid_on guid={}", guid);
            }
            else if (++found->second.readds % 50 == 1) // a reset (a leader change, raid habits) dropped it
                LOG_INFO("module.leeroy", "hazard_avoid_readded guid={} readds={}", guid, found->second.readds);
            break;
        case HazardStep::Remove:
            ai->ChangeStrategy("-avoid aoe", BOT_STATE_NON_COMBAT);
            owned.erase(found);
            LOG_INFO("module.leeroy", "hazard_avoid_off guid={} reason={}", guid, HazardOffReason(facts));
            break;
        case HazardStep::Forget:
            owned.erase(found);
            break;
        case HazardStep::None:
            break;
    }
    return HazardAware(facts);
}

bool DamagingTrigger(std::uint32_t spellId)
{
    SpellInfo const* info = sSpellMgr->GetSpellInfo(spellId);
    if (!info)
        return false;
    for (std::uint8_t i = 0; i < MAX_SPELL_EFFECTS; ++i)
        if (info->Effects[i].Effect == SPELL_EFFECT_SCHOOL_DAMAGE)
            return true;
    return false;
}

// A persistent area that hurts: damage over time, or a periodic trigger of a damage spell. Dummy areas are
// mostly markers; stock avoid aoe still flees one once it applies.
bool DamagingArea(SpellInfo const* info)
{
    for (std::uint8_t i = 0; i < MAX_SPELL_EFFECTS; ++i)
    {
        auto const& effect = info->Effects[i];
        if (effect.Effect != SPELL_EFFECT_PERSISTENT_AREA_AURA)
            continue;
        switch (effect.ApplyAuraName)
        {
            case SPELL_AURA_PERIODIC_DAMAGE:
            case SPELL_AURA_PERIODIC_DAMAGE_PERCENT:
            case SPELL_AURA_PERIODIC_LEECH:
                return true;
            case SPELL_AURA_PERIODIC_TRIGGER_SPELL:
            case SPELL_AURA_PERIODIC_TRIGGER_SPELL_WITH_VALUE:
                if (DamagingTrigger(effect.TriggerSpell))
                    return true;
                break;
            default:
                break;
        }
    }
    return false;
}

// As playerbots' "nearest trap with damage".
bool PeriodicDamageTrap(SpellInfo const* info)
{
    for (std::uint8_t i = 0; i < MAX_SPELL_EFFECTS; ++i)
        if (info->Effects[i].Effect == SPELL_EFFECT_APPLY_AURA
            && info->Effects[i].ApplyAuraName == SPELL_AURA_PERIODIC_DAMAGE)
            return true;
    return false;
}

// The first (10-man or normal) difficulty version of a spell; 0 when it has no difficulty versions.
std::uint32_t FirstVersion(std::uint32_t spellId)
{
    if (std::uint32_t const row = sSpellMgr->GetSpellDifficultyId(spellId))
        if (SpellDifficultyEntry const* entry = sSpellDifficultyStore.LookupEntry(row))
            for (int32 spell : entry->SpellID)
                if (spell > 0)
                    return static_cast<std::uint32_t>(spell);
    return 0;
}

HazardSpellIds Ids(std::uint32_t spellId)
{
    return {spellId, FirstVersion(spellId), 0};
}

// The three kinds stock avoid aoe knows, measured as it measures them, around one scan centre.
struct HazardScanner
{
    Player* reference;
    float x;
    float y;
    float stockCap;
    std::set<uint32> const& whitelist;
    std::set<ObjectGuid>& seen;
    std::vector<HazardZone>& zones;
    // The humanizer's anchor (null while its delay is off): each zone's age, kept from the last pass when it had one.
    HazardAges* ages = nullptr;
    HazardAges const* lastAges = nullptr;
    std::uint64_t now = 0;

    // Every phase: each zone keeps its object's phase mask, and a body meets only the zones of its own phases
    // (HazardApplies), so members split between Halion's two realms each see their own.
    bool Near(WorldObject const* object) const
    {
        return object->IsInWorld() && object->GetExactDist2d(x, y) <= kScanYards;
    }

    // `ageMs`: how long the object has been a hazard, where the core exposes it.
    void Note(WorldObject const* object, float radius, bool held = false, std::optional<std::uint32_t> ageMs = {})
    {
        if (!(radius > 0.0f) || !seen.insert(object->GetGUID()).second)
            return;
        std::uint64_t const id = object->GetGUID().GetRawValue();
        zones.push_back({object->GetPositionX(), object->GetPositionY(), object->GetPositionZ(), radius, id,
            object->GetPhaseMask(), held, false});
        if (!ages)
            return;
        if (lastAges)
        {
            if (auto const last = lastAges->find(id); last != lastAges->end())
            {
                ages->emplace(id, last->second);
                return;
            }
        }
        std::optional<std::uint64_t> onset;
        if (ageMs)
            onset = now > *ageMs ? now - *ageMs : 0;
        ages->emplace(id, Humanizer::HazardAge{onset, now});
    }

    // An allow-listed npc that goes off when a player comes near: its trigger or its blast (this difficulty's
    // version) where it stands and, while it walks, a second ahead along its path. Nobody holds it.
    void NoteProximity(Creature const* unit, ProximityHazardRule const& rule)
    {
        float blast = 0.0f;
        if (SpellInfo const* info = rule.blast ? sSpellMgr->GetSpellInfo(rule.blast) : nullptr)
        {
            info = sSpellMgr->GetSpellForDifficultyFromSpell(info, unit);
            for (std::uint8_t i = 0; i < MAX_SPELL_EFFECTS; ++i)
                blast = std::max(blast, info->Effects[i].CalcRadius());
        }
        float const radius = HazardProximityRadius(rule, blast, unit->GetCombatReach());
        if (radius <= 0.0f || !seen.insert(unit->GetGUID()).second)
            return;
        std::optional<HazardPoint> next;
        float speed = 0.0f;
        if (Movement::MoveSpline const* spline = unit->movespline;
            spline && spline->Initialized() && !spline->Finalized())
        {
            G3D::Vector3 const point = spline->CurrentDestination();
            next = HazardPoint{point.x, point.y, point.z};
            speed = spline->Velocity();
        }
        HazardZone const led = HazardLeadZone({unit->GetPositionX(), unit->GetPositionY(), unit->GetPositionZ(), radius,
            unit->GetGUID().GetRawValue(), unit->GetPhaseMask(), false, false}, next, speed);
        zones.push_back(rule.walks ? HazardHaltedZone(led) : led); // at its path's end it is still a mover
    }

    void Visit(DynamicObjectMapType& m)
    {
        for (auto itr = m.begin(); itr != m.end(); ++itr)
        {
            DynamicObject* area = itr->GetSource();
            if (!area || !Near(area))
                continue;
            SpellInfo const* info = sSpellMgr->GetSpellInfo(area->GetSpellId());
            Unit* caster = area->GetCaster();
            if (!info || info->IsPositive() || !caster || caster->IsFriendlyTo(reference) || !DamagingArea(info))
                continue;
            // Its age: the cast time stamped on it when it was made, on GameTime's ms clock.
            std::uint32_t const age = Humanizer::StampAgeMs(area->GetUInt32Value(DYNAMICOBJECT_CASTTIME),
                static_cast<std::uint32_t>(GameTime::GetGameTimeMS().count()));
            Note(area, HazardAvoidRadius(Ids(info->Id), area->GetRadius(), 0.0f, stockCap,
                whitelist.contains(info->Id)), false, age);
        }
    }

    void Visit(GameObjectMapType& m)
    {
        for (auto itr = m.begin(); itr != m.end(); ++itr)
        {
            GameObject* trap = itr->GetSource();
            if (!trap || !Near(trap) || !trap->isSpawned() || trap->GetGoType() != GAMEOBJECT_TYPE_TRAP)
                continue;
            if (Unit* owner = trap->GetOwner(); owner && owner->IsFriendlyTo(reference))
                continue;
            GameObjectTemplate const* info = trap->GetGOInfo();
            if (!info || info->trap.type != 0 || !info->trap.spellId || info->trap.stealthed
                || info->trap.invisible) // a player sees neither
                continue;
            SpellInfo const* spell = sSpellMgr->GetSpellInfo(info->trap.spellId);
            if (!spell || spell->IsPositive() || !PeriodicDamageTrap(spell))
                continue;
            float const radius = static_cast<float>(info->trap.diameter) / 2.0f + trap->GetCombatReach();
            Note(trap, HazardAvoidRadius(Ids(spell->Id), radius, 0.0f, stockCap, whitelist.contains(spell->Id)));
        }
    }

    void Visit(CreatureMapType& m)
    {
        for (auto itr = m.begin(); itr != m.end(); ++itr)
        {
            Creature* unit = itr->GetSource();
            if (!unit || !Near(unit) || !unit->IsAlive() || unit->IsCritter() || reference->IsFriendlyTo(unit))
                continue;
            if (auto const rule = ProximityHazardFor(unit->GetEntry()))
            {
                NoteProximity(unit, *rule);
                continue;
            }
            // An unselectable trigger npc, as stock; any other unit only for an allow-listed burning aura of an add
            // (HeldAuraHazard), which tanks stand in.
            bool const trigger = unit->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
            float radius = 0.0f;
            // Its age: the oldest of the damaging auras whose duration the core keeps (a permanent one has none). Not
            // its spawn, which the core does not keep to the ms: Grobbulus's cloud is harmless and unseen until its
            // aura lands a second after it appears.
            std::optional<std::uint32_t> age;
            for (AuraType type : {SPELL_AURA_PERIODIC_TRIGGER_SPELL, SPELL_AURA_PERIODIC_TRIGGER_SPELL_WITH_VALUE})
                for (AuraEffect const* effect : unit->GetAuraEffectsByType(type))
                {
                    SpellInfo const* aura = effect->GetSpellInfo();
                    SpellInfo const* damage =
                        aura ? sSpellMgr->GetSpellInfo(aura->Effects[effect->GetEffIndex()].TriggerSpell) : nullptr;
                    if (!damage)
                        continue;
                    // A 25-man aura (54362) triggers its own spell (54363): its 10-man twin's trigger names it too.
                    SpellInfo const* firstAura = sSpellMgr->GetSpellInfo(FirstVersion(aura->Id));
                    HazardSpellIds ids = Ids(damage->Id);
                    ids[2] = firstAura ? firstAura->Effects[effect->GetEffIndex()].TriggerSpell : 0;
                    for (std::uint8_t j = 0; j < MAX_SPELL_EFFECTS; ++j)
                        if (damage->Effects[j].Effect == SPELL_EFFECT_SCHOOL_DAMAGE)
                        {
                            float const spellRadius = damage->Effects[j].CalcRadius();
                            float const reach = unit->GetCombatReach();
                            bool const whitelisted = whitelist.contains(damage->Id);
                            radius = std::max(radius, trigger
                                ? HazardTriggerZoneRadius(ids, spellRadius, reach, stockCap, whitelisted)
                                : HazardHeldAuraRadius(ids, spellRadius, reach, whitelisted));
                            if (auto const lasted = Humanizer::AuraAgeMs(effect->GetBase()->GetMaxDuration(),
                                    effect->GetBase()->GetDuration()))
                                age = std::max(age.value_or(0), *lasted);
                            break;
                        }
                }
            Note(unit, radius, !trigger, age);
        }
    }

    template <class NotInterested>
    void Visit(GridRefMgr<NotInterested>&)
    {
    }
};

// The npcs on the proximity list that walk (moving now, or a walker standing at its path's end) round one body, at the
// moment of asking and in its phases, each with what it catches when set off (HazardBurstRadius). Read-only.
struct BlastScanner
{
    Player* bot;
    std::vector<HazardBlaster>& npcs;
    HazardScanSkips* skips = nullptr;

    void Skip(std::uint32_t HazardScanSkips::*why) const
    {
        if (skips)
            ++(skips->*why);
    }

    static float RadiusOf(std::uint32_t spellId, Creature const* unit)
    {
        float radius = 0.0f;
        if (SpellInfo const* info = spellId ? sSpellMgr->GetSpellInfo(spellId) : nullptr)
        {
            info = sSpellMgr->GetSpellForDifficultyFromSpell(info, unit);
            for (std::uint8_t i = 0; i < MAX_SPELL_EFFECTS; ++i)
                radius = std::max(radius, info->Effects[i].CalcRadius());
        }
        return radius;
    }

    void Visit(CreatureMapType& m)
    {
        for (auto itr = m.begin(); itr != m.end(); ++itr)
        {
            Creature* unit = itr->GetSource();
            if (!unit || !unit->IsInWorld() || !unit->IsAlive())
                continue;
            auto const rule = ProximityHazardFor(unit->GetEntry());
            if (!rule)
                continue;
            if (unit->GetExactDist2d(bot) > kScanYards)
            {
                Skip(&HazardScanSkips::beyond);
                continue;
            }
            if (!(unit->GetPhaseMask() & bot->GetPhaseMask()))
            {
                Skip(&HazardScanSkips::phase);
                continue;
            }
            if (bot->IsFriendlyTo(unit))
            {
                Skip(&HazardScanSkips::friendly);
                continue;
            }
            Movement::MoveSpline const* spline = unit->movespline;
            bool const walking = spline && spline->Initialized() && !spline->Finalized();
            if (!walking && !rule->walks)
            {
                Skip(&HazardScanSkips::standing);
                continue;
            }
            float const burst = HazardBurstRadius(*rule, RadiusOf(rule->burst, unit), RadiusOf(rule->blast, unit),
                unit->GetCombatReach());
            std::optional<HazardPoint> next;
            float speed = 0.0f;
            if (walking)
            {
                G3D::Vector3 const point = spline->CurrentDestination();
                next = HazardPoint{point.x, point.y, point.z};
                speed = spline->Velocity();
            }
            HazardPoint const at = PointOf(unit);
            HazardZone const led = HazardLeadZone({at.x, at.y, at.z, burst}, next, speed);
            npcs.push_back({at, led.vx, led.vy, led.until, burst, rule->walks});
        }
    }

    template <class NotInterested>
    void Visit(GridRefMgr<NotInterested>&)
    {
    }
};

// One scan per map around him and around any member far from him, shared by every aware member there.
void Publish(Player* owner, std::vector<Player*> const& aware, bool on, std::uint32_t driver)
{
    auto next = std::make_shared<Snapshot>();
    std::shared_ptr<Snapshot const> previous;
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        previous = snapshot;
    }
    if (on && !aware.empty())
    {
        bool const aged = HumanizerDelayOn();
        std::uint64_t const now = NowMs();
        float const stockCap = sPlayerbotAIConfig.MaxAoeAvoidRadius;
        auto const& whitelist = sPlayerbotAIConfig.AoeAvoidSpellWhitelist;
        std::map<MapKey, std::vector<Player*>> byMap;
        for (Player* bot : aware)
        {
            next->aware[bot->GetGUID().GetCounter()] = KeyOf(bot);
            if (PlayerbotAI::IsTank(bot, true))
                next->tanks.insert(bot->GetGUID().GetCounter());
            byMap[KeyOf(bot)].push_back(bot);
        }
        for (auto const& [key, bots] : byMap)
        {
            Map* map = bots.front()->GetMap();
            if (!map)
                continue;
            bool const ownerHere = owner && owner->IsInMap(bots.front());
            Player* reference = ownerHere ? owner : bots.front();
            std::vector<HazardPoint> anchors;
            if (ownerHere)
                anchors.push_back(PointOf(owner));
            for (Player* bot : bots)
            {
                HazardPoint const at = PointOf(bot);
                if (std::none_of(anchors.begin(), anchors.end(), [&](HazardPoint const& anchor)
                        { return std::hypot(anchor.x - at.x, anchor.y - at.y) <= kAnchorYards; }))
                    anchors.push_back(at);
            }
            std::set<ObjectGuid> seen;
            auto& zones = next->zones[key];
            HazardAges* ages = aged ? &next->ages[key] : nullptr;
            HazardAges const* lastAges = nullptr;
            if (aged && previous)
            {
                if (auto const last = previous->ages.find(key); last != previous->ages.end())
                    lastAges = &last->second;
            }
            for (HazardPoint const& anchor : anchors)
            {
                HazardScanner scanner{reference, anchor.x, anchor.y, stockCap, whitelist, seen, zones, ages, lastAges,
                    now};
                Cell::VisitObjects(anchor.x, anchor.y, map, scanner, kScanYards);
            }
            next->zoneCount += zones.size();
        }
    }
    {
        std::lock_guard<std::mutex> lock(memoLock);
        auto const gone = [&](auto const& item) { return !next->aware.contains(item.first); };
        std::erase_if(spotMemo, gone);
        std::erase_if(exitMemo, gone);
        std::erase_if(detourMemo, gone);
        std::erase_if(exitGuards, gone);
        std::erase_if(detourTracks, gone);
        std::erase_if(exitDelays, gone);
        std::erase_if(exitClear, gone);
    }
    // Record exposure as well as hits, so zero hits without a nearby hazard is
    // not mistaken for a successful crossing. Only IDs/counts reach the log.
    for (auto const& [key, zones] : next->zones)
    {
        if (key.first != 533) continue;
        auto const poisons = std::count_if(zones.begin(), zones.end(), [](HazardZone const& zone)
        {
            ObjectGuid const guid(zone.id);
            return guid.IsCreature() && guid.GetEntry() == 16027;
        });
        if (!poisons) continue;
        auto const bots = std::count_if(next->aware.begin(), next->aware.end(),
            [&](auto const& member) { return member.second == key; });
        if (!bots) continue;
        std::lock_guard<std::mutex> lock(poisonLock);
        if (auto* counter = PoisonCounter(key))
        {
            counter->botSamples += bots;
            counter->hazardSamples += poisons;
        }
    }
    // A new version only when the zones changed, so the answers memoised against them hold between passes.
    // Publish has one world-thread writer; compare the immutable vectors without
    // holding the lock used by every map-thread reader.
    next->version = previous && previous->zones == next->zones ? previous->version : ++version;
    awareMaster.store(owner && !next->aware.empty() ? owner->GetGUID().GetCounter() : 0, std::memory_order_relaxed);
    awareDriver.store(!next->aware.empty() ? driver : 0, std::memory_order_relaxed);
    std::lock_guard<std::mutex> lock(snapshotLock);
    snapshot = std::move(next);
}

// Map threads: the bot's master is one the last pass served (HazardAwareMaster).
bool AwareMasterOf(PlayerbotAI* ai)
{
    Player* master = ai ? ai->GetMaster() : nullptr;
    return master && HazardAwareMaster(master->GetGUID().GetCounter(), awareMaster.load(std::memory_order_relaxed),
        awareDriver.load(std::memory_order_relaxed));
}

// The zones of the bot's map that move and concern it (its phases, its tank reading), from a published snapshot;
// none when the last pass did not find it aware.
std::vector<HazardZone> MovingZonesFor(std::shared_ptr<Snapshot const> const& current, Player* bot)
{
    std::vector<HazardZone> out;
    if (!current)
        return out;
    std::uint32_t const guid = bot->GetGUID().GetCounter();
    auto const member = current->aware.find(guid);
    if (member == current->aware.end() || member->second != KeyOf(bot))
        return out;
    auto const zones = current->zones.find(member->second);
    if (zones == current->zones.end())
        return out;
    bool const tank = current->tanks.contains(guid);
    for (HazardZone const& zone : zones->second)
        if (zone.moving && HazardApplies(zone, bot->GetPhaseMask(), tank))
            out.push_back(zone);
    return out;
}

// What the exit's guard judges a bot by, from one published snapshot: where it stands, the rest of the walk it is on
// (another mover's, if any) and every zone that concerns it (its phases, its tank reading), moving or not, as the exit
// reads them; none when no moving zone concerns it.
struct GuardView
{
    HazardPoint at;
    std::vector<HazardPoint> path;
    std::vector<HazardZone> zones;
};
// The walk the bot is on, for HazardMovingThreat: its spline's points still ahead, from the end of the segment under
// way, until they run kHazardMovingNearYards past the bot (empty when it is not walking). The core's path bends (round
// a ledge, say), so the straight line to its final end can leave clear while the bot walks on into a slime; and it
// lays a point every 4 yards or so, so the segment under way alone ends mid-lane on a walk across one.
std::vector<HazardPoint> WalkUnderWay(Player* bot)
{
    std::vector<HazardPoint> path;
    if (!bot->isMoving() || !bot->movespline || !bot->movespline->Initialized() || bot->movespline->Finalized())
        return path;
    Movement::MoveSpline::MySpline const& spline = bot->movespline->_Spline();
    HazardPoint from = PointOf(bot);
    float yards = 0.0f;
    for (int i = bot->movespline->_currentSplineIdx() + 1; i <= spline.last() && yards < kHazardMovingNearYards; ++i)
    {
        G3D::Vector3 const& point = spline.getPoint(i);
        path.push_back({point.x, point.y, point.z});
        yards += std::hypot(point.x - from.x, point.y - from.y);
        from = path.back();
    }
    return path;
}

std::optional<GuardView> GuardViewOf(std::shared_ptr<Snapshot const> const& current, Player* bot)
{
    if (MovingZonesFor(current, bot).empty())
        return std::nullopt;
    auto const member = current->aware.find(bot->GetGUID().GetCounter());
    auto const zones = current->zones.find(member->second);
    return GuardView{PointOf(bot), WalkUnderWay(bot),
        HazardZonesFor(zones->second, bot->GetPhaseMask(), current->tanks.contains(member->first))};
}

// The exit's last answer for the bot, if it has one (map threads write it, the world thread reads it between them).
std::optional<HazardExitAnswer> ExitAnswerOf(Player* bot)
{
    std::lock_guard<std::mutex> lock(memoLock);
    if (auto const memo = exitMemo.find(bot->GetGUID().GetCounter()); memo != exitMemo.end())
        return HazardExitAnswer{memo->second.asked, memo->second.moved, memo->second.askedMs};
    return std::nullopt;
}

// That answer from where the bot stands now: Moves, None (for HazardExitStateAt's 2 s), or Unknown.
HazardExitState ExitStateAt(Player* bot, HazardPoint at)
{
    return HazardExitStateAt(ExitAnswerOf(bot), at, NowMs());
}

// What held the bot's AI as a pass ends that hold (HazardWakeCounts), read before the reset.
HazardWakeFacts WakeFactsOf(Player* bot, PlayerbotAI* ai, bool interrupted)
{
    HazardWakeFacts held;
    held.seated = bot->IsSitState();
    Player* master = ai->GetMaster();
    held.masterSeated = master && master->IsSitState();
    if (Spell* spell = bot->GetCurrentSpell(CURRENT_GENERIC_SPELL); spell && spell->getState() == SPELL_STATE_PREPARING)
        held.castMs = spell->GetCastTime();
    held.interrupted = interrupted;
    held.longHold = !ai->IsActive();
    return held;
}

// World thread, after a pass: the exit cannot move a member while it casts (playerbots waits a cast-time spell out, and
// a channel holds the bot where it stands). HazardInterruptCast decides, a cast-time spell on the exit's answer as it
// stood when the cast began (HazardExitStateForCast); the cast is interrupted through playerbots, on the bot's next
// update, which comes at once: a hold on its AI is ended with the request, and counted as woken when it was a real one.
void InterruptDoomedCasts(std::vector<Player*> const& aware)
{
    std::shared_ptr<Snapshot const> current;
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        current = snapshot;
    }
    for (Player* bot : aware)
    {
        HazardCast cast = HazardCast::Preparing;
        Spell* spell = bot->GetCurrentSpell(CURRENT_GENERIC_SPELL);
        if (!spell || spell->getState() != SPELL_STATE_PREPARING)
        {
            spell = bot->GetCurrentSpell(CURRENT_CHANNELED_SPELL);
            if (!spell || !spell->IsChannelActive())
                continue;
            cast = spell->GetSpellInfo()->IsActionAllowedChannel() ? HazardCast::MovableChannel : HazardCast::Channel;
        }
        std::vector<HazardZone> const zones = MovingZonesFor(current, bot);
        if (zones.empty())
            continue;
        HazardPoint const at = PointOf(bot);
        float const left = static_cast<float>(std::max(0, spell->GetCastTimeRemaining())) / 1000.0f;
        HazardExitState const exit = cast == HazardCast::Preparing
            ? HazardExitStateForCast(ExitAnswerOf(bot), at, NowMs(), spell->GetCastTime(),
                spell->GetCastTimeRemaining())
            : ExitStateAt(bot, at);
        if (!HazardInterruptCast(at, zones, bot->GetCombatReach(), cast, left, exit))
            continue;
        if (PlayerbotAI* ai = GET_PLAYERBOT_AI(bot))
        {
            bool const held = ai->IsActionDurationActive();
            HazardWakeFacts const facts = WakeFactsOf(bot, ai, true);
            ai->RequestSpellInterrupt();
            ai->ResetActionDuration();
            interruptMembers.insert(bot->GetGUID().GetCounter());
            if (held && HazardWakeCounts(facts))
                wakeMembers.insert(bot->GetGUID().GetCounter());
        }
    }
}

// World thread, after a pass: the exit runs in the bot's own AI update, which an action can hold for seconds:
// playerbots' food cheat sits a bot down to eat and drink for up to 20 s (SetActionDuration; dungeon-clear's Smart
// Rest sits a whole party down where it stopped, in a slime's lane in the dojo gate's rest case), and an item used on
// an item (a warlock's spellstone) holds it for the cast. HazardWakeHeld decides, on the guard's own view of the bot
// (GuardViewOf, as HazardThreatenedFor); the hold is ended, so the bot's next update asks the exit, which stands it up
// and steps it aside. Only a real hold counts (HazardWakeCounts): a free bot's AI waits between its updates too. A
// caster whose interrupt this pass requested had its hold ended there (InterruptDoomedCasts).
void WakeHeldMembers(std::vector<Player*> const& aware)
{
    std::shared_ptr<Snapshot const> current;
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        current = snapshot;
    }
    for (Player* bot : aware)
    {
        PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
        if (!ai || !ai->IsActionDurationActive() || !bot->IsAlive())
            continue;
        std::optional<GuardView> const view = GuardViewOf(current, bot);
        if (!view || !HazardWakeHeld(view->at, view->path, view->zones, bot->GetCombatReach(),
                ExitStateAt(bot, view->at)))
            continue;
        HazardWakeFacts const held = WakeFactsOf(bot, ai, false);
        ai->ResetActionDuration();
        if (HazardWakeCounts(held))
            wakeMembers.insert(bot->GetGUID().GetCounter());
    }
}

// World thread, after a pass: a member waiting out the humanizer's delay in a hazard acts meanwhile, and a cast it
// began then that would outlast the wait is interrupted, so it steps out on time (HumanizerInterruptHeldCast).
void InterruptHeldCasts(std::vector<Player*> const& aware)
{
    if (!HumanizerDelayOn())
        return;
    HumanizerWorldTimer const timed; // the humanizer's world-thread time (world_us)
    std::vector<std::pair<Player*, Humanizer::Hold>> holding;
    {
        std::lock_guard<std::mutex> lock(memoLock);
        for (Player* bot : aware)
            if (auto const found = exitDelays.find(bot->GetGUID().GetCounter()); found != exitDelays.end())
                holding.emplace_back(bot, found->second);
    }
    for (auto const& [bot, hold] : holding)
        HumanizerInterruptHeldCast(bot, hold);
}

void Summarise(std::uint64_t windowMs)
{
    std::map<MapKey, PoisonWindow> poison;
    std::uint64_t overflow = 0;
    {
        std::uint64_t const now = NowMs();
        std::lock_guard<std::mutex> lock(poisonLock);
        poison.swap(poisonWindows);
        overflow = std::exchange(poisonOverflow, 0);
        std::erase_if(followHolds, [now](auto const& hold) { return now > hold.second.lastMs + kHoldForgetMs; });
    }
    for (auto const& [key, counts] : poison)
    {
        LOG_INFO("module.leeroy", "living_poison_minute map={} instance={} window_ms={} hit_events={} bot_samples={} hazard_samples={}",
            key.first, key.second, windowMs, counts.hitEvents, counts.botSamples, counts.hazardSamples);
        auto const& routes = counts.routes;
        if (routes.attempts || routes.waits || routes.yielded)
            LOG_INFO("module.leeroy", "living_poison_routes map={} instance={} attempts={} path_rejected={} end_rejected={} collision_rejected={} budget_rejected={} waits={} rejected_types={} max_height_error_mm={} held_refused={} held_shut={} held_threat={} hold_max_ms={} held_members={} hold_at={},{},{} yielded={} yielded_shut={} ray_skipped={}",
                key.first, key.second, routes.attempts, routes.pathRejected, routes.endRejected,
                routes.collisionRejected, routes.budgetRejected, routes.waits, routes.rejectedTypes,
                routes.maxHeightErrorMm, routes.heldRefused, routes.heldShut, routes.heldThreat, counts.holdMaxMs, counts.heldMembers.size(),
                std::lround(counts.holdAt.x), std::lround(counts.holdAt.y), std::lround(counts.holdAt.z),
                routes.yielded, routes.yieldedShut, routes.raySkipped);
    }
    if (overflow)
        LOG_WARN("module.leeroy", "living_poison_overflow window_ms={} unrecorded_updates={}", windowMs, overflow);
    std::size_t spots = 0;
    std::size_t exits = 0;
    std::size_t detours = 0;
    std::size_t escapes = 0;
    std::size_t const interrupts = interruptMembers.size();
    std::size_t const wakes = wakeMembers.size();
    interruptMembers.clear();
    wakeMembers.clear();
    {
        std::lock_guard<std::mutex> lock(memoLock);
        spots = spotMembers.size();
        exits = exitMembers.size();
        detours = detourMembers.size();
        escapes = escapeMembers.size();
        spotMembers.clear();
        exitMembers.clear();
        detourMembers.clear();
        escapeMembers.clear();
    }
    std::shared_ptr<Snapshot const> current;
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        current = snapshot;
    }
    if (spots || exits || detours || escapes || interrupts || wakes)
        LOG_INFO("module.leeroy",
            "hazards_minute aware={} zones={} spot_members={} detour_members={} exit_members={} escape_members={} "
            "interrupt_members={} wake_members={}",
            current ? current->aware.size() : std::size_t(0), current ? current->zoneCount : std::size_t(0), spots,
            detours, exits, escapes, interrupts, wakes);
}

#if LEEROY_HAS_HAZARD_FILTER
constexpr std::size_t kCandidates = 6; // safe spots tried against the navmesh per answer
constexpr std::size_t kEscapeCandidates = 12; // escapes from moving npcs: walls beside a lane clip more of them
constexpr float kMemoYards = 0.5f;

// How near the bot's follow walks it before it stops, from its edge: its formation's own distance (chaos, the
// default, widens it by up to about 3.5 yards every few seconds). A waypoint or leg must lie beyond it.
float FollowStop(PlayerbotAI* ai)
{
    if (Formation* formation = ai ? ai->GetAiObjectContext()->GetValue<Formation*>("formation")->Get() : nullptr)
        return formation->GetMaxDistance();
    return sPlayerbotAIConfig.FollowDistance;
}

bool Close(HazardPoint a, HazardPoint b)
{
    return std::hypot(a.x - b.x, a.y - b.y) < kMemoYards && std::fabs(a.z - b.z) < 2.0f;
}

// Map thread. The zones on the bot's map that concern it (its phases; an add's own aura not for a tank) when the
// last pass found it aware, else null; `hold` keeps them alive, `own` holds the bot's share when it differs, and
// `selection` is what answers from that share are memoised against (HazardSelectionKey).
std::vector<HazardZone> const* ZonesFor(Player* bot, PlayerbotAI*& ai, std::shared_ptr<Snapshot const>& hold,
    std::vector<HazardZone>& own, std::uint64_t& selection)
{
    if (!enabled.load(std::memory_order_relaxed))
        return nullptr;
    ai = GET_PLAYERBOT_AI(bot);
    if (!AwareMasterOf(ai))
        return nullptr; // every other bot, at once
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        hold = snapshot;
    }
    if (!hold)
        return nullptr;
    auto const member = hold->aware.find(bot->GetGUID().GetCounter());
    if (member == hold->aware.end() || member->second != KeyOf(bot))
        return nullptr;
    auto const zones = hold->zones.find(member->second);
    if (zones == hold->zones.end() || zones->second.empty())
        return nullptr;
    std::uint32_t const phase = bot->GetPhaseMask();
    bool const tank = hold->tanks.contains(member->first);
    selection = HazardSelectionKey(hold->version, phase, tank);
    if (std::all_of(zones->second.begin(), zones->second.end(),
            [&](HazardZone const& zone) { return HazardApplies(zone, phase, tank); }))
        return &zones->second;
    own = HazardZonesFor(zones->second, phase, tank);
    return own.empty() ? nullptr : &own;
}

#if defined(PLAYERBOTS_HAZARD_FILTER_REZ_START)
// Map thread. The last pass found the bot aware, in his group or the running offline raid: ZonesFor's test,
// whatever zones it found there.
bool AwareOf(Player* bot)
{
    if (!enabled.load(std::memory_order_relaxed))
        return false;
    if (!AwareMasterOf(GET_PLAYERBOT_AI(bot)))
        return false;
    std::shared_ptr<Snapshot const> hold;
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        hold = snapshot;
    }
    if (!hold)
        return false;
    auto const member = hold->aware.find(bot->GetGUID().GetCounter());
    return member != hold->aware.end() && member->second == KeyOf(bot);
}
#endif

// Map threads, once a minute, in Naxxramas (map 533), for a member the last pass made aware or one his bots follow:
// what follow's hazard filter had to go on there, beside what a scan made at that moment holds (counts only). The
// zones from the last pass that concern it, the moving ones, and those within kHazardMovingNearYards on its floor (the
// moving leg's condition, HazardMovingLeg); then a blaster scan round it (HazardBlastersNear): the npcs it kept,
// walking and lane walkers among them, and the ones it passed over, by why. Group rez logs the same scan counts at a
// cast (`group_rez_scan`), so one run shows whether both miss the slimes. It samples the first time a slime is around
// (HazardSampleNext): a moving zone in the snapshot, or a fresh scan that finds one, kept or passed over for its phase,
// friendliness or standing (not `beyond`: those lie past kScanYards in a visited cell).
std::atomic<std::uint64_t> followScanLoggedMs{0}, followScanProbedMs{0};

void NoteFollowScan(Player* bot, PlayerbotAI* ai)
{
    std::uint64_t const now = NowMs();
    std::uint64_t last = followScanLoggedMs.load(std::memory_order_relaxed);
    if (last && now - last < kHazardSampleLineMs)
        return; // this minute's line is spent
    std::uint32_t const guid = bot->GetGUID().GetCounter();
    Player* master = ai ? ai->GetMaster() : nullptr;
    std::uint32_t const owner = awareMaster.load(std::memory_order_relaxed);
    bool const ownerLed = master && owner && master->GetGUID().GetCounter() == owner;
    std::shared_ptr<Snapshot const> current;
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        current = snapshot;
    }
    bool aware = false;
    std::uint32_t zones = 0, moving = 0, nearMoving = 0;
    HazardPoint const at = PointOf(bot);
    if (current)
    {
        auto const member = current->aware.find(guid);
        if (member != current->aware.end() && member->second == KeyOf(bot))
        {
            aware = true;
            bool const tank = current->tanks.contains(guid);
            if (auto const found = current->zones.find(member->second); found != current->zones.end())
                for (HazardZone const& zone : found->second)
                {
                    if (!HazardApplies(zone, bot->GetPhaseMask(), tank))
                        continue;
                    ++zones;
                    if (!zone.moving)
                        continue;
                    ++moving;
                    if (std::fabs(zone.z - at.z) <= kHazardHeightYards
                        && std::hypot(zone.x - at.x, zone.y - at.y) <= kHazardMovingNearYards)
                        ++nearMoving;
                }
        }
    }
    if (!aware && !ownerLed)
        return; // not one of his members
    std::uint64_t probed = followScanProbedMs.load(std::memory_order_relaxed);
    HazardSampleStep const step = HazardSampleNext(now, last, probed, moving);
    if (step == HazardSampleStep::Wait)
        return;
    HazardScanSkips skips;
    std::vector<HazardBlaster> npcs;
    if (step == HazardSampleStep::Scan)
    {
        if (!followScanProbedMs.compare_exchange_strong(probed, now, std::memory_order_relaxed))
            return; // another map thread scanned just now
        npcs = HazardBlastersNear(bot, &skips);
        if (npcs.empty() && !skips.phase && !skips.friendly && !skips.standing)
            return; // no slime around yet
    }
    if (!followScanLoggedMs.compare_exchange_strong(last, now, std::memory_order_relaxed))
        return; // another map thread logged this minute
    if (step == HazardSampleStep::Log)
        npcs = HazardBlastersNear(bot, &skips);
    HazardScanCounts const counts = HazardCountScan(at, npcs, bot->GetCombatReach(), 0.0f);
    LOG_INFO("module.leeroy",
        "hazard_follow_scan bot={} owner_led={} aware={} zones={} moving={} near_moving={} blasters={} walkers={} "
        "lane_walkers={} beyond={} phase={} friendly={} standing={}",
        guid, ownerLed ? 1 : 0, aware ? 1 : 0, zones, moving, nearMoving, counts.blasters, counts.walkers,
        counts.laneWalkers, skips.beyond, skips.phase, skips.friendly, skips.standing);
}

// The first candidate the navmesh reaches from `from` that lands clear, no farther than the maximum shift and,
// for a detour, at least `minShift` away along a straight line that stays out of every zone.
bool FirstReachable(Player* bot, HazardPoint from, std::vector<HazardPoint> const& candidates,
    std::vector<HazardZone> const& zones, float reach, bool lineMustBeClear, float minShift, HazardPoint& out)
{
    for (HazardPoint const& candidate : candidates)
    {
        float x = candidate.x;
        float y = candidate.y;
        float z = candidate.z;
        if (!bot->GetMap()->CheckCollisionAndGetValidCoords(bot, from.x, from.y, from.z, x, y, z))
            continue;
        HazardPoint const landed{x, y, z};
        float const shift = std::hypot(landed.x - from.x, landed.y - from.y);
        if (!HazardClear(landed, zones, reach) || shift > kHazardMaxShiftYards || shift < minShift
            || (lineMustBeClear && !HazardSegmentClear(from, landed, zones, reach)))
            continue;
        out = landed;
        return true;
    }
    return false;
}

// The first escape spot (HazardEscapeSpots) the navmesh reaches straight from `from` that still is one where it
// landed (HazardEscapeClear, by the same test the spots passed).
bool FirstEscape(Player* bot, HazardPoint from, HazardEscapes const& escapes, std::vector<HazardZone> const& zones,
    float reach, HazardPoint& out)
{
    for (HazardPoint const& candidate : escapes.spots)
    {
        float x = candidate.x;
        float y = candidate.y;
        float z = candidate.z;
        if (!bot->GetMap()->CheckCollisionAndGetValidCoords(bot, from.x, from.y, from.z, x, y, z))
            continue;
        HazardPoint const landed{x, y, z};
        if (!HazardEscapeClear(from, landed, zones, reach, escapes.kept))
            continue;
        out = landed;
        return true;
    }
    return false;
}

// The humanizer's normal delay on follow (HumanizerFollowHolds): only for the last pass's members following their
// master, and only where no hazard concerns the bot (it stands in none and none of its zones walks).
bool FollowWaits(Player* bot, PlayerbotAI*& ai, std::vector<HazardZone> const* zones, HazardPoint goal)
{
    if (!ai)
        ai = GET_PLAYERBOT_AI(bot);
    if (!HumanizerFollowing(ai))
        return false; // every other bot, at once
    if (zones && (HazardAt(PointOf(bot), *zones, bot->GetCombatReach())
            || std::any_of(zones->begin(), zones->end(), [](HazardZone const& zone) { return zone.moving; })))
        return false;
    bool const walking = bot->isMoving() || (bot->movespline && !bot->movespline->Finalized());
    bool const away = bot->GetDistance(goal.x, goal.y, goal.z) > FollowStop(ai);
    return HumanizerFollowHolds(bot, ai, walking, away);
}

// The humanizer's urgent delay on an exit (memoLock not held): drawn when the bot first stands in a zone that stays,
// held until then; a moving npc coming onto it, or a zone it stands in that walks, sets it out at once. The draw runs
// from the exposure's onset where the pass read the zones' ages (`ages`): a zone that came up under the bot since the
// exit last saw it clear (Humanizer::ExposureOnset), so a draw the hazard pass and the AI update already spent is not
// waited again; one it walked into, or of unknown age, runs from now.
bool ExitWaits(std::uint32_t guid, std::vector<HazardZone> const& standing, bool threat, std::uint64_t now,
    HazardAges const* ages)
{
    bool const urgent = threat || std::any_of(standing.begin(), standing.end(),
        [](HazardZone const& zone) { return zone.moving; });
    std::optional<Humanizer::Hold> hold;
    std::optional<std::uint64_t> clear;
    {
        std::lock_guard<std::mutex> lock(memoLock);
        auto const found = exitDelays.find(guid);
        if (urgent)
        {
            exitDelays[guid] = Humanizer::Hold{now, now};
            return false;
        }
        if (found != exitDelays.end())
            hold = found->second;
        else if (auto const seen = exitClear.find(guid); seen != exitClear.end())
            clear = seen->second;
    }
    if (!hold)
    {
        std::vector<Humanizer::HazardAge> exposed;
        if (ages)
            for (HazardZone const& zone : standing)
                if (auto const age = ages->find(zone.id); age != ages->end())
                    exposed.push_back(age->second);
        std::optional<std::uint64_t> const onset = Humanizer::ExposureOnset(exposed, clear);
        hold = Humanizer::Hold{now, now + HumanizerUrgentDelayMs(guid, now, onset, std::nullopt, 0)};
        std::lock_guard<std::mutex> lock(memoLock);
        exitDelays[guid] = *hold;
    }
    return Humanizer::HoldUntil(now, hold->respondAtMs, std::nullopt, 0);
}

// The humanizer's personal space for a spot the filter picks (HumanizerSpace): against the other aware members of the
// bot's instance where they stand and where the same answer sent them (`reserved`), and its master. `leaving`: the
// bot's position while it stands in a known hazard. memoLock not held.
void SpaceFor(Player* bot, PlayerbotAI* ai, Snapshot const& hold, std::uint32_t guid, HazardPoint from,
    std::optional<HazardPoint> toward, std::optional<HazardPoint> leaving, std::vector<HazardPoint>& candidates,
    std::unordered_map<std::uint32_t, Memo> const& reserved)
{
    std::optional<Humanizer::Role> const role = HumanizerRoleOf(guid);
    if (!role || *role == Humanizer::Role::Tank)
        return;
    MapKey const key = KeyOf(bot);
    std::vector<std::uint32_t> mates;
    std::vector<HazardPoint> others;
    for (auto const& [other, where] : hold.aware)
    {
        if (other == guid || where != key)
            continue;
        mates.push_back(other);
        Player* mate = ObjectAccessor::GetPlayer(bot->GetMap(), ObjectGuid::Create<HighGuid::Player>(other));
        if (mate && mate->IsInWorld() && mate->IsAlive())
            others.push_back(PointOf(mate));
    }
    if (Player* master = ai ? ai->GetMaster() : nullptr; master && master->IsInMap(bot) && master->IsAlive())
        others.push_back(PointOf(master));
    {
        std::lock_guard<std::mutex> lock(memoLock);
        for (std::uint32_t mate : mates)
            if (auto const found = reserved.find(mate); found != reserved.end() && found->second.moved)
                others.push_back(found->second.answer);
    }
    HumanizerSpace(guid, *role, from, toward, leaving, candidates, others);
}

class GroupHazardFilter final : public PlayerbotHazardFilter
{
public:
    // The formation spot moved off a hazard (the goal), then, while the straight walk to it would cross one, a
    // waypoint round it: follow never walks the bot through a hazard to reach him.
    bool SafeFollowSpot(Player* bot, float& x, float& y, float& z) override
    {
        PlayerbotAI* ai = nullptr;
        std::shared_ptr<Snapshot const> hold;
        std::vector<HazardZone> own;
        std::uint64_t selection = 0;
        std::vector<HazardZone> const* zones = ZonesFor(bot, ai, hold, own, selection);
        if (bot->GetMapId() == 533)
            NoteFollowScan(bot, ai);
        // The humanizer's normal delay: a start from rest waits its draw where it stands, unless a hazard concerns it
        // (the zones' own legs, waits and step-asides come first).
        if (HumanizerDelayOn() && FollowWaits(bot, ai, zones, HazardPoint{x, y, z}))
        {
            x = bot->GetPositionX();
            y = bot->GetPositionY();
            z = bot->GetPositionZ();
            return true;
        }
        if (!zones)
            return false;
        std::uint32_t const guid = bot->GetGUID().GetCounter();
        float const reach = bot->GetCombatReach();
        HazardPoint const spot{x, y, z};
        HazardPoint const at = PointOf(bot);

        Memo goal{selection, spot, false, spot, 0};
        bool known = false;
        {
            std::lock_guard<std::mutex> lock(memoLock);
            auto const found = spotMemo.find(guid);
            if (found != spotMemo.end() && found->second.version == selection && Close(found->second.asked, spot))
            {
                goal = found->second;
                known = true;
            }
        }
        if (!known)
        {
            auto candidates = HazardSafeSpots(spot, at, *zones, reach, kCandidates);
            if (!candidates.empty() && HumanizerSpaceOn())
            {
                // Standing in a known hazard (as FollowWaits reads it, leaving the bot to the exit's urgent path),
                // the walk to its follow spot is a way out.
                std::optional<HazardPoint> const leaving =
                    HazardAt(at, *zones, reach) ? std::optional<HazardPoint>(at) : std::nullopt;
                SpaceFor(bot, ai, *hold, guid, spot, at, leaving, candidates, spotMemo);
            }
            goal.moved =
                !candidates.empty() && FirstReachable(bot, spot, candidates, *zones, reach, false, 0.0f, goal.answer);
            std::lock_guard<std::mutex> lock(memoLock);
            spotMemo[guid] = goal;
            if (goal.moved)
                spotMembers.insert(guid);
        }

        HazardPoint target = goal.answer;
        bool changed = goal.moved;
        float const step = HazardDetourStep(FollowStop(ai), reach);
        std::optional<HazardPoint> const waypoint =
            Detour(bot, guid, at, goal.answer, *zones, reach, selection, step);
        if (waypoint)
        {
            target = *waypoint;
            changed = true;
        }
        // Near a moving npc, short legs (or a wait), so follow plans again from each fresh pass.
        unsigned pathChecks = 0;
        PoisonRoutes routes;
        std::vector<HazardCutRay> cut; // the rays from `at` the navmesh cut short
        std::optional<HazardPoint> landed; // the last spot passed, at the navmesh's own height there
        auto const reachable = [&](HazardPoint const& candidate)
        {
            if (std::hypot(candidate.x - at.x, candidate.y - at.y) < 0.01f)
                return true; // waiting does not need a new route
            if (HazardOnCutRay(cut, at, candidate))
            {
                ++routes.raySkipped; // the same boundary cuts it short: no check of its own
                return false;
            }
            if (++pathChecks > kCandidates)
            {
                ++routes.budgetRejected;
                return false;
            }
            ++routes.attempts;
            PathGenerator path(bot);
            path.SetUseRaycast(true); // preserve the straight leg's hazard proof
            path.SetPathLengthLimit(kScanYards);
            if (!path.CalculatePath(candidate.x, candidate.y, candidate.z)
                || path.GetPathType() != PATHFIND_NORMAL || path.GetPath().empty())
            {
                ++routes.pathRejected;
                routes.rejectedTypes |= path.GetPathType();
                if (path.GetPathType() & PATHFIND_INCOMPLETE)
                    HazardNoteCutRay(cut, at, candidate);
                return false;
            }
            // The core's raycast branch normalizes its path points but does not
            // update GetActualEndPosition(). Inspect the actual walking endpoint.
            auto const& end = path.GetPath().back();
            // The walk must end where it was asked to, in the plane. Its height is the navmesh's own floor there,
            // not the straight line between the bot and its goal that the candidate's height came from (up to 2
            // yards off in the hall, 2026-12-11), so it is kept, and the gap only counted.
            routes.maxHeightErrorMm = std::max(routes.maxHeightErrorMm,
                static_cast<std::uint32_t>(std::min(1000000.0f, std::fabs(end.z - candidate.z) * 1000.0f)));
            if (std::hypot(end.x - candidate.x, end.y - candidate.y) > 0.25f)
            {
                ++routes.endRejected;
                return false;
            }
            HazardPoint const ground{candidate.x, candidate.y, end.z};
            // The leg judged the spot at the line's height: a floor height that puts it on another level is judged
            // again there.
            if (!HazardStandClear(ground, *zones, reach))
            {
                ++routes.endRejected;
                return false;
            }
            float const height = bot->GetCollisionHeight() * 0.5f;
            // The route is already complete. Check collision trees directly;
            // CheckCollisionAndGetValidCoords would build a second navmesh ray.
            bool const clear = bot->GetMap()->GetMapCollisionData().GetStaticTree().isInLineOfSight(
                       at.x, at.y, at.z + height, ground.x, ground.y, ground.z + height,
                       VMAP::ModelIgnoreFlags::Nothing)
                && bot->GetMap()->GetDynamicMapTree().isInLineOfSight(
                       at.x, at.y, at.z + height, ground.x, ground.y, ground.z + height,
                       bot->GetPhaseMask(), VMAP::ModelIgnoreFlags::Nothing);
            if (!clear)
                ++routes.collisionRejected;
            else
                landed = ground;
            return clear;
        };
        HazardLegReason why = HazardLegReason::None;
        std::optional<HazardPoint> held;
        // Only out of combat does a navmesh refusal give the walk back: in combat follow's long path would keep the
        // exit's escape waiting for it.
        bool const mayYield = ai->GetState() == BOT_STATE_NON_COMBAT;
        if (auto const leg = HazardMovingLeg(
                at, goal.answer, waypoint, *zones, reach, step, std::cref(reachable), &why, mayYield))
        {
            target = *leg;
            changed = true;
            if (landed && std::hypot(target.x - landed->x, target.y - landed->y) < 0.01f)
                target.z = landed->z; // where the navmesh put the walk's end
            if (std::hypot(target.x - at.x, target.y - at.y) < 0.01f)
            {
                ++routes.waits;
                switch (why)
                {
                    case HazardLegReason::Shut: ++routes.heldShut; break;
                    case HazardLegReason::Refused:
                    case HazardLegReason::RefusedShut: ++routes.heldRefused; break;
                    case HazardLegReason::Threat: ++routes.heldThreat; break;
                    case HazardLegReason::None: break;
                }
                if (why != HazardLegReason::None)
                    held = at;
            }
        }
        else if (why == HazardLegReason::Refused || why == HazardLegReason::RefusedShut)
        {
            ++routes.yielded;
            if (why == HazardLegReason::RefusedShut)
                ++routes.yieldedShut;
        }
        NotePoisonRoutes(KeyOf(bot), routes, guid, held);
        if (!changed)
            return false;
        x = target.x;
        y = target.y;
        z = target.z;
        return true;
    }

#if defined(PLAYERBOTS_HAZARD_FILTER_REZ_START)
    // Another rez about to start (playerbots' own resurrect, dungeon-clear's): group rez's verdict
    // (RezStartVerdictFor), its hazard part for the bots this filter serves (AwareOf). A refusal gives a cast spot
    // when one was found, else leaves the bot's own position: hold.
    bool RezStartRefused(Player* bot, Player* body, std::uint32_t castMs, float range, float& x, float& y, float& z)
        override
    {
        std::optional<HazardPoint> spot;
        if (RezStartVerdictFor(bot, body, castMs, range, AwareOf(bot), spot) == RezStartVerdict::Allow)
            return false;
        if (spot)
        {
            x = spot->x;
            y = spot->y;
            z = spot->z;
        }
        return true;
    }
#endif

    bool HazardExit(Player* bot, float& x, float& y, float& z) override
    {
        PlayerbotAI* ai = nullptr;
        std::shared_ptr<Snapshot const> hold;
        std::vector<HazardZone> own;
        std::uint64_t selection = 0;
        std::vector<HazardZone> const* zones = ZonesFor(bot, ai, hold, own, selection);
        if (!zones)
            return false;
        std::uint32_t const guid = bot->GetGUID().GetCounter();
        float const reach = bot->GetCombatReach();
        HazardPoint const at = PointOf(bot);
        std::vector<HazardZone> standing;
        for (HazardZone const& zone : *zones)
            if (InHazard(at, zone, reach))
                standing.push_back(zone);
        // A moving npc coming onto the bot's spot, unless another mover's walk (not this exit's own, which ends where
        // the exit sent it) leaves in time along the path under way.
        std::vector<HazardPoint> path = WalkUnderWay(bot);
        if (!path.empty())
        {
            G3D::Vector3 const end = bot->movespline->FinalDestination();
            std::lock_guard<std::mutex> lock(memoLock);
            if (auto const exit = exitMemo.find(guid); exit != exitMemo.end() && exit->second.moved
                && std::hypot(exit->second.answer.x - end.x, exit->second.answer.y - end.y) < 2.0f)
                path.clear();
        }
        bool const threat = HazardMovingThreat(at, path, *zones, reach);
        if (standing.empty() && !threat)
        {
            std::optional<std::uint64_t> const clearAt = HumanizerDelayOn() ? std::optional(NowMs()) : std::nullopt;
            std::lock_guard<std::mutex> lock(memoLock);
            exitMemo.erase(guid);
            exitDelays.erase(guid);
            if (clearAt)
                exitClear[guid] = *clearAt; // the humanizer's anchor: a zone known by now it would walk into later
            if (auto const guard = exitGuards.find(guid); guard != exitGuards.end())
                guard->second.standing.clear(); // stood clear: whatever it steps into next is an entry
            return false;
        }
        std::uint64_t const now = NowMs();
        // The humanizer's urgent delay: a bot that stepped into a hazard that stays, or that one came up under, reacts
        // its draw after the exposure began. Never while a moving npc comes onto it or it stands in one that walks.
        if (HumanizerDelayOn())
        {
            auto const ages = hold->ages.find(KeyOf(bot));
            if (ExitWaits(guid, standing, threat, now, ages == hold->ages.end() ? nullptr : &ages->second))
                return false;
        }

        Memo memo{selection, at, false, at, 0};
        std::optional<HazardPoint> goal;
        bool known = false;
        bool yielded = false;
        bool yieldStarts = false;
        bool escapeOnly = false;
        std::optional<Memo> previous;
        {
            std::lock_guard<std::mutex> lock(memoLock);
            auto const found = exitMemo.find(guid);
            // Entries count per zone, into a zone it did not stand in at its last answer and never into one that
            // moves (it walked onto the bot); an exit planned again inside the same zones counts nothing. A moving
            // npc coming for it overrides a yield to the zones that stay, for its escape only (HazardExitPlanFor).
            HazardEntry const entry = NoteHazardZoneEntry(exitGuards[guid], standing, now);
            HazardExitPlan const plan = HazardExitPlanFor(entry, threat);
            yieldStarts = entry == HazardEntry::YieldStarts;
            escapeOnly = plan == HazardExitPlan::EscapeOnly;
            if (plan == HazardExitPlan::Yield)
                yielded = true;
            else if (found != exitMemo.end())
                previous = found->second;
            if (yielded)
                exitMemo.erase(guid);
            // Out of combat: his side is the side of the follow goal the last follow tick chose.
            if (auto const spot = spotMemo.find(guid); !yielded && spot != spotMemo.end()
                && ai->GetState() == BOT_STATE_NON_COMBAT)
                goal = spot->second.answer;
        }
        if (yieldStarts)
            LOG_INFO("module.leeroy", "hazard_exit_yield guid={} zones={}", guid, standing.size());
        if (yielded)
            return false;
        // Near a moving npc the exit escapes as the step aside does: to a spot to wait on, by a walk it never meets.
        bool const moving = threat || std::any_of(standing.begin(), standing.end(),
            [](HazardZone const& zone) { return zone.moving; });
        if (previous && previous->moved
            && (moving ? HazardEscapeClear(at, previous->answer, *zones, reach, true)
                       : HazardClear(previous->answer, *zones, reach))
            && std::hypot(previous->answer.x - at.x, previous->answer.y - at.y) <= kHazardMaxShiftYards)
        {
            memo = *previous;
            known = true;
        }
        else if (previous && !previous->moved && previous->version == selection && Close(previous->asked, at))
        {
            known = true; // the same zones from the same spot: still no way out, as of now
            std::lock_guard<std::mutex> lock(memoLock);
            if (auto const found = exitMemo.find(guid); found != exitMemo.end() && !found->second.moved)
                found->second.askedMs = now;
        }
        if (!known)
        {
            memo.askedMs = now;
            HazardPoint toward = goal.value_or(at);
            if (Player* master = ai->GetMaster(); !goal && master && master->IsInMap(bot))
                toward = PointOf(master);
            HazardEscapes const escapes =
                moving ? HazardEscapeSpots(at, toward, *zones, reach, kEscapeCandidates) : HazardEscapes{};
            bool escaped = moving && FirstEscape(bot, at, escapes, *zones, reach, memo.answer);
            if (moving && !escaped && !escapes.kept) // walls clipped every strict spot: the other tier, as with none
                escaped = FirstEscape(bot, at, HazardEscapeSpots(at, toward, *zones, reach, kEscapeCandidates, true),
                    *zones, reach, memo.answer);
            auto candidates = escaped || standing.empty() || escapeOnly ? std::vector<HazardPoint>{}
                : HazardExitSpots(at, goal, toward, *zones, reach, kCandidates);
            // An exit: only offered while it stands in `standing`, the zones its urgent delay (ExitWaits) is for.
            if (!candidates.empty() && HumanizerSpaceOn())
                SpaceFor(bot, ai, *hold, guid, at, goal.value_or(toward), at, candidates, exitMemo);
            memo.moved = escaped || (!candidates.empty()
                && FirstReachable(bot, at, candidates, *zones, reach, false, 0.0f, memo.answer));
            std::lock_guard<std::mutex> lock(memoLock);
            exitMemo[guid] = memo;
            if (memo.moved)
                (escaped ? escapeMembers : exitMembers).insert(guid);
        }
        if (!memo.moved)
            return false;
        x = memo.answer.x;
        y = memo.answer.y;
        z = memo.answer.z;
        return true;
    }

private:
    // A waypoint round the hazard in the way, kept until the bot is near it; nullopt when the way is clear.
    // `reached`: a waypoint is kept until the bot is this near, and a new one must lie at least this far away,
    // beyond the distance at which follow stops walking (HazardDetourStep).
    static std::optional<HazardPoint> Detour(Player* bot, std::uint32_t guid, HazardPoint at, HazardPoint goal,
        std::vector<HazardZone> const& zones, float reach, std::uint64_t zonesVersion, float reached)
    {
        std::optional<Memo> previous;
        {
            std::lock_guard<std::mutex> lock(memoLock);
            auto const found = detourMemo.find(guid);
            if (found != detourMemo.end())
                previous = found->second;
        }
        if (previous && previous->version == zonesVersion && Close(previous->asked, goal)
            && std::hypot(previous->answer.x - at.x, previous->answer.y - at.y) > reached
            && HazardSegmentClear(at, previous->answer, zones, reach))
            return previous->answer;
        {
            std::lock_guard<std::mutex> lock(memoLock);
            detourMemo.erase(guid);
        }
        if (HazardSegmentClear(at, goal, zones, reach) || HazardAt(at, zones, reach))
            return std::nullopt; // the straight way is clear, or stepping out comes first
        bool const movingFirst = HazardFirstCrossingMoves(at, goal, zones, reach);
        {
            std::lock_guard<std::mutex> lock(memoLock);
            // A moving npc in the way passes: no pocket to give up on.
            if (!movingFirst && !HazardDetourAllowed(detourTracks[guid], at, goal))
                return std::nullopt; // circling in a pocket between hazards: straight, as stock
        }
        auto const waypoints = HazardDetour(at, goal, zones, reach, reached);
        HazardPoint waypoint;
        if (waypoints.empty() || !FirstReachable(bot, at, waypoints, zones, reach, true, reached, waypoint))
            return std::nullopt; // clear, standing in one (the exit's job), or no way round: straight as stock
        std::lock_guard<std::mutex> lock(memoLock);
        detourMemo[guid] = Memo{zonesVersion, goal, true, waypoint, 0};
        detourMembers.insert(guid);
        return waypoint;
    }
};
#endif
}

std::vector<HazardZone> ScanHazardZones(Player* reference, std::vector<HazardPoint> const& anchors)
{
    std::vector<HazardZone> zones;
    Map* map = reference && reference->IsInWorld() ? reference->GetMap() : nullptr;
    if (!map)
        return zones;
    std::set<ObjectGuid> seen;
    for (HazardPoint const& anchor : anchors)
    {
        HazardScanner scanner{reference, anchor.x, anchor.y, sPlayerbotAIConfig.MaxAoeAvoidRadius,
            sPlayerbotAIConfig.AoeAvoidSpellWhitelist, seen, zones};
        Cell::VisitObjects(anchor.x, anchor.y, map, scanner, kScanYards);
    }
    return zones;
}

void ReloadHazards()
{
    enabled.store(sConfigMgr->GetOption<bool>("Leeroy.Hazards.Enable", true), std::memory_order_relaxed);
    untilPass = 0;
}

#if defined(DOJO_RAID_ACCEPTANCE) && DOJO_RAID_ACCEPTANCE
void DojoHazardOwner(std::uint32_t guid)
{
    // The map-thread movement callbacks also consult the master enable flag.
    // Preserve it across the synthetic group; no other group enters its snapshot.
    if (guid && !dojoOwner)
    {
        dojoWasEnabled = enabled.load(std::memory_order_relaxed);
        enabled.store(true, std::memory_order_relaxed);
    }
    else if (!guid && dojoOwner)
        enabled.store(dojoWasEnabled, std::memory_order_relaxed);
    dojoOwner = guid;
    untilPass = 0;
}

bool DojoHazardAware(Player* bot)
{
    std::shared_ptr<Snapshot const> current;
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        current = snapshot;
    }
    if (!current || !bot)
        return false;
    auto const member = current->aware.find(bot->GetGUID().GetCounter());
    return member != current->aware.end() && member->second == KeyOf(bot);
}
#endif

void InstallHazardFilter()
{
#if LEEROY_HAS_HAZARD_FILTER
    static GroupHazardFilter filter;
    PlayerbotHazardFilter::Set(&filter);
    LOG_INFO("module.leeroy", "mod-leeroy: hazard filter installed");
#else
    LOG_INFO("module.leeroy", "mod-leeroy: hazard filter unavailable: playerbots lacks PlayerbotHazardFilter");
#endif
}

void TickHazards(std::uint32_t diffMs)
{
    summaryMs += diffMs;
    if (summaryMs >= 60000)
    {
        Summarise(summaryMs);
        summaryMs = 0;
    }
    if (diffMs < untilPass)
    {
        untilPass -= diffMs;
        return;
    }
    untilPass = kPassMs;

    bool const on = ContextEnabled();
    std::uint32_t const human = ContextOwner();
    Player* owner = on && human ? FindOnline(human) : nullptr;
    Group* group = owner ? owner->GetGroup() : nullptr;
    if (group && (group->isBGGroup() || group->isBFGroup()))
        group = nullptr;

    // The running offline raid's fighters, under its driver: aware while the switch is on, their strategies its own.
    OfflineFighters const offline = on ? OfflineRaidFighters() : OfflineFighters{};
    std::set<std::uint32_t> guids;
    for (auto const& item : owned)
        guids.insert(item.first);
    if (group)
        for (GroupReference* ref = group->GetFirstMember(); ref; ref = ref->next())
            if (Player* member = ref->GetSource())
                guids.insert(member->GetGUID().GetCounter());
    guids.insert(offline.guids.begin(), offline.guids.end());
    guids.erase(human);

    std::vector<Player*> aware;
    for (std::uint32_t guid : guids)
    {
        if (!ObjectAccessor::FindConnectedPlayer(ObjectGuid::Create<HighGuid::Player>(guid)))
        {
            owned.erase(guid); // logged out: its AI and strategies went with it
            continue;
        }
        Player* bot = FindOnline(guid);
        if (!bot || bot->IsBeingTeleported())
            continue; // between maps: decided once it lands
        if (Reconcile(bot, owner, group, on, offline))
            aware.push_back(bot);
    }
    Publish(owner, aware, on, offline.driver);
    InterruptDoomedCasts(aware);
    WakeHeldMembers(aware);
    InterruptHeldCasts(aware);
}

std::vector<HazardBlaster> HazardBlastersNear(Player* bot, HazardScanSkips* skips)
{
    std::vector<HazardBlaster> npcs;
    Map* map = bot && bot->IsInWorld() ? bot->GetMap() : nullptr;
    if (!map || !ContextEnabled())
        return npcs;
    BlastScanner scanner{bot, npcs, skips};
    Cell::VisitObjects(bot->GetPositionX(), bot->GetPositionY(), map, scanner, kScanYards);
    return npcs;
}

bool HazardThreatenedFor(Player* bot)
{
    std::shared_ptr<Snapshot const> current;
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        current = snapshot;
    }
    std::optional<GuardView> const view = GuardViewOf(current, bot);
    return view && HazardMovingThreat(view->at, view->path, view->zones, bot->GetCombatReach());
}

std::uint32_t HazardContextOwner()
{
#if defined(DOJO_RAID_ACCEPTANCE) && DOJO_RAID_ACCEPTANCE
    if (dojoOwner) return dojoOwner;
#endif
    return GuildEnabled() ? HumanGuid() : 0;
}

bool HazardCastMember(Player* bot, Player* owner) { return bot && ContextMember(bot, owner); }

bool HazardStandsIn(Player* bot)
{
    std::shared_ptr<Snapshot const> current;
    {
        std::lock_guard<std::mutex> lock(snapshotLock);
        current = snapshot;
    }
    if (!current || !bot)
        return false;
    std::uint32_t const guid = bot->GetGUID().GetCounter();
    auto const member = current->aware.find(guid);
    if (member == current->aware.end() || member->second != KeyOf(bot))
        return false;
    auto const zones = current->zones.find(member->second);
    if (zones == current->zones.end())
        return false;
    HazardPoint const at = PointOf(bot);
    bool const tank = current->tanks.contains(guid);
    return std::any_of(zones->second.begin(), zones->second.end(), [&](HazardZone const& zone)
        { return HazardApplies(zone, bot->GetPhaseMask(), tank) && InHazard(at, zone, bot->GetCombatReach()); });
}

void AddHazardScripts() { new HazardDamage(); }

void FlushHazardSummary()
{
    if (summaryMs) Summarise(summaryMs);
    summaryMs = 0;
}

bool HazardsServeOfflineRaids() { return ContextEnabled(); }

void ApplyHazards(Player* bot)
{
    bool const on = ContextEnabled();
    Player* owner = on ? FindOnline(ContextOwner()) : nullptr;
    Group* group = owner ? owner->GetGroup() : nullptr;
    if (!bot || !group || group->isBGGroup() || group->isBFGroup())
        return;
    Reconcile(bot, owner, group, on);
}
}
