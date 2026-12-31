// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoTjsObserver.h"

#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Temple of the Jade Serpent gate's observer: every map 960 instance gets the lines the judge
// (dojo/leeroy_dojo/realm/tjs.py) reads, as ToT's observer does for map 643 (DojoTottObserver.cpp). Its first player
// entering opens its run with the open line; its last player leaving closes it with the mech line. Each second it
// samples what the instance shows (DojoTjsRun.h's Sample); the hooks below feed the casts, hits, heals, auras, deaths,
// summons, doors, credits and kill XP. It reads the world and changes nothing in it but the run setup's two writes
// (task10b-observer-design.md section 14): the force `.dojo tjs force` left pending goes into the next instance made
// (Q2), and each member's XP is zeroed at the member's first entry into an instance (Q1).
#include "DojoTjsRun.h"
#include "DojoTjsStimulus.h"
#include "TempleOfTheJadeSerpent.h"
#include "AllCreatureScript.h"
#include "AllGameObjectScript.h"
#include "AllMapScript.h"
#include "AllSpellScript.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Creature.h"
#include "CreatureAI.h"
#include "GameObject.h"
#include "GameTime.h"
#include "GlobalScript.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "PlayerScript.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "Spell.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "UnitScript.h"
#include "World.h"

#include <array>
#include <list>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <utility>
#include <vector>

