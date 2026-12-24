// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_STORMSTOUT_BREWERY_BOSS_H
#define MOD_LEEROY_STORMSTOUT_BREWERY_BOSS_H

#include "../CppCompat.h"
#include "GameTime.h"
#include "Group.h"
#include "LeeroySbPolicy.h"
#include "Log.h"
#include "Map.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "StormstoutBrewery.h"

namespace Leeroy::Sb
{
// The core's game time, which the dojo's observer logs too: the gate compares times across the two modules' lines.
inline uint32 NowMs()
{
    return uint32(GameTime::GetGameTimeMS().count());
}

// What the scripted starts and the room watch know of a player. A group member counts wherever they are.
inline Who ReadWho(Player* player)
{
    auto const down = [](Player const* member)
    {
        return !member->IsAlive() || member->HasPlayerFlag(PLAYER_FLAGS_GHOST);
    };

    Who who{};
    who.gm = player->IsGameMaster();
    who.alive = player->IsAlive();
    who.spirit = player->HasPlayerFlag(PLAYER_FLAGS_GHOST);
    who.x = player->GetPositionX();
    who.y = player->GetPositionY();
    who.z = player->GetPositionZ();
    who.partyAllAlive = true;
    if (Group* group = player->GetGroup())
        for (GroupReference* ref = group->GetFirstMember(); ref; ref = ref->next())
            if (Player const* member = ref->GetSource())
                if (!member->IsGameMaster() && down(member))
                    who.partyAllAlive = false;

    return who;
}

// A scripted fight takes the living members inside its region, and nobody else in the instance.
inline void EngageRoom(Creature* creature, Region const& region)
{
    creature->GetMap()->DoForAllPlayers([creature, &region](Player* player)
    {
        Who const who = ReadWho(player);
        if (CountsForRoom(who) && InRegion(region, who.x, who.y, who.z))
            creature->EngageWithTarget(player);
    });
}

inline Spot SpotOf(WorldObject const* object)
{
    return Spot{ object->GetPositionX(), object->GetPositionY() };
}

// A boss waiting for his scripted start stands in sight, and no member can fight him or be fought.
inline void HoldFight(Creature* boss, bool held)
{
    boss->SetImmuneToPC(held);
    boss->SetReactState(held ? REACT_PASSIVE : REACT_AGGRESSIVE);
}

// Neither turning toward his victim nor moving, as pandaria's UNIT_STATE_CANNOT_TURN has it. SetFacingTo still turns
// him.
inline void HoldFacing(Creature* creature, bool held)
{
    creature->SetControlled(held, UNIT_STATE_ROOT);
    creature->DisableRotate(held);
}

// The three bosses' base (decision 9). The core's own engage and zone pulls stay. A boss whose room has held no living
// member for 5 s evades, and every evade takes his summons with him and stands him at his fighting start 30 s later.
struct SbBossAI : public BossAI
{
    using BossAI::BossAI;

    void JustEngagedWith(Unit* who) override
    {
        BossAI::JustEngagedWith(who);
        room = RoomWatch{};
    }

    // The room watch counts its own seconds: BossAI's tasks stand still while he casts.
    void UpdateAI(uint32 diff) override
    {
        if (me->IsEngaged() && RoomPollDue(room, diff) && !WatchRoom())
            return;

        BossAI::UpdateAI(diff);
    }

    // His summons first: his state takes the fight's auras off the members, and nothing may be left to put one back.
    void EnterEvadeMode(EvadeReason why) override
    {
        summons.DespawnAll();
        BossAI::EnterEvadeMode(why);
        Cpp::DespawnAtEvade(me);
    }

    // A foe goes through the core, then opens on the nearest living member in the room. A passive summon, or one that
    // can't be attacked, is only registered, so it leaves with him.
    void JustSummoned(Creature* summon) override
    {
        if (summon->HasReactState(REACT_PASSIVE) || summon->HasUnitFlag(UNIT_FLAG_NON_ATTACKABLE) ||
            summon->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE) || summon->IsImmuneToPC())
        {
            summons.Summon(summon);
            return;
        }

        BossAI::JustSummoned(summon);
        if (!me->IsEngaged())
            return;

        if (Player* member = NearestInRoom(summon))
            summon->GetThreatMgr().AddThreat(member, 1.0f);
    }

private:
    Player* NearestInRoom(Creature* from)
    {
        Player* nearest = nullptr;
        me->GetMap()->DoForAllPlayers([this, from, &nearest](Player* player)
        {
            if (CountsForRoom(ReadWho(player)) && IsInBoundary(player) &&
                (!nearest || from->GetDistance(player) < from->GetDistance(nearest)))
                nearest = player;
        });
        return nearest;
    }

    // One poll; false once he has evaded.
    bool WatchRoom()
    {
        if (!RoomEmptyNext(room, NearestInRoom(me) != nullptr))
            return true;

        LOG_INFO("module.leeroy", "sb_room_empty boss={} at={}", me->GetEntry(), NowMs());
        EnterEvadeMode(EVADE_REASON_OTHER);
        return false;
    }

    RoomWatch room;
};
}

#endif
