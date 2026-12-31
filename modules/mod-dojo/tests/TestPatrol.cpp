// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoPatrol.h"
#include "TestHarness.h"

#include <cmath>
#include <optional>
#include <string>
#include <vector>

using namespace Dojo::Patrol;

namespace
{
// Rom'ogg's round, as installed: 4 yd/s, a stop of 10 s and one of 25 s, 87 s in all.
std::vector<Node> const Round{
    { { 214.854f, 949.078f, 191.134f }, 0 },     { { 204.109f, 943.101f, 190.930f }, 0 },
    { { 205.149f, 933.491f, 190.983f }, 0 },     { { 208.394f, 918.686f, 190.866f }, 0 },
    { { 218.372f, 911.096f, 191.022f }, 0 },     { { 234.236f, 909.460f, 191.006f }, 0 },
    { { 244.660f, 906.797f, 191.005f }, 0 },     { { 259.266f, 911.854f, 191.052f }, 10000 },
    { { 240.503f, 907.260f, 190.938f }, 0 },     { { 230.382f, 910.533f, 191.055f }, 0 },
    { { 213.300f, 913.290f, 190.952f }, 0 },     { { 206.092f, 928.054f, 190.967f }, 0 },
    { { 206.747f, 939.877f, 190.995f }, 0 },     { { 210.877f, 947.825f, 191.055f }, 0 },
    { { 219.627f, 949.323f, 191.210f }, 0 },     { { 228.863f, 949.438f, 192.718f }, 25000 },
};
constexpr double Speed = 4.0;

bool Close(std::optional<double> got, double wanted, double by = 0.1)
{
    return got && std::fabs(*got - wanted) <= by;
}

std::optional<double> From(std::size_t node, char const* name)
{
    return SecondsAway(Round, Round[node].at, node, Speed, Find(name)->spot, DiscYd);
}

// A party still on its way in: not all five are there.
Now Coming(uint64_t ms)
{
    Now now;
    now.ms = ms;
    now.anybody = now.bossAlive = true;
    return now;
}

// All five there and well, the run on.
Now Well(uint64_t ms)
{
    Now now = Coming(ms);
    now.party = now.allAlive = now.member = now.runOn = true;
    return now;
}

Now Gathered(uint64_t ms, double away)
{
    Now now = Well(ms);
    now.roomClear = now.gathered = true;
    now.away = away;
    return now;
}

// Up to the blow: all well at 0, gathered and struck at 1000, dead at 2000.
Drive Struck(char const* name, double away)
{
    Drive drive(*Find(name));
    drive.See(Well(0));
    drive.See(Gathered(1000, away));
    Now now = Gathered(2000, away);
    now.killed = true;
    now.allAlive = now.member = false;
    drive.See(now);
    return drive;
}
}  // namespace

// The numbers are a separate calculation's, in steps of 0.01 yd.
DOJO_TEST(PatrolSecondsAwayFollowsHisRound)
{
    CHECK(Close(From(5, "R1"), 23.57));
    CHECK(Close(From(13, "R1"), 36.24));
    CHECK(Close(From(3, "R2"), 39.58));
    CHECK(Close(From(12, "R3"), 39.86));
    CHECK(Close(From(11, "R4"), 49.24));
    CHECK(Close(From(1, "H"), 3.21));
}

DOJO_TEST(PatrolSecondsAwayCountsAStopOnTheWayAndNotTheOneHeIsIn)
{
    CHECK(Close(From(6, "R1"), 20.89));   // the 10 s at the next node are on the way
    CHECK(Close(From(7, "R1"), 7.02));    // he stands there now: how long he has stood is not known
    CHECK(Close(From(15, "R4"), 14.48));  // so with the 25 s stop
}