namespace
{
using namespace Dojo::Tjs;
using Acore::ChatCommands::ChatCommandTable;  // not the whole namespace: its Variant would hide the Lib's
using Acore::ChatCommands::Console;
using Acore::ChatCommands::Tail;
using Dojo::Dungeon::OthersRemain;
using Dojo::Dungeon::Present;
namespace L = Leeroy::Tjs;

constexpr uint32 TickMs = 1000;
Position const RoomCenter = { RoomCenterX, RoomCenterY, RoomCenterZ, RoomCenterO };

// What the samples read that no instance data names: the suns, the trial's foes and the figments summoned, and the
// doors by guid (the TJS script registers its doors only through LoadDoorData, so GetGameObject has none; Q9).
struct Tracked
{
    std::set<ObjectGuid> suns;
    std::set<ObjectGuid> foes;  // Strife and Peril
    std::set<ObjectGuid> figments;
    std::array<ObjectGuid, DoorCount> doors{};
};

// Map threads and the world thread both reach the runs.
std::recursive_mutex observer;
std::map<uint32, Run> runs;          // the open runs, by instance
std::map<uint32, uint32> sinceTick;  // each open instance's time since its last tick
std::map<uint32, Tracked> tracked;   // by instance, from its creation to its unloading
RunSetup setup;

uint64 Now() { return uint64(GameTime::GetGameTimeMS().count()); }

bool Tjs(Map const* map) { return map && map->GetId() == Id::Map && map->GetInstanceId() != 0; }

Run* RunOf(Map const* map)
{
    if (!Tjs(map))
        return nullptr;
    auto const it = runs.find(map->GetInstanceId());
    return it == runs.end() ? nullptr : &it->second;
}

Who WhoOf(Unit const* unit) { return Who{ unit->GetGUID().GetRawValue(), unit->IsPlayer() ? 0u : unit->GetEntry() }; }

void Write(std::vector<std::string> const& lines)
{
    for (std::string const& line : lines)
        LOG_INFO("module.dojo", "{}", line);
}

InstanceScript* ScriptOf(Map* map)
{
    InstanceMap* instanceMap = map->ToInstanceMap();
    return instanceMap ? instanceMap->GetInstanceScript() : nullptr;
}

Creature* ByGuid(Map* map, InstanceScript* script, uint32 type) { return map->GetCreature(script->GetGuidData(type)); }

// A player's role as playerbots reads it.
Role RoleOf(Player* player)
{
    return PlayerbotAI::IsTank(player) ? Role::Tank : PlayerbotAI::IsHeal(player) ? Role::Healer : Role::Dps;
}

// The living non-GM players in the map. One on a far teleport still counts, as it does for the script, which makes each
// Bounds' figments from the same list. As the last player leaves, everybody on it is out of the world already.
uint32 Living(Map* map)
{
    uint32 living = 0;
    map->DoForAllPlayers([&](Player* player) {
        if (player->IsAlive() && !player->IsGameMaster())
            ++living;
    });
    return living;
}

// The four encounter states, as the instance has them now.
std::array<uint8_t, BossCount> States(InstanceScript* script)
{
    std::array<uint8_t, BossCount> states{};
    for (uint32 i = 0; i < BossCount; ++i)
        states[i] = uint8(script ? script->GetBossState(i) : TO_BE_DECIDED);  // with no script, no pull ever starts
    return states;
}

// A creature still in its fight. One that left it is on its way home and whole again, which says nothing of the pull.
bool Fights(Creature const* creature)
{
    return creature && creature->IsAlive() && creature->IsInCombat() && !creature->IsInEvadeMode();
}

double HealthPct(uint64 health, uint64 maxHealth) { return maxHealth ? 100.0 * health / maxHealth : 0.0; }

// The foes' health together, as a share of their most, while one of them fights: Lorewalker never does himself.
std::optional<double> FoesPct(std::vector<Creature*> const& foes)
{
    bool fighting = false;
    uint64 health = 0, maxHealth = 0;
    for (Creature* foe : foes)
        if (foe)
        {
            fighting = Fights(foe) || fighting;
            health += foe->GetHealth();
            maxHealth += foe->GetMaxHealth();
        }
    return fighting ? std::optional<double>(HealthPct(health, maxHealth)) : std::nullopt;
}

// What the instance shows this second.
Sample SampleOf(Map* map, InstanceScript* script)
{
    Sample sample;
    sample.living = Living(map);
    if (script)
    {
        uint32 const told = script->GetData(L::DATA_LOREWALKER_VARIANT);
        sample.told = told <= uint32(Variant::Trial) ? Variant(told) : Variant::None;
        sample.hydroVolleys = script->GetData(L::DATA_HYDRO_VOLLEYS);
        sample.washTicks = script->GetData(L::DATA_WASH_TICKS);
        sample.watersTicks = script->GetData(L::DATA_WATERS_TICKS);
        if (Creature* mari = ByGuid(map, script, L::DATA_WISE_MARI))
        {
            sample.mariBubble = mari->HasAura(Id::WaterBubble);
            sample.mariWash = mari->HasAura(Id::WashAway);
            sample.mariReach = mari->GetCombatReach();
        }
        if (Creature* liu = ByGuid(map, script, L::DATA_LIU); liu && liu->GetMaxHealth())
        {
            sample.liuPct = 100.0 * liu->GetHealth() / liu->GetMaxHealth();
            sample.liuEssence = liu->HasAura(Id::JadeEssence);
        }
        if (Creature* yulon = ByGuid(map, script, L::DATA_YU_LON_GUID))
        {
            sample.yulonSeen = true;
            sample.yulonBeaten = yulon->HasUnitFlag(UNIT_FLAG_NON_ATTACKABLE);
        }
    }
    Tracked& t = tracked[map->GetInstanceId()];
    if (script)  // the end line's readings: each boss's health and distance from home while he fights
    {
        for (auto const& [boss, type] : { std::pair{ Boss::Mari, uint32(L::DATA_WISE_MARI) },
                                          std::pair{ Boss::Liu, uint32(L::DATA_LIU) },
                                          std::pair{ Boss::Sha, uint32(L::DATA_SHA_OF_DOUBT) } })
            if (Creature* creature = ByGuid(map, script, type); Fights(creature))
            {
                sample.healthPct[std::size_t(boss)] = HealthPct(creature->GetHealth(), creature->GetMaxHealth());
                sample.homeYards[std::size_t(boss)] = creature->GetExactDist(creature->GetHomePosition());
            }
        std::vector<Creature*> foes;  // Zao, or the trial's Strife and Peril
        if (sample.told == Variant::Trial)
            for (ObjectGuid guid : t.foes)
                foes.push_back(map->GetCreature(guid));
        else
            foes.push_back(ByGuid(map, script, L::DATA_ZAO_GUID));
        sample.healthPct[std::size_t(Boss::Lorewalker)] = FoesPct(foes);
    }
    for (auto it = t.suns.begin(); it != t.suns.end();)
    {
        Creature* sun = map->GetCreature(*it);
        if (!sun)
        {
            it = t.suns.erase(it);
            continue;
        }
        if (sun->IsAlive() && !sun->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE))
            sample.sunsSelectable.insert(sun->GetGUID().GetRawValue());
        ++it;
    }
    for (auto it = t.figments.begin(); it != t.figments.end();)
    {
        Creature* figment = map->GetCreature(*it);
        if (!figment)
        {
            it = t.figments.erase(it);
            continue;
        }
        if (figment->IsAlive() && figment->HasAura(Id::GatheringDoubt))
            sample.figmentDoubt = true;
        ++it;
    }
    for (std::size_t i = 0; i < DoorCount; ++i)  // a door not loaded is no reading
        if (GameObject* door = t.doors[i] ? map->GetGameObject(t.doors[i]) : nullptr)
            sample.doors[i] = door->GetGoState() == GO_STATE_ACTIVE;
    return sample;
}

