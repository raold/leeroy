// Game-free: SotaPlan.h/.cpp come from the patched module and include no game header.
#include "SotaPlan.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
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
void TestAssignment();
void TestAttackers();
void TestRegions();
void TestDefenders();
void TestMinute();
void TestTracker();
void TestExecutor();
void TestCarried();
void TestSwitch();
void TestLed();
int main()
{
    TestReaders();
    TestNextGate();
    TestGeometry();
    TestBoxes();
    TestProgress();
    TestRoles();
    TestAssignment();
    TestAttackers();
    TestRegions();
    TestDefenders();
    TestMinute();
    TestTracker();
    TestExecutor();
    TestCarried();
    TestSwitch();
    TestLed();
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
    // Both relic-floor routes walk through the chamber door, so each mask opens it: without the chamber bit the dojo
    // probe reads the doorway as a standing gate and fails a good path (Codex P2 on #593).
    for (char const* name : {"standoff-chamber-to-relic-floor", "defender-spawn-to-relic-floor"})
    {
        bool open = false;
        for (ProbeRoute const& route : routes)
            if (std::strcmp(route.name, name) == 0)
                open = !route.vehicle && Exact(route.to, RelicFloor) && (route.destroyed & Bit(Gate::Chamber)) != 0 &&
                       Reaches(RegionOf(route.from), RegionOf(route.to), route.destroyed, true);
        Check(open, name);
    }
    for (ProbeRoute const& route : routes)
        if (std::strcmp(route.name, "standoff-chamber-to-relic-floor") == 0)
            Check(route.destroyed == Mask({Gate::Green, Gate::Purple, Gate::Yellow, Gate::Chamber}),
                  "probe: standoff-chamber-to-relic-floor opens green, purple, yellow and the chamber");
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

    // seated beyond the quota: attackers all keep driving, defenders past it get rank-order roles
    {
        std::vector<bool> seated = NoneSeated(15);
        for (std::size_t i : {5u, 7u, 9u, 11u, 13u, 14u})
            seated[i] = true;  // six seated, four driver places
        std::vector<Role> const r = DealRoles(Kinds(15, 0), seated, true, 0, 0);
        Check(Count(r).drivers == 6, "seated beyond the quota: all six seated attackers drive");
        Check(r[5] == Role::Driver && r[7] == Role::Driver && r[9] == Role::Driver && r[11] == Role::Driver &&
                  r[13] == Role::Driver && r[14] == Role::Driver,
              "seated beyond the quota: every seated attacker keeps Driver");
        Check(r[0] != Role::Driver, "seated beyond the quota: no unseated rank drives, rank 0 gives way");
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

namespace
{
VehicleState Vehicle(Vec3 pos)
{
    VehicleState v;
    v.present = true;
    v.alive = true;
    v.selectable = true;
    v.pos = pos;
    return v;
}
// Beach demolishers 0-3 standing on their spawns, alive and selectable, in the live phase.
Snapshot Beach()
{
    Snapshot s;
    s.phase = Phase::Live;
    s.attackers = Side::Alliance;
    for (std::size_t i = 0; i < 4; ++i)
        s.demolishers[i] = Vehicle(DemolisherSpawn(i));
    return s;
}
void WithWorkshops(Snapshot& s)
{
    for (std::size_t i = 4; i < 8; ++i)
        s.demolishers[i] = Vehicle(DemolisherSpawn(i));
}
Member Driver(std::uint64_t guid, Vec3 pos) { return Bot(guid, Side::Alliance, Kind::Melee, pos); }
Member RealPlayer(std::uint64_t guid, Side side, Vec3 pos)
{
    Member m = Bot(guid, side, Kind::Melee, pos);
    m.bot = false;
    return m;
}
Pick MakePick(std::uint64_t guid, Lane lane)
{
    Pick p;
    p.guid = guid;
    p.lane = lane;
    return p;
}
bool Has(std::vector<Gate> const& gates, std::initializer_list<Gate> want)
{
    if (gates.size() != want.size())
        return false;
    std::size_t i = 0;
    for (Gate g : want)
        if (gates[i++] != g)
            return false;
    return true;
}
bool Distinct(std::vector<std::int8_t> const& slots)
{
    for (std::size_t i = 0; i < slots.size(); ++i)
        for (std::size_t j = i + 1; j < slots.size(); ++j)
            if (slots[i] >= 0 && slots[i] == slots[j])
                return false;
    return true;
}
Vec3 Dock() { return Vec3{1560.0f, -40.0f, 5.0f}; }
// Defender crews at their spawn, alive, with every cannon standing and free.
Snapshot Battery()
{
    Snapshot s;
    s.phase = Phase::Live;
    s.attackers = Side::Alliance;
    for (std::size_t i = 0; i < 10; ++i)
        s.cannons[i] = Vehicle(CannonPos(i));
    return s;
}
Member Crew(std::uint64_t guid) { return Bot(guid, Side::Horde, Kind::Ranged, DefenderSpawn); }
}  // namespace

void TestAssignment()
{
    // Four drivers W, E, W, E: the West ones take {2, 3}, the East ones {0, 1}.
    {
        Snapshot s = Beach();
        std::vector<Pick> picks;
        for (std::uint64_t g = 1; g <= 4; ++g)
        {
            s.members.push_back(Driver(g, Dock()));
            picks.push_back(MakePick(g, g % 2 ? Lane::West : Lane::East));
        }
        std::vector<std::int8_t> const a = AssignDemolishers(s, picks);
        Check(a.size() == 4 && Distinct(a), "drivers: four distinct slots");
        Check((a[0] == 2 || a[0] == 3) && (a[2] == 2 || a[2] == 3), "drivers: the West ones take slots 2 and 3");
        Check((a[1] == 0 || a[1] == 1) && (a[3] == 0 || a[3] == 1), "drivers: the East ones take slots 0 and 1");
    }
    // A driver seated in slot 1 keeps it, whatever its lane or position.
    {
        Snapshot s = Beach();
        s.demolishers[1].occupant = 5;
        Member seated = Driver(5, Dock());
        seated.seat = Seat::Demolisher;
        seated.slot = 1;
        s.members.push_back(seated);
        s.members.push_back(Driver(6, Dock()));
        std::vector<Pick> picks{MakePick(6, Lane::East), MakePick(5, Lane::West)};
        std::vector<std::int8_t> const a = AssignDemolishers(s, picks);
        Check(a[1] == 1, "drivers: a driver seated in slot 1 keeps it");
        Check(a[0] == 0, "drivers: the other East driver takes slot 0, not the seated one's");
    }
    // RealSeatIsTaken: another occupant (a real player) holds slot 0; a lone East driver gets 1.
    {
        Snapshot s = Beach();
        s.demolishers[0].occupant = 99;
        s.demolishers[0].occupantReal = true;
        s.members.push_back(Driver(1, Dock()));
        std::vector<Pick> picks{MakePick(1, Lane::East)};
        Check(AssignDemolishers(s, picks)[0] == 1, "RealSeatIsTaken: a slot held by someone else is skipped");
        s.demolishers[1].occupant = 98;
        std::vector<std::int8_t> const a = AssignDemolishers(s, picks);
        Check(a[0] == 2 || a[0] == 3, "RealSeatIsTaken: with both East seats held the driver crosses lanes");
    }
    // ReservedNearRealPlayer: an attacker 6 yd from slot 0 reserves it.
    {
        Snapshot s = Beach();
        Vec3 beside = DemolisherSpawn(0);
        beside.x -= 6.0f;
        s.members.push_back(RealPlayer(90, Side::Alliance, beside));
        s.members.push_back(Driver(1, Dock()));
        s.members.push_back(Driver(2, Dock()));
        std::vector<Pick> picks{MakePick(1, Lane::East), MakePick(2, Lane::East)};
        std::vector<std::int8_t> const a = AssignDemolishers(s, picks);
        Check(a[0] == 1, "ReservedNearRealPlayer: the first East driver gets slot 1");
        Check(a[1] == 2 || a[1] == 3, "ReservedNearRealPlayer: the second takes the nearest other-lane slot, not 0");
        // 11 yd away does not reserve; a defender or a dead player never does.
        s.members[0].pos.x -= 5.0f;
        Check(AssignDemolishers(s, picks) == std::vector<std::int8_t>({0, 1}),
              "ReservedNearRealPlayer: 11 yd away reserves nothing");
        s.members[0].pos = beside;
        s.members[0].side = Side::Horde;
        Check(AssignDemolishers(s, picks) == std::vector<std::int8_t>({0, 1}),
              "ReservedNearRealPlayer: a real defender does not reserve a demolisher");
        s.members[0].side = Side::Alliance;
        s.members[0].alive = false;
        Check(AssignDemolishers(s, picks) == std::vector<std::int8_t>({0, 1}),
              "ReservedNearRealPlayer: a dead player reserves nothing");
    }
    // Dead or absent demolishers are skipped; unselectable ones only in Warmup.
    {
        Snapshot s = Beach();
        s.demolishers[0].alive = false;
        s.demolishers[1].present = false;
        s.members.push_back(Driver(1, Dock()));
        std::vector<Pick> picks{MakePick(1, Lane::East)};
        std::int8_t const a = AssignDemolishers(s, picks)[0];
        Check(a == 2 || a == 3, "demolishers: dead and absent ones are skipped");
        s = Beach();
        for (std::size_t i = 0; i < 4; ++i)
            s.demolishers[i].selectable = false;
        s.members.push_back(Driver(1, Dock()));
        Check(AssignDemolishers(s, picks)[0] == -1, "demolishers: unselectable ones are not assignable when live");
        s.phase = Phase::Warmup;
        Check(AssignDemolishers(s, picks)[0] >= 0, "demolishers: unselectable ones are assignable in Warmup");
    }
    // Workshops: six drivers fill the four beach slots and take two workshop demolishers.
    {
        Snapshot s = Beach();
        WithWorkshops(s);
        std::vector<Pick> picks;
        for (std::uint64_t g = 1; g <= 6; ++g)
        {
            s.members.push_back(Driver(g, Dock()));
            picks.push_back(MakePick(g, g % 2 ? Lane::West : Lane::East));
        }
        std::vector<std::int8_t> const a = AssignDemolishers(s, picks);
        int workshop = 0;
        for (std::int8_t slot : a)
            workshop += slot >= 4;
        Check(Distinct(a) && workshop == 2 && a[4] >= 0 && a[5] >= 0, "workshops: drivers 5 and 6 get workshop slots");
        std::vector<Pick> none;
        Check(AssignDemolishers(s, none).empty(), "demolishers: no drivers, no slots");
        Check(AssignDemolishers(Snapshot(), picks) == std::vector<std::int8_t>(6, -1),
              "demolishers: an empty snapshot gives nobody a slot");
    }
    // EscortsIgnoreWhoDrives: the planner's escort path never asks the assignment, and a real driver only
    // removes his own demolisher; the bots' choices are the same with or without him seated.
    {
        Snapshot s = Beach();
        s.members.push_back(Driver(1, Dock()));
        s.members.push_back(Driver(2, Dock()));
        std::vector<Pick> picks{MakePick(1, Lane::East), MakePick(2, Lane::West)};
        std::vector<std::int8_t> const without = AssignDemolishers(s, picks);
        s.demolishers[3].occupant = 90;
        s.demolishers[3].occupantReal = true;
        s.members.push_back(RealPlayer(90, Side::Alliance, DemolisherSpawn(3)));
        s.members.back().seat = Seat::Demolisher;
        s.members.back().slot = 3;
        std::vector<std::int8_t> const with = AssignDemolishers(s, picks);
        Check(with == without && with[1] == 2,
              "EscortsIgnoreWhoDrives: a real driver costs only his own seat");
        s.demolishers[2].occupant = 91;
        s.demolishers[2].occupantReal = true;
        std::vector<std::int8_t> const both = AssignDemolishers(s, picks);
        Check(Distinct(both) && both[0] >= 0 && both[1] >= 0 && both[1] <= 1,
              "EscortsIgnoreWhoDrives: with both West seats real, the West driver crosses to a free East seat");
    }

    // The reserve radius is inclusive, and the distance is to where the demolisher stands now.
    {
        Snapshot s = Beach();
        s.demolishers[0].pos = Vec3{100.0f, 0.0f, 0.0f};
        s.members.push_back(RealPlayer(90, Side::Alliance, Vec3{110.0f, 0.0f, 0.0f}));
        s.members.push_back(Driver(1, Vec3{100.0f, 0.0f, 0.0f}));
        std::vector<Pick> picks{MakePick(1, Lane::East)};
        Check(AssignDemolishers(s, picks)[0] == 1, "ReservedNearRealPlayer: a real player at exactly 10 yd reserves it");
        s.members[0].pos.x = 110.01f;
        Check(AssignDemolishers(s, picks)[0] == 0, "ReservedNearRealPlayer: 10.01 yd away does not");
    }
    // A demolisher left away from its spawn is ranked where it stands, not where it spawned.
    {
        Snapshot s = Beach();
        s.demolishers[0].pos = Vec3{1500.0f, -300.0f, 5.0f};
        s.members.push_back(Driver(1, DemolisherSpawn(0)));
        std::vector<Pick> picks{MakePick(1, Lane::East)};
        Check(AssignDemolishers(s, picks)[0] == 1, "demolishers: a moved demolisher is ranked by where it stands");
        s = Beach();
        s.demolishers[3].pos = DemolisherSpawn(0);
        s.demolishers[3].pos.x += 2.0f;
        s.members.push_back(Driver(1, DemolisherSpawn(0)));
        Check(AssignDemolishers(s, picks)[0] == 0, "demolishers: the nearest standing one wins");
        std::vector<Pick> west{MakePick(1, Lane::West)};
        Check(AssignDemolishers(s, west)[0] == 2, "demolishers: the lane is read from where it stands");
    }
    // A member's seat and slot count as seated while the vehicle's occupant has not caught up.
    {
        Snapshot s = Beach();
        Member seated = Driver(5, Dock());
        seated.seat = Seat::Demolisher;
        seated.slot = 2;
        s.members.push_back(seated);
        std::vector<Pick> picks{MakePick(5, Lane::East)};
        Check(AssignDemolishers(s, picks)[0] == 2, "demolishers: a member's seat and slot count while occupant is 0");
        s.demolishers[2].occupant = 77;
        Check(AssignDemolishers(s, picks)[0] != 2, "demolishers: a slot another occupant holds is not kept");
    }

    // AttackedGates.
    Check(Has(AttackedGates(0), {Gate::Green, Gate::Blue}), "attacked: round start is Green and Blue");
    Check(Has(AttackedGates(Mask({Gate::Green})), {Gate::Purple}), "attacked: Green down leaves only Purple");
    Check(Has(AttackedGates(Mask({Gate::Blue})), {Gate::Red}), "attacked: Blue down leaves only Red");
    Check(Has(AttackedGates(Mask({Gate::Green, Gate::Blue})), {Gate::Purple, Gate::Red}),
          "attacked: both outer gates down give Purple and Red");
    Check(Has(AttackedGates(Mask({Gate::Green, Gate::Purple})), {Gate::Yellow}),
          "attacked: an open West lane gives Yellow");
    Check(Has(AttackedGates(Mask({Gate::Green, Gate::Purple, Gate::Yellow})), {Gate::Chamber}),
          "attacked: Yellow down gives the chamber");
    Check(AttackedGates(Mask({Gate::Green, Gate::Purple, Gate::Yellow, Gate::Chamber})).empty(),
          "attacked: with the relic usable no gate is attacked");
    {
        std::vector<Gate> const g = AttackedGates(Mask({Gate::Green, Gate::Purple}));
        Check(g.size() == 1, "attacked: the gates are distinct");
    }

    // AssignCannons with Green and Blue attacked: slots 0, 1, 4, 5.
    std::vector<Gate> const outer{Gate::Green, Gate::Blue};
    {
        Snapshot s = Battery();
        std::vector<std::uint64_t> crews;
        for (std::uint64_t g = 1; g <= 4; ++g)
        {
            s.members.push_back(Crew(g));
            crews.push_back(g);
        }
        std::vector<std::int8_t> const a = AssignCannons(s, crews, outer);
        bool set = Distinct(a);
        for (std::int8_t slot : a)
            set = set && (slot == 0 || slot == 1 || slot == 4 || slot == 5);
        Check(set, "cannons: four crews take cannons 0, 1, 4 and 5, one each");
        // crews standing at their cannons are dealt exactly those, in rank order
        std::int8_t const want[4] = {0, 1, 4, 5};
        for (std::size_t i = 0; i < 4; ++i)
            s.members[i].pos = CannonPos(static_cast<std::size_t>(want[i]));
        std::vector<std::int8_t> const b = AssignCannons(s, crews, outer);
        Check(b[0] == 0 && b[1] == 1 && b[2] == 4 && b[3] == 5,
              "cannons: crews at their guns get 0, 1, 4, 5 in rank order");
        // a fifth crew has no cannon
        s.members.push_back(Crew(5));
        crews.push_back(5);
        Check(AssignCannons(s, crews, outer)[4] == -1, "cannons: a fifth crew gets none");
        // cannons at gates not attacked are never dealt
        std::vector<std::int8_t> const c = AssignCannons(s, crews, std::vector<Gate>{Gate::Yellow});
        Check(c[0] == 2 || c[0] == 3, "cannons: only cannons of an attacked gate are dealt");
    }
    // A dead cannon, and one with a real defender within 10 yd, are skipped.
    {
        Snapshot s = Battery();
        s.cannons[0].alive = false;
        Vec3 beside = CannonPos(1);
        beside.x += 9.0f;
        s.members.push_back(RealPlayer(90, Side::Horde, beside));
        for (std::uint64_t g = 1; g <= 4; ++g)
            s.members.push_back(Crew(g));
        std::vector<std::uint64_t> crews{1, 2, 3, 4};
        std::vector<std::int8_t> const a = AssignCannons(s, crews, outer);
        bool clean = Distinct(a);
        int given = 0;
        for (std::int8_t slot : a)
        {
            clean = clean && slot != 0 && slot != 1;
            given += slot >= 0;
        }
        Check(clean && given == 2, "cannons: a dead cannon and one a real defender stands beside are skipped");
        Check(CrewSeats(s, outer) == 2, "CrewSeats: a dead cannon and one beside a real defender do not count");
        // a real defender who sits in a cannon holds it
        s.members[0].pos = Vec3{0.0f, 0.0f, 0.0f};
        s.cannons[1].occupant = 90;
        s.cannons[1].occupantReal = true;
        Check(AssignCannons(s, crews, outer)[0] != 1, "cannons: a cannon a real defender sits in is never dealt");
        Check(CrewSeats(s, outer) == 2, "CrewSeats: a cannon a real defender sits in does not count");
        // an attacker standing beside a cannon does not hold it
        s.members[0] = RealPlayer(90, Side::Alliance, CannonPos(4));
        s.cannons[1].occupant = 0;
        s.cannons[1].occupantReal = false;
        Check(CrewSeats(s, outer) == 3, "CrewSeats: a real attacker beside a cannon does not hold it");
    }
    // A crew seated at cannon 5 keeps it while Blue is attacked.
    {
        Snapshot s = Battery();
        s.cannons[5].occupant = 1;
        Member seated = Crew(1);
        seated.seat = Seat::Cannon;
        seated.slot = 5;
        s.members.push_back(seated);
        std::vector<std::uint64_t> crews{1};
        Check(AssignCannons(s, crews, outer)[0] == 5,
              "cannons: a crew seated at cannon 5 keeps it while Blue is attacked");
        // Only Purple attacked. Fixture: Purple cannons 8 and 9 stand, free. F8 (the algorithm wins over the prose):
        // the seated crew is dealt a Purple cannon.
        std::vector<Gate> const purple{Gate::Purple};
        std::int8_t const dealt = AssignCannons(s, crews, purple)[0];
        Check(dealt == 8 || dealt == 9,
              "cannons: with only Purple attacked the crew from cannon 5 is dealt cannon 8 or 9");
        // Fixture: cannon 8 dead and cannon 9 held by another crew: nothing left.
        s.cannons[8].alive = false;
        s.cannons[9].occupant = 77;
        Check(AssignCannons(s, crews, purple)[0] == -1,
              "cannons: with both Purple cannons dead or held the crew gets -1");
    }
    // CrewSeats.
    {
        Snapshot s = Battery();
        Check(CrewSeats(s, outer) == 4, "CrewSeats: four live cannons at Green and Blue");
        Check(CrewSeats(s, std::vector<Gate>{Gate::Chamber}) == 0, "CrewSeats: the chamber has no cannons");
        Check(CrewSeats(s, std::vector<Gate>()) == 0, "CrewSeats: nothing attacked, no seats");
        s.cannons[4].present = false;
        s.cannons[2].alive = false;
        Check(CrewSeats(s, outer) == 3 && CrewSeats(s, std::vector<Gate>{Gate::Yellow}) == 1,
              "CrewSeats: absent and dead cannons do not count");
    }
}

namespace
{
constexpr Vec3 EastDock{1602.90f, -82.11f, 8.0f};  // boat 0 docks here
constexpr Vec3 WestDock{1619.88f, 31.45f, 8.0f};   // and boat 1 here
constexpr Vec3 EastBoatSpawn{2679.697f, -826.891f, 3.713f};
Member& Find(Snapshot& s, std::uint64_t guid)
{
    for (Member& m : s.members)
        if (m.guid == guid)
            return m;
    Check(false, "test helper Find: unknown guid");
    static Member none;
    none = Member();
    return none;
}
// A live round, Alliance attacking. On both sides slots 1 and 5 heal, slot 10 tanks and the rest alternate melee and
// ranged. Alliance bots (guid = slot) stand at the dock of their rank's lane, Horde bots (guid = 100 + slot) at
// their spawn. Every gate stands, the defenders hold every banner, beach demolishers, cannons and boats are there.
Snapshot Match(int perSide)
{
    Snapshot s;
    s.phase = Phase::Live;
    s.attackers = Side::Alliance;
    s.liveMs = 30000;
    std::uint32_t const health[GateCount] = {11000, 14000, 11000, 13000, 13000, 10000};
    for (std::size_t i = 0; i < GateCount; ++i)
    {
        s.gates[i].health = health[i];
        s.gates[i].maxHealth = health[i];
    }
    s.banners = {{Side::Horde, Side::Horde, Side::Horde}};
    for (std::size_t i = 0; i < 4; ++i)
    {
        s.demolishers[i] = Vehicle(DemolisherSpawn(i));
        s.demolishers[i].guid = 1000 + i;
    }
    for (std::size_t i = 0; i < 10; ++i)
    {
        s.cannons[i] = Vehicle(CannonPos(i));
        s.cannons[i].guid = 2000 + i;
    }
    for (std::size_t i = 0; i < 2; ++i)
    {
        s.boats[i].present = true;
        s.boats[i].phase = BoatPhase::Docked;
    }
    s.boats[0].pos = EastDock;
    s.boats[1].pos = WestDock;
    int alternate = 0;
    for (int slot = 1; slot <= perSide; ++slot)
    {
        Kind kind = Kind::Tank;
        if (slot == 1 || slot == 5)
            kind = Kind::Healer;
        else if (slot != 10)
            kind = alternate++ % 2 ? Kind::Ranged : Kind::Melee;
        s.members.push_back(Bot(static_cast<std::uint64_t>(slot), Side::Alliance, kind, EastDock));
        s.members.push_back(Bot(static_cast<std::uint64_t>(100 + slot), Side::Horde, kind, DefenderSpawn));
    }
    std::vector<std::uint64_t> const ranks = Rank(s, Side::Alliance, true);
    for (std::size_t r = 0; r < ranks.size(); ++r)
        Find(s, ranks[r]).pos = LaneOfRank(r) == Lane::West ? WestDock : EastDock;
    return s;
}
std::uint64_t Ranked(Snapshot const& s, std::size_t rank) { return Rank(s, Side::Alliance, true)[rank]; }
Order Of(Snapshot const& s, std::uint64_t guid) { return Plan(s, guid, Side::Alliance); }
void SeatIn(Snapshot& s, std::uint64_t guid, std::size_t slot)
{
    s.demolishers[slot].occupant = guid;
    Member& m = Find(s, guid);
    m.seat = Seat::Demolisher;
    m.slot = static_cast<std::int8_t>(slot);
    m.pos = s.demolishers[slot].pos;
}
// Moves demolisher `slot` and whoever sits in it.
void Place(Snapshot& s, std::size_t slot, Vec3 pos)
{
    s.demolishers[slot].pos = pos;
    for (Member& m : s.members)
        if (m.guid == s.demolishers[slot].occupant)
            m.pos = pos;
}
void Destroy(Snapshot& s, std::initializer_list<Gate> gates)
{
    for (Gate g : gates)
        s.gates[std::size_t(g)].destroyed = true;
}
bool Near2(Vec3 a, Vec3 b, float tol) { return Dist2d(a, b) <= tol; }
std::int8_t SlotOf(Banner b) { return static_cast<std::int8_t>(b); }
// The demolisher an order sends its driver to: Board's slot, or the one a driver's Move walks to; else -1.
int Heading(Snapshot const& s, Order const& o)
{
    if (o.act == Act::Board)
        return o.slot;
    if (o.act == Act::Move && o.role == Role::Driver)
        for (std::size_t i = 0; i < s.demolishers.size(); ++i)
            if (s.demolishers[i].present && Exact(o.dest, s.demolishers[i].pos))
                return int(i);
    return -1;
}
// Ranks 0-3, the four drivers, head for the four beach demolishers, one each: none is left idle.
bool DriversCoverBeach(Snapshot const& s)
{
    bool seen[4] = {false, false, false, false};
    for (std::size_t r = 0; r < 4; ++r)
    {
        Order const o = Of(s, Ranked(s, r));
        int const slot = Heading(s, o);
        if (o.role != Role::Driver || slot < 0 || slot > 3 || seen[slot])
            return false;
        seen[slot] = true;
    }
    return true;
}
// The k-th Alliance bot in rank order whose order carries the role, or 0.
std::uint64_t WithRole(Snapshot const& s, Role role, std::size_t k)
{
    for (std::uint64_t guid : Rank(s, Side::Alliance, true))
        if (Of(s, guid).role == role && k-- == 0)
            return guid;
    return 0;
}
// The orders of the Alliance bots escorting in the West lane, in rank order (not drivers walking to a demolisher).
std::vector<Order> WestEscorts(Snapshot const& s)
{
    std::vector<Order> out;
    for (std::uint64_t guid : Rank(s, Side::Alliance, true))
    {
        Order const o = Of(s, guid);
        if (o.act == Act::Move && o.lane == Lane::West && Heading(s, o) < 0)
            out.push_back(o);
    }
    return out;
}
bool Follows(Order const& o, VehicleState const& v) { return std::fabs(Dist2d(o.dest, v.pos) - 10.0f) <= 0.1f; }
// EscortsIgnoreWhoDrives: slots 2 and 3 driven by (0) a bot and the real player, (1) the real player and a bot,
// (2) two bots. The West escorts in rank order follow them in slot order.
bool EscortsFollowSlots(int drivers)
{
    Snapshot s = Match(15);
    s.members.push_back(RealPlayer(900, Side::Alliance, WestDock));
    std::uint64_t const lead = Ranked(s, 0);
    if (drivers == 0)
    {
        SeatIn(s, lead, 2);
        SeatIn(s, 900, 3);
        s.demolishers[3].occupantReal = true;
    }
    else if (drivers == 1)
    {
        SeatIn(s, 900, 2);
        s.demolishers[2].occupantReal = true;
        SeatIn(s, lead, 3);
    }
    else
    {
        SeatIn(s, lead, 2);
        SeatIn(s, Ranked(s, 2), 3);
    }
    std::vector<Order> const west = WestEscorts(s);
    return west.size() >= 2 && Follows(west[0], s.demolishers[2]) && Follows(west[1], s.demolishers[3]);
}
}  // namespace

void TestAttackers()
{
    // SwapAndUnknownAttackers (Review Focus 4): no order until the attackers are known; a change of attackers tells
    // every bot, dead or commanded too, to clear its state.
    {
        Snapshot s = Match(15);
        std::uint64_t const bot = Ranked(s, 6);
        Order const swap = Plan(s, bot, Side::Horde);
        Check(swap.swap && swap.act == Act::None, "SwapAndUnknownAttackers: new attackers give a swap and no order");
        Check(swap.attackers == Side::Alliance, "SwapAndUnknownAttackers: the swap names the new attackers");
        Order const first = Plan(s, bot, Side::None);
        Check(!first.swap && first.act == Act::Move && first.attackers == Side::Alliance,
              "SwapAndUnknownAttackers: attackersSeen None gives no swap, an order and the attackers to remember");
        Check(!Of(s, bot).swap, "SwapAndUnknownAttackers: the same attackers give no swap");
        Find(s, bot).alive = false;
        Check(Plan(s, bot, Side::Horde).swap, "SwapAndUnknownAttackers: a dead bot gets the swap too");
        Find(s, bot).alive = true;
        Find(s, bot).commanded = true;
        Check(Plan(s, bot, Side::Horde).swap, "SwapAndUnknownAttackers: a commanded bot gets the swap too");
        Find(s, bot).commanded = false;
        s.attackers = Side::None;
        Order const unknown = Plan(s, bot, Side::Horde);
        Check(!unknown.swap && unknown.act == Act::None,
              "SwapAndUnknownAttackers: unknown attackers give no order and no swap");
        Check(unknown.attackers == Side::Horde, "SwapAndUnknownAttackers: while they are unknown attackersSeen stays");
        Order const never = Plan(s, bot, Side::None);
        Check(never.act == Act::None && !never.swap && never.attackers == Side::None,
              "SwapAndUnknownAttackers: unknown and never seen gives no order");
        s.attackers = Side::Alliance;
        s.phase = Phase::Ended;
        Order const ended = Of(s, bot);
        Check(ended.act == Act::None && !ended.swap, "SwapAndUnknownAttackers: phase Ended gives no order");
        Order const none{};
        Check(none.act == Act::None && !none.swap && none.attackers == Side::None,
              "SwapAndUnknownAttackers: Order{} is no order and names no attackers to remember");
    }
    // A vehicle deleted under its driver or passenger only changes the next plan.
    {
        Snapshot s = Match(15);
        std::uint64_t const lead = Ranked(s, 0);
        SeatIn(s, lead, 2);
        Check(Of(s, lead).act == Act::Drive, "SwapAndUnknownAttackers: fixture: the seated driver drives");
        s.demolishers[2].present = false;
        Order const o = Of(s, lead);
        Check(o.act == Act::Board && o.slot == 3,
              "SwapAndUnknownAttackers: a driver whose demolisher vanished boards the nearest other one");
        Find(s, lead).slot = 9;
        Check(Of(s, lead).act == Act::Board, "SwapAndUnknownAttackers: a seat slot out of range is no seat");
        std::uint64_t const rider = Ranked(s, 7);
        Find(s, rider).boat = 0;
        Find(s, rider).pos = Vec3{2000.0f, -100.0f, 0.0f};
        s.boats[0].present = false;
        Check(Of(s, rider).act == Act::TeleportAshore,
              "SwapAndUnknownAttackers: a passenger of a vanished boat is landed like anyone at sea");
    }

    // CommandedGetsNoOrder (Review Focus 5).
    {
        Snapshot s = Match(15);
        std::uint64_t const bot = Ranked(s, 0);
        Check(Of(s, bot).act == Act::Board, "CommandedGetsNoOrder: fixture: rank 0 boards its demolisher");
        Find(s, bot).commanded = true;
        Check(Of(s, bot).act == Act::None, "CommandedGetsNoOrder: a bot with stay or follow gets no order");
        SeatIn(s, bot, 2);
        Check(Of(s, bot).act == Act::None, "CommandedGetsNoOrder: a commanded driver gets no order either");
        Find(s, bot).commanded = false;
        Find(s, bot).alive = false;
        Check(Of(s, bot).act == Act::None, "CommandedGetsNoOrder: a dead bot gets no order");
        Check(Of(s, 999).act == Act::None, "CommandedGetsNoOrder: a bot absent from the snapshot gets no order");
        // Aboard a docked boat the landing would come first: the preamble must stop it.
        std::uint64_t const rider = Ranked(s, 7);
        Find(s, rider).boat = 0;
        Check(Of(s, rider).act == Act::JumpAshore, "CommandedGetsNoOrder: fixture: a docked passenger jumps");
        Find(s, rider).commanded = true;
        Check(Of(s, rider).act == Act::None, "CommandedGetsNoOrder: a commanded passenger gets no order");
        Find(s, rider).commanded = false;
        Find(s, rider).alive = false;
        Check(Of(s, rider).act == Act::None, "CommandedGetsNoOrder: a dead passenger gets no order");
        s.members.push_back(RealPlayer(900, Side::Alliance, EastDock));
        s.members.back().boat = 0;
        Check(Of(s, 900).act == Act::None, "CommandedGetsNoOrder: a real player gets no order, aboard or not");
    }

    // Warmup: only boat work at sea; a docked passenger jumps (R9).
    {
        Snapshot s = Match(15);
        s.phase = Phase::Warmup;
        s.liveMs = 0;
        s.boats[0].pos = EastBoatSpawn;
        s.boats[0].phase = BoatPhase::Sailing;
        std::uint64_t const bot = Ranked(s, 6);
        Member& m = Find(s, bot);
        m.boat = 0;
        m.pos = EastBoatSpawn;
        Check(Of(s, bot).act == Act::Ride, "warmup: a passenger of a sailing boat rides");
        s.boats[0].phase = BoatPhase::Idle;
        Check(Of(s, bot).act == Act::Ride, "warmup: a passenger of an idle boat rides");
        m.boat = -1;
        m.pos.x += 5.0f;
        Order const board = Of(s, bot);
        Check(board.act == Act::BoardBoat && board.slot == 0, "warmup: a non-passenger 5 yd from boat 0 boards it");
        s.boats[0].phase = BoatPhase::Sailing;
        Check(Of(s, bot).act == Act::BoardBoat, "warmup: a sailing boat is boarded too");
        m.pos.x = EastBoatSpawn.x + 59.5f;
        Check(Of(s, bot).act == Act::BoardBoat, "warmup: a boat 59.5 yd off is boarded");
        m.pos.x = EastBoatSpawn.x + 60.5f;
        Check(Of(s, bot).act == Act::None, "warmup: a boat 60.5 yd off is not");
        m.pos.x = EastBoatSpawn.x + 200.0f;
        Check(Of(s, bot).act == Act::None, "warmup: 200 yd from any boat, at sea, gives no order");
        s.boats[0].pos = EastDock;
        s.boats[0].phase = BoatPhase::Docked;
        m.boat = 0;
        m.pos = EastDock;
        Order const jump = Of(s, bot);
        Check(jump.act == Act::JumpAshore && Exact(jump.dest, EastShore),
              "warmup: a passenger of a docked boat jumps ashore (R9)");
        m.boat = -1;
        m.pos = EastShore;
        Order const ashore = Of(s, bot);
        Check(ashore.act == Act::Move && ashore.role == Role::Escort,
              "warmup: ashore beside a docked boat it does not board again but plays its role");
    }
    // F17: in warmup a driver walks to its unselectable demolisher and boards it once it is selectable.
    {
        Snapshot s = Match(15);
        s.phase = Phase::Warmup;
        for (std::size_t i = 0; i < 4; ++i)
            s.demolishers[i].selectable = false;
        std::uint64_t const lead = Ranked(s, 0);
        Order o = Of(s, lead);
        Check(o.act == Act::Move && o.role == Role::Driver && Exact(o.dest, s.demolishers[2].pos),
              "F17: in warmup a driver walks to its demolisher while it is unselectable");
        s.demolishers[2].selectable = true;
        o = Of(s, lead);
        Check(o.act == Act::Board && o.slot == 2, "F17: and boards it once it is selectable");
    }

    // Live landing (R9).
    {
        Snapshot s = Match(15);
        std::uint64_t const bot = Ranked(s, 7);
        Member& m = Find(s, bot);
        m.boat = 0;
        Order o = Of(s, bot);
        Check(o.act == Act::JumpAshore && Exact(o.dest, EastShore),
              "live: a docked passenger of the east boat jumps toward the east shore");
        m.boat = 1;
        m.pos = WestDock;
        o = Of(s, bot);
        Check(o.act == Act::JumpAshore && Exact(o.dest, WestShore),
              "live: a docked passenger of the west boat jumps toward the west shore");
        m.boat = -1;
        m.pos = Vec3{2000.0f, -100.0f, 0.0f};
        s.liveMs = 6000;
        o = Of(s, bot);
        Check(o.act == Act::TeleportAshore && Dist2d(o.dest, LateJoinBeach) <= 4.0f,
              "live: at x 2000 after 6 s it is teleported to the late-joiner spot");
        float const angle = static_cast<float>(bot % 8) * 0.785398163f;
        Vec3 const spot{LateJoinBeach.x + 3.0f * std::cos(angle), LateJoinBeach.y + 3.0f * std::sin(angle),
                        LateJoinBeach.z};
        Check(Near(o.dest, spot, 0.01f), "live: the teleport spreads 3 yd out at (guid % 8) * 45 degrees");
        std::uint64_t const other = Ranked(s, 8);
        Find(s, other).pos = m.pos;
        Check(Dist2d(Of(s, other).dest, o.dest) > 1.0f, "live: two bots teleported together land apart");
        s.liveMs = 5000;
        Check(Of(s, bot).act == Act::TeleportAshore, "live: the teleport fires at 5 s");
        s.liveMs = 3000;
        Check(Of(s, bot).act == Act::None, "live: at sea after 3 s gives no order yet");
        s.boats[0].pos = m.pos;
        s.boats[0].phase = BoatPhase::Sailing;
        Check(Of(s, bot).act == Act::None, "live: a boat is not boarded once the round is live");
        m.boat = 0;
        Check(Of(s, bot).act == Act::Ride, "live: a passenger of a sailing boat at 3 s rides");
        s.liveMs = 6000;
        Check(Of(s, bot).act == Act::TeleportAshore, "live: a passenger still at sea after 6 s is teleported");
        s.boats[0].phase = BoatPhase::Returning;
        s.boats[0].pos = EastDock;
        m.pos = EastDock;
        Check(Of(s, bot).act == Act::JumpAshore, "live: a passenger of a boat pulling off the dock jumps");
        m.boat = -1;
        m.pos = Vec3{1590.0f, -100.0f, 8.0f};
        o = Of(s, bot);
        Check(o.act == Act::Move && o.role == Role::Escort, "live: a late joiner at x 1590 gets no landing order");
    }

    // Drivers: the seated rank 0 in slot 2 attacks Green, then Purple.
    {
        Snapshot s = Match(15);
        std::uint64_t const lead = Ranked(s, 0);
        SeatIn(s, lead, 2);
        Order o = Of(s, lead);
        Check(o.act == Act::Drive && o.role == Role::Driver && o.slot == 2 && o.lane == Lane::West,
              "driver: rank 0 seated in slot 2 drives it in the West lane");
        Check(Exact(o.dest, DriveWaypoint(Gate::Green, s.demolishers[2].pos)) && !o.siege && o.urgent,
              "driver: from the beach it drives to Green's waypoint, urgent, siege off");
        Place(s, 2, Along(Gate::Green, 55.0f, 27.0f));
        Check(!Of(s, lead).siege, "driver: 55 yd from Green it has no siege yet");
        Place(s, 2, Along(Gate::Green, 40.0f, 27.0f));
        o = Of(s, lead);
        Check(o.siege && Exact(o.siegeAt, GatePos(Gate::Green)) && Exact(o.dest, StandOff(Gate::Green)),
              "driver: 40 yd from Green it sieges the gate centre and holds the stand-off");
        Place(s, 2, Along(Gate::Green, 21.0f, 27.0f));
        Check(Exact(Of(s, lead).dest, StandOff(Gate::Green)), "driver: 21 yd from Green it is still bound there");
        Place(s, 2, Along(Gate::Green, 18.0f, 27.0f));
        o = Of(s, lead);
        Check(Exact(o.dest, RamSpot(Gate::Green)) && o.siege, "driver: 18 yd from Green it goes to the ram spot");
        Destroy(s, {Gate::Green});
        o = Of(s, lead);
        Check(Exact(o.dest, DriveWaypoint(Gate::Purple, s.demolishers[2].pos)) && !o.siege,
              "driver: with Green destroyed it targets Purple");
        Place(s, 2, Along(Gate::Purple, 40.0f, 50.0f));
        o = Of(s, lead);
        Check(o.siege && Exact(o.siegeAt, GatePos(Gate::Purple)), "driver: and sieges Purple from 40 yd");
        Snapshot t = Match(15);
        std::uint64_t const second = Ranked(t, 1);
        SeatIn(t, second, 0);
        Vec3 cp;
        Checkpoint(Gate::Blue, cp);
        o = Of(t, second);
        Check(o.act == Act::Drive && o.lane == Lane::East && Exact(o.dest, cp),
              "driver: from the east beach it drives to Blue's checkpoint first");
    }
    // Unseated drivers board within 100 yd and walk to their demolisher from farther (R7 as amended).
    {
        Snapshot s = Match(15);
        std::uint64_t const lead = Ranked(s, 0);
        Vec3 at = s.demolishers[2].pos;
        at.x += 60.0f;
        Find(s, lead).pos = at;
        Order o = Of(s, lead);
        Check(o.act == Act::Board && o.slot == 2 && o.role == Role::Driver,
              "driver: 60 yd from its selectable demolisher it boards it");
        s.demolishers[3].present = false;
        at.x = s.demolishers[2].pos.x - 99.5f;
        Find(s, lead).pos = at;
        Check(Of(s, lead).act == Act::Board, "driver: 99.5 yd from its demolisher it boards it");
        at.x = s.demolishers[2].pos.x - 100.5f;
        Find(s, lead).pos = at;
        o = Of(s, lead);
        Check(o.act == Act::Move && Exact(o.dest, s.demolishers[2].pos),
              "driver: 100.5 yd from its demolisher it walks to it");
        at.x = s.demolishers[2].pos.x - 150.0f;
        Find(s, lead).pos = at;
        o = Of(s, lead);
        Check(o.act == Act::Move && o.role == Role::Driver && o.lane == Lane::West &&
                  Exact(o.dest, s.demolishers[2].pos),
              "driver: 150 yd from its demolisher it walks to it, not to the escorts (R7 amended)");
        for (std::size_t i = 0; i < 3; ++i)
            s.demolishers[i].alive = false;
        o = Of(s, lead);
        Check(o.act == Act::Move && Heading(s, o) == -1 && Near2(o.dest, Along(Gate::Green, 20.0f, 0.0f), 0.01f),
              "driver: with no demolisher dealt to it, it escorts");
    }
    // After a wave dies the drivers respawn at the beach graveyard, 158-198 yd from every beach demolisher.
    {
        Snapshot s = Match(15);
        Vec3 const graveyard{1457.19f, -53.71f, 5.18f};
        for (std::size_t r = 0; r < 4; ++r)
            Find(s, Ranked(s, r)).pos = graveyard;
        Check(DriversCoverBeach(s), "driver: from the beach graveyard the four drivers go for the four demolishers");
        Check(Of(s, Ranked(s, 0)).act == Act::Move, "driver: from the beach graveyard it walks, not boards");
    }
    // Uneven landings: the core alternates boats by join order, not by rank.
    {
        Snapshot s = Match(15);
        for (std::size_t r = 0; r < 4; ++r)
            Find(s, Ranked(s, r)).pos = r < 3 ? EastDock : WestDock;
        Check(DriversCoverBeach(s), "driver: three drivers east and one west leave no demolisher idle");
        for (std::size_t r = 0; r < 4; ++r)
            Find(s, Ranked(s, r)).pos = EastDock;
        Check(DriversCoverBeach(s), "driver: all four drivers east leave no demolisher idle");
        for (std::size_t r = 0; r < 4; ++r)
            Find(s, Ranked(s, r)).pos = WestDock;
        Check(DriversCoverBeach(s), "driver: all four drivers west leave no demolisher idle");
    }
    // ReservedNearRealPlayer at the order level: a demolisher he stands beside is left to him.
    {
        Snapshot s = Match(15);
        Vec3 beside = s.demolishers[2].pos;
        beside.x -= 6.0f;
        s.members.push_back(RealPlayer(900, Side::Alliance, beside));
        Order const o = Of(s, Ranked(s, 0));
        Check(o.act == Act::Board && o.slot == 3, "driver: a demolisher a real player stands beside is left to him");
    }
    // A seated healer leaves the demolisher; a seated non-healer keeps Driver whatever the quota (R6).
    {
        Snapshot s = Match(15);
        std::uint64_t const healer = Ranked(s, 13);
        SeatIn(s, healer, 0);
        Order const o = Of(s, healer);
        Check(o.act == Act::Leave && o.role == Role::Escort, "leave: a seated healer leaves its demolisher");
        Snapshot t = Match(15);
        t.demolishers[4] = Vehicle(DemolisherSpawn(4));
        for (std::size_t r = 0; r < 5; ++r)
            SeatIn(t, Ranked(t, r), r);
        Order const fifth = Of(t, Ranked(t, 4));
        Check(fifth.act == Act::Drive && fifth.role == Role::Driver,
              "seated: a fifth seated bot, past the four driver places, keeps driving");
        Check(Of(t, Ranked(t, 3)).act == Act::Drive, "seated: the fourth seated bot keeps driving");
        Check(Of(t, Ranked(t, 5)).role == Role::Capper, "seated: the cappers come from the unseated ranks");
        // Four seated, four other attackers dead: 11 alive make a quota of two, and all four keep driving.
        Snapshot d = Match(15);
        std::uint64_t seated[4] = {0, 0, 0, 0};
        for (std::size_t r = 0; r < 4; ++r)
        {
            seated[r] = Ranked(d, r);
            SeatIn(d, seated[r], r);
        }
        std::vector<std::uint64_t> const full = Rank(d, Side::Alliance, true);
        for (std::size_t r = 4; r < 8; ++r)
            Find(d, full[r]).alive = false;
        bool driving = Rank(d, Side::Alliance, true).size() == 11;
        for (std::uint64_t guid : seated)
        {
            Order const keep = Of(d, guid);
            driving = driving && keep.act == Act::Drive && keep.role == Role::Driver;
        }
        Check(driving, "seated: with four attackers dead the four seated drivers keep driving");
    }

    // NoDriverStillEscorts (Review Focus 3).
    {
        Snapshot s = Match(15);
        for (std::size_t i = 0; i < 4; ++i)
            s.demolishers[i].alive = false;
        Order const west = Of(s, Ranked(s, 6));
        Order const east = Of(s, Ranked(s, 7));
        Check(west.act == Act::Move && Near2(west.dest, Along(Gate::Green, 20.0f, 0.0f), 0.01f),
              "NoDriverStillEscorts: with every demolisher dead a West escort stands 20 yd outside Green");
        Check(east.act == Act::Move && Near2(east.dest, Along(Gate::Blue, 20.0f, 0.0f), 0.01f),
              "NoDriverStillEscorts: and an East escort 20 yd outside Blue");
        bool all = true;
        for (std::uint64_t guid : Rank(s, Side::Alliance, true))
            all = all && Of(s, guid).act == Act::Move;
        Check(all, "NoDriverStillEscorts: drivers and cappers with nothing to do post with the escorts");
        Snapshot one = Match(1);
        Check(Of(one, 1).act == Act::Move, "NoDriverStillEscorts: a lone healer posts at its gate");
        Snapshot healers = Match(5);
        for (Member& m : healers.members)
            m.kind = Kind::Healer;
        bool posted = true;
        for (std::uint64_t guid : Rank(healers, Side::Alliance, true))
            posted = posted && Of(healers, guid).act == Act::Move && Of(healers, guid).role == Role::Escort;
        Check(posted, "NoDriverStillEscorts: an all-healer side escorts or posts");
        Snapshot lone = Match(15);
        std::uint64_t const last = Ranked(lone, 1);
        for (Member& m : lone.members)
            if (m.side == Side::Alliance && m.guid != last)
                m.alive = false;
        Order const solo = Of(lone, last);
        Check(solo.act == Act::Board && solo.slot == 0, "NoDriverStillEscorts: a lone fighter drives from its dock");
    }
    // Escorts follow a driven demolisher of their lane, 10 yd behind it, and take on whoever hits it.
    {
        Snapshot s = Match(15);
        SeatIn(s, Ranked(s, 0), 2);
        VehicleState const& v = s.demolishers[2];
        std::uint64_t const escort = Ranked(s, 6);
        Order o = Of(s, escort);
        Check(o.act == Act::Move && o.role == Role::Escort && o.lane == Lane::West,
              "escort: rank 6 escorts in the West lane");
        Check(Follows(o, v), "escort: it keeps 10 yd from the driven West demolisher");
        Check(Dist2d(o.dest, GatePos(Gate::Green)) > Dist2d(v.pos, GatePos(Gate::Green)),
              "escort: behind it, farther from Green than the demolisher");
        Check(o.target == 0, "escort: with no enemy near there is no target");
        Order const across = Of(s, Ranked(s, 7));
        Check(across.act == Act::Move && across.lane == Lane::East && Follows(across, v),
              "escort: with no driven East demolisher an East escort follows the West one");
        Check(o.urgent, "escort: 30 yd from its demolisher it catches up, ignoring fights");
        Find(s, escort).pos = o.dest;
        Check(!Of(s, escort).urgent, "escort: in place it is not urgent");
        Member& hitter = Find(s, 101);
        hitter.pos = v.pos;
        hitter.pos.x -= 30.0f;
        hitter.victim = v.guid;
        Check(Of(s, escort).target == 101, "escort: an enemy hitting the demolisher from 30 yd is the target");
        Member& bystander = Find(s, 102);
        bystander.pos = v.pos;
        bystander.pos.x -= 8.0f;
        Check(Of(s, escort).target == 101, "escort: the hitter comes before a nearer enemy");
        hitter.victim = 0;
        Check(Of(s, escort).target == 102, "escort: else the nearest enemy within 15 yd of the demolisher");
        bystander.pos.x = v.pos.x - 16.0f;
        Check(Of(s, escort).target == 0, "escort: an enemy 16 yd off that hits nothing is not a target");
        hitter.victim = v.guid;
        hitter.pos.x = v.pos.x - 41.0f;
        Check(Of(s, escort).target == 0, "escort: a hitter 41 yd off is not a target");
    }
    // EscortsIgnoreWhoDrives (Review Focus 2, ruling 2): escort index 0 follows slot 2, index 1 slot 3.
    Check(EscortsFollowSlots(0), "EscortsIgnoreWhoDrives: a bot in slot 2 and the real player in slot 3");
    Check(EscortsFollowSlots(1), "EscortsIgnoreWhoDrives: the real player in slot 2 and a bot in slot 3");
    Check(EscortsFollowSlots(2), "EscortsIgnoreWhoDrives: bots in both");
    // A capper on its way to a banner takes no escort place: the West escorts after it still follow slots 2, 3.
    {
        Snapshot s = Match(15);
        Destroy(s, {Gate::Green});
        SeatIn(s, Ranked(s, 0), 2);
        SeatIn(s, Ranked(s, 2), 3);
        std::vector<Order> const west = WestEscorts(s);
        Check(Of(s, Ranked(s, 4)).act == Act::Capture && west.size() >= 2 && Follows(west[0], s.demolishers[2]) &&
                  Follows(west[1], s.demolishers[3]),
              "escort: a capper capturing a banner takes no escort place");
    }

    // BannerReachable over every mask: West behind Green, East behind Blue, Central once Yellow can be reached.
    for (unsigned mask = 0; mask < 64; ++mask)
    {
        GateMask const d = GateMask(mask);
        CheckMask(BannerReachable(Banner::West, d) == ((d & Bit(Gate::Green)) != 0) &&
                      BannerReachable(Banner::East, d) == ((d & Bit(Gate::Blue)) != 0) &&
                      BannerReachable(Banner::Central, d) == Reachable(Gate::Yellow, d),
                  mask, "BannerReachable: West needs Green, East needs Blue, Central a reachable Yellow");
    }
    // Cappers (C1): its own lane's side banner if open and reachable on foot, else the other side's, else Central once
    // Yellow can be reached, else escort. The fixture's cappers are rank 4 (West lane) and rank 5 (East lane).
    {
        Snapshot s = Match(15);
        std::uint64_t const west = Ranked(s, 4);
        std::uint64_t const east = Ranked(s, 5);
        Check(Of(s, west).role == Role::Capper && Of(s, west).lane == Lane::West && Of(s, east).role == Role::Capper &&
                  Of(s, east).lane == Lane::East,
              "capper: fixture: rank 4 caps in the West lane, rank 5 in the East lane");
        Check(Of(s, west).act == Act::Move && Of(s, east).act == Act::Move,
              "capper: with every gate standing they escort");
        Destroy(s, {Gate::Green});
        Order o = Of(s, west);
        Check(o.act == Act::Capture && o.slot == SlotOf(Banner::West) && Exact(o.dest, BannerPos(Banner::West)) &&
                  o.urgent,
              "capper: with Green destroyed and West the Horde's, the West capper captures West");
        o = Of(s, east);
        Check(o.act == Act::Capture && o.slot == SlotOf(Banner::West),
              "capper: the East capper takes West too: its own banner is behind intact Blue (C1)");
        s.banners[std::size_t(Banner::West)] = Side::Alliance;
        o = Of(s, WithRole(s, Role::Capper, 0));
        Order p = Of(s, WithRole(s, Role::Capper, 1));
        Check(o.act == Act::Move && o.role == Role::Capper && p.act == Act::Move && p.role == Role::Capper,
              "capper: with West the Alliance's and Blue intact, both escort");
        Destroy(s, {Gate::Purple});
        o = Of(s, WithRole(s, Role::Capper, 0));
        p = Of(s, WithRole(s, Role::Capper, 1));
        Check(o.act == Act::Capture && o.slot == SlotOf(Banner::Central) &&
                  Exact(o.dest, BannerPos(Banner::Central)) && p.slot == SlotOf(Banner::Central),
              "capper: with Purple destroyed behind Green, Central becomes the target");
        // Green and Red down, Blue and Purple standing, side banners held: Central is open but no breach reaches it.
        Snapshot t = Match(15);
        Destroy(t, {Gate::Green, Gate::Red});
        t.banners[std::size_t(Banner::West)] = Side::Alliance;
        t.banners[std::size_t(Banner::East)] = Side::Alliance;
        Check(BannerOpen(Banner::Central, Destroyed(t)) && Of(t, WithRole(t, Role::Capper, 0)).act == Act::Move &&
                  Of(t, WithRole(t, Role::Capper, 1)).act == Act::Move,
              "capper: with Central open but reached by no breach, both escort");
        // Blue down: both take East. Both outer gates down: each takes its own lane's banner.
        Snapshot u = Match(15);
        Destroy(u, {Gate::Blue});
        Check(Of(u, Ranked(u, 4)).slot == SlotOf(Banner::East) && Of(u, Ranked(u, 5)).slot == SlotOf(Banner::East),
              "capper: with Blue destroyed both cappers take East");
        Destroy(u, {Gate::Green});
        Check(Of(u, Ranked(u, 4)).slot == SlotOf(Banner::West) && Of(u, Ranked(u, 5)).slot == SlotOf(Banner::East),
              "capper: with both outer gates destroyed each takes its own lane's banner");
        u.banners[std::size_t(Banner::East)] = Side::Alliance;
        Check(Of(u, WithRole(u, Role::Capper, 1)).slot == SlotOf(Banner::West),
              "capper: with its own banner held the East capper crosses to West");
        // Central comes only after the side banners.
        Snapshot v = Match(15);
        Destroy(v, {Gate::Green, Gate::Purple});
        Check(Of(v, Ranked(v, 4)).slot == SlotOf(Banner::West) && Of(v, Ranked(v, 5)).slot == SlotOf(Banner::West),
              "capper: with West and Central open and East out of reach, both take West first");
    }
    // Workshops held by the attackers add two drivers each.
    {
        Snapshot s = Match(15);
        Check(Of(s, Ranked(s, 4)).role == Role::Capper, "workshops: with none held rank 4 is a capper");
        s.banners[std::size_t(Banner::West)] = Side::Alliance;
        Check(Of(s, Ranked(s, 5)).role == Role::Driver && Of(s, Ranked(s, 6)).role == Role::Capper,
              "workshops: the West one held makes six drivers");
        s.banners[std::size_t(Banner::West)] = Side::Horde;
        s.banners[std::size_t(Banner::East)] = Side::Alliance;
        Check(Of(s, Ranked(s, 5)).role == Role::Driver, "workshops: the East one too");
        s.banners[std::size_t(Banner::West)] = Side::Alliance;
        Check(Of(s, Ranked(s, 7)).role == Role::Driver && Of(s, Ranked(s, 8)).role == Role::Capper,
              "workshops: both held make eight drivers");
    }

    // The relic, once usable, overrides every role.
    {
        Snapshot s = Match(15);
        Destroy(s, {Gate::Green, Gate::Purple, Gate::Yellow, Gate::Chamber});
        std::uint64_t const runner = Ranked(s, 6);
        Member& m = Find(s, runner);
        m.pos = RelicFloor;
        m.pos.x += 50.0f;
        Order o = Of(s, runner);
        Check(o.act == Act::Move && o.urgent && Exact(o.dest, RelicFloor),
              "relic: on foot 50 yd off it runs to the floor, urgent");
        m.pos.x = RelicFloor.x + 80.0f;
        o = Of(s, runner);
        Check(o.act == Act::Move && !o.urgent, "relic: 80 yd off it runs, not urgent");
        m.pos.x = RelicFloor.x + 4.0f;
        Check(Of(s, runner).act == Act::UseRelic, "relic: 4 yd off it uses the relic");
        m.pos.x = RelicFloor.x + 4.2f;
        Check(Of(s, runner).act == Act::Move, "relic: 4.2 yd off it closes in first");
        std::uint64_t const lead = Ranked(s, 0);
        SeatIn(s, lead, 2);
        Place(s, 2, Along(Gate::Chamber, 25.0f, 110.0f));
        Check(Of(s, lead).act == Act::Leave, "relic: seated 25 yd from the chamber it leaves the demolisher");
        Place(s, 2, Along(Gate::Chamber, 60.0f, 110.0f));
        o = Of(s, lead);
        Check(o.act == Act::Drive && o.slot == 2 && Exact(o.dest, StandOff(Gate::Chamber)) && !o.siege,
              "relic: seated 60 yd off it drives to the chamber's stand-off, siege off");
        Order const healer = Of(s, Ranked(s, 13));
        Order const capper = Of(s, Ranked(s, 4));
        Check(healer.act == Act::Move && Exact(healer.dest, RelicFloor) && capper.act == Act::Move &&
                  Exact(capper.dest, RelicFloor),
              "relic: healers and cappers run for it too");
        std::uint64_t const medic = Ranked(s, 13);
        SeatIn(s, medic, 3);
        Check(Of(s, medic).act == Act::Leave, "relic: a seated healer leaves its demolisher, however far off");
    }
}

namespace
{
// `to` from `at` in the region graph with every gate open, never entering a region `from` reaches under the mask.
bool Onward(Region at, Region to, Region from, GateMask destroyed)
{
    bool seen[RegionCount] = {};
    std::vector<Region> queue{at};
    seen[std::size_t(at)] = true;
    for (std::size_t i = 0; i < queue.size(); ++i)
    {
        Region const r = queue[i];
        if (r == to)
            return true;
        for (Gate g : AllGates)
        {
            Region const in = InsideRegion(g);
            Region const out = OutsideRegion(g);
            if (r != in && r != out)
                continue;
            Region const next = r == in ? out : in;
            if (seen[std::size_t(next)] || Reaches(from, next, destroyed, false))
                continue;
            seen[std::size_t(next)] = true;
            queue.push_back(next);
        }
    }
    return false;
}
// The standing gates that separate `from` from `to` in the region model: on the edge of what `from` reaches on foot
// under the mask (one side reached, the other not), with `to` onward from the far side. The first gate a path from
// `from` to `to` meets is one of them.
GateMask Separating(Region from, Region to, GateMask destroyed)
{
    GateMask out = 0;
    for (Gate g : AllGates)
    {
        if ((destroyed & Bit(g)) != 0)
            continue;
        bool const inside = Reaches(from, InsideRegion(g), destroyed, false);
        bool const outside = Reaches(from, OutsideRegion(g), destroyed, false);
        if (inside != outside && Onward(inside ? OutsideRegion(g) : InsideRegion(g), to, from, destroyed))
            out = GateMask(out | Bit(g));
    }
    return out;
}
}  // namespace

void TestRegions()
{
    // Each gate's sides.
    Region const inside[GateCount] = {Region::WestOuter, Region::Inner,     Region::EastOuter,
                                      Region::Courtyard, Region::Courtyard, Region::Chamber};
    Region const outside[GateCount] = {Region::Beach,     Region::Courtyard, Region::Beach,
                                       Region::EastOuter, Region::WestOuter, Region::Inner};
    for (Gate g : AllGates)
    {
        std::size_t const i = std::size_t(g);
        Check(InsideRegion(g) == inside[i] && OutsideRegion(g) == outside[i], "regions: a gate's two sides");
        Check(RegionOf(Post(g)) == inside[i] && RegionOf(HealerPost(g)) == inside[i] &&
                  RegionOf(Inside(g)) == inside[i],
              "regions: a gate's posts lie on its inside");
        Check(RegionOf(Approach(g)) == outside[i] && RegionOf(StandOff(g)) == outside[i] &&
                  RegionOf(RamSpot(g)) == outside[i],
              "regions: a gate's approach, stand-off and ram spot lie outside it");
        Check(RegionOf(Along(g, 12.0f, StandOff(g).z)) == outside[i] &&
                  RegionOf(Along(g, -12.0f, Inside(g).z)) == inside[i],
              "regions: 12 yd out from a gate is outside it, 12 yd in is inside");
    }
    // Guns are reached from the side their gate defends. Yellow's (slots 2 and 3) are put on the inner side by that
    // rule alone: the dojo probe's wall checks defender-spawn-to-cannon-3/4 decide it.
    Region const guns[10] = {Region::WestOuter, Region::WestOuter, Region::Inner,     Region::Inner,
                             Region::EastOuter, Region::EastOuter, Region::Courtyard, Region::Courtyard,
                             Region::Courtyard, Region::Courtyard};
    for (std::size_t k = 0; k < 10; ++k)
        Check(GunRegion(k) == guns[k] && RegionOf(CannonPos(k)) == guns[k], "regions: each gun's region");
    // The named points defenders spawn, respawn, drop and stand at.
    struct Spot
    {
        Vec3 pos;
        Region region;
        char const* what;
    };
    Spot const spots[] = {
        {LateJoinBeach, Region::Beach, "regions: the late joiners' spot is the beach"},
        {BeachGraveyard, Region::Beach, "regions: the beach graveyard is the beach"},
        {Vec3{1800.0f, 0.0f, 0.0f}, Region::Beach, "regions: the sea reads as the beach"},
        {DemolisherSpawn(0), Region::Beach, "regions: beach demolisher 1 is the beach"},
        {DemolisherSpawn(3), Region::Beach, "regions: beach demolisher 4 is the beach"},
        {WestGraveyard, Region::WestOuter, "regions: the West graveyard is the West outer ground"},
        {EastGraveyard, Region::EastOuter, "regions: the East graveyard is the East outer ground"},
        {DemolisherSpawn(6), Region::WestOuter, "regions: the West workshop is the West outer ground"},
        {DemolisherSpawn(4), Region::EastOuter, "regions: the East workshop is the East outer ground"},
        {BannerPos(Banner::West), Region::WestOuter, "regions: the West banner is the West outer ground"},
        {BannerPos(Banner::East), Region::EastOuter, "regions: the East banner is the East outer ground"},
        {BannerPos(Banner::Central), Region::Courtyard, "regions: the central banner is the courtyard"},
        {DefenderSpawn, Region::Courtyard, "regions: the defenders' spawn is the courtyard"},
        {CentralGraveyard, Region::Courtyard, "regions: the central graveyard is the courtyard"},
        {LastGraveyard, Region::Inner, "regions: the defenders' last graveyard is the inner ground"},
        {RelicFloor, Region::Chamber, "regions: the relic floor is the chamber"},
        {MiddleDrop(Lane::West).top, Region::Courtyard, "regions: the West drop starts in the courtyard"},
        {MiddleDrop(Lane::West).bottom, Region::WestOuter, "regions: and lands in the West outer ground"},
        {MiddleDrop(Lane::East).top, Region::Courtyard, "regions: the East drop starts in the courtyard"},
        {MiddleDrop(Lane::East).bottom, Region::EastOuter, "regions: and lands in the East outer ground"},
        // Off the named points: 3 yd from a drop's landing, and the ground below Yellow's gun in slot 2 (height counts
        // double).
        {Vec3{1214.4f, 50.4f, 53.4f}, Region::WestOuter, "regions: 3 yd from the West drop's landing"},
        {Vec3{1253.4f, -233.4f, 56.0f}, Region::EastOuter, "regions: 3 yd from the East drop's landing"},
        {Vec3{1072.0f, -90.0f, 80.0f}, Region::Courtyard, "regions: the ground below Yellow's gun 2 is the courtyard"},
    };
    for (Spot const& spot : spots)
        Check(RegionOf(spot.pos) == spot.region, spot.what);

    // On foot over every gate mask, with and without the drops, against the region graph's closed forms.
    for (unsigned mask = 0; mask < 64; ++mask)
    {
        for (int drops = 0; drops < 2; ++drops)
        {
            GateMask const d = GateMask(mask);
            bool const x = drops != 0;
            bool const g = (d & Bit(Gate::Green)) != 0;
            bool const b = (d & Bit(Gate::Blue)) != 0;
            bool const p = (d & Bit(Gate::Purple)) != 0;
            bool const r = (d & Bit(Gate::Red)) != 0;
            bool const y = (d & Bit(Gate::Yellow)) != 0;
            bool const c = (d & Bit(Gate::Chamber)) != 0;
            bool const westIn = p || (g && b && r);  // West outer to courtyard
            bool const eastIn = r || (b && g && p);
            bool const westOut = x || p || (r && b && g);  // courtyard to West outer
            bool const eastOut = x || r || (p && g && b);
            bool okay = Reaches(Region::WestOuter, Region::Courtyard, d, x) == westIn &&
                        Reaches(Region::EastOuter, Region::Courtyard, d, x) == eastIn &&
                        Reaches(Region::Courtyard, Region::WestOuter, d, x) == westOut &&
                        Reaches(Region::Courtyard, Region::EastOuter, d, x) == eastOut;
            okay = okay && Reaches(Region::WestOuter, Region::EastOuter, d, x) == ((g && b) || (p && (r || x)));
            okay = okay && Reaches(Region::EastOuter, Region::WestOuter, d, x) == ((b && g) || (r && (p || x)));
            okay = okay && Reaches(Region::Beach, Region::WestOuter, d, x) == (g || (b && r && (p || x)));
            okay = okay && Reaches(Region::Beach, Region::Courtyard, d, x) == ((g && p) || (b && r));
            okay = okay && Reaches(Region::Courtyard, Region::Inner, d, x) == y &&
                   Reaches(Region::Inner, Region::Courtyard, d, x) == y;
            okay = okay && Reaches(Region::Inner, Region::Chamber, d, x) == c &&
                   Reaches(Region::Chamber, Region::Inner, d, x) == c;
            okay = okay && Reaches(Region::WestOuter, Region::Chamber, d, x) == (westIn && y && c);
            okay = okay && Reaches(Region::Inner, Region::WestOuter, d, x) == (y && westOut);
            for (std::size_t k = 0; k < RegionCount; ++k)
                okay = okay && Reaches(Region(k), Region(k), d, x);
            CheckMask(okay, mask, x ? "Reaches: with the drops" : "Reaches: without the drops");
        }
    }

    // Wall checks (rulings C1 and I1): the region model's walls. The planner never walks them, so they are not probe
    // routes; each names the set of standing gates that separate its ends (Separating derives it here), and the dojo
    // probe passes one only when the first gate its path meets is in that set. Along a walk the model allows, the first
    // standing gate is in the set, and with the whole set open the walk meets none of it.
    struct Want
    {
        char const* name;
        Vec3 from;
        Vec3 to;
        GateMask destroyed;
        GateMask gates;
        std::vector<Vec3> walk;
    };
    GateMask const courtyardOpen = Mask({Gate::Green, Gate::Purple});
    GateMask const yellow = Bit(Gate::Yellow);
    Vec3 const chamberPost = Post(Gate::Chamber);
    Want const wants[] = {
        {"east-gy-to-post-green", EastGraveyard, Post(Gate::Green), 0, Mask({Gate::Blue, Gate::Red}),
         {EastGraveyard, Inside(Gate::Blue), Approach(Gate::Blue), StandOff(Gate::Blue), LateJoinBeach,
          StandOff(Gate::Green), Approach(Gate::Green), Inside(Gate::Green), Post(Gate::Green)}},
        {"defender-spawn-to-cannon-3", DefenderSpawn, CannonPos(2), courtyardOpen, yellow,
         {DefenderSpawn, Approach(Gate::Yellow), Inside(Gate::Yellow), CannonPos(2)}},
        {"defender-spawn-to-cannon-4", DefenderSpawn, CannonPos(3), courtyardOpen, yellow,
         {DefenderSpawn, Approach(Gate::Yellow), Inside(Gate::Yellow), CannonPos(3)}},
        {"defender-spawn-to-post-yellow", DefenderSpawn, Post(Gate::Yellow), 0, yellow,
         {DefenderSpawn, Approach(Gate::Yellow), Inside(Gate::Yellow), Post(Gate::Yellow)}},
        {"defender-spawn-to-post-chamber", DefenderSpawn, chamberPost, 0, yellow,
         {DefenderSpawn, Approach(Gate::Yellow), Inside(Gate::Yellow), Approach(Gate::Chamber), Inside(Gate::Chamber),
          chamberPost}},
    };
    std::vector<ProbeRoute> const routes = ProbeRoutes();
    std::vector<WallCheck> const walls = WallChecks();
    Check(walls.size() == 5, "walls: five wall checks");
    for (Want const& want : wants)
    {
        bool found = false;
        for (WallCheck const& wall : walls)
            if (std::strcmp(wall.name, want.name) == 0)
                found = Exact(wall.from, want.from) && Exact(wall.to, want.to) && wall.destroyed == want.destroyed &&
                        wall.gates == want.gates;
        Check(found, want.name);
        bool route = false;
        for (ProbeRoute const& r : routes)
            route = route || std::strcmp(r.name, want.name) == 0;
        Check(!route, "walls: a wall check is never a probe route");
        Check(want.gates != 0 && (want.destroyed & want.gates) == 0 &&
                  Separating(RegionOf(want.from), RegionOf(want.to), want.destroyed) == want.gates,
              "walls: the set is the standing gates that separate the ends in the region model");
        int const first = FirstCrossedGate(want.walk, want.destroyed, 1.0f);
        Check(first >= 0 && (want.gates & Bit(Gate(first))) != 0, "walls: the walk meets a gate of the set first");
        int const past = FirstCrossedGate(want.walk, GateMask(want.destroyed | want.gates), 1.0f);
        Check(past < 0 || (want.gates & Bit(Gate(past))) == 0, "walls: with the set open the walk meets none of it");
    }
    for (ProbeRoute const& r : routes)
        for (WallCheck const& wall : walls)
            Check(std::strcmp(r.name, wall.name) != 0, "walls: no name is both a probe route and a wall check");
    // The audit: a planner route's mask must let the region model join its ends without a middle-wall drop (a navmesh
    // path takes none), or the strict probe sees it cross a gate its mask leaves standing; a wall check's mask keeps
    // its ends apart.
    for (ProbeRoute const& r : routes)
        Check(Reaches(RegionOf(r.from), RegionOf(r.to), r.destroyed, false), r.name);
    for (WallCheck const& wall : walls)
        Check(!Reaches(RegionOf(wall.from), RegionOf(wall.to), wall.destroyed, false), wall.name);
    // The planner routes that stay in one region (TestDefenders shows each order in its phase): a hunter back at the
    // East graveyard holds Blue's post while Blue stands; a crew at the spawn boards the nearer of Purple's guns once
    // Green is down, and of Red's once Blue is down; a spawn hunter holds Yellow from the courtyard once Green and
    // Purple are down. Each walk meets no gate whatever stands, so no mask fails it.
    struct Plain
    {
        char const* name;
        Vec3 from;
        Vec3 to;
        GateMask phase;
    };
    Plain const plain[] = {
        {"east-gy-to-post-blue", EastGraveyard, Post(Gate::Blue), 0},
        {"defender-spawn-to-cannon-10", DefenderSpawn, CannonPos(9), Bit(Gate::Green)},
        {"defender-spawn-to-cannon-7", DefenderSpawn, CannonPos(6), Bit(Gate::Blue)},
        {"defender-spawn-to-approach-yellow", DefenderSpawn, Approach(Gate::Yellow), courtyardOpen},
    };
    for (Plain const& want : plain)
    {
        bool found = false;
        for (ProbeRoute const& route : routes)
            if (std::strcmp(route.name, want.name) == 0)
                found = !route.vehicle && Exact(route.from, want.from) && Exact(route.to, want.to) &&
                        route.destroyed == want.phase;
        Check(found, want.name);
        Check(RegionOf(want.from) == RegionOf(want.to) && FirstCrossedGate({want.from, want.to}, 0, 1.0f) == -1,
              "plain routes: one region, and the walk meets no gate even with every gate standing");
    }
    // Probe routes walked only once a gate is down, probed with the gate state of that phase. Hold sends an East outer
    // bot to Purple's post only with Green and Red down, an inner bot to Red's post only with Blue and Yellow down, and
    // a spawn hunter to the chamber's approach only with Yellow down behind Green and Purple (TestDefenders). Cappers
    // take a banner only once BannerReachable lets them: West with Green down, East with Blue, Central with a middle
    // gate down behind its outer one (TestAttackers). A driver at Red's stand-off is let through Red to Yellow only
    // with Blue and Red down; before that NextLeg holds it at Red (TestExecutor). Along a walk through the opened gate
    // each passes the probe's crossing test under its mask, and fails it while that gate stands.
    struct PhaseRoute
    {
        char const* name;
        Vec3 from;
        Vec3 to;
        bool vehicle;
        GateMask phase;
        Gate through;
        std::vector<Vec3> walk;
    };
    GateMask const eastIn = Mask({Gate::Blue, Gate::Red});
    Vec3 const redStandOff = StandOff(Gate::Red);
    Vec3 const yellowWaypoint = DriveWaypoint(Gate::Yellow, redStandOff);
    Vec3 const central = BannerPos(Banner::Central);
    PhaseRoute const phased[] = {
        {"post-blue-to-post-purple", Post(Gate::Blue), Post(Gate::Purple), false, Mask({Gate::Green, Gate::Red}),
         Gate::Red,
         {Post(Gate::Blue), Approach(Gate::Red), HealerPost(Gate::Red), HealerPost(Gate::Purple), Post(Gate::Purple)}},
        {"last-gy-to-post-red", LastGraveyard, Post(Gate::Red), false, Mask({Gate::Blue, Gate::Yellow}), Gate::Yellow,
         {LastGraveyard, Inside(Gate::Yellow), Approach(Gate::Yellow), Post(Gate::Red)}},
        {"defender-spawn-to-approach-chamber", DefenderSpawn, Approach(Gate::Chamber), false,
         Mask({Gate::Green, Gate::Purple, Gate::Yellow}), Gate::Yellow,
         {DefenderSpawn, Approach(Gate::Yellow), Inside(Gate::Yellow), Approach(Gate::Chamber)}},
        {"standoff-green-to-west-banner", StandOff(Gate::Green), BannerPos(Banner::West), false, Bit(Gate::Green),
         Gate::Green,
         {StandOff(Gate::Green), Approach(Gate::Green), Inside(Gate::Green), BannerPos(Banner::West)}},
        {"standoff-blue-to-east-banner", StandOff(Gate::Blue), BannerPos(Banner::East), false, Bit(Gate::Blue),
         Gate::Blue, {StandOff(Gate::Blue), Approach(Gate::Blue), Inside(Gate::Blue), BannerPos(Banner::East)}},
        {"standoff-purple-to-central-banner", StandOff(Gate::Purple), central, false, courtyardOpen, Gate::Purple,
         {StandOff(Gate::Purple), Approach(Gate::Purple), Inside(Gate::Purple), HealerPost(Gate::Purple), central}},
        {"standoff-red-to-central-banner", redStandOff, central, false, eastIn, Gate::Red,
         {redStandOff, Approach(Gate::Red), HealerPost(Gate::Red), central}},
        {"standoff-red-to-yellow-waypoint", redStandOff, yellowWaypoint, true, eastIn, Gate::Red,
         {redStandOff, Approach(Gate::Red), HealerPost(Gate::Red), yellowWaypoint}},
        {"standoff-red-to-yellow-standoff", redStandOff, StandOff(Gate::Yellow), true, eastIn, Gate::Red,
         {redStandOff, Approach(Gate::Red), HealerPost(Gate::Red), StandOff(Gate::Yellow)}},
    };
    for (PhaseRoute const& want : phased)
    {
        GateMask const standing = GateMask(want.phase & ~Bit(want.through));
        bool found = false;
        GateMask probed = 0;
        for (ProbeRoute const& route : routes)
            if (std::strcmp(route.name, want.name) == 0)
            {
                found = route.vehicle == want.vehicle && Exact(route.from, want.from) && Exact(route.to, want.to);
                probed = route.destroyed;
            }
        Check(found && probed == want.phase, want.name);
        Check(Reaches(RegionOf(want.from), RegionOf(want.to), probed, true) &&
                  !Reaches(RegionOf(want.from), RegionOf(want.to), standing, true),
              "phase routes: the region model opens each only with its gate down");
        Check(FirstCrossedGate(want.walk, probed, 1.0f) == -1,
              "phase routes: a walk through the opened gate passes the probe under the route's mask");
        Check(FirstCrossedGate(want.walk, standing, 1.0f) == int(want.through),
              "phase routes: and crosses that gate while it stands");
    }
}

namespace
{
// The fixture's Horde bots defend. In a full side ranks 0-3 are the ranged crews, 4-12 hunters, 13 and 14 healers.
std::uint64_t Defender(Snapshot const& s, std::size_t rank) { return Rank(s, Side::Horde, false)[rank]; }
Order Def(Snapshot const& s, std::uint64_t guid) { return Plan(s, guid, Side::Alliance); }
// The same plan with DefendOuterGates false: the defenders cannot reach the outer gates (ruling R10).
Order Inner(Snapshot const& s, std::uint64_t guid) { return Plan(s, guid, Side::Alliance, false); }
// A defender standing at pos in the region the executor's tracker gives it (Member::region).
void Stand(Snapshot& s, std::uint64_t guid, Vec3 pos, Region region)
{
    Member& m = Find(s, guid);
    m.pos = pos;
    m.region = region;
}
// Seated at a gun: the tracker has it on the side the gun is reached from.
void SeatGun(Snapshot& s, std::uint64_t guid, std::size_t slot)
{
    s.cannons[slot].occupant = guid;
    Member& m = Find(s, guid);
    m.seat = Seat::Cannon;
    m.slot = static_cast<std::int8_t>(slot);
    m.pos = s.cannons[slot].pos;
    m.region = GunRegion(slot);
}
void Unseat(Snapshot& s, std::uint64_t guid, std::size_t slot)
{
    s.cannons[slot].occupant = 0;
    Member& m = Find(s, guid);
    m.seat = Seat::None;
    m.slot = -1;
}
// Demolisher `slot` driven by the Alliance bot of rank `driver`, standing at pos with pct health.
void DriveAt(Snapshot& s, std::size_t slot, std::size_t driver, Vec3 pos, float pct)
{
    if (!s.demolishers[slot].present)
    {
        s.demolishers[slot] = Vehicle(DemolisherSpawn(slot));
        s.demolishers[slot].guid = 1000 + slot;
    }
    SeatIn(s, Ranked(s, driver), slot);
    Place(s, slot, pos);
    s.demolishers[slot].healthPct = pct;
}
Vec3 East(Vec3 p, float dx) { return Vec3{p.x + dx, p.y, p.z}; }
// A courtyard bot that has walked down its lane's drop to the outer post it was sent to.
void AtPost(Snapshot& s, std::uint64_t guid)
{
    Order const o = Def(s, guid);
    Stand(s, guid, o.dest, LaneOf(o.dest) == Lane::West ? Region::WestOuter : Region::EastOuter);
}
bool Posts(Order const& o, Vec3 dest, std::int8_t via)
{
    return o.act == Act::Move && Exact(o.dest, dest) && o.via == via && !o.urgent && o.target == 0;
}
}  // namespace

void TestDefenders()
{
    // The fixture: ranks 0-3 crew the four outer guns, 4-12 hunt, 13 and 14 heal.
    {
        Snapshot s = Match(15);
        bool dealt = true;
        for (std::size_t r = 0; r < 15; ++r)
        {
            Role const want = r < 4 ? Role::Crew : (r < 13 ? Role::Hunter : Role::Healer);
            dealt = dealt && Def(s, Defender(s, r)).role == want;
        }
        Check(dealt, "defenders: fixture: ranks 0-3 crew, 4-12 hunt, 13 and 14 heal");
        Check(Find(s, Defender(s, 0)).kind == Kind::Ranged, "defenders: fixture: rank 0 is ranged");
    }
    // The preamble holds for defenders: the swap, commands, death and real players.
    {
        Snapshot s = Match(15);
        std::uint64_t const bot = Defender(s, 4);
        Order const swap = Plan(s, bot, Side::Horde);
        Check(swap.swap && swap.act == Act::None, "defenders: a change of attackers gives a defender the swap");
        Find(s, bot).commanded = true;
        Check(Def(s, bot).act == Act::None, "defenders: a commanded defender gets no order");
        Find(s, bot).commanded = false;
        Find(s, bot).alive = false;
        Check(Def(s, bot).act == Act::None, "defenders: a dead defender gets no order");
        s.members.push_back(RealPlayer(900, Side::Horde, DefenderSpawn));
        Check(Def(s, 900).act == Act::None, "defenders: a real defender gets no order");
    }

    // Crews board the guns of the attacked gates at once, by their lane's middle-wall drop for the outer walls.
    {
        Snapshot s = Match(15);
        s.phase = Phase::Warmup;
        s.liveMs = 0;
        std::uint64_t const crew = Defender(s, 0);
        Order o = Def(s, crew);
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 1 && Exact(o.dest, CannonPos(1)) &&
                  o.via == 0 && o.lane == Lane::West,
              "crew: in warmup rank 0 boards Green's cannon 1, the nearest, by the West drop");
        o = Def(s, Defender(s, 1));
        Check(o.act == Act::Board && o.slot == 4 && o.via == 1 && o.lane == Lane::East,
              "crew: rank 1 boards Blue's cannon 4 by the East drop");
        o = Def(s, Defender(s, 2));
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 0 && Exact(o.dest, CannonPos(0)) &&
                  o.via == 0 && o.lane == Lane::West,
              "crew: rank 2 boards Green's cannon 0 by the West drop");
        o = Def(s, Defender(s, 3));
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 5 && Exact(o.dest, CannonPos(5)) &&
                  o.via == 1 && o.lane == Lane::East,
              "crew: rank 3 boards Blue's cannon 5 by the East drop");
        SeatGun(s, crew, 1);
        o = Def(s, crew);
        Check(o.act == Act::Crew && o.role == Role::Crew && o.slot == 1 && o.target == 0,
              "crew: seated at cannon 1 it crews it, with no demolisher to aim at");
        s.phase = Phase::Live;
        s.liveMs = 30000;
        Check(Def(s, crew).act == Act::Crew, "crew: and keeps crewing it once the round is live");
    }
    // ReservedNearRealPlayer for cannons: a gun a real defender stands beside is left to him.
    {
        Snapshot s = Match(15);
        Vec3 beside = CannonPos(1);
        beside.x -= 6.0f;
        s.members.push_back(RealPlayer(900, Side::Horde, beside));
        Order const o = Def(s, Defender(s, 0));
        Check(o.act == Act::Board && o.slot == 4, "crew: rank 0 leaves the gun a real defender stands beside");
        Check(o.lane == Lane::East && o.via == 1, "crew: a crew's lane and drop are its gun's, not its rank's");
        Order const second = Def(s, Defender(s, 1));
        Order const third = Def(s, Defender(s, 2));
        Order const fourth = Def(s, Defender(s, 3));
        Check(second.act == Act::Board && second.role == Role::Crew && second.slot == 0 && second.via == 0 &&
                  third.act == Act::Board && third.role == Role::Crew && third.slot == 5 && third.via == 1 &&
                  fourth.role == Role::Hunter && Posts(fourth, Post(Gate::Blue), 1),
              "crew: three free guns make three crews on guns 4, 0 and 5; rank 3 hunts at Blue");
    }

    // Hunters post 8 yd inside their lane's next gate; the outer posts are reached by the lane's middle-wall drop.
    {
        Snapshot s = Match(15);
        std::uint64_t const west = Defender(s, 4);
        std::uint64_t const east = Defender(s, 5);
        Order o = Def(s, west);
        Check(Posts(o, Post(Gate::Green), 0) && o.role == Role::Hunter && o.lane == Lane::West,
              "hunter: a West hunter posts at Green by the West drop, not urgent");
        o = Def(s, east);
        Check(Posts(o, Post(Gate::Blue), 1) && o.role == Role::Hunter && o.lane == Lane::East,
              "hunter: an East hunter posts at Blue by the East drop");
        Destroy(s, {Gate::Green});
        Check(Posts(Def(s, west), Post(Gate::Purple), -1) && Posts(Def(s, east), Post(Gate::Purple), -1),
              "hunter: with Green destroyed both fall back to Purple, with no drop");
        Destroy(s, {Gate::Blue});
        Check(Posts(Def(s, west), Post(Gate::Purple), -1) && Posts(Def(s, east), Post(Gate::Red), -1),
              "hunter: with both outer gates destroyed West holds Purple and East holds Red");
        Destroy(s, {Gate::Purple});
        Check(Posts(Def(s, west), Approach(Gate::Yellow), -1) && Posts(Def(s, east), Approach(Gate::Yellow), -1),
              "hunter: with Purple destroyed too both hold Yellow from the courtyard: its post is behind it (C2)");
    }
    // The planner routes from the spawn that replace the posts behind Yellow and the chamber (wall checks): a hunter
    // holds Yellow from the courtyard once Green and Purple are down, and the chamber from outside once Yellow is down.
    {
        Snapshot s = Match(15);
        std::uint64_t const hunter = Defender(s, 5);
        Check(!Posts(Def(s, hunter), Approach(Gate::Yellow), -1),
              "phase: while the outer gates stand a spawn hunter does not hold Yellow");
        Destroy(s, {Gate::Green, Gate::Purple});
        Check(Posts(Def(s, hunter), Approach(Gate::Yellow), -1),
              "phase: with Green and Purple down it holds Yellow from outside (defender-spawn-to-approach-yellow)");
        Destroy(s, {Gate::Yellow});
        Check(Posts(Def(s, hunter), Approach(Gate::Chamber), -1),
              "phase: with Yellow down too it holds the chamber from outside (defender-spawn-to-approach-chamber)");
    }
    // The planner routes from the wall checks' starts, each in its phase.
    {
        Snapshot s = Match(15);
        std::uint64_t const back = Defender(s, 5);
        Stand(s, back, EastGraveyard, Region::EastOuter);
        Check(Posts(Def(s, back), Post(Gate::Blue), -1),
              "phase: a hunter back at the East graveyard holds Blue's post while Blue stands (east-gy-to-post-blue)");
        Destroy(s, {Gate::Blue});
        Check(Posts(Def(s, back), Approach(Gate::Red), -1), "phase: with Blue down it holds Red from outside instead");
    }
    {
        Snapshot s = Match(15);
        std::uint64_t const crew = Defender(s, 0);
        Order o = Def(s, crew);
        Check(o.act == Act::Board && o.slot != 9 && o.slot != 6,
              "phase: while the outer gates stand a crew at the spawn boards an outer gun");
        Destroy(s, {Gate::Green});
        o = Def(s, crew);
        Check(o.act == Act::Board && o.slot == 9 && o.via == -1 && Exact(o.dest, CannonPos(9)),
              "phase: with Green down it boards Purple's nearer gun (defender-spawn-to-cannon-10)");
    }
    {
        Snapshot s = Match(15);
        Destroy(s, {Gate::Blue});
        Order const o = Def(s, Defender(s, 0));
        Check(o.act == Act::Board && o.slot == 6 && o.via == -1 && Exact(o.dest, CannonPos(6)),
              "phase: with Blue down it boards Red's nearer gun (defender-spawn-to-cannon-7)");
    }
    // The phases of two probe routes: Hold sends a bot down each only once the gate on its way is down.
    {
        Snapshot s = Match(15);
        std::uint64_t const east = Defender(s, 5);
        Stand(s, east, Post(Gate::Blue), Region::EastOuter);
        Destroy(s, {Gate::Green});
        Check(Posts(Def(s, east), Post(Gate::Blue), -1),
              "phase: an East hunter at Blue's post with Green down stays there: Purple's post is behind Red");
        Destroy(s, {Gate::Red});
        Check(Posts(Def(s, east), Post(Gate::Purple), -1),
              "phase: with Red down too it walks to Purple's post (post-blue-to-post-purple, green+red)");
    }
    {
        Snapshot s = Match(15);
        std::uint64_t const inner = Defender(s, 5);
        Stand(s, inner, LastGraveyard, Region::Inner);
        Destroy(s, {Gate::Blue});
        Check(Posts(Def(s, inner), Post(Gate::Yellow), -1),
              "phase: a hunter back at the last graveyard with Blue down holds Yellow from inside");
        Destroy(s, {Gate::Yellow});
        Check(Posts(Def(s, inner), Post(Gate::Red), -1),
              "phase: with Yellow down too it walks to Red's post (last-gy-to-post-red, blue+yellow)");
    }
    // DefendOuterGates false (R10): the posts move to the middle gates, and the outer guns get no crew.
    {
        Snapshot s = Match(15);
        Check(Posts(Inner(s, Defender(s, 4)), Post(Gate::Purple), -1) &&
                  Posts(Inner(s, Defender(s, 5)), Post(Gate::Red), -1),
              "inner: without the outer gates West posts at Purple and East at Red");
        Order const o = Inner(s, Defender(s, 0));
        Check(Posts(o, Post(Gate::Purple), -1) && o.role == Role::Hunter,
              "inner: with the outer guns out of reach rank 0 hunts at Purple");
        std::uint64_t const east = Defender(s, 5);
        Order const a = Def(s, east);
        Order const b = Plan(s, east, Side::Alliance, DefendOuterGates);
        Order const c = Plan(s, east, Side::Alliance, !DefendOuterGates);
        Check(a.act == b.act && Exact(a.dest, b.dest) && a.via == b.via && a.role == b.role && !Exact(a.dest, c.dest),
              "inner: the three-argument Plan uses DefendOuterGates");
        Destroy(s, {Gate::Green});
        Order const crew = Inner(s, Defender(s, 0));
        Check(crew.act == Act::Board && crew.slot == 9 && crew.via == -1 &&
                  Posts(Inner(s, Defender(s, 5)), Post(Gate::Purple), -1),
              "inner: with Green destroyed Purple's guns are crewed and both lanes hold Purple");
    }
    // Healers stand 18 yd inside their lane's gate, behind its hunters, and never hunt.
    {
        Snapshot s = Match(15);
        Order o = Def(s, Defender(s, 14));
        Check(Posts(o, HealerPost(Gate::Green), 0) && o.role == Role::Healer && o.lane == Lane::West,
              "healer: the West healer stands behind Green's hunters, by the West drop");
        o = Def(s, Defender(s, 13));
        Check(Posts(o, HealerPost(Gate::Blue), 1) && o.role == Role::Healer,
              "healer: the East healer stands behind Blue's hunters, by the East drop");
        Destroy(s, {Gate::Green});
        std::uint64_t const medic = Defender(s, 14);
        Stand(s, medic, Along(Gate::Green, -60.0f, 30.0f), Region::WestOuter);
        DriveAt(s, 2, 0, Along(Gate::Green, -50.0f, 30.0f), 50.0f);
        Check(Posts(Def(s, medic), Approach(Gate::Purple), -1),
              "healer: in the West outer ground with Green destroyed it holds Purple from outside, and hunts nothing");
        Stand(s, medic, DefenderSpawn, Region::Courtyard);
        Check(Posts(Def(s, medic), HealerPost(Gate::Purple), -1),
              "healer: from the courtyard it stands behind Purple's hunters");
    }

    // Hunting: the nearest driven demolisher within 45 yd that no intact gate stands in front of. The hunter stands
    // in the West outer ground behind the fallen Green, so it holds Purple from outside when it hunts nothing.
    {
        Snapshot s = Match(15);
        Destroy(s, {Gate::Green});
        std::uint64_t const hunter = Defender(s, 4);
        Stand(s, hunter, Along(Gate::Green, -60.0f, 30.0f), Region::WestOuter);
        DriveAt(s, 2, 0, Along(Gate::Green, -20.0f, 30.0f), 100.0f);
        Order o = Def(s, hunter);
        Check(o.act == Act::Hunt && o.role == Role::Hunter && o.slot == 2 && o.target == 1002 && o.urgent &&
                  Exact(o.dest, s.demolishers[2].pos),
              "hunt: a demolisher driven 40 yd from a hunter is hunted, urgent");
        Place(s, 2, Along(Gate::Green, -15.1f, 30.0f));
        Check(Def(s, hunter).act == Act::Hunt, "hunt: 44.9 yd off it is hunted");
        Place(s, 2, Along(Gate::Green, -14.9f, 30.0f));
        Check(Posts(Def(s, hunter), Approach(Gate::Purple), -1), "hunt: 45.1 yd off it is not");
        Place(s, 2, Along(Gate::Green, -10.0f, 30.0f));
        Check(Posts(Def(s, hunter), Approach(Gate::Purple), -1),
              "hunt: 50 yd off it is not: the hunter holds Purple from outside");
        DriveAt(s, 3, 2, Along(Gate::Green, -30.0f, 30.0f), 100.0f);
        Place(s, 2, Along(Gate::Green, -25.0f, 30.0f));
        o = Def(s, hunter);
        Check(o.act == Act::Hunt && o.slot == 3 && o.target == 1003, "hunt: of two in reach the nearer is hunted");
        s.demolishers[3].occupant = 0;
        Check(Def(s, hunter).slot == 2, "hunt: an empty demolisher is not hunted");
        s.demolishers[2].alive = false;
        Check(Posts(Def(s, hunter), Approach(Gate::Purple), -1), "hunt: nor a dead one");
    }
    // No crew is left without a gun (review New 2): a healer sits in Green's gun 1, so of the four crew places one
    // finds no free gun and its bot hunts instead.
    {
        Snapshot s = Match(15);
        std::uint64_t const medic = Defender(s, 13);
        SeatGun(s, medic, 1);
        std::uint64_t const spare = Defender(s, 3);
        Order o = Def(s, spare);
        Check(o.role == Role::Hunter && Posts(o, Post(Gate::Blue), 1),
              "gunless: rank 3, with every gun it reaches taken, is a hunter and holds Blue");
        Check(Def(s, Defender(s, 4)).role == Role::Hunter,
              "gunless: and no lower rank gets a crew place without a gun");
        Stand(s, spare, Post(Gate::Blue), Region::EastOuter);
        DriveAt(s, 5, 0, DemolisherSpawn(5), 100.0f);
        o = Def(s, spare);
        Check(o.role == Role::Hunter && o.act == Act::Hunt && o.slot == 5 && o.target == 1005,
              "gunless: at Blue's post it hunts a workshop demolisher driven 34 yd off");
        o = Def(s, medic);
        Check(o.act == Act::Leave && o.role == Role::Healer, "leave: a healer in a gun leaves it");
    }
    // The closed-gate rule: a demolisher outside an intact gate is never hunted from inside it.
    {
        Snapshot s = Match(15);
        Destroy(s, {Gate::Green});
        std::uint64_t const hunter = Defender(s, 4);
        Stand(s, hunter, Post(Gate::Purple), Region::Courtyard);
        DriveAt(s, 2, 0, StandOff(Gate::Purple), 100.0f);
        Check(Dist2d(Post(Gate::Purple), StandOff(Gate::Purple)) < HuntRange &&
                  Posts(Def(s, hunter), Post(Gate::Purple), -1),
              "hunt: a demolisher 23 yd off but outside intact Purple is not hunted from Purple's post");
        Destroy(s, {Gate::Purple});
        Order const o = Def(s, hunter);
        Check(o.act == Act::Hunt && o.slot == 2, "hunt: once Purple falls it is");
    }

    // A crew aims at the weakest driven demolisher 10-70 yd from its gun (Rocket Blast's band).
    {
        Snapshot s = Match(15);
        std::uint64_t const crew = Defender(s, 0);
        SeatGun(s, crew, 1);
        Vec3 const gun = CannonPos(1);
        DriveAt(s, 2, 0, East(gun, 30.0f), 80.0f);
        DriveAt(s, 3, 2, East(gun, 60.0f), 40.0f);
        Order o = Def(s, crew);
        Check(o.act == Act::Crew && o.slot == 1 && o.target == 1003,
              "crew: of two driven demolishers 30 and 60 yd off, at 80% and 40%, it aims at the 40% one");
        DriveAt(s, 0, 1, East(gun, 5.0f), 10.0f);
        Check(Def(s, crew).target == 1003, "crew: one 5 yd off, inside Rocket Blast's 10 yd minimum, is never chosen");
        Place(s, 0, East(gun, 9.95f));
        Check(Def(s, crew).target == 1003, "crew: nor one 9.95 yd off");
        Place(s, 0, East(gun, 10.05f));
        Check(Def(s, crew).target == 1000, "crew: one 10.05 yd off is, and the weakest");
        Place(s, 0, East(gun, 69.95f));
        Check(Def(s, crew).target == 1000, "crew: and at 69.95 yd");
        Place(s, 0, East(gun, 70.05f));
        Check(Def(s, crew).target == 1003, "crew: not at 70.05 yd");
        s.demolishers[3].occupant = 0;
        Check(Def(s, crew).target == 1002, "crew: an empty demolisher is no target");
        s.demolishers[2].alive = false;
        Check(Def(s, crew).target == 0, "crew: nor a dead one");
    }

    // Leaving guns: a gate that falls frees its guns; a seat not dealt to its crew is given up.
    {
        Snapshot s = Match(15);
        std::uint64_t const third = Defender(s, 2);
        SeatGun(s, third, 0);
        Check(Def(s, third).act == Act::Crew, "leave: fixture: rank 2 crews cannon 0");
        Destroy(s, {Gate::Green});
        Order o = Def(s, third);
        Check(o.act == Act::Leave && o.role == Role::Hunter,
              "leave: with Green destroyed Purple's two guns take two crews, and rank 2 leaves cannon 0 to hunt");
        Snapshot t = Match(15);
        std::uint64_t const lead = Defender(t, 0);
        SeatGun(t, lead, 0);
        Destroy(t, {Gate::Green});
        o = Def(t, lead);
        Check(o.act == Act::Leave && o.role == Role::Hunter,
              "leave: rank 0 at cannon 0 with Green destroyed reaches no Purple gun but Purple's outside: it leaves");
        Unseat(t, lead, 0);
        o = Def(t, lead);
        Check(Posts(o, Approach(Gate::Purple), -1) && o.role == Role::Hunter && o.lane == Lane::West,
              "leave: and holds Purple from the West outer ground, not a Purple gun it cannot reach (C1)");
        // A crew at a working gun keeps it over a higher rank seated at a gun that no longer counts.
        Snapshot u = Match(15);
        Destroy(u, {Gate::Green});
        SeatGun(u, Defender(u, 0), 0);
        SeatGun(u, Defender(u, 2), 8);
        u.cannons[9].alive = false;
        o = Def(u, Defender(u, 2));
        Check(o.act == Act::Crew && o.slot == 8, "leave: with one working gun its seated crew keeps it");
        o = Def(u, Defender(u, 0));
        Check(o.act == Act::Leave && o.role == Role::Hunter, "leave: and rank 0 leaves its stale gun to hunt");
        // Defenders never drive.
        Snapshot v = Match(15);
        std::uint64_t const thief = Defender(v, 6);
        SeatIn(v, thief, 0);
        o = Def(v, thief);
        Check(o.act == Act::Leave && o.role == Role::Hunter, "leave: a defender in a demolisher leaves it");
    }
    // A death does not shrink the crew quota: the size rule counts the side's dead bots (R8).
    {
        Snapshot s = Match(8);
        std::size_t const guns[4] = {1, 4, 0, 5};
        std::uint64_t crews[4] = {0, 0, 0, 0};
        for (std::size_t r = 0; r < 4; ++r)
        {
            crews[r] = Defender(s, r);
            SeatGun(s, crews[r], guns[r]);
        }
        Find(s, Defender(s, 4)).alive = false;
        bool kept = Rank(s, Side::Horde, false).size() == 7;
        for (std::uint64_t guid : crews)
            kept = kept && Def(s, guid).act == Act::Crew;
        Check(kept, "quota: a side of eight with a hunter dead keeps its four crews at their guns");
        Snapshot seven = Match(7);
        Check(Def(seven, Defender(seven, 1)).act == Act::Board && Def(seven, Defender(seven, 2)).role == Role::Hunter,
              "quota: a side of seven deals two crews");
        Check(Count(DealRoles(Kinds(7, 0), NoneSeated(7), false, 0, 4, 8)).crew == 4 &&
                  Count(DealRoles(Kinds(7, 0), NoneSeated(7), false, 0, 4)).crew == 2,
              "quota: DealRoles counts teamSize, not the living, for the size rule");
    }

    // The relic phase: the chamber is down. Crews leave their guns; everyone holds the relic floor.
    {
        Snapshot s = Match(15);
        Destroy(s, {Gate::Green, Gate::Purple, Gate::Yellow, Gate::Chamber});
        std::uint64_t const crew = Defender(s, 0);
        SeatGun(s, crew, 8);
        Order o = Def(s, crew);
        Check(o.act == Act::Leave, "relic: a seated crew leaves its gun once the chamber falls");
        std::uint64_t const hunter = Defender(s, 4);
        o = Def(s, hunter);
        Check(o.act == Act::Move && Exact(o.dest, RelicFloor) && o.target == 0 && o.urgent,
              "relic: a hunter runs to the relic floor, urgent from afar, with no attacker there");
        std::uint64_t const distant = Ranked(s, 6);
        std::uint64_t const closest = Ranked(s, 7);
        Find(s, distant).pos = East(RelicFloor, 20.0f);
        o = Def(s, hunter);
        Check(o.urgent && o.target == 0,
              "relic: from afar it runs and fights nobody, the attacker at the floor too (M2)");
        Stand(s, hunter, East(RelicFloor, 24.9f), Region::Chamber);
        o = Def(s, hunter);
        Check(o.act == Act::Move && Exact(o.dest, RelicFloor) && !o.urgent && o.target == distant,
              "relic: 24.9 yd from the floor it fights the attacker 20 yd from it");
        Stand(s, hunter, East(RelicFloor, 25.1f), Region::Chamber);
        o = Def(s, hunter);
        Check(o.urgent && o.target == 0, "relic: 25.1 yd off it still runs");
        Find(s, closest).pos = East(RelicFloor, -10.0f);
        Stand(s, hunter, East(RelicFloor, 22.0f), Region::Chamber);
        o = Def(s, hunter);
        Check(o.target == closest && !o.urgent && Exact(o.dest, RelicFloor),
              "relic: the attacker nearest the floor comes first, and 22 yd off the hunter fights");
        Find(s, closest).alive = false;
        Check(Def(s, hunter).target == distant, "relic: a dead attacker is no target");
        Find(s, distant).pos = East(RelicFloor, 25.1f);
        Check(Def(s, hunter).target == 0, "relic: an attacker 25.1 yd off is not");
        Find(s, distant).pos = East(RelicFloor, 5.0f);
        std::uint64_t const medic = Defender(s, 13);
        Stand(s, medic, East(RelicFloor, 10.0f), Region::Chamber);
        Order const healer = Def(s, medic);
        Check(healer.act == Act::Move && Exact(healer.dest, RelicFloor) && !healer.urgent && healer.target == 0,
              "relic: a healer holds the floor too, and attacks nothing");
    }
    // Ruling C1 and the review's probe cases (P2-P8): defenders go only where their region reaches on foot.
    // P1 / I1: bots at their outer posts keep their lane when a bot above them dies.
    {
        Snapshot s = Match(15);
        std::vector<std::uint64_t> const ranks = Rank(s, Side::Horde, false);
        for (std::size_t r = 4; r < 15; ++r)
            AtPost(s, ranks[r]);
        std::vector<Order> before;
        for (std::size_t r = 5; r < 15; ++r)
            before.push_back(Def(s, ranks[r]));
        Check(Posts(before[0], Post(Gate::Blue), -1) && Posts(before[1], Post(Gate::Green), -1) &&
                  Posts(before[8], HealerPost(Gate::Blue), -1) && Posts(before[9], HealerPost(Gate::Green), -1),
              "lanes: fixture: at their outer posts ranks 5, 6, 13 and 14 hold them with no drop");
        Find(s, ranks[4]).alive = false;
        bool kept = true;
        for (std::size_t r = 5; r < 15; ++r)
        {
            Order const now = Def(s, ranks[r]);
            Order const& was = before[r - 5];
            kept = kept && now.act == Act::Move && Exact(now.dest, was.dest) && now.via == -1 && now.lane == was.lane;
        }
        Check(kept, "lanes: a death above them sends none of the bots at the outer posts to the other lane (I1)");
        Snapshot c = Match(15);
        std::uint64_t const sixth = Defender(c, 6);
        Check(Posts(Def(c, sixth), Post(Gate::Green), 0), "lanes: fixture: rank 6 in the courtyard is West by rank");
        Find(c, Defender(c, 4)).alive = false;
        Check(Posts(Def(c, sixth), Post(Gate::Blue), 1),
              "lanes: a courtyard bot still takes its rank's lane: one rank up it is East (ruling I1)");
    }
    // P2, P8: a breach seen from the outer posts.
    {
        Snapshot s = Match(15);
        std::uint64_t const west = Defender(s, 4);
        std::uint64_t const east = Defender(s, 5);
        Stand(s, west, Post(Gate::Green), Region::WestOuter);
        Stand(s, east, Post(Gate::Blue), Region::EastOuter);
        Destroy(s, {Gate::Green});
        Order o = Def(s, west);
        Check(Posts(o, Approach(Gate::Purple), -1) && o.role == Role::Hunter && o.lane == Lane::West,
              "breach: Green falls: the West hunter at its post holds Purple from outside, its post being behind it");
        o = Def(s, east);
        Check(Posts(o, Post(Gate::Blue), -1) && o.role == Role::Hunter && o.lane == Lane::East,
              "breach: the East hunter, sealed between Blue and Red, holds Blue's post, the nearest it reaches");
        SeatGun(s, Defender(s, 0), 1);
        Destroy(s, {Gate::Blue});
        o = Def(s, west);
        Check(Posts(o, Approach(Gate::Purple), -1), "breach: both outer gates down: West holds Purple from outside");
        o = Def(s, east);
        Check(Posts(o, Approach(Gate::Red), -1) && o.lane == Lane::East,
              "breach: and East holds Red from outside");
        o = Def(s, Defender(s, 0));
        Check(o.act == Act::Leave && o.role == Role::Hunter,
              "breach: a crew at Green's gun 1, reaching Purple's outside but no attacked gun, leaves it");
        std::uint64_t const beach = Defender(s, 5);
        Stand(s, beach, WestShore, Region::Beach);
        o = Def(s, beach);
        Check(Posts(o, Approach(Gate::Purple), -1) && o.lane == Lane::West,
              "breach: a defender on the beach takes the side it stands on, not its rank's");
    }
    // P3 and ruling c: crews sealed off from every attacked gate keep their guns, outside the crew count.
    {
        Snapshot s = Match(15);
        std::vector<std::uint64_t> const r = Rank(s, Side::Horde, false);
        std::size_t const guns[4] = {1, 4, 0, 5};
        for (std::size_t i = 0; i < 4; ++i)
            SeatGun(s, r[i], guns[i]);
        Destroy(s, {Gate::Green});
        Order o = Def(s, r[1]);
        Check(o.act == Act::Crew && o.role == Role::Crew && o.slot == 4 && o.lane == Lane::East,
              "sealed: Green falls: the crew at Blue's gun 4, sealed between Blue and Red, keeps it");
        o = Def(s, r[3]);
        Check(o.act == Act::Crew && o.slot == 5, "sealed: and the crew at gun 5 too");
        o = Def(s, r[0]);
        Check(o.act == Act::Leave && o.role == Role::Hunter, "sealed: Green's crews reach Purple's outside and leave");
        o = Def(s, r[4]);
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 9 && o.via == -1,
              "sealed: Purple's two guns go to the next ranks in the courtyard: rank 4 to gun 9");
        o = Def(s, r[5]);
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 8, "sealed: rank 5 to gun 8");
        Unseat(s, r[1], 4);
        o = Def(s, r[1]);
        Check(Posts(o, Post(Gate::Blue), -1) && o.role == Role::Hunter,
              "sealed: off its gun it is dealt no gun it cannot reach and holds Blue's post");
    }
    // Crews take only guns they reach, at gates whose guns still stand.
    {
        Snapshot s = Match(15);
        std::vector<std::uint64_t> const r = Rank(s, Side::Horde, false);
        SeatGun(s, r[0], 1);
        SeatGun(s, r[1], 0);
        Stand(s, r[2], WestGraveyard, Region::WestOuter);
        Order o = Def(s, r[2]);
        Check(o.role == Role::Hunter && Posts(o, Post(Gate::Green), -1),
              "reach: with Green's guns taken rank 2 in the West outer ground gets no Blue gun and hunts at Green");
        o = Def(s, r[3]);
        Check(o.act == Act::Board && o.slot == 4 && o.via == 1, "reach: the courtyard's rank 3 takes Blue's gun 4");
        o = Def(s, r[4]);
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 5 && o.via == 1,
              "reach: and rank 2's place passes to the courtyard's rank 4, who mans gun 5 (New 2)");
        Snapshot t = Match(15);
        std::vector<std::uint64_t> const u = Rank(t, Side::Horde, false);
        t.cannons[0].alive = false;
        t.cannons[1].alive = false;
        Stand(t, u[0], WestGraveyard, Region::WestOuter);
        o = Def(t, u[0]);
        Check(o.role == Role::Hunter && Posts(o, Post(Gate::Green), -1),
              "reach: with Green's guns dead rank 0 in the West outer ground is no crew and hunts at Green");
        Check(Def(t, u[1]).act == Act::Board && Def(t, u[1]).slot == 4 && Def(t, u[2]).act == Act::Board &&
                  Def(t, u[2]).slot == 5 && Def(t, u[3]).role == Role::Hunter,
              "reach: Blue's two guns go to ranks 1 and 2 in the courtyard, and rank 3 hunts");
        // A seated bot that reaches an attacked gun is dealt one: it leaves a gun that is not attacked for it.
        Snapshot v = Match(15);
        std::uint64_t const lead = Defender(v, 0);
        SeatGun(v, lead, 7);
        o = Def(v, lead);
        Check(o.act == Act::Leave && o.role == Role::Crew, "reach: a crew at Red's gun 7, not attacked, leaves it");
        Unseat(v, lead, 7);
        o = Def(v, lead);
        Check(o.act == Act::Board && o.slot == 4 && o.via == 1 && o.lane == Lane::East,
              "reach: and boards Blue's gun 4, the nearest, by the East drop");
        // A seated crew's lane is its gun's: rank 1 (East by rank) at Purple's gun 9.
        Snapshot w = Match(15);
        Destroy(w, {Gate::Green});
        SeatGun(w, Defender(w, 1), 9);
        o = Def(w, Defender(w, 1));
        Check(o.act == Act::Crew && o.slot == 9 && o.lane == Lane::West, "reach: a crew at gun 9 is in the West lane");
    }
    // Review New 2, case R1: both Blue crews die while the hunters stand at their outer posts. Rank 4 at Green's post
    // reaches no free gun and stays a hunter; the places pass to rank 5 and rank 7 at Blue's post.
    {
        Snapshot s = Match(15);
        std::vector<std::uint64_t> const r = Rank(s, Side::Horde, false);
        for (std::size_t i = 4; i < 15; ++i)
            AtPost(s, r[i]);
        std::size_t const guns[4] = {1, 4, 0, 5};
        for (std::size_t i = 0; i < 4; ++i)
            SeatGun(s, r[i], guns[i]);
        for (std::size_t i : {std::size_t(1), std::size_t(3)})
        {
            Unseat(s, r[i], guns[i]);
            Find(s, r[i]).alive = false;
        }
        Order o = Def(s, r[4]);
        Check(o.role == Role::Hunter && Posts(o, Post(Gate::Green), -1),
              "places: with both Blue crews dead rank 4 at Green's post reaches no free gun and hunts at Green");
        o = Def(s, r[5]);
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 5 && o.via == -1,
              "places: rank 5 at Blue's post boards gun 5");
        o = Def(s, r[6]);
        Check(o.role == Role::Hunter && Posts(o, Post(Gate::Green), -1), "places: rank 6 at Green's post hunts too");
        o = Def(s, r[7]);
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 4 && o.via == -1,
              "places: and rank 7 at Blue's post mans gun 4: no free gun stays empty");
        Check(Def(s, r[0]).act == Act::Crew && Def(s, r[2]).act == Act::Crew, "places: Green's crews keep their guns");
        // Two places freed at once: rank 5 stands at Green's post too, so ranks 4 and 5 both find no free gun.
        Stand(s, r[5], Post(Gate::Green), Region::WestOuter);
        Check(Def(s, r[4]).role == Role::Hunter && Def(s, r[5]).role == Role::Hunter &&
                  Def(s, r[6]).role == Role::Hunter,
              "places: ranks 4, 5 and 6 at Green's post reach no free gun");
        o = Def(s, r[7]);
        Order const ninth = Def(s, r[9]);
        Check(o.act == Act::Board && o.slot == 5 && ninth.act == Act::Board && ninth.role == Role::Crew &&
                  ninth.slot == 4,
              "places: both places pass down to ranks 7 and 9 at Blue's post, who man guns 5 and 4");
    }
    // P4: respawns at the outer graveyards with nothing destroyed.
    {
        Snapshot s = Match(15);
        std::vector<std::uint64_t> const r = Rank(s, Side::Horde, false);
        Stand(s, r[4], EastGraveyard, Region::EastOuter);
        Order o = Def(s, r[4]);
        Check(Posts(o, Post(Gate::Blue), -1) && o.lane == Lane::East && o.role == Role::Hunter,
              "respawn: a West hunter back at the East graveyard holds Blue, with no drop");
        Stand(s, r[5], WestGraveyard, Region::WestOuter);
        o = Def(s, r[5]);
        Check(Posts(o, Post(Gate::Green), -1) && o.lane == Lane::West,
              "respawn: an East hunter back at the West graveyard holds Green");
        Stand(s, r[14], EastGraveyard, Region::EastOuter);
        o = Def(s, r[14]);
        Check(Posts(o, HealerPost(Gate::Blue), -1) && o.role == Role::Healer,
              "respawn: a West healer back at the East graveyard stands behind Blue");
        Stand(s, r[0], WestGraveyard, Region::WestOuter);
        o = Def(s, r[0]);
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 0 && o.via == -1 && o.lane == Lane::West,
              "respawn: a crew back at the West graveyard boards Green's gun 0, the nearest it reaches");
    }
    // P5, P6: Yellow and the chamber.
    {
        Snapshot s = Match(15);
        std::vector<std::uint64_t> const r = Rank(s, Side::Horde, false);
        Destroy(s, {Gate::Green, Gate::Purple});
        Order o = Def(s, r[4]);
        Check(Posts(o, Approach(Gate::Yellow), -1) && o.role == Role::Hunter,
              "yellow: from the courtyard a hunter holds Yellow from outside (C2)");
        o = Def(s, r[0]);
        Check(Posts(o, Approach(Gate::Yellow), -1) && o.role == Role::Hunter,
              "yellow: Yellow's guns are behind it, so rank 0 in the courtyard crews none and holds there too");
        Check(Posts(Def(s, r[13]), Approach(Gate::Yellow), -1), "yellow: a healer holds the same outside spot");
        std::size_t const inner[3] = {0, 5, 6};
        for (std::size_t i : inner)
            Stand(s, r[i], LastGraveyard, Region::Inner);
        o = Def(s, r[0]);
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 3 && o.via == -1,
              "yellow: back at the defenders' last graveyard rank 0 boards Yellow's gun in slot 3, the nearest");
        o = Def(s, r[5]);
        Check(o.act == Act::Board && o.slot == 2, "yellow: rank 5 there boards slot 2");
        Check(Posts(Def(s, r[6]), Post(Gate::Yellow), -1), "yellow: and rank 6 there holds Yellow's post");
        Destroy(s, {Gate::Yellow});
        Check(Posts(Def(s, r[6]), Approach(Gate::Chamber), -1),
              "chamber: with Yellow down an inner hunter holds the chamber from outside: its post is behind the door");
        Check(Posts(Def(s, r[7]), Approach(Gate::Chamber), -1),
              "chamber: and so does a courtyard hunter, through the fallen Yellow");
    }
    // P7: the relic phase with the East outer ground sealed.
    {
        Snapshot s = Match(15);
        std::vector<std::uint64_t> const r = Rank(s, Side::Horde, false);
        Destroy(s, {Gate::Green, Gate::Purple, Gate::Yellow, Gate::Chamber});
        Stand(s, r[5], Post(Gate::Blue), Region::EastOuter);
        Order o = Def(s, r[5]);
        Check(Posts(o, Post(Gate::Blue), -1),
              "relic: a hunter sealed between Blue and Red holds Blue's post (ruling d)");
        SeatGun(s, r[1], 4);
        o = Def(s, r[1]);
        Check(o.act == Act::Crew && o.slot == 4, "relic: a crew sealed there keeps its gun");
        Stand(s, r[4], Approach(Gate::Purple), Region::WestOuter);
        o = Def(s, r[4]);
        Check(o.act == Act::Move && Exact(o.dest, RelicFloor) && o.urgent,
              "relic: from the West outer ground, through the fallen Purple, it runs for the relic");
    }
    // DefendOuterGates false: without the drops a bot already in an outer region still holds its gate.
    {
        Snapshot s = Match(15);
        std::vector<std::uint64_t> const r = Rank(s, Side::Horde, false);
        Stand(s, r[13], WestGraveyard, Region::WestOuter);
        Check(Posts(Inner(s, r[13]), HealerPost(Gate::Green), -1),
              "inner: a healer back at the West graveyard still stands behind Green");
        Stand(s, r[0], WestGraveyard, Region::WestOuter);
        Order const o = Inner(s, r[0]);
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 0 && o.via == -1,
              "inner: and a crew there boards Green's gun 0, the only crew that reaches one");
        Check(Posts(Inner(s, r[1]), Post(Gate::Red), -1) && Inner(s, r[1]).role == Role::Hunter,
              "inner: the courtyard's rank 1 cannot reach a gun and holds Red");
    }
    // M1: the band's far edge is a spell range, in 3D; the 10 yd minimum stays on the map.
    {
        Snapshot s = Match(15);
        std::uint64_t const crew = Defender(s, 0);
        SeatGun(s, crew, 1);
        Vec3 const gun = CannonPos(1);
        DriveAt(s, 2, 0, Vec3{gun.x + 60.0f, gun.y, gun.z - 40.0f}, 10.0f);
        DriveAt(s, 3, 2, East(gun, 30.0f), 90.0f);
        Check(Def(s, crew).target == 1003, "crew: a demolisher 60 yd off on the map but 72 yd away is out of reach");
        Place(s, 2, Vec3{gun.x + 60.0f, gun.y, gun.z - 30.0f});
        Check(Def(s, crew).target == 1002, "crew: 67 yd away it is in reach, and the weakest");
        Place(s, 2, Vec3{gun.x + 9.0f, gun.y, gun.z - 30.0f});
        Check(Def(s, crew).target == 1003, "crew: 9 yd off on the map below the wall is inside the minimum");
    }
    // Member::region is an input (architecture ruling): the executor's tracker sets it from events with known geometry,
    // and the defender planner trusts it over the position. RegionOf only guesses for a bot that is not tracked.
    {
        // The courtyard strip inside the Purple wall (review New 1), which RegionOf can misread: as a tracked courtyard
        // bot, a crew there boards gun 1 by the West drop, then Purple's gun 9; a hunter holds Green, then Purple.
        Vec3 const points[3] = {Vec3{1203.0f, 50.0f, 57.0f}, Vec3{1205.0f, 60.0f, 58.0f}, Vec3{1200.0f, 30.0f, 56.0f}};
        bool ordersOk = true;
        for (Vec3 const& p : points)
        {
            Snapshot s = Match(15);
            std::uint64_t const crew = Defender(s, 0);
            std::uint64_t const hunter = Defender(s, 4);
            Stand(s, crew, p, Region::Courtyard);
            Stand(s, hunter, p, Region::Courtyard);
            Order const board = Def(s, crew);
            Order const post = Def(s, hunter);
            ordersOk = ordersOk && board.act == Act::Board && board.slot == 1 && board.via == 0 &&
                       Posts(post, Post(Gate::Green), 0);
            Destroy(s, {Gate::Green});
            Order const gun = Def(s, crew);
            Order const held = Def(s, hunter);
            ordersOk = ordersOk && gun.act == Act::Board && gun.slot == 9 && gun.via == -1 &&
                       Posts(held, Post(Gate::Purple), -1);
        }
        Check(ordersOk, "region: in the courtyard strip inside Purple a crew boards gun 1 by the West drop, then "
                        "gun 9; a hunter holds Green, then Purple's post");
    }
    // Review r2 R-A: the courtyard plateau at spawn height on the way to the West drop.
    {
        Snapshot s = Match(15);
        Vec3 const plateau{1209.5f, -25.0f, 68.0f};
        std::uint64_t const crew = Defender(s, 0);
        std::uint64_t const hunter = Defender(s, 4);
        Stand(s, crew, plateau, Region::Courtyard);
        Stand(s, hunter, plateau, Region::Courtyard);
        Order o = Def(s, crew);
        Check(o.act == Act::Board && o.slot == 1 && o.via == 0,
              "region: on the plateau a crew boards gun 1 by the drop");
        Check(Posts(Def(s, hunter), Post(Gate::Green), 0), "region: and a hunter holds Green by the drop");
        Destroy(s, {Gate::Green});
        o = Def(s, crew);
        Check(o.act == Act::Board && o.slot == 9 && o.via == -1, "region: with Green down the crew boards gun 9");
        Check(Posts(Def(s, hunter), Post(Gate::Purple), -1), "region: and the hunter holds Purple's post");
    }
    // Review r2 R-B: East outer ground past the East drop, outside Red.
    {
        Snapshot s = Match(15);
        Vec3 const ground{1270.0f, -265.0f, 48.0f};
        std::uint64_t const crew = Defender(s, 0);
        std::uint64_t const hunter = Defender(s, 4);
        Stand(s, crew, ground, Region::EastOuter);
        Stand(s, hunter, ground, Region::EastOuter);
        Order o = Def(s, crew);
        Check(o.act == Act::Board && o.role == Role::Crew && o.slot == 4 && o.via == -1,
              "region: on the East outer ground a crew boards Blue's gun 4 directly");
        o = Def(s, hunter);
        Check(Posts(o, Post(Gate::Blue), -1) && o.lane == Lane::East,
              "region: and a hunter there holds Blue, East lane");
        Destroy(s, {Gate::Blue});
        o = Def(s, crew);
        Check(o.role == Role::Hunter && Posts(o, Approach(Gate::Red), -1),
              "region: with Blue down it reaches no Red gun and holds Red from outside");
        Check(Posts(Def(s, hunter), Approach(Gate::Red), -1), "region: so does the hunter");
        Check(Exact(HoldPoint(Gate::Red, ground), Approach(Gate::Red)),
              "region: HoldPoint (by Red's plane) keeps it outside Red");
        Check(Exact(HoldPoint(Gate::Purple, LateJoinBeach), Approach(Gate::Purple)),
              "region: HoldPoint by the plane sends a bot on the beach to Purple's approach, never behind it (r2 M-2)");
    }
    // Review r2 M-1: the Yellow front, courtyard ground below Yellow's guns.
    {
        Snapshot s = Match(15);
        Destroy(s, {Gate::Green, Gate::Purple});
        Vec3 const front{1090.0f, -55.0f, 75.5f};
        std::uint64_t const crew = Defender(s, 0);
        Stand(s, crew, front, Region::Courtyard);
        Order const o = Def(s, crew);
        Check(o.role == Role::Hunter && Posts(o, Approach(Gate::Yellow), -1),
              "region: at the Yellow front a courtyard bot crews no Yellow gun and holds Yellow from outside");
    }
    // The region wins over the position; Unknown falls back.
    {
        Snapshot s = Match(15);
        std::uint64_t const bot = Defender(s, 5);
        Stand(s, bot, EastGraveyard, Region::Unknown);
        Check(Posts(Def(s, bot), Post(Gate::Blue), -1),
              "region: untracked at the East graveyard, RegionOf places it East");
        Stand(s, bot, EastGraveyard, Region::Courtyard);
        Check(Posts(Def(s, bot), Post(Gate::Blue), 1),
              "region: tracked in the courtyard, the same position plans as the courtyard: Blue by the East drop");
        std::uint64_t const west = Defender(s, 4);
        Stand(s, west, DefenderSpawn, Region::EastOuter);
        Order const o = Def(s, west);
        Check(Posts(o, Post(Gate::Blue), -1) && o.lane == Lane::East,
              "region: tracked East at the spawn, a West-ranked hunter plans as the East outer ground");
        // A seated bot with no tracked region is guessed from where it sits: its gun, a named point of its side.
        Snapshot t = Match(15);
        std::uint64_t const gunner = Defender(t, 1);
        SeatGun(t, gunner, 4);
        Find(t, gunner).region = Region::Unknown;
        Destroy(t, {Gate::Green});
        Order const kept = Def(t, gunner);
        Check(kept.act == Act::Crew && kept.slot == 4,
              "region: untracked in Blue's gun 4 when Green falls, it is sealed by its gun's side and keeps the gun");
    }
}

