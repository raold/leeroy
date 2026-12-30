// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// A stimulus's fixture dead before the pull: its killer named, and whether it was the boss or one of his.

#include "DojoFixtureDeath.h"
#include "TestHarness.h"

#include <string>

using namespace Dojo::Dungeon;

DOJO_TEST(FixtureDeathNamesTheKillerItsLastBlowAndTheTime)
{
    CHECK_EQ(FixtureDied({ 40577, 0, 0, 14350 }), std::string("fixture_died by=40577 spell=0 at_ms=14350"));
    CHECK_EQ(FixtureDied({ 40584, 40577, 76590, 9 }), std::string("fixture_died by=40584 spell=76590 at_ms=9"));
    CHECK_EQ(FixtureDied({}), std::string("fixture_died by=0 spell=0 at_ms=0"));  // a fall: nobody
}

DOJO_TEST(FixtureDeathIsTheBossesByHisNamedCreaturesOrWhatTheySummoned)
{
    CHECK(KilledBy({ 39700, 0, 0, 1 }, { 39700, 40008 }));
    CHECK(KilledBy({ 40008, 0, 76031, 1 }, { 39700, 40008 }));
    CHECK(KilledBy({ 40784, 40008, 76085, 1 }, { 39700, 40008 }));   // one that a named one summoned
    CHECK(!KilledBy({ 40577, 0, 0, 1 }, { 39700, 40008 }));
    CHECK(!KilledBy({ 40784, 40577, 76085, 1 }, { 39700, 40008 }));  // one that somebody else summoned
    CHECK(!KilledBy({ 39700, 0, 0, 1 }, {}));
    CHECK(!KilledBy({}, { 39700, 0 }));  // nobody is never anybody's
}