void OpenRun(Map* map)
{
    uint32 const instance = map->GetInstanceId();
    if (runs.count(instance))
        return;
    runs.emplace(instance, Run(instance, Now())).first->second.Baseline(States(ScriptOf(map)));
    sinceTick[instance] = 0;
    Write({ FormatOpen(instance, setup.ForcedOf(instance).value_or(Variant::None)) });
}

// The run, if it was still open. The last player leaving reads the instance a last time (a kill in the second before is
// a kill); a map unloading has no instance script to read any more.
bool Close(uint32 instance, Map* leftBy = nullptr)
{
    auto const it = runs.find(instance);
    if (it == runs.end())
        return false;
    InstanceScript* script = leftBy ? ScriptOf(leftBy) : nullptr;
    std::vector<std::string> const lines =
        leftBy ? it->second.Close(States(script), SampleOf(leftBy, script), Now()) : it->second.Close(Now());
    runs.erase(it);
    sinceTick.erase(instance);
    Write(lines);
    return true;
}

void Tick(Map* map, uint32 diff)
{
    Run* run = RunOf(map);
    if (!run)
        return;
    uint32& since = sinceTick[map->GetInstanceId()];
    since += diff;
    if (since < TickMs)
        return;
    since = 0;
    InstanceScript* script = ScriptOf(map);
    Write(run->Tick(States(script), SampleOf(map, script), Now()));
}

// A watched spell's hit on a player, as it landed (before armor and absorb, Q4): its caster, the victim's role, the
// floor under the victim and the volley it belongs to. The floor is the collision height at the victim's x, y searched
// down from its z + 2, never the victim's own z, classed by the script's bands about the room's centre (Q3 as amended).
static_assert(NoHeight == INVALID_HEIGHT, "the Lib's floor not found is the core's (r1 M3)");
void Struck(Unit* target, Unit* attacker, uint32 spell, uint32 landed)
{
    Map* map = target->FindMap();
    TjsHit hit;
    hit.caster = attacker ? WhoOf(attacker) : Who{ 0, 0 };
    hit.landed = landed;
    hit.maxHealth = target->GetMaxHealth();
    if (Player* player = target->ToPlayer())
        hit.role = RoleOf(player);
    float const floorZ = map->GetHeight(target->GetPhaseMask(), target->GetPositionX(), target->GetPositionY(),
                                        target->GetPositionZ() + 2.0f);
    hit.band = BandOf(floorZ, target->GetDistance(RoomCenter), RoomCenter.HasInArc(float(M_PI), target));
    InstanceScript* script = ScriptOf(map);
    if (script)
        hit.volley = script->GetData(L::DATA_HYDRO_VOLLEYS);
    std::lock_guard<std::recursive_mutex> guard(observer);
    if (Run* run = RunOf(map))
        run->SpellHit(WhoOf(target), spell, hit, Now());
}

