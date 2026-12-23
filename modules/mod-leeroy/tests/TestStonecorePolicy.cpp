// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyStonecorePolicy.h"
#include "TestHarness.h"

#include <chrono>
#include <cstdint>
#include <sstream>
#include <string>
#include <vector>

using namespace Leeroy::Stonecore;

namespace
{
// The core's persistent data, as InstanceScript keeps it (InstanceScript.h: a store past the count is refused, a read
// past it is 0), writes it (each number and a space) and reads it back (as many numbers as the count).
struct CoreSave
{
    std::vector<std::uint32_t> data;

    void SetPersistentDataCount(std::uint32_t count) { data.resize(count); }
    std::uint32_t GetPersistentData(std::uint32_t index) const { return index < data.size() ? data[index] : 0; }

    void StorePersistentData(std::uint32_t index, std::uint32_t value)
    {
        if (index < data.size())
            data[index] = value;
    }

    std::string Write() const
    {
        std::ostringstream out;
        for (std::uint32_t value : data)
            out << value << ' ';
        return out.str();
    }

    void Read(std::string const& text)
    {
        std::istringstream in(text);
        for (std::uint32_t& value : data)
            in >> value;
    }
};
}

LEEROY_TEST(StonecorePolicy_EncounterLine)
{
    CHECK_EQ(EncounterLine("azil", "wipe", 61000, 2, 3),
        std::string("sc_encounter boss=azil event=wipe ms=61000 alive=2 deaths=3"));
}

// CPP lets Slabhide's trigger run before Corborus's: Slabhide then lands with Corborus still behind his rock door, and
// the event index never comes back to Corborus's intro, which nothing else starts (finding 4). Ours ignores Slabhide's
// trigger until Corborus's intro has run, or Corborus is dead some other way; and each intro runs once.
LEEROY_TEST(StonecorePolicy_SlabhideIntroWaitsForCorborus)
{
    CHECK(!SlabhideIntroAllowed(EventIndex::None, false));
    CHECK(SlabhideIntroAllowed(EventIndex::CorborusIntro, false));
    CHECK(SlabhideIntroAllowed(EventIndex::CorborusIntro, true));
    CHECK(SlabhideIntroAllowed(EventIndex::None, true));
    CHECK(!SlabhideIntroAllowed(EventIndex::SlabhideIntro, false));
    CHECK(!SlabhideIntroAllowed(EventIndex::SlabhideIntro, true));

    CHECK(CorborusIntroAllowed(EventIndex::None));
    CHECK(!CorborusIntroAllowed(EventIndex::CorborusIntro));
    CHECK(!CorborusIntroAllowed(EventIndex::SlabhideIntro));
}

// A restart loses the instance's 30-second respawn timer, and its boss states load with a lost fight as not started:
// the first player in brings back one Corborus and one Slabhide, each where its intro left it, and nothing brings a
// second while one is in the world or once it is dead.
LEEROY_TEST(StonecorePolicy_OneBossAfterRestartDuringRespawn)
{
    CHECK(SummonBoss(false, false));
    CHECK(!SummonBoss(false, true));
    CHECK(!SummonBoss(true, false));
    CHECK(!SummonBoss(true, true));
    CHECK(FailRespawn == std::chrono::seconds(30));

    CHECK(BossSpot(EventIndex::None, EventIndex::CorborusIntro) == Spot::Spawn);
    CHECK(BossSpot(EventIndex::CorborusIntro, EventIndex::CorborusIntro) == Spot::Respawn);
    CHECK(BossSpot(EventIndex::SlabhideIntro, EventIndex::CorborusIntro) == Spot::Respawn);
    CHECK(BossSpot(EventIndex::None, EventIndex::SlabhideIntro) == Spot::Spawn);
    CHECK(BossSpot(EventIndex::CorborusIntro, EventIndex::SlabhideIntro) == Spot::Spawn);
    CHECK(BossSpot(EventIndex::SlabhideIntro, EventIndex::SlabhideIntro) == Spot::Respawn);
}

