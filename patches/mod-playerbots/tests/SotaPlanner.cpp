// Game-free: SotaPlan.h/.cpp come from the patched module and include no game header.
#include "SotaPlan.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <vector>
#include <initializer_list>
using namespace Sota;
namespace
{
int checks = 0, failures = 0;
void Check(bool pass, char const* what)
{
    ++checks;
    if (!pass)
    {
        ++failures;
        std::fprintf(stderr, "sota plan regression: %s\n", what);
    }
}
bool Near(Vec3 a, Vec3 b, float tol)
{
    return std::fabs(a.x - b.x) <= tol && std::fabs(a.y - b.y) <= tol && std::fabs(a.z - b.z) <= tol;
}
GateMask Mask(std::initializer_list<Gate> gates) { GateMask m = 0; for (Gate g : gates) m |= Bit(g); return m; }
// One check of the exhaustive sweep, naming the mask when it fails.
void CheckMask(bool pass, unsigned mask, char const* what)
{
    if (pass)
    {
        Check(true, what);
        return;
    }
    char line[160];
    std::snprintf(line, sizeof(line), "destroyed mask 0x%02x: %s", mask, what);
    Check(false, line);
}
// NextGate sends this lane to that gate (not to the relic).
bool Gives(GateMask destroyed, Lane lane, Gate gate)
{
    Objective const next = NextGate(destroyed, lane);
    return !next.relic && next.gate == gate;
}
}
void TestReaders();
void TestNextGate();
void TestGeometry();
void TestBoxes();
void TestProgress();
void TestRoles();
int main()
{
    TestReaders();
    TestNextGate();
    TestGeometry();
    TestBoxes();
    TestProgress();
    TestRoles();
    // later tasks add their Test* calls here
    if (failures)
        return 1;
    std::printf("sota plan: ok (%d checks)\n", checks);
    return 0;
}

void TestReaders()
{
    // The Titan Relic carries the attackers' faction (BG_SA_Factions); anything else is the swap window.
    Check(AttackersFromRelicFaction(true, 1732) == Side::Alliance, "relic faction 1732 did not read as Alliance");
    Check(AttackersFromRelicFaction(true, 1735) == Side::Horde, "relic faction 1735 did not read as Horde");
    Check(AttackersFromRelicFaction(true, 35) == Side::None, "a neutral relic named attackers");
    Check(AttackersFromRelicFaction(false, 1732) == Side::None, "a missing relic named attackers");

    // Banner entries: Alliance 191306/191308/191310, Horde one less; the flagpole 191311 belongs to nobody.
    Check(BannerOwner(191308) == Side::Alliance, "banner 191308 is not Alliance");
    Check(BannerOwner(191307) == Side::Horde, "banner 191307 is not Horde");
    Check(BannerOwner(191304) == Side::None, "entry 191304 read as a banner owner");
    Check(BannerOwner(191306) == Side::Alliance && BannerOwner(191310) == Side::Alliance,
          "banners 191306/191310 are not Alliance");
    Check(BannerOwner(191305) == Side::Horde && BannerOwner(191309) == Side::Horde,
          "banners 191305/191309 are not Horde");
    Check(BannerOwner(191311) == Side::None, "the flagpole 191311 read as a banner owner");

    struct BannerFact { std::uint32_t entry; Banner banner; };
    BannerFact const banners[] = {{191307, Banner::West}, {191308, Banner::West}, {191305, Banner::East},
                                  {191306, Banner::East}, {191309, Banner::Central}, {191310, Banner::Central}};
    for (BannerFact const& fact : banners)
    {
        Banner banner = fact.banner == Banner::West ? Banner::East : Banner::West;  // wrong on purpose
        Check(BannerFromEntry(fact.entry, banner) && banner == fact.banner, "a banner entry mapped to the wrong flag");
    }
    Banner untouched = Banner::Central;
    Check(!BannerFromEntry(190722, untouched), "gate entry 190722 read as a banner");
    Check(!BannerFromEntry(191311, untouched), "the flagpole 191311 read as a banner");

    for (std::uint32_t entry = 193182; entry <= 193185; ++entry)
        Check(IsBoatEntry(entry), "a SotA boat entry was not recognised");
    Check(!IsBoatEntry(193186), "entry 193186 read as a boat");
    Check(!IsBoatEntry(190722), "gate entry 190722 read as a boat");

    // StaticTransport with a pause: active sails to the pause point and waits; ready goes on round to the start.
    Check(BoatPhaseOf(false, 60133, 0) == BoatPhase::Idle, "a boat waiting at its start is not Idle");
    Check(BoatPhaseOf(true, 60133, 30000) == BoatPhase::Sailing, "a boat half-way out is not Sailing");
    Check(BoatPhaseOf(true, 60133, 60133) == BoatPhase::Docked, "a boat at its pause point is not Docked");
    Check(BoatPhaseOf(false, 60133, 70000) == BoatPhase::Returning, "a boat past its pause point is not Returning");
    Check(BoatPhaseOf(true, 60133, 70000) == BoatPhase::Docked, "an active boat past its pause point is not Docked");
    Check(BoatPhaseOf(false, 60133, 30000) == BoatPhase::Idle, "a ready boat short of its pause point is not Idle");
    Check(BoatPhaseOf(true, 0, 30000) == BoatPhase::Sailing, "a boat without a pause point is not Sailing");

    struct GateFact { Gate gate; Vec3 pos; float facing; char const* what; };
    GateFact const gates[] = {
        {Gate::Green, {1411.57f, 108.163f, 28.692f}, 5.441f, "green gate position or facing"},
        {Gate::Yellow, {1055.452f, -108.1f, 82.134f}, 0.034f, "yellow gate position or facing"},
        {Gate::Blue, {1431.3413f, -219.437f, 30.893f}, 0.9736f, "blue gate position or facing"},
        {Gate::Red, {1227.667f, -212.555f, 55.372f}, 0.5023f, "red gate position or facing"},
        {Gate::Purple, {1214.681f, 81.21f, 53.413f}, 5.745f, "purple gate position or facing"},
        {Gate::Chamber, {878.555f, -108.2f, 117.845f}, 0.0f, "chamber gate position or facing"}};
    for (GateFact const& fact : gates)
        Check(Near(GatePos(fact.gate), fact.pos, 0.001f) && std::fabs(GateFacing(fact.gate) - fact.facing) <= 0.001f,
              fact.what);

    Snapshot snapshot;
    Check(Destroyed(snapshot) == 0, "a fresh snapshot has destroyed gates");
    snapshot.gates[std::size_t(Gate::Green)].destroyed = true;
    snapshot.gates[std::size_t(Gate::Chamber)].destroyed = true;
    Check(Destroyed(snapshot) == Mask({Gate::Green, Gate::Chamber}), "Destroyed misread the gate flags");
}

