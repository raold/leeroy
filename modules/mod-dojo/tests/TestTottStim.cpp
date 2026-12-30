// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Throne of the Tides stimuli's pure parts (tot-dojo-gate S1-S4 and S6): what `dojo tott start` accepts, the quick
// kill's clock, its kill checks and hazard exit (shared with Blackrock Caverns), Neptulon's gossip clock after the
// wipe, and the elevator's watch and floors.

#include "DojoTottStim.h"
#include "TestHarness.h"

#include <array>
#include <cmath>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

using namespace Dojo::TottStim;
using Dojo::Tott::Boss;
using namespace std::string_view_literals;

DOJO_TEST(TottStimParsesEachStimulus)
{
    Parsed wipe = ParseStart("wipe tott-wipe-1");
    CHECK(wipe.refusal.empty());
    CHECK(wipe.start && wipe.start->kind == Kind::Wipe);
    CHECK(wipe.start && wipe.start->token == "tott-wipe-1");

    Parsed kill = ParseStart("quickkill t ozumat");
    CHECK(kill.start && kill.start->kind == Kind::QuickKill);
    CHECK(kill.start && kill.start->boss == Boss::Ozumat);

    Parsed restart = ParseStart("restart t 4294967295");
    CHECK(restart.start && restart.start->kind == Kind::Restart);
    CHECK(restart.start && restart.start->instance == 4294967295u);

    Parsed sentries = ParseStart("  sentries   t  42 ");
    CHECK(sentries.start && sentries.start->kind == Kind::Sentries);
    CHECK(sentries.start && sentries.start->instance == 42u);

    for (Kind kind : { Kind::Wipe, Kind::QuickKill, Kind::Elevator, Kind::RestartPrep, Kind::Restart,
                       Kind::SentriesPrep, Kind::Sentries })
    {
        std::string const extra = kind == Kind::Restart || kind == Kind::Sentries ? " 7"
                                  : kind == Kind::QuickKill                       ? " ulthok"
                                                                                  : "";
        Parsed back = ParseStart(std::string(KindName(kind)) + " t" + extra);
        CHECK_MSG(back.start && back.start->kind == kind, KindName(kind));
    }
    // The runner's names (tott_stim.py): its first boot, then each restart's.
    CHECK_EQ(std::string(KindName(Kind::RestartPrep)), std::string("restart-prep"));
    CHECK_EQ(std::string(KindName(Kind::SentriesPrep)), std::string("sentries-prep"));
}

DOJO_TEST(TottStimRefusesWhatItDoesNotKnow)
{
    auto refusal = [](std::string const& args) { return ParseStart(args).refusal; };
    CHECK_EQ(refusal(""), std::string("unknown_stimulus"));
    CHECK_EQ(refusal("puppy t"), std::string("unknown_stimulus"));  // Blackrock Caverns'
    CHECK_EQ(refusal("xp t"), std::string("unknown_stimulus"));     // S5 comes from the sets' runs
    CHECK_EQ(refusal("wipe"), std::string("invalid_token"));
    CHECK_EQ(refusal("wipe T"), std::string("invalid_token"));
    CHECK_EQ(refusal("wipe " + std::string(65, 'a')), std::string("invalid_token"));
    CHECK(ParseStart("wipe " + std::string(64, 'a')).start.has_value());
    CHECK_EQ(refusal("elevator t 1"), std::string("invalid_arguments"));
    CHECK_EQ(refusal("sentries-prep t 1"), std::string("invalid_arguments"));
    CHECK_EQ(refusal("quickkill t"), std::string("invalid_arguments"));
    CHECK_EQ(refusal("quickkill t obsidius"), std::string("unknown_boss"));  // Blackrock Caverns'
    CHECK_EQ(refusal("sentries t"), std::string("invalid_arguments"));
    CHECK_EQ(refusal("sentries t 0"), std::string("invalid_instance"));
    CHECK_EQ(refusal("restart t 4294967296"), std::string("invalid_instance"));
}