// The instance's save, written and read back the way the core does: the event index comes back as it went in, and a
// number that is no index reads as none.
LEEROY_TEST(StonecorePolicy_SaveDataRoundTrips)
{
    for (EventIndex index : { EventIndex::None, EventIndex::CorborusIntro, EventIndex::SlabhideIntro })
    {
        CoreSave before;
        DeclareSave(before);
        SaveEventIndex(before, index);

        CoreSave after;
        DeclareSave(after);
        after.Read(before.Write());
        CHECK(SavedEventIndex(after) == index);
    }

    CoreSave save;
    DeclareSave(save);
    SaveEventIndex(save, EventIndex::SlabhideIntro);
    CHECK_EQ(save.Write(), std::string("2 "));

    CoreSave garbled;
    DeclareSave(garbled);
    garbled.Read("7 ");
    CHECK(SavedEventIndex(garbled) == EventIndex::None);

    // A store that has not declared its count keeps nothing.
    CoreSave undeclared;
    SaveEventIndex(undeclared, EventIndex::CorborusIntro);
    CHECK(SavedEventIndex(undeclared) == EventIndex::None);
}

// The intro sends away Millhouse and every member of his two formations, wherever they stand: the test is by entry and
// formation, never by distance, so a member that ran or was pulled off still goes, and a creature beside them that is
// in neither formation stays.
LEEROY_TEST(StonecorePolicy_IntroWithMillhouseAnywhere)
{
    CHECK(MillhouseEntry == 43391u);
    CHECK(MillhouseTrashFormation == 5403002u);
    CHECK(MillhouseLastGroupFormation == 5403075u);

    CHECK(IsEventMember(MillhouseEntry, 0));
    CHECK(IsEventMember(MillhouseEntry, MillhouseTrashFormation));
    CHECK(IsEventMember(43430, MillhouseTrashFormation));
    CHECK(IsEventMember(43537, MillhouseLastGroupFormation));
    CHECK(!IsEventMember(43430, 0));
    CHECK(!IsEventMember(43430, 5403010));
    CHECK(!IsEventMember(42428, 5403076));
}

// Once the intro has run, the event's members stay down: one created again after a restart or a respawn goes the same
// way, and the respawn its despawn gives is at least a week, never the rows' two hours.
LEEROY_TEST(StonecorePolicy_EventMembersStayDownAfterIntro)
{
    CHECK(!EventMemberStaysDown(EventIndex::None));
    CHECK(EventMemberStaysDown(EventIndex::CorborusIntro));
    CHECK(EventMemberStaysDown(EventIndex::SlabhideIntro));

    CHECK(EventDespawnRespawn >= std::chrono::hours(24 * 7));
    CHECK(EventDespawnRespawn != std::chrono::seconds(7200));
    CHECK(EventDespawnDelay == std::chrono::milliseconds(3000));
}

// The teleporter pair (Q5) answers only once Slabhide is dead: each trigger sends a player to the spot in front of the
// other teleporter, and any other trigger goes nowhere.
LEEROY_TEST(StonecorePolicy_TeleportersOnlyAfterSlabhide)
{
    CHECK(!TeleporterArrival(30002, false));
    CHECK(!TeleporterArrival(30003, false));
    CHECK(!TeleporterArrival(6070, true));

    auto const toSlabhide = TeleporterArrival(30002, true);
    auto const toEntrance = TeleporterArrival(30003, true);
    CHECK(toSlabhide && toEntrance);
    if (toSlabhide && toEntrance)
    {
        CHECK(toSlabhide->x == 1310.539f && toSlabhide->y == 1230.38f && toSlabhide->z == 247.286f);
        CHECK(toSlabhide->o == 4.311f);
        CHECK(toEntrance->x == 860.858f && toEntrance->y == 999.752f && toEntrance->z == 317.399f);
        CHECK(toEntrance->o == 0.0f);
    }
}
