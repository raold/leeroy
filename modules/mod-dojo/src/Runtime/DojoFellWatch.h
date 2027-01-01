// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_DOJO_FELL_WATCH_H
#define MOD_DOJO_FELL_WATCH_H
#include <cstdint>
#include <string>
// The fall line of every five-man run, and `dojo killat start <name> <x> <y> <z>`.
void AddSC_dojo_fell();
namespace Dojo::Fell
{
// What `dojo killat start` does, for `dojo patrolrez`. Empty: started; otherwise why not.
std::string StartKillAt(uint32_t instance, std::string const& name, float x, float y, float z);
}  // namespace Dojo::Fell
#endif