DOJO_TEST(TottStimTimesTheQuickKillFromThePull)
{
    QuickKill clock;
    CHECK(!clock.KillMs().has_value());
    clock.Engaged(10000);  // Ozumat's: the first sight of phase 3
    clock.Engaged(10500);  // only the first sight counts
    CHECK(clock.KillDue(10000 + QuickKillAfterMs));
    CHECK(!clock.KillMs().has_value());
    clock.Killed(12050);
    CHECK(clock.KillMs() == std::optional<uint64_t>(2050));
    CHECK(clock.InTime());

    QuickKill backwards;
    backwards.Engaged(5000);
    backwards.Killed(4000);  // a clock that went back reads no kill time
    CHECK(!backwards.KillMs().has_value());

    std::vector<uint32_t> const ghursha = { 76207, 76213, 76230 };
    CHECK_EQ(AurasLeft({ { 76207, 76207 }, { 76230, 1 } }, ghursha), 2u);
}

DOJO_TEST(TottStimReadsNeptulonsGossipLongWhenItNeverComes)
{
    static_assert(GossipWaitMs > 60000, "a gossip later than G8's 60 s reads past the bar, never under it");
    CHECK_EQ(GossipBackMs(100000, 121000, 150000), 21000u);
    CHECK_EQ(GossipBackMs(100000, std::nullopt, 100000 + GossipWaitMs), uint32_t(GossipWaitMs));
    CHECK(!GossipWaitOver(100000, 100000 + GossipWaitMs - 1));
    CHECK(GossipWaitOver(100000, 100000 + GossipWaitMs));
    CHECK_EQ(GossipBackMs(100000, 90000, 150000), 0u);  // back before the wipe was seen: no wait
}

DOJO_TEST(TottStimNeedsPhaseTwoBeforeItsWipe)
{
    CHECK_EQ(std::string(WipeFailure(false)), std::string("phase2_not_reached"));
    CHECK(WipeFailure(true).empty());
}

// The second attempt's Ozumat must be its own: the wiped attempt's, still there, would read as phase 2 at once.
DOJO_TEST(TottStimReadsPhaseTwoAgainOnlyInItsOwnTime)
{
    CHECK(PhaseTwoAgain(false, 0, false) == PhaseTwo::Wait);
    CHECK(PhaseTwoAgain(false, PhaseTwoMinMs, false) == PhaseTwo::Wait);
    CHECK(PhaseTwoAgain(false, PhaseTwoWaitMs - 1, false) == PhaseTwo::Wait);
    CHECK(PhaseTwoAgain(true, 99012, false) == PhaseTwo::Reached);  // as recorded, 3 s after his 96 s
    CHECK(PhaseTwoAgain(true, PhaseTwoMinMs, false) == PhaseTwo::Reached);
    CHECK(PhaseTwoAgain(true, PhaseTwoMinMs - 1, false) == PhaseTwo::Missed);
    CHECK(PhaseTwoAgain(true, 0, false) == PhaseTwo::Missed);
    CHECK(PhaseTwoAgain(false, PhaseTwoWaitMs, false) == PhaseTwo::Missed);
    CHECK(PhaseTwoAgain(true, 0, true) == PhaseTwo::Missed);  // left over: whatever comes later
    CHECK(PhaseTwoAgain(false, 50000, true) == PhaseTwo::Missed);
    CHECK(PhaseTwoAgain(true, 99012, true) == PhaseTwo::Missed);
}

