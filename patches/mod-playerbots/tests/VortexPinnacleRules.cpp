// Patch 0101: the pure rules of The Vortex Pinnacle's bot strategy, compiled from the applied module's
// VORTEXPINNACLERules.h. Every failing check prints; the run fails if any did.
#include "VORTEXPINNACLERules.h"

#include <cmath>
#include <cstdint>
#include <iostream>
#include <string_view>
#include <vector>

namespace
{
int failures = 0;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "vortex pinnacle rules regression: " << what << "\n";
    ++failures;
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }
bool same(VortexPinnacleRules::Point a, VortexPinnacleRules::Point b)
{
    return same(a.x, b.x) && same(a.y, b.y) && same(a.z, b.z);
}

using namespace VortexPinnacleRules;

constexpr float DEGREE = 3.14159265f / 180.0f;

Point At(Point from, float bearingDegrees, float distance)
{
    return {from.x + std::cos(bearingDegrees * DEGREE) * distance,
            from.y + std::sin(bearingDegrees * DEGREE) * distance, from.z};
}

Hazards Only(Zone zone)
{
    Hazards hazards;
    hazards.zones.push_back(zone);
    return hazards;
}

// Ertan's spawn, and the eight points his vortices close to at Storm's Edge (mod-leeroy's ErtansVortexMiddlePoints),
// each 5 yd from him; the circle points they leave from (ErtansVortexPoints), about 25 yd out.
constexpr Point ERTAN = {-719.587f, 4.32986f, 635.756f};
constexpr Point MIDDLE[8] = {{-724.3819f, 2.915083f, 635.6728f},   {-724.0161f, 6.648534f, 635.6728f},
                             {-721.1381f, 9.082433f, 635.6728f},   {-716.7177f, 8.423817f, 635.6728f},
                             {-714.6548f, 5.146466f, 635.6728f},   {-715.2417f, 1.857746f, 635.6728f},
                             {-718.2345f, -0.4830246f, 635.6728f}, {-721.9816f, -0.05864143f, 635.6728f}};
constexpr Point CIRCLE[8] = {{-744.889f, 3.98611f, 635.6728f},  {-737.552f, 21.592f, 635.6728f},
                             {-719.802f, 28.8351f, 635.6728f},  {-702.144f, 21.9878f, 635.6728f},
                             {-694.911f, 4.16493f, 635.6728f},  {-702.212f, -13.6806f, 635.6728f},
                             {-719.934f, -20.9497f, 635.6728f}, {-737.649f, -13.5347f, 635.6728f}};

// R1 while Storm's Edge runs: the vortices (each a sweep 1 s ahead toward its middle point, at 3 yd/s), the knockback
// ring round Ertan and the 25 yd keep-in. `part` is how far along its way in each vortex is.
Hazards StormsEdge(float part)
{
    Hazards hazards;
    float const keepOut = KeepOut(3.0f, VORTEX_FALLBACK);
    for (int i = 0; i < 8; ++i)
    {
        Point const now{CIRCLE[i].x + (MIDDLE[i].x - CIRCLE[i].x) * part,
                        CIRCLE[i].y + (MIDDLE[i].y - CIRCLE[i].y) * part, CIRCLE[i].z};
        float const left = std::hypot(MIDDLE[i].x - now.x, MIDDLE[i].y - now.y);
        int32_t const msLeft = static_cast<int32_t>(left / 3.0f * 1000.0f);
        hazards.zones.push_back(Sweep(now, Ahead(now, MIDDLE[i], msLeft, VORTEX_LEAD_MS), keepOut, 0));
    }
    hazards.zones.push_back(KnockbackZone(ERTAN, 5.0f));
    hazards.rings.push_back(ErtanRing(ERTAN, 25.0f));
    return hazards;
}

// Whether some spot on the rings 6 to 24 yd round Ertan, every 2 degrees, is clear.
bool SomeClearSpot(Hazards const& hazards)
{
    for (float ring = 6.5f; ring < 24.0f; ring += 0.5f)
        for (float bearing = 0.0f; bearing < 360.0f; bearing += 2.0f)
            if (ClearOf(hazards, At(ERTAN, bearing, ring)))
                return true;
    return false;
}
}  // namespace