DOJO_TEST(PatrolSecondsAwayStartsWhereHeStands)
{
    Spot const half{ (Round[11].at.x + Round[12].at.x) / 2, (Round[11].at.y + Round[12].at.y) / 2, Round[11].at.z };
    CHECK(Close(SecondsAway(Round, half, 11, Speed, Find("R4")->spot, DiscYd), 49.24 - 11.84 / 2 / Speed));
}

DOJO_TEST(PatrolSecondsAwayIsZeroNearTheSpotAndNoneIfHeNeverComes)
{
    CHECK(Close(From(3, "R1"), 0.0, 0.0));
    CHECK(!SecondsAway(Round, Round[0].at, 0, Speed, { 0.0f, 0.0f, 0.0f }, DiscYd));
    CHECK(!SecondsAway({}, Round[0].at, 0, Speed, Round[0].at, DiscYd));
    CHECK(!SecondsAway(Round, Round[0].at, 16, Speed, Round[4].at, DiscYd));  // no node of his round
    CHECK(!SecondsAway(Round, Round[0].at, 0, 0.0, Round[4].at, DiscYd));
}

DOJO_TEST(PatrolPathYdTakesTheWholeClosedRound)
{
    CHECK(Close(PathYd(Round, Find("R4")->spot), 4.87, 0.01));
    CHECK(Close(PathYd(Round, Find("R3")->spot), 16.91, 0.01));
    CHECK(Close(PathYd(Round, WaitAt), 32.84, 0.01));
    std::vector<Node> const square{ { { 0.0f, 0.0f, 0.0f }, 0 }, { { 10.0f, 0.0f, 0.0f }, 0 },
                                    { { 10.0f, 10.0f, 0.0f }, 0 }, { { 0.0f, 10.0f, 0.0f }, 0 } };
    CHECK(Close(PathYd(square, { 0.0f, 5.0f, 0.0f }), 0.0, 0.001));  // from the last node back to the first
    CHECK(Close(PathYd(square, { 5.0f, 4.0f, 3.0f }), 5.0, 0.001));
    CHECK(!PathYd({}, WaitAt));
}

DOJO_TEST(PatrolWaitsOutsideHisDiscAndEveryBodyLiesInside)
{
    CHECK(*PathYd(Round, WaitAt) > DiscYd + 5.0);
    for (char const* name : { "H", "R1", "R2", "R3", "R4" })
        CHECK(*PathYd(Round, Find(name)->spot) < DiscYd);
    CHECK(!Find("R5"));
    CHECK(!Find(""));
}

// The packs on the entrance's side of his round, taken away before the case: one of them walks within a yard of WaitAt.
DOJO_TEST(PatrolTakesAwayThePacksOnTheEntrancesSideAlone)
{
    CHECK(IsPack(Round, 39978, { 182.6f, 966.8f, 190.7f }));
    CHECK(IsPack(Round, 39985, { 250.6f, 991.2f, 191.0f }));
    CHECK(IsPack(Round, 39708, { 172.8f, 1086.2f, 206.1f }));
    CHECK(!IsPack(Round, 39708, { 488.0f, 916.0f, 182.0f }));   // two rooms on
    CHECK(!IsPack(Round, 39665, { 214.9f, 949.1f, 191.1f }));   // himself
    CHECK(!IsPack(Round, 39987, { 292.0f, 943.9f, 190.9f }));   // behind him
    CHECK(!IsPack(Round, 15214, { 209.8f, 1068.7f, 205.9f }));  // a trigger
    CHECK(!IsPack({}, 39978, { 182.6f, 966.8f, 190.7f }));
}

// Set down alive within 20 yd of him, a member is noticed before the blow. So H is struck while he is still some
// seconds from having the spot within his disc.
DOJO_TEST(PatrolStrikesInTheCasesOwnWindow)
{
    for (char const* name : { "R1", "R2", "R3", "R4" })
    {
        CHECK(!Find(name)->shaman);
        CHECK(!InPlace(*Find(name), std::nullopt));
        CHECK(!InPlace(*Find(name), 19.9));
        CHECK(InPlace(*Find(name), 20.0));
        CHECK(InPlace(*Find(name), 49.0));
    }
    CHECK(Find("H")->shaman);
    CHECK(!InPlace(*Find("H"), 1.9));
    CHECK(InPlace(*Find("H"), 2.0));
    CHECK(InPlace(*Find("H"), 5.0));
    CHECK(!InPlace(*Find("H"), 5.1));
}

