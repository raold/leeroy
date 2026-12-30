// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// A stimulus's fixture dead before the boss it waits for was pulled reads like a boss who answers nobody. The pure
// parts of telling the two apart, for every dungeon's stimuli: who killed him, whether that was the boss or one of his,
// and the failure that names the killer. src/Runtime/DojoFixtureWatch.cpp reads the death from the world.

#ifndef MOD_DOJO_FIXTURE_DEATH_H
#define MOD_DOJO_FIXTURE_DEATH_H

#include <cstdint>
#include <string>
#include <vector>

namespace Dojo::Dungeon
{
// The killer's creature entry (0 for none, as after a fall), who had summoned that one (0 for nobody), the spell that
// struck the fixture last (0 for a swing) and when he was found dead, in ms of the stimulus.
struct FixtureDeath
{
    uint32_t by = 0;
    uint32_t summoner = 0;
    uint32_t spell = 0;
    uint64_t atMs = 0;
};
// By one of these creatures, or by one that any of them summoned: a boss's own names, whose kill is his fight begun.
bool KilledBy(FixtureDeath const& death, std::vector<uint32_t> const& his);
// By any other hand it is the stimulus's own fault, with no reading (PM, 2026-12-30):
// fixture_died by=<entry> spell=<id> at_ms=<ms>
std::string FixtureDied(FixtureDeath const& death);
}  // namespace Dojo::Dungeon

#endif