// A creature a stimulus loads (Map::LoadGrid) runs JustRespawned, hence Reset, at its first Update, in the first full
// pass of its dungeon map after the load (MapMgr::Update's step 2, every third world tick); Neptulon's Reset sets his
// encounter back to NOT_STARTED. The wipe stimulus (S1) in the 2026-12-23 stim run on the S3 build gossiped in the tick
// before that pass: started, then reset 11 ms later, with no phase 2. His gossip waits GossipSettleMs and
// GossipSettleTicks world ticks from the tick he was loaded or seen back.
DOJO_TEST(TottStimGossipsOnlyOnceNeptulonHasSettled)
{
    static_assert(GossipSettleMs >= 2000, "far past a full map pass at the dojo's 10 ms ticks");
    static_assert(GossipSettleTicks >= 3, "a full pass of a dungeon map comes in every third world tick");
    CHECK(!GossipSettled(0, 0));
    CHECK(!GossipSettled(GossipSettleMs - 1, 1000));
    CHECK(!GossipSettled(GossipSettleMs + 60000, GossipSettleTicks - 1));  // a stalled world: time alone is no pass
    CHECK(GossipSettled(GossipSettleMs, GossipSettleTicks));
    CHECK(GossipSettled(GossipSettleMs + 60000, 1000));
}

// S3's Ghur'sha: the release is given up only once both its time and its world ticks have passed since the blow: a
// stalled world is no full pass of Erunak's map, the settle's lesson.
DOJO_TEST(TottStimGivesUpTheReleaseOnlyAfterItsTimeAndTicks)
{
    static_assert(ReleaseWaitMs == 5000, "5 s: about 230 times the slowest release seen (22 ms)");
    static_assert(ReleaseWaitTicks >= 3, "a full pass of a dungeon map comes in every third world tick");
    CHECK(!ReleaseGivenUp(0, 0));
    CHECK(!ReleaseGivenUp(ReleaseWaitMs - 1, 1000));
    CHECK(!ReleaseGivenUp(ReleaseWaitMs + 60000, ReleaseWaitTicks - 1));  // a stalled world: time alone is no pass
    CHECK(ReleaseGivenUp(ReleaseWaitMs, ReleaseWaitTicks));
}

// Erunak's late first Reset clears the release his blow set (his _releasePending). The tick names that cause only
// when it shows it: Ghur'sha there and still unselectable (his release never ran), Erunak alive and not evading, and
// the blow at his floor. Anything else is no release at all.
DOJO_TEST(TottStimNamesALostReleaseOnlyWhenItsCauseHolds)
{
    ReleaseMoment lost;
    lost.ghurshaPresent = true;
    lost.ghurshaUnselectable = true;
    lost.erunakAlive = true;
    lost.erunakEvading = false;
    lost.blowLanded = true;
    CHECK_EQ(std::string(ReleaseFailure(lost)), std::string("erunak_release_lost"));
    CHECK_EQ(std::string(ReleaseFailure(ReleaseMoment{})), std::string("ghursha_not_released"));
    ReleaseMoment m = lost;
    m.ghurshaPresent = false;  // ByData found nobody: unselectable can't be read off him
    m.ghurshaUnselectable = false;
    CHECK_EQ(std::string(ReleaseFailure(m)), std::string("ghursha_not_released"));
    m = lost;
    m.ghurshaUnselectable = false;  // released, but not in his fight (evading or not engaged)
    CHECK_EQ(std::string(ReleaseFailure(m)), std::string("ghursha_not_released"));
    m = lost;
    m.erunakAlive = false;
    CHECK_EQ(std::string(ReleaseFailure(m)), std::string("ghursha_not_released"));
    m = lost;
    m.erunakEvading = true;
    CHECK_EQ(std::string(ReleaseFailure(m)), std::string("ghursha_not_released"));
    m = lost;
    m.blowLanded = false;
    CHECK_EQ(std::string(ReleaseFailure(m)), std::string("ghursha_not_released"));
}

DOJO_TEST(TottStimNamesAStartUndoneWhileTheFixtureLives)
{
    CHECK_EQ(std::string(StartHeldFailure(false, true)), std::string("neptulon_reset_after_start"));
    CHECK(StartHeldFailure(true, true).empty());
    CHECK(StartHeldFailure(true, false).empty());
    CHECK(StartHeldFailure(false, false).empty());  // the fixture's death fails him its own way: not this fault
}

