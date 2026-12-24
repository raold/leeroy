// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "TestHarness.h"

#include <filesystem>
#include <fstream>
#include <iterator>
#include <map>
#include <set>
#include <string>

namespace
{
// pandaria's notice as it heads each file of alexkulya/pandaria_5.4.8 at e6b18fd2 (GPL-2.0, section 1), byte for byte:
// the six Stormstout Brewery files carry the same one.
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

std::string const Rules = "the points and rules of instance_stormstout_brewery.cpp, stormstout_brewery.h, "
    "boss_ook_ook.cpp, boss_hoptallus.cpp and boss_yanzhu_the_uncasked.cpp";

// Each file that holds pandaria's points or rules, and what it takes from them.
std::map<std::string, std::string> const Ported = {
    { LEEROY_SOURCE "/Lib/LeeroySbPolicy.h", Rules },
    { LEEROY_SOURCE "/Lib/LeeroySbPolicy.cpp", Rules },
    { LEEROY_SOURCE "/../tests/TestSbPolicy.cpp", Rules + ", and its world database's spawns" },
};

// Each file in the dungeon's folder and the pandaria files it comes from; an empty one is ours alone.
std::map<std::string, std::string> const Folder = {
    { "Boss.h", "" },
    { "Hoptallus.cpp", "boss_hoptallus.cpp" },
    { "Instance.cpp", "instance_stormstout_brewery.cpp, and Uncle Gao's waves of boss_yanzhu_the_uncasked.cpp" },
    { "OokOok.cpp", "boss_ook_ook.cpp" },
    { "StormstoutBrewery.h", "stormstout_brewery.h" },
    { "Trash.cpp", "stormstout_brewery.cpp, the hollerers of boss_ook_ook.cpp, and Uncle Gao and the alementals of "
        "boss_yanzhu_the_uncasked.cpp" },
    { "YanZhu.cpp", "boss_yanzhu_the_uncasked.cpp" },
};

std::string const FolderPath = LEEROY_SOURCE "/Dungeons/StormstoutBrewery/";

std::string Expected(std::string const& upstream)
{
    return Notice + "\n" + Ours + "// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: " + upstream +
        ".\n" + Thanks;
}
}

// Plan review §4: the policy files' regions and rules are pandaria's, so they keep its whole notice first, then say
// they are ours, where they come from, and where the notice's THANKS file is.
LEEROY_TEST(SbLicence_PortedFilesKeepTheUpstreamNotice)
{
    for (auto const& [path, upstream] : Ported)
    {
        std::string const expected = Expected(upstream);
        CHECK_EQ(Read(path).substr(0, expected.size()), expected);
    }

    for (auto const& [file, upstream] : Folder)
        if (!upstream.empty())
        {
            std::string const expected = Expected(upstream);
            CHECK_EQ(Read(FolderPath + file).substr(0, expected.size()), expected);
        }
}

// The boss base is ours: no pandaria notice in it.
LEEROY_TEST(SbLicence_OursCarryNoUpstreamNotice)
{
    for (auto const& [file, upstream] : Folder)
        if (upstream.empty())
        {
            std::string const text = Read(FolderPath + file);
            CHECK_EQ(text.substr(0, std::string(Ours).size()), std::string(Ours));
            CHECK(text.find("Pandaria 5.4.8 Project") == std::string::npos);
        }
}

// The map names every file in the folder, and between them they come from pandaria's instance, header, trash and three
// boss files.
LEEROY_TEST(SbLicence_FileMapNamesEverySource)
{
    std::set<std::string> files;
    if (std::filesystem::is_directory(FolderPath))
        for (auto const& entry : std::filesystem::directory_iterator(FolderPath))
            files.insert(entry.path().filename().string());

    std::set<std::string> mapped;
    std::string sources;
    for (auto const& [file, upstream] : Folder)
    {
        mapped.insert(file);
        sources += upstream + " ";
    }
    CHECK(files == mapped);

    for (char const* source : { "instance_stormstout_brewery.cpp", "stormstout_brewery.h", "stormstout_brewery.cpp",
        "boss_ook_ook.cpp", "boss_hoptallus.cpp", "boss_yanzhu_the_uncasked.cpp" })
        CHECK(sources.find(source) != std::string::npos);
}
