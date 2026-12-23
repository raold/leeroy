// Patch 0099: the pure rules of the Stonecore's bot strategy, compiled from the applied module's STONECORERules.h.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <vector>

#include "STONECORERules.h"

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "stonecore rules regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }

using namespace StonecoreRules;

constexpr float DEGREE = 3.14159265f / 180.0f;

Point At(Point from, float bearingDegrees, float distance)
{
    return {from.x + std::cos(bearingDegrees * DEGREE) * distance,
            from.y + std::sin(bearingDegrees * DEGREE) * distance, from.z};
}

bool Clear(std::vector<Zone> zones, std::vector<Cone> cones, Point spot) { return ClearOf({zones, cones}, spot); }
}  // namespace

int main()
{
    // Keep-outs (ToT's R5 ruling): a spell's radius read at run time and a yard, or its radius in the converted data.
    check(same(KeepOut(5.0f, 5.0f), 6.0f), "a 5 yd spell gives a 6 yd keep-out");
    check(same(KeepOut(0.0f, 5.0f), 6.0f), "no spell: its 5 yd fallback, and the yard");
    check(same(KeepOut(7.0f, 5.0f), 8.0f), "the spell's own radius wins over the fallback");
    // A cone and a dynamic object's aura count the target's size: there a bot keeps its size and half a yard.
    check(same(Margin(true, 1.5f), 2.0f) && same(Margin(false, 1.5f), KEEP_OUT_MARGIN), "the size margin");
    check(same(ConeArc(30), 30.0f) && same(ConeArc(0), 104.0f),
          "a cone's arc is its spell_cone row's, else TARGET_UNIT_CONE_ENEMY_104's 104 degrees");

    // R1: Thrashing Charge (81828) is the stalker's cone: 30 degrees, 40 yd, along the stalker's facing. The stalker
    // stands 20 yd behind Corborus, so the cone runs through him and 20 yd past him.
    Point const stalker{1150.0f, 900.0f, 285.0f};
    float const chargeReach = KeepOut(40.0f, THRASHING_CHARGE_FALLBACK, Margin(true, 0.4f));
    check(same(chargeReach, 40.9f), "R1: the charge reaches 40 yd and the bot's size and half a yard");
    Cone const charge{stalker, 0.0f, ConeArc(30), chargeReach};
    check(InCone(charge, At(stalker, 0.0f, 20.0f)), "R1: Corborus's own spot, 20 yd ahead, is in the charge");
    check(InCone(charge, At(stalker, 0.0f, 40.0f)), "R1: 20 yd past him still is");
    check(InCone(charge, At(stalker, 14.0f, 30.0f)), "R1: 14 degrees off the line, inside the 15 degree half-arc");
    check(!InCone(charge, At(stalker, 16.0f, 30.0f)), "R1: 16 degrees off it is clear");
    check(!InCone(charge, At(stalker, 0.0f, 41.5f)), "R1: beyond its reach is clear");
    check(InCone(charge, At(stalker, 180.0f, 2.5f)), "R1: within 3 yd of the stalker, behind it too, is hit");
    check(!InCone(charge, At(stalker, 180.0f, 3.5f)), "R1: 3.5 yd behind it is clear");
    // R1: Crystal Barrage's pool (86881) is a dynamic object's aura: its 5 yd, the bot's size and half a yard.
    Point const barrage{1160.0f, 880.0f, 285.0f};
    float const barrageKeepOut = KeepOut(5.0f, CRYSTAL_BARRAGE_FALLBACK, Margin(true, 0.4f));
    check(same(barrageKeepOut, 5.9f), "R1: a barrage pool keeps 5.9 yd for a 0.4 yd bot");
    check(!Clear({{barrage, barrageKeepOut, false}}, {}, At(barrage, 90.0f, 5.5f)), "R1: 5.5 yd from a pool moves");
    check(Clear({{barrage, barrageKeepOut, false}}, {}, At(barrage, 90.0f, 6.0f)), "R1: 6 yd from it stays");
    // R1: nobody chases Corborus while he is submerged (not selectable, or Submerge 81629 on him).
    check(!MayAttackCorborus(true) && MayAttackCorborus(false), "R1: submerged Corborus is no target");

    // R2: Sand Blast (80807): non-tanks never in its 60 degree, 15 yd cone ahead of Slabhide; nobody minds it while she
    // flies.
    Point const slabhide{1290.0f, 1220.0f, 247.6f};
    Cone const sandBlast{slabhide, HALF_TURN / 2.0f, ConeArc(60),
                         KeepOut(15.0f, SAND_BLAST_FALLBACK, Margin(true, 0.4f))};
    check(InCone(sandBlast, At(slabhide, 90.0f + 29.0f, 10.0f)), "R2: 29 degrees off her facing is in Sand Blast");
    check(!InCone(sandBlast, At(slabhide, 90.0f + 31.0f, 10.0f)), "R2: 31 degrees off it is clear");
    check(!InCone(sandBlast, At(slabhide, 270.0f, 4.0f)), "R2: behind her, out of the ring, is clear");
    check(SandBlastHolds(false, false) && !SandBlastHolds(true, false), "R2: non-tanks keep out of Sand Blast");
    check(!SandBlastHolds(false, true), "R2: in the air phase she casts no Sand Blast");
    // R2: a Lava Fissure (43242) erupts 80800's 5 yd round itself: 6 yd for everyone, the tank too.
    Point const fissure{1285.0f, 1215.0f, 247.4f};
    float const fissureKeepOut = KeepOut(5.0f, ERUPTION_FALLBACK);
    check(!Clear({{fissure, fissureKeepOut, false}}, {}, At(fissure, 10.0f, 5.5f)), "R2: 5.5 yd from a fissure moves");
    check(Clear({{fissure, fissureKeepOut, false}}, {}, At(fissure, 10.0f, 6.5f)), "R2: 6.5 yd from it stays");
    // R2 (amended 2026-12-23): a stalactite lands 80647's 2 yd on the floor 55 yd below its trigger (43159): 3 yd,
    // measured on the ground.
    Point const trigger{1275.0f, 1210.0f, 302.4f};
    Zone const stalactite{trigger, KeepOut(2.0f, STALACTITE_FALLBACK), true};
    check(InZone({1277.5f, 1210.0f, 247.4f}, stalactite), "R2: 2.5 yd from under a trigger 55 yd up moves");
    check(!InZone({1277.5f, 1210.0f, 247.4f}, {trigger, 3.0f, false}),
          "R2: measured in 3D the trigger would keep nobody out");
    check(Clear({stalactite}, {}, {1278.5f, 1210.0f, 247.4f}), "R2: 3.5 yd from under it stays");
    // R2: in the air phase melee wait on the nearest clear spot within 5 yd of her landing spot; ranged stay.
    check(WaitsUnderSlabhide(false, true) && !WaitsUnderSlabhide(true, true) && !WaitsUnderSlabhide(false, false),
          "R2: only melee wait, and only in the air phase");
    check(same(SLABHIDE_LANDING.x, 1280.73f) && same(SLABHIDE_LANDING.y, 1212.31f), "R2: the landing spot is #713's");
    std::vector<Point> const waits = WaitSpots();
    check(!waits.empty() && same(Distance2d(waits.front(), SLABHIDE_LANDING), 0.0f), "R2: the landing spot first");
    bool nearestFirst = true;
    bool withinReach = true;
    for (std::size_t i = 0; i < waits.size(); ++i)
    {
        // Review r1 (M7): the outer ring sits half a yard inside the reach, so a bot that stops a hair short has
        // arrived.
        withinReach = withinReach && Distance2d(waits[i], SLABHIDE_LANDING) <= MELEE_WAIT_REACH - 0.49f;
        if (i > 0)
            nearestFirst = nearestFirst && Distance2d(waits[i - 1], SLABHIDE_LANDING) <=
                                               Distance2d(waits[i], SLABHIDE_LANDING) + 0.01f;
    }
    check(withinReach && nearestFirst && waits.size() >= 17, "R2: wait spots nearest first, all within 4.5 yd");
    check(InWaitReach({1283.0f, 1215.0f, 247.4f}) && !InWaitReach({1286.0f, 1212.31f, 247.4f}),
          "R2: a melee 5 yd or less from the landing spot has arrived");
    Hazards const overLanding{{{SLABHIDE_LANDING, 3.0f, true}}, {}};
    int const firstClear = NearestClear(waits, overLanding);
    check(firstClear > 0 && ClearOf(overLanding, waits[std::size_t(firstClear)]),
          "R2: a stalactite on the landing spot sends melee to the nearest clear wait spot");

    // R3 (amended 2026-12-23): Shatter (78807, 15 yd) keeps non-tanks beyond 17 yd while Spike Shield is up and while
    // he casts it; the tank leaves when the cast starts.
    check(same(KeepOut(15.0f, SHATTER_FALLBACK, SHATTER_MARGIN), 17.0f), "R3: Shatter's 15 yd and 2 yd more");
    check(ShatterHolds(false, true, false) && ShatterHolds(false, false, true), "R3: non-tanks from the shield on");
    check(!ShatterHolds(true, true, false) && ShatterHolds(true, false, true), "R3: the tank only for the cast");
    check(!ShatterHolds(false, false, false) && !ShatterHolds(true, false, false), "R3: nobody after Shatter lands");
    // The PM's check (review r1, I2), on the real step: a tank in melee range of Ozruk (its 1.5 yd reach, his 1.5 or
    // 6 yd, 0.75 yd melee distance) has a clear step, and walking straight to it leaves the 15 yd Shatter hits at
    // 7 yd/s within the 3 s cast, with half a second to react.
    Point const ozruk{1250.0f, 1050.0f, 210.0f};
    for (float hisReach : {1.5f, 6.0f})
    {
        Hazards shatter;
        if (ShatterHolds(true, false, true))
            shatter.zones.push_back({ozruk, KeepOut(15.0f, SHATTER_FALLBACK, SHATTER_MARGIN), false});
        Point const tank = At(ozruk, 200.0f, hisReach + 1.5f + 0.75f);
        float tankAway = 0.0f;
        check(AwayFrom(shatter, tank, tankAway), "R3: once the cast starts the tank in melee range is in Shatter");
        std::vector<Point> const tankSteps = StepSpots(tank, tankAway);
        int const out = NearestClear(tankSteps, shatter);
        check(out >= 0, "R3: the tank has a clear step out of Shatter");
        Point const to = tankSteps[std::size_t(out)];
        float const length = Distance(tank, to);
        float leaves = length;
        for (float walked = 0.0f; walked <= length; walked += 0.05f)
        {
            float const part = walked / length;
            Point const on{tank.x + (to.x - tank.x) * part, tank.y + (to.y - tank.y) * part, tank.z};
            if (Distance(on, ozruk) > 15.0f)
            {
                leaves = walked;
                break;
            }
        }
        check(Distance(to, ozruk) > 15.0f && leaves / 7.0f + 0.5f < 3.0f,
              "R3: the tank leaves Shatter's 15 yd within the cast");
    }
    // R3 (amended): Ground Slam (78903) hits 4 yd round a point max(4, his combat reach) ahead of him.
    Point const slam = GroundSlamCentre(ozruk, 0.0f, 4.0f, 6.0f);
    check(same(slam.x, 1256.0f) && same(slam.y, 1050.0f), "R3: with a 6 yd reach the slam lands 6 yd ahead");
    Point const shortSlam = GroundSlamCentre(ozruk, HALF_TURN / 2.0f, 4.0f, 2.0f);
    check(same(shortSlam.x, 1250.0f) && same(shortSlam.y, 1054.0f), "R3: with a 2 yd reach it lands 4 yd ahead");
    float const slamKeepOut = KeepOut(4.0f, GROUND_SLAM_FALLBACK);
    check(!Clear({{slam, slamKeepOut, false}}, {}, At(ozruk, 0.0f, 2.0f)), "R3: 2 yd in front of him is slammed");
    check(Clear({{slam, slamKeepOut, false}}, {}, At(ozruk, 180.0f, 3.0f)), "R3: 3 yd behind him is clear");
    check(Clear({{slam, slamKeepOut, false}}, {}, At(ozruk, 90.0f, 4.0f)), "R3: 4 yd to his side is clear");
    check(GroundSlamHolds(false, false) && !GroundSlamHolds(true, false) && GroundSlamHolds(true, true),
          "R3: non-tanks never in it; the tank steps out once the cast starts");
    // Review r1 (I4): a melee whose stock reach would end in a keep-out goes round instead: spots on its melee circle
    // round the target, half a yard inside it, from its own bearing outward 15 degrees at a time, both ways.
    std::vector<Point> const around = AroundSpots(ozruk, 8.25f, 0.0f);
    check(around.size() == 24, "I4: 24 spots round the target");
    bool onCircle = true;
    for (Point const& spot : around)
        onCircle = onCircle && same(Distance(spot, ozruk), 8.25f - AROUND_INSET);
    check(onCircle && same(AROUND_INSET, 0.5f), "I4: all half a yard inside the melee circle");
    check(same(around[0].y, ozruk.y) && around[0].x > ozruk.x, "I4: its own bearing first");
    check(same(around[1].y - ozruk.y, std::sin(15.0f * DEGREE) * 7.75f) &&
              same(around[2].y - ozruk.y, -std::sin(15.0f * DEGREE) * 7.75f),
          "I4: then 15 degrees either way");
    check(same(around.back().x, ozruk.x - 7.75f), "I4: the far side last");
    // Ozruk faces 0 with a 6 yd reach; a rogue 12 yd ahead is outside the slam circle, but its reach would end in it.
    // The first clear spot round him is a flank, and a reach from there ends where it stands.
    Hazards const slamOnly{{{slam, slamKeepOut, false}}, {}};
    Point const rogue = At(ozruk, 0.0f, 12.0f);
    float const meleeRange = 0.75f + 1.5f + 6.0f;
    check(ClearOf(slamOnly, rogue) && !ClearOf(slamOnly, ReachEnd(rogue, ozruk, meleeRange)),
          "I4: 12 yd ahead of him a stock reach ends in the slam");
    std::vector<Point> const round = AroundSpots(ozruk, meleeRange, 0.0f);
    int const flank = NearestClear(round, slamOnly);
    check(flank == 5, "I4: the first clear spot is 45 degrees round");
    check(ClearOf(slamOnly, ReachEnd(round[std::size_t(flank)], ozruk, meleeRange)),
          "I4: from the flank a reach ends clear, where it stands");
    // Review r2 (N1): the walk round goes along a chord at the bot's own distance, to the flank's bearing, then in
    // along the radius; every half yard of both legs is clear. Straight to the melee spot crosses the slam.
    Point const wide = AtOwnRange(ozruk, rogue, round[std::size_t(flank)]);
    check(same(Distance2d(wide, ozruk), 12.0f) && same(wide.y - ozruk.y, wide.x - ozruk.x),
          "N1: the flank's bearing at the rogue's own 12 yd");
    check(!PathClear(slamOnly, rogue, round[std::size_t(flank)]), "N1: straight to the melee spot crosses the slam");
    check(PathClear(slamOnly, rogue, wide) && PathClear(slamOnly, wide, ReachEnd(wide, ozruk, meleeRange)),
          "N1: round at its own distance, then in along the radius, stays clear");
    check(PathClear(slamOnly, slam, At(ozruk, 0.0f, 20.0f)), "N1: a walk out of a keep-out it starts in is clear");
    Hazards const coneOnly{{}, {{ozruk, 0.0f, 60.0f, 20.0f}}};
    check(!PathClear(coneOnly, At(ozruk, -45.0f, 14.0f), At(ozruk, 45.0f, 14.0f)), "N1: a walk across a cone is not");
    check(PathClear(coneOnly, At(ozruk, 135.0f, 10.0f), At(ozruk, -135.0f, 10.0f)), "N1: behind its caster it is");
    // R3: under Elementium Bulwark nothing the core can reflect is cast at him. The core's rule (Spell.cpp:741): magic
    // damage class, not an ability, not marked unreflectable or ignoring immunities, not passive, and harmful or a
    // dispel.
    ReflectFacts const bolt{true, false, false, false, false, false, false};
    check(Reflectable(bolt), "R3: a harmful magic damage-class spell is reflectable");
    ReflectFacts physical = bolt;
    physical.magic = false;
    check(!Reflectable(physical), "R3: a melee, physical or ranged one is not");
    ReflectFacts ability = bolt;
    ability.ability = true;
    check(!Reflectable(ability), "R3: an ability is not");
    ReflectFacts marked = bolt;
    marked.noReflection = true;
    check(!Reflectable(marked), "R3: one marked unreflectable is not");
    ReflectFacts piercing = bolt;
    piercing.noImmunities = true;
    check(!Reflectable(piercing), "R3: one that ignores immunities is not");
    ReflectFacts passive = bolt;
    passive.passive = true;
    check(!Reflectable(passive), "R3: a passive one is not");
    ReflectFacts helpful = bolt;
    helpful.positive = true;
    check(!Reflectable(helpful), "R3: a helpful one is not");
    helpful.dispels = true;
    check(Reflectable(helpful), "R3: a dispel at him is, even Purge on the Bulwark itself");
    check(!MayCastAtOzruk(true, true) && MayCastAtOzruk(true, false) && MayCastAtOzruk(false, true),
          "R3: only reflectable spells wait, and only under Bulwark");
    // Review r1 (M1): the core rolls the reflect for every unit an area or a chain reaches, not only the aimed one.
    check(same(SpellSpread(8.0f, 0, 10.0f), 8.0f) && same(SpellSpread(0.0f, 3, 10.0f), 20.0f) &&
              same(SpellSpread(0.0f, 1, 10.0f), 0.0f),
          "M1: an area spreads its radius, a chain its jumps");
    check(SpreadReaches(8.0f, 9.0f, 1.5f) && !SpreadReaches(8.0f, 10.0f, 1.5f) && !SpreadReaches(0.0f, 0.0f, 1.5f),
          "M1: it reaches him within its spread and his size");
    check(same(CHAIN_JUMP, 10.0f), "M1: a magic chain jumps 10 yd (Spell.cpp)");
    // Review r1 (M6): a cast under way in a keep-out that just came up is stopped: the charge, Ground Slam, Shatter.
    check(StartsHazard(NPC_CORBORUS_THRASHING_CHARGE, SPELL_CORBORUS_THRASHING_CHARGE) &&
              StartsHazard(NPC_OZRUK, SPELL_OZRUK_GROUND_SLAM) && StartsHazard(NPC_OZRUK, SPELL_OZRUK_SHATTER),
          "M6: the charge, Ground Slam and Shatter start a keep-out");
    check(!StartsHazard(NPC_OZRUK, SPELL_CORBORUS_THRASHING_CHARGE) && !StartsHazard(NPC_OZRUK, SPELL_OZRUK_BULWARK),
          "M6: from their own caster only");

    // R4: a Gravity Well (42499) pulls and hurts within 79332's radius x its scale x 2/3 (CPP's mod), and a yard more.
    check(same(GravityWellReach(10.0f, 1.0f), 6.67f), "R4: a full-size well reaches 6.67 yd");
    check(same(GravityWellReach(10.0f, 0.6f), 4.0f), "R4: a well shrunk to 60% reaches 4 yd");
    check(same(KeepOut(GravityWellReach(10.0f, 1.0f), GravityWellReach(GRAVITY_WELL_FALLBACK, 1.0f)), 7.67f),
          "R4: a full-size well keeps 7.67 yd");
    // R4: a Seismic Shard lands 79021's 3.5 yd on the spot Azil marks (80511): 4.5 yd from the mark.
    Point const mark{1330.0f, 970.0f, 207.5f};
    float const shardKeepOut = KeepOut(3.5f, SEISMIC_SHARD_FALLBACK);
    check(!Clear({{mark, shardKeepOut, false}}, {}, At(mark, 45.0f, 4.0f)), "R4: 4 yd from a marked spot moves");
    check(Clear({{mark, shardKeepOut, false}}, {}, At(mark, 45.0f, 5.0f)), "R4: 5 yd from it stays");
    // R4: Force Grip is interrupted by the nearest member with an interrupt ready, ties to the lower guid; silences
    // carry no interrupt effect and do not count.
    check(InterruptsGrip("kick") && InterruptsGrip("wind shear") && InterruptsGrip("mind freeze") &&
              InterruptsGrip("counterspell") && InterruptsGrip("pummel") && InterruptsGrip("shield bash"),
          "R4: every interrupt with an interrupt effect");
    check(!InterruptsGrip("silence") && !InterruptsGrip("strangulate"), "R4: no silence");
    check(PickInterrupter({{7, 10.0f, true}, {5, 4.0f, true}, {3, 2.0f, false}}) == 1, "R4: the nearest ready one");
    check(PickInterrupter({{7, 4.0f, true}, {5, 4.0f, true}}) == 1, "R4: a tie goes to the lower guid");
    check(PickInterrupter({{7, 4.0f, false}}) == -1, "R4: nobody ready, nobody picked");

    // R5: Millhouse is never attacked while Blur (81216) or Tigule and Foror's Special Blend (81220) is on him.
    check(!MayAttackMillhouse(true, false) && !MayAttackMillhouse(false, true) && MayAttackMillhouse(false, false),
          "R5: Blur and Tigule's each keep him off limits");

    // Hazards together: a spot is clear of every zone and cone, and a bot inside one steps away from it.
    Hazards const both{{{fissure, fissureKeepOut, false}}, {charge}};
    check(!ClearOf(both, At(fissure, 0.0f, 2.0f)) && !ClearOf(both, At(stalker, 0.0f, 10.0f)), "inside either");
    check(ClearOf(both, At(stalker, 90.0f, 10.0f)), "clear of both");
    float away = 0.0f;
    check(AwayFrom(both, At(fissure, 30.0f, 2.0f), away) && same(away, 30.0f * DEGREE),
          "a bot in a zone steps straight away from its middle");
    check(AwayFrom({{}, {charge}}, At(stalker, 5.0f, 20.0f), away) && same(away, 90.0f * DEGREE),
          "a bot in a cone steps square off its line, on its own side");
    check(AwayFrom({{}, {charge}}, At(stalker, -5.0f, 20.0f), away) && same(away, -90.0f * DEGREE), "the other side");
    check(!AwayFrom(both, At(stalker, 90.0f, 10.0f), away), "a bot in nothing has nowhere to step from");
    std::vector<Point> const steps = StepSpots({0.0f, 0.0f, 100.0f}, 0.0f);
    check(steps.size() == STEP_RINGS.size() * STEP_TURNS.size(), "every ring and every turn");
    check(same(steps.front().x, STEP_RINGS.front()) && same(steps.front().y, 0.0f) && same(steps.front().z, 100.0f),
          "the nearest ring straight away first, at the bot's height");
    // A bot in the charge 20 yd down its line clears it on a ring square off the line.
    Point const inCharge = At(stalker, 0.0f, 20.0f);
    check(AwayFrom({{}, {charge}}, inCharge, away), "in the charge");
    int clearStep = -1;
    std::vector<Point> const chargeSteps = StepSpots(inCharge, away);
    for (std::size_t i = 0; i < chargeSteps.size() && clearStep < 0; ++i)
        if (ClearOf({{}, {charge}}, chargeSteps[i]))
            clearStep = int(i);
    check(clearStep >= 0 && Distance(inCharge, chargeSteps[std::size_t(clearStep)]) <= 7.01f,
          "out of the charge within 7 yd from its line at 20 yd");
    // Edges: how far outside the nearest hazard a spot stands, below 0 inside; the least bad of spots that are all
    // inside something is the one farthest out, if it beats where the bot stands.
    check(NearestEdge(At(fissure, 0.0f, 2.0f), both).clearance < 0.0f, "inside a zone: below 0");
    check(same(NearestEdge(At(fissure, 0.0f, 8.0f), {{{fissure, fissureKeepOut, false}}, {}}).clearance, 2.0f),
          "2 yd outside a zone");
    float const deep = NearestEdge(At(stalker, 0.0f, 20.0f), {{}, {charge}}).clearance;
    float const shallow = NearestEdge(At(stalker, 12.0f, 20.0f), {{}, {charge}}).clearance;
    check(deep < shallow && shallow < 0.0f, "deeper in the cone is farther from its edge");
    check(NearestEdge(At(stalker, 30.0f, 20.0f), {{}, {charge}}).clearance > 0.0f, "outside the cone: above 0");
    check(NearestEdge({0.0f, 0.0f, 0.0f}, {}).hazard == -1, "no hazard, no edge");
    check(NearestEdge(At(stalker, 0.0f, 20.0f), both).hazard == 1, "the zones come first, then the cones");
    Point const here = At(stalker, 0.0f, 20.0f);
    std::vector<Point> const bad = {At(stalker, 2.0f, 20.0f), At(stalker, 12.0f, 20.0f), At(stalker, 6.0f, 20.0f)};
    check(LeastBad(here, bad, {{}, {charge}}) == 1, "the least bad is the one nearest the edge");
    check(LeastBad(At(stalker, 13.0f, 20.0f), bad, {{}, {charge}}) == -1, "none, when none beats where it stands");

    std::cout << "stonecore rules: ok\n";
    return 0;
}
