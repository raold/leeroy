// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// How a boolean Leeroy.* key is read: the real functions of LeeroyConfigSwitch.cpp, against a config that answers as
// the core's does.
#include "LeeroySwitch.h"
#include "TestHarness.h"

#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <type_traits>
#include <vector>

namespace ConfigSwitch
{
using Leeroy::GuardStaysOn;
using Leeroy::ReadSwitch;
using Leeroy::SwitchValue;

struct FakeConfig
{
    std::map<std::string, std::string> values;
    std::vector<std::string> missing;   // what the core's log called missing
    template <typename T> T GetOption(std::string const& key, T const& fallback, bool showLogs = true)
    {
        auto const found = values.find(key);
        if (found == values.end())
        {
            if (showLogs)
                missing.push_back(key);
            return fallback;
        }
        if constexpr (std::is_same_v<T, bool>)
        {
            SwitchValue const read = ReadSwitch(found->second, fallback);
            return read.invalid ? fallback : read.on;   // the core's takes the default for what it can't read
        }
        else
            return found->second;
    }
} config;
FakeConfig* const sConfigMgr = &config;

std::vector<std::string> logged;
template <typename... Args>
void Say(char const* level, std::string const& channel, std::string text, Args const&... args)
{
    auto const fill = [&text](std::string const& value) { text.replace(text.find("{}"), 2, value); };
    (fill(args), ...);
    logged.push_back(std::string(level) + " " + channel + " " + text);
}
#define LOG_WARN(...) Say("warn", __VA_ARGS__)
#define LOG_ERROR(...) Say("error", __VA_ARGS__)

namespace
{
#include "ConfigSwitch.inc"

char const* const kKey = "Leeroy.Some";
char const* const kUnreadable[] = {"", "2", "-1", "enabled", "tru", "1 # on"};

void Set(std::optional<std::string> const& value)
{
    config.values.clear();
    config.missing.clear();
    logged.clear();
    if (value)
        config.values[kKey] = *value;
}
}

LEEROY_TEST(ConfigSwitch_AMissingKeyTakesTheDefaultAndTheCoreSaysSo)
{
    for (bool const def : {true, false})
    {
        Set(std::nullopt);
        CHECK_EQ(FeatureOn(kKey, def), def);
        CHECK_EQ(GuardOn(kKey, def, "x"), def);
        CHECK(config.missing == (std::vector<std::string>{kKey, kKey}));
        CHECK_EQ(BoolSwitch(kKey, def).on, def);
        CHECK(!BoolSwitch(kKey, def).invalid);
        CHECK_EQ(config.missing.size(), std::size_t(2));   // its callers never had that line
        CHECK(logged.empty());
    }
}

LEEROY_TEST(ConfigSwitch_AReadableValueIsTakenAsItIs)
{
    for (char const* const on : {"1", "yes", "On", "TRUE"})
        for (bool const def : {true, false})
        {
            Set(on);
            CHECK(FeatureOn(kKey, def) && GuardOn(kKey, def, "x") && BoolSwitch(kKey, def).on);
            CHECK(logged.empty() && config.missing.empty());
        }
    for (char const* const off : {"0", "no", "Off", "FALSE"})
        for (bool const def : {true, false})
        {
            // A guard goes off like any other switch when it is told to.
            Set(off);
            CHECK(!FeatureOn(kKey, def) && !GuardOn(kKey, def, "x") && !BoolSwitch(kKey, def).on);
            CHECK(logged.empty() && config.missing.empty());
        }
}

LEEROY_TEST(ConfigSwitch_AnUnreadableValueIsOffWithOneLine)
{
    for (char const* const value : kUnreadable)
    {
        Set(value);
        CHECK(!FeatureOn(kKey, true));
        CHECK(logged == (std::vector<std::string>{
            "warn module.leeroy switch_invalid key=Leeroy.Some reason=switch_not_boolean state=off"}));
        Set(value);
        CHECK(!BoolSwitch(kKey, true).on && BoolSwitch(kKey, true).invalid);
        CHECK(logged.empty());   // the caller has a code of its own
    }
}

LEEROY_TEST(ConfigSwitch_AnUnreadableGuardStaysOnWithAnError)
{
    for (char const* const value : kUnreadable)
        for (bool const def : {true, false})
        {
            Set(value);
            CHECK(GuardOn(kKey, def, "the members"));
            CHECK(logged == (std::vector<std::string>{
                "error module.leeroy switch_invalid key=Leeroy.Some reason=switch_not_boolean state=on: unreadable, "
                "stays ON because it protects the members"}));
        }
}

// PvpStanding.cpp's question to the neighbour module, as it stands there.
namespace Neighbour
{
namespace Leeroy
{
using ConfigSwitch::BoolSwitch;
}
#include "RanksSwitch.inc"
}

LEEROY_TEST(ConfigSwitch_TheNeighboursUnreadableRankTitlesAreOff)
{
    bool quiet = true;
    auto const on = [&quiet](std::optional<std::string> const& value)
    {
        Set(std::nullopt);
        if (value)
            config.values["IndividualProgression.VanillaPvpRanks.Enable"] = *value;
        bool const answer = Neighbour::IndividualProgressionRanksOn();
        quiet = quiet && logged.empty() && config.missing.empty();
        return answer;
    };
    CHECK(on(std::nullopt) && on("1"));   // on by default there
    CHECK(!on("0"));
    for (char const* const value : kUnreadable)
        CHECK(!on(value));   // as that module reads it since its patch 0004
    CHECK(quiet);   // its own read says so
}
}
