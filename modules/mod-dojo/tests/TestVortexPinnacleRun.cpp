// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Vortex Pinnacle observer's run: where the members stand, each pull's counts, and what is read some seconds after
// a pull, each as task9-prereg.md sets it.

#include "DojoTjs.h"
#include "DojoVortexPinnacleRun.h"
#include "TestHarness.h"

#include <array>
#include <cstddef>
#include <map>
#include <optional>
#include <string>
#include <vector>

using namespace Dojo::VortexPinnacle;

namespace
{
namespace Enc = Dojo::Dungeon::Encounter;
using States = std::array<uint8_t, BossCount>;
constexpr uint64_t Open = 1000000;  // the runtime's clock at the run's open

std::string Txt(std::optional<std::string> const& line) { return line ? *line : "<none>"; }

std::string Text(std::vector<std::string> const& lines)
{
    std::string out;
    for (std::string const& line : lines)
        out += line + "\n";
    return out;
}

MemberSample On(uint32_t guid, std::optional<Island> ground)
{
    MemberSample m;
    m.guid = guid;
    m.alive = true;
    m.ground = ground;
    m.floor = true;
    return m;
}

MemberSample Falling(uint32_t guid)
{
    MemberSample m = On(guid, std::nullopt);
    m.floor = false;
    return m;
}

MemberSample Fallen(uint32_t guid)
{
    MemberSample m = Falling(guid);
    m.alive = false;
    return m;
}

std::vector<MemberSample> Party(Island island)
{
    std::vector<MemberSample> party;
    for (uint32_t guid = 101; guid <= 105; ++guid)
        party.push_back(On(guid, island));
    return party;
}

constexpr std::array<bool, IslandCount> Shut = { true, false, false };

// A run with its baseline read, and the world it is shown.
struct Rig
{
    Run run{ 77, Open };
    World world;
    States states{ Enc::NotStarted, Enc::NotStarted, Enc::NotStarted };
    std::string closing;  // the close's lines but the mech line
    std::map<std::string, std::string> mech;

    Rig()
    {
        world.members = Party(Island::A);
        world.currents = { { 1, false }, { 2, false }, { 3, false }, { 4, false } };
        run.BossStates(states, world, Open);
    }
    std::string Set(Boss boss, uint8_t state, uint64_t ms)
    {
        states[static_cast<std::size_t>(boss)] = state;
        return Text(run.BossStates(states, world, Open + ms));
    }
    std::string Tick(uint64_t ms) { return Text(run.Sample(world, Open + ms)); }
    // A pull from its engage to its end.
    void Pull(Boss boss, uint64_t from, uint64_t to, uint8_t end = Enc::Done)
    {
        Set(boss, Enc::InProgress, from);
        Set(boss, end, to);
    }
    // The last player has left by then.
    void Close(uint64_t ms)
    {
        world.members.clear();
        std::vector<std::string> lines = run.Close(states, world, Open + ms);
        std::string last = lines.empty() ? "" : lines.back();
        if (!lines.empty())
            lines.pop_back();
        closing = Text(lines);
        for (std::size_t at = last.find(' '); at != std::string::npos; at = last.find(' ', at + 1))
        {
            std::size_t const equals = last.find('=', at);
            if (equals == std::string::npos)
                break;
            std::size_t const end = last.find(' ', equals);
            mech[last.substr(at + 1, equals - at - 1)] = last.substr(equals + 1, end == std::string::npos
                                                                                     ? std::string::npos
                                                                                     : end - equals - 1);
        }
    }
    // The named mech fields' values, "3 0 na".
    std::string Mech(std::vector<std::string> const& names) const
    {
        std::string out;
        for (std::string const& name : names)
        {
            auto const field = mech.find(name);
            out += (out.empty() ? "" : " ") + (field == mech.end() ? std::string("<none>") : field->second);
        }
        return out;
    }
};
}  // namespace

DOJO_TEST(VortexPinnacleWalkWritesEachIslandOnce)
{
    Walk walk;
    CHECK_EQ(Text(walk.Sample({ On(101, Island::A), On(102, std::nullopt) }, Shut, 0)),
             std::string("dojo_vp_island guid=101 island=a live=1 ms=0\n"));
    CHECK_EQ(Text(walk.Sample({ On(101, Island::A), On(102, Island::A) }, Shut, 200)),
             std::string("dojo_vp_island guid=102 island=a live=1 ms=200\n"));
    // In the air between two islands it keeps its last one; standing on a shut leg's island says live=0.
    CHECK_EQ(Text(walk.Sample({ On(101, std::nullopt), On(102, Island::B) }, Shut, 400)),
             std::string("dojo_vp_island guid=102 island=b live=0 ms=400\n"));
    CHECK_EQ(Text(walk.Sample({ On(101, Island::A), On(102, Island::B) }, Shut, 600)), std::string(""));
}

DOJO_TEST(VortexPinnacleRunOpensALegWithItsBoss)
{
    Rig rig;
    rig.Tick(0);
    rig.Pull(Boss::Ertan, 1000, 100000);
    rig.world.members = { On(101, Island::B), On(102, Island::C) };
    CHECK_EQ(rig.Tick(100200), std::string("dojo_vp_island guid=101 island=b live=1 ms=100200\n"
                                           "dojo_vp_island guid=102 island=c live=0 ms=100200\n"));
    rig.Pull(Boss::Altairus, 200000, 300000);
    rig.world.members = { On(101, Island::C) };
    CHECK_EQ(rig.Tick(300200), std::string("dojo_vp_island guid=101 island=c live=1 ms=300200\n"));
}

