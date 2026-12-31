// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_DOJO_STONECORE_OBSERVER_H
#define MOD_DOJO_STONECORE_OBSERVER_H
#include <cstdint>
#include <optional>
void AddSC_dojo_stonecore();
namespace Dojo::Stonecore
{
// azil_evades so far in an instance's open run, for the stimuli S8 and S9; nothing without one. Only the training
// build's offline acceptance, which has the stimuli, defines it.
std::optional<uint32_t> AzilEvadesSoFar(uint32_t instance);
}
#endif
