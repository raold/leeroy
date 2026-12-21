// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_GROUP_REZ_JOB_H
#define MOD_LEEROY_GROUP_REZ_JOB_H
#include "LeeroyGroupRezPolicy.h"
#include "LeeroyHazardPolicy.h"
#include <cstdint>
#include <optional>
class Player;
namespace Leeroy::Guild
{
void ReloadGroupRez();
void TickGroupRez(std::uint32_t diffMs);
// The bot's own map thread (playerbots' PlayerbotHazardFilter::RezStartRefused): another rez (playerbots' own
// resurrect, dungeon-clear's) is about to start on `body`, castMs long, from within `range` of it (the caller's cast
// range, no farther than its spell's). DecideRezStart's verdict: claimed while group rez holds the body (whoever
// casts); hazard, for a bot the hazard filter handles (`handled`), where group rez's own start rule refuses the bot's
// spot on a scan made now, with `spot` set to a cast spot out of the lanes when one is found (CastSpot, the same one
// while it holds); allow otherwise. A refusal is logged once a minute per rezzer and verdict, ids and codes only.
RezStartVerdict RezStartVerdictFor(Player* bot, Player* body, std::uint32_t castMs, float range, bool handled,
    std::optional<HazardPoint>& spot);
}
#endif