DOJO_TEST(VortexPinnacleWalkWritesAPortThatNamesASpotOrLeavesItsIsland)
{
    Walk walk;
    CHECK_EQ(Txt(walk.Port({ 101, std::nullopt, Place::Arrival, Island::A, {} }, 0)),
             std::string("dojo_vp_port guid=101 from=na box=na spot=arrival ms=0"));
    walk.Sample({ On(101, Island::A), On(102, Island::A) }, Shut, 200);
    CHECK_EQ(Txt(walk.Port({ 101, std::nullopt, Place::LandingB, Island::B, {} }, 300)),
             std::string("dojo_vp_port guid=101 from=a box=na spot=l1 ms=300"));
    // The core calls the hook again for a delayed teleport: the same port. Another spot is another one.
    CHECK_EQ(Txt(walk.Port({ 101, std::nullopt, Place::LandingB, Island::B, {} }, 400)), std::string("<none>"));
    CHECK_EQ(Txt(walk.Port({ 101, Island::B, Place::CatchA, Island::A, {} }, 500)),
             std::string("dojo_vp_port guid=101 from=a box=b spot=a ms=500"));
    // A blink stays on its island and writes nothing; one across the gap does. One to no island is a fall, not a port.
    CHECK_EQ(Txt(walk.Port({ 102, std::nullopt, Place::Other, Island::A, {} }, 500)), std::string("<none>"));
    CHECK_EQ(Txt(walk.Port({ 102, std::nullopt, Place::Other, std::nullopt, {} }, 500)), std::string("<none>"));
    CHECK_EQ(Txt(walk.Port({ 102, std::nullopt, Place::Other, Island::B, {} }, 500)),
             std::string("dojo_vp_port guid=102 from=a box=na spot=other ms=500"));
    // A member nobody saw on an island yet may come from anywhere.
    CHECK_EQ(Txt(walk.Port({ 103, std::nullopt, Place::Other, Island::A, {} }, 500)),
             std::string("dojo_vp_port guid=103 from=na box=na spot=other ms=500"));
}

DOJO_TEST(VortexPinnacleWalkLandsAPortAtTheFirstSampleAfterIt)
{
    Walk walk;
    walk.Sample({ On(101, Island::A) }, Shut, 0);
    walk.Port({ 101, std::nullopt, Place::LandingB, Island::B, { 10.0f, 20.0f, 30.0f } }, 100);
    MemberSample underWay = On(101, Island::A);
    underWay.teleporting = true;
    CHECK_EQ(Text(walk.Sample({ underWay }, Shut, 200)), std::string(""));
    MemberSample there = On(101, Island::B);
    there.at = { 13.0f, 24.0f, 42.0f };  // 12 yd over it
    // The landing comes before the island it explains.
    CHECK_EQ(Text(walk.Sample({ there }, Shut, 400)), std::string("dojo_vp_land guid=101 spot=l1 dist=13.00 ms=400\n"
                                                                  "dojo_vp_island guid=101 island=b live=0 ms=400\n"));
    CHECK_EQ(Text(walk.Sample({ there }, Shut, 600)), std::string(""));
    // Landed, the same spot is a new port.
    CHECK_EQ(Txt(walk.Port({ 101, Island::B, Place::LandingB, Island::B, {} }, 700)),
             std::string("dojo_vp_port guid=101 from=b box=b spot=l1 ms=700"));
    // A port to another spot takes the waiting one's place: one landing, there.
    walk.Port({ 101, Island::B, Place::CatchA, Island::A, { 13.0f, 24.0f, 41.0f } }, 800);
    CHECK_EQ(Text(walk.Sample({ there }, Shut, 1000)), std::string("dojo_vp_land guid=101 spot=a dist=1.00 ms=1000\n"));
}

DOJO_TEST(VortexPinnacleWalkGivesUpOnALandingAfterFiveSeconds)
{
    Walk walk;
    MemberSample stuck = On(101, Island::A);
    stuck.teleporting = true;
    walk.Port({ 101, std::nullopt, Place::LandingB, Island::B, {} }, 1000);
    walk.Port({ 102, std::nullopt, Place::LandingC, Island::C, {} }, 1000);  // it is in no sample after this
    walk.Sample({ stuck }, Shut, 1200);
    walk.Port({ 101, std::nullopt, Place::LandingB, Island::B, {} }, 3000);  // the core's second call
    CHECK_EQ(Text(walk.Sample({ stuck }, Shut, 5999)), std::string(""));
    CHECK_EQ(Text(walk.Sample({ stuck }, Shut, 6000)), std::string("dojo_vp_land guid=101 spot=l1 dist=na ms=6000\n"
                                                                   "dojo_vp_land guid=102 spot=l2 dist=na ms=6000\n"));
}

DOJO_TEST(VortexPinnacleWalkTakesNoLandingFirstSeenAfterFiveSeconds)
{
    // A port at 1000, still under way at 5999: the line of the next sample, which finds the member on its spot.
    auto landed = [](uint64_t ms)
    {
        Walk walk;
        MemberSample member = On(101, Island::A);
        walk.Sample({ member }, Shut, 800);
        walk.Port({ 101, std::nullopt, Place::CatchA, Island::A, {} }, 1000);
        member.teleporting = true;
        walk.Sample({ member }, Shut, 5999);
        member.teleporting = false;
        return Text(walk.Sample({ member }, Shut, ms));
    };
    CHECK_EQ(landed(6000), std::string("dojo_vp_land guid=101 spot=a dist=0.00 ms=6000\n"));
    CHECK_EQ(landed(6001), std::string("dojo_vp_land guid=101 spot=a dist=na ms=6001\n"));
}