DOJO_TEST(TottStimNamesTheStateHisEncounterFellTo)
{
    CHECK_EQ(std::string(EncounterStateName(0)), std::string("not_started"));
    CHECK_EQ(std::string(EncounterStateName(1)), std::string("in_progress"));
    CHECK_EQ(std::string(EncounterStateName(2)), std::string("fail"));
    CHECK_EQ(std::string(EncounterStateName(3)), std::string("done"));
    CHECK_EQ(std::string(EncounterStateName(4)), std::string("special"));
    CHECK_EQ(std::string(EncounterStateName(5)), std::string("to_be_decided"));
    CHECK_EQ(std::string(EncounterStateName(6)), std::string("unknown"));
}

DOJO_TEST(TottStimTellsWhereATeleportLanded)
{
    Point const target{ 100.0f, 100.0f, 50.0f };
    Point const leader{ 120.0f, 100.0f, 50.0f };
    CHECK(DestinationOf({ 100.5f, 100.0f, 50.0f }, target, leader) == Destination::Trigger);
    CHECK(DestinationOf({ 115.0f, 100.0f, 50.0f }, target, leader) == Destination::Leader);
    CHECK(DestinationOf({ 130.0f, 100.0f, 50.0f }, target, leader) == Destination::Leader);
    CHECK(DestinationOf({ 131.0f, 100.0f, 50.0f }, target, leader) == Destination::Other);
    CHECK(DestinationOf({ 100.0f, 100.0f, 0.0f }, target, leader) == Destination::Other);  // the floor below
    // The trigger's own target wins: a leader still on it cannot make it a far-follow.
    CHECK(DestinationOf(target, target, target) == Destination::Trigger);
    CHECK_EQ(std::string(DestinationName(Destination::Leader)), std::string("leader"));
}

DOJO_TEST(TottStimWatchesEachMemberUpTheElevator)
{
    static_assert(ElevatorWatchMs > 30000, "an arrival past G11's 30 s reads past the bar, never under it");
    constexpr uint64_t A = 1, B = 2, C = 3, D = 4;
    ElevatorWatch watch({ A, B, C, D });
    watch.Outside(A);       // before the leader went up: not counted
    watch.Upstairs(D, 500);  // nor is an arrival before it
    CHECK(!watch.Done(1000));
    watch.LeaderUp(1000);
    watch.Outside(B);
    watch.Teleported(B, Destination::Trigger);
    watch.Upstairs(B, 9000);  // walked to the box, the trigger's target: trigger-walk
    watch.Teleported(C, Destination::Trigger);
    watch.Upstairs(C, 2000);  // never seen outside the box: trigger-teleport
    watch.Upstairs(C, 5000);  // its first arrival stands
    watch.Teleported(A, Destination::Other);
    watch.Teleported(A, Destination::Leader);  // its last teleport before it was up
    watch.Upstairs(A, 4000);  // far-follow
    CHECK(!watch.Done(1000 + ElevatorWatchMs - 1));
    CHECK(watch.Done(1000 + ElevatorWatchMs));
    CHECK_EQ(watch.Members(), 4u);
    CHECK_EQ(watch.Reached(), 3u);
    CHECK_EQ(watch.SlowestMs(), 8000u);

    std::vector<ElevatorWatch::Fact> const facts = watch.Facts();
    CHECK_EQ(facts.size(), std::size_t(4));
    auto fact = [&facts](uint64_t member) {
        for (ElevatorWatch::Fact const& f : facts)
            if (f.member == member)
                return f;
        return ElevatorWatch::Fact{};
    };
    CHECK(fact(A).mover == Mover::FarFollow && fact(A).afterMs == std::optional<uint32_t>(3000));
    CHECK(fact(A).to == std::optional<Destination>(Destination::Leader) && !fact(A).outside);
    CHECK(fact(B).mover == Mover::TriggerWalk && fact(B).outside && fact(B).afterMs == std::optional<uint32_t>(8000));
    CHECK(fact(C).mover == Mover::TriggerTeleport && fact(C).afterMs == std::optional<uint32_t>(1000));
    CHECK(fact(D).mover == Mover::None && !fact(D).afterMs && !fact(D).to);
    CHECK_EQ(std::string(MoverName(Mover::TriggerWalk)), std::string("trigger-walk"));

    ElevatorWatch all({ A, B });
    all.LeaderUp(0);
    all.Upstairs(A, 3000);  // up with no teleport seen: other
    CHECK(!all.Done(3000));
    all.Upstairs(B, 4000);
    CHECK(all.Done(4000));
    CHECK(all.Facts().front().mover == Mover::Other);
    CHECK_EQ(all.SlowestMs(), 4000u);
}

