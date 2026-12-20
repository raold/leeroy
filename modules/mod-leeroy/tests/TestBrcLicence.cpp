// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "TestHarness.h"

#include <fstream>
#include <iterator>
#include <string>
#include <utility>

namespace
{
// The Cataclysm Preservation Project's notice, as it heads every file we ported (GPL-2.0, section 1).
char const* const UpstreamNotice =
    "/*\n"
    " * This file is part of the TrinityCore Project. See AUTHORS file for Copyright information\n"
    " *\n"
    " * This program is free software; you can redistribute it and/or modify it\n"
    " * under the terms of the GNU General Public License as published by the\n"
    " * Free Software Foundation; either version 2 of the License, or (at your\n"
    " * option) any later version.\n"
    " *\n"
    " * This program is distributed in the hope that it will be useful, but WITHOUT\n"
    " * ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or\n"
    " * FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for\n"
    " * more details.\n"
    " *\n"
    " * You should have received a copy of the GNU General Public License along\n"
    " * with this program. If not, see <http://www.gnu.org/licenses/>.\n"
    " */\n";
}

// Each ported file keeps CPP's whole notice first, then says it is ours and what changed.
LEEROY_TEST(BrcLicence_PortedFilesKeepTheUpstreamNotice)
{
    std::pair<char const*, char const*> const ported[] = {
        { "Beauty.cpp", "boss_beauty.cpp" },
        { "BlackrockCaverns.h", "blackrock_caverns.h" },
        { "Corla.cpp", "boss_corla_herald_of_twilight.cpp" },
        { "Instance.cpp", "instance_blackrock_caverns.cpp" },
        { "Karsh.cpp", "boss_karsh_steelbender.cpp" },
        { "Obsidius.cpp", "boss_ascendant_lord_obsidius.cpp" },
        { "Romogg.cpp", "boss_romogg_bonecrusher.cpp" },
        { "Trash.cpp", "blackrock_caverns.cpp" },
    };
    for (auto const& [file, upstream] : ported)
    {
        std::ifstream in(std::string(LEEROY_SOURCE "/Dungeons/BlackrockCaverns/") + file);
        std::string const text{std::istreambuf_iterator<char>(in), {}};
        std::string const ours = std::string(UpstreamNotice) + "\n"
            "// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.\n"
            "// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's " + upstream + ".\n";
        CHECK_EQ(text.substr(0, ours.size()), ours);
    }
}
