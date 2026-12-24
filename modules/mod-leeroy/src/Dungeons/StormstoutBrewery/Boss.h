// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
/*
* This file is part of the Pandaria 5.4.8 Project. See THANKS file for Copyright information
*
* This program is free software; you can redistribute it and/or modify it
* under the terms of the GNU General Public License as published by the
* Free Software Foundation; either version 2 of the License, or (at your
* option) any later version.
*
* This program is distributed in the hope that it will be useful, but WITHOUT
* ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
* FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
* more details.
*
* You should have received a copy of the GNU General Public License along
* with this program. If not, see <http://www.gnu.org/licenses/>.
*/
// Red B2: a stub that breaks the absence rules of TestSbScripts.cpp and TestSbLicence.cpp on purpose, so each is seen
// to fail on its own rule. The tests read it as text; #if 0 keeps it out of the build. Green B replaces it.

#pragma once

#if 0
struct SbBossAI : public BossAI
{
    void EnterEvadeMode(EvadeReason /*why*/) override
    {
        summons.DespawnAll();
        me->DespawnOrUnsummon();
        me->UnSummon();
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        DoZoneInCombat();
        me->SetInCombatWithZone();
        Cpp::FightAfter(me, 1s);
    }
};
#endif
