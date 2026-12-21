// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "TestHarness.h"

#include <filesystem>
#include <fstream>
#include <iterator>
#include <regex>
#include <set>
#include <sstream>
#include <string>

// The script names Throne of the Tides' rows give its creatures, objects, triggers, spells and instance: our sources
// register each of them, and nothing else.
LEEROY_TEST(TottScripts_RegisterEveryNameTheRowsUse)
{
    std::set<std::string> const rows = {
        "at_tott_commander_ulthok_summon", "at_tott_first_invader_event", "at_tott_lady_nazjar_gauntlet",
        "at_tott_neptulon_intro", "at_tott_tentacle_knockback",
        "boss_commander_ulthok", "boss_lady_nazjar", "boss_mindbender_ghursha", "boss_ozumat",
        "go_tott_defense_system",
        "instance_throne_of_the_tides",
        "npc_nazjar_nazjar_honor_guard", "npc_nazjar_nazjar_tempest_witch", "npc_ozumat_neptulon",
        "npc_ozumat_unyielding_behemoth", "npc_ozumat_vicious_mindlasher", "npc_tott_erunak_stonespeaker",
        "npc_tott_lady_nazjar",
        "spell_ozumat_blight_of_ozumat", "spell_ozumat_charge_to_window", "spell_ozumat_jump_to_ground",
        "spell_ozumat_purify", "spell_ozumat_shadow_blast", "spell_ozumat_shadow_blast_missile",
        "spell_tott_shock_defense", "spell_tott_shock_defense_script", "spell_tott_trigger_murloc",
        "spell_tott_ulthok_intro_visual_impact", "spell_ulthok_dark_fissure",
    };

    // A registration names its script either as the type it registers or as a string handed to its base. Macro
    // definitions only name their parameters.
    std::regex const registered(R"re(Register\w*\(\s*(\w+)|Script\("(\w+)"\))re");
    std::set<std::string> found;
    std::filesystem::path const folder(LEEROY_SOURCE "/Dungeons/ThroneOfTheTides");
    for (auto const& entry : std::filesystem::directory_iterator(folder))
    {
        std::ifstream in(entry.path());
        for (std::string line; std::getline(in, line);)
        {
            if (line.rfind("#", 0) == 0)
                continue;

            for (std::sregex_iterator it(line.begin(), line.end(), registered), end; it != end; ++it)
                found.insert((*it)[1].matched ? (*it)[1].str() : (*it)[2].str());
        }
    }
    CHECK(!found.empty());

    std::string missing, extra;
    for (std::string const& name : rows)
        if (!found.count(name))
            missing += name + " ";
    for (std::string const& name : found)
        if (!rows.count(name))
            extra += name + " ";
    CHECK_EQ(missing, std::string());
    CHECK_EQ(extra, std::string());
}

// The loader calls the dungeon's entry point, and it calls each file's Register function: a file it misses would leave
// every script in it unregistered, which no build notices.
LEEROY_TEST(TottScripts_TheLoaderReachesEveryFile)
{
    auto const read = [](std::filesystem::path const& path)
    {
        std::ifstream file(path);
        return std::string{std::istreambuf_iterator<char>(file), {}};
    };

    std::string const loader = read(LEEROY_SOURCE "/mod_leeroy_loader.cpp");
    auto const body = loader.find("void Addmod_leeroyScripts()");
    CHECK(loader.find("void AddSC_leeroy_throne_of_the_tides();") < body);
    CHECK(body != std::string::npos && loader.find("    AddSC_leeroy_throne_of_the_tides();", body) != std::string::npos);

    std::regex const defined(R"re(^void (Register\w+)\(\)$)re");
    std::regex const called(R"re(^    Leeroy::Tott::(Register\w+)\(\);$)re");
    std::set<std::string> definitions, calls;
    std::filesystem::path const folder(LEEROY_SOURCE "/Dungeons/ThroneOfTheTides");
    for (auto const& entry : std::filesystem::directory_iterator(folder))
    {
        std::string const text = read(entry.path());
        auto const entryPoint = text.find("void AddSC_leeroy_throne_of_the_tides()\n{\n");
        std::istringstream lines(text);
        std::size_t offset = 0;
        for (std::string line; std::getline(lines, line); offset += line.size() + 1)
        {
            std::smatch match;
            if (std::regex_match(line, match, defined))
                definitions.insert(match[1].str());
            else if (entryPoint != std::string::npos && offset > entryPoint && std::regex_match(line, match, called))
                calls.insert(match[1].str());
        }
    }
    CHECK_EQ(definitions.size(), std::size_t(6));
    CHECK(calls == definitions);
}