void TestNextGate()
{
    Check(Gives(0, Lane::West, Gate::Green), "nothing down: west did not start at green");
    Check(Gives(0, Lane::East, Gate::Blue), "nothing down: east did not start at blue");
    Check(Gives(Mask({Gate::Green, Gate::Blue}), Lane::West, Gate::Purple), "both outer gates down: west not purple");
    Check(Gives(Mask({Gate::Green, Gate::Blue}), Lane::East, Gate::Red), "both outer gates down: east not red");
    for (Lane lane : {Lane::West, Lane::East})
    {
        Check(Gives(Mask({Gate::Green}), lane, Gate::Purple), "green down: not purple");
        Check(Gives(Mask({Gate::Blue}), lane, Gate::Red), "blue down: not red");
        Check(Gives(Mask({Gate::Green, Gate::Purple}), lane, Gate::Yellow), "west lane open: not yellow");
        Check(Gives(Mask({Gate::Blue, Gate::Red}), lane, Gate::Yellow), "east lane open: not yellow");
        Check(Gives(Mask({Gate::Green, Gate::Blue, Gate::Red}), lane, Gate::Yellow), "the deeper east lane lost");
        Check(Gives(Mask({Gate::Green, Gate::Blue, Gate::Purple}), lane, Gate::Yellow), "the deeper west lane lost");
        Check(Gives(Mask({Gate::Green, Gate::Purple, Gate::Yellow}), lane, Gate::Chamber), "yellow down: not chamber");
        Check(NextGate(Mask({Gate::Green, Gate::Purple, Gate::Yellow, Gate::Chamber}), lane).relic,
              "chamber down: not the relic");
    }
    GateMask const impossible = Mask({Gate::Yellow, Gate::Chamber});
    Check(Gives(impossible, Lane::West, Gate::Green), "inner gates down alone: west not green");
    Check(Gives(impossible, Lane::East, Gate::Blue), "inner gates down alone: east not blue");

    // Only the gate behind an open breach can be reached, whatever the core has unlocked.
    Check(!Reachable(Gate::Purple, 0) && Reachable(Gate::Purple, Mask({Gate::Green})), "purple reachability");
    Check(!Reachable(Gate::Red, Mask({Gate::Green})) && Reachable(Gate::Red, Mask({Gate::Blue})), "red reachability");
    Check(!Reachable(Gate::Yellow, Mask({Gate::Green, Gate::Red})), "yellow reached through two half-open lanes");
    Check(!Reachable(Gate::Chamber, Mask({Gate::Yellow})), "the chamber reached past intact outer gates");
    Check(Reachable(Gate::Chamber, Mask({Gate::Blue, Gate::Red, Gate::Yellow})), "the chamber unreachable");

    for (unsigned m = 0; m < 64; ++m)
    {
        GateMask const mask = GateMask(m);
        bool const g = (mask & Bit(Gate::Green)) != 0, y = (mask & Bit(Gate::Yellow)) != 0;
        bool const b = (mask & Bit(Gate::Blue)) != 0, r = (mask & Bit(Gate::Red)) != 0;
        bool const p = (mask & Bit(Gate::Purple)) != 0, c = (mask & Bit(Gate::Chamber)) != 0;
        CheckMask(RelicUsable(mask) == (c && y && (r || p) && (g || b)), m, "RelicUsable differs from the core rule");
        CheckMask(BannerOpen(Banner::West, mask) == (g || b), m, "the west banner differs from the core rule");
        CheckMask(BannerOpen(Banner::East, mask) == (g || b), m, "the east banner differs from the core rule");
        CheckMask(BannerOpen(Banner::Central, mask) == ((r || p) && (g || b)), m,
                  "the central banner differs from the core rule");
        for (Lane lane : {Lane::West, Lane::East})
        {
            Objective const next = NextGate(mask, lane);
            CheckMask(next.relic == RelicUsable(mask), m, "NextGate's relic differs from RelicUsable");
            if (!next.relic)
                CheckMask((mask & Bit(next.gate)) == 0 && Reachable(next.gate, mask), m,
                          "NextGate chose a destroyed or unreachable gate");
        }
    }
}