bool Watched(uint32 spell) { return HitBoss(spell).has_value() || spell == Id::Nothingness; }

// How an aura came off: a creature's evade first (the core sets it before RemoveEvadeAuras), so a reset's remove is
// never a script's; then the remove mode.
AuraEnd EndOf(Unit const* unit, AuraRemoveMode mode)
{
    if (Creature const* creature = unit->ToCreature(); creature && creature->IsInEvadeMode())
        return AuraEnd::Evade;
    switch (mode)
    {
        case AURA_REMOVE_BY_DEFAULT:
            return AuraEnd::Scripted;
        case AURA_REMOVE_BY_ENEMY_SPELL:
            return AuraEnd::Dispelled;
        case AURA_REMOVE_BY_EXPIRE:
            return AuraEnd::Expired;
        case AURA_REMOVE_BY_DEATH:
            return AuraEnd::Death;
        default:
            return AuraEnd::Other;
    }
}

class TjsMaps : public AllMapScript
{
public:
    TjsMaps() : AllMapScript("DojoTjsMaps", {ALLMAPHOOK_ON_CREATE_MAP, ALLMAPHOOK_ON_DESTROY_MAP,
        ALLMAPHOOK_ON_MAP_UPDATE, ALLMAPHOOK_ON_PLAYER_ENTER_ALL, ALLMAPHOOK_ON_PLAYER_LEAVE_ALL}) { }
    // The run setup's force: the instance made takes the pending one, once, before the Scroll can die (Q2). A map
    // made again for the same instance takes the same force again. An instance made while the stimulus runs takes
    // none and leaves the force for the sets instance after it (r1 M4); both run on the world thread.
    void OnCreateMap(Map* map) override
    {
        if (!Tjs(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Variant const forced = setup.Consume(map->GetInstanceId(), DojoTjsStimulusActive());
        if (forced == Variant::None)
            return;
        if (InstanceScript* script = ScriptOf(map))
            script->SetData(L::DATA_LOREWALKER_FORCED_VARIANT, uint32(forced));
        else
            LOG_WARN("module.dojo", "Temple of the Jade Serpent instance {} has no instance script for its force",
                     map->GetInstanceId());
    }
    // An instance nobody enters (made, then the player sent home) opens no span. Each member starts the instance at 0
    // XP, once: a corpse run's return keeps what the member has gained (Q1).
    void OnPlayerEnterAll(Map* map, Player* player) override
    {
        if (!Tjs(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        uint64 const guid = player->GetGUID().GetRawValue();
        if (setup.ZeroXp(map->GetInstanceId(), guid))
            player->SetUInt32Value(PLAYER_XP, 0);
        OpenRun(map);
        if (Run* run = RunOf(map))
            run->Entered(guid, player->GetLevel(), sObjectMgr->GetXPForLevel(player->GetLevel()), player->IsAlive());
    }
    void OnPlayerLeaveAll(Map* map, Player* player) override
    {
        if (!Tjs(map))
            return;
        // The list still holds every player whose far teleport is not yet acknowledged; out of the world, they have
        // left (dungeon-clear sends its five home in one loop).
        std::vector<Present> present;
        map->DoForAllPlayers([&](Player* listed) {
            present.push_back(Present{ listed->GetGUID().GetRawValue(), listed->IsInWorld() });
        });
        if (OthersRemain(present, player->GetGUID().GetRawValue()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Close(map->GetInstanceId(), map);
    }
    void OnDestroyMap(Map* map) override
    {
        if (!Tjs(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        uint32 const instance = map->GetInstanceId();
        tracked.erase(instance);
        if (Close(instance))
            LOG_WARN("module.dojo", "Temple of the Jade Serpent instance {} unloaded with its run still open; "
                     "closed it then", instance);
    }
    void OnMapUpdate(Map* map, uint32 diff) override
    {
        if (!Tjs(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Tick(map, diff);
    }
};

class TjsUnits : public UnitScript
{
public:
    TjsUnits() : UnitScript("DojoTjsUnits", true, {UNITHOOK_ON_DAMAGE, UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN,
        UNITHOOK_MODIFY_PERIODIC_DAMAGE_AURAS_TICK, UNITHOOK_MODIFY_MELEE_DAMAGE, UNITHOOK_MODIFY_HEAL_RECEIVED,
        UNITHOOK_ON_AURA_APPLY, UNITHOOK_ON_AURA_REMOVE, UNITHOOK_ON_UNIT_DEATH,
        UNITHOOK_ON_UNIT_ENTER_EVADE_MODE}) { }
    // The damage dealt, after armor and absorb: a tank's loss, the hit line a watched hit kept for it (the same victim,
    // attacker and millisecond), and a player's damage to Mari (bubble_dmg) or a Haunting Sha (shas_melee_hit; a pet's
    // counts for its owner, never as a melee dealer's).
    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override
    {
        if (!victim || !Tjs(victim->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(victim->FindMap());
        if (!run)
            return;
        uint64 const now = Now();
        if (Player* player = victim->ToPlayer())
        {
            // At 0 too: an absorbed watched hit's kept hit is dropped, never paid by the next damage (r1 M1).
            if (damage && PlayerbotAI::IsTank(player))
                run->TankDamage(damage, victim->GetHealth(), victim->GetMaxHealth());
            if (std::optional<std::string> const line =
                    run->Lost(WhoOf(victim), attacker ? attacker->GetGUID().GetRawValue() : 0, damage, now))
                Write({ *line });
            return;
        }
        if (!damage || !attacker || (victim->GetEntry() != Id::Mari && victim->GetEntry() != Id::HauntingSha))
            return;
        Player* dealer = attacker->GetCharmerOrOwnerPlayerOrPlayerItself();
        bool const melee = dealer && dealer == attacker && PlayerbotAI::IsDps(dealer) && PlayerbotAI::IsMelee(dealer);
        run->Damage(dealer ? WhoOf(dealer) : WhoOf(attacker), melee, WhoOf(victim), damage, now);
    }
    // A direct hit of a watched spell (or Touch of Nothingness) on a player. Spell::DoAllEffectOnTarget reaches it only
    // for a hit that landed and was not immune (m_damage is 0 otherwise), before armor and absorb (Q4's strict count).
    void ModifySpellDamageTaken(Unit* target, Unit* attacker, int32& damage, SpellInfo const* spellInfo) override
    {
        if (!target || !target->IsPlayer() || !spellInfo || !Watched(spellInfo->Id) || !Tjs(target->FindMap()))
            return;
        Struck(target, attacker, spellInfo->Id, damage > 0 ? uint32(damage) : 0);
    }
    // A periodic tick of a watched spell on a player, before absorb.
    void ModifyPeriodicDamageAurasTick(Unit* target, Unit* attacker, uint32& damage,
        SpellInfo const* spellInfo) override
    {
        if (!target || !target->IsPlayer() || !spellInfo || !Watched(spellInfo->Id) || !Tjs(target->FindMap()))
            return;
        Struck(target, attacker, spellInfo->Id, damage);
    }
    // The Sha's melee swing at a player, spell 0. The hook comes before the swing's outcome: a dodged swing keeps a hit
    // that no damage follows, so it writes no line, and no count reads the Sha's melee.
    void ModifyMeleeDamage(Unit* target, Unit* attacker, uint32& damage) override
    {
        if (!target || !target->IsPlayer() || !attacker || attacker->IsPlayer() || attacker->GetEntry() != Id::Sha ||
            !Tjs(target->FindMap()))
            return;
        Struck(target, attacker, Id::ShaMelee, damage);
    }
    // Release Doubt's heals on the Sha. Unit::HealBySpell passes the healer first, so either unit may be him.
    void ModifyHealReceived(Unit* target, Unit* healer, uint32& heal, SpellInfo const* spellInfo) override
    {
        if (!heal || !target || !spellInfo || spellInfo->Id != Id::ReleaseDoubt || !Tjs(target->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(target->FindMap()))
            run->Heal(WhoOf(target).entry, healer ? WhoOf(healer).entry : 0, spellInfo->Id);
    }
    void OnAuraApply(Unit* unit, Aura* aura) override
    {
        if (!unit || !aura || !Tjs(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            run->AuraApplied(WhoOf(unit), aura->GetId(), aura->GetStackAmount(), Now());
    }
    void OnAuraRemove(Unit* unit, AuraApplication* application, AuraRemoveMode mode) override
    {
        if (!unit || !application || !application->GetBase() || !Tjs(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            run->AuraRemoved(WhoOf(unit), application->GetBase()->GetId(), EndOf(unit, mode), Now());
    }
    // The death hook comes last in Unit::Kill: the loot is filled, the kill's reward (its rates and XP) given, and the
    // dead unit's auras gone. A paying kill has a loot recipient and no NO_XP flag (P:2061); the members dead at it are
    // the dead_kills, and a player's death with none left living is the party's wipe.
    void OnUnitDeath(Unit* unit, Unit* /*killer*/) override
    {
        if (!unit || !Tjs(unit->FindMap()))
            return;
        Death death;
        if (Creature* creature = unit->ToCreature())
        {
            death.lootItems = !creature->loot.items.empty() || !creature->loot.quest_items.empty();
            death.paying = creature->hasLootRecipient() &&
                !(creature->GetCreatureTemplate()->flags_extra & CREATURE_FLAG_EXTRA_NO_XP);
        }
        unit->FindMap()->DoForAllPlayers([&](Player* player) {
            if (player->IsGameMaster())
                return;
            if (player->IsAlive())
                ++death.living;
        });
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            run->Died(WhoOf(unit), death, Now());
    }
    // A creature leaving its fight, still where it stood (the core calls this before it walks home).
    void OnUnitEnterEvadeMode(Unit* unit, uint8 evadeReason) override
    {
        static_assert(CreatureAI::EVADE_REASON_NO_HOSTILES == 0 && CreatureAI::EVADE_REASON_BOUNDARY == 1 &&
            CreatureAI::EVADE_REASON_SEQUENCE_BREAK == 2 && CreatureAI::EVADE_REASON_NO_PATH == 3 &&
            CreatureAI::EVADE_REASON_OTHER == 4, "FormatEnd names the core's reasons in its order");
        if (!unit || !unit->IsCreature() || !Tjs(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            run->Evaded(WhoOf(unit), evadeReason, unit->GetExactDist(unit->ToCreature()->GetHomePosition()));
    }
};

class TjsSpells : public AllSpellScript
{
public:
    TjsSpells() : AllSpellScript("DojoTjsSpells", {ALLSPELLHOOK_ON_PREPARE, ALLSPELLHOOK_ON_CAST}) { }
    // A creature's cast as it begins (Bubble Burst's start, Q6; Bounds of Reality's, before its figments are made).
    void OnSpellPrepare(Spell* /*spell*/, Unit* caster, SpellInfo const* spellInfo) override
    {
        if (!caster || !spellInfo || caster->IsPlayer() || !Tjs(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(caster->FindMap()))
            run->Prepared(caster->GetEntry(), spellInfo->Id, Now(),
                spellInfo->Id == Id::Bounds ? Living(caster->FindMap()) : 0);
    }
    // A creature's cast as it ends, and every Touch of Nothingness pulse, whatever its caster (Q10).
    void OnSpellCast(Spell* /*spell*/, Unit* caster, SpellInfo const* spellInfo, bool /*skipCheck*/) override
    {
        if (!caster || !spellInfo || (caster->IsPlayer() && spellInfo->Id != Id::Nothingness) ||
            !Tjs(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(caster->FindMap()))
            run->Cast(caster->IsPlayer() ? 0 : caster->GetEntry(), spellInfo->Id, Now());
    }
};

// The summons the run times and the samples read: the suns, the Haunting Shas (a respawn keeps its guid, so only the
// first add counts, A20), Jade Fire, the figments and Liu.
class TjsCreatures : public AllCreatureScript
{
public:
    TjsCreatures() : AllCreatureScript("DojoTjsCreatures") { }
    void OnCreatureAddWorld(Creature* creature) override
    {
        if (!creature)
            return;
        uint32 const entry = creature->GetEntry();
        if (entry != Id::Sun && entry != Id::HauntingSha && entry != Id::JadeFire && entry != Id::Figment &&
            entry != Id::Liu && entry != Id::Strife && entry != Id::Peril)
            return;
        Map* map = creature->GetMap();
        if (!Tjs(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Tracked& t = tracked[map->GetInstanceId()];
        if (entry == Id::Sun)
            t.suns.insert(creature->GetGUID());
        else if (entry == Id::Figment)
            t.figments.insert(creature->GetGUID());
        else if (entry == Id::Strife || entry == Id::Peril)
            t.foes.insert(creature->GetGUID());
        if (Run* run = RunOf(map))
            run->Created(WhoOf(creature), Now());
    }
};

// The doors: kept by guid as they load (no LoadGrid, Q9), and each opening timed as the core sets its state, with the
// bosses' states as the hook sees them (InstanceScript::SetBossState sets the state before it updates the doors).
class TjsDoors : public AllGameObjectScript
{
public:
    TjsDoors() : AllGameObjectScript("DojoTjsDoors") { }
    void OnGameObjectAddWorld(GameObject* go) override
    {
        std::optional<Door> const door = go ? DoorOf(go->GetEntry()) : std::nullopt;
        if (!door || !Tjs(go->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        tracked[go->FindMap()->GetInstanceId()].doors[std::size_t(*door)] = go->GetGUID();
    }
    void OnGameObjectRemoveWorld(GameObject* go) override
    {
        std::optional<Door> const door = go ? DoorOf(go->GetEntry()) : std::nullopt;
        if (!door || !Tjs(go->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        auto const it = tracked.find(go->FindMap()->GetInstanceId());
        if (it != tracked.end() && it->second.doors[std::size_t(*door)] == go->GetGUID())
            it->second.doors[std::size_t(*door)] = ObjectGuid::Empty;
    }
    void OnGameObjectStateChanged(GameObject* go, uint32 state) override
    {
        if (!go || !DoorOf(go->GetEntry()) || !Tjs(go->FindMap()))
            return;
        Map* map = go->FindMap();
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(map))
            run->DoorChanged(go->GetEntry(), state == GO_STATE_ACTIVE, States(ScriptOf(map)), Now());
    }
};

// A boss's credit: updated only when the instance's completed bit for it is new (Map::UpdateEncounterState, Q7).
class TjsCredit : public GlobalScript
{
public:
    TjsCredit() : GlobalScript("DojoTjsCredit", {GLOBALHOOK_ON_AFTER_UPDATE_ENCOUNTER_STATE}) { }
    void OnAfterUpdateEncounterState(Map* map, EncounterCreditType /*type*/, uint32 creditEntry, Unit* /*source*/,
        Difficulty /*difficulty_fixed*/, std::list<DungeonEncounter const*> const* /*encounters*/,
        uint32 /*dungeonCompleted*/, bool updated) override
    {
        if (!Tjs(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(map))
            run->Credited(creditEntry, updated);
    }
};

// G10: each kill's rate and XP. The rate is the core's own (KillRewarder.cpp:226-227, passed by reference just before
// the kill's OnPlayerGiveXP), so this observer is the dojo build's only user of that hook (pinned by a test). The XP
// hook comes just before Player::GiveXP, which still drops the XP of a dead player, one who gains none, a kill nobody
// tagged and a player at the cap; those are left out here too.
class TjsXp : public PlayerScript
{
public:
    TjsXp() : PlayerScript("DojoTjsXp", {PLAYERHOOK_ON_REWARD_KILL_REWARDER, PLAYERHOOK_ON_GIVE_EXP,
        PLAYERHOOK_ON_PLAYER_JUST_DIED, PLAYERHOOK_ON_PLAYER_RESURRECT}) { }
    // A member's death and resurrection, on any map: a ghost on its corpse run stays down until it is raised, and
    // each run keeps the state for its own entrants only (r1 I1).
    void OnPlayerJustDied(Player* player) override
    {
        if (!player)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        for (auto& open : runs)
            open.second.Down(player->GetGUID().GetRawValue());
    }
    void OnPlayerResurrect(Player* player, float /*restorePercent*/, bool& /*applySickness*/) override
    {
        if (!player)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        for (auto& open : runs)
            open.second.Up(player->GetGUID().GetRawValue());
    }
    void OnPlayerRewardKillRewarder(Player* player, KillRewarder* /*rewarder*/, bool /*isDungeon*/,
        float& rate) override
    {
        if (!player || !Tjs(player->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            run->KillRate(player->GetGUID().GetRawValue(), rate);
    }
    void OnPlayerGiveXP(Player* player, uint32& amount, Unit* victim, uint8 xpSource) override
    {
        if (xpSource != XPSOURCE_KILL || !amount || !player || !Tjs(player->FindMap()) || !player->IsAlive() ||
            player->HasPlayerFlag(PLAYER_FLAGS_NO_XP_GAIN) ||
            player->GetLevel() >= sWorld->getIntConfig(CONFIG_MAX_PLAYER_LEVEL))
            return;
        if (victim && victim->IsCreature() && !victim->ToCreature()->hasLootRecipient())
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            run->XpGained(player->GetGUID().GetRawValue(), amount);
    }
};

// `.dojo tjs force suns|trial|clear`, beside the stimulus's `.dojo tjs` commands: the sets runner names each one-run
// plan's Lorewalker story before it starts (Q2). A force still pending refuses the next one, so a plan that never made
// its instance stops the runner.
class TjsSetup : public CommandScript
{
public:
    TjsSetup() : CommandScript("DojoTjsSetup") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable tjs{ { "force", Force, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "tjs", tjs } };
        return { { "dojo", dojo } };
    }
    static bool Force(ChatHandler* h, Tail args)
    {
        std::string_view const word = args;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (word == "clear")
        {
            setup.Clear();
            h->SendSysMessage("dojo tjs force: cleared");
            return true;
        }
        Variant const variant = word == "suns" ? Variant::Suns : word == "trial" ? Variant::Trial : Variant::None;
        std::string_view const refused = setup.Force(variant);
        h->SendSysMessage(refused.empty() ? "dojo tjs force: " + std::string(VariantName(variant))
                                          : "dojo tjs force: refused " + std::string(refused));
        return true;
    }
};
}  // namespace

void AddSC_dojo_tjs()
{
    new TjsMaps();
    new TjsUnits();
    new TjsSpells();
    new TjsCreatures();
    new TjsDoors();
    new TjsCredit();
    new TjsXp();
    new TjsSetup();
}
#else
void AddSC_dojo_tjs() { }
#endif
#else
void AddSC_dojo_tjs() { }
#endif
