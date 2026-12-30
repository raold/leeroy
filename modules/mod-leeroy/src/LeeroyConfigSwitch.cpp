// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyConfigSwitch.h"

#include "Config.h"
#include "Log.h"

#include <optional>
#include <string>
#include <string_view>

namespace Leeroy
{
// nullopt when the key is unset. A config value never holds a line break, so one stands for that.
static std::optional<std::string> Raw(char const* key)
{
    static std::string const unset = "\n";
    std::string raw = sConfigMgr->GetOption<std::string>(key, unset, false);
    if (raw == unset)
        return std::nullopt;
    return raw;
}

SwitchValue BoolSwitch(char const* key, bool def)
{
    std::optional<std::string> const raw = Raw(key);
    return ReadSwitch(raw ? std::optional<std::string_view>(*raw) : std::nullopt, def);
}

// The core says so when the key is missing.
static SwitchValue Told(char const* key, bool def)
{
    if (!Raw(key))
        return {sConfigMgr->GetOption<bool>(key, def), false};
    return BoolSwitch(key, def);
}

bool FeatureOn(char const* key, bool def)
{
    SwitchValue const value = Told(key, def);
    if (value.invalid)
        LOG_WARN("module.leeroy", "switch_invalid key={} reason=switch_not_boolean state=off", key);
    return value.on;
}

bool GuardOn(char const* key, bool def, char const* protects)
{
    SwitchValue const value = Told(key, def);
    if (value.invalid)
        LOG_ERROR("module.leeroy", "switch_invalid key={} reason=switch_not_boolean state=on: unreadable, stays ON "
            "because it protects {}", key, protects);
    return GuardStaysOn(value);
}
}
