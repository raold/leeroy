// Patch 0100: The Skullcracker's escape comes ahead of every other action. Since patch 0111 one comes ahead of it: what
// a bot uses when it cannot run out in time. Every priority any strategy registers
// (`NextAction("name", priority)` anywhere in the applied module's source, a superset of what a Blackrock Caverns bot
// carries) is evaluated, and the escape's must be the highest. An expression it cannot evaluate fails the test, so an
// upstream change is read before it can outrank the escape.
//
// Patch 0110: a healer's hit on Rom'ogg's chain stands between two kinds of heals, in each healer's own strategy: above
// those for a member that is almost whole, below the first for one that isn't. So a real heal goes first, whatever the
// hit's own rule says.
//
// What the walk does not see (review M6 on #724): a priority not written with a literal action name, such as
// PassThroughStrategy's `NextAction(i->c_str(), relevance)` (its default relevance, 100, is compared on its own below)
// and CustomStrategy's priorities parsed from text; and mod-dungeon-clear's own priorities (its DcRelevance.h), which
// live outside this module, at most 100 today. All are below the escape's ACTION_EMERGENCY + 20 (110) today.
#include <algorithm>
#include <cctype>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace
{
void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc escape priority regression: " << what << "\n";
    throw std::runtime_error(what);
}

namespace fs = std::filesystem;
using Constants = std::map<std::string, float>;

std::string Read(fs::path const& file)
{
    std::ifstream in(file, std::ios::binary);
    std::stringstream text;
    text << in.rdbuf();
    return text.str();
}

// The source without its comments, so a commented-out priority never counts.
std::string Uncommented(std::string const& text)
{
    std::string out;
    for (std::size_t i = 0; i < text.size(); ++i)
    {
        if (text.compare(i, 2, "//") == 0)
        {
            while (i < text.size() && text[i] != '\n')
                ++i;
            out += '\n';
        }
        else if (text.compare(i, 2, "/*") == 0)
        {
            std::size_t const end = text.find("*/", i + 2);
            i = end == std::string::npos ? text.size() : end + 1;
            out += ' ';
        }
        else if (text[i] == '"' || text[i] == '\'')
        {
            // A string or a character, '"' included, is kept whole.
            char const quote = text[i];
            std::size_t j = i + 1;
            while (j < text.size() && text[j] != quote)
                j += text[j] == '\\' ? 2 : 1;
            out += text.substr(i, j - i + 1);
            i = j;
        }
        else
            out += text[i];
    }
    return out;
}

// A sum of names and numbers, as the strategies write their priorities: ACTION_RAID + 2, 105.0f, relevance - 1.0f.
bool Evaluate(std::string const& expression, Constants const& constants, float& value)
{
    std::regex const term(R"(\s*([+-]?)\s*([A-Za-z_]\w*|\d+(?:\.\d*)?)f?\s*)");
    value = 0.0f;
    std::size_t at = 0;
    bool first = true;
    while (at < expression.size())
    {
        std::smatch found;
        std::string const rest = expression.substr(at);
        if (!std::regex_search(rest, found, term, std::regex_constants::match_continuous) || found.length(0) == 0)
            return false;
        if (!first && found[1].length() == 0)
            return false;
        float const sign = found[1] == "-" ? -1.0f : 1.0f;
        std::string const name = found[2];
        float amount = 0.0f;
        if (std::isdigit(static_cast<unsigned char>(name[0])))
            amount = std::stof(name);
        else if (constants.count(name))
            amount = constants.at(name);
        else
            return false;
        value += sign * amount;
        at += found.length(0);
        first = false;
    }
    return !first;
}

// `constexpr float NAME = EXPRESSION;` definitions, in order, each from those before it.
void Define(std::string const& text, Constants& constants)
{
    std::regex const definition(R"((?:static\s+)?(?:inline\s+)?constexpr\s+float\s+(\w+)\s*=\s*([^;]+);)");
    for (std::sregex_iterator it(text.begin(), text.end(), definition), end; it != end; ++it)
    {
        float value = 0.0f;
        if (Evaluate((*it)[2], constants, value))
            constants[(*it)[1]] = value;
    }
}
}  // namespace