namespace
{
constexpr Gate AllGates[GateCount] = {Gate::Green, Gate::Yellow, Gate::Blue, Gate::Red, Gate::Purple, Gate::Chamber};
Vec3 Along(Gate g, float distance, float z)
{
    Vec3 const pos = GatePos(g);
    float const f = GateFacing(g);
    return {pos.x + distance * std::cos(f), pos.y + distance * std::sin(f), z};
}
// A point `across` yd along the gate's width axis from the centre line.
Vec3 Across(Gate g, float distance, float across, float z)
{
    Vec3 const pos = GatePos(g);
    float const f = GateFacing(g);
    return {pos.x + distance * std::cos(f) - across * std::sin(f),
            pos.y + distance * std::sin(f) + across * std::cos(f), z};
}
bool Exact(Vec3 a, Vec3 b) { return a.x == b.x && a.y == b.y && a.z == b.z; }
}

void TestGeometry()
{
    // Stand-offs: gate + 15 yd on the facing, appendix A within 0.02, z exact.
    Vec3 const standOffs[GateCount] = {{1421.56f, 96.97f, 27.07f},   {1070.44f, -107.59f, 79.23f},
                                       {1439.78f, -207.03f, 29.81f}, {1240.81f, -205.33f, 53.08f},
                                       {1227.56f, 73.52f, 50.57f},   {893.55f, -108.2f, 109.34f}};
    for (Gate g : AllGates)
    {
        Vec3 const pos = GatePos(g);
        float const f = GateFacing(g);
        Vec3 const so = StandOff(g);
        Check(std::fabs(so.x - (pos.x + 15.0f * std::cos(f))) <= 0.02f &&
                  std::fabs(so.y - (pos.y + 15.0f * std::sin(f))) <= 0.02f,
              "stand-off is not the gate plus 15 yd on its facing");
        Vec3 const want = standOffs[std::size_t(g)];
        Check(std::fabs(so.x - want.x) <= 0.02f && std::fabs(so.y - want.y) <= 0.02f && so.z == want.z,
              "stand-off differs from appendix A");
        Vec3 const ram = RamSpot(g);
        Check(std::fabs(ram.x - (pos.x + 10.85f * std::cos(f))) <= 0.02f &&
                  std::fabs(ram.y - (pos.y + 10.85f * std::sin(f))) <= 0.02f && ram.z == so.z,
              "ram spot is not 10.85 yd out at the stand-off height");
        Vec3 const post = Post(g);
        Vec3 const healer = HealerPost(g);
        Check(std::fabs(post.x - (pos.x - 8.0f * std::cos(f))) <= 0.02f &&
                  std::fabs(post.y - (pos.y - 8.0f * std::sin(f))) <= 0.02f && post.z == Inside(g).z,
              "post is not 8 yd inside the gate");
        Check(std::fabs(healer.x - (pos.x - 18.0f * std::cos(f))) <= 0.02f &&
                  std::fabs(healer.y - (pos.y - 18.0f * std::sin(f))) <= 0.02f && healer.z == Inside(g).z,
              "healer post is not 18 yd inside the gate");
    }

    // iCore's approach and inside pairs, exact.
    Vec3 const approach[GateCount] = {{1416.897f, 102.194f, 28.770f}, {1063.447f, -107.828f, 81.331f},
                                      {1435.840f, -212.822f, 30.725f}, {1234.679f, -208.703f, 55.128f},
                                      {1221.550f, 77.109f, 52.760f},   {886.555f, -108.200f, 110.144f}};
    Vec3 const inside[GateCount] = {{1401.582f, 119.354f, 31.248f}, {1040.461f, -108.610f, 85.306f},
                                    {1422.906f, -231.841f, 31.179f}, {1214.520f, -219.777f, 56.362f},
                                    {1201.801f, 88.899f, 54.649f},   {863.555f, -108.200f, 110.317f}};
    for (Gate g : AllGates)
    {
        Check(Exact(Approach(g), approach[std::size_t(g)]), "approach differs from iCore's pair");
        Check(Exact(Inside(g), inside[std::size_t(g)]), "inside differs from iCore's pair");
    }

    // Checkpoints exist for Blue, Red and Yellow only.
    Vec3 cp;
    Check(Checkpoint(Gate::Blue, cp) && Exact(cp, {1460.0f, -220.0f, 31.078f}), "blue checkpoint");
    Check(Checkpoint(Gate::Red, cp) && Exact(cp, {1275.0f, -215.0f, 35.2f}), "red checkpoint");
    Check(Checkpoint(Gate::Yellow, cp) && Exact(cp, {1177.0f, 55.0f, 63.485f}), "yellow checkpoint");
    Check(!Checkpoint(Gate::Green, cp) && !Checkpoint(Gate::Purple, cp) && !Checkpoint(Gate::Chamber, cp),
          "green, purple or chamber has a checkpoint");

    // Drive waypoints.
    Vec3 yellowCp;
    Checkpoint(Gate::Yellow, yellowCp);
    Vec3 blueCp;
    Checkpoint(Gate::Blue, blueCp);
    Check(Exact(DriveWaypoint(Gate::Yellow, Inside(Gate::Purple)), yellowCp),
          "from purple inside, yellow's first stop");
    Check(Exact(DriveWaypoint(Gate::Yellow, Inside(Gate::Red)), StandOff(Gate::Yellow)),
          "from red inside, yellow's stand-off");
    Check(Exact(DriveWaypoint(Gate::Blue, DemolisherSpawn(0)), blueCp), "from beach demolisher 1, blue's checkpoint");
    Check(Exact(DriveWaypoint(Gate::Blue, blueCp), StandOff(Gate::Blue)), "from the blue checkpoint, the stand-off");
    Check(Exact(DriveWaypoint(Gate::Green, DemolisherSpawn(2)), StandOff(Gate::Green)), "green has no checkpoint");

    // Middle-wall drops.
    Drop const west = MiddleDrop(Lane::West);
    Drop const east = MiddleDrop(Lane::East);
    Check(Exact(west.top, {1209.248f, 56.502f, 64.739f}) && Exact(west.bottom, {1214.400f, 53.427f, 53.409f}),
          "west drop");
    Check(Exact(east.top, {1247.196f, -231.492f, 66.720f}) && Exact(east.bottom, {1253.418f, -230.356f, 56.010f}),
          "east drop");

    // Cannons, demolishers, banners.
    Gate const cannonGates[10] = {Gate::Green,  Gate::Green, Gate::Yellow, Gate::Yellow, Gate::Blue,
                                  Gate::Blue,   Gate::Red,   Gate::Red,    Gate::Purple, Gate::Purple};
    for (std::size_t k = 0; k < 10; ++k)
        Check(CannonGate(k) == cannonGates[k], "cannon belongs to the wrong gate");
    Vec3 const cannons[10] = {{1436.429f, 110.05f, 41.407f}, {1404.902f, 84.758f, 41.183f},
                              {1068.693f, -86.951f, 93.81f}, {1068.83f, -127.56f, 96.45f},
                              {1422.115f, -196.433f, 42.183f}, {1454.887f, -220.454f, 41.956f},
                              {1232.345f, -187.517f, 66.945f}, {1249.634f, -224.189f, 66.72f},
                              {1236.213f, 92.287f, 64.965f}, {1215.11f, 57.772f, 64.739f}};
    for (std::size_t k = 0; k < 10; ++k)
        Check(Exact(CannonPos(k), cannons[k]), "cannon position differs from appendix A");
    Vec3 const demolishers[8] = {{1611.598f, -117.270f, 8.719f}, {1575.563f, -158.422f, 5.024f},
                                 {1618.048f, 61.425f, 7.248f},   {1575.103f, 98.873f, 2.830f},
                                 {1371.056f, -317.071f, 35.007f}, {1424.035f, -260.195f, 31.084f},
                                 {1353.140f, 223.745f, 35.265f}, {1404.810f, 197.027f, 32.046f}};
    for (std::size_t k = 0; k < 8; ++k)
        Check(Exact(DemolisherSpawn(k), demolishers[k]), "demolisher spawn differs from appendix A");
    Check(Exact(BannerPos(Banner::East), {1338.859f, -153.327f, 30.895f}), "east banner");
    Check(Exact(BannerPos(Banner::West), {1309.192f, 9.416f, 30.893f}), "west banner");
    Check(Exact(BannerPos(Banner::Central), {1215.108f, -65.716f, 70.084f}), "central banner");

    Check(LaneOf({0.0f, 1.0f, 0.0f}) == Lane::West, "y > 0 is not West");
    Check(LaneOf({0.0f, -1.0f, 0.0f}) == Lane::East, "y < 0 is not East");
    Check(Dist2d({0.0f, 0.0f, 5.0f}, {3.0f, 4.0f, -9.0f}) == 5.0f, "Dist2d ignores z");
    Check(DefendOuterGates, "defenders post at the outer gates by default");

    // Probe routes: at least 30, unique names, vehicles end at a reachable gate's spot.
    std::vector<ProbeRoute> const routes = ProbeRoutes();
    Check(routes.size() >= 30, "fewer than 30 probe routes");
    for (std::size_t i = 0; i < routes.size(); ++i)
    {
        for (std::size_t j = i + 1; j < routes.size(); ++j)
            Check(std::strcmp(routes[i].name, routes[j].name) != 0, "duplicate probe route name");
        if (!routes[i].vehicle)
            continue;
        bool endsAtReachableGate = false;
        for (Gate g : AllGates)
        {
            Vec3 point;
            bool const hit = Exact(routes[i].to, StandOff(g)) || Exact(routes[i].to, RamSpot(g)) ||
                             (Checkpoint(g, point) && Exact(routes[i].to, point));
            if (hit && Reachable(g, routes[i].destroyed))
                endsAtReachableGate = true;
        }
        Check(endsAtReachableGate, routes[i].name);
    }
}

