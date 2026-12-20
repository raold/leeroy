// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyLevelFollowPolicy.h"

namespace Leeroy::Guild
{
LevelFollowMaps ParseLevelFollowMaps(std::string_view /*text*/) { return {}; }
std::uint32_t LevelFollowTarget(LevelFollowState const& /*state*/) { return 0; }
std::string_view LevelRestoreRefusal(LevelRestoreState const& /*state*/) { return {}; }
}