int main()
{
    fs::path const source = fs::path(PLAYERBOTS_SOURCE_DIR) / "src";
    check(fs::is_directory(source), "the applied module's source is there");

    // The engine's own priorities, and a pass-through strategy's default relevance.
    Constants global;
    Define(Uncommented(Read(source / "Bot/Engine/Strategy/Strategy.h")), global);
    check(global.count("ACTION_EMERGENCY") && global.count("ACTION_RAID"), "the engine's priorities are read");
    std::smatch relevance;
    std::string const passThrough = Uncommented(Read(source / "Ai/Base/Strategy/PassThroughStrategy.h"));
    check(std::regex_search(passThrough, relevance, std::regex(R"(float\s+relevance\s*=\s*(\d+(?:\.\d*)?)f?)")),
          "a pass-through strategy's default relevance is read");
    global["relevance"] = std::stof(relevance[1]);

    std::regex const nextAction(R"re(NextAction\(\s*"([^"]+)"\s*,\s*([^()]*?)\s*\))re");
    float escape = -1.0f;
    int escapes = 0;
    float defense = -1.0f;
    int defenses = 0;
    float chainHealer = -1.0f;
    int chainHealers = 0;
    float highest = -1.0f;
    std::string highestName;
    int read = 0;
    for (fs::directory_entry const& entry : fs::recursive_directory_iterator(source))
    {
        std::string const extension = entry.path().extension().string();
        if (!entry.is_regular_file() || (extension != ".cpp" && extension != ".h"))
            continue;
        std::string const text = Uncommented(Read(entry.path()));
        Constants constants = global;
        Define(text, constants);
        for (std::sregex_iterator it(text.begin(), text.end(), nextAction), end; it != end; ++it)
        {
            std::string const name = (*it)[1];
            float value = 0.0f;
            check(Evaluate((*it)[2], constants, value), "every priority evaluates: \"" + name + "\" at " +
                                                            std::string((*it)[2]) + " in " +
                                                            entry.path().filename().string());
            ++read;
            if (name == "brc skullcracker run")
            {
                escape = value;
                ++escapes;
            }
            else if (name == "brc skullcracker defense")
            {
                defense = value;
                ++defenses;
            }
            else if (name == "brc chain healer")
            {
                chainHealer = value;
                ++chainHealers;
            }
            else if (value > highest)
            {
                highest = value;
                highestName = name;
            }
        }
    }
    check(read > 1000, "the whole module's priorities are read");
    check(escape > global["relevance"],
          "The Skullcracker's escape outranks a pass-through strategy's default relevance");
    check(escapes == 1, "The Skullcracker's escape is registered once");
    check(escape > highest, "The Skullcracker's escape (" + std::to_string(escape) +
                                ") outranks every other action; \"" + highestName + "\" is at " +
                                std::to_string(highest));
    check(defenses == 1 && defense > escape,
          "patch 0111: what a bot uses when it cannot run out in time is registered once, ahead of the escape");

    // Patch 0110. `TriggerNode("party member medium health", { NextAction(...), ... })`, read node by node.
    check(chainHealers == 1, "a healer's hit on the chain is registered once");
    std::regex const node(R"re(TriggerNode\(\s*"party member (almost full|medium|low|critical) health"\s*,([^;]*);)re");
    int strategies = 0;
    for (char const* file : { "Druid/Strategy/RestoDruidStrategy.cpp", "Paladin/Strategy/HealPaladinStrategy.cpp",
                              "Priest/Strategy/DiscPriestStrategy.cpp", "Priest/Strategy/HolyPriestStrategy.cpp",
                              "Shaman/Strategy/RestoShamanStrategy.cpp" })
    {
        std::string const text = Uncommented(Read(source / "Ai/Class" / file));
        std::map<std::string, float> first;  // the best heal for a member in each state
        for (std::sregex_iterator it(text.begin(), text.end(), node), end; it != end; ++it)
        {
            std::string const state = (*it)[1];
            std::string const heals = (*it)[2];
            for (std::sregex_iterator heal(heals.begin(), heals.end(), nextAction), last; heal != last; ++heal)
            {
                float value = 0.0f;
                check(Evaluate((*heal)[2], global, value), std::string("a heal's priority evaluates in ") + file);
                first[state] = first.count(state) ? std::max(first[state], value) : value;
            }
        }
        check(first.count("almost full") && first.count("medium") && first.count("low") && first.count("critical"),
              std::string("the heals are read in ") + file);
        check(chainHealer > first["almost full"],
              std::string("the hit comes before topping somebody up in ") + file);
        for (char const* state : { "medium", "low", "critical" })
            check(chainHealer < first[state],
                  std::string("a heal for a member at ") + state + " health comes before the hit in " + file);
        ++strategies;
        // A druid left its tree for the hit, and its next real heal takes it back in: first in each of those lists.
        if (std::string(file).rfind("Druid", 0) != 0)
            continue;
        for (std::sregex_iterator it(text.begin(), text.end(), node), end; it != end; ++it)
        {
            std::string const heals = (*it)[2];
            std::smatch heal;
            if ((*it)[1] != "almost full" && heals.find("on party") != std::string::npos)
                check(std::regex_search(heals, heal, nextAction) && heal[1] == "tree form",
                      "a druid goes back into its tree for a member at " + std::string((*it)[1]) + " health");
        }
    }
    check(strategies == 5, "every healer's strategy is read");

    std::cout << "brc escape priority: ok (" << read << " priorities, the escape at " << escape << ", next \""
              << highestName << "\" at " << highest << ")\n";
    return 0;
}
