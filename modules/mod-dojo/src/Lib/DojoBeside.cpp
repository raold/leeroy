// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoBeside.h"

namespace Dojo::Beside
{
Plan const* PlanOf(std::string_view) { return nullptr; }
std::optional<Start> ParseStart(std::string const&) { return std::nullopt; }
std::vector<std::string> Watch::Read(uint32_t, bool, std::vector<Member> const&) { return { "stub" }; }
std::vector<std::string> Watch::Last(uint32_t) const { return { "stub" }; }
bool Watch::Done(uint32_t) const { return !metMs; }
}  // namespace Dojo::Beside