DOJO_TEST(TottStimMeasuresATeleportsYardsInThreeDimensions)
{
    CHECK(std::fabs(Yards({ 1.0f, 2.0f, 3.0f }, { 4.0f, 6.0f, 15.0f }) - 13.0f) < 1e-4f);
    CHECK(Yards({ 5.0f, 5.0f, 5.0f }, { 5.0f, 5.0f, 5.0f }) == 0.0f);
}

DOJO_TEST(TottStimKeepsEachTeleportsRawYards)
{
    // Playerbots' default FollowDistance lands a far-follow 1.5 yd from a leader standing on the target: the label
    // reads leader, and the receipt keeps both yards so the label can be read again.
    constexpr uint64_t A = 1, B = 2;
    Point const top{ 0.0f, 0.0f, 100.0f };
    ElevatorWatch watch({ A, B });
    watch.Teleported(A, Point{ 1.5f, 0.0f, 100.0f }, top, top);
    watch.LeaderUp(1000);
    watch.Upstairs(A, 1200);
    watch.Teleported(A, Point{ 0.0f, 0.0f, 100.0f }, top, top);  // after its arrival: not its way up
    std::vector<ElevatorWatch::Fact> facts = watch.Facts();
    CHECK(facts[0].to == std::optional<Destination>(Destination::Leader));
    CHECK(facts[0].targetYards.has_value() && std::fabs(*facts[0].targetYards - 1.5f) < 1e-4f);
    CHECK(facts[0].leaderYards.has_value() && std::fabs(*facts[0].leaderYards - 1.5f) < 1e-4f);
    CHECK(!facts[1].targetYards && !facts[1].leaderYards);
    // A later teleport told by its destination alone leaves no stale yards.
    watch.Teleported(B, Point{ 5.0f, 0.0f, 100.0f }, top, top);
    watch.Teleported(B, Destination::Trigger);
    facts = watch.Facts();
    CHECK(facts[1].to == std::optional<Destination>(Destination::Trigger));
    CHECK(!facts[1].targetYards && !facts[1].leaderYards);
}

DOJO_TEST(TottStimLogsS6sPartyOutPastAnyLateLogin)
{
    // An abort 2 s in: nobody online yet, but a login queued at the start can still land.
    CHECK(PartyLogoutState(false, 2000, 0) == PartyLogout::Wait);
    CHECK(PartyLogoutState(false, PartyLoginMs - 1, 27999) == PartyLogout::Wait);
    CHECK(PartyLogoutState(false, PartyLoginMs, 28000) == PartyLogout::Done);
    // A late login, logged out again each tick, has the whole PartyLogoutMs past the login window.
    CHECK(PartyLogoutState(true, PartyLoginMs + PartyLogoutMs - 1, PartyLogoutMs + 27999) == PartyLogout::Wait);
    CHECK(PartyLogoutState(true, PartyLoginMs + PartyLogoutMs, PartyLogoutMs + 28000) == PartyLogout::Failed);
    // After a whole stimulus: the logout's own PartyLogoutMs.
    CHECK(PartyLogoutState(true, 200000, PartyLogoutMs - 1) == PartyLogout::Wait);
    CHECK(PartyLogoutState(true, 200000, PartyLogoutMs) == PartyLogout::Failed);
    CHECK(PartyLogoutState(false, 200500, 500) == PartyLogout::Done);
}

