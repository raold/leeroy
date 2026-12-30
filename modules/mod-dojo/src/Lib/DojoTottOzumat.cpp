// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoTottOzumat.h"

namespace Dojo::Tott
{
std::string FormatHurt(HurtLine const&) { return {}; }
std::string FormatSapper(SapperLine const&) { return {}; }
std::string FormatBeast(BeastLine const&) { return {}; }
std::string FormatPuddle(uint32_t, uint32_t, uint64_t, uint32_t) { return {}; }

std::vector<std::string> OzumatWatch::Read(bool, OzumatNow const&, uint64_t) { return {}; }
void OzumatWatch::Struck(uint64_t, uint64_t, uint32_t, uint64_t) { }
void OzumatWatch::Hurt(uint64_t, uint64_t, uint32_t, uint32_t, uint32_t, uint64_t) { }
std::vector<std::string> OzumatWatch::Died(uint64_t, uint32_t, uint64_t) { return {}; }
std::vector<std::string> OzumatWatch::Close(uint64_t) { return {}; }
std::vector<std::string> OzumatWatch::End(uint64_t) { return {}; }
}  // namespace Dojo::Tott