void TestMinute()
{
    std::uint32_t const health[GateCount] = {11000, 14000, 11000, 13000, 13000, 10000};
    Snapshot s;
    s.phase = Phase::Live;
    s.attackers = Side::Alliance;
    s.round = 1;
    s.liveMs = 75000;
    for (std::size_t i = 0; i < GateCount; ++i)
    {
        s.gates[i].health = health[i];
        s.gates[i].maxHealth = health[i];
    }
    s.gates[std::size_t(Gate::Green)].destroyed = true;
    s.gates[std::size_t(Gate::Green)].health = 2000;  // a destroyed gate reads 0 whatever its health
    s.gates[std::size_t(Gate::Blue)].health = 7099;   // 64.5%, rounded down
    s.banners = {{Side::Horde, Side::Alliance, Side::Horde}};
    for (std::size_t i = 0; i < 3; ++i)
        s.demolishers[i] = Vehicle(DemolisherSpawn(i));
    s.demolishers[0].occupant = 7;
    s.demolishers[2].occupant = 8;
    s.demolishers[2].alive = false;
    for (std::size_t i = 0; i < 3; ++i)
        s.cannons[i] = Vehicle(CannonPos(i));
    s.cannons[0].occupant = 107;
    s.cannons[2].occupant = 108;
    Counters c;
    c.values[std::size_t(Counter::LandedJump)] = 3;
    c.values[std::size_t(Counter::LandedTeleport)] = 1;
    c.values[std::size_t(Counter::BoardedDemolisher)] = 4;
    c.values[std::size_t(Counter::BoardedCannon)] = 2;
    c.values[std::size_t(Counter::OpeningCasts)] = 1;
    c.values[std::size_t(Counter::HuntTargets)] = 2;
    std::string const want =
        "sota_minute instance=12 round=1 phase=live attackers=alliance live_s=75 landed_jump=3 landed_teleport=1 "
        "boarded_demolisher=4 boarded_cannon=2 left_vehicle=0 opening_casts=1 relic_uses=0 hunt_targets=2 "
        "gates=green:0,yellow:100,blue:64,red:100,purple:100,chamber:100 destroyed=green "
        "banners=east:horde,west:alliance,central:horde driven=1 crewed=2";
    std::string const line = FormatMinute(12, s, c);
    Check(line == want, "minute: the brief's line, exactly");
    if (line != want)
        std::fprintf(stderr, "  got:  %s\n  want: %s\n", line.c_str(), want.c_str());

    Snapshot t;
    std::string const fresh =
        "sota_minute instance=0 round=1 phase=warmup attackers=none live_s=0 landed_jump=0 landed_teleport=0 "
        "boarded_demolisher=0 boarded_cannon=0 left_vehicle=0 opening_casts=0 relic_uses=0 hunt_targets=0 "
        "gates=green:0,yellow:0,blue:0,red:0,purple:0,chamber:0 destroyed=none "
        "banners=east:none,west:none,central:none driven=0 crewed=0";
    Check(FormatMinute(0, t, Counters()) == fresh,
          "minute: an empty snapshot: max health 0 reads 0, nothing destroyed");
    t.phase = Phase::Ended;
    t.attackers = Side::Horde;
    t.round = 2;
    t.liveMs = 1999;
    t.gates[std::size_t(Gate::Purple)].destroyed = true;
    t.gates[std::size_t(Gate::Green)].destroyed = true;
    t.gates[std::size_t(Gate::Red)].health = 1;
    t.gates[std::size_t(Gate::Red)].maxHealth = 13000;
    Counters d;
    d.values[std::size_t(Counter::LeftVehicle)] = 4294967295u;
    d.values[std::size_t(Counter::RelicUses)] = 1;
    std::string const late =
        "sota_minute instance=4294967295 round=2 phase=ended attackers=horde live_s=1 landed_jump=0 landed_teleport=0 "
        "boarded_demolisher=0 boarded_cannon=0 left_vehicle=4294967295 opening_casts=0 relic_uses=1 hunt_targets=0 "
        "gates=green:0,yellow:0,blue:0,red:0,purple:0,chamber:0 destroyed=green+purple "
        "banners=east:none,west:none,central:none driven=0 crewed=0";
    Check(FormatMinute(4294967295u, t, d) == late,
          "minute: ended, Horde attacking, two gates destroyed in gate order, counters at their maximum");
}