void TestBoxes()
{
    for (Gate g : AllGates)
    {
        bool const chamber = g == Gate::Chamber;
        float const z = GatePos(g).z;
        float const widthLimit = chamber ? 22.06f : 15.23f;
        Check(SegmentCrossesGate(Along(g, 20.0f, z + 5.0f), Along(g, -20.0f, z + 5.0f), g, 0.0f),
              "a segment through the gate does not cross");
        Check(!SegmentCrossesGate(Across(g, 20.0f, 25.0f, z + 5.0f), Across(g, -20.0f, 25.0f, z + 5.0f), g, 0.0f),
              "a segment 25 yd to the side crosses");
        float const over = chamber ? z + 20.0f : z + 40.0f;
        Check(!SegmentCrossesGate(Along(g, 20.0f, over), Along(g, -20.0f, over), g, 0.0f),
              "a segment over the gate crosses");
        float const side = widthLimit + 0.37f;
        Check(!SegmentCrossesGate(Across(g, 20.0f, side, z + 5.0f), Across(g, -20.0f, side, z + 5.0f), g, 0.0f),
              "a segment just past the width crosses at radius 0");
        Check(SegmentCrossesGate(Across(g, 20.0f, side, z + 5.0f), Across(g, -20.0f, side, z + 5.0f), g, 1.0f),
              "a segment just past the width does not cross at radius 1");
        float const inner = -side + 0.74f;
        Check(SegmentCrossesGate(Across(g, 20.0f, inner, z + 5.0f), Across(g, -20.0f, inner, z + 5.0f), g, 0.0f),
              "a segment just inside the far edge does not cross");
        Check(SegmentCrossesGate(Across(g, 20.0f, 20.0f, z + 5.0f), Across(g, -20.0f, 20.0f, z + 5.0f), g, 0.0f) ==
                  chamber,
              "20 yd to the side: only the chamber door is that wide");
    }
    // 15.6 yd to the side (the brief's figure) on the +width side.
    for (Gate g : AllGates)
    {
        if (g == Gate::Chamber)
            continue;
        float const z = GatePos(g).z + 5.0f;
        Check(SegmentCrossesGate(Across(g, 20.0f, 15.6f, z), Across(g, -20.0f, 15.6f, z), g, 1.0f), "15.6 at radius 1");
        Check(!SegmentCrossesGate(Across(g, 20.0f, 15.6f, z), Across(g, -20.0f, 15.6f, z), g, 0.0f),
              "15.6 at radius 0");
        // The mirror side, past minY: the box is asymmetric (-15.15..15.23).
        Check(SegmentCrossesGate(Across(g, 20.0f, -15.6f, z), Across(g, -20.0f, -15.6f, z), g, 1.0f),
              "-15.6 at radius 1");
        Check(!SegmentCrossesGate(Across(g, 20.0f, -15.6f, z), Across(g, -20.0f, -15.6f, z), g, 0.0f),
              "-15.6 at radius 0");
        // Between the two limits (-15.15 and 15.23) the sides differ, so swapped minY and maxY would fail here.
        Check(SegmentCrossesGate(Across(g, 20.0f, 15.2f, z), Across(g, -20.0f, 15.2f, z), g, 0.0f),
              "+15.2 at radius 0");
        Check(!SegmentCrossesGate(Across(g, 20.0f, -15.2f, z), Across(g, -20.0f, -15.2f, z), g, 0.0f),
              "-15.2 at radius 0");
    }

    std::vector<Vec3> const path = {LateJoinBeach, StandOff(Gate::Green), StandOff(Gate::Purple)};
    Check(FirstCrossedGate(path, 0, 1.0f) == int(Gate::Green), "the first crossed gate is not green");
    Check(FirstCrossedGate(path, Mask({Gate::Green}), 1.0f) == -1, "a destroyed green still blocks the path");

    Check(Exact(HoldPoint(Gate::Green, LateJoinBeach), Approach(Gate::Green)), "outside green holds at the approach");
    Check(Exact(HoldPoint(Gate::Green, Inside(Gate::Green)), Inside(Gate::Green)), "inside green holds inside");
}

