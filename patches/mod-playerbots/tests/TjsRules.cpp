// Patch 0097: the pure rules of Temple of the Jade Serpent's bot strategy, compiled from the applied module's
// TJSRules.h.
#include <array>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <vector>

#include "TJSRules.h"

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tjs rules regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }

using namespace TjsRules;

// Mari's spawn, and the ten Hydrolance triggers around the lower pool (pandaria's world data).
constexpr Point MARI{1047.01f, -2560.26f, 174.24f};
// Her combat reach, which mod-leeroy pins (TjsPolicy::MariReach): the pulse starts there (C1, review r1).
constexpr float REACH = 16.5f;
std::vector<Point> const TRIGGERS = {
    {1050.25f, -2536.33f, 170.292f}, {1040.67f, -2536.93f, 170.292f}, {1045.61f, -2535.87f, 170.292f},
    {1070.37f, -2553.73f, 170.292f}, {1068.62f, -2549.29f, 170.292f}, {1054.23f, -2537.28f, 170.292f},
    {1058.21f, -2538.86f, 170.292f}, {1062.45f, -2541.35f, 170.292f}, {1065.88f, -2545.26f, 170.292f},
    {1051.66f, -2545.79f, 170.274f}};

// The keep-outs our spell data gives: 106105 5 yd, 106267 8 yd, 106104 3.5 yd, each and the yard.
std::vector<Zone> Zones(Volley volley, std::vector<Point> const& triggers)
{
    return VolleyZones(volley, MARI, REACH, triggers, KeepOut(5.0f, SIDE_FALLBACK), KeepOut(8.0f, BOTTOM_FALLBACK),
                       KeepOut(3.5f, PULSE_FALLBACK));
}

// A spot `distance` square off Mari's facing line from `p`, on p's side of it.
Point Off(Point p, float facing, float distance)
{
    float const nx = -std::sin(facing);
    float const ny = std::cos(facing);
    float const side = (p.x - MARI.x) * nx + (p.y - MARI.y) * ny > 0.0f ? 1.0f : -1.0f;
    return {p.x + side * nx * distance, p.y + side * ny * distance, p.z};
}

// How far a spot is square off Mari's facing line.
float Lateral(Point p, float facing)
{
    return std::fabs(-(p.x - MARI.x) * std::sin(facing) + (p.y - MARI.y) * std::cos(facing));
}

// A spot `distance` from `p`, straight away from Mari.
Point Beyond(Point p, float distance)
{
    float const dx = p.x - MARI.x;
    float const dy = p.y - MARI.y;
    float const length = std::hypot(dx, dy);
    return {p.x + dx / length * distance, p.y + dy / length * distance, p.z};
}

// A spot `along` Mari's facing and `lateral` to its left, at her height.
Point Along(float facing, float along, float lateral)
{
    return {MARI.x + std::cos(facing) * along - std::sin(facing) * lateral,
            MARI.y + std::sin(facing) * along + std::cos(facing) * lateral, MARI.z};
}
}  // namespace