namespace
{
constexpr Vec3 Yard{1150.0f, -60.0f, 70.0f};  // courtyard ground, away from the spawn points, drops and gates
constexpr Vec3 Strip{1203.0f, 50.0f, 57.0f};  // inside Purple, where RegionOf reads the West outer ground
constexpr Vec3 EastBoatDrop{2682.936f, -830.368f, 15.0f};  // where the core drops attackers before the ships start
constexpr Vec3 WestBoatDrop{2577.003f, 980.261f, 15.0f};
Vec3 Off(Vec3 p, float dx, float dy, float dz) { return Vec3{p.x + dx, p.y + dy, p.z + dz}; }
// One instance as SotaWorld feeds it, a snapshot a second: Horde defender 101 and Alliance attacker 1, first seen at
// the late joiners' spot.
struct Feed
{
    Tracker tracker;
    Snapshot s;
    std::uint32_t now = 5000;

    Feed(Phase phase, Vec3 defender, Side attackers = Side::Alliance)
    {
        s.phase = phase;
        s.attackers = attackers;
        s.members.push_back(Bot(101, Side::Horde, Kind::Ranged, defender));
        s.members.push_back(Bot(1, Side::Alliance, Kind::Melee, LateJoinBeach));
        tracker.Observe(s, now);
    }
    Member& Defending() { return s.members[0]; }
    Member& Attacking() { return s.members[1]; }
    void Step(std::uint32_t ms = 1000)
    {
        now += ms;
        tracker.Observe(s, now);
    }
    // The defender is next seen at pos, ms later: its region then.
    Region To(Vec3 pos, std::uint32_t ms = 1000)
    {
        Defending().pos = pos;
        Step(ms);
        return Defending().region;
    }
    // The defender walks to pos in straight steps of at most 6 yd, one a second: its region on arrival.
    Region Walk(Vec3 pos)
    {
        Vec3 const from = Defending().pos;
        int const steps = int(Dist2d(from, pos) / 6.0f) + 1;
        for (int i = 1; i <= steps; ++i)
        {
            float const k = float(i) / float(steps);
            To(Vec3{from.x + k * (pos.x - from.x), from.y + k * (pos.y - from.y), from.z + k * (pos.z - from.z)});
        }
        return Defending().region;
    }
    // The defender dies where it stands, its ghost is seen at `ghost`, and it is resurrected at `at`.
    Region Rez(Vec3 ghost, Vec3 at)
    {
        Defending().alive = false;
        Step();
        Defending().pos = ghost;
        Step();
        Defending().pos = at;
        Defending().alive = true;
        Step();
        return Defending().region;
    }
};
// A defender seen at its spawn in a warmup, then walked to pos: tracked in the courtyard there, wherever pos is.
Feed Courtyard(Vec3 pos)
{
    Feed f(Phase::Warmup, DefenderSpawn);
    f.Walk(pos);
    return f;
}
}  // namespace

