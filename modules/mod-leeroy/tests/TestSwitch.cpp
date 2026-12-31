// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include <optional>
#include <string_view>
// The worldserver includes windows.h before this header; its macros must not break it.
#define near
#define far
#define small char
#define IN
#define OUT
#define OPTIONAL
#define ERROR 0
#define DELETE (0x00010000L)
#define interface struct
#include "LeeroySwitch.h"
#undef near
#undef far
#undef small
#undef IN
#undef OUT
#undef OPTIONAL
#undef ERROR
#undef DELETE
#undef interface
#include "TestHarness.h"

using Leeroy::ReadSwitch;
using Leeroy::SwitchValue;

namespace
{
bool Reads(std::optional<std::string_view> raw, bool def, bool on, bool invalid)
{
    SwitchValue const value = ReadSwitch(raw, def);
    return value.on == on && value.invalid == invalid;
}
}

LEEROY_TEST(Switch_UnsetTakesTheDefault)
{
    CHECK(Reads(std::nullopt, true, true, false));
    CHECK(Reads(std::nullopt, false, false, false));
}

LEEROY_TEST(Switch_ReadsTheBooleansTheCoreReads)
{
    for (std::string_view raw : {"1", "y", "yes", "on", "true", "TRUE", "Yes", "On", "Y"})
    {
        CHECK(Reads(raw, false, true, false));
        CHECK(Reads(raw, true, true, false));
    }
    for (std::string_view raw : {"0", "n", "no", "off", "false", "FALSE", "No", "Off", "N"})
    {
        CHECK(Reads(raw, true, false, false));
        CHECK(Reads(raw, false, false, false));
    }
}

LEEROY_TEST(Switch_AnythingElseIsOffEvenWhenTheDefaultIsOn)
{
    // GetOption<bool> would take the default (on) for each of these.
    for (std::string_view raw : {"tru", "", "2", "-1", "enabled", "onn", "yess", "10", "t", "f", "1 # on"})
    {
        CHECK(Reads(raw, true, false, true));
        CHECK(Reads(raw, false, false, true));
    }
}

LEEROY_TEST(Switch_AGuardStaysOnOnlyForAnInvalidValue)
{
    for (bool const def : {true, false})
    {
        CHECK_EQ(Leeroy::GuardStaysOn(ReadSwitch(std::nullopt, def)), def);
        CHECK(Leeroy::GuardStaysOn(ReadSwitch("1", def)));
        CHECK(!Leeroy::GuardStaysOn(ReadSwitch("0", def)));
        CHECK(Leeroy::GuardStaysOn(ReadSwitch("enabled", def)));
        CHECK(Leeroy::GuardStaysOn(ReadSwitch("", def)));
    }
}