DOJO_TEST(VortexPinnacleWalkTimesAFallFromTheLastFloor)
{
    Walk walk;
    walk.Sample({ On(101, Island::A) }, Shut, 1000);
    walk.Sample({ Falling(101) }, Shut, 1200);
    CHECK_EQ(walk.VoidMsMax(), uint64_t(200));  // from the last sample with a floor: it errs long
    walk.Sample({ Falling(101) }, Shut, 1400);
    walk.Sample({ On(101, Island::A) }, Shut, 1600);
    CHECK_EQ(walk.VoidMsMax(), uint64_t(600));
    // A shorter fall changes nothing, and two falls are not one.
    walk.Sample({ Falling(101) }, Shut, 1800);
    walk.Sample({ On(101, Island::A) }, Shut, 2000);
    CHECK_EQ(walk.VoidMsMax(), uint64_t(600));
    // The dead fall free of charge, and one who left the instance fell nowhere meanwhile.
    walk.Sample({ Fallen(101) }, Shut, 2200);
    walk.Sample({ Fallen(101) }, Shut, 9000);
    walk.Sample({}, Shut, 9200);
    walk.Sample({}, Shut, 60000);
    CHECK_EQ(walk.VoidMsMax(), uint64_t(600));
    // It came in at some moment after the sample without it: back over the void, it falls from there.
    walk.Sample({ Falling(101) }, Shut, 60200);
    walk.Sample({ Falling(101) }, Shut, 61000);
    CHECK_EQ(walk.VoidMsMax(), uint64_t(1000));
}

DOJO_TEST(VortexPinnacleWalkTimesAFallFromTheRunsOpen)
{
    Walk walk;
    walk.Sample({ Falling(101), On(102, Island::A) }, Shut, 200);  // the run's first sample
    walk.Sample({ Falling(101), On(102, Island::A) }, Shut, 5100);
    walk.Sample({ On(101, Island::A), On(102, Island::A) }, Shut, 5150);
    CHECK_EQ(walk.VoidMsMax(), uint64_t(5150));
}

DOJO_TEST(VortexPinnacleWalkTimesAFallToItsMembersLeaving)
{
    Walk walk;
    walk.Sample({ On(101, Island::A), On(102, Island::A) }, Shut, 1000);
    walk.Sample({ Falling(101), On(102, Island::A) }, Shut, 1200);
    walk.Sample({ On(102, Island::A) }, Shut, 6100);  // it left at some moment before this sample
    CHECK_EQ(walk.VoidMsMax(), uint64_t(5100));
    walk.Sample({ On(102, Island::A) }, Shut, 9000);
    CHECK_EQ(walk.VoidMsMax(), uint64_t(5100));
}

DOJO_TEST(VortexPinnacleRunTimesAFallToItsClose)
{
    // The longest fall on the mech line, with 101 falling from its sample at 1000 and landed at `lands`, if ever.
    auto longest = [](std::optional<uint64_t> lands, uint64_t close)
    {
        Rig rig;
        rig.Tick(1000);
        rig.world.members[0] = Falling(101);
        rig.Tick(1200);
        if (lands)
        {
            rig.world.members[0] = On(101, Island::A);
            rig.Tick(*lands);
        }
        rig.Close(close);
        return rig.Mech({ "void_ms_max" });
    };
    CHECK_EQ(longest(2400, 90000), std::string("1400"));
    CHECK_EQ(longest(std::nullopt, 6100), std::string("5100"));  // nobody saw it end: it lasts to the close
}

DOJO_TEST(VortexPinnacleRunWritesHowEachPullEnded)
{
    Rig rig;
    rig.Set(Boss::Ertan, Enc::InProgress, 1000);
    rig.run.TankLoss(5000, 10000);
    rig.world.bossHp[0] = 1.5;
    rig.Tick(1200);
    CHECK_EQ(rig.Set(Boss::Ertan, Enc::Done, 11000),
             std::string("dojo_vp_fight boss=ertan pull=1 result=kill ms=10000 tank_loss_pct_s=5.00\n"
                         "dojo_vp_end boss=ertan pull=1 result=kill ms=10000 hp_pct=1.50 alive=5\n"));
    rig.Set(Boss::Altairus, Enc::InProgress, 20000);
    rig.world.bossHp[1] = 41.25;
    rig.world.members = { Fallen(101), Fallen(102) };
    rig.Tick(20200);
    CHECK_EQ(rig.Set(Boss::Altairus, Enc::NotStarted, 21000),
             std::string("dojo_vp_fight boss=altairus pull=1 result=wipe ms=1000 tank_loss_pct_s=0.00\n"
                         "dojo_vp_end boss=altairus pull=1 result=wipe ms=1000 hp_pct=41.25 alive=0\n"));
    // A wipe with a member alive is a reset; one nobody sampled is unknown.
    rig.Set(Boss::Altairus, Enc::InProgress, 40000);
    rig.world.members = { Fallen(101), On(102, Island::B) };
    rig.Tick(40200);
    CHECK_EQ(rig.Set(Boss::Altairus, Enc::Fail, 41000),
             std::string("dojo_vp_fight boss=altairus pull=2 result=wipe ms=1000 tank_loss_pct_s=0.00\n"
                         "dojo_vp_end boss=altairus pull=2 result=reset ms=1000 hp_pct=41.25 alive=1\n"));
    rig.Set(Boss::Altairus, Enc::InProgress, 60000);
    CHECK_EQ(rig.Set(Boss::Altairus, Enc::NotStarted, 60100),
             std::string("dojo_vp_fight boss=altairus pull=3 result=wipe ms=100 tank_loss_pct_s=0.00\n"
                         "dojo_vp_end boss=altairus pull=3 result=unknown ms=100 hp_pct=na alive=na\n"));
    // The run closes on a pull: lost.
    rig.Set(Boss::Altairus, Enc::InProgress, 80000);
    rig.Tick(80200);
    rig.Close(81000);
    CHECK_EQ(rig.closing, std::string("dojo_vp_fight boss=altairus pull=4 result=wipe ms=1000 tank_loss_pct_s=0.00\n"
                                      "dojo_vp_end boss=altairus pull=4 result=lost ms=1000 hp_pct=41.25 alive=1\n"));
    CHECK_EQ(rig.Mech({ "done_mask" }), std::string("1"));
}

