// Patch 0094: the pure rules of Throne of the Tides' bot strategy, compiled from the applied module's TOTTRules.h.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <vector>

#include "TOTTRules.h"

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tott rules regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }

// The core's melee range, which the I5 checks below model: both combat reaches and 4/3 yd, never under 5 yd
// (Unit::GetMeleeRange). Production asks the core itself (IsWithinMeleeRange).
float CoreMeleeRange(float reach, float targetReach) { return std::max(reach + targetReach + 4.0f / 3.0f, 5.0f); }

using namespace TottRules;

constexpr float DEGREE = 3.14159265f / 180.0f;

Point At(Point from, float bearingDegrees, float distance)
{
    return { from.x + std::cos(bearingDegrees * DEGREE) * distance,
             from.y + std::sin(bearingDegrees * DEGREE) * distance,
             from.z };
}
}  // namespace

int main()
{
    // Keep-outs: the core's area check adds the target's size to a spell's radius, so a bot keeps a yard more than the
    // radius its spell row gives, read at run time. A missing spell falls back to the radius it has in our data.
    check(same(KeepOut(5.0f, 5.0f), 6.0f), "a 5 yd spell gives a 6 yd keep-out");
    check(same(KeepOut(0.0f, 5.0f), 6.0f), "no spell: its 5 yd fallback, and the yard");
    check(same(KeepOut(7.0f, 5.0f), 8.0f), "the spell's own radius wins over the fallback");

    // Which creatures are hazards, and which spell's radius each one keeps a bot from.
    Hazard const* geyser = HazardOf(40597, 40586);
    check(geyser && geyser->spell == 75700 && same(geyser->fallbackRadius, 5.0f),
          "R1: a geyser keeps out by Geyser 75700");
    Hazard const* fissure = HazardOf(40784, 40765);
    check(fissure && fissure->spell == 76085 && same(fissure->fallbackRadius, 6.0f),
          "R3: a Dark Fissure keeps out by its pulse 76085, 6 yd on normal");
    // On normal the fissure's own aura (76066) pulses 76085 at its 6 yd; on heroic Ulthok's script scales the 200 yd
    // 91375 by the fissure's size (scale * 300 / 10000), 6 yd at size 1. 76085's radius gives the keep-out for both.
    check(same(KeepOut(6.0f, fissure->fallbackRadius), 7.0f), "R3: a 6 yd pulse gives a 7 yd keep-out");
    Point const crack{ 40.0f, 800.0f, 806.0f };
    check(Inside(At(crack, 200.0f, 6.5f), crack, KeepOut(6.0f, fissure->fallbackRadius)),
          "R3: a bot 6.5 yd from the fissure moves");
    check(!Inside(At(crack, 200.0f, 7.5f), crack, KeepOut(6.0f, fissure->fallbackRadius)), "R3: one 7.5 yd away stays");
    // Erunak's shards are World Triggers not immune to players (21252): one that is (22515) could hit nobody.
    Hazard const* shard = HazardOf(21252, 40825);
    check(shard && shard->spell == 84945 && same(shard->fallbackRadius, 5.0f), "R5: an Earth Shard keeps out by 84945");
    check(!HazardOf(21252, 0), "R5: the map's own 21252 triggers are no shards: only Erunak's are");
    check(HazardOf(40597, 0) == geyser, "only the world trigger needs its summoner: a geyser is a geyser");
    check(!HazardOf(21252, 40788), "R5: nor one anybody else summons");
    check(!HazardOf(22515, 40825) && !HazardOf(22515, 0), "R5: a 22515 World Trigger is no shard");
    Hazard const* fog = HazardOf(40861, 40788);
    check(fog && fog->spell == 76230 && same(fog->fallbackRadius, 10.0f), "R7: Mind Fog keeps out by 76230");
    Hazard const* blight = HazardOf(44801, 0);
    check(blight && blight->spell == 83561 && same(blight->fallbackRadius, 10.0f),
          "R12: a phase 2 Blight of Ozumat keeps out by 83561");
    check(!HazardOf(44834, 0), "R12: phase 3's Blight covers the whole room (83608, 50000 yd): nowhere to keep out of");
    check(!HazardOf(40586, 0) && !HazardOf(44566, 0), "a boss is no hazard");

    // R5 as the PM ruled: with 5 yd data, a bot 5.5 yd from a shard moves, and one 6.5 yd away stays.
    Point const stalker{ 0.0f, 0.0f, 100.0f };
    float const shardKeepOut = KeepOut(5.0f, shard->fallbackRadius);
    check(Inside(At(stalker, 30.0f, 5.5f), stalker, shardKeepOut), "R5: a bot 5.5 yd from a shard moves");
    check(!Inside(At(stalker, 30.0f, 6.5f), stalker, shardKeepOut), "R5: a bot 6.5 yd from it stays");
    // Distances are the core's, in three dimensions: a hazard on the other floor keeps nobody out.
    check(!Inside({ 1.0f, 0.0f, 650.0f }, stalker, shardKeepOut), "a hazard 550 yd below keeps nobody out");

    // M2: a hazard cast by a creature at a spot hits a target whose middle is within the radius, so a bot keeps a yard
    // more. An area aura (Mind Fog) and a cone (Magma Splash) also count the target's own size, so there the bot keeps
    // its size and half a yard more.
    constexpr float PLAYER_SIZE = 1.5f;
    check(same(Margin(false, PLAYER_SIZE), 1.0f), "M2: a spot's spell keeps the yard");
    check(same(Margin(true, PLAYER_SIZE), 2.0f), "M2: one that counts the target's size keeps it and half a yard");
    check(fog->countsTargetSize, "M2/R7: Mind Fog is an area aura, which counts the target's size");
    check(!geyser->countsTargetSize && !fissure->countsTargetSize && !shard->countsTargetSize &&
              !blight->countsTargetSize,
          "M2: the geysers, the fissure, the shards and the Blight hit by the middle only");
    float const fogKeepOut = KeepOut(10.0f, fog->fallbackRadius, Margin(fog->countsTargetSize, PLAYER_SIZE));
    check(same(fogKeepOut, 12.0f), "M2/R7: Mind Fog reaches 11.5 yd for a player: the bot keeps 12");
    Point const mist{ -20.0f, 30.0f, 806.0f };
    check(Inside(At(mist, 75.0f, 11.6f), mist, fogKeepOut), "M2/R7: a bot 11.6 yd from the fog moves");
    check(!Inside(At(mist, 75.0f, 12.2f), mist, fogKeepOut), "M2/R7: one 12.2 yd away stays");

    // I1: a bot steps out to a spot clear of every hazard, not just the one it is in. Erunak's script puts five shards
    // 5 yd apart on the line from him to the member he aims at, and that member is the one most likely in the line.
    std::vector<Zone> line;
    std::vector<Point> shards;
    for (int i = 1; i <= 5; ++i)
    {
        shards.push_back({ 5.0f * i, 0.0f, 100.0f });
        line.push_back({ shards.back(), shardKeepOut });
    }
    Segment const shardLine = ShardLine(shards);
    check((same(shardLine.a.x, 5.0f) && same(shardLine.b.x, 25.0f)) ||
              (same(shardLine.a.x, 25.0f) && same(shardLine.b.x, 5.0f)),
          "I1/R5: the shard line runs from the first shard to the last");
    // Erunak stands at the line's near end, facing away from it, toward his tank.
    Point const erunakAt{ 0.0f, 0.0f, 100.0f };
    float const erunakFacing = HALF_TURN;
    Point const aimedAt{ 12.0f, 0.5f, 100.0f };
    check(InZones(aimedAt, line), "I1/R5: the member the line was aimed at stands in it");
    Point const onLine = NearestOnLine(aimedAt, shardLine.a, shardLine.b);
    check(same(onLine.x, 12.0f) && same(onLine.y, 0.0f), "I1/R5: the nearest point of the line is square to it");
    float const lineBearing = std::atan2(shardLine.b.y - shardLine.a.y, shardLine.b.x - shardLine.a.x);
    float const offLine = OffLine(lineBearing, erunakFacing);
    std::vector<Point> const steps = StepsOut(aimedAt, onLine, offLine, shardKeepOut + 1.0f);
    check(steps.size() == 7, "I1: straight out, then 22.5, 45 and 90 degrees each way");
    check(same(steps[0].x, 12.0f) && same(steps[0].y, 7.0f) && same(steps[0].z, 100.0f),
          "I1/R5: it steps square off the line, a yard past the keep-out");
    check(!InZones(steps[0], line), "I1/R5: clear of every shard");
    std::vector<Point> const alongLine = StepsOut(aimedAt, shards[1], offLine, shardKeepOut + 1.0f);
    check(InZones(alongLine[0], line), "I1/R5: away from the nearest shard alone runs along the line into the next");
    Point const onAxis{ 12.0f, 0.0f, 100.0f };
    std::vector<Point> const offAxis =
        StepsOut(onAxis, NearestOnLine(onAxis, shardLine.a, shardLine.b), offLine, shardKeepOut + 1.0f);
    check(same(offAxis[0].x, 12.0f) && same(std::fabs(offAxis[0].y), 7.0f) && !InZones(offAxis[0], line),
          "I1/R5: a bot on the line itself steps square off it");
    // m1: that side blocked, it steps square off on the other side, before any step along the line.
    check(offAxis.size() == 12 && same(offAxis[5].x, 12.0f) && same(offAxis[5].y, -offAxis[0].y) &&
              !InZones(offAxis[5], line),
          "m1: a bot on the line tries the other side too");
    Point const pastEnd{ 28.0f, 0.0f, 100.0f };
    std::vector<Point> const outward =
        StepsOut(pastEnd, NearestOnLine(pastEnd, shardLine.a, shardLine.b), offLine, shardKeepOut + 1.0f);
    check(same(outward[0].x, 28.0f) && same(std::fabs(outward[0].y), 7.0f) && !InZones(outward[0], line),
          "R2-I1: one past the last shard steps square off the line too");
    // R2-I1: one on Erunak's side of the first shard, at R4's melee spot 4 yd behind him, measures from the line
    // through the shards, not from the first shard: square off it, never along it through him.
    Point const nearEnd{ 4.0f, 0.3f, 100.0f };
    Point const nearFoot = NearestOnLine(nearEnd, shardLine.a, shardLine.b);
    check(same(nearFoot.x, 4.0f) && same(nearFoot.y, 0.0f), "R2-I1: its nearest point lies on the line, short of it");
    Point const nearStep = StepsOut(nearEnd, nearFoot, offLine, shardKeepOut + 1.0f)[0];
    check(same(nearStep.x, 4.0f) && same(nearStep.y, 7.0f) && !InZones(nearStep, line),
          "R2-I1: it steps square off the line, clear of every shard");
    check(!InCone(erunakAt, erunakFacing, nearStep, ConeArc(0), KeepOut(20.0f, 20.0f, Margin(true, PLAYER_SIZE))),
          "R2-I1: and out of his 3 yd ring and his cone");
    check(same(NearestOnLine(nearEnd, shards[2], shards[2]).x, shards[2].x), "R5: one shard alone is a point");
    // m1: which side a bot on the line steps to first: away from where Erunak faces, whichever way the grid lists
    // the shards.
    float const frontLeft = 60.0f * DEGREE;
    check(AngleBetween(OffLine(frontLeft, 0.0f), 150.0f * DEGREE) < 0.01f &&
              AngleBetween(OffLine(frontLeft + HALF_TURN, 0.0f), 150.0f * DEGREE) < 0.01f,
          "m1: a line ahead of him and to his left: off it to the left, behind him");
    check(AngleBetween(OffLine(frontLeft, HALF_TURN), 330.0f * DEGREE) < 0.01f, "m1: him turned about, the other side");
    for (Point const& step : steps)
        check(same(Distance(step, onLine), shardKeepOut + 1.0f), "I1: every step lands a yard past the keep-out");
    // Two phase 2 Blights side by side: straight away from one runs into the other, so the bot turns.
    std::vector<Zone> const puddles{ { { 0.0f, 0.0f, 230.0f }, 11.0f }, { { 18.0f, 0.0f, 230.0f }, 11.0f } };
    Point const inPuddle{ 6.0f, 0.5f, 230.0f };
    std::vector<Point> const fromPuddle = StepsOut(inPuddle, puddles[0].at, 0.0f, 12.0f);
    check(InZones(fromPuddle[0], puddles), "I1/R12: straight away from one Blight lands in the next");
    bool clearStep = false;
    for (Point const& step : fromPuddle)
        clearStep = clearStep || !InZones(step, puddles);
    check(clearStep, "I1/R12: a turned step clears both");

    // R4: Magma Splash is a cone in front of Erunak. Its arc is spell_cone's (90 degrees here), else its target type's
    // (TARGET_UNIT_CONE_ENEMY_104: 104 degrees), and its reach its radius plus the margin. The core also hits anyone
    // within 2 yd of his middle whatever the angle, so a bot keeps 3 yd off him; melee reaches him from 5. Only the
    // tank stands in it.
    check(same(ConeArc(90), 90.0f), "R4: the cone row's 90 degrees");
    check(same(ConeArc(0), 104.0f), "R4: no cone row: the target type's 104 degrees, as the core falls back to");
    Point const erunak{ 10.0f, 10.0f, 50.0f };
    float const facing = 0.0f;
    float const splash = KeepOut(20.0f, 20.0f);
    check(InCone(erunak, facing, At(erunak, 40.0f, 10.0f), ConeArc(90), splash),
          "R4: 40 degrees off his facing is in the 90");
    check(!InCone(erunak, facing, At(erunak, 50.0f, 10.0f), ConeArc(90), splash), "R4: 50 degrees off is out of it");
    check(InCone(erunak, facing, At(erunak, -40.0f, 10.0f), ConeArc(90), splash), "R4: on either side");
    check(!InCone(erunak, facing, At(erunak, 0.0f, 21.5f), ConeArc(90), splash), "R4: beyond its reach is out of it");
    check(InCone(erunak, 3.14159265f, At(erunak, 180.0f, 5.0f), ConeArc(90), splash), "R4: the cone turns with him");
    check(!InCone(erunak, facing, At(erunak, 180.0f, 5.0f), ConeArc(90), splash), "R4: behind him is safe");
    check(!InCone(erunak, facing, At(erunak, 180.0f, 3.5f), ConeArc(90), splash),
          "R4: melee behind him at 3.5 yd is safe");
    check(InCone(erunak, facing, At(erunak, 180.0f, 2.5f), ConeArc(90), splash), "R4: 2.5 yd behind him is hit");
    check(!InCone(erunak, facing, At(erunak, 50.0f, 3.1f), ConeArc(90), splash) &&
              InCone(erunak, facing, At(erunak, 50.0f, 2.9f), ConeArc(90), splash),
          "R4: the 3 yd ring holds on every bearing");
    check(StandsClearOfCone(false) && !StandsClearOfCone(true), "R4: every non-tank keeps out, the tank stays");
    // M2: the cone check counts the target's size, so Magma Splash reaches 21.5 yd for a player.
    float const coneReach = KeepOut(20.0f, 20.0f, Margin(true, PLAYER_SIZE));
    check(same(coneReach, 22.0f) && InCone(erunak, facing, At(erunak, 0.0f, 21.5f), ConeArc(90), coneReach),
          "M2/R4: a player 21.5 yd ahead of him is in it");

    // I3: healers heal. The tank holds the adds that hit people while the others follow R2's, R9's and R10's kill
    // orders; R8 and R11 give the tank its target too.
    for (TargetRule rule : { TargetRule::Enslaved, TargetRule::NazjarAdds, TargetRule::Invaders, TargetRule::Sappers,
                             TargetRule::Ozumat })
    {
        check(Follows(rule, false, false), "I3: a damage dealer follows every rule's target");
        check(!Follows(rule, false, true), "I3: a healer follows none");
    }
    check(!Follows(TargetRule::NazjarAdds, true, false), "I3/R2: the tank holds Naz'jar's adds by threat, not by rank");
    check(!Follows(TargetRule::Invaders, true, false), "I3/R9: and Ozumat's Behemoths and Mindlashers");
    check(!Follows(TargetRule::Sappers, true, false),
          "I3/R10: and phase 2's Blight Beasts and what phase 1 left, not the sappers");
    check(Follows(TargetRule::Enslaved, true, false) && Follows(TargetRule::Ozumat, true, false),
          "I3: R8 and R11 still give the tank its target");

    // R2: while Naz'jar's Waterspout is up, nobody attacks her: the Tempest Witches first, then the Honor Guard.
    check(!MayAttackNazjar(true) && MayAttackNazjar(false), "R2: Naz'jar only without her shield");
    check(NazjarShieldRank(44404) == 0, "R2: Tempest Witches first");
    check(NazjarShieldRank(40633) == 1, "R2: then the Honor Guard");
    check(NazjarShieldRank(40586) < 0 && NazjarShieldRank(39616) < 0, "R2: nothing else is ranked");

    // R6: while Absorb Magic is on Ghur'sha, any hit with a magic school heals him, so only plain physical damage goes
    // on: melee, bows, guns and thrown. A wand hits with its own school, so a magic wand waits too.
    constexpr std::uint32_t PHYSICAL = 1, HOLY = 2, FIRE = 4, NATURE = 8, FROST = 16, SHADOW = 32, ARCANE = 64,
                            SHADOWSTRIKE = 33;
    check(MayHitGhursha(true, PHYSICAL), "R6: melee goes on under Absorb Magic");
    check(!MayHitGhursha(true, HOLY), "R6: a holy spell waits");
    check(!MayHitGhursha(true, FIRE), "R6: so does a fire spell or a fire wand");
    check(!MayHitGhursha(true, NATURE), "R6: and a nature spell");
    check(!MayHitGhursha(true, FROST), "R6: and a frost spell");
    check(!MayHitGhursha(true, SHADOW), "R6: and a shadow bolt");
    check(!MayHitGhursha(true, ARCANE), "R6: and an arcane spell");
    check(!MayHitGhursha(true, SHADOWSTRIKE), "R6: and anything with magic in its school");
    check(MayHitGhursha(false, SHADOW), "R6: without Absorb Magic every spell goes on");

    // R8: an enslaved member is fought by the others until the charm ends; healers keep the tank up. No heal lands on a
    // charmed member without code here: PartyMemberToHeal::Check already skips charmed members.
    check(AttacksEnslaved(false, true), "R8: a damage dealer or the tank attacks the enslaved member");
    check(!AttacksEnslaved(true, true), "R8: a healer does not");
    check(!AttacksEnslaved(false, false), "R8: nobody attacks a member once the charm ends");

    // R9-R11: the phase follows Ozumat: absent, there but untouchable, or open to attack.
    check(PhaseOf(false, false) == OzumatPhase::One, "phase 1: no Ozumat");
    check(PhaseOf(true, false) == OzumatPhase::Two, "phase 2: Ozumat cannot be targeted");
    check(PhaseOf(true, true) == OzumatPhase::Three, "phase 3: the waters are cleansed");

    // R9: phase 1, the Deep Murloc Invaders within 30 yd of Neptulon come first.
    check(OzumatRank(OzumatPhase::One, 44658, 29.0f) == 0, "R9: an invader 29 yd from Neptulon first");
    check(OzumatRank(OzumatPhase::One, 44658, 31.0f) < 0, "R9: one 31 yd away is not ranked");
    check(OzumatRank(OzumatPhase::One, 44715, 5.0f) < 0, "R9: a Mindlasher by Neptulon is not ranked");
    // R10: phase 2, the Vicious Mindlashers phase 1 left, then the Faceless Sappers. The Blight Beasts never end while
    // a sapper lives, so no order names them.
    check(OzumatRank(OzumatPhase::Two, 44715, 50.0f) == 0, "R10: a Mindlasher first, wherever it is");
    check(OzumatRank(OzumatPhase::Two, 44752, 31.0f) == 1 && OzumatRank(OzumatPhase::Two, 44752, 40.0f) == 1,
          "R10: then the sappers that landed by Neptulon");
    // They appear 77 yd above the floor. A bot that ran to one there got the floor under the platform for its spot.
    check(OzumatRank(OzumatPhase::Two, 44752, 82.0f) < 0 && OzumatRank(OzumatPhase::Two, 44752, 40.1f) < 0,
          "R10: one that is still falling is not ranked");
    check(OzumatRank(OzumatPhase::Two, 44841, 5.0f) < 0, "R10: a Blight Beast is not ranked");
    // R10: the tank with nobody to hold waits by Neptulon, in phase 2 only.
    check(TankWaitsByNeptulon(OzumatPhase::Two, true, true), "R10: the tank waits while nobody fights the party");
    check(!TankWaitsByNeptulon(OzumatPhase::Two, true, false), "R10: with somebody to hold it is free to go");
    check(!TankWaitsByNeptulon(OzumatPhase::Two, false, true), "R10: only the tank waits");
    check(!TankWaitsByNeptulon(OzumatPhase::One, true, true) && !TankWaitsByNeptulon(OzumatPhase::Three, true, true),
          "R10: not in phase 1, and phase 3 has its own hold");
    check(OzumatRank(OzumatPhase::Two, 44658, 5.0f) < 0, "R10: invaders are not ranked in phase 2");
    // R11 (amended 2026-12-21): phase 3, Ozumat, from within 20 yd of Neptulon. A melee bot out of his reach, or any
    // bot that cannot see him, first walks to a spot on Neptulon's Ozumat side; melee never path to Ozumat.
    check(OzumatRank(OzumatPhase::Three, 44566, 80.0f) == 0, "R11: Ozumat first in phase 3");
    Point const neptulon{ -146.87f, 981.53f, 230.48f };
    check(KeepsByNeptulon(At(neptulon, 100.0f, 19.0f), neptulon), "R11: 19 yd from Neptulon stays");
    check(!KeepsByNeptulon(At(neptulon, 100.0f, 21.0f), neptulon), "R11: 21 yd from him moves");
    Point const back = TowardNeptulon(At(neptulon, 100.0f, 40.0f), neptulon);
    check(KeepsByNeptulon(back, neptulon) && same(Distance(back, neptulon), 15.0f),
          "R11: it walks back to 15 yd of him, inside the 20 with room to spare");
    check(same(std::atan2(back.y - neptulon.y, back.x - neptulon.x), 100.0f * DEGREE),
          "R11: on its own side of him, toward him");
    // m3: whether a bot is on a spot is measured on the ground: the floor by Neptulon is not at his height everywhere.
    check(same(Distance2d({ 0.0f, 0.0f, 0.0f }, { 3.0f, 4.0f, 12.0f }), 5.0f), "m3: a distance on the ground");
    check(GoesToOzumatSide(true, false, true), "I5/R11: a melee bot out of Ozumat's reach goes to his side");
    check(!GoesToOzumatSide(true, true, true), "I5/R11: one in reach stays");
    check(!GoesToOzumatSide(false, false, true), "I5/R11: a ranged bot that sees him stays");
    check(GoesToOzumatSide(false, true, false) && GoesToOzumatSide(true, true, false),
          "I5/R11: any bot that cannot see him goes");
    // The third sapper spawns about 30 yd from Neptulon, on the far side from Ozumat. Walked back on its own side,
    // melee stand 86.6 yd from him (his window sits 43 yd above the floor), past the core's 82.8 yd melee range.
    Point const ozumat{ -111.39f, 933.09f, 273.88f };
    Point const thirdSapper{ -166.06f, 1005.38f, 230.48f };
    float const meleeRange = CoreMeleeRange(1.5f, 80.0f);
    check(same(meleeRange, 82.83f), "I5: a player's melee range to Ozumat: both reaches and 4/3");
    check(same(CoreMeleeRange(0.0f, 0.0f), 5.0f), "I5: never under the core's 5 yd");
    Point const sapperSide = TowardNeptulon(thirdSapper, neptulon);
    check(Distance(sapperSide, ozumat) > 86.0f && Distance(sapperSide, ozumat) > meleeRange,
          "I5/R11: from the sapper's side of Neptulon, melee cannot reach him");
    std::vector<Point> const ozumatSide = SpotsTowardOzumat(neptulon, ozumat);
    check(same(Distance(ozumatSide[0], neptulon), 8.0f) && same(ozumatSide[0].z, neptulon.z),
          "I5/R11: the first spot is 8 yd from Neptulon, on his floor");
    check(same(std::atan2(ozumatSide[0].y - neptulon.y, ozumatSide[0].x - neptulon.x),
               std::atan2(ozumat.y - neptulon.y, ozumat.x - neptulon.x)),
          "I5/R11: toward Ozumat's point on that floor");
    check(Distance(ozumatSide[0], ozumat) < meleeRange, "I5/R11: from there melee reach him (67.8 yd)");
    check(ozumatSide.size() > 1, "I5/R11: with other spots for when a hazard holds the first");
    for (Point const& spot : ozumatSide)
        check(KeepsByNeptulon(spot, neptulon), "I5/R11: every spot is within 20 yd of Neptulon");

    // R13: a bot left more than 60 yd below or above its leader, on the other floor, takes the elevator.
    check(ElevatorFor(253.7f, 796.5f) == Elevator::Up, "R13: left on the lower floor: up");
    check(ElevatorFor(796.5f, 230.5f) == Elevator::Down, "R13: left on the upper floor: down");
    check(ElevatorFor(250.0f, 305.0f) == Elevator::None, "R13: 55 yd apart is the same floor");
    check(ElevatorFor(796.5f, 806.0f) == Elevator::None, "R13: so is the top's own height");
    // R13: the elevator down stands 30 yd west of where the elevator up puts one down (facing 0 is east).
    Point const down{-190.0f, 806.2f, 799.6f};
    Point const arrival{-160.0f, 802.0f, 796.8f};
    check(ComesDown(arrival, HALF_TURN, true, down), "R13: a leader walking at the elevator down is on the way down");
    check(!ComesDown(arrival, HALF_TURN, false, down), "R13: one that stands is not");
    check(!ComesDown(arrival, 0.0f, true, down), "R13: nor one that walks away from it");
    check(ComesDown(arrival, HALF_TURN * 0.8f, true, down) && !ComesDown(arrival, HALF_TURN * 0.7f, true, down),
          "R13: within 45 degrees of it");
    check(!ComesDown({-145.0f, 806.2f, 796.8f}, HALF_TURN, true, down), "R13: nor one 45 yd off");
    // R13: a creature within 25 yd of the straight way is in it, ahead of the bot and beside it, but not one past that.
    Point const below{-300.0f, 806.0f, 258.0f};
    Point const platform{-215.0f, 806.0f, 258.0f};
    check(!ClearOfWay({-250.0f, 830.0f, 258.0f}, below, platform), "R13: 24 yd beside the way is in it");
    check(ClearOfWay({-250.0f, 832.0f, 258.0f}, below, platform), "R13: 26 yd beside it is clear");
    check(!ClearOfWay({-191.0f, 806.0f, 258.0f}, below, platform) &&
              ClearOfWay({-189.0f, 806.0f, 258.0f}, below, platform),
          "R13: past the platform the distance to it counts");
    check(!ClearOfWay({-324.0f, 806.0f, 258.0f}, below, platform) &&
              ClearOfWay({-326.0f, 806.0f, 258.0f}, below, platform),
          "R13: and behind the bot the distance to the bot");
    check(ClearOfWay({-250.0f, 806.0f, 296.0f}, below, platform), "R13: height counts");
    check(!ClearOfWay({-215.0f, 830.0f, 258.0f}, platform, platform) &&
              ClearOfWay({-215.0f, 832.0f, 258.0f}, platform, platform),
          "R13: on the platform the way is one spot");
    // R13: a tired bot's way up ends once it has come no nearer to the elevator, by 2 yd, for 10 s.
    Climb climb;
    check(climb.GoesOn(40.0f, 1000) && climb.GoesOn(39.0f, 10999), "R13: it has 10 s to get anywhere");
    check(!climb.GoesOn(39.0f, 11000), "R13: and no more: a yard is no way, it may just be pushed about");
    // Given up, it stays so until the bot has rested, or it would swing between going up and drinking.
    check(!climb.GoesOn(30.0f, 16000), "R13: given up, it stays so, nearer or not");
    climb.Waits(17000);
    check(!climb.GoesOn(30.0f, 18000), "R13: and when the way was not free for a moment");
    climb.Waits(27000);
    climb.Waits(36000);
    check(!climb.GoesOn(30.0f, 45000), "R13: or for longer, while the bot is asked");
    check(climb.GoesOn(90.0f, 55001), "R13: asked after more than 10 s it begins anew, from wherever it is");
    check(!climb.GoesOn(90.0f, 65001), "R13: with 10 s again");
    climb.Waits(65002);
    climb.Waits(75003);
    check(climb.GoesOn(90.0f, 75004), "R13: also if the way isn't free at the first question");
    check(!climb.GoesOn(90.0f, 85004), "R13: and again with 10 s");
    climb.End();
    check(climb.GoesOn(90.0f, 85005), "R13: and it begins anew once there was no way up to take");
    climb.End();
    check(climb.GoesOn(40.0f, 100000) && climb.GoesOn(38.0f, 109000) && climb.GoesOn(38.0f, 118999) &&
              !climb.GoesOn(38.0f, 119000),
          "R13: two yards nearer give it 10 s more");
    climb.End();
    check(climb.GoesOn(40.0f, 200000) && climb.GoesOn(60.0f, 204000) && climb.GoesOn(40.0f, 209000) &&
              !climb.GoesOn(40.0f, 210000),
          "R13: a way in circles gets nowhere");
    // A leader who paces about above makes the way free by turns, each time for less than 10 s.
    climb.End();
    check(climb.GoesOn(40.0f, 300000) && climb.GoesOn(40.0f, 306000), "R13: six seconds without getting anywhere");
    climb.Waits(306500);
    climb.Waits(312000);
    check(climb.GoesOn(40.0f, 313000), "R13: the time in which the way is not free doesn't count");
    check(climb.GoesOn(40.0f, 316999) && !climb.GoesOn(40.0f, 317000), "R13: but the six seconds before it do");
    climb.End();
    check(climb.GoesOn(40.0f, 0xFFFFF000u) && climb.GoesOn(40.0f, 5903) && !climb.GoesOn(40.0f, 5904),
          "R13: the clock may start over meanwhile");
    // I4: the walk to the elevator aims at the bottom of the trigger box, where the platform is, not its middle.
    check(same(PlatformZ(256.7f, 6.0f), 253.7f), "I4/R13: a box 6 yd high centred at 256.7 stands on 253.7");
    // R14 (a healer heals Neptulon below 60%) is designed only: it is built if gate C4 fails, with its own test.

    // R15: Unrelenting Agony is an aura Ghur'sha puts on himself, not a cast, so no stock interrupt fires on it; any
    // spell with an interrupt effect that lands ends it. The nearest bot with one ready and in range kicks him. A
    // silence is no interrupt here: he is immune to silences, and Silence, Silencing Shot and Strangulate carry no
    // interrupt effect.
    check(InterruptsAgony("kick") && InterruptsAgony("pummel") && InterruptsAgony("shield bash") &&
              InterruptsAgony("counterspell") && InterruptsAgony("wind shear") && InterruptsAgony("mind freeze"),
          "R15: every class's interrupt ends Unrelenting Agony");
    check(!InterruptsAgony("silence") && !InterruptsAgony("silencing shot") && !InterruptsAgony("strangulate") &&
              !InterruptsAgony("arcane torrent"),
          "R15: a silence does not");
    check(PickInterrupter({}) < 0, "R15: nobody there, nobody kicks");
    check(PickInterrupter({ { 7, 3.0f, false }, { 9, 12.0f, false } }) < 0, "R15: nobody ready, nobody kicks");
    check(PickInterrupter({ { 7, 3.0f, false }, { 9, 12.0f, true }, { 4, 20.0f, true } }) == 1,
          "R15: the nearest ready bot kicks, past a nearer one whose interrupt is down");
    check(PickInterrupter({ { 9, 5.0f, true }, { 4, 5.0f, true } }) == 1,
          "R15: a tie goes to the lower guid, so every bot picks the same one");

    std::cout << "tott rules: ok\n";
    return 0;
}
