// Patch 0094: the pure rules of Throne of the Tides' bot strategy, compiled from the applied module's TOTTRules.h.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <stdexcept>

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
    check(!InCone(erunak, facing, At(erunak, 0.0f, 21.5f), ConeArc(90), splash), "R4: beyond 21 yd is out of it");
    check(InCone(erunak, 3.14159265f, At(erunak, 180.0f, 5.0f), ConeArc(90), splash), "R4: the cone turns with him");
    check(!InCone(erunak, facing, At(erunak, 180.0f, 5.0f), ConeArc(90), splash), "R4: behind him is safe");
    check(!InCone(erunak, facing, At(erunak, 180.0f, 3.5f), ConeArc(90), splash),
          "R4: melee behind him at 3.5 yd is safe");
    check(InCone(erunak, facing, At(erunak, 180.0f, 2.5f), ConeArc(90), splash), "R4: 2.5 yd behind him is hit");
    check(!InCone(erunak, facing, At(erunak, 50.0f, 3.1f), ConeArc(90), splash) &&
              InCone(erunak, facing, At(erunak, 50.0f, 2.9f), ConeArc(90), splash),
          "R4: the 3 yd ring holds on every bearing");
    check(StandsClearOfCone(false) && !StandsClearOfCone(true), "R4: every non-tank keeps out, the tank stays");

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
    // R10: phase 2, the Faceless Sappers, then the Blight Beasts.
    check(OzumatRank(OzumatPhase::Two, 44752, 50.0f) == 0, "R10: sappers first, wherever they are");
    check(OzumatRank(OzumatPhase::Two, 44841, 50.0f) == 1, "R10: then Blight Beasts");
    check(OzumatRank(OzumatPhase::Two, 44658, 5.0f) < 0, "R10: invaders are not ranked in phase 2");
    // R11: phase 3, Ozumat, from within 20 yd of Neptulon.
    check(OzumatRank(OzumatPhase::Three, 44566, 80.0f) == 0, "R11: Ozumat first in phase 3");
    Point const neptulon{ -146.87f, 981.53f, 230.48f };
    check(KeepsByNeptulon(At(neptulon, 100.0f, 19.0f), neptulon), "R11: 19 yd from Neptulon stays");
    check(!KeepsByNeptulon(At(neptulon, 100.0f, 21.0f), neptulon), "R11: 21 yd from him moves");
    Point const back = TowardNeptulon(At(neptulon, 100.0f, 40.0f), neptulon);
    check(KeepsByNeptulon(back, neptulon) && same(Distance(back, neptulon), 15.0f),
          "R11: it walks back to 15 yd of him, inside the 20 with room to spare");
    check(same(std::atan2(back.y - neptulon.y, back.x - neptulon.x), 100.0f * DEGREE),
          "R11: on its own side of him, toward him");

    // R13: a bot left more than 60 yd below or above its leader, on the other floor, takes the elevator.
    check(ElevatorFor(253.7f, 796.5f) == Elevator::Up, "R13: left on the lower floor: up");
    check(ElevatorFor(796.5f, 230.5f) == Elevator::Down, "R13: left on the upper floor: down");
    check(ElevatorFor(250.0f, 305.0f) == Elevator::None, "R13: 55 yd apart is the same floor");
    check(ElevatorFor(796.5f, 806.0f) == Elevator::None, "R13: so is the top's own height");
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