DOJO_TEST(VortexPinnacleRunEndsAPullOnceTheWholePartyIsDead)
{
    auto const pulled = []
    {
        Rig rig;
        rig.Set(Boss::Altairus, Enc::InProgress, 20000);
        rig.world.bossHp[1] = 41.25;
        rig.world.members = { Fallen(101), Fallen(102) };
        rig.Tick(28000);
        rig.world.bossHp[1] = 100.0;
        rig.world.members = { On(101, Island::B), On(102, Island::B) };  // raised where they lay
        rig.Tick(43000);
        return rig;
    };
    Rig left = pulled();  // the encounter stayed on, and the party left it
    left.Close(44000);
    CHECK_EQ(left.closing, std::string("dojo_vp_fight boss=altairus pull=1 result=wipe ms=24000 tank_loss_pct_s=0.00\n"
                                       "dojo_vp_end boss=altairus pull=1 result=wipe ms=8000 hp_pct=41.25 alive=0\n"));
    Rig ended = pulled();  // it ended itself: still a wipe, at its own time
    CHECK_EQ(ended.Set(Boss::Altairus, Enc::Fail, 44000),
             std::string("dojo_vp_fight boss=altairus pull=1 result=wipe ms=24000 tank_loss_pct_s=0.00\n"
                         "dojo_vp_end boss=altairus pull=1 result=wipe ms=24000 hp_pct=41.25 alive=0\n"));
    Rig won = pulled();
    CHECK_EQ(won.Set(Boss::Altairus, Enc::Done, 44000),
             std::string("dojo_vp_fight boss=altairus pull=1 result=kill ms=24000 tank_loss_pct_s=0.00\n"
                         "dojo_vp_end boss=altairus pull=1 result=kill ms=24000 hp_pct=100.00 alive=2\n"));
}

DOJO_TEST(VortexPinnacleRunCountsAKillPullsCastsOnly)
{
    Rig rig;
    auto fight = [&rig]
    {
        auto times = [](int n, auto&& call)
        {
            for (int i = 0; i < n; ++i)
                call();
        };
        times(3, [&rig] { rig.run.CastDone(EdgeVisual); });
        times(2, [&rig] { rig.run.CastDone(EdgeCheck); });
        times(3, [&rig] { rig.run.CastDone(Breath); });
        rig.run.CastDone(BreathDamage);
        times(4, [&rig] { rig.run.CastDone(Supremacy); });
        rig.run.CastStarted(BreathDamage);
        rig.run.CastStarted(BreathDamage);
        rig.run.CastStarted(Breath);
        times(5, [&rig] { rig.run.EdgeCast(true); });
        times(4, [&rig] { rig.run.EdgeCast(false); });
        rig.run.AuraApplied(EdgeAura, ErtanEntry);
        rig.run.AuraApplied(EdgeAura, ErtansVortex);
        times(4, [&rig] { rig.run.AuraApplied(CallTheWind, AirCurrent); });
        rig.run.AuraApplied(CallTheWind, AltairusEntry);
        for (uint32_t const entry : { ErtansVortex, ErtansVortex, InvisibleStalker, StormTarget, UnstableField,
                                      GroundingField, SkyfallStar, SkyfallStar, SkyfallStar, AirCurrent })
            rig.run.Summoned(entry);
    };
    fight();  // nobody engaged: nothing
    rig.Set(Boss::Ertan, Enc::InProgress, 1000);
    fight();
    rig.Set(Boss::Ertan, Enc::NotStarted, 2000);  // a wipe's counts are gone
    rig.Set(Boss::Ertan, Enc::InProgress, 3000);
    fight();
    rig.Set(Boss::Ertan, Enc::Done, 4000);
    fight();
    rig.Set(Boss::Altairus, Enc::InProgress, 5000);
    fight();
    rig.Set(Boss::Altairus, Enc::Done, 6000);
    rig.Set(Boss::Asaad, Enc::InProgress, 7000);
    fight();
    rig.Set(Boss::Asaad, Enc::Done, 8000);
    rig.Close(20000);
    CHECK_EQ(rig.Mech({ "ert_visuals", "ert_auras", "ert_checks", "ert_edge_avoidable", "ert_edge_held" }),
             std::string("3 1 2 4 5"));
    CHECK_EQ(rig.Mech({ "alt_breaths", "alt_breath_casts", "alt_breath_done", "alt_winds" }), std::string("3 2 1 4"));
    CHECK_EQ(rig.Mech({ "asa_supremacies", "asa_fields", "asa_stars" }), std::string("4 1 3"));
    CHECK_EQ(rig.Mech({ "summoned_ertan", "summoned_altairus", "summoned_asaad" }), std::string("2 1 6"));
    CHECK_EQ(rig.Mech({ "done_mask" }), std::string("7"));
}

DOJO_TEST(VortexPinnacleRunLeavesABossNobodyKilledNa)
{
    Rig rig;
    rig.Set(Boss::Ertan, Enc::InProgress, 1000);
    rig.run.CastDone(EdgeVisual);
    rig.Set(Boss::Ertan, Enc::NotStarted, 2000);
    rig.Pull(Boss::Altairus, 3000, 4000);
    rig.Tick(9000);
    rig.Close(10000);
    CHECK_EQ(rig.Mech({ "ert_visuals", "trash_dead_ertan", "alt_breaths", "trash_dead_altairus", "asa_stars" }),
             std::string("na na 0 0 na"));
    CHECK_EQ(rig.Mech({ "done_mask", "gale_casts", "void_ms_max", "instance" }), std::string("2 0 0 77"));
}

