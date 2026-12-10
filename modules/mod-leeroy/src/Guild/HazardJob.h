// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_HAZARD_JOB_H
#define MOD_LEEROY_HAZARD_JOB_H
#include "LeeroyHazardPolicy.h"
#include <cstdint>
#include <vector>
class Player;
namespace Leeroy::Guild
{
// Leeroy.Hazards.Enable: the owner's group's cast bots keep out of ground hazards out of combat too, and their
// follow spots and exits avoid the hazards the last tick saw (pure policy LeeroyHazardPolicy). World thread.
void ReloadHazards();
// OnStartup: hands playerbots the follow-spot and exit filter; a playerbots without the hook keeps only the
// non-combat avoid aoe.
void InstallHazardFilter();
void AddHazardScripts();
void TickHazards(std::uint32_t diffMs);
void FlushHazardSummary();
// RaidHabits, after its strategy reset: a member who qualifies gets its non-combat avoid aoe back at once.
void ApplyHazards(Player* bot);
#if defined(DOJO_RAID_ACCEPTANCE) && DOJO_RAID_ACCEPTANCE
// Training binary only: supply the synthetic group's owner instead of the live guild roster.
// Scanning, reconciliation, avoidance, the playerbots filter and movement are unchanged.
void DojoHazardOwner(std::uint32_t guid);
#endif
// World thread, read-only, whatever Leeroy.Hazards.Enable says: the ground hazards this job would see around each
// anchor on the reference's map, measured as it measures them, in every phase (each zone keeps its phase mask:
// HazardZonesFor gives one body its share). The mechanic responder keeps its spots clear of them.
std::vector<HazardZone> ScanHazardZones(Player* reference, std::vector<HazardPoint> const& anchors);
// World thread, read-only, while the job is on: a walking npc on the proximity list comes within what it catches when
// set off plus the bot's reach of where the bot stands within `seconds` (HazardBlastComes), from a scan round the bot
// at the moment of asking, not the last pass (up to half a second old, it missed a slime that spawned since). A
// playerbot cannot move while it casts: GroupRezJob begins no rez there.
bool HazardBlastComesFor(Player* bot, float seconds);
// World thread, from the last pass, for a member it found aware (false otherwise): the exit's guard would move it
// (HazardMovingThreat, its walk's end as the heading). A playerbot cannot move while a module holds its AI:
// GroupRezJob keeps no walker's AI held once it is threatened, and leaves the exit to move it.
bool HazardThreatenedFor(Player* bot);
}
#endif
