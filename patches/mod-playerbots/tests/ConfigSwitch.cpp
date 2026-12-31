// Patch 0117: one of our switches. A missing key takes the default, a value the core can't read as a boolean means off.
// The real function (PlayerbotAIConfig.cpp) is compiled against a config that answers as the core's does. Every case is
// read before the program fails.
#include <algorithm>
#include <cctype>
#include <iostream>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <type_traits>
#include <vector>

template <class T>
using Optional = std::optional<T>;

int failed = 0;
void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "config switch regression: " << what << "\n";
    ++failed;
}

namespace Acore
{
// The words of the core's StringTo<bool>.
template <class T>
Optional<T> StringTo(std::string_view text)
{
    static_assert(std::is_same_v<T, bool>);
    std::string word(text);
    std::transform(word.begin(), word.end(), word.begin(), [](unsigned char c) { return char(std::tolower(c)); });
    for (char const* on : { "1", "y", "on", "yes", "true" })
        if (word == on)
            return true;
    for (char const* off : { "0", "n", "off", "no", "false" })
        if (word == off)
            return false;
    return std::nullopt;
}
}  // namespace Acore

struct Config
{
    std::map<std::string, std::string> values;
    std::vector<std::string> missing;  // what the core's log said is missing

    // As the core's: the default for a missing key, and for a value it can't read.
    template <class T>
    T GetOption(std::string const& key, T const& def, bool showLogs = true)
    {
        auto const it = values.find(key);
        if (it == values.end())
        {
            if (showLogs)
                missing.push_back(key);
            return def;
        }
        if constexpr (std::is_same_v<T, bool>)
            return Acore::StringTo<bool>(it->second).value_or(def);
        else
            return it->second;
    }
};
Config config;
#define sConfigMgr (&config)

std::vector<std::string> logged;
template <class... Args>
void Say(std::string const& channel, std::string const& text, Args const&... args)
{
    std::string line = channel + ": " + text;
    ((line += " | " + std::string(args)), ...);
    logged.push_back(line);
}
#define LOG_ERROR(channel, ...) Say(channel, __VA_ARGS__)

#include "SwitchOption.inc"

int main()
{
    std::string const key = "Playerbots.Some";
    auto const reads = [&key](std::string const& value, bool def)
    {
        config.values = { { key, value } };
        return SwitchOption(key, def);
    };

    check(SwitchOption(key, true) && !SwitchOption(key, false), "a missing key takes the default");
    check(config.missing == std::vector<std::string>{ key, key }, "and the core says that it is missing, each time");
    for (std::string const on : { "1", "y", "yes", "on", "true", "TRUE", "On" })
        check(reads(on, true) && reads(on, false), "'" + on + "' is on");
    for (std::string const off : { "0", "n", "no", "off", "false", "FALSE", "Off" })
        check(!reads(off, true) && !reads(off, false), "'" + off + "' is off");
    check(logged.empty(), "nothing is said about a value that can be read, nor about a missing key");

    for (std::string const invalid : { "", "2", "disabled", "enabled", "-1", "1 # on", "0.5" })
    {
        logged.clear();
        check(!reads(invalid, true), "'" + invalid + "' is off, though the default is on");
        check(logged.size() == 1 && logged[0].rfind("server.loading: ", 0) == 0 &&
                  logged[0].find(" | " + key) != std::string::npos,
              "'" + invalid + "': one line in the server's log, with the key");
        check(logged.size() == 1 && (invalid.size() < 3 || logged[0].find(invalid) == std::string::npos),
              "'" + invalid + "': the value itself is not logged");
        check(!reads(invalid, false), "'" + invalid + "' is off, as the default is");
    }
    if (!failed)
        std::cout << "config switch checks passed\n";
    return failed ? 1 : 0;
}