DOJO_TEST(VortexPinnacleRunCountsHitsInTheirBosssPull)
{
    Rig rig;
    auto hit = [&rig](uint32_t spell, bool aimed = false, uint32_t maxHealth = 20000)
    { return Txt(rig.run.MemberHit({ spell, 3, Role::Dps, 46007, 0, 0.0 }, aimed, 5000, maxHealth, Open + 3500)); };
    CHECK_EQ(hit(CycloneShield), std::string("<none>"));
    rig.Set(Boss::Ertan, Enc::InProgress, 1000);
    CHECK_EQ(hit(CycloneShield), std::string("dojo_vp_hit spell=86292 victim=3 role=dps src=46007 ms=2500 pct=25.00"));
    CHECK_EQ(hit(EdgeDamage), std::string("dojo_vp_hit spell=86309 victim=3 role=dps src=46007 ms=2500 pct=25.00"));
    CHECK_EQ(hit(CycloneShield, false, 0), std::string("<none>"));  // counted, though it has no share to write
    CHECK_EQ(hit(LightningBlast), std::string("<none>"));
    CHECK_EQ(hit(EdgeCheck), std::string("<none>"));
    CHECK_EQ(hit(EdgeStrike), std::string("<none>"));  // its hit is a script's, never damage
    rig.Set(Boss::Ertan, Enc::Done, 5000);
    rig.Set(Boss::Altairus, Enc::InProgress, 6000);
    hit(LightningBlast);
    hit(BreathDamage, true);  // its own target
    hit(BreathDamage);
    hit(BreathDamage);
    rig.Set(Boss::Altairus, Enc::Done, 7000);
    rig.Set(Boss::Asaad, Enc::InProgress, 8000);
    hit(Supremacy);
    hit(CycloneShield);
    rig.Set(Boss::Asaad, Enc::Done, 9000);
    rig.Close(20000);
    CHECK_EQ(rig.Mech({ "ert_vortex_hits", "ert_edge_avoidable", "alt_blast_hits", "alt_breath_others",
                        "asa_supremacy_hits" }),
             std::string("2 0 1 2 1"));
}

DOJO_TEST(VortexPinnacleRunReadsTheSafeAreaTenSecondsIn)
{
    // The flag of a kill in which these members got 88350, with the party's state and the sample's time as given, the
    // later ones after that sample and before the next.
    auto safe = [](std::vector<uint32_t> const& reached, std::vector<MemberSample> const& party, uint64_t sample,
                   std::vector<uint32_t> const& later = {}, uint64_t after = 100)
    {
        Rig rig;
        rig.Set(Boss::Altairus, Enc::InProgress, 1000);
        for (uint32_t const guid : reached)
            rig.run.SafeAreaOn(guid, Open + 2000);
        rig.world.members = party;
        rig.Tick(sample);
        for (uint32_t const guid : later)
            rig.run.SafeAreaOn(guid, Open + sample + after);
        rig.Tick(sample + after + 100);
        rig.Set(Boss::Altairus, Enc::Done, 60000);
        rig.Close(70000);
        return rig.Mech({ "alt_safe_10s" });
    };
    std::vector<MemberSample> const two = { On(101, Island::B), On(102, Island::B) };
    CHECK_EQ(safe({ 101, 102 }, two, 11000), std::string("1"));
    CHECK_EQ(safe({ 101 }, two, 11000), std::string("0"));
    CHECK_EQ(safe({ 101 }, two, 11000, { 102 }), std::string("0"));  // it came after the ten seconds
    CHECK_EQ(safe({ 101 }, two, 10900, { 102 }), std::string("1"));  // and here with their last ms
    // A map that stalls has no sample between: what came after the ten seconds still came too late.
    CHECK_EQ(safe({ 101 }, two, 10900, { 102 }, 101), std::string("0"));
    CHECK_EQ(safe({}, two, 10800, { 101, 102 }, 2200), std::string("0"));
    CHECK_EQ(safe({ 101 }, { On(101, Island::B), Fallen(102) }, 11000), std::string("1"));  // the dead need none
    CHECK_EQ(safe({}, { Fallen(101), Fallen(102) }, 11000), std::string("0"));              // nobody left to have it
}

DOJO_TEST(VortexPinnacleRunReadsTheSafeAreaAtAnEarlierKill)
{
    Rig rig;
    rig.Set(Boss::Altairus, Enc::InProgress, 1000);
    for (uint32_t guid = 101; guid <= 105; ++guid)
        rig.run.SafeAreaOn(guid, Open + 2000);
    rig.Tick(3000);
    rig.Set(Boss::Altairus, Enc::Done, 4000);
    rig.Close(20000);
    CHECK_EQ(rig.Mech({ "alt_safe_10s" }), std::string("1"));
}

DOJO_TEST(VortexPinnacleRunReadsTheAirCurrentsTenSecondsAfterAPull)
{
    Rig rig;
    rig.Tick(0);
    rig.Pull(Boss::Altairus, 1000, 60000, Enc::NotStarted);
    rig.world.currents = { { 1, false }, { 2, true }, { 9, true } };  // one replaced, one missing
    CHECK_EQ(rig.Tick(69900), std::string(""));
    CHECK_EQ(rig.Tick(70000), std::string("dojo_vp_currents pull=1 result=wipe carrying=2 changed=2\n"));
    CHECK_EQ(rig.Tick(70200), std::string(""));  // once
    // The next pull has the currents of its own engage. Pulled again too soon, the reading comes at that engage.
    rig.world.currents = { { 1, false }, { 2, false }, { 9, false }, { 10, false } };
    rig.Pull(Boss::Altairus, 100000, 110000, Enc::NotStarted);
    CHECK_EQ(rig.Set(Boss::Altairus, Enc::InProgress, 115000),
             std::string("dojo_vp_currents pull=2 result=wipe carrying=0 changed=0\n"));
    rig.world.currents[2].guid = 3;  // one of the first pull's in place of the third's 9
    rig.Set(Boss::Altairus, Enc::Done, 200000);
    CHECK_EQ(rig.Tick(210000), std::string("dojo_vp_currents pull=3 result=kill carrying=0 changed=1\n"));
    // Another boss's pull has none, and a run that closes sooner writes none.
    rig.Pull(Boss::Asaad, 300000, 400000);
    CHECK_EQ(rig.Tick(420000), std::string(""));
    Rig early;
    early.Pull(Boss::Altairus, 1000, 60000, Enc::NotStarted);
    early.Close(65000);
    CHECK_EQ(early.closing + early.Mech({ "done_mask" }), std::string("0"));
}

