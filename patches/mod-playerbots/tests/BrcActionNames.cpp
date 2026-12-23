// Patch 0098: every name Blackrock Caverns' Rom'ogg rules ask playerbots for is an action that playerbots has. A chain
// shot must be in its own class's action context or the base one; a held boost in any. Read from the applied module's
// source, so an upstream rename fails here instead of silently doing nothing.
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
    }
    // Death knight, shaman, paladin, warrior and rogue each shoot with something, so an emptied list fails here too.
    check(shots >= 5, "the chain shot lists are not empty");

    std::size_t held = 0;
    for (char const* name : BrcRules::ChainBurstNames())
    {
        check(everyClass.count(name), std::string("no class or base action \"") + name + "\"");
        ++held;
    }
    check(held > 0, "the held burst list is not empty");

    std::cout << "brc action names: ok (" << shots << " chain shots, " << held << " held boosts)\n";
    return 0;
}