DOJO_TEST(TottStimKeepsATeleportFromBeforeTheLeaderArrived)
{
    // The relayed trigger can move a member before the fixture's own teleport lands, and the runtime reads each
    // teleport once: its destination still counts.
    constexpr uint64_t A = 1;
    ElevatorWatch watch({ A });
    watch.Teleported(A, Destination::Trigger);
    watch.LeaderUp(1000);
    watch.Upstairs(A, 1500);
    ElevatorWatch::Fact const fact = watch.Facts().front();
    CHECK(fact.to == std::optional<Destination>(Destination::Trigger));
    CHECK(fact.mover == Mover::TriggerTeleport);
}

DOJO_TEST(TottStimNeedsTheFixtureInTheTriggerAndAPartyForTheElevator)
{
    CHECK_EQ(std::string(ElevatorFailure(0, true)), std::string("no_party"));
    CHECK_EQ(std::string(ElevatorFailure(4, false)), std::string("elevator_trigger_not_entered"));
    CHECK(ElevatorFailure(4, true).empty());
}

DOJO_TEST(TottStimLeavesAMindFogByItsRadiusPlusFive)
{
    // Ghur'sha's Mind Fog is a creature's enemy area aura: the runtime reads a living fog as a pool of the aura's
    // radius.
    std::vector<Pool> const fogs{ { { 0.0f, 0.0f, 0.0f }, 6.0f } };
    std::vector<Spot> const ring = Ring({ 0.0f, 0.0f, 2.0f }, 11.0f, 8);
    CHECK_EQ(ring.size(), std::size_t(8));
    std::vector<Candidate> candidates{ { { 1.0f, 0.0f, 2.0f }, true } };  // the fixture's own spot, in the fog
    for (Spot const& spot : ring)
        candidates.push_back({ spot, true });
    CHECK_EQ(ExitSpot(candidates, fogs).value_or(99), std::size_t(1));
    CHECK(std::fabs(candidates[1].at.x - 11.0f) < 0.01f && std::fabs(candidates[1].at.z - 2.0f) < 0.01f);
    CHECK(!ExitSpot({ { { 10.9f, 0.0f, 0.0f }, true } }, fogs).has_value());
    CHECK_EQ(PoolMargin, 5.0f);
}

DOJO_TEST(TottStimExitsTheTenYardBlightPastARoomWidePulse)
{
    // After Ozumat's blow: a Blight of 83561 (10 yd) on the fixture, and one of 83608, whose pulse covers the room.
    // Nowhere is out of the second, so the exit leaves it out and still finds a spot clear of the first; the count then
    // reads its aura on whoever it still reaches.
    Spot const here{ 0.0f, 0.0f, 2.0f };
    std::vector<Pool> const hazards{ { here, 10.0f }, { { 30.0f, 0.0f, 2.0f }, 50000.0f } };
    std::vector<Pool> const pools = ExitPools(hazards);
    CHECK_EQ(pools.size(), std::size_t(1));
    CHECK(!pools.empty() && pools[0].radius == 10.0f);
    std::array<float, 3> const rings = ExitRings(pools);
    CHECK(std::fabs(rings[0] - (10.0f + PoolMargin + 2.0f)) < 0.01f);
    CHECK(std::fabs(rings[1] - (10.0f + PoolMargin + 8.0f)) < 0.01f);
    CHECK(std::fabs(rings[2] - (10.0f + PoolMargin + 14.0f)) < 0.01f);
    std::vector<Candidate> candidates{ { here, true } };
    for (float radius : rings)
        for (Spot const& spot : Ring(here, radius, 16))
            candidates.push_back({ spot, true });
    CHECK_EQ(ExitSpot(candidates, pools).value_or(99), std::size_t(1));
    CHECK(!ExitSpot(candidates, hazards).has_value());  // with the room-wide pulse kept, no spot is clear
    // The line is the runtime's search, ScanYards: a pool just inside it is still one to leave.
    CHECK_EQ(ScanYards, 150.0f);
    CHECK_EQ(ExitPools({ { here, ScanYards - 0.5f } }).size(), std::size_t(1));
    CHECK(ExitPools({ { here, ScanYards } }).empty());
}

