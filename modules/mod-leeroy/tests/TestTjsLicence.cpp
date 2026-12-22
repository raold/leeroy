// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "TestHarness.h"

#include <filesystem>
#include <fstream>
#include <iterator>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <string>

namespace
{
// pandaria's notice as it heads each file we ported (GPL-2.0, section 1), byte for byte: every TJS file of
// alexkulya/pandaria_5.4.8 at e6b18fd2 carries the same one.
std::string const Notice =
    "/*\n"
    "* This file is part of the Pandaria 5.4.8 Project. See THANKS file for Copyright information\n"
    "*\n"
    "* This program is free software; you can redistribute it and/or modify it\n"
    "* under the terms of the GNU General Public License as published by the\n"
    "* Free Software Foundation; either version 2 of the License, or (at your\n"
    "* option) any later version.\n"
    "*\n"
    "* This program is distributed in the hope that it will be useful, but WITHOUT\n"
    "* ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or\n"
    "* FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for\n"
    "* more details.\n"
    "*\n"
    "* You should have received a copy of the GNU General Public License along\n"
    "* with this program. If not, see <http://www.gnu.org/licenses/>.\n"
    "*/\n";

char const* const Ours = "// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.\n";

char const* const Thanks = "// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.\n";

std::string Read(std::string const& path)
{
    std::ifstream in(path);
    return std::string{std::istreambuf_iterator<char>(in), {}};
}

std::string ReadTjs(std::string const& file)
{
    return Read(std::string(LEEROY_SOURCE "/Dungeons/TempleOfTheJadeSerpent/") + file);
}

// Each of our files and the pandaria files it comes from; an empty list means it is ours alone.
std::map<std::string, std::string> const Ported = {
    { "Boss.h", "" },
    { "Instance.cpp", "instance_temple_of_the_jade_serpent.cpp" },
    { "Liu.cpp", "boss_liu_flameheart.cpp" },
    { "Lorewalker.cpp", "boss_lorewalker_stonestep.cpp" },
    { "ShaOfDoubt.cpp", "boss_sha_of_doubt.cpp" },
    { "TempleOfTheJadeSerpent.h", "temple_of_the_jade_serpent.h" },
    { "Trash.cpp", "boss_liu_flameheart.cpp and boss_lorewalker_stonestep.cpp" },
    { "WiseMari.cpp", "boss_wise_mari.cpp" },
};
}

// M8: each ported file keeps pandaria's whole notice first, then says it is ours, where it comes from, and where the
// notice's THANKS file is.
LEEROY_TEST(TjsLicence_PortedFilesKeepTheUpstreamNotice)
{
    for (auto const& [file, upstream] : Ported)
    {
        if (upstream.empty())
            continue;

        std::string const text = ReadTjs(file);
        std::string const expected = Notice + "\n" + Ours +
            "// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: " + upstream + ".\n" + Thanks;
        CHECK_EQ(text.substr(0, expected.size()), expected);
    }
}

// The boss base is ours: no pandaria notice in it.
LEEROY_TEST(TjsLicence_OursCarryNoUpstreamNotice)
{
    for (auto const& [file, upstream] : Ported)
    {
        if (!upstream.empty())
            continue;

        std::string const text = ReadTjs(file);
        CHECK_EQ(text.substr(0, std::string(Ours).size()), std::string(Ours));
        CHECK(text.find("Pandaria 5.4.8 Project") == std::string::npos);
    }
}

// M8: the map names every file in the folder, and between them our files come from all six of pandaria's.
LEEROY_TEST(TjsLicence_FileMapNamesEverySource)
{
    std::set<std::string> files;
    for (auto const& entry : std::filesystem::directory_iterator(LEEROY_SOURCE "/Dungeons/TempleOfTheJadeSerpent"))
        files.insert(entry.path().filename().string());

    std::set<std::string> mapped;
    for (auto const& [file, upstream] : Ported)
        mapped.insert(file);
    CHECK(files == mapped);

    std::string sources;
    for (auto const& [file, upstream] : Ported)
        sources += upstream + " ";
    for (char const* source : { "instance_temple_of_the_jade_serpent.cpp", "temple_of_the_jade_serpent.h",
        "boss_wise_mari.cpp", "boss_lorewalker_stonestep.cpp", "boss_liu_flameheart.cpp", "boss_sha_of_doubt.cpp" })
        CHECK(sources.find(source) != std::string::npos);
}

// M8: the pure header holds only our own rules and constants. pandaria's positions and spell sets stay in the ported
// files: no coordinate literal, no spell-sized id, no Position, outside the comments.
LEEROY_TEST(TjsLicence_PureHeaderHasNoDerivedTables)
{
    std::string const header = Read(LEEROY_SOURCE "/Lib/LeeroyTjsPolicy.h");
    CHECK(!header.empty());

    std::string code;
    std::regex const comment(R"re(//.*)re");
    std::istringstream lines(header);
    for (std::string line; std::getline(lines, line);)
        code += std::regex_replace(line, comment, "") + "\n";

    CHECK(code.find("Position") == std::string::npos);
    CHECK(!std::regex_search(code, std::regex(R"re(\b\d{3,4}\.\d+f\b)re")));
    CHECK(!std::regex_search(code, std::regex(R"re(\b\d{6}\b)re")));
}