DOJO_TEST(VortexPinnacleRunCountsAGaleItsHitQuieted)
{
    // Hits on gale 7 at these times, its phase at each sample as given: gale_hits and gale_quiets.
    struct Step
    {
        uint64_t ms;
        bool hit;
        bool quiet;
    };
    auto quiets = [](std::vector<Step> const& steps, uint64_t gale = 7)
    {
        Rig rig;
        for (Step const& step : steps)
        {
            if (step.hit)
            {
                rig.run.GaleHit(gale, Open + step.ms);
                continue;
            }
            rig.world.gales = { { 7, step.quiet } };
            rig.Tick(step.ms);
        }
        rig.Close(90000);
        return rig.Mech({ "gale_hits", "gale_quiets" });
    };
    CHECK_EQ(quiets({ { 1000, false, false }, { 1100, true, false }, { 1200, false, true } }), std::string("1 1"));
    CHECK_EQ(quiets({ { 1000, false, false }, { 1100, true, false }, { 1200, false, false }, { 2100, false, true } }),
             std::string("1 1"));
    CHECK_EQ(quiets({ { 1000, false, false }, { 1100, true, false }, { 1200, false, false }, { 2200, false, true } }),
             std::string("1 0"));  // over a second later
    CHECK_EQ(quiets({ { 1000, false, true }, { 1100, true, false }, { 1200, false, true } }),
             std::string("1 0"));  // it was quiet before the hit
    CHECK_EQ(quiets({ { 1100, true, false }, { 1200, false, true } }), std::string("1 0"));  // nobody knows if it was
    CHECK_EQ(quiets({ { 1000, false, false }, { 1100, true, false }, { 1200, false, true } }, 8), std::string("1 0"));
    CHECK_EQ(quiets({ { 1000, false, false }, { 1100, true, false }, { 1200, false, true }, { 1400, false, true } }),
             std::string("1 1"));  // one hit counts once
}

DOJO_TEST(VortexPinnacleRunCountsTheGalesCastsAtAnyTime)
{
    Rig rig;
    rig.run.CastDone(GaleWeak);
    rig.run.CastDone(GaleStrong);
    rig.Set(Boss::Altairus, Enc::InProgress, 1000);
    rig.run.CastDone(GaleWeak);
    rig.Close(2000);
    CHECK_EQ(rig.Mech({ "gale_casts" }), std::string("3"));
}

DOJO_TEST(VortexPinnacleRunCountsWhatAKillLeavesFiveSecondsLater)
{
    Rig rig;
    rig.Pull(Boss::Ertan, 1000, 60000);
    rig.world.summons = { ErtansVortex, ErtansVortex, StormTarget };
    rig.Tick(64900);  // too early
    rig.world.summons = { ErtansVortex, StormTarget, AirCurrent };
    rig.Tick(65000);
    rig.world.summons.clear();
    rig.Tick(65200);  // read once
    rig.Pull(Boss::Asaad, 100000, 200000);
    rig.world.summons = { StormTarget, UnstableField, GroundingField, SkyfallStar, ErtansVortex, InvisibleStalker };
    rig.Tick(205000);
    rig.Pull(Boss::Altairus, 300000, 400000);
    rig.Close(404000);  // too soon for his
    CHECK_EQ(rig.Mech({ "summons_alive_5s_ertan", "summons_alive_5s_asaad", "summons_alive_5s_altairus" }),
             std::string("1 4 na"));
    CHECK_EQ(rig.Mech({ "trash_due_ertan", "trash_due_altairus", "trash_dead_altairus" }), std::string("0 na 0"));
}

DOJO_TEST(VortexPinnacleRunReadsWhatAKillLeavesAtItsClose)
{
    // Asaad dies at 61000, the last sample comes at 65900, and the last player leaves at `close`.
    auto left = [](uint64_t close)
    {
        Rig rig;
        rig.world.trash = { { Boss::Asaad, 1, true, 604800 } };
        rig.Pull(Boss::Asaad, 1000, 61000);
        rig.world.summons = { StormTarget };
        rig.Tick(65900);
        rig.world.summons = { StormTarget, SkyfallStar };
        rig.world.trash[0].dueInS = 7200;
        rig.Close(close);
        return rig.Mech({ "summons_alive_5s_asaad", "trash_due_asaad" });
    };
    CHECK_EQ(left(66000), std::string("2 1"));
    CHECK_EQ(left(65999), std::string("na na"));  // nobody can read five seconds after him any more
}

