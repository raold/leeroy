// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoTottObserver.h"

#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Throne of the Tides gate's observer: every map 643 instance gets the lines the judge
// (dojo/leeroy_dojo/realm/tott.py) reads. Its first player entering opens its run with the open line; its last player
// leaving closes it with the mech line, and a party back in it afterwards opens another run under the same instance id.
// Each second it samples what the instance shows (DojoTott.h's Sample); the hooks below feed the casts as they begin
// and as they go off, kicks, hits, heals, auras, deaths, raises, Ghur'sha's updates and kill XP. Beside the run, a
// TrashWatch writes which of the dungeon's own mobs fight the party, for a person to read. It reads the world and
// changes nothing in it. Blackrock Caverns' observer is DojoBrcObserver.cpp: each keeps to its own map.
#include "DojoTott.h"
#include "Ai/Dungeon/DungeonClear/Util/DcRun.h"
#include "AiObjectContext.h"
#include "AllMapScript.h"
#include "AllSpellScript.h"
#include "Creature.h"
#include "GameObject.h"
#include "GameTime.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "PlayerScript.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "Spell.h"
#include "SpellAuraEffects.h"
#include "SpellAuras.h"
#include "SpellHistory.h"
#include "SpellInfo.h"
#include "UnitScript.h"
#include "World.h"

#include <map>
#include <mutex>
#include <set>
#include <string>
#include <vector>