int main()
{
    // Keep-outs: a spell's radius from the core's spell data and a yard; with no spell, the radius in our data.
    check(same(KeepOut(5.0f, SIDE_FALLBACK), 6.0f), "a 5 yd spell gives a 6 yd keep-out");
    check(same(KeepOut(0.0f, BOTTOM_FALLBACK), 9.0f), "no spell: its 8 yd fallback, and the yard");
    check(same(KeepOut(7.0f, SIDE_FALLBACK), 8.0f), "the spell's own radius wins over the fallback");
    // I2: a hazard that counts the target's size keeps that size and half a yard; the others keep the yard.
    check(same(Margin(false, 1.5f), 1.0f), "I2: a spot spell's margin is the yard");
    check(same(Margin(true, 1.5f), 2.0f), "I2: a dynamic object's margin is the bot's size and half a yard");
    check(same(Distance({0.0f, 0.0f, 0.0f}, {3.0f, 0.0f, 4.0f}), 5.0f), "distances count height");

    // R1: Mari's phase 1: the Corrupt Living Water first, then the droplets it splits into.
    check(MariRank(NPC_CORRUPT_LIVING_WATER, 0) == 0, "R1: the water first");
    check(MariRank(NPC_CORRUPT_DROPLET_SPLIT, NPC_CORRUPT_LIVING_WATER) == 1, "R1: then its droplets");
    check(MariRank(NPC_CORRUPT_DROPLET_SPLIT, 0) == -1, "M1: a droplet the room spawned is no part of the order");
    check(MariRank(NPC_WISE_MARI, 0) == -1, "R1: Mari, in her bubble, is no target");
    check(MariRank(62358, 0) == -1, "R1: the dungeon's own droplets are no part of the order");

    // R2: a volley is coming while Mari casts its visual or carries its pulse, and only then.
    check(VolleyComing(true, false), "R2: the 4 s visual warns");
    check(VolleyComing(false, true), "R2: and so does the pulse");
    check(!VolleyComing(false, false), "R2: no hold when she does neither");
    // I1: when 106098 drops, its hits land 250 ms later on Mari's next update: the volley holds 750 ms.
    check(VolleyLingers(0) && VolleyLingers(VOLLEY_LINGER_MS) && VOLLEY_LINGER_MS == 750, "I1: held 750 ms");
    check(!VolleyLingers(VOLLEY_LINGER_MS + 1), "I1: then released");
    // M2: mod-leeroy's DATA_HYDRO_PHASE names the volley; any other value names none.
    Volley named = Volley::Left;
    check(VolleyOfPhase(1, named) && named == Volley::Bottom, "M2: phase 1 is Bottom");
    check(VolleyOfPhase(2, named) && named == Volley::Left, "M2: phase 2 is Left");
    check(VolleyOfPhase(3, named) && named == Volley::Right, "M2: phase 3 is Right");
    check(!VolleyOfPhase(0, named) && !VolleyOfPhase(4, named), "M2: 0 (another script) and 4 name no volley");

    // The volley is the facing nearest Mari's orientation.
    check(VolleyOf(FACING_LEFT) == Volley::Left && VolleyOf(4.9f) == Volley::Left, "R2: facing 5.25 is Left");
    check(VolleyOf(FACING_RIGHT) == Volley::Right && VolleyOf(3.0f) == Volley::Right, "R2: facing 3.55 is Right");
    check(VolleyOf(FACING_BOTTOM) == Volley::Bottom && VolleyOf(1.5f) == Volley::Bottom, "R2: facing 1.23 is Bottom");
    check(same(AngleBetween(0.1f, 2.0f * HALF_TURN - 0.1f), 0.2f), "angles wrap at a full turn");
    check(VolleyOf(0.0f) == Volley::Left, "R2: north of 0 is nearer Left's 5.25 than Bottom's 1.23");
    check(same(FacingOf(Volley::Left), FACING_LEFT) && same(FacingOf(Volley::Right), FACING_RIGHT) &&
              same(FacingOf(Volley::Bottom), FACING_BOTTOM),
          "R2: each volley's facing");

    // Left and Right land on five spots on an arc about 17.6 yd out: the outer spots reach more than 12 yd off her
    // facing, past any line along it.
    for (Volley volley : {Volley::Left, Volley::Right})
    {
        std::array<Point, 5> const& spots = volley == Volley::Left ? HYDROLANCE_LEFT : HYDROLANCE_RIGHT;
        std::vector<Zone> const zones = Zones(volley, TRIGGERS);
        float const facing = FacingOf(volley);
        for (Point const& spot : spots)
            check(InZones(spot, zones), "R2: every spot of the side holds");
        for (Point const& outer : {spots.front(), spots.back()})
        {
            Point const edge = Off(outer, facing, 5.5f);
            check(Lateral(edge, facing) > 12.0f, "R2: the side's edge lies more than 12 yd off her facing");
            check(InZones(edge, zones), "R2: 5.5 yd from an outer spot is inside its 6 yd keep-out");
            check(!InZones(Off(outer, facing, 6.5f), zones), "R2: 6.5 yd from it is clear");
        }
        std::vector<Zone> const other = Zones(volley == Volley::Left ? Volley::Right : Volley::Left, TRIGGERS);
        check(!InZones(Off(spots.front(), facing, 5.5f), other), "R2: one side's spots are clear in the other volley");
    }

    // Bottom: each Hydrolance trigger within 50 yd of Mari, at 8 yd and the yard, on the floor below the walkway.
    std::vector<Zone> const bottom = Zones(Volley::Bottom, TRIGGERS);
    for (Point const& trigger : {TRIGGERS[0], TRIGGERS[3]})
    {
        check(InZones(Beyond(trigger, 8.5f), bottom), "R2: 8.5 yd past a trigger is inside its 9 yd keep-out");
        check(!InZones(Beyond(trigger, 9.5f), bottom), "R2: 9.5 yd past it is clear");
    }
    check(InZones({TRIGGERS[0].x, TRIGGERS[0].y, 174.7f}, bottom), "R2: the walkway above a trigger is 4.4 yd from it");
    Point const beyondReach{MARI.x + 60.0f, MARI.y, 170.292f};
    std::vector<Point> withBeyond = TRIGGERS;
    withBeyond.push_back(beyondReach);
    check(!InZones(beyondReach, Zones(Volley::Bottom, withBeyond)),
          "R2: a trigger more than 50 yd from Mari casts nothing");

    // C1 (review r1): the pulse's tick i lands at Mari's combat reach plus 2i yd along the facing (the core's
    // GetNearPoint2D adds her reach), so from 16.5 to 28.5 yd out, 3.5 yd and the yard.
    std::vector<Point> const pulse = PulseSpots(MARI, FACING_BOTTOM, REACH);
    check(pulse.size() == 7, "R2: seven pulse spots");
    check(same(Distance(pulse.front(), MARI), REACH) && same(Distance(pulse.back(), MARI), REACH + 12.0f),
          "C1: from her reach to 12 yd past it");
    std::vector<Zone> const pulseOnly = Zones(Volley::Bottom, {});
    check(InZones(Along(FACING_BOTTOM, REACH + 13.0f, 0.0f), pulseOnly), "R2: 1 yd past the last pulse spot holds");
    check(!InZones(Along(FACING_BOTTOM, REACH + 17.0f, 0.0f), pulseOnly), "R2: 5 yd past it is clear");
    check(InZones(Along(FACING_BOTTOM, REACH + 6.0f, 4.0f), pulseOnly), "R2: 4 yd off the pulse holds");
    check(!InZones(Along(FACING_BOTTOM, REACH + 6.0f, 5.0f), pulseOnly), "R2: 5 yd off it is clear");
    check(!InZones(Along(FACING_BOTTOM, REACH - 5.0f, 0.0f), pulseOnly), "C1: inside her reach, no pulse");
    std::vector<Zone> const left = Zones(Volley::Left, TRIGGERS);
    check(InZones(Along(FACING_LEFT, 25.0f, 0.0f), left),
          "C1: 25 yd along the Left facing, out past the water's foot, is in the pulse");
    check(!InZones(Along(FACING_LEFT, 8.0f, 0.0f), left), "C1: 8 yd along it, the pool's empty middle, is clear");

    // R3: Sha Residue's pool, 5 yd and the yard.
    float const residue = KeepOut(5.0f, RESIDUE_FALLBACK);
    check(same(residue, 6.0f) && same(KeepOut(0.0f, RESIDUE_FALLBACK), 6.0f), "R3: a 6 yd keep-out");
    // I2: its dynamic object reaches a player's 1.5 yd farther, so the bot keeps 7 yd.
    float const residueForPlayer = KeepOut(5.0f, RESIDUE_FALLBACK, Margin(true, 1.5f));
    check(same(residueForPlayer, 7.0f) && Inside({6.2f, 0.0f, 0.0f}, {0.0f, 0.0f, 0.0f}, residueForPlayer),
          "I2: 6.2 yd from a pool is inside for a player");
    Point const pool{1040.0f, -2565.0f, 174.16f};
    check(Inside({1045.5f, -2565.0f, 174.16f}, pool, residue), "R3: 5.5 yd from a pool moves");
    check(!Inside({1046.5f, -2565.0f, 174.16f}, pool, residue), "R3: 6.5 yd from it stays");

    // R4: under Wash Away, a bot at or below the wading pool's top climbs out; the walkway is spared.
    check(LeavesPool(true, 174.17f), "R4: in the wading pool under Wash Away: out");
    check(LeavesPool(true, 170.20f), "R4: in the lower pool too");
    check(LeavesPool(true, WADING_HIGH), "R4: at the pool's very top too");
    check(!LeavesPool(true, 174.70f), "R4: on the walkway: stay");
    check(!LeavesPool(false, 174.17f), "R4: without Wash Away on Mari: stay");
    // I3: the dry spots in reach of Mari lie a yard inside her melee reach, her combat reach and the bot's.
    check(same(MeleeRingReach(REACH, 1.5f), 17.0f), "I3: a ring 17 yd from her for a player");
    // I3: a stock move to a target's range ends at that range on the line toward the bot, or where it stands.
    Point const end = ReachEnd({30.0f, 0.0f, 175.0f}, {0.0f, 0.0f, 170.0f}, 5.0f);
    check(same(end.x, 5.0f) && same(end.y, 0.0f) && same(end.z, 175.0f), "I3: 5 yd short of the target, toward it");
    Point const stays = ReachEnd({3.0f, 4.0f, 175.0f}, {0.0f, 0.0f, 170.0f}, 5.0f);
    check(same(stays.x, 3.0f) && same(stays.y, 4.0f), "I3: already in range: where it stands");

    // R5: ranged on the suns they can select, melee on the Haunting Shas, then Zao.
    check(SunsRank(NPC_ZAO_SUN, true, true) == 0, "R5: ranged first on a selectable sun");
    check(SunsRank(NPC_ZAO_SUN, true, false) == -1, "R5: never on a sun not yet selectable");
    check(SunsRank(NPC_ZAO_SUN, false, true) == -1, "R5: melee leave the suns");
    check(SunsRank(NPC_HAUNTING_SHA, false, false) == 0, "R5: melee first on a Haunting Sha");
    check(SunsRank(NPC_HAUNTING_SHA, true, false) == 1, "R5: ranged on one once no sun is up");
    check(SunsRank(NPC_ZAO_SUNSEEKER, true, false) == 2 && SunsRank(NPC_ZAO_SUNSEEKER, false, false) == 2,
          "R5: then Zao, for everyone");
    check(SunsRank(NPC_LIU_FLAMEHEART, true, true) == -1, "R5: anything else is left to the usual choice");

    // R6: a foe 8 or more Intensity stacks up waits while the living other has fewer.
    check(!MayAttackTrialFoe(8, 7, true), "R6: 8 against 7: hold");
    check(!MayAttackTrialFoe(9, 8, true), "R6: 9 against 8: hold");
    check(MayAttackTrialFoe(8, 8, true), "R6: level at 8: both");
    check(MayAttackTrialFoe(7, 0, true), "R6: under 8: attack");
    check(MayAttackTrialFoe(9, 0, false), "R6: the other dead: attack");
    check(MayAttackTrialFoe(INTENSITY_HOLD - 1, 0, true) && !MayAttackTrialFoe(INTENSITY_HOLD, 0, true),
          "R6: the hold starts at INTENSITY_HOLD");

    // R7: a Jade Fire puddle's pulse 107110, 3.5 yd and the yard; and a Serpent Wave's path.
    float const fire = KeepOut(3.5f, JADE_FIRE_FALLBACK);
    check(same(fire, 4.5f) && same(KeepOut(0.0f, JADE_FIRE_FALLBACK), 4.5f), "R7: a 4.5 yd keep-out");
    Point const puddle{0.0f, 0.0f, 0.0f};
    check(Inside({4.0f, 0.0f, 0.0f}, puddle, fire) && !Inside({5.0f, 0.0f, 0.0f}, puddle, fire),
          "R7: 4 yd from a puddle moves, 5 stays");
    Point const wave{0.0f, 0.0f, 0.0f};
    check(InWavePath({30.0f, 4.9f, 0.0f}, wave, 0.0f), "R7: 4.9 yd off the wave's path ahead moves");
    check(!InWavePath({30.0f, 5.1f, 0.0f}, wave, 0.0f), "R7: 5.1 yd off it stays");
    check(InWavePath({-3.0f, 0.0f, 0.0f}, wave, 0.0f), "R7: 3 yd behind the wave is within its reach");
    check(!InWavePath({-6.0f, 0.0f, 0.0f}, wave, 0.0f), "R7: 6 yd behind it is clear");
    check(!InWavePath({106.0f, 0.0f, 0.0f}, wave, 0.0f), "R7: past the wave's run is clear");
    check(InWavePath({0.0f, 30.0f, 0.0f}, wave, HALF_TURN / 2.0f), "R7: the path follows the wave's facing");

    // R2, R3, R7 with no clear spot (PM, 2026-12-22): the least bad one, farthest from the nearest hazard's edge, and
    // only if it beats where the bot stands. Two overlapping 20 yd keep-outs box in every ring spot.
    std::vector<Zone> const boxed = {{{0.0f, 0.0f, 0.0f}, 20.0f}, {{10.0f, 0.0f, 0.0f}, 20.0f}};
    std::vector<Point> const ring = {{16.0f, 0.0f, 0.0f}, {0.0f, 12.0f, 0.0f}, {-16.0f, 0.0f, 0.0f}};
    Edge const center = NearestEdge({0.0f, 0.0f, 0.0f}, boxed, {});
    check(same(center.clearance, -20.0f) && center.hazard == 0, "least bad: 20 yd inside the first keep-out");
    Edge const east = NearestEdge(ring[0], boxed, {});
    check(same(east.clearance, -14.0f) && east.hazard == 1, "least bad: the deeper keep-out is the nearest edge");
    check(same(NearestEdge(ring[1], boxed, {}).clearance, -8.0f), "least bad: 12 yd north is 8 yd inside");
    check(LeastBad({0.0f, 0.0f, 0.0f}, ring, boxed, {}) == 2, "least bad: boxed in, it takes the spot 4 yd inside");
    check(LeastBad({-16.0f, 0.0f, 0.0f}, ring, boxed, {}) == -1, "least bad: already at the least bad spot, it stays");
    std::vector<Zone> const distant = {{{100.0f, 100.0f, 0.0f}, 5.0f}};
    Edge const inWave = NearestEdge({30.0f, 2.0f, 0.0f}, distant, {{wave, 0.0f}});
    check(same(inWave.clearance, -3.0f) && inWave.hazard == 1, "least bad: a wave counts after the zones");
    Edge const none = NearestEdge({0.0f, 0.0f, 0.0f}, {}, {});
    check(none.hazard == -1 && none.clearance > 0.0f, "least bad: no hazard, no edge");
    check(LeastBad({0.0f, 0.0f, 0.0f}, ring, {}, {}) == -1, "least bad: nothing to leave, no step");

    // R8: once Yu'lon can be hit, everyone attacks her.
    check(LiuRank(NPC_YU_LON, true) == 0, "R8: Yu'lon first");
    check(LiuRank(NPC_LIU_FLAMEHEART, true) == -1, "R8: never Liu then");
    check(LiuRank(NPC_YU_LON, false) == -1, "R8: Yu'lon beaten: the usual choice");

    // R9: Bounds of Reality: the healer's figment, then the damage dealers', then the tank's; never the Sha.
    check(FigmentRank(Role::Healer) < FigmentRank(Role::Dps) && FigmentRank(Role::Dps) < FigmentRank(Role::Tank),
          "R9: healer's, then damage dealers', then tank's");
    check(FigmentRank(Role::Healer) == 0, "R9: the healer's first");
    check(!MayAttackSha(true), "R9: nobody attacks the Sha under Bounds of Reality");
    check(MayAttackSha(false), "R9: and everyone does once it ends");

    // R10: a healer with a magic dispel takes Touch of Nothingness off.
    check(DispelsTouch(true, true), "R10: a healer with a magic dispel");
    check(!DispelsTouch(true, false), "R10: a healer without one cannot");
    check(!DispelsTouch(false, true), "R10: the others leave it to the healer");

    std::cout << "tjs rules: ok\n";
    return 0;
}
