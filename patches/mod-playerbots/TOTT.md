# Throne of the Tides (patch 0094)

Throne of the Tides is the second Cataclysm 5-man ported to this server, as map 643.
mod-leeroy scripts its four encounters (`modules/mod-leeroy/src/Dungeons/ThroneOfTheTides/`);
patch 0094 teaches the bots the fights. `PlayerbotAI::ApplyInstanceStrategies` adds the
`cata-tott` strategy on map 643, like every other dungeon strategy. Dispels and healing stay
stock; the one interrupt the strategy adds is Unrelenting Agony's (R15).

The pure rules (the ids, the hazards and their keep-outs, Magma Splash's cone, the target ranks,
the elevator, the interrupter) live in `src/Ai/Dungeon/TOTT/TOTTRules.h` and are tested by
`tests/TottRules.cpp`; `tests/TottPositionMultiplier.cpp` compiles the real
`TottPositionMultiplier::GetValue` against fake triggers. The `patches` workflow builds both
against the patched module.

## Hazards (R1, R3, R5, R7, R12)

A bot keeps out of each hazard by the radius of the spell it hurts with, read from `SpellInfo`
at run time, plus 1 yd; without the spell, the radius it has in the converted data. Distances are
the core's, in three dimensions.

| Hazard | Spell | Keep-out with the converted data |
|---|---|---|
| Naz'jar's geysers (40597) | Geyser 75700 | 6 yd |
| Ulthok's Dark Fissure (40784) | its pulse 76085, cast with no radius mod | 7 yd |
| Earth Shards: a World Trigger 21252 summoned by Erunak (40825) | 84945 | 6 yd |
| Ghur'sha's Mind Fog (40861) | 76230 | 11 yd |
| Phase 2's Blight of Ozumat (44801) | 83561 | 11 yd |

Only Erunak's 21252s are shards: the map's own World Triggers, and a 22515 (immune to players,
so it could hit nobody), keep nobody out. Phase 3's Blight (44834) pulses 83608 over the whole
room, so there is nowhere to keep out of. A bot inside a keep-out steps out away from the hazard
to a yard past it, trying the straight line, then 22.5, 45 and 90 degrees each way, else
`MoveAway`. The hazards, the geyser dummies (48983) and phase 3's Blight are never targets.

## The fights

| Encounter | What the bots do |
|---|---|
| Lady Naz'jar (40586) | While Waterspout (75683) shields her, nobody attacks her: she is a target exclusion, and the tank and damage dealers attack the nearest Tempest Witch (44404), then the nearest Honor Guard (40633), within 60 yd. |
| Commander Ulthok (40765) | Dark Fissure only (above). |
| Erunak Stonespeaker (40825) | Magma Splash (76170) is a cone ahead of him: its arc is its `spell_cone` row's (90 degrees in our data; 60, the core's default, without one), its reach the spell's radius plus 1 yd (21 yd). The core also hits anyone within 2 yd of him whatever the angle (`IsWithinBoundaryRadius`), so a non-tank keeps 3 yd off him. A non-tank inside either walks out: melee to 4 yd behind him (else 30 degrees either side of that), ranged to the side of the cone it is on, at the distance it had (8 to 20 yd), turned 90 then 135 degrees from his facing, then behind him, then the other side. Earth Shards (above). Once Ghur'sha lets him go he is a friend, and nothing here applies. |
| Mindbender Ghur'sha (40788) | **Enslave (R8):** while a member is charmed by Enslave (76207), every non-healer attacks it until the charm ends; stock healing never heals a charmed member (`PartyMemberToHeal::Check`). **Absorb Magic (R6):** while 76307 is on him, no offensive spell with a magic school is cast at him, and no wand with a magic school either (a wand shot takes its wand's school, as `Spell.cpp` gives it): melee, bows, guns, thrown weapons and physical wands go on. **Unrelenting Agony (R15):** 76339 is an aura he puts on himself, not a cast, so no stock interrupt fires on it; any spell with an interrupt effect that lands ends it (mod-leeroy's `SpellHit`). The interrupter is the nearest bot of the group with Kick, Pummel, Shield Bash, Counterspell, Wind Shear or Mind Freeze ready and in range (melee range for melee spells, the spell's range for the rest, as `Spell::CheckRange` measures), ties to the lower GUID, so every bot names the same one. Silences do not count: he is immune to them, and Silence, Silencing Shot and Strangulate carry no interrupt effect. Mind Fog (above). |
| Ozumat, with Neptulon (40792) | The encounter runs while its boss state (mod-leeroy's `DATA_OZUMAT`, 3) is `IN_PROGRESS`. **Phase 1** (no Ozumat): the tank and damage dealers attack the Deep Murloc Invaders (44658) within 30 yd of Neptulon first (R9). **Phase 2** (Ozumat there, not selectable): the Faceless Sappers (44752) first, then the Blight Beasts (44841) (R10); phase 2's Blight (above). **Phase 3** (Ozumat selectable): everyone attacks Ozumat (44566) from where they stand (R11): no stock move or close-to-cast runs, and a bot more than 20 yd from Neptulon walks back to 15 yd from him on its own side. The sappers and Ozumat keep `CANNOT_ENTER_COMBAT`, so no attacker list holds them: the strategy targets them by entry. |

A target a rule gives (R2, R8-R11) must be alive, selectable, hostile and in line of sight;
while one exists `dps assist`, `tank assist` and `dps aoe` are held so they do not pull the bot
back to the usual choice every tick. Healers get no target from R2 or R9-R11.

## The elevator (R13)

The jellyfish elevator cannot run, so the Cataclysm conversion puts two area triggers in its
place (30000 up, over the platform at the bottom; 30001 down, at the top). A bot more than 60 yd
below or above its group leader, on the same instance, walks to the trigger's middle and, once
within 3 yd of its box, takes the trigger's own `areatrigger_teleport` row. The slack covers a
platform that sits a little below the box; without the converted triggers nothing happens.

## Priorities and holds

Hazard step `ACTION_EMERGENCY + 5`; Magma Splash `ACTION_EMERGENCY + 4`; Agony's interrupt
`ACTION_RAID + 3`; a rule's target `ACTION_RAID + 2`; back to Neptulon `ACTION_RAID + 1`; the
elevator `ACTION_RAID`. `TottPositionMultiplier` holds every stock `MovementAction` and
reach-spell action while the bot is in a keep-out or Magma Splash, in phase 3 of Ozumat, or on
its way to the elevator; target picking (`AttackAction`) and `AvoidAoeAction` always pass.

The triggers look creatures up by entry each tick, like Blackrock Caverns' (patch 0092), only on
map 643.

## Limits and open questions (dojo)

None of this has run in game. The checklist for the dojo gates (plan Task 10):

- Hazards: whether the step out ever ends inside another hazard, and whether a bot that finds
  no free spot walks out through `MoveAway`.
- Erunak: whether melee reach him from 4 yd behind; whether ranged spots stay in line of sight.
- Ghur'sha: whether the bots let the enslaved member go once the charm ends (their current
  target turns friendly); whether a held caster with a magic wand idles the whole of Absorb
  Magic; that the picked interrupter's kick lands (a dodge or parry gives no `SpellHit`, and the
  next tick picks again once its interrupt is on cooldown).
- Ozumat: whether Ozumat is in line of sight and reach from Neptulon's platform in phase 3
  (plan finding 4; R14 is built only if gate C4 fails); whether phase 1's invader rank pulls
  the tank off the Mindlashers.
- Elevator: whether the platform stands inside the trigger box with the 3 yd slack, and whether
  playerbots' own far-follow teleports bots across first (gate G11).
