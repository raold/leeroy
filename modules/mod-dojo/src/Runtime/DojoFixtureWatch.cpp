// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoFixtureWatch.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The world side of Lib/DojoFixtureDeath.h: the last blow's spell from the damage hooks and the killer from the
// death's, all in the fixture's map's thread; the world thread, which drives the stimuli, takes them once it finds him
// dead. It only reads.
#include "Creature.h"
#include "Player.h"
#include "SpellInfo.h"
#include "TemporarySummon.h"
#include "UnitScript.h"

#include <mutex>

namespace
{
std::mutex deathLock;
ObjectGuid watched;
Dojo::Dungeon::FixtureDeath lastDeath;

void Struck(Unit* target, SpellInfo const* info)
{
    if (!target || !target->IsPlayer())
        return;
    std::lock_guard<std::mutex> guard(deathLock);
    if (target->GetGUID() == watched)
        lastDeath.spell = info ? info->Id : 0;
}

class FixtureWatch : public UnitScript
{
public:
    FixtureWatch() : UnitScript("DojoFixtureWatch", true, { UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN,
        UNITHOOK_MODIFY_PERIODIC_DAMAGE_AURAS_TICK, UNITHOOK_MODIFY_MELEE_DAMAGE, UNITHOOK_ON_UNIT_DEATH }) { }

    void ModifySpellDamageTaken(Unit* target, Unit* /*attacker*/, int32& /*damage*/, SpellInfo const* info) override
    {
        Struck(target, info);
    }
    void ModifyPeriodicDamageAurasTick(Unit* target, Unit* /*attacker*/, uint32& /*damage*/,
        SpellInfo const* info) override
    {
        Struck(target, info);
    }
    void ModifyMeleeDamage(Unit* target, Unit* /*attacker*/, uint32& /*damage*/) override
    {
        Struck(target, nullptr);
    }

    void OnUnitDeath(Unit* unit, Unit* killer) override
    {
        if (!unit || !unit->IsPlayer())
            return;
        Creature* const by = killer ? killer->ToCreature() : nullptr;  // none after a fall: he counts as his own killer
        TempSummon* const summon = by ? by->ToTempSummon() : nullptr;
        Unit* const summoner = summon ? summon->GetSummonerUnit() : nullptr;
        std::lock_guard<std::mutex> guard(deathLock);
        if (unit->GetGUID() != watched)
            return;
        lastDeath.by = by ? by->GetEntry() : 0;  // each death anew, so none keeps an earlier one's killer
        lastDeath.summoner = summoner && summoner->IsCreature() ? summoner->GetEntry() : 0;
    }
};
}  // namespace

void Dojo::WatchFixture(ObjectGuid guid)
{
    std::lock_guard<std::mutex> guard(deathLock);
    watched = guid;
    lastDeath = {};
}

Dojo::Dungeon::FixtureDeath Dojo::FixtureDeathAt(uint64 atMs)
{
    std::lock_guard<std::mutex> guard(deathLock);
    Dungeon::FixtureDeath death = lastDeath;
    death.atMs = atMs;
    return death;
}

void AddSC_dojo_fixture_watch()
{
    new FixtureWatch();
}
#else
void AddSC_dojo_fixture_watch() { }
#endif
#else
void AddSC_dojo_fixture_watch() { }
#endif