void TestTracker()
{
    // Rule 1: a new round or a first sight places a bot by the entrance it stands at (M8), else it is Unknown.
    {
        Feed f(Phase::Warmup, Off(DefenderSpawn, 6.0f, 6.0f, 0.0f));
        Check(f.Defending().region == Region::Courtyard && f.Attacking().region == Region::Beach,
              "tracker: first seen at their entrances, a defender is in the courtyard and an attacker on the beach");
        Check(f.s.round == 1 && f.s.liveMs == 0, "tracker: the first warmup is round 1, not live yet");
        f.s.phase = Phase::Live;
        f.Step();
        Check(f.s.liveMs == 0, "tracker: live time starts at the round's first live snapshot");
        f.Step(5000);
        Check(f.s.liveMs == 5000 && f.s.round == 1, "tracker: and counts from there");
        f.s.phase = Phase::Warmup;
        f.s.attackers = Side::Horde;
        f.Defending().pos = EastBoatDrop;
        f.Attacking().pos = DefenderSpawn;
        f.Step();
        Check(f.s.round == 2 && f.s.liveMs == 0, "tracker: the swap starts round 2 in its warmup (M5)");
        Check(f.Defending().region == Region::Beach && f.Attacking().region == Region::Courtyard,
              "tracker: at the swap the Horde is at sea and the Alliance at the defenders' spawn");
        f.s.phase = Phase::Live;
        f.Step();
        Check(f.s.liveMs == 0, "tracker: round 2's live time starts again at its first live snapshot (M5)");
        f.Step(3000);
        Check(f.s.liveMs == 3000 && f.s.round == 2, "tracker: and counts from there");
        f.s.phase = Phase::Ended;
        f.Step(2000);
        Check(f.s.liveMs == 3000 && f.s.round == 2, "tracker: the end keeps round 2 and its live time");
    }
    {
        Feed f(Phase::Warmup, Yard);
        Check(f.Defending().region == Region::Unknown,
              "tracker: first seen in a warmup away from every entrance, a bot is Unknown (M8)");
        Feed g(Phase::Warmup, MiddleDrop(Lane::West).bottom);
        Check(g.Defending().region == Region::WestOuter,
              "tracker: first seen in a warmup below the West drop, a defender is on the West outer ground (M8)");
        g.s.members.push_back(Bot(102, Side::Horde, Kind::Melee, DefenderSpawn));
        g.s.members.push_back(Bot(2, Side::Alliance, Kind::Melee, WestBoatDrop));
        g.s.members.push_back(Bot(103, Side::Horde, Kind::Melee, Yard));
        g.Step();
        Check(g.s.members[2].region == Region::Courtyard && g.s.members[3].region == Region::Beach &&
                  g.s.members[4].region == Region::Unknown,
              "tracker: joining in the warmup, a bot at its entrance is placed there, one elsewhere is Unknown");
    }
    {
        // No snapshot in the second warmup: the swap is first seen live (M3).
        Feed f(Phase::Warmup, DefenderSpawn);
        f.s.phase = Phase::Live;
        f.Step();
        f.Step(300000);
        Check(f.s.liveMs == 300000, "tracker: fixture: five minutes into round 1");
        f.s.attackers = Side::Horde;
        f.Defending().pos = Vec3{2600.0f, -800.0f, 2.0f};
        f.Attacking().pos = Yard;
        f.Step(70000);
        Check(f.s.round == 2 && f.s.liveMs == 0, "tracker: a swap first seen live restarts the live time (M3)");
        Check(f.Defending().region == Region::Beach && f.Attacking().region == Region::Unknown,
              "tracker: at that swap the Horde at sea is on the beach, an Alliance bot off every entrance Unknown");
        Check(Plan(f.s, 101, Side::Horde).act == Act::None,
              "tracker: so a Horde attacker still at sea is not teleported on round 2's first plan (R9)");
        f.Step(5000);
        Check(f.s.liveMs == 5000 && Plan(f.s, 101, Side::Horde).act == Act::TeleportAshore,
              "tracker: round 2's live time counts from there, and R9 fires 5 s on");
    }
    {
        Feed f(Phase::Live, Yard);
        Check(f.Defending().region == Region::Unknown,
              "tracker: first seen in a live round away from every entrance, a bot is Unknown (rule 8)");
        Check(f.Attacking().region == Region::Beach,
              "tracker: first seen live at the late joiners' spot, it is ashore");
        f.s.phase = Phase::Warmup;
        f.s.attackers = Side::None;
        f.Defending().pos = EastBoatDrop;
        f.Attacking().pos = DefenderSpawn;
        f.Step();
        Check(f.s.round == 1 && f.Defending().region == Region::Beach && f.Attacking().region == Region::Courtyard,
              "tracker: back in a warmup while the relic names nobody, still round 1, everyone placed at once");
        f.s.attackers = Side::Horde;
        f.Step();
        Check(f.s.round == 2 && f.Defending().region == Region::Beach && f.Attacking().region == Region::Courtyard,
              "tracker: the relic naming the Horde makes it round 2; the entrances still place them");
    }
    {
        Feed f(Phase::Live, Yard);
        f.To(RelicFloor);
        f.s.phase = Phase::Warmup;
        f.s.attackers = Side::Horde;
        f.Defending().pos = Off(DefenderSpawn, 8.0f, 0.0f, 0.0f);
        f.Defending().falling = true;
        f.Step();
        f.Defending().falling = false;
        Check(f.To(Off(DefenderSpawn, 12.0f, 0.0f, 0.0f)) == Region::Courtyard,
              "tracker: seen falling as the swap moves it, a bot measures that fall from where it was put");
    }
    {
        Feed f(Phase::Live, Yard);
        Check(f.Rez(WestGraveyard, WestGraveyard) == Region::WestOuter,
              "tracker: fixture: respawned at the West graveyard");
        f.s.phase = Phase::Warmup;
        f.Step();
        Check(f.s.round == 1 && f.Defending().region == Region::Unknown,
              "tracker: back in a warmup with the same attackers, regions reset: off every entrance, Unknown");
    }
    {
        Feed f(Phase::Warmup, DefenderSpawn, Side::None);
        Check(f.Defending().region == Region::Courtyard,
              "tracker: with the relic naming nobody, the defenders' spawn still places a bot");
        Check(f.Walk(Yard) == Region::Courtyard, "tracker: fixture: walked off the spawn, still in the courtyard");
        f.s.attackers = Side::Alliance;
        f.Step();
        Check(f.s.round == 1 && f.Defending().region == Region::Courtyard,
              "tracker: the relic first naming the attackers is no new round");
    }
    {
        Feed f(Phase::Live, Off(DefenderSpawn, 6.0f, 6.0f, 0.0f));
        Check(f.Defending().region == Region::Courtyard,
              "tracker: first seen live within 10 yd of the defenders' spawn, a late joiner is in the courtyard");
        f.s.members.push_back(Bot(102, Side::Horde, Kind::Melee, Off(DefenderSpawn, 3.0f, 0.0f, 6.0f)));
        Member ghost = Bot(103, Side::Horde, Kind::Melee, DefenderSpawn);
        ghost.alive = false;
        f.s.members.push_back(ghost);
        f.Step();
        Check(f.s.members[2].region == Region::Unknown, "tracker: 6 yd above the spawn point is not at it");
        Check(f.s.members[3].region == Region::Unknown,
              "tracker: a ghost first seen at the spawn point may be walking to a body anywhere: Unknown");
    }
    {
        Feed f(Phase::Live, Yard);
        f.To(Off(DefenderSpawn, -12.0f, 0.0f, 0.0f));
        Check(f.To(Off(DefenderSpawn, -6.0f, 0.0f, 0.0f)) == Region::Courtyard,
              "tracker: an Unknown bot walking onto the defenders' spawn is in the courtyard (M10)");
    }
    {
        Feed f = Courtyard(Yard);
        Check(f.Defending().region == Region::Courtyard, "tracker: fixture: walked from the spawn to the yard");
        f.s.phase = Phase::Live;
        Member const gone = f.Defending();
        f.s.members.erase(f.s.members.begin());
        f.Step();
        f.s.members.insert(f.s.members.begin(), gone);
        f.Step();
        Check(f.Defending().region == Region::Unknown, "tracker: a bot that left and came back mid-round is Unknown");
    }

    // Rule 2: resurrected within 30 yd of a graveyard, at that graveyard; at a known spot, there; else Unknown (M4).
    struct Grave
    {
        Vec3 pos;
        Region region;
        char const* what;
    };
    Grave const graves[] = {
        {BeachGraveyard, Region::Beach, "tracker: resurrected 28.6 yd from the beach graveyard, on the beach"},
        {EastGraveyard, Region::EastOuter, "tracker: resurrected at the East graveyard, on the East outer ground"},
        {WestGraveyard, Region::WestOuter, "tracker: resurrected at the West graveyard, on the West outer ground"},
        {CentralGraveyard, Region::Courtyard, "tracker: resurrected at the central graveyard, in the courtyard"},
        {LastGraveyard, Region::Inner, "tracker: resurrected at the defenders' last graveyard, on the inner ground"},
    };
    for (Grave const& grave : graves)
    {
        Feed f(Phase::Live, Yard);
        Check(f.Rez(grave.pos, Off(grave.pos, 20.0f, 20.5f, 0.0f)) == grave.region, grave.what);
    }
    {
        Feed f = Courtyard(Yard);
        f.s.phase = Phase::Live;
        Check(f.Rez(Yard, Yard) == Region::Unknown,
              "tracker: resurrected where it died, away from every graveyard and known spot, a bot is Unknown (M4)");
    }
    {
        Feed f = Courtyard(Yard);
        Check(f.Rez(WestGraveyard, Off(WestGraveyard, 22.0f, 22.0f, 0.0f)) == Region::Unknown,
              "tracker: resurrected 31 yd from any graveyard, a bot is Unknown (M4)");
    }
    {
        Feed f(Phase::Live, Along(Gate::Purple, -5.0f, Inside(Gate::Purple).z));
        Check(f.To(Along(Gate::Purple, 5.0f, Approach(Gate::Purple).z)) == Region::WestOuter,
              "tracker: fixture: out through Purple, on the West outer ground");
        f.Defending().alive = false;
        f.To(Approach(Gate::Purple));
        Check(f.To(CentralGraveyard) == Region::WestOuter,
              "tracker: a ghost's moves change nothing: its body lies outside Purple");
        f.Defending().alive = true;
        Check(f.To(Off(CentralGraveyard, 25.0f, 25.0f, 0.0f)) == Region::Unknown,
              "tracker: died outside Purple, its ghost wandered 35 yd off the central graveyard: Unknown (M4)");
    }
    {
        Feed f = Courtyard(Yard);
        f.Defending().alive = false;
        Check(f.To(WestGraveyard) == Region::Unknown,
              "tracker: a body first seen as a ghost at a graveyard moved too far: Unknown");
        f.Defending().alive = true;
        f.Step();
        Check(f.Defending().region == Region::WestOuter, "tracker: until it is resurrected there");
    }

    // Rule 3: a middle-wall drop, planned or not: within 5 yd of its landing and over 5 yd below its top.
    for (Lane lane : {Lane::West, Lane::East})
    {
        Drop const d = MiddleDrop(lane);
        Region const outer = lane == Lane::West ? Region::WestOuter : Region::EastOuter;
        {
            Feed f = Courtyard(d.top);
            Check(f.Defending().region == Region::Courtyard, "tracker: fixture: a defender on a drop's top");
            Check(f.To(d.bottom) == outer, "tracker: a drop taken lands in its outer region");
        }
        {
            Feed f = Courtyard(d.top);
            f.Defending().falling = true;
            Vec3 const air{(d.top.x + d.bottom.x) / 2.0f, (d.top.y + d.bottom.y) / 2.0f, d.top.z - 3.7f};
            Check(f.To(air) == Region::Courtyard, "tracker: in the air off the top it is still in the courtyard");
            f.Defending().falling = false;
            Check(f.To(d.bottom) == outer, "tracker: and landed below, in the outer region");
        }
        {
            Feed f(Phase::Live, d.bottom);
            Check(f.Defending().region == outer, "tracker: first seen at a drop's landing, it is in the outer region");
        }
        {
            Feed f = Courtyard(d.top);
            Check(f.To(Vec3{d.bottom.x, d.bottom.y, d.top.z - 4.9f}) == Region::Courtyard,
                  "tracker: 4.9 yd below a drop's top, it has not dropped");
            Check(f.To(Vec3{d.bottom.x, d.bottom.y, d.top.z - 5.1f}) == outer, "tracker: 5.1 yd below it has");
        }
        {
            Feed f = Courtyard(d.top);
            Check(f.To(Off(d.bottom, 4.9f, 0.0f, 0.0f)) == outer, "tracker: landed 4.9 yd off the landing, it dropped");
        }
        {
            Feed f = Courtyard(d.top);
            Check(f.To(Off(d.bottom, 5.1f, 0.0f, 0.0f)) == Region::Unknown,
                  "tracker: landed 5.1 yd off the landing, the fall is unexplained");
        }
    }
    {
        Feed f = Courtyard(MiddleDrop(Lane::West).top);
        f.Defending().alive = false;
        Check(f.To(MiddleDrop(Lane::West).bottom) == Region::WestOuter,
              "tracker: killed falling onto a drop's landing, its body lies in the outer region");
        f.Defending().alive = true;
        f.Step();
        Check(f.Defending().region == Region::WestOuter, "tracker: and resurrected there, it is there");
    }
    {
        Feed f(Phase::Live, Yard);
        Check(f.Rez(EastGraveyard, EastGraveyard) == Region::EastOuter, "tracker: fixture: tracked East");
        Check(f.To(MiddleDrop(Lane::West).bottom) == Region::WestOuter,
              "tracker: at the West landing it is on the West outer ground, whatever it was tracked as");
    }

    // N1: an unplanned fall of 5 yd or more is Unknown.
    {
        Feed f = Courtyard(Strip);
        Check(f.Defending().region == Region::Courtyard, "tracker: fixture: walked to the strip inside Purple");
        Check(f.To(Off(Strip, 0.5f, 0.5f, -6.0f)) == Region::Unknown,
              "tracker: a 6 yd drop away from the drops (a knockback off a wall) is Unknown (N1)");
    }
    {
        Feed f = Courtyard(Strip);
        Check(f.To(Off(Strip, 0.5f, 0.5f, -4.9f)) == Region::Courtyard, "tracker: a 4.9 yd step down keeps the region");
    }
    {
        Feed f = Courtyard(Strip);
        f.Defending().falling = true;
        Check(f.To(Off(Strip, 0.5f, 0.0f, -3.0f)) == Region::Courtyard, "tracker: while it falls it keeps its region");
        Check(f.To(Off(Strip, 1.0f, 0.0f, -5.5f)) == Region::Courtyard, "tracker: still falling, still no verdict");
        f.Defending().falling = false;
        Check(f.To(Off(Strip, 1.5f, 0.0f, -6.0f)) == Region::Unknown,
              "tracker: a fall seen over three samples that ends 6 yd lower is Unknown (N1)");
    }
    {
        Feed f = Courtyard(Strip);
        f.Defending().falling = true;
        f.To(Off(Strip, 0.5f, 0.0f, 1.0f));
        f.Defending().falling = false;
        Check(f.To(Off(Strip, 1.0f, 0.0f, 0.0f)) == Region::Courtyard,
              "tracker: a jump that lands level keeps the region");
    }

    // Rule 4 with N2 and N3: a move through a gate's opening, intact or not, whatever the bot was tracked as.
    for (Gate g : AllGates)
    {
        Feed f(Phase::Live, Along(g, 5.0f, Approach(g).z));
        Check(f.To(Along(g, -5.0f, Inside(g).z)) == InsideRegion(g),
              "tracker: walking in through an intact gate's opening reaches its inside (N2)");
        Check(f.To(Along(g, 5.0f, Approach(g).z)) == OutsideRegion(g), "tracker: and walking out, its outside");
    }
    {
        Feed f = Courtyard(Along(Gate::Green, -5.0f, Inside(Gate::Green).z));
        Check(f.Defending().region == Region::Courtyard, "tracker: fixture: tracked in the courtyard by mistake");
        Check(f.To(Along(Gate::Green, 5.0f, Approach(Gate::Green).z)) == Region::Beach,
              "tracker: walking out through Green it is on the beach, whatever it was tracked as (N3)");
    }
    // These moves pass no gate: an untracked bot stays Unknown.
    {
        float const z = GatePos(Gate::Purple).z;
        Feed f(Phase::Live, Along(Gate::Purple, 5.0f, Approach(Gate::Purple).z));
        Check(f.To(Along(Gate::Purple, 1.0f, Approach(Gate::Purple).z)) == Region::Unknown,
              "tracker: walking up to a gate without passing its plane, no gate is passed");
        Feed w(Phase::Live, Along(Gate::Purple, -3.0f, z + 12.0f));
        Check(w.To(Along(Gate::Purple, 3.0f, z + 12.0f)) == Region::Unknown,
              "tracker: across the gate's plane 12 yd up, on the wall walk, no gate is passed");
        Feed u(Phase::Live, Along(Gate::Purple, -3.0f, z - 5.0f));
        Check(u.To(Along(Gate::Purple, 3.0f, z - 5.0f)) == Region::Unknown,
              "tracker: across the gate's plane 5 yd below it, under its box, no gate is passed (M10)");
        Feed g(Phase::Live, Across(Gate::Purple, -3.0f, 20.0f, z));
        Check(g.To(Across(Gate::Purple, 3.0f, 20.0f, z)) == Region::Unknown,
              "tracker: across the plane 20 yd from the gate's centre, past its width, no gate is passed");
        Feed h(Phase::Live, Across(Gate::Purple, 3.0f, -10.0f, z));
        Check(h.To(Across(Gate::Purple, 3.0f, 10.0f, z), 3000) == Region::Unknown,
              "tracker: along the gate's face, never crossing its plane, no gate is passed");
        float const door = GatePos(Gate::Chamber).z;
        Feed d(Phase::Live, Along(Gate::Chamber, -3.0f, door + 10.0f));
        Check(d.To(Along(Gate::Chamber, 3.0f, door + 10.0f)) == Region::Unknown,
              "tracker: across the chamber's plane 10 yd above its door's centre, no gate is passed");
        Feed c(Phase::Live, Across(Gate::Chamber, -3.0f, 25.0f, Approach(Gate::Chamber).z));
        Check(c.To(Across(Gate::Chamber, 3.0f, 25.0f, Approach(Gate::Chamber).z)) == Region::Unknown,
              "tracker: across the chamber's plane 25 yd from its door, no gate is passed");
        Feed t(Phase::Live, Along(Gate::Purple, -15.0f, Inside(Gate::Purple).z));
        Check(t.To(Along(Gate::Purple, 15.0f, StandOff(Gate::Purple).z)) == Region::Unknown,
              "tracker: 30 yd through a gate in one second is a teleport, not a passage");
    }

    // N4: a move longer than speed x time + 5 yd is Unknown; so is a height change steeper than a ramp (M5).
    {
        Feed f = Courtyard(Yard);
        Check(f.To(Off(Yard, -13.0f, 0.0f, 0.0f)) == Region::Unknown,
              "tracker: 13 yd in a second at run speed 7 is a teleport (N4)");
    }
    {
        Feed f = Courtyard(Yard);
        Check(f.To(Off(Yard, -11.9f, 0.0f, 0.0f)) == Region::Courtyard, "tracker: 11.9 yd in a second is a run");
        Check(f.To(Off(Yard, -29.9f, 0.0f, 0.0f), 2000) == Region::Courtyard, "tracker: 18 yd in two seconds is a run");
        Check(f.To(Off(Yard, -54.9f, 0.0f, 0.0f), 3000) == Region::Courtyard,
              "tracker: 25 yd in three seconds is a run, not yet a gap");
        f.Defending().speed = 14.0f;
        Check(f.To(Off(Yard, -72.9f, 0.0f, 0.0f)) == Region::Courtyard,
              "tracker: 18 yd in a second, arriving mounted at speed 14, is a ride");
        Check(f.To(Off(Yard, -92.4f, 0.0f, 0.0f)) == Region::Unknown,
              "tracker: 19.5 yd in a second mounted is a teleport");
    }
    {
        Feed f = Courtyard(Yard);
        Check(f.To(Off(Yard, 1.0f, 0.0f, 5.0f)) == Region::Unknown,
              "tracker: 5 yd up in a second on foot (Demonic Circle onto a wall) is unexplained (N4)");
    }
    {
        Feed f = Courtyard(Yard);
        Check(f.To(Off(Yard, 1.0f, 0.0f, 4.9f)) == Region::Courtyard, "tracker: 4.9 yd up keeps the region");
    }
    {
        Feed f = Courtyard(Yard);
        f.Defending().speed = 14.0f;
        Check(f.To(Off(Yard, -18.93f, 0.0f, 5.08f), 1400) == Region::Courtyard,
              "tracker: mounted, 1.4 s up a 15 degree slope (5.1 yd) keeps the region (M5)");
        Check(f.To(Off(Yard, -18.93f - 17.0f, 0.0f, 5.08f + 6.8f), 1400) == Region::Unknown,
              "tracker: mounted, 6.8 yd up over 17 yd of ground is steeper than a 20 degree ramp: Unknown (M5)");
    }
    {
        Feed f = Courtyard(Yard);
        f.Defending().speed = 14.0f;
        Check(f.To(Off(Yard, -30.0f, 0.0f, 9.9f), 3000) == Region::Courtyard,
              "tracker: mounted, 9.9 yd up over 30 yd of ground in three seconds is a ride");
        Check(f.To(Off(Yard, -60.0f, 0.0f, -0.1f), 3000) == Region::Unknown,
              "tracker: a 10 yd drop is a fall even over 30 yd of ground (the lowest wall drop is 10.4 yd)");
    }
    {
        Feed f = Courtyard(Yard);
        f.Defending().speed = 14.0f;
        Check(f.To(Off(Yard, -15.0f, 0.0f, 5.4f)) == Region::Courtyard,
              "tracker: 5.4 yd up over 15 yd of ground is within a 20 degree ramp");
        Feed g = Courtyard(Yard);
        g.Defending().speed = 14.0f;
        Check(g.To(Off(Yard, -15.0f, 0.0f, 5.6f)) == Region::Unknown,
              "tracker: 5.6 yd up over 15 yd of ground is steeper: the ramp is measured on the ground covered");
    }
    {
        Feed f = Courtyard(Yard);
        f.Defending().speed = 14.0f;
        Check(f.To(Off(Yard, 0.0f, 0.0f, -4.9f), 3000) == Region::Courtyard,
              "tracker: mounted and still for three seconds, a 4.9 yd change keeps the region");
        Check(f.To(Off(Yard, 0.0f, 0.0f, -9.9f), 3000) == Region::Unknown,
              "tracker: mounted and still for three seconds, a bot keeps only the 5 yd allowance (N1)");
    }
    // iCore's Green outer-wall drop, from the bastion by gun 1 to the beach: 10.4 yd, the lowest wall here. Caught in
    // two halves of a sample's length too, however long the sample or fast the bot (N1).
    struct Split
    {
        float speed;
        std::uint32_t ms;
        char const* what;
    };
    Split const splits[] = {
        {14.0f, 1500, "tracker: mounted, a 10.4 yd bastion fall split over two 1.5 s samples is Unknown (N1)"},
        {7.0f, 2500, "tracker: on foot, a 10.4 yd bastion fall split over two 2.5 s samples is Unknown (N1)"},
    };
    for (Split const& split : splits)
    {
        Drop const bastion{{1397.498f, 84.883f, 41.183f}, {1401.493f, 80.406f, 30.779f}};
        Feed f(Phase::Live, Yard);
        f.Rez(WestGraveyard, WestGraveyard);
        Check(f.Walk(bastion.top) == Region::WestOuter,
              "tracker: fixture: walked from the West graveyard to the bastion");
        f.Defending().speed = split.speed;
        Vec3 const half{(bastion.top.x + bastion.bottom.x) / 2.0f, (bastion.top.y + bastion.bottom.y) / 2.0f,
                        (bastion.top.z + bastion.bottom.z) / 2.0f};
        f.To(half, split.ms);
        Check(f.To(bastion.bottom, split.ms) == Region::Unknown, split.what);
    }
    {
        Feed f = Courtyard(Yard);
        Check(f.To(Off(Yard, -5.0f, 0.0f, 0.0f), 4000) == Region::Courtyard,
              "tracker: across a 4 s gap between samples, a bot that moved 5 yd keeps its region");
        Check(f.To(Off(Yard, -11.0f, 0.0f, 0.0f), 4000) == Region::Unknown,
              "tracker: one that moved 6 yd across such a gap is lost");
    }

    // Rule 5: the boats, the sea and the late joiners' spot are the beach.
    {
        Feed f(Phase::Live, Yard);
        Member& a = f.Attacking();
        a.pos = Vec3{2200.0f, -600.0f, 12.0f};
        a.boat = 0;
        f.Step();
        Check(a.region == Region::Beach, "tracker: a boat passenger is on the beach side");
        a.pos = EastShore;
        a.boat = -1;
        f.Step();
        Check(a.region == Region::Beach, "tracker: just off a boat it is ashore");
        a.pos = Yard;
        f.Step();
        Check(a.region == Region::Unknown, "tracker: fixture: lost in the courtyard");
        a.pos = Vec3{1750.0f, 0.0f, 0.0f};
        f.Step();
        Check(a.region == Region::Beach, "tracker: east of x 1700 is the sea, the beach side");
        a.pos = Yard;
        f.Step();
        a.pos = Off(LateJoinBeach, 2.12f, 2.12f, 0.0f);
        f.Step();
        Check(a.region == Region::Beach, "tracker: teleported ashore, 3 yd from the late joiners' spot, it is ashore");
        a.pos = Yard;
        f.Step();
        a.pos = Vec3{1602.9f, -82.1f, 14.0f};
        a.boat = 0;
        f.Step();
        Check(a.region == Region::Beach, "tracker: aboard a docked boat, west of x 1700, it is on the beach side");
        a.pos = Vec3{1595.0f, -85.0f, 8.0f};
        a.boat = -1;
        a.alive = false;
        f.Step();
        Check(a.region == Region::Beach, "tracker: killed dropping off a docked boat, its body lies on the beach");
    }

    // M7: the RegionOf guess for an Unknown member is made once per snapshot, by the tracker.
    {
        Feed f(Phase::Live, Strip);
        Check(f.Defending().region == Region::Unknown && f.Defending().guess == RegionOf(Strip) &&
                  f.Attacking().guess == Region::Unknown,
              "tracker: an Unknown member carries RegionOf's guess, a tracked one none");
    }

    // Regions feed the defender plan: a crew walking to the strip inside Purple boards gun 1 by the West drop.
    {
        Snapshot s = Match(15);
        s.phase = Phase::Warmup;
        Tracker t;
        std::uint32_t now = 1000;
        t.Observe(s, now);
        std::uint64_t const crew = Defender(s, 0);
        Check(Find(s, crew).region == Region::Courtyard, "tracker: the fixture's defenders start in the courtyard");
        s.phase = Phase::Live;
        for (int i = 1; i <= 25; ++i)
        {
            float const k = float(i) / 25.0f;
            Find(s, crew).pos = Vec3{DefenderSpawn.x + k * (Strip.x - DefenderSpawn.x),
                                     DefenderSpawn.y + k * (Strip.y - DefenderSpawn.y),
                                     DefenderSpawn.z + k * (Strip.z - DefenderSpawn.z)};
            now += 1000;
            t.Observe(s, now);
        }
        Check(Find(s, crew).region == Region::Courtyard && RegionOf(Strip) == Region::WestOuter,
              "tracker: walked to the strip, a crew is still in the courtyard, where RegionOf reads the West");
        Order const o = Def(s, crew);
        Check(o.act == Act::Board && o.slot == 1 && o.via == 0, "tracker: so it boards gun 1 by the West drop");
        Find(s, crew).region = Region::Unknown;
        Check(Def(s, crew).via == -1, "tracker: untracked, the guess would send it at gun 1 directly");
        Find(s, crew).guess = Region::Courtyard;
        Check(Def(s, crew).via == 0, "tracker: an Unknown defender plans by the guess the tracker stored (M7)");
    }
}

