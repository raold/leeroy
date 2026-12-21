// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_LEVEL_FOLLOW_H
#define MOD_LEEROY_LEVEL_FOLLOW_H
#include <cstdint>
namespace Leeroy::Guild
{
void ReloadLevelFollow();
void TickLevelFollow(std::uint32_t diffMs);
void AddLevelFollowScripts();
}
#endif
