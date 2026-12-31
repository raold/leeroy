// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_DOJO_FIXTURE_WATCH_H
#define MOD_DOJO_FIXTURE_WATCH_H
#include "DojoFixtureDeath.h"
#include "ObjectGuid.h"
namespace Dojo
{
// Who kills the one human fixture (DojoHuman.h), from now on, with nothing kept from before; ObjectGuid::Empty ends it.
void WatchFixture(ObjectGuid guid);
// What was seen of his death, for a stimulus that finds him dead at `atMs` of its own clock.
Dungeon::FixtureDeath FixtureDeathAt(uint64 atMs);
}
void AddSC_dojo_fixture_watch();
#endif
