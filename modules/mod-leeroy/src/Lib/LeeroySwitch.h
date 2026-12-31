// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_SWITCH_H
#define MOD_LEEROY_SWITCH_H

// A native boolean switch. The core's config reads 1, y, yes, on, true and 0, n, no, off, false, in any case
// (Acore::StringTo<bool>), and GetOption<bool> falls back to its default for any other value. A switch reads such a
// value as off instead, since an invalid setting means off; only an unset key takes the default. Pure policy, no core
// types.

#include <optional>
#include <string_view>

namespace Leeroy
{
struct SwitchValue
{
    bool on = false;
    bool invalid = false;   // set, but not a boolean the core reads: off
};

// `raw` is the configured value as the config loader keeps it (trimmed, unquoted), nullopt when the key is unset.
SwitchValue ReadSwitch(std::optional<std::string_view> raw, bool def);

// A guard's state: an invalid value leaves it on (LeeroyConfigSwitch.h says which switches are guards).
bool GuardStaysOn(SwitchValue const& value);
}
#endif
