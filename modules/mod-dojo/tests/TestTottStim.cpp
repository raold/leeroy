// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Throne of the Tides stimuli's pure parts (tot-dojo-gate S1-S4 and S6): what `dojo tott start` accepts, the quick
// kill's clock, Neptulon's gossip clock after the wipe, and the elevator's watch.

#include "DojoTottStim.h"
#include "TestHarness.h"

#include <optional>
#include <string>
#include <vector>

using namespace Dojo::TottStim;
using Dojo::Tott::Boss;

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

DOJO_TEST(TottStimNeedsAWipeInPhaseTwoBeforeItReadsTheGossip)
{
    CHECK_EQ(std::string(WipeFailure(false, false)), std::string("phase2_not_reached"));
    CHECK_EQ(std::string(WipeFailure(false, true)), std::string("phase2_not_reached"));
    CHECK_EQ(std::string(WipeFailure(true, false)), std::string("no_wipe"));
    CHECK(WipeFailure(true, true).empty());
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

DOJO_TEST(TottStimNeedsTheFixtureUpAndAPartyForTheElevator)
{
    CHECK_EQ(std::string(ElevatorFailure(0, true)), std::string("no_party"));
    CHECK_EQ(std::string(ElevatorFailure(4, false)), std::string("fixture_not_teleported"));
    CHECK(ElevatorFailure(4, true).empty());
}
