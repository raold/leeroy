// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_CONFIG_SWITCH_H
#define MOD_LEEROY_CONFIG_SWITCH_H

#include "LeeroySwitch.h"

// The one place that reads a boolean Leeroy.* key. None is read by GetOption<bool>, which takes the default, on for all
// of them, for a value it can't read.
namespace Leeroy
{
// Unset is `def`, an unreadable value is off. The caller logs it under a code of its own.
SwitchValue BoolSwitch(char const* key, bool def);

// The same with the log line: switch_invalid, once per config load.
bool FeatureOn(char const* key, bool def);

// A guard: off itself would let something happen that the switch is there to prevent and that can't simply be taken
// back. An unreadable value leaves it on, with an error that says what it `protects`. 0 turns it off like any other.
// The guards are named in the console's native_switch_keys.py too, and a test holds the list.
bool GuardOn(char const* key, bool def, char const* protects);
}

#endif