namespace
{
bool SameOrder(Order const& a, Order const& b)
{
    return a.act == b.act && a.role == b.role && a.lane == b.lane && a.attackers == b.attackers &&
           Exact(a.dest, b.dest) && a.urgent == b.urgent && a.slot == b.slot && a.via == b.via &&
           a.siege == b.siege && Exact(a.siegeAt, b.siegeAt) && a.target == b.target && a.swap == b.swap;
}
Order Walking(Role role, Vec3 dest)
{
    Order o;
    o.act = Act::Move;
    o.role = role;
    o.attackers = Side::Alliance;
    o.dest = dest;
    return o;
}
GateMask EveryGate() { return GateMask((1u << GateCount) - 1u); }
Berth At(float bearing, float radius)
{
    Berth p;
    p.bearing = bearing;
    p.radius = radius;
    return p;
}
}  // namespace

void TestExecutor()
{
    // Reach: Opening within 4 yd of the banner in 3D, the relic within 5 yd of the floor in 2D, a Move within the
    // bot's berth radius plus 1 yd, anything else within 3 yd.
    {
        Berth const berth = At(0.0f, 4.0f);
        Order capture;
        capture.act = Act::Capture;
        capture.dest = BannerPos(Banner::West);
        Check(Arrived(capture, Off(capture.dest, 0.0f, 0.0f, 3.9f), berth),
              "executor: 3.9 yd under the banner is in Opening reach");
        Check(!Arrived(capture, Off(capture.dest, 3.0f, 0.0f, 3.0f), berth),
              "executor: Opening reach is 3D: 3 yd off and 3 yd up is out of it");
        Order relic;
        relic.act = Act::UseRelic;
        relic.dest = RelicFloor;
        Check(Arrived(relic, Off(RelicFloor, 4.9f, 0.0f, 9.0f), berth) &&
                  !Arrived(relic, Off(RelicFloor, 5.1f, 0.0f, 0.0f), berth),
              "executor: the relic is in reach within 5 yd of the floor, in 2D");
        Order const post = Walking(Role::Hunter, Post(Gate::Purple));
        Check(Arrived(post, Off(post.dest, 4.9f, 0.0f, 0.0f), berth) &&
                  !Arrived(post, Off(post.dest, 5.1f, 0.0f, 0.0f), berth),
              "executor: a Move is done within its berth's radius plus 1 yd (m4)");
        Order const run = Walking(Role::None, RelicFloor);
        Check(Arrived(run, Off(RelicFloor, 3.4f, 0.0f, 0.0f), berth) &&
                  !Arrived(run, Off(RelicFloor, 3.6f, 0.0f, 0.0f), berth),
              "executor: at the relic floor a 4 yd berth is drawn in to 2.5 yd: done within 3.5 yd (m5)");
        Order drive;
        drive.act = Act::Drive;
        drive.dest = RamSpot(Gate::Green);
        Check(Arrived(drive, Off(drive.dest, 2.9f, 0.0f, 0.0f), berth) &&
                  !Arrived(drive, Off(drive.dest, 3.1f, 0.0f, 0.0f), berth),
              "executor: a Drive is done within 3 yd");
        Check(Spreads(post) && Spreads(run) && !Spreads(capture) && !Spreads(drive),
              "executor: every Move spreads, and nothing else");
        bool relicBerths = true;
        for (float radius : {SpreadMin, SpreadMin + 1.0f, SpreadMax})
        {
            float const drawnIn = SpreadRadius(RelicFloor, At(0.0f, radius));
            relicBerths = relicBerths && drawnIn >= RelicSpreadMin && drawnIn + SpreadSlack <= RelicOrderRange &&
                          SpreadRadius(Yard, At(0.0f, radius)) == radius &&
                          std::fabs(Dist2d(Spread(RelicFloor, At(1.0f, radius), EveryGate()), RelicFloor) - drawnIn) <
                              0.01f;
        }
        Check(relicBerths, "executor: every berth at the relic floor is done within RelicOrderRange, where UseRelic "
                           "is ordered");
        Check(Walks(Act::Move) && Walks(Act::Drive) && Walks(Act::Capture) && Walks(Act::UseRelic) &&
                  Walks(Act::Board) && !Walks(Act::None) && !Walks(Act::Ride) && !Walks(Act::Leave) &&
                  !Walks(Act::Crew) && !Walks(Act::Hunt) && !Walks(Act::BoardBoat) && !Walks(Act::JumpAshore) &&
                  !Walks(Act::TeleportAshore),
              "executor: sota move walks Move, Drive, Capture, UseRelic and Board, and the per-tick trigger with it");
        Order board;
        board.act = Act::Board;
        board.role = Role::Crew;
        board.dest = CannonPos(8);
        Check(Arrived(board, Off(board.dest, 29.9f, 0.0f, 20.0f), berth) &&
                  !Arrived(board, Off(board.dest, 30.1f, 0.0f, 0.0f), berth) && !Spreads(board),
              "executor: a Board is walked (by the closed-gate rule) until 30 yd off in 2D, then sota board enters");
        Order urgentRun = Walking(Role::None, RelicFloor);
        urgentRun.urgent = true;
        Check(Presses(board) && Presses(urgentRun) && !Presses(post) && !Presses(drive) && !Presses(capture),
              "executor: the walk to a vehicle and urgent orders go on through a fight; nothing else does");
    }

    // Berths: each bot of a side its own bearing and a radius of 3, 4 or 5 yd, from its index by guid.
    {
        Snapshot s = Match(15);
        bool spread = true;
        float closest = 100.0f;
        std::vector<Vec3> spots;
        for (Member const& m : s.members)
        {
            if (m.side != Side::Alliance)
                continue;
            Berth const p = BerthOf(s, m.guid);
            Vec3 const spot = Spread(Yard, p, 0);
            spread = spread && p.radius >= SpreadMin && p.radius <= SpreadMax &&
                     std::fabs(Dist2d(spot, Yard) - p.radius) < 0.01f && spot.z == Yard.z;
            for (Vec3 const& other : spots)
                if (Dist2d(spot, other) < closest)
                    closest = Dist2d(spot, other);
            spots.push_back(spot);
        }
        Check(spread && spots.size() == 15, "executor: each bot stands 3-5 yd from a shared dest");
        Check(closest >= 1.5f, "executor: a whole side sent to one spot stands 1.5 yd apart or more (nobody stacked)");
        Berth const first = BerthOf(s, 1);
        Check(first.bearing == 0.0f && first.radius == SpreadMin && BerthOf(s, 2).radius == SpreadMin + 1.0f &&
                  BerthOf(s, 3).radius == SpreadMax && BerthOf(s, 4).radius == SpreadMin,
              "executor: the radius steps 3, 4, 5 yd with the index");
        Find(s, 2).alive = false;
        s.members.push_back(RealPlayer(900, Side::Alliance, WestDock));
        Check(BerthOf(s, 3).radius == SpreadMax &&
                  std::fabs(BerthOf(s, 3).bearing - 6.28318531f * 2.0f / 16.0f) < 0.0001f,
              "executor: the dead and real players hold their berths, a joiner widens the ring");
        Berth const none = BerthOf(s, 4242);
        Check(none.bearing == 0.0f && none.radius == SpreadMin,
              "executor: a bot not in the snapshot has the first berth");
    }

    // Never into an intact gate: a step from a gate's approach or post toward the gate is taken the other way.
    {
        constexpr Gate gates[GateCount] = {Gate::Green, Gate::Yellow, Gate::Blue, Gate::Red, Gate::Purple,
                                           Gate::Chamber};
        bool clear = true;
        bool mirrored = false;
        for (Gate g : gates)
            for (Vec3 dest : {Approach(g), Post(g)})
                for (int k = 0; k < 32; ++k)
                    for (float radius : {SpreadMin, SpreadMax})
                    {
                        Berth const p = At(6.28318531f * float(k) / 32.0f, radius);
                        Vec3 const spot = Spread(dest, p, 0);
                        clear = clear && FirstCrossedGate({dest, spot}, 0, 1.0f) < 0;
                        Vec3 const open = Spread(dest, p, EveryGate());
                        if (!Exact(spot, open) && FirstCrossedGate({dest, open}, 0, 1.0f) >= 0 &&
                            Near(spot, Vec3{2.0f * dest.x - open.x, 2.0f * dest.y - open.y, dest.z}, 0.01f))
                            mirrored = true;
                    }
        Check(clear, "executor: no bot is spread into an intact gate's box");
        Check(mirrored, "executor: a step into an intact gate's box is taken the opposite way");
    }

    // The path check runs again when it never ran, the spot moved 3 yd, the region changed or 2 s passed.
    {
        PathCheck c;
        Check(CheckDue(c, Yard, Region::Courtyard, 1000), "executor: a path check that never ran is due");
        c.done = true;
        c.spot = Yard;
        c.region = Region::Courtyard;
        c.atMs = 1000;
        Check(!CheckDue(c, Off(Yard, 2.9f, 0.0f, 0.0f), Region::Courtyard, 2999),
              "executor: a fresh check holds for 2 s while the spot stays");
        Check(CheckDue(c, Off(Yard, 3.1f, 0.0f, 0.0f), Region::Courtyard, 1500),
              "executor: a spot moved 3 yd is checked again");
        Check(CheckDue(c, Yard, Region::WestOuter, 1500), "executor: a bot in a new region checks again");
        Check(CheckDue(c, Yard, Region::Courtyard, 3000), "executor: after 2 s the check runs again");
        c.atMs = 0xFFFFFF00u;
        Check(!CheckDue(c, Yard, Region::Courtyard, 0x00000100u),
              "executor: the 2 s survive the millisecond clock wrapping");
        c.atMs = 0xFFFFFC00u;
        Check(CheckDue(c, Yard, Region::Courtyard, 0x00000400u), "executor: and end 2 s later across the wrap");
    }

    // The way between regions goes through destroyed gates only.
    {
        Gate first = Gate::Chamber;
        GateMask const west = Mask({Gate::Green, Gate::Purple});
        Check(FirstGateOn(Region::Beach, Region::Courtyard, west, first) && first == Gate::Green,
              "executor: from the beach to the courtyard by the West breach starts at Green");
        Check(FirstGateOn(Region::Beach, Region::Courtyard, Mask({Gate::Blue, Gate::Red}), first) &&
                  first == Gate::Blue,
              "executor: by the East breach it starts at Blue");
        Check(!FirstGateOn(Region::Beach, Region::Courtyard, Mask({Gate::Green}), first),
              "executor: no way into the courtyard while both middle gates stand");
        Check(FirstGateOn(Region::Courtyard, Region::Beach, west, first) && first == Gate::Purple,
              "executor: from the courtyard out to the beach it starts at Purple");
        Check(FirstGateOn(Region::EastOuter, Region::WestOuter, Mask({Gate::Green, Gate::Blue}), first) &&
                  first == Gate::Blue,
              "executor: from the East outer ground to the West it goes out by Blue first");
        Check(FirstGateOn(Region::Courtyard, Region::Chamber, Mask({Gate::Yellow, Gate::Chamber}), first) &&
                  first == Gate::Yellow,
              "executor: to the chamber through Yellow first");
        Check(!FirstGateOn(Region::Beach, Region::Beach, EveryGate(), first) &&
                  !FirstGateOn(Region::Unknown, Region::Beach, EveryGate(), first) &&
                  !FirstGateOn(Region::Beach, Region::Unknown, EveryGate(), first),
              "executor: no first gate within one region, or to or from an unknown one");
    }

    // Through a gate: the point on the bot's own side until it is level with it, then the other side's.
    {
        Check(Exact(Through(Gate::Green, Region::Beach, LateJoinBeach), Approach(Gate::Green)),
              "executor: from the beach the way through Green starts at its approach");
        Check(Exact(Through(Gate::Green, Region::Beach, Approach(Gate::Green)), Inside(Gate::Green)) &&
                  Exact(Through(Gate::Green, Region::Beach, GatePos(Gate::Green)), Inside(Gate::Green)),
              "executor: level with the approach, and in the opening, it goes on to the inside point");
        Check(Exact(Through(Gate::Green, Region::WestOuter, WestGraveyard), Inside(Gate::Green)) &&
                  Exact(Through(Gate::Green, Region::WestOuter, Inside(Gate::Green)), Approach(Gate::Green)),
              "executor: outward it goes from the inside point to the approach");
    }

    // The closed-gate rule's next leg.
    {
        GateMask const west = Mask({Gate::Green, Gate::Purple});
        Vec3 const banner = BannerPos(Banner::Central);
        int const blue = int(Gate::Blue);
        Berth const exact = At(0.0f, 0.0f);
        auto attacker = [&](Vec3 at, Region from, Region to, Vec3 spot, int crossed, GateMask mask, Berth b)
        { return NextLeg(at, from, to, spot, crossed, -1, -1, mask, b, false); };
        Leg leg = attacker(BeachGraveyard, Region::Beach, Region::Courtyard, banner, -1, west, exact);
        Check(Exact(leg.to, banner) && !leg.jump, "executor: with no gate on the path the leg is the spot itself");
        // Task 5 N3: a Central capper whose navmesh path crosses intact Blue goes round by the open West breach.
        leg = attacker(BeachGraveyard, Region::Beach, Region::Courtyard, banner, blue, west, exact);
        Check(Exact(leg.to, Approach(Gate::Green)) && !leg.jump,
              "executor: a Central capper blocked by Blue heads for Green's approach");
        leg = attacker(Approach(Gate::Green), Region::Beach, Region::Courtyard, banner, blue, west, exact);
        Check(Exact(leg.to, Inside(Gate::Green)), "executor: then through the Green breach");
        leg = attacker(Inside(Gate::Green), Region::WestOuter, Region::Courtyard, banner, blue, west, exact);
        Check(Exact(leg.to, Approach(Gate::Purple)), "executor: then on to the Purple breach");
        // A cross-lane escort on the East beach following a West demolisher at Purple goes in by Green, not Blue.
        Vec3 const escortSpot = StandOff(Gate::Purple);
        leg = attacker(EastShore, Region::Beach, RegionOf(escortSpot), escortSpot, blue, Mask({Gate::Green}), exact);
        Check(RegionOf(escortSpot) == Region::WestOuter && Exact(leg.to, Approach(Gate::Green)),
              "executor: a cross-lane escort blocked by Blue goes round by the Green breach");
        leg = attacker(BeachGraveyard, Region::Beach, Region::Courtyard, banner, blue, 0, exact);
        Check(Exact(leg.to, HoldPoint(Gate::Blue, BeachGraveyard)) && !leg.jump,
              "executor: with no way round it holds at the crossed gate");
        // The hold is the gate the standoff-red-to-yellow probe routes rely on. With Green and Purple down an East
        // driver's next gate is already Yellow (the deeper lane's), and from Red's stand-off NextLeg holds it at Red
        // until Blue and Red are down; only then does it go through Red, the phase those routes are probed in.
        Order drive;
        drive.lane = Lane::East;
        GateMask const westIn = Mask({Gate::Green, Gate::Purple});
        Vec3 const redStandOff = StandOff(Gate::Red);
        Vec3 const toYellow = DriveWaypoint(DriveGate(drive, westIn), redStandOff);
        Check(DriveGate(drive, westIn) == Gate::Yellow && RegionOf(toYellow) == Region::Courtyard,
              "hold: with Green and Purple down an East driver heads for Yellow");
        int const red = int(Gate::Red);
        leg = attacker(redStandOff, Region::EastOuter, Region::Courtyard, toYellow, red, westIn, exact);
        Check(leg.hold && !leg.jump && Exact(leg.to, HoldPoint(Gate::Red, redStandOff)),
              "hold: from Red's stand-off it waits at Red while Red stands");
        leg = attacker(redStandOff, Region::EastOuter, Region::Courtyard, toYellow, red, Mask({Gate::Blue}), exact);
        Check(leg.hold && Exact(leg.to, HoldPoint(Gate::Red, redStandOff)), "hold: Blue down alone does not free it");
        leg = attacker(redStandOff, Region::EastOuter, Region::Courtyard, toYellow, red, Mask({Gate::Blue, Gate::Red}),
                       exact);
        Check(!leg.hold && Exact(leg.to, Through(Gate::Red, Region::EastOuter, redStandOff)),
              "hold: with Blue and Red down it goes through Red to Yellow");
        // A defender sent down the West middle-wall drop: the top, the jump from within 3 yd of it, then onward.
        Drop const drop = MiddleDrop(Lane::West);
        Vec3 const post = Post(Gate::Green);
        std::int8_t const via = std::int8_t(Lane::West);
        int const purple = int(Gate::Purple);
        auto defender = [&](Vec3 at, int crossed, int dropBlocked, Berth b)
        { return NextLeg(at, Region::Courtyard, Region::WestOuter, post, crossed, via, dropBlocked, 0, b, false); };
        leg = defender(DefenderSpawn, purple, -1, exact);
        Check(Exact(leg.to, drop.top) && !leg.jump, "executor: a defender going down the West drop walks to its top");
        leg = defender(Off(drop.top, 2.0f, 1.0f, 0.5f), purple, -1, exact);
        Check(Exact(leg.to, drop.bottom) && leg.jump, "executor: within 3 yd of the top it jumps to the bottom");
        leg = defender(Off(drop.top, 2.0f, 1.0f, -8.0f), purple, -1, exact);
        Check(Exact(leg.to, drop.top) && !leg.jump, "executor: below the wall walk it does not jump");
        leg = defender(drop.bottom, purple, -1, exact);
        Check(Exact(leg.to, post) && !leg.jump, "executor: landed at the bottom, it goes on to its spot");
        leg = defender(DefenderSpawn, purple, int(Gate::Yellow), exact);
        Check(Exact(leg.to, HoldPoint(Gate::Yellow, DefenderSpawn)) && !leg.jump,
              "executor: when the way to the top crosses an intact gate it holds there");
        leg = defender(DefenderSpawn, -1, -1, exact);
        Check(Exact(leg.to, post) && !leg.jump, "executor: a clear path needs no drop");

        // m5: a HoldPoint is spread by the berth, a Through point moved abreast along its gate; drop spots stay exact.
        Berth const berth = At(1.0f, 4.0f);
        leg = attacker(BeachGraveyard, Region::Beach, Region::Courtyard, banner, blue, 0, berth);
        Vec3 const hold = HoldPoint(Gate::Blue, BeachGraveyard);
        Check(Exact(leg.to, Spread(hold, berth, 0)) && std::fabs(Dist2d(leg.to, hold) - 4.0f) < 0.01f,
              "executor: bots holding at an intact gate stand at their berths round its hold point");
        float const f = GateFacing(Gate::Green);
        auto along = [f](Vec3 a, Vec3 b) { return (a.x - b.x) * std::cos(f) + (a.y - b.y) * std::sin(f); };
        auto across = [f](Vec3 a, Vec3 b) { return -(a.x - b.x) * std::sin(f) + (a.y - b.y) * std::cos(f); };
        leg = attacker(BeachGraveyard, Region::Beach, Region::Courtyard, banner, blue, west, berth);
        Vec3 const abreast = leg.to;
        Check(std::fabs(along(abreast, Approach(Gate::Green))) < 0.01f &&
                  std::fabs(across(abreast, Approach(Gate::Green)) - 4.0f * std::cos(1.0f)) < 0.01f,
              "executor: through a breach each bot goes abreast of the others, along the gate");
        leg = attacker(abreast, Region::Beach, Region::Courtyard, banner, blue, west, berth);
        Check(std::fabs(along(leg.to, Inside(Gate::Green))) < 0.01f &&
                  std::fabs(across(leg.to, Inside(Gate::Green)) - 4.0f * std::cos(1.0f)) < 0.01f,
              "executor: at its own approach point it is level and goes on to its own inside point");
        Check(Exact(defender(DefenderSpawn, purple, -1, berth).to, drop.top) &&
                  Exact(defender(Off(drop.top, 2.0f, 1.0f, 0.5f), purple, -1, berth).to, drop.bottom),
              "executor: a drop's top and bottom are never spread");
        Check(Exact(defender(DefenderSpawn, purple, int(Gate::Yellow), berth).to,
                    Spread(HoldPoint(Gate::Yellow, DefenderSpawn), berth, 0)) &&
                  defender(DefenderSpawn, purple, int(Gate::Yellow), berth).hold,
              "executor: a defender held off its drop stands at its berth too");
        Check(!attacker(BeachGraveyard, Region::Beach, Region::Courtyard, banner, blue, west, berth).hold &&
                  !defender(DefenderSpawn, purple, -1, berth).hold && !defender(drop.bottom, purple, -1, berth).hold &&
                  !attacker(BeachGraveyard, Region::Beach, Region::Courtyard, banner, -1, west, berth).hold,
              "executor: only a HoldPoint leg is a hold");

        // A walker that gave its berth up (WalkHeadway's Exact) takes Through points exactly, but keeps its berth at a
        // HoldPoint, where waiting is by design (N1).
        Leg const exactThrough = NextLeg(BeachGraveyard, Region::Beach, Region::Courtyard, banner, blue, -1, -1, west,
                                         berth, true);
        Leg const exactHold =
            NextLeg(BeachGraveyard, Region::Beach, Region::Courtyard, banner, blue, -1, -1, 0, berth, true);
        Check(Exact(exactThrough.to, Approach(Gate::Green)) && Exact(exactHold.to, Spread(hold, berth, 0)) &&
                  exactHold.hold,
              "executor: exact walkers pass a breach at its exact points and still wait at their berths");

        // N1: a bot waiting at a HoldPoint makes no headway by design. 30 s on it keeps its berth and is never taken
        // for stuck.
        Headway waiting;
        Vec3 const held = Spread(hold, berth, 0);
        bool kept = true;
        for (std::uint32_t now = 1000; now <= 31000; now += 1000)
        {
            Unstick const unstick = WalkHeadway(waiting, held, banner, now);
            Leg const wait = NextLeg(held, Region::Beach, Region::Courtyard, banner, blue, -1, -1, 0, berth,
                                     unstick == Unstick::Exact);
            waiting.held = wait.hold;
            kept = kept && unstick == Unstick::None && wait.hold && Exact(wait.to, held);
        }
        Check(kept && waiting.tries == 0,
              "executor: a bot held at a gate for 30 s keeps its berth there and never repaths (N1)");
    }

    // m6: a walker that makes no headway for 10 s repaths, and stuck once more walks to the exact points.
    {
        Headway h;
        Vec3 const dest = Post(Gate::Purple);
        auto from = [dest](float dist) { return Vec3{dest.x + dist, dest.y, dest.z}; };
        Check(WalkHeadway(h, from(60.0f), dest, 1000) == Unstick::None &&
                  WalkHeadway(h, from(57.0f), dest, 6000) == Unstick::None &&
                  WalkHeadway(h, from(56.5f), dest, 15000) == Unstick::None,
              "executor: a walker making headway, or stuck under 10 s, goes on");
        Check(WalkHeadway(h, from(56.5f), dest, 16000) == Unstick::Repath && h.tries == 1,
              "executor: after 10 s without 2 yd gained it repaths");
        Check(WalkHeadway(h, from(56.5f), dest, 17000) == Unstick::None &&
                  WalkHeadway(h, from(56.5f), dest, 26999) == Unstick::None,
              "executor: a repath is due once, and has 10 s of its own");
        Check(WalkHeadway(h, from(56.5f), dest, 27000) == Unstick::Exact && h.tries == 2,
              "executor: stuck again, it walks to the exact points");
        Check(WalkHeadway(h, from(40.0f), dest, 28000) == Unstick::Exact,
              "executor: exact holds while the dest stays");
        Check(WalkHeadway(h, from(40.0f), Off(dest, 4.0f, 0.0f, 0.0f), 29000) == Unstick::None && h.tries == 0,
              "executor: a dest moved 3 yd or more starts afresh");
    }

    // A stuck driver detours to its gate's approach for 20 s; at its dest, or after a new dest, it is not stuck.
    {
        Order o;
        o.act = Act::Drive;
        o.lane = Lane::East;
        o.dest = StandOff(Gate::Blue);
        Vec3 const gate = Approach(Gate::Blue);
        Vec3 const dest = o.dest;
        auto from = [dest](float dist) { return Vec3{dest.x + dist, dest.y, dest.z}; };
        Headway h;
        Check(Exact(DriveSpot(o, from(60.0f), 0, h, 1000), dest), "executor: a driver drives to its dest");
        Check(Exact(DriveSpot(o, from(57.0f), 0, h, 6000), dest), "executor: making headway it keeps on");
        Check(Exact(DriveSpot(o, from(56.5f), 0, h, 15000), dest),
              "executor: 9 s without 2 yd gained is not stuck yet");
        Check(Exact(DriveSpot(o, from(56.5f), 0, h, 16000), gate) && h.detourUntilMs == 36000,
              "executor: after 10 s without 2 yd gained it drives to the gate's approach");
        Check(Exact(DriveSpot(o, from(50.0f), 0, h, 35999), gate), "executor: for 20 s");
        Check(Exact(DriveSpot(o, from(50.0f), 0, h, 36000), dest) && h.detourUntilMs == 0,
              "executor: then back to its dest");
        Check(Exact(DriveSpot(o, from(50.0f), 0, h, 45000), dest), "executor: its headway starts again after a detour");
        Headway still;
        bool stayed = true;
        for (std::uint32_t t = 1000; t <= 40000; t += 1000)
            stayed = stayed && Exact(DriveSpot(o, from(2.0f), 0, still, t), dest);
        Check(stayed && still.detourUntilMs == 0, "executor: a driver standing at its dest is never stuck");
        Headway moved;
        DriveSpot(o, from(60.0f), 0, moved, 1000);
        Order next = o;
        next.dest = RamSpot(Gate::Blue);
        DriveSpot(next, from(59.0f), 0, moved, 9000);
        Check(Exact(DriveSpot(next, from(59.0f), 0, moved, 12000), next.dest),
              "executor: a new dest starts its headway again");
        // The detour starts 10 s before the millisecond clock wraps and ends 10 s after.
        Headway wrap;
        std::uint32_t const t0 = 0xFFFFB000u;
        DriveSpot(o, from(60.0f), 0, wrap, t0);
        Check(Exact(DriveSpot(o, from(60.0f), 0, wrap, t0 + 10000u), gate) &&
                  Exact(DriveSpot(o, from(60.0f), 0, wrap, t0 + 15000u), gate) &&
                  Exact(DriveSpot(o, from(60.0f), 0, wrap, t0 + 29000u), gate) &&
                  Exact(DriveSpot(o, from(60.0f), 0, wrap, t0 + 30000u), dest),
              "executor: the detour survives the millisecond clock wrapping");
        Order relic = o;
        relic.lane = Lane::West;
        Check(DriveGate(relic, Mask({Gate::Green, Gate::Purple, Gate::Yellow, Gate::Chamber})) == Gate::Chamber &&
                  DriveGate(o, 0) == Gate::Blue,
              "executor: a driver's gate is its lane's next one, the chamber's at the relic");
    }

    // Steady: with nothing kept the planner's order passes through; a swap or no order forgets what was kept.
    {
        Snapshot s = Match(15);
        bool same = true;
        for (Member const& m : s.members)
        {
            Keep keep;
            Order const fresh = Plan(s, m.guid, Side::Alliance);
            same = same && SameOrder(Steady(s, m.guid, fresh, keep, 1000), fresh);
        }
        Check(same, "executor: with nothing kept, every order passes through unchanged");
        std::uint64_t const lead = Ranked(s, 0);
        Keep keep;
        Steady(s, lead, Of(s, lead), keep, 1000);
        Check(keep.act != Act::None && keep.berth.radius >= SpreadMin && keep.atMs == 1000,
              "executor: fixture: the order and the bot's berth are kept");
        Order swap;
        swap.swap = true;
        swap.attackers = Side::Horde;
        Check(SameOrder(Steady(s, lead, swap, keep, 2000), swap) && keep.act == Act::None && keep.atMs == 0,
              "executor: a swap passes through and forgets what was kept");
        Steady(s, lead, Of(s, lead), keep, 3000);
        Check(SameOrder(Steady(s, lead, Order(), keep, 4000), Order()) && keep.act == Act::None,
              "executor: no order keeps nothing");
        Order const fresh = Of(s, lead);
        Check(SameOrder(Steady(s, 4242, fresh, keep, 5000), fresh) && keep.act == Act::None,
              "executor: a bot not in the snapshot passes through");
    }

    // Task 5 N1: a driver on foot keeps its demolisher while it stays free, wherever the planner's pick wanders.
    {
        Snapshot s = Match(15);
        std::uint64_t const d = Ranked(s, 0);
        Keep keep;
        Order const first = Steady(s, d, Of(s, d), keep, 1000);
        int const slot = Heading(s, first);
        Find(s, d).pos = EastDock;
        Order const fresh = Of(s, d);
        Check(slot == 2 && Heading(s, fresh) >= 0 && Heading(s, fresh) != slot,
              "executor: fixture: across y = 0 the planner hands the driver another demolisher");
        Order const kept = Steady(s, d, fresh, keep, 2000);
        Check(Heading(s, kept) == slot && kept.role == Role::Driver && kept.act == Act::Move &&
                  Exact(kept.dest, s.demolishers[2].pos) && keep.slot == 2,
              "executor: out of boarding range it keeps walking to its own demolisher");
        Find(s, d).pos = Vec3{1618.0f, -1.0f, 8.0f};
        Order const between = Of(s, d);
        Order const boards = Steady(s, d, between, keep, 3000);
        Check(Heading(s, between) != slot && boards.act == Act::Board && boards.slot == slot &&
                  boards.role == Role::Driver && Exact(boards.dest, s.demolishers[2].pos),
              "executor: within boarding range of its own demolisher it boards that one");
        s.phase = Phase::Warmup;
        s.demolishers[2].selectable = false;
        Order const waits = Steady(s, d, Of(s, d), keep, 4000);
        Check(waits.act == Act::Move && Heading(s, waits) == slot,
              "executor: in the warmup it walks to it until it can be boarded (F17)");
        s.phase = Phase::Live;
        s.demolishers[2].selectable = true;
        s.demolishers[2].occupant = 999;
        Order const lost = Of(s, d);
        Check(SameOrder(Steady(s, d, lost, keep, 5000), lost) && keep.slot != 2,
              "executor: once another sits in it the planner's pick stands");
    }

    // Task 5 M3: an escort's dest that jumps waits one plan; M1: a threat it was given is kept; M2: urgency lingers.
    {
        Snapshot s = Match(15);
        std::uint64_t const e = Ranked(s, 8);
        Vec3 const a = StandOff(Gate::Green);
        Vec3 const b = Off(a, 0.0f, -30.0f, 0.0f);
        Find(s, e).pos = Off(a, 2.0f, 0.0f, 0.0f);
        Keep keep;
        Check(Exact(Steady(s, e, Walking(Role::Escort, a), keep, 1000).dest, a),
              "executor: an escort's first dest stands");
        Check(Exact(Steady(s, e, Walking(Role::Escort, b), keep, 2000).dest, a) && keep.held,
              "executor: an escort's dest jumping 30 yd waits a plan (M3)");
        Check(Exact(Steady(s, e, Walking(Role::Escort, b), keep, 3000).dest, b) && !keep.held,
              "executor: confirmed by the next plan, it is taken");
        Steady(s, e, Walking(Role::Escort, Off(b, 0.0f, -30.0f, 0.0f)), keep, 4000);
        Check(Exact(Steady(s, e, Walking(Role::Escort, Off(b, 5.0f, 0.0f, 0.0f)), keep, 5000).dest,
                    Off(b, 5.0f, 0.0f, 0.0f)),
              "executor: a one-plan flicker is ignored, and the dest back by the old one is taken");
        Check(Exact(Steady(s, e, Walking(Role::Escort, Off(b, 15.0f, 0.0f, 0.0f)), keep, 6000).dest,
                    Off(b, 15.0f, 0.0f, 0.0f)),
              "executor: an escort's dest moving under 20 yd a plan is never held");
        Keep capper;
        Steady(s, e, Walking(Role::Capper, a), capper, 1000);
        Check(Exact(Steady(s, e, Walking(Role::Driver, b), capper, 2000).dest, a),
              "executor: an escorting driver's or capper's jump waits a plan too");
        std::uint64_t const h = Defender(s, 6);
        Keep hunter;
        Steady(s, h, Walking(Role::Hunter, Post(Gate::Purple)), hunter, 1000);
        Check(Exact(Steady(s, h, Walking(Role::Hunter, Post(Gate::Yellow)), hunter, 2000).dest, Post(Gate::Yellow)),
              "executor: a defender's new post is never held");
        Keep late;
        Steady(s, e, Walking(Role::Escort, a), late, 1000);
        Check(Exact(Steady(s, e, Walking(Role::Escort, b), late, 4500).dest, b),
              "executor: an order kept longer ago than 3 s is forgotten");
    }
    {
        Snapshot s = Match(15);
        std::uint64_t const e = Ranked(s, 8);
        Vec3 const a = StandOff(Gate::Green);
        std::uint64_t const first = Defender(s, 4);
        std::uint64_t const second = Defender(s, 5);
        Find(s, first).pos = Off(a, 5.0f, 0.0f, 0.0f);
        Find(s, second).pos = Off(a, 8.0f, 0.0f, 0.0f);
        Find(s, e).pos = Off(a, 3.0f, 0.0f, 0.0f);
        Order o = Walking(Role::Escort, a);
        Keep keep;
        o.target = first;
        Steady(s, e, o, keep, 1000);
        o.target = second;
        Check(Steady(s, e, o, keep, 2000).target == first, "executor: an escort keeps the threat it was fighting (M1)");
        Find(s, first).pos = Off(a, 45.0f, 0.0f, 0.0f);
        Check(Steady(s, e, o, keep, 3000).target == second, "executor: one gone 40 yd off is dropped for the new pick");
        Find(s, first).pos = Off(a, 5.0f, 0.0f, 0.0f);
        o.target = first;
        Steady(s, e, o, keep, 4000);
        Find(s, first).alive = false;
        o.target = second;
        Check(Steady(s, e, o, keep, 5000).target == second, "executor: a dead one is dropped for the new pick");
        Find(s, first).alive = true;
        o.target = first;
        Steady(s, e, o, keep, 6000);
        o.target = 0;
        Check(Steady(s, e, o, keep, 7000).target == 0, "executor: with no threat named none is kept");
    }
    {
        Snapshot s = Match(15);
        std::uint64_t const e = Ranked(s, 8);
        Vec3 const a = StandOff(Gate::Green);
        Order o = Walking(Role::Escort, a);
        Keep keep;
        o.urgent = true;
        Find(s, e).pos = Off(a, 30.0f, 0.0f, 0.0f);
        Steady(s, e, o, keep, 1000);
        o.urgent = false;
        Find(s, e).pos = Off(a, 20.0f, 0.0f, 0.0f);
        Check(Steady(s, e, o, keep, 2000).urgent,
              "executor: an escort catching up stays urgent inside the 25 yd edge (M2)");
        Find(s, e).pos = Off(a, 7.5f, 0.0f, 0.0f);
        Check(!Steady(s, e, o, keep, 3000).urgent, "executor: within 8 yd of its dest it may fight again");
        Find(s, e).pos = Off(a, 20.0f, 0.0f, 0.0f);
        Check(!Steady(s, e, o, keep, 4000).urgent, "executor: once calm it waits for the planner's urgency");
        std::uint64_t const r = Ranked(s, 9);
        Order run = Walking(Role::None, RelicFloor);
        Keep runner;
        run.urgent = true;
        Find(s, r).pos = Off(RelicFloor, 50.0f, 0.0f, 0.0f);
        Steady(s, r, run, runner, 1000);
        run.urgent = false;
        Find(s, r).pos = Off(RelicFloor, 70.0f, 0.0f, 0.0f);
        Check(!Steady(s, r, run, runner, 2000).urgent, "executor: only an escort keeps an urgency the planner dropped");
    }
}

