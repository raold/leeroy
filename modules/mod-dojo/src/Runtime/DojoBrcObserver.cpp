// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoBrcObserver.h"

#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Blackrock Caverns gate's observer (plan D2): every map 645 instance gets the lines the judge
// (dojo/leeroy_dojo/realm/brc.py) and the runner (realm/brc_runs.py) read. Its pools open its run when the instance is
// made; its last player leaving closes it with the mech line, and a party back in it afterwards opens a second span,
// which the runner calls no data. It reads the world and changes nothing in it.
#include "DojoBrc.h"
#include "Ai/Dungeon/BRC/BRCPlanHook.h"
#include "Ai/Dungeon/DungeonClear/Util/DcRun.h"
#include "AiObjectContext.h"
#include "AllMapScript.h"
#include "AllSpellScript.h"
#include "Creature.h"
#include "GameTime.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "PoolMgr.h"
#include "Spell.h"
#include "SpellAuraEffects.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "UnitScript.h"

#include <list>
#include <map>
#include <mutex>
#include <set>
#include <string>
#include <vector>

namespace
{
using namespace Dojo::Brc;

constexpr uint32 TickMs = 1000;
constexpr float RazNearYards = 15.0f;
constexpr float SearchYards = 100.0f;

static_assert(uint8(BrcPlanHook::Kind::Beam) == PlanBeam && uint8(BrcPlanHook::Kind::Karsh) == PlanKarsh,
              "the Lib's plan kinds are playerbots' BrcPlanHook::Kind");

// Map threads, the world thread and playerbots' plan hook all reach the runs.
std::recursive_mutex observer;
std::map<uint32, Run> runs;          // the open runs, by instance
std::map<uint32, uint32> sinceTick;  // each open instance's time since its last tick

uint64 Now() { return uint64(GameTime::GetGameTimeMS().count()); }

bool Brc(Map const* map) { return map && map->GetId() == Id::Map && map->GetInstanceId() != 0; }

Run* RunOf(Map const* map)
{
    if (!Brc(map))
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

// The pools with a creature spawn on map 645; the spawn data is loaded once and never changes.
std::set<uint32> const& BrcPools()
{
    static std::set<uint32> const pools = [] {
        std::set<uint32> out;
        for (auto const& [spawnId, data] : sObjectMgr->GetAllCreatureData())
            if (data.mapid == Id::Map && data.poolId)
                out.insert(data.poolId);
        return out;
    }();
    return pools;
}

// The Skullcracker and the blow it triggers.
std::set<uint32> const& SkullSpells()
{
    static std::set<uint32> const spells = [] {
        std::set<uint32> out{ Id::Skullcracker };
        if (SpellInfo const* info = sSpellMgr->GetSpellInfo(Id::Skullcracker))
            for (SpellEffectInfo const& effect : info->Effects)
                if (effect.TriggerSpell)
                    out.insert(effect.TriggerSpell);
        return out;
    }();
    return spells;
}

std::vector<std::string> PoolLines(Map* map)
{
    std::vector<std::string> lines;
    SpawnedPoolData const& spawns = map->GetPoolData();
    for (uint32 pool : BrcPools())
    {
        PoolTemplateData const* poolTemplate = sPoolMgr->GetPoolTemplate(pool);
        PoolLine line{ map->GetInstanceId(), pool, spawns.GetSpawnedObjects(pool),
                       poolTemplate ? poolTemplate->MaxLimit : 0, {} };
        if (PoolGroup<Creature> const* group = sPoolMgr->GetPoolCreatureGroup(pool))
            for (std::vector<PoolObject> const* members : { &group->GetExplicitlyChanced(), &group->GetEqualChanced() })
                for (PoolObject const& member : *members)
                    if (spawns.IsSpawnedObject<Creature>(member.guid))
                        if (CreatureData const* data = sObjectMgr->GetCreatureData(member.guid))
                            line.entries.push_back(data->id);
        lines.push_back(FormatPool(line));
    }
    return lines;
}

void Open(Map* map)
{
    uint32 const instance = map->GetInstanceId();
    if (runs.count(instance))
        return;
    std::vector<std::string> const lines = PoolLines(map);
    runs.emplace(instance, Run(instance));
    sinceTick[instance] = 0;
    BrcPlanHook::Plans().Clear();
    Write(lines);
}

void Close(uint32 instance)
{
    auto const it = runs.find(instance);
    if (it == runs.end())
        return;
    std::vector<std::string> const lines = it->second.Close(Now());
    runs.erase(it);
    sinceTick.erase(instance);
    Write(lines);
}

// Rom'ogg's chains while he fights, and every zealot near Corla that has evolved.
void Look(Run& run, InstanceScript* script)
{
    if (Creature* romogg = script->GetCreature(uint32(Boss::Romogg)); romogg && romogg->IsInCombat())
    {
        std::list<Creature*> chains;
        romogg->GetCreatureListWithEntryInGrid(chains, Id::Chain, SearchYards);
        for (Creature* chain : chains)
            if (chain->IsAlive())
                run.ChainUp(chain->GetGUID().GetRawValue());
    }
    if (Creature* corla = script->GetCreature(uint32(Boss::Corla)))
    {
        std::list<Creature*> zealots;
        corla->GetCreatureListWithEntryInGrid(zealots, Id::EvolvedZealot, SearchYards);
        for (Creature* zealot : zealots)
            run.Evolved(zealot->GetGUID().GetRawValue());
    }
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
    InstanceMap* instanceMap = map->ToInstanceMap();
    InstanceScript* script = instanceMap ? instanceMap->GetInstanceScript() : nullptr;
    std::array<uint8_t, BossCount> states{};
    for (uint32 i = 0; i < BossCount; ++i)
        states[i] = uint8(script ? script->GetBossState(i) : TO_BE_DECIDED);  // with no script, no pull ever starts
    uint32 const razArea = script ? script->GetData(Id::RazArea) : 0;
    Creature* raz = script ? script->GetCreature(Id::RazData) : nullptr;
    bool stallBesideRaz = false;
    map->DoForAllPlayers([&](Player* player) {
        PlayerbotAI* ai = GET_PLAYERBOT_AI(player);
        if (!ai || !DcRun::Of(ai).enabled || !raz || !raz->IsAlive())
            return;
        bool const stalled = !ai->GetAiObjectContext()->GetValue<std::string&>(DcKey::StallReason)->Get().empty();
        if (stalled && player->GetExactDist(raz) <= RazNearYards)
            stallBesideRaz = true;
    });
    if (script)
        Look(*run, script);
    Write(run->Tick(states, razArea, stallBesideRaz, Now()));
}

Plan PlanOf(BrcRules::MovePlan plan)
{
    switch (plan)
    {
        case BrcRules::MovePlan::Stay:
            return Plan::Stay;
        case BrcRules::MovePlan::Go:
            return Plan::Go;
        default:
            return Plan::Stuck;
    }
}

// dungeon-clear's test runs come one at a time; with no run open, or two, a plan is nobody's.
void OnPlan(uint64_t bot, BrcPlanHook::Kind kind, BrcRules::MovePlan from, BrcRules::MovePlan to)
{
    std::lock_guard<std::recursive_mutex> guard(observer);
    if (runs.size() == 1)
        runs.begin()->second.PlanChanged(bot, uint8(kind), PlanOf(from), PlanOf(to), Now());
}

class BrcMaps : public AllMapScript
{
public:
    BrcMaps() : AllMapScript("DojoBrcMaps", {ALLMAPHOOK_ON_CREATE_MAP, ALLMAPHOOK_ON_DESTROY_MAP,
        ALLMAPHOOK_ON_MAP_UPDATE, ALLMAPHOOK_ON_PLAYER_ENTER_ALL, ALLMAPHOOK_ON_PLAYER_LEAVE_ALL}) { }
    void OnCreateMap(Map* map) override
    {
        if (!Brc(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Open(map);
    }
    void OnPlayerEnterAll(Map* map, Player* /*player*/) override
    {
        if (!Brc(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Open(map);
    }
    void OnPlayerLeaveAll(Map* map, Player* player) override
    {
        if (!Brc(map))
            return;
        bool others = false;
        map->DoForAllPlayers([&](Player* present) { others = others || present != player; });
        if (others)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Close(map->GetInstanceId());
    }
    void OnDestroyMap(Map* map) override
    {
        if (!Brc(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Close(map->GetInstanceId());
    }
    void OnMapUpdate(Map* map, uint32 diff) override
    {
        if (!Brc(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Tick(map, diff);
    }
};

class BrcUnits : public UnitScript
{
public:
    BrcUnits() : UnitScript("DojoBrcUnits", true, {UNITHOOK_ON_DAMAGE, UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN,
        UNITHOOK_ON_AURA_APPLY, UNITHOOK_ON_AURA_REMOVE, UNITHOOK_ON_UNIT_DEATH}) { }
    void OnDamage(Unit* /*attacker*/, Unit* victim, uint32& damage) override
    {
        if (!damage || !victim || !victim->IsPlayer() || !Brc(victim->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(victim->FindMap()); run && PlayerbotAI::IsTank(victim->ToPlayer()))
            run->TankDamage(damage, victim->GetMaxHealth());
    }
    void ModifySpellDamageTaken(Unit* target, Unit* /*attacker*/, int32& damage, SpellInfo const* spellInfo) override
    {
        if (damage <= 0 || !target || !target->IsPlayer() || !spellInfo || !Brc(target->FindMap()) ||
            !SkullSpells().count(spellInfo->Id))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(target->FindMap()))
            run->SkullHit();
    }
    void OnAuraApply(Unit* unit, Aura* aura) override
    {
        if (!unit || !aura || !Brc(unit->FindMap()))
            return;
        std::vector<int32> amounts;
        for (uint8 i = 0; i < MAX_SPELL_EFFECTS; ++i)
            if (AuraEffect const* effect = aura->GetEffect(i))
                amounts.push_back(effect->GetAmount());
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            Write(run->AuraApplied(WhoOf(unit), aura->GetId(), aura->GetStackAmount(), amounts, Now()));
    }
    void OnAuraRemove(Unit* unit, AuraApplication* application, AuraRemoveMode mode) override
    {
        if (!unit || !application || !application->GetBase() || !Brc(unit->FindMap()))
            return;
        Aura const* aura = application->GetBase();
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            run->AuraRemoved(WhoOf(unit), aura->GetId(), aura->GetStackAmount(), mode == AURA_REMOVE_BY_EXPIRE, Now());
    }
    void OnUnitDeath(Unit* unit, Unit* /*killer*/) override
    {
        if (!unit || !Brc(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            run->Died(WhoOf(unit), Now());
    }
};

class BrcSpells : public AllSpellScript
{
public:
    BrcSpells() : AllSpellScript("DojoBrcSpells", {ALLSPELLHOOK_ON_CAST, ALLSPELLHOOK_ON_CAST_CANCEL}) { }
    void OnSpellCast(Spell* /*spell*/, Unit* caster, SpellInfo const* spellInfo, bool /*skipCheck*/) override
    {
        if (!caster || !spellInfo || caster->IsPlayer() || !Brc(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(caster->FindMap()))
            run->Cast(caster->GetEntry(), spellInfo->Id);
    }
    // Dark Command cut short while Corla fights on and its target lives: an interrupt, a stun or a silence. Its
    // school mask is 0, so the interrupt's school lockout cannot tell an interrupt from the other ends.
    void OnSpellCastCancel(Spell* spell, Unit* caster, SpellInfo const* spellInfo, bool /*bySelf*/) override
    {
        if (!spell || !caster || !spellInfo || caster->IsPlayer() || caster->GetEntry() != Id::Corla ||
            spellInfo->Id != Id::DarkCommand || !Brc(caster->FindMap()))
            return;
        Creature* corla = caster->ToCreature();
        Unit* target = spell->m_targets.GetUnitTarget();
        if (!corla || !corla->IsAlive() || !corla->IsInCombat() || corla->IsInEvadeMode() || !target ||
            !target->IsAlive())
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(caster->FindMap()))
            run->Interrupted(caster->GetEntry(), spellInfo->Id);
    }
};
}  // namespace

void AddSC_dojo_brc()
{
    new BrcMaps();
    new BrcUnits();
    new BrcSpells();
    BrcPlanHook::Plans().SetObserver(&OnPlan);
}
#else
void AddSC_dojo_brc() { }
#endif
#else
void AddSC_dojo_brc() { }
#endif