DOJO_TEST(PatrolGathersThenStrikesThenWatches)
{
    Drive drive(*Find("R1"));
    CHECK(drive.See(Coming(0)) == Order::None);
    CHECK_EQ(std::string(drive.State()), std::string("waiting"));
    CHECK(drive.See(Well(1000)) == Order::Gather);
    CHECK_EQ(std::string(drive.State()), std::string("gathering"));
    CHECK(drive.See(Well(1500)) == Order::None);  // told once
    CHECK(drive.See(Gathered(2000, 5.0)) == Order::None);
    CHECK_EQ(std::string(drive.State()), std::string("ready"));
    CHECK(drive.See(Gathered(3000, 25.0)) == Order::Strike);
    CHECK_EQ(std::string(drive.State()), std::string("striking"));
    CHECK(drive.See(Gathered(3500, 25.0)) == Order::None);  // told once
    Now now = Gathered(4000, 24.0);
    now.killed = true;
    now.allAlive = now.member = false;
    CHECK(drive.See(now) == Order::None);
    CHECK_EQ(std::string(drive.State()), std::string("watching"));
}

DOJO_TEST(PatrolGathersOnlyAPartyThatIsWellAndOnItsRun)
{
    Drive drive(*Find("H"));
    Now now = Well(0);
    now.anyFighting = true;
    CHECK(drive.See(now) == Order::None);
    now = Well(1000);
    now.allAlive = now.member = false;  // the shaman died in a pack before: the party raises first
    CHECK(drive.See(now) == Order::None);
    now = Well(2000);
    now.runOn = false;
    CHECK(drive.See(now) == Order::None);
    CHECK_EQ(std::string(drive.State()), std::string("waiting"));
    CHECK(drive.See(Well(3000)) == Order::Gather);
}

DOJO_TEST(PatrolIsNoCaseOnceHeWasPulledBeforeTheBlow)
{
    for (int step = 0; step < 4; ++step)
    {
        Drive drive(*Find("R1"));
        uint64_t ms = 0;
        if (step >= 1)
            drive.See(Well(ms += 1000));
        if (step >= 2)
            drive.See(Gathered(ms += 1000, 5.0));
        if (step >= 3)
            CHECK(drive.See(Gathered(ms += 1000, 25.0)) == Order::Strike);
        Now now = step >= 2 ? Gathered(ms + 1000, 25.0) : Well(ms + 1000);
        now.bossFighting = true;
        CHECK(drive.See(now) == Order::End);
        CHECK_EQ(std::string(drive.State()), std::string("failed"));
        CHECK_EQ(std::string(drive.Why()), std::string("boss_pulled"));
    }
}

// A pack nobody took away, or one from behind: then the way back is not the only thing the case shows.
DOJO_TEST(PatrolIsNoCaseOnceAnybodyFoughtBeforeTheBlow)
{
    for (int step = 1; step < 4; ++step)
    {
        Drive drive(*Find("R1"));
        uint64_t ms = 0;
        drive.See(Well(ms += 1000));
        if (step >= 2)
            drive.See(Gathered(ms += 1000, 5.0));
        if (step >= 3)
            CHECK(drive.See(Gathered(ms += 1000, 25.0)) == Order::Strike);
        Now now = step >= 2 ? Gathered(ms + 1000, 25.0) : Well(ms + 1000);
        now.anyFighting = true;
        CHECK(drive.See(now) == Order::End);
        CHECK_EQ(std::string(drive.State()), std::string("failed"));
        CHECK_EQ(std::string(drive.Why()), std::string("party_fighting"));
    }
    Drive drive(*Find("R1"));
    drive.See(Well(0));
    drive.See(Gathered(1000, 25.0));
    Now now = Gathered(2000, 25.0);
    now.killed = now.anyFighting = true;  // the blow has fallen: whatever comes now is the case's own
    now.allAlive = now.member = false;
    CHECK(drive.See(now) == Order::None);
    CHECK_EQ(std::string(drive.State()), std::string("watching"));
}