namespace
{
Order BoardOrder(Role role, std::int8_t slot)
{
    Order o;
    o.act = Act::Board;
    o.role = role;
    o.attackers = Side::Alliance;
    o.slot = slot;
    return o;
}
bool Ahead(Vec3 from, Vec3 to, Vec3 step)
{
    float const d = Dist2d(from, to);
    float const s = Dist2d(from, step);
    return d > 0.0f && s > 0.0f &&
           std::fabs((step.x - from.x) / s - (to.x - from.x) / d) < 0.001f &&
           std::fabs((step.y - from.y) / s - (to.y - from.y) / d) < 0.001f;
}
}  // namespace

// Task 10's executor rules: the boats, boarding, the hunters' path check and the crews' fallback targets.
void TestCarried()
{
    // Ruling F4 and R11: the transport check skips only the bots strand holds for boat work, or jumping ashore.
    {
        bool boats = true;
        for (std::uint32_t entry = 193182; entry <= 193185; ++entry)
            for (Act act : {Act::Ride, Act::BoardBoat, Act::JumpAshore, Act::TeleportAshore})
                boats = boats && KeepsAboard(true, true, act, entry, 5.0f, false);
        Check(boats, "boat guard: a bot aboard any SotA boat is held while its order is boat work");
        Check(KeepsAboard(true, true, Act::Move, 0, 0.0f, true) && KeepsAboard(true, true, Act::None, 0, 0.0f, true),
              "boat guard: a bot jumping ashore is held, or the check pulls it back onto the hull");
        Check(!KeepsAboard(false, true, Act::Ride, 193182, 5.0f, false) &&
                  !KeepsAboard(false, true, Act::JumpAshore, 0, 0.0f, true),
              "boat guard: with Playerbots.SotaTactics 0 no bot is held (F4: stock)");
        Check(!KeepsAboard(true, false, Act::Ride, 193183, 5.0f, false) &&
                  !KeepsAboard(true, false, Act::JumpAshore, 0, 0.0f, true),
              "boat guard: a bot without strand is not held (F4, the R15 control)");
        bool others = true;
        for (Act act : {Act::None, Act::Move, Act::Drive, Act::Board, Act::Leave, Act::Capture, Act::UseRelic,
                        Act::Crew, Act::Hunt})
            others = others && !KeepsAboard(true, true, act, 193182, 5.0f, false);
        Check(others, "boat guard: no order, or any order but boat work, gets the stock check (I1)");
        Check(!KeepsAboard(true, true, Act::Ride, 0, 5.0f, false) &&
                  !KeepsAboard(true, true, Act::Ride, 190722, 5.0f, false) &&
                  !KeepsAboard(true, true, Act::Ride, 193186, 5.0f, false),
              "boat guard: a bot on no transport, or on another one, is checked as stock");
        Check(KeepsAboard(true, true, Act::Ride, 193184, BoatBoardRange, false) &&
                  !KeepsAboard(true, true, Act::JumpAshore, 193184, BoatBoardRange + 0.5f, false),
              "boat guard: only within 60 yd of the boat it rides");

        // The review's probe cases (Review Focus #5): none of them is held.
        Snapshot s = Match(15);
        std::uint64_t const told = Ranked(s, 0);
        std::uint64_t const freed = Ranked(s, 1);
        std::uint64_t const guard = Defender(s, 0);
        Find(s, told).commanded = true;
        Find(s, told).boat = 0;
        Find(s, told).pos = EastDock;
        Order const stay = Of(s, told);
        Check(stay.act == Act::None && !KeepsAboard(true, true, stay.act, 193182, 0.0f, false),
              "boat guard: a bot told to stay or follow gets no order and is never held aboard");
        Member& walker = Find(s, freed);
        walker.boat = 0;
        walker.pos = Vec3{1240.0f, -200.0f, 66.0f};
        Order const freedOrder = Of(s, freed);
        float const fromBoat = Dist2d(walker.pos, s.boats[0].pos);
        Check(freedOrder.act == Act::JumpAshore && !KeepsAboard(true, true, freedOrder.act, 193182, fromBoat, false) &&
                  NextLandMove(freedOrder.act, walker.pos, s.boats[0].pos) == LandMove::Detach,
              "boat guard: one released at (1240, -200, 66), still flagged aboard, is not held and only leaves");
        Find(s, guard).boat = 0;
        Find(s, guard).pos = Off(EastDock, 3.0f, 0.0f, 0.0f);
        Order const caught = Def(s, guard);
        Find(s, guard).pos = DefenderSpawn;
        Order const caughtFar = Def(s, guard);
        Check(!KeepsAboard(true, true, caught.act, 193183, 3.0f, false) &&
                  !KeepsAboard(true, true, caughtFar.act, 193183, Dist2d(DefenderSpawn, s.boats[0].pos), false),
              "boat guard: a defender a hull ray attached is never held, on the hull or off it");
        s.boats[0].phase = BoatPhase::Sailing;
        Find(s, freed).pos = Off(EastDock, 4.0f, 0.0f, 0.0f);
        Order const ride = Of(s, freed);
        Check(ride.act == Act::Ride && KeepsAboard(true, true, ride.act, 193182, 4.0f, false),
              "boat guard: an attacker riding a sailing boat is held");
    }

    // What sota land does: board by the hull, else swim closer; jump within 60 yd, else only leave; teleport.
    {
        Vec3 const boat = EastBoatSpawn;
        Check(NextLandMove(Act::BoardBoat, Off(boat, 14.9f, 0.0f, 9.0f), boat) == LandMove::Board &&
                  NextLandMove(Act::BoardBoat, Off(boat, 0.0f, 15.1f, 0.0f), boat) == LandMove::Approach,
              "land: a bot is set aboard only within 15 yd of its boat; farther off it comes closer (m1)");
        Check(NextLandMove(Act::JumpAshore, Off(EastDock, 59.9f, 0.0f, 0.0f), EastDock) == LandMove::Jump &&
                  NextLandMove(Act::JumpAshore, Off(EastDock, 0.0f, 60.1f, 0.0f), EastDock) == LandMove::Detach,
              "land: a passenger jumps within 60 yd of its boat; farther off it only leaves the boat (I1)");
        Check(NextLandMove(Act::TeleportAshore, Off(EastDock, 900.0f, 0.0f, 0.0f), EastDock) == LandMove::Teleport &&
                  NextLandMove(Act::Ride, EastDock, EastDock) == LandMove::None &&
                  NextLandMove(Act::Move, EastDock, EastDock) == LandMove::None,
              "land: the teleport goes from anywhere; riding and other acts do nothing");
        bool spot = true;
        for (std::uint64_t guid = 0; guid < 16; ++guid)
        {
            Vec3 const v = LateJoinSpot(guid);
            spot = spot && std::fabs(Dist2d(v, LateJoinBeach) - 3.0f) < 0.01f && v.z == LateJoinBeach.z &&
                   Exact(v, LateJoinSpot(guid + 8));
        }
        for (std::uint64_t g = 0; g < 8; ++g)
            for (std::uint64_t h = g + 1; h < 8; ++h)
                spot = spot && Dist2d(LateJoinSpot(g), LateJoinSpot(h)) > 2.0f;
        Check(spot, "land: every teleport lands 3 yd round the core's late-joiner spot, eight places by guid (R9, m6)");
    }

    // Land acts end when the bot leaves the boat: detached and ashore, nothing repeats (Task 5 M5).
    {
        Snapshot s = Match(15);
        std::uint64_t const a = Ranked(s, 0);
        Member& m = Find(s, a);
        m.boat = 0;
        m.pos = Off(EastDock, 400.0f, 0.0f, 0.0f);
        s.boats[0].phase = BoatPhase::Sailing;
        s.liveMs = TeleportAfterMs + 1000;
        Order const late = Of(s, a);
        Check(late.act == Act::TeleportAshore && LandDue(late.act, 0, late.slot, m.pos) &&
                  Exact(late.dest, LateJoinSpot(a)),
              "land: a passenger still at sea 5 s into the round is teleported to its late-joiner place");
        Check(LandDue(Act::TeleportAshore, -1, -1, m.pos),
              "land: one already off the boat but at sea is teleported too");
        m.boat = -1;
        m.pos = late.dest;
        Order const ashore = Of(s, a);
        Check(ashore.act != Act::TeleportAshore && !LandDue(Act::TeleportAshore, -1, -1, late.dest),
              "land: detached and on the beach, the teleport is done and never repeats");
        Check(LandDue(Act::TeleportAshore, 0, -1, LateJoinBeach),
              "land: a bot still on the boat is not ashore, which is why the executor leaves the boat first");

        m.boat = 0;
        m.pos = EastDock;
        Order const jump = Of(s, a);
        s.boats[0].phase = BoatPhase::Docked;
        Order const docked = Of(s, a);
        Check(jump.act == Act::Ride && docked.act == Act::JumpAshore && LandDue(docked.act, 0, docked.slot, m.pos) &&
                  !LandDue(Act::JumpAshore, -1, -1, m.pos),
              "land: a docked passenger jumps once; off the boat the jump is not repeated");

        Snapshot w = Match(15);
        w.phase = Phase::Warmup;
        w.liveMs = 0;
        w.boats[0].phase = BoatPhase::Idle;
        w.boats[0].pos = EastBoatSpawn;
        std::uint64_t const b = Ranked(w, 1);
        Find(w, b).pos = Off(EastBoatSpawn, 20.0f, 0.0f, 0.0f);
        Order const board = Of(w, b);
        Check(board.act == Act::BoardBoat && board.slot == 0 && LandDue(board.act, -1, 0, Find(w, b).pos) &&
                  LandDue(board.act, 1, 0, Find(w, b).pos) && !LandDue(board.act, 0, 0, Find(w, b).pos),
              "land: a bot boards its boat until it rides that boat");
        Check(!LandDue(Act::Ride, 0, 0, EastBoatSpawn) && !LandDue(Act::Move, -1, -1, EastBoatSpawn) &&
                  !LandDue(Act::BoardBoat, -1, -1, EastBoatSpawn),
              "land: riding, any other act and a boat order with no boat are not land work");
    }

    // The jump ashore: every 5 yd from 15 to 45 yd toward the shore, the first dry one.
    {
        std::vector<Vec3> const steps = ShoreSteps(EastDock, EastShore);
        bool spaced = steps.size() == 7;
        for (std::size_t k = 0; spaced && k < steps.size(); ++k)
            spaced = std::fabs(Dist2d(EastDock, steps[k]) - (ShoreJumpMin + ShoreJumpStep * float(k))) < 0.01f &&
                     steps[k].z == EastDock.z && Ahead(EastDock, EastShore, steps[k]);
        Check(spaced, "shore: seven steps, 15 to 45 yd by 5, straight toward the lane's shore, at the deck's height");
        std::vector<Vec3> const onTop = ShoreSteps(EastShore, EastShore);
        Check(onTop.size() == 7 && Near(onTop[0], Off(EastShore, -ShoreJumpMin, 0.0f, 0.0f), 0.01f) &&
                  Near(onTop[6], Off(EastShore, -ShoreJumpMax, 0.0f, 0.0f), 0.01f),
              "shore: standing on the shore point it steps toward lower x, where the land is");
        Check(DryGround(6.0f, 0.0f) && DryGround(6.0f, UnknownHeight) && DryGround(-3.0f, -5.0f),
              "shore: ground above the water, or with no water there, is dry");
        Check(!DryGround(-2.0f, 0.0f) && !DryGround(0.0f, 0.0f) && !DryGround(UnknownHeight, UnknownHeight) &&
                  !DryGround(UnknownHeight, -200000.0f) && !DryGround(-200000.0f, UnknownHeight),
              "shore: the sea floor, ground level with the water and no ground at all are not");
    }

    // Boarding: a driver's demolisher, a crew's cannon, never one a real player of the bot's side holds or stands at.
    {
        Snapshot s = Match(15);
        std::uint64_t const driver = Ranked(s, 0);
        std::uint64_t const crew = Defender(s, 0);
        Order const demolisher = BoardOrder(Role::Driver, 0);
        Order const cannon = BoardOrder(Role::Crew, 8);
        Check(BoardSeat(demolisher) == Seat::Demolisher && BoardSeat(cannon) == Seat::Cannon &&
                  BoardSeat(BoardOrder(Role::Escort, 0)) == Seat::None &&
                  BoardSeat(BoardOrder(Role::Hunter, 8)) == Seat::None,
              "board: a driver enters a demolisher, a crew a cannon, nobody else anything");
        Check(Boardable(s, driver, demolisher) && Boardable(s, crew, cannon), "board: free vehicles can be boarded");
        s.demolishers[0].occupant = 77;
        Check(!Boardable(s, driver, demolisher), "board: not a demolisher someone sits in");
        s.demolishers[0].occupant = 0;
        s.demolishers[0].selectable = false;
        Check(!Boardable(s, driver, demolisher), "board: not an unselectable demolisher");
        s.demolishers[0].selectable = true;
        s.demolishers[0].alive = false;
        Check(!Boardable(s, driver, demolisher), "board: not a dead one");
        s.demolishers[0].alive = true;
        s.demolishers[0].present = false;
        Check(!Boardable(s, driver, demolisher), "board: not one that is gone");
        s.demolishers[0].present = true;
        s.members.push_back(RealPlayer(900, Side::Alliance, Off(DemolisherSpawn(0), 9.0f, 0.0f, 0.0f)));
        Check(!Boardable(s, driver, demolisher), "board: not a demolisher a real attacker stands 9 yd from (RF 2)");
        Find(s, 900).alive = false;
        Check(Boardable(s, driver, demolisher), "board: a dead real player reserves nothing");
        Find(s, 900).alive = true;
        Find(s, 900).pos = Off(DemolisherSpawn(0), 11.0f, 0.0f, 0.0f);
        s.members.push_back(RealPlayer(901, Side::Horde, Off(DemolisherSpawn(0), 2.0f, 0.0f, 0.0f)));
        Check(Boardable(s, driver, demolisher), "board: 11 yd off, or a real player of the other side, reserves none");
        s.members.push_back(RealPlayer(902, Side::Horde, Off(CannonPos(8), 0.0f, 9.5f, 0.0f)));
        Check(!Boardable(s, crew, cannon), "board: not a cannon a real defender stands at");
        Find(s, 902).pos = Off(CannonPos(8), 0.0f, 10.5f, 0.0f);
        s.cannons[8].occupant = 902;
        s.cannons[8].occupantReal = true;
        Check(!Boardable(s, crew, cannon), "board: not a cannon a real player sits in");
        s.cannons[8].occupant = 0;
        s.cannons[8].occupantReal = false;
        Check(Boardable(s, crew, cannon), "board: the cannon is free again once he leaves it and walks off");
        Check(!Boardable(s, crew, BoardOrder(Role::Crew, 10)) && !Boardable(s, crew, BoardOrder(Role::Crew, -1)) &&
                  !Boardable(s, driver, BoardOrder(Role::Driver, 8)) &&
                  !Boardable(s, driver, BoardOrder(Role::Escort, 0)) && !Boardable(s, 4242, demolisher),
              "board: no slot out of range, no other role and no bot missing from the snapshot");
    }

    // The hunters' path check: refused prey is left alone, and the check runs again as the prey moves.
    {
        HuntCheck c;
        Vec3 const p = StandOff(Gate::Green);
        Check(HuntCheckDue(c, 1004, p, 1000), "hunt: a path check that never ran is due");
        c.done = true;
        c.target = 1004;
        c.spot = p;
        c.atMs = 1000;
        Check(!HuntCheckDue(c, 1004, p, 2999), "hunt: it holds 2 s while the prey stands");
        Check(HuntCheckDue(c, 1004, p, 3000), "hunt: after 2 s it runs again");
        Check(HuntCheckDue(c, 1005, p, 1100), "hunt: another prey is checked at once");
        Check(!HuntCheckDue(c, 1004, Off(p, 4.0f, 0.0f, 0.0f), 1999),
              "hunt: a moving prey is checked at most once a second");
        Check(HuntCheckDue(c, 1004, Off(p, 4.0f, 0.0f, 0.0f), 2000) &&
                  !HuntCheckDue(c, 1004, Off(p, 2.9f, 0.0f, 0.0f), 2000),
              "hunt: once it moved 3 yd and a second passed it is checked again");
        c.atMs = 0xFFFFFF00u;
        Check(!HuntCheckDue(c, 1004, p, 0x00000100u) && HuntCheckDue(c, 1004, p, 0x00000800u),
              "hunt: the clock may wrap");
        c.atMs = 0xFFFFFC00u;
        Check(!HuntCheckDue(c, 1004, p, 0xFFFFFE00u),
              "hunt: half a second after a check made 1 s before the wrap, it is not due");

        Order hunt;
        hunt.act = Act::Hunt;
        hunt.role = Role::Hunter;
        hunt.target = 1004;
        HuntCheck fresh;
        Check(HuntHolds(hunt, fresh), "hunt: a hunt holds before its path is checked");
        c.crossed = -1;
        Check(HuntHolds(hunt, c), "hunt: and while its path is clear");
        c.crossed = int(Gate::Green);
        Check(!HuntHolds(hunt, c), "hunt: a prey behind an intact gate on the path is refused: other attacks run");
        hunt.target = 1005;
        Check(HuntHolds(hunt, c), "hunt: a refusal is for that prey only");
        hunt.target = 0;
        Order walk = Walking(Role::Hunter, p);
        Check(!HuntHolds(hunt, fresh) && !HuntHolds(walk, fresh), "hunt: no prey or no Hunt, no hunt");

        Check(NextHuntStep(int(Gate::Green), 5.0f, true) == HuntStep::Refuse &&
                  NextHuntStep(int(Gate::Blue), 40.0f, false) == HuntStep::Refuse,
              "hunt: a crossed path refuses near or far, in sight or not");
        Check(NextHuntStep(-1, 25.1f, true) == HuntStep::Close && NextHuntStep(-1, 10.0f, false) == HuntStep::Close,
              "hunt: beyond 25 yd or out of sight the hunter closes in");
        Check(NextHuntStep(-1, 25.0f, true) == HuntStep::Strike && NextHuntStep(-1, 3.0f, true) == HuntStep::Strike,
              "hunt: within 25 yd and in sight it attacks");
    }

    // The crews' fallback (spec 4.5): the densest group of attackers on foot in the band, then any attacker.
    {
        Snapshot s = Match(15);
        Vec3 const gun = CannonPos(0);
        auto place = [&](std::uint64_t guid, float dx, float dy)
        {
            Find(s, guid).pos = Off(gun, dx, dy, -13.0f);
            return guid;
        };
        Check(CrewTargets(s, gun).empty(), "crew: nobody in the band, no target (the stock one stays)");
        std::uint64_t const loner = place(2, 30.0f, 0.0f);
        std::uint64_t const g1 = place(3, 50.0f, 0.0f);
        std::uint64_t const g2 = place(4, 53.0f, 0.0f);
        std::uint64_t const g3 = place(6, 50.0f, 4.0f);
        place(7, 5.0f, 0.0f);   // inside the 10 yd minimum
        place(8, 75.0f, 0.0f);  // beyond 70 yd
        Find(s, place(9, 40.0f, 0.0f)).alive = false;
        std::uint64_t const rider = place(11, 35.0f, 10.0f);
        Find(s, rider).seat = Seat::Demolisher;
        Find(s, rider).slot = 0;
        s.members.push_back(RealPlayer(900, Side::Alliance, Off(gun, 60.0f, -20.0f, -13.0f)));
        Find(s, 101).pos = Off(gun, 30.0f, 2.0f, -13.0f);  // a defender
        std::vector<std::uint64_t> const t = CrewTargets(s, gun);
        Check(t.size() == 6 && t[0] == g1 && t[1] == g3 && t[2] == g2,
              "crew: the group of three first, nearest first within it");
        Check(t.size() == 6 && t[3] == loner && t[4] == 900, "crew: then lone attackers on foot, real ones too");
        Check(t.size() == 6 && t[5] == rider, "crew: then any attacker, here one aboard a demolisher");
        // Only the living on foot make a group: a rider or a body beside the loner does not.
        Find(s, rider).pos = Off(gun, 31.0f, 1.0f, -13.0f);
        Find(s, 9).pos = Off(gun, 30.0f, 1.0f, -13.0f);
        std::vector<std::uint64_t> const u = CrewTargets(s, gun);
        Check(u.size() == 6 && u[3] == loner && u[5] == rider, "crew: riders and the dead make no group");
        // Equal groups: the nearer first, then the lower guid.
        place(12, 30.0f, 0.0f);
        std::vector<std::uint64_t> const v = CrewTargets(s, gun);
        Check(v.size() == 7 && v[3] == loner && v[4] == 12 && v[5] == 900,
              "crew: two at one spot make a pair, after the three; between them the lower guid");
        Find(s, loner).pos = Off(gun, 31.0f, 0.0f, -13.0f);
        std::vector<std::uint64_t> const w = CrewTargets(s, gun);
        Check(w.size() == 7 && w[3] == 12 && w[4] == loner, "crew: else the nearer one");
    }
}

