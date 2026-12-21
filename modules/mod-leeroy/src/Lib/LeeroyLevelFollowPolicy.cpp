// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyLevelFollowPolicy.h"

#include <algorithm>
#include <charconv>

namespace Leeroy::Guild
{
LevelFollowMaps ParseLevelFollowMaps(std::string_view text)
{
    constexpr std::string_view separators = ", \t";
    LevelFollowMaps maps;
    while (true)
    {
        auto const begin = text.find_first_not_of(separators);
        if (begin == std::string_view::npos)
            return maps;
        text.remove_prefix(begin);
        auto const word = text.substr(0, text.find_first_of(separators));
        text.remove_prefix(word.size());
        std::uint32_t id = 0;
        auto const [end, error] = std::from_chars(word.data(), word.data() + word.size(), id);
        if (error == std::errc() && end == word.data() + word.size() && id)
            maps.ids.insert(id);
        else
            ++maps.bad;
    }
}

std::uint32_t LevelFollowTarget(LevelFollowState const& s)
{
    if (!s.cast || !s.randomAccount || !s.bot || !s.withHim || !s.alive || s.inCombat || s.teleporting)
        return 0;
    auto const target = std::min(s.humanLevel, s.cap);
    return target > s.level ? target : 0;
}

std::string_view LevelRestoreRefusal(LevelRestoreState const& s)
{
    if (!s.online) return "offline";
    if (s.level <= s.oldLevel) return "not_above";
    if (s.withHim) return "with_him";
    if (s.teleporting) return "teleporting";
    if (!s.alive) return "dead";
    if (s.inCombat) return "in_combat";
    return {};
}
}