void TestProgress()
{
    Progress p;
    Check(!Stuck(p, 100.0f, 0), "stuck at the first sample");
    Check(!Stuck(p, 99.0f, 5000), "stuck after 5 s");
    Check(Stuck(p, 99.0f, 10001), "not stuck after 10 s without a 2 yd gain");
    Check(!Stuck(p, 97.0f, 10001), "a 2 yd gain did not reset");
    Check(!Stuck(p, 97.0f, 19000), "stuck 9 s after the reset");
    Check(Stuck(p, 97.0f, 20002), "not stuck 10 s after the reset");
}

namespace
{
Member Bot(std::uint64_t guid, Side side, Kind kind, Vec3 pos)
{
    Member m;
    m.guid = guid;
    m.side = side;
    m.kind = kind;
    m.pos = pos;
    m.bot = true;
    m.alive = true;
    return m;
}
struct Counts
{
    int drivers = 0, cappers = 0, escorts = 0, crew = 0, hunters = 0, healers = 0, none = 0;
};
Counts Count(std::vector<Role> const& roles)
{
    Counts c;
    for (Role r : roles)
    {
        switch (r)
        {
            case Role::Driver:
                ++c.drivers;
                break;
            case Role::Capper:
                ++c.cappers;
                break;
            case Role::Escort:
                ++c.escorts;
                break;
            case Role::Crew:
                ++c.crew;
                break;
            case Role::Hunter:
                ++c.hunters;
                break;
            case Role::Healer:
                ++c.healers;
                break;
            default:
                ++c.none;
                break;
        }
    }
    return c;
}
std::vector<Kind> Kinds(int melee, int healers)
{
    std::vector<Kind> k(static_cast<std::size_t>(melee), Kind::Melee);
    k.insert(k.end(), static_cast<std::size_t>(healers), Kind::Healer);
    return k;
}
std::vector<bool> NoneSeated(std::size_t n) { return std::vector<bool>(n, false); }
void Att(int n, int w, int d, int c, int e, char const* what)
{
    std::vector<Role> const r = DealRoles(Kinds(n, 0), NoneSeated(static_cast<std::size_t>(n)), true, w, 0);
    Counts const k = Count(r);
    Check(k.drivers == d && k.cappers == c && k.escorts == e && k.none == 0, what);
}
// Mixed side in rank order: tanks, melee, ranged, then healers.
std::vector<Kind> Mixed(int tanks, int melee, int ranged, int healers)
{
    std::vector<Kind> k(static_cast<std::size_t>(tanks), Kind::Tank);
    k.insert(k.end(), static_cast<std::size_t>(melee), Kind::Melee);
    k.insert(k.end(), static_cast<std::size_t>(ranged), Kind::Ranged);
    k.insert(k.end(), static_cast<std::size_t>(healers), Kind::Healer);
    return k;
}
}  // namespace

