// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTottHall.h"

namespace Dojo::Tott
{
std::string FormatHall(HallLine const& /*line*/) { return {}; }

std::optional<std::string> HallWatch::Read(bool /*fighting*/, std::map<uint32_t, bool> const& /*seen*/)
{
    return std::nullopt;
}
}  // namespace Dojo::Tott
