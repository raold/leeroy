// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "TestHarness.h"

#include <fstream>
#include <iterator>
#include <string>
#include <tuple>

namespace
{
// The Cataclysm Preservation Project's notice as it heads each file we ported (GPL-2.0, section 1). Its Throne of the
// Tides files carry it in two layouts, and each keeps its own.
std::string Notice(char const* margin)
{
    std::string const m = margin;
    return "/*\n" +
        m + "* This file is part of the TrinityCore Project. See AUTHORS file for Copyright information\n" +
        m + "*\n" +
        m + "* This program is free software; you can redistribute it and/or modify it\n" +
        m + "* under the terms of the GNU General Public License as published by the\n" +
        m + "* Free Software Foundation; either version 2 of the License, or (at your\n" +
        m + "* option) any later version.\n" +
        m + "*\n" +
        m + "* This program is distributed in the hope that it will be useful, but WITHOUT\n" +
        m + "* ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or\n" +
        m + "* FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for\n" +
        m + "* more details.\n" +
        m + "*\n" +
        m + "* You should have received a copy of the GNU General Public License along\n" +
        m + "* with this program. If not, see <http://www.gnu.org/licenses/>.\n" +
        m + "*/\n";
}

std::string Read(char const* file)
{
    std::ifstream in(std::string(LEEROY_SOURCE "/Dungeons/ThroneOfTheTides/") + file);
    return std::string{std::istreambuf_iterator<char>(in), {}};
}

char const* const Ours = "// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.\n";
}

// Each ported file keeps CPP's whole notice first, then says it is ours and what changed.
LEEROY_TEST(TottLicence_PortedFilesKeepTheUpstreamNotice)
{
    std::tuple<char const*, char const*, char const*> const ported[] = {
        { "Instance.cpp", "instance_throne_of_the_tides.cpp", " " },
        { "Nazjar.cpp", "boss_lady_nazjar.cpp", "" },
        { "Ozumat.cpp", "boss_ozumat.cpp", "" },
        { "ThroneOfTheTides.h", "throne_of_the_tides.h", " " },
        { "Trash.cpp", "throne_of_the_tides.cpp", "" },
        { "Ulthok.cpp", "boss_commander_ulthok.cpp", "" },
    };
    for (auto const& [file, upstream, margin] : ported)
    {
        std::string const text = Read(file);
        std::string const expected = Notice(margin) + "\n" + Ours +
            "// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's " + upstream + ".\n";
        CHECK_EQ(text.substr(0, expected.size()), expected);
    }
}

// Erunak and Ghur'sha have no script upstream: their fight is ours, and so is the shared boss base.
LEEROY_TEST(TottLicence_ErunakIsOurs)
{
    for (char const* file : { "ErunakGhursha.cpp", "Boss.h" })
    {
        std::string const text = Read(file);
        CHECK_EQ(text.substr(0, std::string(Ours).size()), std::string(Ours));
        CHECK(text.find("TrinityCore") == std::string::npos);
        CHECK(text.find("Cataclysm Preservation Project") == std::string::npos);
    }
}