DOJO_TEST(VortexPinnacleRunWritesTheLinesDueAtItsClose)
{
    // A pull of Altairus wiped at 60000, a port at 65000 that never lands and a hit on gale 7 at 69950, with the last
    // sample at 69900: the close's lines and the gales that the hits quieted.
    auto due = [](uint64_t close)
    {
        Rig rig;
        rig.world.gales = { { 7, false } };
        rig.Pull(Boss::Altairus, 1000, 60000, Enc::NotStarted);
        rig.run.Port({ 101, std::nullopt, Place::CatchA, Island::A, {} }, Open + 65000);
        rig.world.members[0].teleporting = true;
        rig.Tick(69900);
        rig.run.GaleHit(7, Open + 69950);
        rig.world.gales = { { 7, true } };
        rig.world.currents[0].carrying = true;
        rig.Close(close);
        return rig.closing + rig.Mech({ "gale_quiets" });
    };
    CHECK_EQ(due(70000), std::string("dojo_vp_land guid=101 spot=a dist=na ms=70000\n"
                                     "dojo_vp_currents pull=1 result=wipe carrying=1 changed=0\n1"));
    CHECK_EQ(due(69999), std::string("1"));  // neither line is due yet
}

DOJO_TEST(VortexPinnacleRunEndsALostPullAsLastSampled)
{
    Rig rig;
    rig.Set(Boss::Asaad, Enc::InProgress, 1000);
    rig.world.bossHp[2] = 41.25;
    rig.Tick(1200);
    rig.world.bossHp[2] = std::nullopt;  // the world at the close says nothing about the pull
    rig.Close(2000);
    CHECK_EQ(rig.closing, std::string("dojo_vp_fight boss=asaad pull=1 result=wipe ms=1000 tank_loss_pct_s=0.00\n"
                                      "dojo_vp_end boss=asaad pull=1 result=lost ms=1000 hp_pct=41.25 alive=5\n"));
}

DOJO_TEST(VortexPinnacleRunFindsTheTrashThatWillComeBack)
{
    uint64_t const never = 604800;
    Rig rig;
    rig.world.trash = { { Boss::Ertan, 1, true, never },          { Boss::Ertan, 2, true, RespawnDueS },
                        { Boss::Ertan, 3, true, RespawnDueS - 1 }, { Boss::Ertan, 4, true, std::nullopt },
                        { Boss::Ertan, 5, true, never },          { Boss::Ertan, 6, true, never },
                        { Boss::Ertan, 7, false, std::nullopt },  { Boss::Altairus, 8, true, std::nullopt } };
    rig.Pull(Boss::Ertan, 1000, 60000);
    rig.world.trash[4].dead = false;            // 5 stands again
    rig.world.trash[5] = rig.world.trash[7];    // 6 is not among the group any more
    rig.world.trash[6].dead = true;             // 7 died after him: not of his done's dead
    rig.Tick(65000);
    rig.world.trash = { { Boss::Ertan, 7, true, 100 }, { Boss::Ertan, 9, false, std::nullopt },
                        { Boss::Altairus, 8, true, std::nullopt } };
    for (uint32_t guid = 1; guid <= 6; ++guid)
        rig.world.trash.push_back({ Boss::Ertan, guid, true, never });
    rig.Close(90000);
    CHECK_EQ(rig.Mech({ "trash_dead_ertan", "trash_due_ertan" }), std::string("6 4"));  // 3, 4, 5 and 6
    // At the close: the groups of dead bosses only, a living boss's trash may come back.
    CHECK_EQ(rig.Mech({ "trash_dead_end", "trash_due_end" }), std::string("7 1"));
}

DOJO_TEST(VortexPinnacleRunFindsTheTrashThatCameBackByTheClose)
{
    uint64_t const never = 604800;
    Rig rig;
    rig.world.trash = { { Boss::Ertan, 1, true, never }, { Boss::Ertan, 2, true, never },
                        { Boss::Ertan, 3, true, never }, { Boss::Ertan, 4, false, std::nullopt } };
    rig.Pull(Boss::Ertan, 1000, 60000);
    rig.Tick(65000);
    // 2 stands again, 3 is gone from the group, and 4 died after him: that death hides neither.
    rig.world.trash = { { Boss::Ertan, 1, true, never }, { Boss::Ertan, 2, false, std::nullopt },
                        { Boss::Ertan, 4, true, never } };
    rig.Close(90000);
    CHECK_EQ(rig.Mech({ "trash_dead_ertan", "trash_due_ertan" }), std::string("3 0"));
    CHECK_EQ(rig.Mech({ "trash_dead_end", "trash_due_end" }), std::string("2 2"));
}

DOJO_TEST(VortexPinnacleRunCountsATrashDeathUpToTheClose)
{
    // The instance gives trash that dies after its boss its long respawn in the death itself, before the core saves
    // it: however fresh the death, a respawn within a day is due.
    uint64_t const never = 604800;
    Rig rig;
    rig.world.trash = { { Boss::Ertan, 1, true, never } };
    rig.Pull(Boss::Ertan, 1000, 60000);
    rig.Tick(65000);
    rig.world.trash = { { Boss::Ertan, 1, true, never }, { Boss::Ertan, 2, true, 7200 },
                        { Boss::Ertan, 3, true, never } };
    rig.Close(90000);
    CHECK_EQ(rig.Mech({ "trash_dead_end", "trash_due_end" }), std::string("3 1"));
}

DOJO_TEST(VortexPinnacleRunNamesADeadBosssTrashAddedAgain)
{
    Rig rig;
    CHECK_EQ(Txt(rig.run.Added(Boss::Ertan, 5404001, Open + 500)), std::string("<none>"));
    rig.Pull(Boss::Ertan, 1000, 60000);
    CHECK_EQ(Txt(rig.run.Added(Boss::Ertan, 5404001, Open + 61000)),
             std::string("dojo_vp_back boss=ertan guid=5404001 ms=61000"));
    CHECK_EQ(Txt(rig.run.Added(Boss::Altairus, 5404020, Open + 61000)), std::string("<none>"));
}

