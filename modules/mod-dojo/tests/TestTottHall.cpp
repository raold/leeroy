// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Throne of the Tides observer's look at the hall before Ghur'sha (src/Lib/DojoTottHall.h).

#include "TestHarness.h"
#include "DojoTottHall.h"

#include <set>
#include <string>

using namespace Dojo::Tott;

namespace
{
std::set<uint32_t> All() { return { Id::HallSpawns.begin(), Id::HallSpawns.end() }; }

std::string HallOf(uint32_t pull, uint32_t alive, uint32_t dead, uint32_t absent, std::string const& living = "")
{
    return "dojo_tott_hall instance=77 pull=" + std::to_string(pull) + " alive=" + std::to_string(alive) +
           " dead=" + std::to_string(dead) + " absent=" + std::to_string(absent) + " living=" + living;
}
}

DOJO_TEST(TottHallTellsTheDeadFromTheLivingAndTheAbsent)
{
    CHECK_EQ(FormatHall({ 77, 1, {}, All() }), HallOf(1, 0, 10, 0));
    std::set<uint32_t> died = All();
    died.erase(5401150);
    died.erase(5401153);
    CHECK_EQ(FormatHall({ 77, 2, { 5401150, 5401141 }, died }), HallOf(2, 2, 7, 1, "5401141,5401150"));
    CHECK_EQ(FormatHall({ 77, 3, {}, {} }), HallOf(3, 0, 0, 10));  // nothing loaded, or no death seen: not ten dead
    died = All();
    died.insert(5401143);  // of the next group, behind the start
    CHECK_EQ(FormatHall({ 77, 1, { 5401143 }, died }), HallOf(1, 0, 10, 0));
}

DOJO_TEST(TottHallIsWrittenOnceAsEachPullBegins)
{
    HallWatch watch(77);
    CHECK(!watch.Read(false, All()));
    CHECK_EQ(watch.Read(true, { 5401140 }).value_or(""), HallOf(1, 1, 0, 9, "5401140"));
    CHECK(!watch.Read(true, All()));
    CHECK(!watch.Read(false, {}));
    CHECK_EQ(watch.Read(true, {}).value_or(""), HallOf(2, 0, 0, 10));
}

DOJO_TEST(TottHallCountsDeathsSinceABodyLeavesTheWorld)
{
    HallWatch watch(77);
    watch.Read(false, All());
    for (uint32_t const spawn : Id::HallSpawns)
        watch.Died(spawn);
    CHECK_EQ(watch.Read(true, {}).value_or(""), HallOf(1, 0, 10, 0));  // minutes later, no body left
}

DOJO_TEST(TottHallHoldsWhatIsGoneWithoutADeathForAbsent)
{
    HallWatch watch(77);
    watch.Died(5401140);
    watch.Died(5401143);  // of the next group
    watch.Read(false, { 5401141, 5401142 });
    CHECK_EQ(watch.Read(true, { 5401141 }).value_or(""), HallOf(1, 1, 1, 8, "5401141"));  // 5401142 went alive
}

DOJO_TEST(TottHallForgetsTheDeathOfAMobThatIsAliveAgain)
{
    HallWatch watch(77);
    watch.Died(5401140);
    watch.Died(5401141);
    watch.Read(false, { 5401140 });  // it respawned, between two pulls
    CHECK_EQ(watch.Read(true, {}).value_or(""), HallOf(1, 0, 1, 9));
    watch.Read(false, {});
    CHECK_EQ(watch.Read(true, { 5401141 }).value_or(""), HallOf(2, 1, 0, 9, "5401141"));
}

DOJO_TEST(TottHallKeepsItsDeathsWhenThePartyLeaves)
{
    HallWatch watch(77);
    watch.Died(5401140);
    CHECK(watch.Read(true, {}).has_value());
    watch.Left();
    watch.Died(5401141);
    CHECK_EQ(watch.Read(true, {}).value_or(""), HallOf(1, 0, 2, 8));  // the next party's first pull
}
