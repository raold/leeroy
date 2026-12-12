// Patches 0078-0081: every raid brain switch reads a value that is not a boolean as off, and an unset key as its
// default. RaidBrainSwitch is cut from PlayerbotAIConfig.cpp and run against a fake config; CMakeLists.txt checks that
// all four switches are read through it.
#include <cctype>
#include <cstdint>
#include <iostream>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>

namespace
{
void check(bool pass, std::string const& what)
{
    if (!pass)
        throw std::runtime_error("raid brain switch regression: " + what);
}
}  // namespace

// ---- Fake game boundary: the config and the core's string conversion (Acore::StringTo<bool>, non-strict).
template <class T>
using Optional = std::optional<T>;

namespace Acore
{
template <class T>
Optional<T> StringTo(std::string_view value);

template <>
Optional<bool> StringTo<bool>(std::string_view value)
{
    std::string lower;
    for (char c : value)
        lower += static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    if (lower == "1" || lower == "y" || lower == "on" || lower == "yes" || lower == "true")
        return true;
    if (lower == "0" || lower == "n" || lower == "off" || lower == "no" || lower == "false")
        return false;
    return std::nullopt;
}
}  // namespace Acore

class FakeConfig
{
public:
    std::map<std::string, std::string> values;  // the loader's trimmed, unquoted values

    template <class T>
    T GetOption(std::string const& name, T const& def, bool showLogs) const
    {
        check(!showLogs, "an unset switch is read quietly");
        auto const it = values.find(name);
        return it == values.end() ? def : it->second;
    }
} fakeConfig;
#define sConfigMgr (&fakeConfig)

int errors = 0;
#define LOG_ERROR(filter, ...) (check(std::string(filter) == "playerbots", "logs to playerbots"), ++errors)

#include "RaidBrainSwitch.inc"

int main()
{
    char const* key = "Playerbots.RaidBrainInterrupts";
    check(RaidBrainSwitch(key, true) && errors == 0, "an unset switch takes its default, on");
    check(!RaidBrainSwitch(key, false), "an unset switch takes its default, off");
    for (char const* on : {"1", "true", "TRUE", "yes", "On", "y"})
    {
        fakeConfig.values[key] = on;
        check(RaidBrainSwitch(key, false), std::string("'") + on + "' is on");
    }
    for (char const* off : {"0", "false", "No", "off", "n"})
    {
        fakeConfig.values[key] = off;
        check(!RaidBrainSwitch(key, true), std::string("'") + off + "' is off");
    }
    check(errors == 0, "booleans log nothing");
    for (char const* invalid : {"disabled", "2", "", "enable", "-1"})
    {
        fakeConfig.values[key] = invalid;
        check(!RaidBrainSwitch(key, true), std::string("'") + invalid + "' is not a boolean: off, not the default");
    }
    check(errors == 5, "each invalid value logs once");

    std::cout << "raid brain switch regressions passed\n";
}