void TestRoles()
{
    Vec3 const at{0.0f, 0.0f, 0.0f};
    Snapshot s;
    s.members.push_back(Bot(9, Side::Alliance, Kind::Healer, at));
    s.members.push_back(Bot(7, Side::Alliance, Kind::Ranged, at));
    s.members.push_back(Bot(5, Side::Alliance, Kind::Melee, at));
    s.members.push_back(Bot(3, Side::Alliance, Kind::Tank, at));
    s.members.push_back(Bot(2, Side::Alliance, Kind::Melee, at));
    Member owner = Bot(1, Side::Alliance, Kind::Tank, at);
    owner.bot = false;
    s.members.push_back(owner);
    Member dead = Bot(4, Side::Alliance, Kind::Tank, at);
    dead.alive = false;
    s.members.push_back(dead);
    Member stay = Bot(6, Side::Alliance, Kind::Tank, at);
    stay.commanded = true;
    s.members.push_back(stay);
    s.members.push_back(Bot(8, Side::Horde, Kind::Tank, at));

    // RanksSkipRealPlayers
    std::vector<std::uint64_t> const att = Rank(s, Side::Alliance, true);
    Check(att == std::vector<std::uint64_t>({3, 2, 5, 7, 9}),
          "RanksSkipRealPlayers: attacker order, no player, dead or commanded");
    std::vector<std::uint64_t> const def = Rank(s, Side::Alliance, false);
    Check(def == std::vector<std::uint64_t>({7, 2, 5, 3, 9}), "RanksSkipRealPlayers: defender order");
    Check(Rank(s, Side::Horde, true) == std::vector<std::uint64_t>({8}), "RanksSkipRealPlayers: only own side");
    Check(Rank(Snapshot(), Side::Alliance, true).empty(), "RanksSkipRealPlayers: empty snapshot");

    // attacker counts {drivers, cappers, escorts}
    Att(1, 0, 1, 0, 0, "attackers n=1");
    Att(2, 0, 1, 1, 0, "attackers n=2");
    Att(5, 0, 1, 1, 3, "attackers n=5");
    Att(6, 0, 1, 2, 3, "attackers n=6");
    Att(7, 0, 1, 2, 4, "attackers n=7");
    Att(8, 0, 2, 2, 4, "attackers n=8");
    Att(11, 0, 2, 2, 7, "attackers n=11");
    Att(12, 0, 4, 2, 6, "attackers n=12");
    Att(15, 0, 4, 2, 9, "attackers n=15");
    Att(15, 1, 6, 2, 7, "attackers 1 workshop");
    Att(15, 2, 8, 2, 5, "attackers 2 workshops");
    Att(15, 3, 8, 2, 5, "attackers 3 workshops capped at 8");

    // TinyAndHealerSides
    {
        std::vector<Role> const r = DealRoles(Kinds(12, 3), NoneSeated(15), true, 0, 0);
        bool healersEscort = true, firstFour = true;
        for (std::size_t i = 12; i < 15; ++i)
            healersEscort = healersEscort && r[i] == Role::Escort;
        for (std::size_t i = 0; i < 4; ++i)
            firstFour = firstFour && r[i] == Role::Driver;
        Check(healersEscort, "TinyAndHealerSides: attacking healers escort");
        Check(firstFour && Count(r).drivers == 4, "TinyAndHealerSides: drivers are the first 4 ranks");
        Counts const c = Count(DealRoles(Kinds(0, 5), NoneSeated(5), true, 2, 0));
        Check(c.drivers == 0 && c.cappers == 0 && c.escorts == 5, "TinyAndHealerSides: 5 attacking healers {0,0,5}");
        Counts const d = Count(DealRoles(Kinds(0, 5), NoneSeated(5), false, 0, 4));
        Check(d.crew == 0 && d.hunters == 0 && d.healers == 5, "TinyAndHealerSides: 5 defending healers");
        Counts const one = Count(DealRoles(Kinds(0, 1), {false}, true, 0, 0));
        Check(one.escorts == 1 && one.drivers == 0, "TinyAndHealerSides: lone healer attacker escorts");
        Check(DealRoles({}, {}, true, 0, 0).empty() && DealRoles({}, {}, false, 0, 4).empty(),
              "TinyAndHealerSides: empty side deals nothing");
        Counts const lone = Count(DealRoles(Kinds(1, 0), {false}, false, 0, 4));
        Check(lone.crew == 1, "TinyAndHealerSides: one defender takes a cannon");
        Counts const noSeats = Count(DealRoles(Kinds(1, 0), {false}, false, 0, 0));
        Check(noSeats.crew == 0 && noSeats.hunters == 1, "TinyAndHealerSides: one defender, no cannons, hunts");
    }

    // defenders
    {
        std::vector<Kind> const k = Kinds(12, 3);
        Counts const c = Count(DealRoles(k, NoneSeated(15), false, 0, 4));
        Check(c.crew == 4 && c.hunters == 8 && c.healers == 3, "defenders n=15 crew 4");
        Check(Count(DealRoles(k, NoneSeated(15), false, 0, 2)).crew == 2, "defenders crewSeats 2");
        Check(Count(DealRoles(k, NoneSeated(15), false, 0, 0)).crew == 0, "defenders crewSeats 0");
        Check(Count(DealRoles(Kinds(7, 0), NoneSeated(7), false, 0, 4)).crew == 2, "defenders n=7 crew 2");
    }

    // seated bots keep their role (R6)
    {
        std::vector<bool> seated = NoneSeated(15);
        seated[6] = true;
        std::vector<Role> const r = DealRoles(Kinds(15, 0), seated, true, 0, 0);
        Check(r[6] == Role::Driver && r[0] == Role::Driver && r[1] == Role::Driver && r[2] == Role::Driver &&
                  r[3] != Role::Driver,
              "seated rank 6 drives, ranks 0-2 drive, rank 3 does not");
        std::vector<bool> sh = NoneSeated(5);
        sh[4] = true;
        Check(DealRoles(Kinds(4, 1), sh, true, 0, 0)[4] != Role::Driver, "a seated healer never drives");
        std::vector<bool> sc = NoneSeated(15);
        sc[10] = true;
        std::vector<Role> const c = DealRoles(Kinds(15, 0), sc, false, 0, 4);
        Check(c[10] == Role::Crew && c[0] == Role::Crew && c[2] == Role::Crew && c[3] != Role::Crew,
              "seated defender keeps its cannon");
        Check(Count(c).crew == 4, "seated defender fills the crew quota");
    }

    // seated beyond the quota: the extra ones get rank-order roles
    {
        std::vector<bool> seated = NoneSeated(15);
        for (std::size_t i : {5u, 7u, 9u, 11u, 13u, 14u})
            seated[i] = true;  // six seated, four driver places
        std::vector<Role> const r = DealRoles(Kinds(15, 0), seated, true, 0, 0);
        Check(Count(r).drivers == 4, "seated beyond the quota: still 4 drivers");
        Check(r[5] == Role::Driver && r[7] == Role::Driver && r[9] == Role::Driver && r[11] == Role::Driver,
              "seated beyond the quota: the first four seated drive");
        Check(r[13] != Role::Driver && r[14] != Role::Driver && r[0] != Role::Driver,
              "seated beyond the quota: the rest are not drivers and rank 0 gives way");
        Check(r[0] == Role::Capper && r[1] == Role::Capper && r[2] == Role::Escort,
              "seated beyond the quota: unseated ranks deal cappers then escorts in order");
        // a short crew quota: crewSeats 2 with three seated defenders
        std::vector<bool> sd = NoneSeated(15);
        sd[8] = sd[9] = sd[12] = true;
        std::vector<Role> const c = DealRoles(Kinds(15, 0), sd, false, 0, 2);
        Check(Count(c).crew == 2 && c[8] == Role::Crew && c[9] == Role::Crew && c[12] == Role::Hunter &&
                  c[0] == Role::Hunter,
              "seated defenders against a short crew quota");
    }

    // stability (R4)
    for (int n = 13; n <= 15; ++n)
        for (int k = 0; k < n; ++k)
        {
            std::size_t const un = static_cast<std::size_t>(n);
            std::vector<Role> const full = DealRoles(Kinds(n, 0), NoneSeated(un), true, 1, 0);
            std::vector<Role> const less = DealRoles(Kinds(n - 1, 0), NoneSeated(un - 1), true, 1, 0);
            bool same = true;
            for (int i = 0; i < k; ++i)
                same = same && full[static_cast<std::size_t>(i)] == less[static_cast<std::size_t>(i)];
            Check(same, "stability: removing rank k leaves ranks below k unchanged");
        }

    // stability on a mixed side: 2 tanks, 4 melee, 4 ranged, 3 healers
    for (int attacking = 0; attacking < 2; ++attacking)
    {
        std::vector<Kind> const full = Mixed(2, 4, 4, 3);
        std::vector<Role> const before = DealRoles(full, NoneSeated(full.size()), attacking == 1, 0, 4);
        for (std::size_t k = 0; k < full.size(); ++k)
        {
            std::vector<Kind> less = full;
            less.erase(less.begin() + static_cast<std::ptrdiff_t>(k));
            std::vector<Role> const after = DealRoles(less, NoneSeated(less.size()), attacking == 1, 0, 4);
            bool same = true;
            for (std::size_t i = 0; i < k; ++i)
                same = same && before[i] == after[i];
            Check(same, "stability: mixed side, removing rank k leaves ranks below k unchanged");
            if (full[k] == Kind::Ranged)
                Check(Count(before).drivers == Count(after).drivers && Count(before).cappers == Count(after).cappers &&
                          Count(before).crew == Count(after).crew,
                      "stability: a ranged death leaves the driver, capper and crew counts unchanged");
        }
        // removing the first healer or the last ranged bot keeps every non-removed rank's role
        std::vector<Kind> noHealer = full;
        noHealer.erase(noHealer.begin() + 10);
        std::vector<Role> const a = DealRoles(noHealer, NoneSeated(noHealer.size()), attacking == 1, 0, 4);
        bool fighters = true;
        for (std::size_t i = 0; i < 10; ++i)
            fighters = fighters && a[i] == before[i];
        Check(fighters, "stability: a healer's death leaves every fighter's role unchanged");
    }

    // a snapshot through Rank into DealRoles
    {
        Snapshot big;
        std::uint64_t guid = 100;
        for (int i = 0; i < 12; ++i)
            big.members.push_back(Bot(guid++, Side::Horde, i < 2 ? Kind::Tank : Kind::Ranged, at));
        for (int i = 0; i < 3; ++i)
            big.members.push_back(Bot(guid++, Side::Horde, Kind::Healer, at));
        Member player = Bot(guid++, Side::Horde, Kind::Tank, at);
        player.bot = false;
        big.members.push_back(player);
        std::vector<std::uint64_t> const ranked = Rank(big, Side::Horde, true);
        Check(ranked.size() == 15, "snapshot to roles: the player is not ranked");
        std::vector<Kind> kinds;
        for (std::uint64_t g : ranked)
            for (Member const& m : big.members)
                if (m.guid == g)
                    kinds.push_back(m.kind);
        Counts const c = Count(DealRoles(kinds, NoneSeated(kinds.size()), true, 0, 0));
        Check(c.drivers == 4 && c.cappers == 2 && c.escorts == 9 && c.none == 0,
              "snapshot to roles: 15 ranked bots deal 4 drivers, 2 cappers, 9 escorts");
        Check(kinds[0] == Kind::Tank && kinds[1] == Kind::Tank && kinds[14] == Kind::Healer,
              "snapshot to roles: tanks lead and healers trail");
    }

    Check(LaneOfRank(0) == Lane::West && LaneOfRank(1) == Lane::East, "lane of rank 0 and 1");
    Check(LaneOfRank(3) == Lane::East && LaneOfRank(4) == Lane::West, "lane of rank 3 and 4");
}
