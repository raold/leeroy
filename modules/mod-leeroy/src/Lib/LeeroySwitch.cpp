// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroySwitch.h"

#include <array>
#include <cstddef>

namespace Leeroy
{
namespace
{
bool EqualFolded(std::string_view value, std::string_view lower)
{
    if (value.size() != lower.size())
        return false;
    for (std::size_t i = 0; i < value.size(); ++i)
    {
        char c = value[i];
        if (c >= 'A' && c <= 'Z')
            c = static_cast<char>(c - 'A' + 'a');
        if (c != lower[i])
            return false;
    }
    return true;
}

bool AnyOf(std::string_view value, std::array<std::string_view, 5> const& words)
{
    for (std::string_view word : words)
        if (EqualFolded(value, word))
            return true;
    return false;
}
}

SwitchValue ReadSwitch(std::optional<std::string_view> raw, bool def)
{
    SwitchValue value;
    if (!raw)
        value.on = def;
    else if (AnyOf(*raw, {"1", "y", "yes", "on", "true"}))
        value.on = true;
    else if (!AnyOf(*raw, {"0", "n", "no", "off", "false"}))
        value.invalid = true;
    return value;
}

bool GuardStaysOn(SwitchValue const& value)
{
    return value.on || value.invalid;
}
}
