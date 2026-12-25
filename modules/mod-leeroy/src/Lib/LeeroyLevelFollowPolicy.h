// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_LEVEL_FOLLOW_POLICY_H
#define MOD_LEEROY_LEVEL_FOLLOW_POLICY_H

#include <cstdint>
#include <set>
#include <string_view>

namespace Leeroy::Guild
{
// Leeroy.LevelFollow.Maps: map ids split by commas or spaces. Anything else is left out and counted.
struct LevelFollowMaps
{
    std::set<std::uint32_t> ids;
    std::uint32_t bad = 0;
};
LevelFollowMaps ParseLevelFollowMaps(std::string_view text);
// The compiled-in list, which mod_leeroy.conf.dist repeats: Temple of the Jade Serpent (960), Blackrock Caverns (645),
// Throne of the Tides (643), The Stonecore (725) and Stormstout Brewery (961).
inline constexpr std::string_view kLevelFollowMapsDefault = "960,645,643,725,961";

// One member of the owner's group, read just before her level would change.
struct LevelFollowState
{
    bool cast = false;          // his guild's cast: level 80 and above, never him, a rival or an outside bot
    bool randomAccount = false; // not a character on a player's own account
    bool bot = false;           // played by the server, not by a person
    bool withHim = false;       // in his group, in the same copy of a listed map
    bool alive = false, inCombat = false, teleporting = false;
    std::uint32_t level = 0, humanLevel = 0, cap = 0; // cap: the server's MaxPlayerLevel
};

// The level to give her now: his, up to the server's cap. 0 leaves her alone; it is never below her own.
std::uint32_t LevelFollowTarget(LevelFollowState const& state);

enum class LevelLift : std::uint8_t { None, Unrecorded, Lifted };

// Her old level goes into the journal first; without that receipt her level stays as it is.
template <typename Record, typename Give>
LevelLift LiftToHisLevel(LevelFollowState const& state, Record&& record, Give&& give)
{
    auto const target = LevelFollowTarget(state);
    if (!target)
        return LevelLift::None;
    if (!record(state.level, target))
        return LevelLift::Unrecorded;
    give(target);
    return LevelLift::Lifted;
}

// The operator's command that puts an old level back.
struct LevelRestoreState
{
    bool online = false;
    bool withHim = false; // the rule would lift her again at once
    bool alive = false, inCombat = false, teleporting = false;
    std::uint32_t level = 0, oldLevel = 0;
};

// Why her old level cannot go back now; empty when it can. "not_above" means there is nothing to put back.
std::string_view LevelRestoreRefusal(LevelRestoreState const& state);
}

#endif
