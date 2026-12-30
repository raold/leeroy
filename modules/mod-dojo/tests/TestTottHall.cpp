// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Throne of the Tides observer's look at the hall before Ghur'sha (src/Lib/DojoTottHall.h).

#include "TestHarness.h"
#include "DojoTottHall.h"

#include <map>
#include <string>

using namespace Dojo::Tott;

namespace
{
std::map<uint32_t, bool> All(bool alive)
{
    std::map<uint32_t, bool> seen;
    for (uint32_t const spawn : Id::HallSpawns)
        seen[spawn] = alive;
    return seen;
}
}

DOJO_TEST(TottHallTellsTheDeadFromTheLivingAndTheAbsent)
{
    CHECK_EQ(FormatHall({ 77, 1, All(false) }),
             std::string("dojo_tott_hall instance=77 pull=1 alive=0 dead=10 absent=0 living="));
    std::map<uint32_t, bool> some = All(false);
    some[5401150] = true;
    some[5401141] = true;
    some.erase(5401153);
    CHECK_EQ(FormatHall({ 77, 2, some }),
             std::string("dojo_tott_hall instance=77 pull=2 alive=2 dead=7 absent=1 living=5401141,5401150"));
    CHECK_EQ(FormatHall({ 77, 3, {} }),  // nothing loaded, or nothing left to find: not ten dead
             std::string("dojo_tott_hall instance=77 pull=3 alive=0 dead=0 absent=10 living="));
    std::map<uint32_t, bool> other = All(false);
    other[5401143] = true;  // of the next group, behind the start
    CHECK_EQ(FormatHall({ 77, 1, other }),
             std::string("dojo_tott_hall instance=77 pull=1 alive=0 dead=10 absent=0 living="));
}

DOJO_TEST(TottHallIsWrittenOnceAsEachPullBegins)
{
    HallWatch watch(77);
    CHECK(!watch.Read(false, All(true)));
    CHECK_EQ(watch.Read(true, All(false)).value_or(""),
             std::string("dojo_tott_hall instance=77 pull=1 alive=0 dead=10 absent=0 living="));
    CHECK(!watch.Read(true, All(true)));
    CHECK(!watch.Read(false, {}));
    CHECK_EQ(watch.Read(true, {}).value_or(""),
             std::string("dojo_tott_hall instance=77 pull=2 alive=0 dead=0 absent=10 living="));
}