DOJO_TEST(TottStimReadsABlightsPulseByItsWidestRadiusAndNoneAsNoPool)
{
    CHECK(PulseReach({ 0.0f, 10.0f, 0.0f }).value_or(0.0f) == 10.0f);
    CHECK(!PulseReach({}).has_value());            // no such spell
    CHECK(!PulseReach({ 0.0f, 0.0f }).has_value());  // no radius: never a 0 yd pool
}

DOJO_TEST(TottStimKillsOnlyABossStillInItsFightWithEveryAuraOn)
{
    KillMoment moment;
    moment.bossInFight = true;
    CHECK(KillFailure(moment).empty());
    moment.charmed = true;  // Ghur'sha's Enslave charms the fixture by design
    CHECK(KillFailure(moment).empty());
    moment.missing = { 76230 };
    CHECK_EQ(KillFailure(moment), "aura_not_landed"sv);
    moment.bossInFight = false;
    CHECK_EQ(KillFailure(moment), "boss_left_before_kill"sv);
}

DOJO_TEST(TottStimKillsOzumatsSappersOnceHeCarriesHisBlight)
{
    // His Blight comes 2 s after them: the third sapper's death takes it off him only once it is there.
    CHECK(SappersDue(false, 0) == SappersCall::Wait);
    CHECK(SappersDue(false, BlightWaitMs - 1) == SappersCall::Wait);
    CHECK(SappersDue(true, 0) == SappersCall::Blight);
    CHECK(SappersDue(true, BlightWaitMs + 1000) == SappersCall::Blight);  // his Blight, whenever it came
    // Never on him: nothing for their deaths to take off, so they die anyway, and the receipt says it was the wait.
    CHECK(SappersDue(false, BlightWaitMs) == SappersCall::Fallback);
    CHECK_EQ(std::string_view(SappersCallName(SappersCall::Wait)), "wait"sv);
    CHECK_EQ(std::string_view(SappersCallName(SappersCall::Blight)), "blight"sv);
    CHECK_EQ(std::string_view(SappersCallName(SappersCall::Fallback)), "fallback"sv);
}

DOJO_TEST(TottStimNeedsTheFixtureInsideUlthoksTrigger)
{
    // Outside its box the handler drops the packet unread: a setup fault, no reading for G8.
    CHECK_EQ(UlthokTriggerFailure(false), "ulthok_trigger_not_entered"sv);
    CHECK(UlthokTriggerFailure(true).empty());
}

DOJO_TEST(TottStimNamesWhoKilledTheFixture)
{
    CHECK_EQ(FixtureDied({ 40577, 0, 0, 14350 }), std::string("fixture_died by=40577 spell=0 at_ms=14350"));
    CHECK_EQ(FixtureDied({ 40584, 40577, 76590, 9 }), std::string("fixture_died by=40584 spell=76590 at_ms=9"));
    CHECK_EQ(FixtureDied({}), std::string("fixture_died by=0 spell=0 at_ms=0"));  // a fall: nobody
}

DOJO_TEST(TottStimReadsADeathByUlthokOrHisOwnAsAFightBegun)
{
    CHECK(FightBegan({ 40765, 0, 0, 14350 }));
    CHECK(FightBegan({ 40784, 40765, 76085, 14350 }));   // his Dark Fissure
    CHECK(!FightBegan({ 40577, 0, 0, 14350 }));          // a Naz'jar Sentinel on its path
    CHECK(!FightBegan({ 40584, 40577, 76590, 14350 }));  // one that somebody else summoned
    CHECK(!FightBegan({}));
}