// Playerbots.SotaTactics as PlayerbotAIConfig reads it: ConfigMgr's boolean words in any case, any other value off
// (AGENTS.md: an invalid value means off). A missing key reads "1", the compiled default.
void TestSwitch()
{
    for (char const* on : {"1", "y", "Y", "yes", "YES", "on", "On", "true", "True"})
        Check(TacticsOn(on), "switch: a true word switches SotA tactics on");
    for (char const* off : {"0", "n", "N", "no", "off", "OFF", "false", "False"})
        Check(!TacticsOn(off), "switch: a false word switches SotA tactics off");
    for (char const* invalid : {"", "2", "01", "disabled", "enabled", "yes please", " 1", "1 ", "ture"})
        Check(!TacticsOn(invalid), "switch: an unrecognised value switches SotA tactics off");
}

// PM ruling R-d (2026-12-21, amended by review round 1, I-1): a bot whose master is a real player in the match
// (Sota::Led) follows him. It takes no role and is never ranked; an attacker first does its boat work until it is
// ashore, and a seated one leaves the seat (M-5). Leading comes from the master, not the group: in a battleground the
// core puts a whole side in one raid, so a random bot in that raid with no human master keeps its order
// (SotaWorld::ReadMember reports the master; a CMake guard pins that it reads no group).
void TestLed()
{
    // His bot follows him with no order, and the rest are ranked as if it were not there.
    {
        Snapshot s = Match(15);
        s.members.push_back(RealPlayer(900, Side::Alliance, EastDock));
        std::uint64_t const his = Ranked(s, 0);
        std::uint64_t const fifth = Ranked(s, 4);
        Check(Of(s, his).act == Act::Board, "led: fixture: rank 0 boards its demolisher");
        Check(Of(s, fifth).role != Role::Driver, "led: fixture: rank 4 does not drive");
        Find(s, his).master = 900;
        Order const o = Of(s, his);
        Check(o.act == Act::None && o.role == Role::None, "led: a bot whose master is the owner gets no order");
        Check(o.follow, "led: a bot whose master is the owner follows him");
        std::vector<std::uint64_t> const ranks = Rank(s, Side::Alliance, true);
        Check(std::find(ranks.begin(), ranks.end(), his) == ranks.end(), "led: his bot is never ranked");
        Check(Of(s, fifth).role == Role::Driver, "led: with his bot out of the ranks, old rank 4 drives");
        Keep keep;
        Check(Steady(s, his, o, keep, 1000).follow, "led: Steady keeps the follow");
        // Review round 1, M-5: a seat keeps its bot in combat, and the follow trigger waits for combat to end.
        SeatIn(s, his, 2);
        Order const seated = Of(s, his);
        Check(seated.act == Act::Leave && !seated.follow, "led: seated in a demolisher, his bot leaves the seat first");
        Check(Plan(s, his, Side::Horde).swap, "led: a change of attackers still clears his bot's state");
    }
    // The same on defence; a dead bot of his neither follows nor gets an order.
    {
        Snapshot s = Match(15);
        s.members.push_back(RealPlayer(901, Side::Horde, DefenderSpawn));
        std::uint64_t const his = Defender(s, 4);
        Check(Def(s, his).role == Role::Hunter, "led: fixture: defender rank 4 hunts");
        Find(s, his).master = 901;
        Order const o = Def(s, his);
        Check(o.act == Act::None && o.role == Role::None && o.follow, "led: his defending bot follows him, no order");
        std::vector<std::uint64_t> const ranks = Rank(s, Side::Horde, false);
        Check(std::find(ranks.begin(), ranks.end(), his) == ranks.end(), "led: his defending bot is never ranked");
        s.phase = Phase::Warmup;
        Order const warm = Def(s, his);
        Check(warm.act == Act::None && warm.follow, "led: in warmup his defending bot follows him and takes no post");
        s.phase = Phase::Live;
        Member& d = Find(s, his);
        d.seat = Seat::Cannon;
        d.slot = 3;
        d.pos = s.cannons[3].pos;
        s.cannons[3].occupant = his;
        Order const gun = Def(s, his);
        Check(gun.act == Act::Leave && !gun.follow, "led: at a cannon, his defending bot leaves the gun to follow him");
        d.seat = Seat::None;
        d.slot = -1;
        s.cannons[3].occupant = 0;
        Find(s, his).alive = false;
        Check(Def(s, his).act == Act::None && !Def(s, his).follow, "led: a dead bot of his neither follows nor acts");
    }
    // A random bot on his side, in the battleground raid with him but with no human master, plays its role.
    {
        Snapshot s = Match(15);
        s.members.push_back(RealPlayer(900, Side::Alliance, EastDock));
        s.members.push_back(RealPlayer(901, Side::Horde, DefenderSpawn));
        Order const a = Of(s, Ranked(s, 0));
        Check(a.act == Act::Board && !a.follow, "led: a random attacker beside him with no human master gets its order");
        Order const d = Def(s, Defender(s, 0));
        Check(d.role == Role::Crew && !d.follow, "led: a random defender beside him with no human master gets its role");
    }
    // Review round 1, M-2: a bot whose master is not in this match (he left it or logged out) plays its role; the
    // snapshot holds only the players on the battleground's map.
    {
        Snapshot s = Match(15);
        std::uint64_t const his = Ranked(s, 0);
        Find(s, his).master = 900;
        Order const away = Of(s, his);
        Check(away.act == Act::Board && !away.follow, "led: a bot whose master is not in the match gets its order");
        std::vector<std::uint64_t> const ranks = Rank(s, Side::Alliance, true);
        Check(!ranks.empty() && ranks[0] == his, "led: a bot whose master is not in the match keeps its rank");
        s.members.push_back(RealPlayer(900, Side::Alliance, EastDock));
        Order const back = Of(s, his);
        Check(back.act == Act::None && back.follow, "led: once its master is in the match it follows him again");
    }
    // Review round 1, I-1 (R-d amended): his attacking bot does its boat work until it is ashore, then follows him. The
    // core seats joining attackers on alternate boats, about 1810 yd apart at the start.
    {
        Snapshot s = Match(15);
        s.phase = Phase::Warmup;
        s.liveMs = 0;
        s.boats[0].pos = EastBoatDrop;
        s.boats[0].phase = BoatPhase::Sailing;
        s.boats[1].pos = WestBoatDrop;
        s.boats[1].phase = BoatPhase::Sailing;
        s.members.push_back(RealPlayer(900, Side::Alliance, EastBoatDrop));
        s.members.back().boat = 0;
        std::uint64_t const his = Ranked(s, 3);
        Member& m = Find(s, his);
        m.master = 900;
        m.boat = 1;
        m.pos = WestBoatDrop;
        Order o = Of(s, his);
        Check(o.act == Act::Ride && o.lane == Lane::West && !o.follow,
              "led: in warmup on the other boat his bot rides its own boat, not after him");
        Check(KeepsAboard(true, true, o.act, 193183, 5.0f, false), "led: and the boat hold (R11) keeps it aboard");
        m.boat = -1;
        m.pos.x += 5.0f;
        o = Of(s, his);
        Check(o.act == Act::BoardBoat && o.slot == 1 && !o.follow,
              "led: in warmup off its boat his bot boards it again instead of swimming to him");
        s.phase = Phase::Live;
        s.liveMs = 2000;
        s.boats[1].pos = WestDock;
        s.boats[1].phase = BoatPhase::Docked;
        m.boat = 1;
        m.pos = WestDock;
        o = Of(s, his);
        Check(o.act == Act::JumpAshore && Exact(o.dest, WestShore) && !o.follow,
              "led: docked on the other boat his bot jumps ashore on its own side");
        m.boat = -1;
        m.pos = Vec3{2000.0f, 600.0f, 0.0f};
        s.liveMs = 3000;
        o = Of(s, his);
        Check(o.act == Act::None && !o.follow, "led: at sea before 5 s his bot neither swims after him nor acts");
        s.liveMs = 6000;
        o = Of(s, his);
        Check(o.act == Act::TeleportAshore && !o.follow, "led: still at sea after 5 s his bot is teleported ashore (R9)");
        std::vector<std::uint64_t> const ranks = Rank(s, Side::Alliance, true);
        Check(std::find(ranks.begin(), ranks.end(), his) == ranks.end(), "led: at sea his bot is still never ranked");
        m.pos = WestShore;
        s.liveMs = 20000;
        // Review round 2, N1: while he is still aboard (his boat at sea or docked) or in the water, his bot ashore holds
        // on the beach: following him would walk it into the sea, where R9 teleports it back ashore, again and again.
        Member& him = Find(s, 900);
        o = Of(s, his);
        Check(o.act == Act::None && !o.follow, "led: ashore while he is still aboard at sea, his bot holds on the beach");
        him.pos = EastDock;
        s.boats[0].pos = EastDock;
        s.boats[0].phase = BoatPhase::Docked;
        o = Of(s, his);
        Check(o.act == Act::None && !o.follow, "led: ashore while he is still on a docked boat, his bot holds");
        him.boat = -1;
        him.pos = Vec3{2000.0f, -600.0f, 0.0f};
        o = Of(s, his);
        Check(o.act == Act::None && !o.follow, "led: ashore while he is in the water, his bot holds");
        // Review round 3: the hold is bounded, through the warmup and 60 s into the round; a master who never lands is
        // then followed as usual.
        s.liveMs = 59999;
        o = Of(s, his);
        Check(o.act == Act::None && !o.follow, "led: just under 60 s into the round his bot still holds ashore");
        s.liveMs = 60000;
        o = Of(s, his);
        Check(o.act == Act::None && o.follow, "led: 60 s into the round his bot follows a master still in the water");
        him.boat = 0;
        him.pos = EastBoatDrop;
        o = Of(s, his);
        Check(o.act == Act::None && o.follow, "led: 60 s into the round his bot follows a master still aboard");
        him.boat = -1;
        s.liveMs = 20000;
        him.pos = EastShore;
        o = Of(s, his);
        Check(o.act == Act::None && o.role == Role::None && o.follow, "led: ashore with him ashore, his bot follows him");
    }
    // I-1: on his own boat his bot rides and lands with him.
    {
        Snapshot s = Match(15);
        s.phase = Phase::Warmup;
        s.liveMs = 0;
        s.boats[0].pos = EastBoatDrop;
        s.boats[0].phase = BoatPhase::Sailing;
        s.members.push_back(RealPlayer(900, Side::Alliance, EastBoatDrop));
        s.members.back().boat = 0;
        std::uint64_t const his = Ranked(s, 3);
        Member& m = Find(s, his);
        m.master = 900;
        m.boat = 0;
        m.pos = EastBoatDrop;
        Order const ride = Of(s, his);
        Check(ride.act == Act::Ride && ride.lane == Lane::East && !ride.follow, "led: on his boat his bot rides with him");
        s.phase = Phase::Live;
        s.liveMs = 2000;
        s.boats[0].pos = EastDock;
        s.boats[0].phase = BoatPhase::Docked;
        m.pos = EastDock;
        Find(s, 900).pos = EastDock;
        Order const jump = Of(s, his);
        Check(jump.act == Act::JumpAshore && Exact(jump.dest, EastShore) && !jump.follow,
              "led: docked with him his bot jumps ashore to his shore");
    }
    // A bot commanded to stay or follow keeps today's exemption: no order, and its own command, not a SotA follow.
    {
        Snapshot s = Match(15);
        s.members.push_back(RealPlayer(900, Side::Alliance, EastDock));
        std::uint64_t const told = Ranked(s, 0);
        Find(s, told).commanded = true;
        Order const o = Of(s, told);
        Check(o.act == Act::None && !o.follow, "led: a commanded bot gets no order and keeps its own stay or follow");
        Find(s, told).master = 900;
        Order const both = Of(s, told);
        Check(both.act == Act::None && !both.follow, "led: a stay or follow command wins over following his master");
        Find(s, told).boat = 0;
        Find(s, told).pos = EastBoatDrop;
        s.phase = Phase::Warmup;
        Order const aboard = Of(s, told);
        Check(aboard.act == Act::None && !aboard.follow, "led: a commanded bot of his gets no boat work either");
    }
}
