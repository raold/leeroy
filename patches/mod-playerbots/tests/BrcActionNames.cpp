// Patch 0098: every name Blackrock Caverns' Rom'ogg rules ask playerbots for is an action that playerbots has. A chain
// shot must be in its own class's action context or the base one; a held boost in any, and every action built for it
// carries that name, since the burst multiplier matches the action's own name. The strategy's triggers and actions are
// in the dungeon's contexts. Read from the applied module's source, so an upstream rename fails here instead of
// silently doing nothing.
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include "BRCChainHealerRules.h"
#include "BRCRules.h"

namespace
{
void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc action names regression: " << what << "\n";
    throw std::runtime_error(what);
}

namespace fs = std::filesystem;

// Action names each folder's action contexts create: `creators["name"] = &Context::...` where Context is declared as
// a NamedObjectContext<Action>, so a trigger or strategy of the same name does not count.
std::set<std::string> ActionsIn(fs::path const& folder, bool recursive)
{
    std::regex const context(R"(class\s+(\w+)\s*:\s*public\s+NamedObjectContext<Action>)");
    std::regex const creator(R"re(creators\["([^"]+)"\]\s*=\s*&(\w+)::)re");
    std::set<std::string> actions;
    auto read = [&](fs::path const& file)
    {
        std::string const ext = file.extension().string();
        if (ext != ".h" && ext != ".cpp")
            return;
        std::ifstream in(file);
        std::stringstream text;
        text << in.rdbuf();
        std::string const source = text.str();
        std::set<std::string> contexts;
        for (std::sregex_iterator it(source.begin(), source.end(), context), end; it != end; ++it)
            contexts.insert((*it)[1].str());
        for (std::sregex_iterator it(source.begin(), source.end(), creator), end; it != end; ++it)
            if (contexts.count((*it)[2].str()))
                actions.insert((*it)[1].str());
    };
    if (recursive)
    {
        for (fs::directory_entry const& entry : fs::recursive_directory_iterator(folder))
            if (entry.is_regular_file())
                read(entry.path());
    }
    else
    {
        for (fs::directory_entry const& entry : fs::directory_iterator(folder))
            if (entry.is_regular_file())
                read(entry.path());
    }
    return actions;
}

std::vector<std::string> SourcesIn(fs::path const& folder)
{
    std::vector<std::string> sources;
    for (fs::directory_entry const& entry : fs::recursive_directory_iterator(folder))
    {
        std::string const ext = entry.path().extension().string();
        if (!entry.is_regular_file() || (ext != ".h" && ext != ".cpp"))
            continue;
        std::ifstream in(entry.path());
        std::stringstream text;
        text << in.rdbuf();
        sources.push_back(text.str());
    }
    return sources;
}

// The names of the actions (or triggers) each context of that kind builds, key by key: `creators["key"] =
// &Context::fn`, then `static Action* fn(PlayerbotAI* botAI) { return new Clazz(...`, then Clazz's name, from its
// constructor's `(botAI, "name")` or an action macro's `(Clazz, "name"`. An unresolved step leaves a "?" entry.
std::map<std::string, std::vector<std::string>> BuiltNames(std::vector<std::string> const& sources,
                                                           std::string const& kind = "Action")
{
    std::regex const context(R"(class\s+(\w+)\s*:\s*public\s+NamedObjectContext<)" + kind + ">");
    std::regex const creator(R"re(creators\["([^"]+)"\]\s*=\s*&(\w+)::(\w+)\s*;)re");
    std::regex const builder(R"(static\s+)" + kind + R"(\s*\*\s*(\w+)\s*\(\s*PlayerbotAI\s*\*\s*\w+\s*\)\s*\{)" +
                             R"(\s*return\s+new\s+(\w+)\s*\()");
    std::regex const constructor(R"re(\b(\w+)\s*\(\s*PlayerbotAI\s*\*\s*\w+\s*\)\s*:\s*\w+\s*\()re"
                                 R"re(\s*\w+\s*,\s*"([^"]*)")re");
    std::regex const macro(R"re(\b[A-Z_]+_ACTION(?:_U)?\s*\(\s*(\w+)\s*,\s*"([^"]*)")re");
    std::map<std::string, std::string> nameOf;
    for (std::string const& source : sources)
        for (std::regex const* pattern : { &constructor, &macro })
            for (std::sregex_iterator it(source.begin(), source.end(), *pattern), end; it != end; ++it)
                nameOf.emplace((*it)[1].str(), (*it)[2].str());
    std::map<std::string, std::vector<std::string>> built;
    for (std::string const& source : sources)
    {
        std::set<std::string> contexts;
        for (std::sregex_iterator it(source.begin(), source.end(), context), end; it != end; ++it)
            contexts.insert((*it)[1].str());
        if (contexts.empty())
            continue;
        std::map<std::string, std::string> classOf;
        for (std::sregex_iterator it(source.begin(), source.end(), builder), end; it != end; ++it)
            classOf.emplace((*it)[1].str(), (*it)[2].str());
        for (std::sregex_iterator it(source.begin(), source.end(), creator), end; it != end; ++it)
        {
            if (!contexts.count((*it)[2].str()))
                continue;
            auto const clazz = classOf.find((*it)[3].str());
            auto const name = clazz == classOf.end() ? nameOf.end() : nameOf.find(clazz->second);
            built[(*it)[1].str()].push_back(name == nameOf.end() ? "?" : name->second);
        }
    }
    return built;
}

// The keys a file's contexts of one kind create: `creators["key"]` in a NamedObjectContext<kind>.
std::set<std::string> KeysIn(fs::path const& file, std::string const& kind)
{
    std::ifstream in(file);
    std::stringstream text;
    text << in.rdbuf();
    std::string const source = text.str();
    std::regex const context("class\\s+\\w+\\s*:\\s*public\\s+NamedObjectContext<" + kind + ">");
    std::regex const creator(R"re(creators\["([^"]+)"\])re");
    std::set<std::string> keys;
    if (!std::regex_search(source, context))
        return keys;
    for (std::sregex_iterator it(source.begin(), source.end(), creator), end; it != end; ++it)
        keys.insert((*it)[1].str());
    return keys;
}
}  // namespace

int main()
{
    fs::path const ai = fs::path(PLAYERBOTS_SOURCE_DIR) / "src" / "Ai";
    check(fs::is_directory(ai / "Class") && fs::is_directory(ai / "Base"), "the applied module's src/Ai is readable");
    std::set<std::string> const base = ActionsIn(ai / "Base", false);
    check(base.count("shoot") && base.count("use trinket"), "the base action context is read");

    using BrcRules::ClassId;
    std::map<ClassId, std::string> const folders = {
        { ClassId::Warrior, "Warrior" }, { ClassId::Paladin, "Paladin" }, { ClassId::Hunter, "Hunter" },
        { ClassId::Rogue, "Rogue" },     { ClassId::Priest, "Priest" },   { ClassId::DeathKnight, "Dk" },
        { ClassId::Shaman, "Shaman" },   { ClassId::Mage, "Mage" },       { ClassId::Warlock, "Warlock" },
        { ClassId::Druid, "Druid" }
    };
    std::set<std::string> everyClass = base;
    std::size_t shots = 0;
    std::size_t healerShots = 0;
    for (auto const& [playerClass, folder] : folders)
    {
        std::set<std::string> const own = ActionsIn(ai / "Class" / folder, true);
        check(!own.empty(), folder + "'s action context is read");
        everyClass.insert(own.begin(), own.end());
        for (char const* name : BrcRules::ChainShots(std::uint8_t(playerClass)))
        {
            check(own.count(name) || base.count(name), folder + " has no action \"" + name + "\"");
            ++shots;
        }
        // Patch 0116: what a healer hits it with is an attack of its own class, and a druid can leave its tree.
        for (char const* name : BrcRules::ChainHealerShots(std::uint8_t(playerClass)))
        {
            check(own.count(name), folder + " has no action \"" + name + "\"");
            ++healerShots;
        }
        check(playerClass != ClassId::Druid || own.count("cancel tree form"), "a druid has no way out of its tree");
    }
    check(healerShots >= 8, "four classes heal, and each has something to hit the chain with");
    // Death knight, shaman, paladin, warrior and rogue each shoot with something, so an emptied list fails here too.
    check(shots >= 5, "the chain shot lists are not empty");

    std::size_t held = 0;
    for (char const* name : BrcRules::ChainBurstNames())
    {
        check(everyClass.count(name), std::string("no class or base action \"") + name + "\"");
        ++held;
    }
    check(held > 0, "the held burst list is not empty");

    // Each held boost's actions carry its name, or the burst multiplier would never see them.
    std::map<std::string, std::vector<std::string>> const built = BuiltNames(SourcesIn(ai));
    check(built.count("icy veins") && built.at("icy veins") == std::vector<std::string>{ "icy veins" } &&
              built.count("death wish") && built.at("death wish") == std::vector<std::string>{ "death wish" },
          "the built names are read, a constructor's and a macro's");
    // Name by name: a held boost no action context builds, or one built under another name, fails here.
    for (char const* name : BrcRules::ChainBurstNames())
    {
        check(built.count(name) && !built.at(name).empty(), std::string("no action is built for \"") + name + "\"");
        for (std::string const& actual : built.at(name))
            check(actual == name, std::string("the action built for \"") + name + "\" is named \"" + actual + "\"");
    }

    // Patch 0126: the Army of the Dead is held by its name as well, so every action built for it must carry that name.
    check(built.count("army of the dead") &&
              built.at("army of the dead") == std::vector<std::string>{ "army of the dead" },
          "the Army of the Dead's action is not named so");

    // The strategy's triggers and actions are in the dungeon's contexts, and each action carries its key.
    fs::path const brc = ai / "Dungeon" / "BRC";
    std::set<std::string> const triggers = KeysIn(brc / "BRCTriggerContext.h", "Trigger");
    std::map<std::string, std::vector<std::string>> const builtTriggers = BuiltNames(SourcesIn(brc), "Trigger");
    std::set<std::string> const actions = KeysIn(brc / "BRCActionContext.h", "Action");
    std::ifstream strategyFile(brc / "BRCStrategy.cpp");
    std::stringstream strategyText;
    strategyText << strategyFile.rdbuf();
    std::string const strategy = strategyText.str();
    std::regex const node(R"re(TriggerNode\(\s*"([^"]+)"\s*,\s*\{\s*NextAction\(\s*"([^"]+)")re");
    std::size_t nodes = 0;
    for (std::sregex_iterator it(strategy.begin(), strategy.end(), node), end; it != end; ++it, ++nodes)
    {
        std::string const trigger = (*it)[1].str();
        std::string const action = (*it)[2].str();
        check(triggers.count(trigger), "no Blackrock Caverns trigger \"" + trigger + "\"");
        check(builtTriggers.count(trigger) && builtTriggers.at(trigger) == std::vector<std::string>{ trigger },
              "the Blackrock Caverns trigger \"" + trigger + "\" is not named so");
        check(actions.count(action), "no Blackrock Caverns action \"" + action + "\"");
        check(built.count(action) && built.at(action) == std::vector<std::string>{ action },
              "the Blackrock Caverns action \"" + action + "\" is not named so");
    }
    check(nodes >= 8 && triggers.count("brc chain ranged") && actions.count("brc chain ranged"),
          "the strategy's trigger nodes are read");
    // Patch 0104: the burst on a chain runs only if the strategy names it: below the attack on the chain, which picks
    // the target it fires at, and above every stock rotation.
    std::regex const burst(R"re(TriggerNode\(\s*"brc chain burst"\s*,\s*\{\s*NextAction\(\s*"brc chain burst"\s*,)re"
                           R"re(\s*ACTION_RAID \+ 1\))re");
    check(std::regex_search(strategy, burst), "the strategy fires \"brc chain burst\" just below the chain's attack");

    // Patch 0112: a bot leaves a kneeling zealot after its walk to a beam post and before any stock pick of a target.
    std::regex const zealot(R"re(TriggerNode\(\s*"brc leave zealot"\s*,\s*\{\s*NextAction\(\s*"brc leave zealot"\s*,)re"
                            R"re(\s*ACTION_RAID\)\s*\}\))re");
    check(std::regex_search(strategy, zealot), "the strategy fires \"brc leave zealot\" just below the beam posts");
    // Patch 0116: the strategy asks the healer, at the priority the escape priority test reads.
    check(triggers.count("brc chain healer") && actions.count("brc chain healer") &&
              strategy.find("new TriggerNode(\"brc chain healer\", { NextAction(\"brc chain healer\", ") !=
                  std::string::npos,
          "the strategy names \"brc chain healer\", and the dungeon's contexts build both");

    // Patch 0105: both ends of the beam's cast rule are registered: the listener that cuts one, and the multiplier that
    // holds the next.
    std::ifstream scriptsFile(brc / "BRCScripts.cpp");
    std::stringstream scriptsText;
    scriptsText << scriptsFile.rdbuf();
    std::string const scripts = scriptsText.str();
    auto const registered = [&scripts](std::string const& listener)
    {
        return std::regex_search(scripts, std::regex(R"(void AddSC_BlackrockCavernsBotScripts\(\)\s*\{[^}]*\bnew )" +
                                                     listener + R"(\(\);)"));
    };
    check(registered("BrcEvolutionSpellListenerScript"),
          "the listener that cuts casts in Corla's beams is registered");
    // Patch 0115: without these two no cast is cut for a defense, and its lines are never written.
    check(registered("BrcSkullcrackerDefenseListenerScript"), "the listener on The Skullcracker's blow is registered");
    check(registered("BrcFirstStepListenerScript"), "the listener that times a bot's first step is registered");
    // Patch 0116: its two listeners, by its own file's one entry.
    std::ifstream healerFile(brc / "BRCChainHealer.cpp");
    std::stringstream healerText;
    healerText << healerFile.rdbuf();
    std::regex const healerScripts(R"(void AddBrcChainHealerScripts\(\)\s*\{)"
                                   R"(\s*new BrcChainHealerSpellListenerScript\(\);)"
                                   R"(\s*new BrcChainHealerDamageListenerScript\(\);\s*\})");
    std::regex const added(R"(void AddSC_BlackrockCavernsBotScripts\(\)\s*\{[^}]*\bAddBrcChainHealerScripts\(\);)");
    check(std::regex_search(healerText.str(), healerScripts) && std::regex_search(scripts, added),
          "the listeners that cut, count and log for the chain's healer are registered");
    check(strategy.find("multipliers.push_back(new BrcBeamCastMultiplier(botAI));") != std::string::npos,
          "the strategy holds the casts of a relief on its way");

    std::cout << "brc action names: ok (" << shots << " chain shots, " << held << " held boosts, " << nodes
              << " trigger nodes)\n";
    return 0;
}