DOJO_TEST(PatrolFailsByNameWhenACaseCannotBeSetUp)
{
    auto const why = [](Drive& drive, Now const& now) {
        CHECK(drive.See(now) == Order::End);
        CHECK_EQ(std::string(drive.State()), std::string("failed"));
        return std::string(drive.Why());
    };
    Drive never(*Find("R1"));
    never.See(Coming(0));
    CHECK_EQ(why(never, Coming(WaitMs)), std::string("party_not_ready"));

    Drive apart(*Find("R1"));
    apart.See(Well(0));
    Now now = Well(GatherMs);
    now.roomClear = true;
    CHECK_EQ(why(apart, now), std::string("not_gathered"));

    Drive packs(*Find("R1"));
    packs.See(Well(0));
    now = Gathered(GatherMs, 25.0);
    now.roomClear = false;
    CHECK_EQ(why(packs, now), std::string("room_not_clear"));

    Drive round(*Find("R1"));
    round.See(Well(0));
    round.See(Gathered(1000, 5.0));
    CHECK_EQ(why(round, Gathered(1000 + ReadyMs, 5.0)), std::string("boss_never_in_place"));

    Drive alive(*Find("R1"));
    alive.See(Well(0));
    alive.See(Gathered(1000, 25.0));
    CHECK_EQ(why(alive, Gathered(1000 + StrikeMs, 25.0)), std::string("no_death"));

    Drive nobody(*Find("H"));
    now = Well(0);
    now.member = false;
    CHECK_EQ(why(nobody, now), std::string("no_member"));

    Drive one(*Find("R1"));
    one.See(Well(0));
    now = Gathered(1000, 5.0);
    now.allAlive = false;
    CHECK_EQ(why(one, now), std::string("member_dead"));

    Drive gone(*Find("R1"));
    gone.See(Well(0));
    CHECK_EQ(why(gone, Coming(1000)), std::string("party_gone"));

    Drive dead(*Find("R1"));
    now = Well(0);
    now.bossAlive = false;
    CHECK_EQ(why(dead, now), std::string("boss_gone"));
}

// The world side names what it could not do: the run wouldn't pause, killat refused.
DOJO_TEST(PatrolFailsWithTheWorldSidesOwnReason)
{
    Drive drive(*Find("R1"));
    drive.See(Well(0));
    drive.Fail("not_paused");
    CHECK_EQ(std::string(drive.State()), std::string("failed"));
    CHECK_EQ(std::string(drive.Why()), std::string("not_paused"));
    CHECK(drive.See(Gathered(1000, 25.0)) == Order::None);
}

// Whoever strayed back into his disc between the gathering and the blow would be noticed: gather again, no blow.
DOJO_TEST(PatrolStrikesOnlyWhileAllAreGathered)
{
    Drive drive(*Find("R1"));
    drive.See(Well(0));
    drive.See(Gathered(1000, 5.0));
    Now now = Gathered(2000, 25.0);
    now.gathered = false;
    CHECK(drive.See(now) == Order::None);
    CHECK_EQ(std::string(drive.State()), std::string("ready"));
    CHECK(drive.See(Gathered(3000, 25.0)) == Order::Strike);
}