DOJO_TEST(TottStimSendsAMemberHomeBeforeItsUnbindAndLogout)
{
    CHECK(PartyStepOf(false, false, true, true) == PartyStep::Skip);  // not in the world yet
    CHECK(PartyStepOf(true, true, true, true) == PartyStep::Skip);    // on its way somewhere
    // Inside map 643 it is never unbound or logged out: home first.
    CHECK(PartyStepOf(true, false, false, true) == PartyStep::Home);
    CHECK(PartyStepOf(true, false, false, false) == PartyStep::Home);
    CHECK(PartyStepOf(true, false, true, true) == PartyStep::UnbindAndLogout);
    CHECK(PartyStepOf(true, false, true, false) == PartyStep::Logout);
}

DOJO_TEST(TottStimTellsTheTopFloorByR13sFloorGap)
{
    static_assert(FloorGapYards == 60.0f, "R13's FLOOR_GAP (patch 0094), which test_tott_ids pins");
    constexpr float Top = 700.0f;
    CHECK(Upstairs(Top, Top));
    CHECK(Upstairs(Top + 4.0f, Top));  // above the stop's floor
    CHECK(Upstairs(Top - 60.0f, Top));  // R13 sends a member up only past the gap
    CHECK(!Upstairs(Top - 60.5f, Top));
    CHECK(!Upstairs(Top - 200.0f, Top));
}

DOJO_TEST(TottStimOpensTheDefenseSystemWithTheCastAClientSends)
{
    // HandleCastSpellOpcode reads the cast count, the spell, the cast flags, then SpellCastTargets: its mask and, for a
    // gameobject, the packed guid (a byte of which bytes follow, then each non-zero byte, lowest first).
    std::vector<uint8_t> const body = OpenLockCast(1, 6247, 0xF110031A9B0004D2ull);
    std::vector<uint8_t> const expected = {
        0x01,                                            // cast count
        0x67, 0x18, 0x00, 0x00,                          // 6247 Opening
        0x00,                                            // no cast flags: no trajectory or extra data follows
        0x00, 0x08, 0x00, 0x00,                          // TARGET_FLAG_GAMEOBJECT
        0xFB, 0xD2, 0x04, 0x9B, 0x1A, 0x03, 0x10, 0xF1,  // byte 2 is zero, so bit 2 of the mask is clear
    };
    CHECK(body == expected);
    static_assert(TargetGameObject == 0x800, "TARGET_FLAG_GAMEOBJECT");
    // Another cast count goes through as it is; an empty guid packs to its mask alone.
    std::vector<uint8_t> const empty = OpenLockCast(7, 6247, 0);
    CHECK_EQ(empty.size(), std::size_t(11));
    CHECK_EQ(empty.front(), uint8_t(7));
    CHECK_EQ(empty.back(), uint8_t(0));
}

DOJO_TEST(TottStimWaitsFiveSecondsForTheDefenseSystemToTakeTheCast)
{
    static_assert(DefenseWaitMs == 5000, "the PM's 5 s for the open spell to land (2026-12-22)");
    using Dojo::Tott::Id::DefenseSystemUsed;
    CHECK(DefenseWaitState(DefenseSystemUsed, 0) == DefenseWait::Used);
    CHECK(DefenseWaitState(DefenseSystemUsed, DefenseWaitMs + 1000) == DefenseWait::Used);
    CHECK(DefenseWaitState(0, 0) == DefenseWait::Wait);  // a queued or casting spell lands later
    CHECK(DefenseWaitState(0, DefenseWaitMs - 1) == DefenseWait::Wait);
    CHECK(DefenseWaitState(0, DefenseWaitMs) == DefenseWait::NotUsed);
    // The prep wants the system used and Ulthok not yet summoned: any other progress is no use of it.
    CHECK(DefenseWaitState(Dojo::Tott::Id::UlthokArrived, 0) == DefenseWait::Wait);
    CHECK(DefenseWaitState(Dojo::Tott::Id::UlthokArrived, DefenseWaitMs) == DefenseWait::NotUsed);
}