namespace
{
using namespace Dojo::Tott;
using Dojo::Dungeon::OthersRemain;
using Dojo::Dungeon::Present;

constexpr uint32 TickMs = 1000;

// Map threads and the world thread both reach the runs.
std::recursive_mutex observer;
std::map<uint32, Run> runs;          // the open runs, by instance
std::map<uint32, uint32> sinceTick;  // each open instance's time since its last tick
std::map<uint32, TrashWatch> trash;  // each open run's

uint64 Now() { return uint64(GameTime::GetGameTimeMS().count()); }

bool Tott(Map const* map) { return map && map->GetId() == Id::Map && map->GetInstanceId() != 0; }

Run* RunOf(Map const* map)
{
    if (!Tott(map))
        return nullptr;
    auto const it = runs.find(map->GetInstanceId());
    return it == runs.end() ? nullptr : &it->second;
}

TrashWatch* TrashWatchOf(Map const* map)
{
    if (!Tott(map))
        return nullptr;
    auto const it = trash.find(map->GetInstanceId());
    return it == trash.end() ? nullptr : &it->second;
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

// The four encounter states, as the instance has them now.
std::array<uint8_t, BossCount> States(InstanceScript* script)
{
    std::array<uint8_t, BossCount> states{};
    for (uint32 i = 0; i < BossCount; ++i)
        states[i] = uint8(script ? script->GetBossState(i) : TO_BE_DECIDED);  // with no script, no pull ever starts
    return states;
}

bool Open(GameObject const* door) { return door && door->GetGoState() == GO_STATE_ACTIVE; }

// What the instance shows this second.
Sample SampleOf(Map* map, InstanceScript* script)
{
    Sample sample;
    if (script)
    {
        sample.progress = script->GetData(Id::ProgressData);
        sample.door1Open = Open(script->GetGameObject(Id::DoorOneData));
        sample.door4Open = Open(script->GetGameObject(Id::DoorFourData));
        for (uint32 i = 0; i < BossCount; ++i)
            if (Creature* boss = script->GetCreature(i); boss && boss->IsAlive())
                sample.bossPct[i] = boss->GetHealthPct();
        if (Creature* erunak = script->GetCreature(Id::ErunakData))
            sample.erunakFriendly = erunak->GetFaction() == FACTION_FRIENDLY;
        if (Creature* neptulon = script->GetCreature(Id::NeptulonData))
        {
            sample.neptulonAlive = neptulon->IsAlive();
            sample.neptulonHealth = neptulon->GetHealth();
            sample.neptulonMaxHealth = neptulon->GetMaxHealth();
        }
        if (Creature* ozumat = script->GetCreature(Id::OzumatData))
        {
            sample.ozumatAttackable = ozumat->IsAlive() && !ozumat->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
            sample.ozumatBeaten = ozumat->IsAlive() && ozumat->GetHealth() <= 1;
            sample.ozumatReach = ozumat->GetCombatReach();
        }
    }
    bool anyAlive = false;
    map->DoForAllPlayers([&](Player* player) {
        uint64 const guid = player->GetGUID().GetRawValue();
        sample.alive = sample.alive.value_or(0) + (player->IsAlive() ? 1 : 0);
        if (player->IsCharmed())
            sample.charmed.insert(guid);
        if (player->IsAlive())
        {
            anyAlive = true;
            if (!player->HasAura(Id::TidalSurge))
                sample.unsurged.insert(guid);
            if (player->HasSpiritOfRedemptionAura())
                sample.spirits.insert(guid);
            if (PlayerbotAI::IsDps(player))
                sample.dealers.insert(guid);
            if (!player->IsCharmed() && !PlayerbotAI::IsHeal(player))
                sample.nonHealers[guid] = player->GetVictim() ? player->GetVictim()->GetGUID().GetRawValue() : 0;
        }
        if (PlayerbotAI* ai = GET_PLAYERBOT_AI(player); ai && DcRun::Of(ai).enabled)
        {
            if (!ai->GetAiObjectContext()->GetValue<std::string&>(DcKey::StallReason)->Get().empty())
                sample.stalled = true;
            sample.stallRead = true;
        }
    });
    sample.surgeAll = anyAlive && sample.unsurged.empty();
    // The corruptions are spawns the instance script despawns and respawns under the same spawn id.
    for (auto const& [spawnId, creature] : map->GetCreatureBySpawnIdStore())
        if (creature && creature->GetEntry() == Id::Corruption && creature->IsAlive())
            sample.corruptions.insert(creature->GetGUID().GetRawValue());
    return sample;
}

// The players alive in the instance as the core pays a kill, which pays the living only. The list still holds a player
// whose far teleport is not yet acknowledged; out of the world, they are paid nothing.
std::set<uint64_t> Living(Map* map)
{
    std::set<uint64_t> living;
    map->DoForAllPlayers([&](Player* player) {
        if (player->IsAlive() && player->IsInWorld())
            living.insert(player->GetGUID().GetRawValue());
    });
    return living;
}

TrashMob MobOf(Creature const* mob) { return TrashMob{ mob->GetEntry(), mob->GetSpawnId() }; }

// The unit, if it is one of the dungeon's own mobs, bosses included: spawned, not summoned.
Creature* TrashOf(Unit* unit)
{
    Creature* mob = unit ? unit->ToCreature() : nullptr;
    return mob && mob->GetSpawnId() ? mob : nullptr;
}

// The living mobs in a fight with the party or its pets. A spell on its way to a mob holds the caster alone: the core
// keeps that fight suppressed for the mob until the hit, and so a boss joins at the engage and not before it.
std::map<uint64_t, TrashMob> TrashFighting(Map* map)
{
    std::map<uint64_t, TrashMob> fighting;
    auto const meets = [&](Unit* one) {
        for (auto const& entry : one->GetCombatManager().GetPvECombatRefs())
            if (Creature* mob = TrashOf(entry.second->GetOther(one));
                mob && mob->IsAlive() && !entry.second->IsSuppressedFor(mob))
                fighting.emplace(mob->GetGUID().GetRawValue(), MobOf(mob));
    };
    map->DoForAllPlayers([&](Player* player) {
        meets(player);
        for (Unit* pet : player->m_Controlled)
            if (pet && pet->IsInWorld())
                meets(pet);
    });
    return fighting;
}

void OpenRun(Map* map)
{
    uint32 const instance = map->GetInstanceId();
    if (runs.count(instance))
        return;
    InstanceScript* script = ScriptOf(map);
    runs.emplace(instance, Run(instance)).first->second.Baseline(States(script),
        script ? script->GetData(Id::ProgressData) : 0, Now());
    trash.emplace(instance, TrashWatch(instance, Now()));
    sinceTick[instance] = 0;
    Write({ FormatOpen(instance) });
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
    trash.erase(instance);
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
    if (TrashWatch* watch = TrashWatchOf(map))
        Write(watch->Read(TrashFighting(map), Now()));
    InstanceScript* script = ScriptOf(map);
    Write(run->Tick(States(script), SampleOf(map, script), Now()));
}

class TottMaps : public AllMapScript
{
public:
    TottMaps() : AllMapScript("DojoTottMaps", {ALLMAPHOOK_ON_DESTROY_MAP, ALLMAPHOOK_ON_MAP_UPDATE,
        ALLMAPHOOK_ON_PLAYER_ENTER_ALL, ALLMAPHOOK_ON_PLAYER_LEAVE_ALL}) { }
    // An instance nobody enters (made, then the player sent home) opens no span.
    void OnPlayerEnterAll(Map* map, Player* player) override
    {
        if (!Tott(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        OpenRun(map);
        if (Run* run = RunOf(map))
            run->Entered(player->GetGUID().GetRawValue(), player->GetLevel(),
                         sObjectMgr->GetXPForLevel(player->GetLevel()), sWorld->getIntConfig(CONFIG_MAX_PLAYER_LEVEL));
    }
    void OnPlayerLeaveAll(Map* map, Player* player) override
    {
        if (!Tott(map))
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
        if (!Tott(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        uint32 const instance = map->GetInstanceId();
        if (Close(instance))
            LOG_WARN("module.dojo", "Throne of the Tides instance {} unloaded with its run still open; closed it then",
                     instance);
    }
    void OnMapUpdate(Map* map, uint32 diff) override
    {
        if (!Tott(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Tick(map, diff);
    }
};

class TottUnits : public UnitScript
{
public:
    TottUnits() : UnitScript("DojoTottUnits", true, {UNITHOOK_ON_DAMAGE, UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN,
        UNITHOOK_MODIFY_HEAL_RECEIVED, UNITHOOK_ON_AURA_APPLY, UNITHOOK_ON_AURA_REMOVE, UNITHOOK_ON_UNIT_DEATH,
        UNITHOOK_ON_UNIT_UPDATE, UNITHOOK_ON_UNIT_ENTER_COMBAT}) { }
    // A tank's loss, every hit on Ozumat, and a player's damage to him (a pet's counts for its owner). The hook comes
    // before the health goes and after his script's DamageTaken, which caps the beaten blow to leave him 1 health and
    // every hit after it to 0: those return here, so p3_dealers_hit stops at it.
    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override
    {
        if (!damage || !victim || !Tott(victim->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(victim->FindMap());
        if (!run)
            return;
        if (victim->IsPlayer() && PlayerbotAI::IsTank(victim->ToPlayer()))
            run->TankDamage(damage, victim->GetHealth(), victim->GetMaxHealth());
        else if (!victim->IsPlayer() && victim->GetEntry() == Id::Ozumat)
        {
            run->Struck(victim->GetHealth(), damage, Now());
            if (Player* player = attacker ? attacker->GetCharmerOrOwnerPlayerOrPlayerItself() : nullptr)
                run->Damage(player->GetGUID().GetRawValue(), Id::Ozumat);
        }
    }
    // Geyser Eruption's and Dark Fissure's hits on players.
    void ModifySpellDamageTaken(Unit* target, Unit* attacker, int32& damage, SpellInfo const* spellInfo) override
    {
        if (damage <= 0 || !target || !target->IsPlayer() || !spellInfo ||
            (spellInfo->Id != Id::GeyserEruption && spellInfo->Id != Id::FissureDamage) || !Tott(target->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(target->FindMap()))
            run->SpellHit(WhoOf(target), spellInfo->Id, Now(), attacker ? attacker->GetGUID().GetRawValue() : 0);
    }
    // Absorb Magic's heals on Ghur'sha, as cast (overheal included): the spell damage the party fed his shield.
    // Unit::HealBySpell passes the healer first; this heal is his own on himself, so either unit is him.
    void ModifyHealReceived(Unit* target, Unit* /*healer*/, uint32& heal, SpellInfo const* spellInfo) override
    {
        if (!heal || !target || target->IsPlayer() || target->GetEntry() != Id::Ghursha || !spellInfo ||
            spellInfo->Id != Id::AbsorbMagicHeal || !Tott(target->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(target->FindMap()))
            run->Heal(Id::Ghursha, spellInfo->Id, heal, target->GetMaxHealth());
    }
    void OnAuraApply(Unit* unit, Aura* aura) override
    {
        if (!unit || !aura || !Tott(unit->FindMap()))
            return;
        std::vector<int32> amounts;
        for (uint8 i = 0; i < MAX_SPELL_EFFECTS; ++i)
            if (AuraEffect const* effect = aura->GetEffect(i))
                amounts.push_back(effect->GetAmount());
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            Write(run->AuraApplied(WhoOf(unit), aura->GetId(), aura->GetStackAmount(), amounts, Now()));
    }
    void OnAuraRemove(Unit* unit, AuraApplication* application, AuraRemoveMode /*mode*/) override
    {
        if (!unit || !application || !application->GetBase() || !Tott(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            Write(run->AuraRemoved(WhoOf(unit), application->GetBase()->GetId(), Now(), unit->GetHealth(),
                                   unit->GetMaxHealth()));
    }
    void OnUnitDeath(Unit* unit, Unit* /*killer*/) override
    {
        if (!unit || !Tott(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            run->Died(WhoOf(unit), Now());
        if (TrashWatch* watch = TrashWatchOf(unit->FindMap()))
            Write(watch->Died(unit->GetGUID().GetRawValue(), Now()));
    }
    // A creature engaging, once a fight, with the unit it starts on.
    void OnUnitEnterCombat(Unit* unit, Unit* victim) override
    {
        if (!unit || !victim || !Tott(unit->FindMap()) || !victim->GetCharmerOrOwnerPlayerOrPlayerItself())
            return;
        Creature* mob = TrashOf(unit);
        if (!mob)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (TrashWatch* watch = TrashWatchOf(unit->FindMap()))
            Write(watch->Joined(mob->GetGUID().GetRawValue(), MobOf(mob), Now()));
    }
    // Ghur'sha's update interval, before his AI's update (Unit::Update calls this first): his script ends an Enslave
    // in that update once 20 s of them have passed. Every other unit returns on its entry.
    void OnUnitUpdate(Unit* unit, uint32 diff) override
    {
        if (!unit || !unit->IsCreature() || unit->GetEntry() != Id::Ghursha || !Tott(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            run->Updated(Id::Ghursha, diff);
    }
};

class TottSpells : public AllSpellScript
{
public:
    TottSpells() : AllSpellScript("DojoTottSpells", {ALLSPELLHOOK_ON_PREPARE, ALLSPELLHOOK_ON_CAST,
        ALLSPELLHOOK_ON_CAST_CANCEL}) { }
    // The casts whose hits or heals a bar wants none or few of, as each begins (Spell::prepare, triggered ones too):
    // with none begun, a zero says nothing.
    void OnSpellPrepare(Spell* /*spell*/, Unit* caster, SpellInfo const* spellInfo) override
    {
        if (!caster || !spellInfo || caster->IsPlayer() ||
            (spellInfo->Id != Id::GeyserEruption && spellInfo->Id != Id::FissureDamage &&
             spellInfo->Id != Id::AbsorbMagic) || !Tott(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(caster->FindMap()))
            run->CastBegun(spellInfo->Id);
    }
    // The bosses' casts, and each landed hit (not missed or immune) of a spell with an interrupt effect. The hook comes
    // at the end of Spell::cast, after an instant spell's hits: Ghur'sha's script has already ended Unrelenting Agony
    // on such a hit by then.
    void OnSpellCast(Spell* spell, Unit* caster, SpellInfo const* spellInfo, bool /*skipCheck*/) override
    {
        if (!caster || !spellInfo)
            return;
        bool const interrupt = spell && spellInfo->HasEffect(SPELL_EFFECT_INTERRUPT_CAST);
        if ((caster->IsPlayer() && !interrupt) || !Tott(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(caster->FindMap());
        if (!run)
            return;
        if (!caster->IsPlayer())
            run->Cast(caster->GetEntry(), spellInfo->Id);
        if (interrupt)
            for (TargetInfo const& target : *spell->GetUniqueTargetInfo())
                if (target.missCondition == SPELL_MISS_NONE && target.targetGUID.IsCreature())
                    run->InterruptHit(target.targetGUID.GetEntry(), Now());
    }
    // Shock Blast cut short by a kick: an interrupt locks the cast's school out before it cancels the cast
    // (Spell::EffectInterruptCast), so the lockout tells a kick from an evade, a death or the cast's own end.
    void OnSpellCastCancel(Spell* /*spell*/, Unit* caster, SpellInfo const* spellInfo, bool /*bySelf*/) override
    {
        if (!caster || !spellInfo || caster->IsPlayer() || caster->GetEntry() != Id::Nazjar ||
            spellInfo->Id != Id::ShockBlast || !Tott(caster->FindMap()) ||
            !caster->GetSpellHistory()->IsSchoolLocked(spellInfo->GetSchoolMask()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(caster->FindMap()))
            run->Interrupted(caster->GetEntry(), spellInfo->Id);
    }
};

// A member's raise, once they are alive again: the death took Tidal Surge off, and the script gives it back a moment
// later.
class TottRaises : public PlayerScript
{
public:
    TottRaises() : PlayerScript("DojoTottRaises", {PLAYERHOOK_ON_PLAYER_RESURRECT}) { }
    void OnPlayerResurrect(Player* player, float /*restorePercent*/, bool& /*applySickness*/) override
    {
        if (!player || !Tott(player->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            run->Raised(player->GetGUID().GetRawValue(), Now());
    }
};

// S5: the kill XP each player in a run is given. The hook comes just before Player::GiveXP, which still drops the XP of
// a dead player, one who gains none, a kill nobody tagged and a player at the cap; those are left out here too.
class TottXp : public PlayerScript
{
public:
    TottXp() : PlayerScript("DojoTottXp", {PLAYERHOOK_ON_GIVE_EXP, PLAYERHOOK_ON_REWARD_KILL_REWARDER}) { }
    // The core's rate for this kill, just before its XP: G10's share of five needs it. Read, never written.
    void OnPlayerRewardKillRewarder(Player* player, KillRewarder* /*rewarder*/, bool /*isDungeon*/,
        float& rate) override
    {
        if (!player || !Tott(player->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            run->KillRate(player->GetGUID().GetRawValue(), rate);
    }
    void OnPlayerGiveXP(Player* player, uint32& amount, Unit* victim, uint8 xpSource) override
    {
        if (xpSource != XPSOURCE_KILL || !amount || !player || !victim || !Tott(player->FindMap()) ||
            !player->IsAlive() || player->HasPlayerFlag(PLAYER_FLAGS_NO_XP_GAIN) ||
            player->GetLevel() >= sWorld->getIntConfig(CONFIG_MAX_PLAYER_LEVEL))
            return;
        if (victim->IsCreature() && !victim->ToCreature()->hasLootRecipient())
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            run->XpGained(player->GetGUID().GetRawValue(), amount, victim->GetGUID().GetRawValue(),
                          Living(player->FindMap()), Now());
    }
};
}  // namespace

void AddSC_dojo_tott()
{
    new TottMaps();
    new TottUnits();
    new TottSpells();
    new TottRaises();
    new TottXp();
}
#else
void AddSC_dojo_tott() { }
#endif
#else
void AddSC_dojo_tott() { }
#endif