DOJO_TEST(PatrolWatchesFourMinutesAndGoesOnWatchingThroughDeathsAndFights)
{
    Drive drive = Struck("R1", 25.0);
    Now now = Well(3000);
    now.allAlive = now.member = false;
    now.bossFighting = now.anyFighting = true;  // that is the case's result, and no fault of its set-up
    CHECK(drive.See(now) == Order::None);
    now.ms = 2000 + 239999;
    CHECK(drive.See(now) == Order::None);
    now.ms = 2000 + 240000;
    CHECK(drive.See(now) == Order::End);
    CHECK_EQ(std::string(drive.State()), std::string("done"));
    CHECK_EQ(std::string(drive.Why()), std::string(""));
}

DOJO_TEST(PatrolWatchesTheRegroupsCaseUntilTheNextPull)
{
    Drive drive = Struck("R4", 45.0);
    Now now = Well(2000 + 300000);
    CHECK(drive.See(now) == Order::None);  // four minutes are too short for a regroup, its wait and the way back
    now.ms += 1000;
    now.bossFighting = true;
    CHECK(drive.See(now) == Order::None);  // the pull itself is still read
    now.ms += PullMs;
    CHECK(drive.See(now) == Order::End);
    CHECK_EQ(std::string(drive.State()), std::string("done"));

    Drive slow = Struck("R4", 45.0);
    CHECK(slow.See(Well(2000 + 610000)) == Order::End);
    CHECK_EQ(std::string(slow.State()), std::string("done"));
}

DOJO_TEST(PatrolEndsWithAPartyThatLeftWhileItWasWatched)
{
    Drive drive = Struck("R1", 25.0);
    CHECK(drive.See(Coming(9000)) == Order::None);  // one of them is on its way to the entrance
    Now now = Coming(10000);
    now.anybody = false;
    CHECK(drive.See(now) == Order::End);
    CHECK_EQ(std::string(drive.State()), std::string("done"));
    CHECK_EQ(std::string(drive.Why()), std::string("party_gone"));
}

DOJO_TEST(PatrolLinesCarryIdsNumbersAndCodesAlone)
{
    MemberNow member;
    member.player = 4711;
    member.alive = true;
    member.hpPct = 50.0f;
    member.manaPct = -1.0f;
    member.at = WaitAt;
    member.pathYd = 32.94;
    CHECK_EQ(FormatMember(12, "R4", 61000, member),
             std::string("dojo_patrolrez instance=12 case=R4 ms=61000 player=4711 alive=1 spirit=0 hp=50.00 mana=na "
                         "x=222.20 y=982.20 z=191.40 path_yd=32.94 fighting=0"));
    member.pathYd.reset();
    member.manaPct = 12.34f;
    member.alive = false;
    member.fighting = member.spirit = true;
    CHECK_EQ(FormatMember(12, "R4", 62000, member),
             std::string("dojo_patrolrez instance=12 case=R4 ms=62000 player=4711 alive=0 spirit=1 hp=50.00 mana=12.34 "
                         "x=222.20 y=982.20 z=191.40 path_yd=na fighting=1"));
    CHECK_EQ(FormatBoss(12, "H", 1000, true, Round[0].at, 1, 0, false),
             std::string("dojo_patrolrez_boss instance=12 case=H ms=1000 alive=1 x=214.85 y=949.08 z=191.13 node=1 "
                         "victim=0 victim_player=0"));
    CHECK_EQ(FormatBoss(12, "H", 2000, true, Round[0].at, 1, 4711, true),
             std::string("dojo_patrolrez_boss instance=12 case=H ms=2000 alive=1 x=214.85 y=949.08 z=191.13 node=1 "
                         "victim=4711 victim_player=1"));
    CHECK_EQ(FormatStep(12, "H", 0, 1798148200000, "watching", ""),
             std::string("dojo_patrolrez_step instance=12 case=H ms=0 unix_ms=1798148200000 state=watching "
                         "why=none"));
    CHECK_EQ(FormatStep(12, "H", 5, 1798148200005, "failed", "no_member"),
             std::string("dojo_patrolrez_step instance=12 case=H ms=5 unix_ms=1798148200005 state=failed "
                         "why=no_member"));
}