DOJO_TEST(VortexPinnacleRunWritesLootGoldAndXp)
{
    Rig rig;
    rig.run.Entered(9001, 83);
    rig.run.Entered(9002, 84);
    rig.run.Entered(9001, 85);  // back in: its number and level stay
    CHECK_EQ(rig.run.Number(9002).value_or(0), 2u);
    CHECK(!rig.run.Number(9003).has_value());
    rig.run.MemberDown(9002);
    CHECK_EQ(Txt(rig.run.Died({ 45912, true, true, true, { 33470 }, 2000, false })),
             std::string("dojo_vp_gold entry=45912 summon=0 copper=2000 items=33470"));
    rig.run.MemberUp(9002);
    CHECK_EQ(Txt(rig.run.Died({ 45912, false, true, true, {}, 2000, false })), std::string("<none>"));  // not theirs
    CHECK_EQ(Txt(rig.run.Died({ 45915, true, true, false, {}, 50, false })), std::string("<none>"));    // no elite
    CHECK_EQ(Txt(rig.run.Died({ ErtanEntry, true, true, true, { 55830 }, 0, false })), std::string("<none>"));
    rig.run.Credited(ErtanEntry, 5);
    rig.run.Credited(45912, 3);
    rig.run.KillRate(9001, 0.0);
    rig.run.XpGained(9001, 700);
    rig.run.XpGained(9003, 700);
    rig.Close(90000);
    CHECK_EQ(rig.closing, std::string("dojo_vp_loot boss=ertan items=55830 credit=5\n"
                                      "dojo_vp_xp member=1 level=83 gained=700 gained5=0 dead_kills=0 paying_kills=3\n"
                                      "dojo_vp_xp member=2 level=84 gained=0 gained5=0 dead_kills=1 paying_kills=3\n"));
}

DOJO_TEST(VortexPinnacleRunAddsUpFiveMembersXp)
{
    double const five = Dojo::Tjs::FiveMemberRate;  // the core's rate for a party of five, and at half of it 50 is 100
    Rig rig;
    rig.run.Entered(9001, 83);
    rig.run.KillRate(9001, five);
    rig.run.XpGained(9001, 700);
    rig.run.KillRate(9001, five / 2);
    rig.run.XpGained(9001, 50);
    rig.run.XpGained(9001, 9);  // a kill's rate pays its one amount: a quest's has none
    rig.Close(90000);
    CHECK_EQ(rig.closing,
             std::string("dojo_vp_xp member=1 level=83 gained=759 gained5=800 dead_kills=0 paying_kills=0\n"));
}

DOJO_TEST(VortexPinnacleRunCountsTheKillsThatPayTheDead)
{
    Rig rig;
    auto kill = [&rig](bool xp) { rig.run.Died({ 45912, true, xp, false, {}, 0, false }); };
    rig.run.Entered(9001, 83);
    rig.run.Entered(9002, 83, false);  // it comes in dead
    kill(true);
    kill(false);  // it gives no XP: it pays nobody
    rig.run.MemberDown(9001);
    kill(true);
    rig.run.Entered(9001, 83);  // back in alive
    kill(true);
    rig.Close(90000);
    CHECK_EQ(rig.closing, std::string("dojo_vp_xp member=1 level=83 gained=0 gained5=0 dead_kills=1 paying_kills=3\n"
                                      "dojo_vp_xp member=2 level=83 gained=0 gained5=0 dead_kills=3 paying_kills=3\n"));
}

DOJO_TEST(VortexPinnacleRunNamesASummonsGoldAndABosssFirstLoot)
{
    Rig rig;
    CHECK_EQ(Txt(rig.run.Died({ 45704, true, false, true, {}, 5, true })),
             std::string("dojo_vp_gold entry=45704 summon=1 copper=5 items="));
    rig.run.Died({ ErtanEntry, true, true, true, { 55830 }, 0, false });
    rig.run.Died({ ErtanEntry, true, true, true, { 55834 }, 0, false });
    rig.Close(90000);
    CHECK_EQ(rig.closing, std::string("dojo_vp_loot boss=ertan items=55830 credit=0\n"));
}

DOJO_TEST(VortexPinnacleRunKnowsTheBossesSummons)
{
    for (uint32_t const entry :
         { ErtansVortex, InvisibleStalker, StormTarget, UnstableField, GroundingField, SkyfallStar })
        CHECK(BossSummon(entry));
    for (uint32_t const entry : { AirCurrent, ErtanEntry, AltairusEntry, AsaadEntry, 0u })
        CHECK(!BossSummon(entry));
}

DOJO_TEST(VortexPinnacleRunKnowsTheSpellsWhoseHitsItCounts)
{
    for (uint32_t const spell : { EdgeDamage, CycloneShield, LightningBlast, BreathDamage, Supremacy })
        CHECK(HitSpell(spell));
    // The casts behind them, and a gale's gust: none of these hits is counted.
    for (uint32_t const spell : { EdgeStrike, EdgeCheck, Breath, GaleStrong, GaleWeak, 0u })
        CHECK(!HitSpell(spell));
}

DOJO_TEST(VortexPinnacleRunIsOverAtItsClose)
{
    Rig rig;
    CHECK_EQ(rig.run.Opened(), std::string("dojo_vp_open instance=77"));
    CHECK_EQ(rig.run.Instance(), 77u);
    rig.Pull(Boss::Ertan, 1000, 60000);
    rig.Close(70000);
    CHECK(rig.run.Closed());
    rig.world.members = Party(Island::A);  // a party back in the instance is no longer this run's
    std::string const after = rig.Tick(80000) + rig.Set(Boss::Altairus, Enc::InProgress, 81000) +
                              Text(rig.run.Close(rig.states, rig.world, Open + 82000)) +
                              Txt(rig.run.Added(Boss::Ertan, 5404001, Open + 83000)) +
                              Txt(rig.run.Port({ 101, std::nullopt, Place::Arrival, Island::A, {} }, Open + 84000));
    CHECK_EQ(after, std::string("<none><none>"));
}
