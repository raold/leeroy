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
// World thread: Leeroy.Hazards.Enable serves the running offline raid's fighters (the offline job adds their
// non-combat avoid aoe itself, AddOfflineHazardAvoid).
bool HazardsServeOfflineRaids();
#if defined(DOJO_RAID_ACCEPTANCE) && DOJO_RAID_ACCEPTANCE
// Training binary only: supply the synthetic group's owner instead of the live guild roster.
// Scanning, reconciliation, avoidance, the playerbots filter and movement are unchanged.
void DojoHazardOwner(std::uint32_t guid);
// Training binary only, world thread, from the last pass: the job found this body aware in the map it stands in.
bool DojoHazardAware(Player* bot);
#endif
// World thread, read-only, whatever Leeroy.Hazards.Enable says: the ground hazards this job would see around each
// anchor on the reference's map, measured as it measures them, in every phase (each zone keeps its phase mask:
// HazardZonesFor gives one body its share). The mechanic responder keeps its spots clear of them.
std::vector<HazardZone> ScanHazardZones(Player* reference, std::vector<HazardPoint> const& anchors);
// The npcs on the proximity list a blaster scan passed over, by why, for the scan lines (counts only): beyond its
// reach (in a cell it visits), in none of the bot's phases, friendly to the bot, or standing still with no lane.
struct HazardScanSkips
{
    std::uint32_t beyond = 0, phase = 0, friendly = 0, standing = 0;
};
// World thread, or the bot's own map thread, read-only, while the job is on (none otherwise): the walking npcs on the
// proximity list round the bot, in its phases, each with what it catches when set off (HazardBlaster), from a scan at
// the moment of asking, not the last pass (up to half a second old, it missed a slime that spawned since). A playerbot
// cannot move while it casts: GroupRezJob begins no rez where one comes (HazardBlastComes), and walks a rezzer refused
// for that to a spot out of their lanes (HazardLaneBands, HazardRezSpots). `skips`, if given, counts the rest.
std::vector<HazardBlaster> HazardBlastersNear(Player* bot, HazardScanSkips* skips = nullptr);
// World thread, from the last pass, for a member it found aware (false otherwise): the exit's guard would move it
// (HazardMovingThreat along the rest of the path it is on, as the exit judges it). A playerbot cannot move while a
// module holds its AI: GroupRezJob keeps no walker's AI held once it is threatened, and leaves the exit to move it.
bool HazardThreatenedFor(Player* bot);
// World thread, whatever Leeroy.Hazards.Enable says: the owner whose group this job serves (Leeroy.HumanGuid while
// the module is on, else 0; the dojo's synthetic leader in its training binary), and whether a body of his group is
// one of its cast members. The humanizer (HumanizerJob) serves the same bodies.
std::uint32_t HazardContextOwner();
bool HazardCastMember(Player* bot, Player* owner);
// World thread, from the last pass, for a member it found aware (false otherwise): it stands in a known ground hazard
// that concerns it.
bool HazardStandsIn(Player* bot);
}
#endif