int main()
{
    // The ids mod-leeroy's scripts use (map 657, the boss states in its instance script).
    check(VP_MAP_ID == 657 && DATA_VP_ERTAN == 0 && DATA_VP_ALTAIRUS == 1 && DATA_VP_ASAAD == 2, "the ids");
    check(VP_GALE_SPAWN_A == 5404055 && VP_GALE_SPAWN_B == 5404056, "the gales' spawn ids, under which they publish");

    // Keep-outs and keep-ins: a radius read at run time, or its fallback, and a yard.
    check(same(KeepOut(3.0f, VORTEX_FALLBACK), 4.0f) && same(KeepOut(0.0f, VORTEX_FALLBACK), 4.0f),
          "86292's 3 yd and a yard, the fallback 3 yd (entry 1)");
    check(same(KeepOut(5.0f, 3.0f), 6.0f), "the spell's own radius wins over the fallback");
    check(same(PlausibleRadius(50000.0f, GALE_SEARCH), 0.0f), "a radius past its rule's ceiling is none");
    check(same(PlausibleRadius(17.0f, GALE_SEARCH), 17.0f), "one under it stands");
    check(same(PlausibleRadius(GALE_SEARCH, GALE_SEARCH), GALE_SEARCH), "and so does one at it");
    check(
        same(KeepIn(25.0f, STORMS_EDGE_RANGE_FALLBACK), 24.0f) && same(KeepIn(0.0f, STORMS_EDGE_RANGE_FALLBACK), 24.0f),
        "a keep-in is its radius less a yard, the fallback 25 yd");
    check(same(Margin(true, 0.4f), 0.9f) && same(Margin(false, 0.4f), KEEP_OUT_MARGIN), "the size margin");
    check(same(ConeArc(0, 120.0f), 120.0f) && same(ConeArc(90, 120.0f), 90.0f),
          "a cone's arc is its spell_cone row's, else the converted data's 120 degrees");

    // Entry 6: a moving vortex's keep-out reaches where its spline puts it 1 s ahead.
    check(VORTEX_LEAD_MS == 1000, "the lead is 1 s");
    Point const vortex{0.0f, 0.0f, 0.0f};
    Point const ahead = Ahead(vortex, {20.0f, 0.0f, 0.0f}, 6667, VORTEX_LEAD_MS);
    check(same(ahead, {3.0f, 0.0f, 0.0f}), "entry 6: 20 yd in 6.667 s is 3 yd in the next second");
    check(same(Ahead(vortex, {2.0f, 0.0f, 0.0f}, 500, VORTEX_LEAD_MS), {2.0f, 0.0f, 0.0f}),
          "entry 6: a move that ends within the second ends at its end");
    check(same(Ahead(vortex, {2.0f, 0.0f, 0.0f}, 0, VORTEX_LEAD_MS), {2.0f, 0.0f, 0.0f}), "no time left: its end");
    float const vortexKeepOut = KeepOut(3.0f, VORTEX_FALLBACK);
    Point const standing{6.5f, 0.0f, 0.0f};
    check(!InZone(standing, Round(vortex, vortexKeepOut, false, 0)),
          "entry 6: a bot 6.5 yd ahead of the vortex is not yet inside its 4 yd");
    check(InZone(standing, Sweep(vortex, ahead, vortexKeepOut, 0)),
          "entry 6: but it stands where the vortex sweeps in the next second, so it steps aside now");
    check(!InZone({-4.5f, 0.0f, 0.0f}, Sweep(vortex, ahead, vortexKeepOut, 0)), "entry 6: the lead is ahead only");
    check(!InZone({1.5f, 4.5f, 0.0f}, Sweep(vortex, ahead, vortexKeepOut, 0)) &&
              InZone({1.5f, 3.5f, 0.0f}, Sweep(vortex, ahead, vortexKeepOut, 0)),
          "entry 6: beside the sweep, its 4 yd");
    float away = 0.0f;
    check(
        AwayFrom(Only(Sweep(vortex, ahead, vortexKeepOut, 0)), {2.0f, 1.0f, 0.0f}, away) && same(away, 90.0f * DEGREE),
        "entry 6: out of a sweep, square off its line");

    // R1: within 25 yd of Ertan, measured flat as our 86284 script measures it.
    Ring const ring = ErtanRing(ERTAN, 25.0f);
    check(same(ring.keepIn, 24.0f) && ring.ground, "R1: 86284's 25 yd less a yard, flat");
    check(!OutsideRing(At(ERTAN, 30.0f, 23.5f), ring) && OutsideRing(At(ERTAN, 30.0f, 24.5f), ring),
          "R1: 23.5 yd out is inside, 24.5 yd is not");
    Point high = At(ERTAN, 30.0f, 23.5f);
    high.z += 10.0f;
    check(!OutsideRing(high, ring), "R1: flat: 10 yd above at 23.5 yd is still inside");
    Zone const knockback = KnockbackZone(ERTAN, 5.0f);
    check(same(knockback.keepOut, 6.0f), "R1: 86311's 5 yd knockback and a yard");
    check(InZone(At(ERTAN, 0.0f, 5.5f), knockback) && !InZone(At(ERTAN, 0.0f, 6.5f), knockback),
          "R1: 5.5 yd from him is in the ring, 6.5 yd is not");
    EdgeMemory edge;
    check(!StormsEdgeHolds(edge, false, false, 1000), "R1: no ring before 86329");
    check(StormsEdgeHolds(edge, true, false, 2000), "R1: the ring from 86329");
    check(StormsEdgeHolds(edge, false, false, 3900), "R1: and on while 86310 is still to come, 1.9 s after 86329");
    check(StormsEdgeHolds(edge, false, true, 3950), "R1: and while 86310 is on him");
    check(!StormsEdgeHolds(edge, false, false, 4000), "R1: and gone once 86310 has come and gone");
    StormsEdgeHolds(edge, true, false, 10000);
    // A 30% cast slow makes his Lightning Bolt 1.95 s, and the last scan that saw 86329 can be half a second old.
    check(StormsEdgeHolds(edge, false, false, 12450), "R1: and on behind a slowed Lightning Bolt, 2.45 s after 86329");
    check(!StormsEdgeHolds(edge, false, false, 13000), "R1: a 86310 that never comes frees the ring 3 s after 86329");

    // R1ContractedRegionIsNotEmpty (entry 2): with the vortices at their middle points, a spot clear of all of them,
    // outside the knockback ring and inside 25 yd exists, and a bot on Ertan finds a step to it.
    Hazards contracted;
    for (Point const& middle : MIDDLE)
        contracted.zones.push_back(Round(middle, vortexKeepOut, false, 0));
    contracted.zones.push_back(knockback);
    contracted.rings.push_back(ring);
    check(ClearOf(contracted, At(ERTAN, 0.0f, 15.0f)) && ClearOf(contracted, At(ERTAN, 180.0f, 20.0f)),
          "R1ContractedRegionIsNotEmpty: 15 and 20 yd out are clear of every hazard");
    check(!ClearOf(contracted, ERTAN), "R1: Ertan's own spot is not");
    check(AwayFrom(contracted, At(ERTAN, 40.0f, 2.0f), away) &&
              NearestClear(StepSpots(At(ERTAN, 40.0f, 2.0f), away), contracted) >= 0,
          "R1ContractedRegionIsNotEmpty: a bot on Ertan has a clear step");
    // And on the way in, with each vortex sweeping a second ahead (entry 6), at every stage.
    for (float part : {0.0f, 0.25f, 0.5f, 0.75f, 0.9f, 1.0f})
        check(SomeClearSpot(StormsEdge(part)),
              "R1ContractedRegionIsNotEmpty: a clear spot at every stage of the way in");

    // R2 (entry 7): inside Safe Area by the enemy aura's measure, 3D from the stalker, the member's size counted.
    check(same(SafeAreaKeepIn(50.0f, 0.4f), 49.4f) && same(SafeAreaKeepIn(0.0f, 0.4f), 49.4f),
          "R2: 88350's 50 yd less a yard, plus the member's size");
    Point const stalker{0.0f, 0.0f, 10.0f};
    Ring const safeArea = SafeAreaRing(stalker, 50.0f, 0.4f);
    check(!safeArea.ground, "R2: 3D");
    check(!OutsideRing({48.0f, 0.0f, 0.0f}, safeArea) && OutsideRing({48.5f, 0.0f, 0.0f}, safeArea),
          "R2: the stalker 10 yd up: 48 yd out on the floor is inside (49.03), 48.5 yd is not (49.52)");
    // R2 (entry 3): no member but the breath's target in 88308's cone, from its cast start.
    check(BreathHolds(false) && !BreathHolds(true), "R2: everyone but the breath's target keeps out of it");
    Point const altairus{0.0f, 0.0f, 0.0f};
    Cone const breath = BreathCone(altairus, {10.0f, 0.0f, 0.0f}, ConeArc(0, BREATH_ARC_FALLBACK),
                                   KeepOut(0.0f, BREATH_REACH_FALLBACK, Margin(true, 0.4f)));
    check(same(breath.reach, 80.9f) && same(breath.facing, 0.0f), "R2: 80 yd and the size margin, at its target");
    check(InCone(breath, At(altairus, 50.0f, 30.0f)) && !InCone(breath, At(altairus, 70.0f, 30.0f)),
          "R2: 50 degrees off its line is in the 120 degree cone, 70 is not");
    check(InCone(breath, At(altairus, 180.0f, 2.5f)) && !InCone(breath, At(altairus, 0.0f, 81.5f)),
          "R2: within 3 yd of him it hits behind too; beyond its reach it does not");

    // R3: from the Unstable Grounding Field until Supremacy ends, everyone inside the trio's triangle, flat.
    check(!SupremacyWindow(false, false) && SupremacyWindow(true, false) && SupremacyWindow(false, true),
          "R3: the field alive, or Supremacy (86930) on Asaad");
    Triangle const triangle = StormTriangle({0.0f, 0.0f, 0.0f}, {30.0f, 0.0f, 0.0f}, {0.0f, 30.0f, 0.0f});
    Triangle const turned = StormTriangle({0.0f, 0.0f, 0.0f}, {0.0f, 30.0f, 0.0f}, {30.0f, 0.0f, 0.0f});
    check(same(triangle.margin, KEEP_IN_MARGIN), "R3: a yard inside every edge");
    check(!OutsideTriangle({5.0f, 5.0f, 0.0f}, triangle) && !OutsideTriangle({5.0f, 5.0f, 0.0f}, turned),
          "R3: 5 yd inside is inside, whichever way round the corners come");
    check(OutsideTriangle({0.5f, 10.0f, 0.0f}, triangle) && OutsideTriangle({-1.0f, 10.0f, 0.0f}, turned),
          "R3: half a yard inside an edge, or beyond it, is not");
    check(!OutsideTriangle({5.0f, 5.0f, 40.0f}, triangle), "R3: flat, as the damage's TriangleBoundary is");
    check(same(Centroid(triangle), {10.0f, 10.0f, 0.0f}), "R3: the step goes to its middle");
    Hazards outside;
    outside.triangles.push_back(triangle);
    check(AwayFrom(outside, {-5.0f, 10.0f, 0.0f}, away) && same(away, 0.0f),
          "R3: outside the triangle, the way is toward its middle");
    check(StarFirst(true, true, false) && !StarFirst(false, true, false) && !StarFirst(true, false, false) &&
              !StarFirst(true, true, true),
          "R3: a living Skyfall Star is a ranged member's first target");

    // R4: non-tanks keep out of Chilling Blast while the dragon casts it; the tank drags it out of its Healing Well.
    check(BlastHolds(false, true) && !BlastHolds(true, true) && !BlastHolds(false, false),
          "R4: who keeps out, and when");
    check(same(WellKeepOut(8.0f, 2.0f), 10.5f) && same(WellKeepOut(0.0f, 2.0f), 10.5f),
          "R4: 88201's 8 yd, the dragon's size and half a yard");
    check(NeedsDrag(true, 9.0f, 10.5f) && !NeedsDrag(true, 11.0f, 10.5f) && !NeedsDrag(false, 9.0f, 10.5f),
          "R4: only the tank drags, and only while the dragon heals");
    check(same(DragSpot({0.0f, 0.0f, 0.0f}, {4.0f, 0.0f, 0.0f}, 10.5f, 5.0f), {15.5f, 0.0f, 0.0f}),
          "R4: the tank stands its melee range past the well's edge, on its own side");
    check(same(DragSpot({0.0f, 0.0f, 0.0f}, {0.0f, 0.0f, 0.0f}, 10.5f, 5.0f), {15.5f, 0.0f, 0.0f}),
          "R4: a tank on the well's middle picks a way");

    // R5 (entry 4): an unquieted gale's knockback and 2 yd, by its phase.
    check(same(GaleKeepOut(GALE_STRONG, 17.0f, 5.0f), 19.0f) && same(GaleKeepOut(GALE_WEAK, 17.0f, 5.0f), 7.0f) &&
              same(GaleKeepOut(GALE_QUIET, 17.0f, 5.0f), 0.0f),
          "R5: 19 yd strong, 7 yd weak, none quiet");
    check(same(GaleKeepOut(GALE_STRONG, 0.0f, 0.0f), 19.0f) && same(GaleKeepOut(7, 17.0f, 5.0f), 19.0f),
          "R5: the fallbacks, and an unknown phase counts as strong");
    check(!ShootsGale(GALE_QUIET, false) && ShootsGale(GALE_WEAK, false) && ShootsGale(GALE_STRONG, false) &&
              !ShootsGale(GALE_STRONG, true),
          "R5: a gale is hit only while it is not quiet (its 10 s), and not with a shot already on its way");
    check(GaleShotMs(0) == 1500, "R5: an instant holds the others' fire for its flight");
    check(GaleShotMs(3000) == 4500, "R5: a 3 s cast for the cast and the flight");
    std::vector<ShooterCandidate> shooters = {{7, 20.0f, true}, {3, 12.0f, false}, {9, 15.0f, true}, {5, 15.0f, true}};
    check(PickShooter(shooters) == 3, "R5: the nearest ranged member with a shot ready, ties to the lower guid");
    shooters = {{3, 12.0f, false}};
    check(PickShooter(shooters) == -1, "R5: none ready, none picked");
    bool shoot = false;
    for (auto const& shot : GALE_SHOTS)
        shoot = shoot || std::string_view(shot) == "shoot";
    check(shoot, "R5: a wand is the last resort");

    // The common tools, with keep-ins.
    Hazards inside;
    inside.rings.push_back({{0.0f, 0.0f, 0.0f}, 10.0f, true, 0});
    check(ClearOf(inside, {5.0f, 0.0f, 0.0f}) && !ClearOf(inside, {11.0f, 0.0f, 0.0f}), "a ring keeps a bot in");
    check(AwayFrom(inside, {11.0f, 0.0f, 0.0f}, away) && same(away, 180.0f * DEGREE),
          "out of a ring, toward its middle");
    check(!PathClear(inside, {5.0f, 0.0f, 0.0f}, {15.0f, 0.0f, 0.0f}) &&
              PathClear(inside, {15.0f, 0.0f, 0.0f}, {5.0f, 0.0f, 0.0f}),
          "a walk out of a ring is not clear; a walk back in is");
    check(same(NearestEdge({7.0f, 0.0f, 0.0f}, inside).clearance, 3.0f) &&
              same(NearestEdge({12.0f, 0.0f, 0.0f}, inside).clearance, -2.0f),
          "a ring's edge: how far inside");
    check(same(NearestEdge({5.0f, 5.0f, 0.0f}, outside).clearance, 4.0f), "a triangle's edge: past its yard");
    Hazards zone = Only(Round({0.0f, 0.0f, 0.0f}, 6.0f, false, 0));
    check(!PathClear(zone, {-10.0f, 0.5f, 0.0f}, {10.0f, 0.5f, 0.0f}) &&
              PathClear(zone, {1.0f, 0.0f, 0.0f}, {10.0f, 0.0f, 0.0f}),
          "a walk across a keep-out is not clear; one out of it is");
    std::vector<Point> const spots = {{2.0f, 0.0f, 0.0f}, {5.0f, 0.0f, 0.0f}, {3.0f, 0.0f, 0.0f}};
    check(LeastBad({1.0f, 0.0f, 0.0f}, spots, zone) == 1, "hemmed in: the spot farthest from the edge");
    check(same(ReachEnd({20.0f, 0.0f, 0.0f}, {0.0f, 0.0f, 0.0f}, 5.0f), {5.0f, 0.0f, 0.0f}) &&
              same(ReachEnd({3.0f, 0.0f, 0.0f}, {0.0f, 0.0f, 0.0f}, 5.0f), {3.0f, 0.0f, 0.0f}),
          "a reach ends at its range on the line toward the bot, or where the bot stands");

    // The hazard creatures left out of the target list.
    bool vortexLeftOut = false;
    bool galeLeftOut = false;
    for (Excluded const& excluded : EXCLUDED)
    {
        vortexLeftOut = vortexLeftOut || (excluded.entry == NPC_VP_ERTANS_VORTEX && excluded.boss == DATA_VP_ERTAN);
        galeLeftOut = galeLeftOut || (excluded.entry == NPC_VP_HOWLING_GALE && excluded.boss == VP_ALWAYS);
    }
    check(vortexLeftOut && galeLeftOut, "the vortices while Ertan fights, the gales always");

    if (failures)
    {
        std::cerr << "vortex pinnacle rules: " << failures << " failed\n";
        return 1;
    }
    std::cout << "vortex pinnacle rules: ok\n";
    return 0;
}
