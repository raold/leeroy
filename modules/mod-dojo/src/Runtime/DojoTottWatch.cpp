// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoTottWatch.h"

#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// What a person reads of the Throne of the Tides beside the judge's lines: what Ozumat's fight does to the party
// (DojoTottOzumat.h), and which of the hall's mobs are left as Ghur'sha's begins (DojoTottHall.h). It has hooks and a
// second's tick of its own, so that nothing here can change a line the judge reads; those are DojoTottObserver.cpp's.
// It reads the world and changes nothing in it.
#include "DojoTott.h"
#include "DojoTottHall.h"
#include "DojoTottOzumat.h"
#include "AllMapScript.h"
#include "AllSpellScript.h"
#include "Creature.h"
#include "GameTime.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "Player.h"
#include "Spell.h"
#include "SpellAuras.h"
#include "SpellHistory.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "UnitScript.h"

#include <list>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <vector>

namespace
{
using namespace Dojo::Tott;
using Dojo::Dungeon::OthersRemain;
using Dojo::Dungeon::Present;

constexpr uint32 TickMs = 1000;
constexpr float SearchYards = 200.0f;  // from Neptulon: the windows the Beasts come through are 100 yd off at most

struct Watches
{
    explicit Watches(uint32 instance) : ozumat(instance), hall(instance) { }
    OzumatWatch ozumat;
    HallWatch hall;
    bool party = false;  // a player is in there
    uint32 sinceTick = 0;
};

// Map threads and the world thread both reach the watches.
std::recursive_mutex watching;
std::map<uint32, Watches> watches;  // by instance, from its first player entering until its map goes

uint64 Now() { return uint64(GameTime::GetGameTimeMS().count()); }

bool Tott(Map const* map) { return map && map->GetId() == Id::Map && map->GetInstanceId() != 0; }

Watches* WatchesOf(Map const* map)
{
    if (!Tott(map))
        return nullptr;
    auto const it = watches.find(map->GetInstanceId());
    return it == watches.end() ? nullptr : &it->second;
}

OzumatWatch* OzumatWatchOf(Map const* map)
{
    Watches* found = WatchesOf(map);
    return found ? &found->ozumat : nullptr;
}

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

bool Fighting(InstanceScript* script, Boss boss)
{
    return script && script->GetBossState(static_cast<uint32>(boss)) == IN_PROGRESS;
}

After AfterOf(Unit* victim)
{
    if (!victim)
        return {};
    if (victim->IsPlayer())
        return { AfterKind::Player, victim->GetGUID().GetRawValue() };
    return { victim->GetCharmerOrOwnerPlayerOrPlayerItself() ? AfterKind::Pet : AfterKind::Npc, 0 };
}

bool OnGlobalCooldown(Player* player)
{
    SpellInfo const* any = sSpellMgr->GetSpellInfo(Id::Fireball);
    return any && player->GetSpellHistory()->HasGlobalCooldown(any);
}

// Between two swings at somebody in reach they wait for the next one: the core's own conditions for it, but the facing.
bool Swinging(Player* player)
{
    Unit* victim = player->GetVictim();
    return victim && player->HasUnitState(UNIT_STATE_MELEE_ATTACKING) && player->IsWithinMeleeRange(victim);
}

// A Blight's aura is as old as its last hit. Where two overlap, the newest hit's takes the other's place.
bool StandsInBlight(Player* player)
{
    auto const range = player->GetAppliedAuras().equal_range(Id::BlightPuddle);
    for (auto it = range.first; it != range.second; ++it)
        if (Aura const* aura = it->second->GetBase())
            if (FreshFromBlight(aura->GetMaxDuration(), aura->GetDuration()))
                return true;
    return false;
}

// Ozumat's fight this second. The Sappers and the Beasts are Neptulon's summons, so no spawn id finds them.
OzumatNow OzumatNowOf(Map* map, InstanceScript* script)
{
    OzumatNow now;
    if (Creature* ozumat = script->GetCreature(Id::OzumatData))
    {
        now.there = true;
        now.attackable = ozumat->IsAlive() && !ozumat->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
    }
    if (Creature* neptulon = script->GetCreature(Id::NeptulonData))
    {
        std::list<Creature*> sappers, beasts;
        neptulon->GetCreatureListWithEntryInGrid(sappers, Id::Sapper, SearchYards);
        for (Creature* sapper : sappers)
            if (sapper->IsAlive())
                now.sappers[sapper->GetGUID().GetRawValue()] = sapper->GetHealthPct();
        neptulon->GetCreatureListWithEntryInGrid(beasts, Id::BlightBeast, SearchYards);
        for (Creature* beast : beasts)
            if (beast->IsAlive())
                now.beasts[beast->GetGUID().GetRawValue()] = AfterOf(beast->GetVictim());
    }
    map->DoForAllPlayers([&](Player* player) {
        if (!player->IsAlive())
            return;
        uint64_t const guid = player->GetGUID().GetRawValue();
        // An auto shot stays on while its hunter runs and shoots nothing: OnSpellCast tells the shots.
        now.members[guid] = MemberNow{ player->isMoving(), player->IsNonMeleeSpellCast(false, false, true),
                                      OnGlobalCooldown(player) || Swinging(player) };
        if (StandsInBlight(player))
            now.inBlight.insert(guid);
    });
    return now;
}

// The living ones of the hall's ten. A body says nothing: it goes, and a mob that despawns alive leaves one for a
// moment too.
std::set<uint32_t> HallLiving(Map* map)
{
    std::set<uint32_t> living;
    auto const& store = map->GetCreatureBySpawnIdStore();
    for (uint32 const spawn : Id::HallSpawns)
    {
        auto const range = store.equal_range(spawn);
        for (auto it = range.first; it != range.second; ++it)
            if (it->second && it->second->IsInWorld() && it->second->IsAlive())
                living.insert(spawn);
    }
    return living;
}

// The last player has left. What died in the hall stays dead for whoever comes back.
void Left(uint32 instance)
{
    auto const it = watches.find(instance);
    if (it == watches.end())
        return;
    Write(it->second.ozumat.Close(Now()));
    it->second.hall.Left();
    it->second.party = false;
}

// A member's own swing or cast.
void Acted(Unit* unit)
{
    if (!unit || !unit->IsPlayer() || !Tott(unit->FindMap()))
        return;
    std::lock_guard<std::recursive_mutex> guard(watching);
    if (OzumatWatch* watch = OzumatWatchOf(unit->FindMap()))
        watch->Acted(unit->GetGUID().GetRawValue());
}

// What is about to hit a member, before armor and absorb: a spell, a periodic tick, or a swing (spell 0; the hook comes
// before its outcome, so a dodged one is noted and no damage follows).
void Note(Unit* target, Unit* attacker, uint32 spell)
{
    if (!target || !target->IsPlayer() || !Tott(target->FindMap()))
        return;
    std::lock_guard<std::recursive_mutex> guard(watching);
    if (OzumatWatch* watch = OzumatWatchOf(target->FindMap()))
        watch->Struck(target->GetGUID().GetRawValue(), attacker ? attacker->GetGUID().GetRawValue() : 0, spell, Now());
}

class TottWatchMaps : public AllMapScript
{
public:
    TottWatchMaps() : AllMapScript("DojoTottWatchMaps", {ALLMAPHOOK_ON_DESTROY_MAP, ALLMAPHOOK_ON_MAP_UPDATE,
        ALLMAPHOOK_ON_PLAYER_ENTER_ALL, ALLMAPHOOK_ON_PLAYER_LEAVE_ALL}) { }
    void OnPlayerEnterAll(Map* map, Player* /*player*/) override
    {
        if (!Tott(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(watching);
        watches.try_emplace(map->GetInstanceId(), map->GetInstanceId()).first->second.party = true;
    }
    void OnPlayerLeaveAll(Map* map, Player* player) override
    {
        if (!Tott(map))
            return;
        // As in the observer: the list still holds every player whose far teleport is not yet acknowledged.
        std::vector<Present> present;
        map->DoForAllPlayers([&](Player* listed) {
            present.push_back(Present{ listed->GetGUID().GetRawValue(), listed->IsInWorld() });
        });
        if (OthersRemain(present, player->GetGUID().GetRawValue()))
            return;
        std::lock_guard<std::recursive_mutex> guard(watching);
        Left(map->GetInstanceId());
    }
    void OnDestroyMap(Map* map) override
    {
        if (!Tott(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(watching);
        Left(map->GetInstanceId());
        watches.erase(map->GetInstanceId());
    }
    void OnMapUpdate(Map* map, uint32 diff) override
    {
        if (!Tott(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(watching);
        Watches* found = WatchesOf(map);
        if (!found || (found->sinceTick += diff) < TickMs)
            return;
        found->sinceTick = 0;
        InstanceScript* script = ScriptOf(map);
        bool const ozumat = found->party && Fighting(script, Boss::Ozumat);
        Write(found->ozumat.Read(ozumat, ozumat ? OzumatNowOf(map, script) : OzumatNow{}, Now()));
        bool const ghursha = found->party && Fighting(script, Boss::Ghursha);
        if (std::optional<std::string> const line =
                found->hall.Read(ghursha, HallLiving(map)))
            Write({ *line });
    }
};

class TottWatchUnits : public UnitScript
{
public:
    TottWatchUnits() : UnitScript("DojoTottWatchUnits", true, {UNITHOOK_ON_DAMAGE, UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN,
        UNITHOOK_MODIFY_PERIODIC_DAMAGE_AURAS_TICK, UNITHOOK_MODIFY_MELEE_DAMAGE, UNITHOOK_ON_UNIT_DEATH}) { }
    // Damage after armor and absorb, 0 too, just before the health goes: what a member takes, and what one, pets and
    // totems included, deals to a creature.
    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override
    {
        if (!victim || !Tott(victim->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(watching);
        OzumatWatch* watch = OzumatWatchOf(victim->FindMap());
        if (!watch)
            return;
        if (victim->IsPlayer())
            watch->Hurt(victim->GetGUID().GetRawValue(), attacker ? attacker->GetGUID().GetRawValue() : 0,
                        attacker && !attacker->IsPlayer() ? attacker->GetEntry() : 0, damage, victim->GetHealth(),
                        Now());
        else if (Player* player = attacker ? attacker->GetCharmerOrOwnerPlayerOrPlayerItself() : nullptr)
            watch->Dealt(player->GetGUID().GetRawValue(), victim->GetEntry(), damage, victim->GetHealth());
    }
    void ModifySpellDamageTaken(Unit* target, Unit* attacker, int32& /*damage*/, SpellInfo const* spellInfo) override
    {
        if (spellInfo)
            Note(target, attacker, spellInfo->Id);
    }
    void ModifyPeriodicDamageAurasTick(Unit* target, Unit* attacker, uint32& /*damage*/,
        SpellInfo const* spellInfo) override
    {
        if (spellInfo)
            Note(target, attacker, spellInfo->Id);
    }
    void ModifyMeleeDamage(Unit* target, Unit* attacker, uint32& /*damage*/) override
    {
        Note(target, attacker, 0);
        Acted(attacker);
    }
    void OnUnitDeath(Unit* unit, Unit* /*killer*/) override
    {
        if (!unit || !Tott(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(watching);
        Watches* found = WatchesOf(unit->FindMap());
        if (!found)
            return;
        if (unit->IsPlayer())
            Write(found->ozumat.MemberDied(unit->GetGUID().GetRawValue(), Now()));
        else if (Creature* creature = unit->ToCreature())
        {
            found->hall.Died(creature->GetSpawnId());
            Write(found->ozumat.Died(creature->GetGUID().GetRawValue(), creature->GetEntry(), Now()));
        }
    }
};

class TottWatchSpells : public AllSpellScript
{
public:
    TottWatchSpells() : AllSpellScript("DojoTottWatchSpells", {ALLSPELLHOOK_ON_CAST}) { }
    // A member's own cast as it goes off. A proc or an item's effect is triggered and none of theirs; so is each auto
    // shot, a hunter's swing.
    void OnSpellCast(Spell* spell, Unit* caster, SpellInfo const* spellInfo, bool /*skipCheck*/) override
    {
        if (spell && spellInfo && (!spell->IsTriggered() || spellInfo->IsAutoRepeatRangedSpell()))
            Acted(caster);
    }
};
}  // namespace

void AddSC_dojo_tott_watch()
{
    new TottWatchMaps();
    new TottWatchUnits();
    new TottWatchSpells();
}
#else
void AddSC_dojo_tott_watch() { }
#endif
#else
void AddSC_dojo_tott_watch() { }
#endif
