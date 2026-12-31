# Throne of the Tides (patches 0094, 0103, 0119, 0122 and 0123)

Throne of the Tides is the second Cataclysm 5-man ported to this server, as map 643.
mod-leeroy scripts its four encounters (`modules/mod-leeroy/src/Dungeons/ThroneOfTheTides/`);
patch 0094 teaches the bots the fights. `PlayerbotAI::ApplyInstanceStrategies` adds the
`cata-tott` strategy on map 643, like every other dungeon strategy. Dispels and healing stay
stock; the one interrupt the strategy adds is Unrelenting Agony's (R15).

The pure rules (the ids, the hazards and their keep-outs, Magma Splash's cone, the target ranks,
the elevator, the interrupter) live in `src/Ai/Dungeon/TOTT/TOTTRules.h` and are tested by
`tests/TottRules.cpp`. The other tests compile real code from the patched module against fakes:
`TottPositionMultiplier.cpp` the position multiplier, `TottTargetMultipliers.cpp` the
forced-target and Absorb Magic multipliers and the school a hit takes, `TottElevator.cpp`
`TottElevatorFor`, `TottRest.cpp` and `EndRest.cpp` patch 0119, `TottStopsMagic.cpp` `TottStopsMagic`, and `InvalidTargetForced.cpp` and
`TottForcedMember.cpp` patch 0103, `TottOzumat.cpp` the Ozumat fight's targets and spots, and
`TottSharedTarget.cpp` phase 2's one target for all. The `patches` workflow builds and runs them all.

## Hazards (R1, R3, R5, R7, R12)

A bot keeps out of each hazard by the radius of the spell it hurts with, read from `SpellInfo`
at run time, plus 1 yd; without the spell, the radius it has in the converted data. Mind Fog is an
area aura, which counts the target's size, so there the bot keeps its own size (`GetObjectSize`,
1.5 yd for a player) plus half a yard. Distances are the core's, in three dimensions.

| Hazard | Spell | Keep-out with the converted data |
|---|---|---|
| Naz'jar's geysers (40597) | Geyser 75700 | 6 yd |
| Ulthok's Dark Fissure (40784) | 76085, 6 yd (below) | 7 yd |
| Earth Shards: a World Trigger 21252 summoned by Erunak (40825) | 84945 | 6 yd |
| Ghur'sha's Mind Fog (40861) | 76230 | 12 yd for a player |
| Phase 2's Blight of Ozumat (44801) | 83561 | 11 yd |

Dark Fissure hits at 6 yd on both difficulties. On normal the fissure's own aura (76066) pulses
76085 at its data radius; on heroic Ulthok's script casts 91375, a 200 yd spell, scaled by the
fissure's size (scale * 300 / 10000: 6 yd at size 1), which is right. 76085's radius gives the
keep-out for both.

Only Erunak's 21252s are shards: the map's own World Triggers, and a 22515 (immune to players,
so it could hit nobody), keep nobody out. Phase 3's Blight (44834) pulses 83608 over the whole
room, so there is nowhere to keep out of. A bot inside a keep-out steps to a yard past it from
the hazard's nearest point: straight away, then turned 22.5 and 45 degrees each way, then 90,
taking the first spot clear of every live hazard, not only the one it is in; if none is clear,
`MoveAway`. For Earth Shards the nearest point is on the line through the shards (the two
farthest apart), taken past both ends, so the step goes square off the line Erunak aimed
wherever along it the bot stands, short of the first shard (by Erunak) or past the last too,
never along it into the next shard or through him. A bot on the line itself has no side of its
own: it tries the side away from where Erunak faces first, then the other side, and only then
along the line. A spot more than 3 yd below the bot counts only if a whole way over the mesh leads
there, no longer than twice the straight distance (0123). That holds for the step out of Magma Splash
too: the ground round that room lies 3 to 8 yd lower. With none left the bot stays, and the log says so
once a minute: `move_no_floor door=step`. A non-tank takes no step into Magma Splash or his 3 yd
ring. The hazards, the geyser dummies (48983) and phase 3's Blight are never targets.

## The fights

| Encounter | What the bots do |
|---|---|
| Lady Naz'jar (40586) | While Waterspout (75683) shields her, nobody attacks her: she is a target exclusion, and the damage dealers attack the nearest Tempest Witch (44404), then the nearest Honor Guard (40633), within 60 yd. The tank holds the adds by threat (stock tank assist). |
| Commander Ulthok (40765) | Dark Fissure only (above). |
| Erunak Stonespeaker (40825) | Magma Splash (76170) is a cone ahead of him: its arc is its `spell_cone` row's (90 degrees in our data; without one, 104 degrees, the arc of its target type, `TARGET_UNIT_CONE_ENEMY_104`), its reach the spell's radius plus the target's size and half a yard, since the cone check counts the target's size (22 yd for a player). The core also hits anyone within 2 yd of him whatever the angle (`IsWithinBoundaryRadius`), so a non-tank keeps 3 yd off him. A non-tank inside either walks out: melee to 4 yd behind him (else 30 degrees either side of that), ranged to the side of the cone it is on, at the distance it had (8 to 20 yd), turned 90 then 135 degrees from his facing, then behind him, then the other side; each spot must also be clear of every live hazard. Earth Shards (above). Once Ghur'sha lets him go he is a friend, and nothing here applies. |
| Mindbender Ghur'sha (40788) | **Enslave (R8):** while a member is charmed by Enslave (76207), every non-healer attacks it until the charm ends; stock healing never heals a charmed member (`PartyMemberToHeal::Check`). **Absorb Magic (R6):** while 76307 is on him, no offensive spell with a magic school is cast at him, and no wand with a magic school either (a wand shot takes its wand's school, as `Spell.cpp` gives it): melee, bows, guns, thrown weapons and physical wands go on; the multiplier reads 76307 off the cast's own target before any lookup. When 76307 comes up while magic is already under way at him (a cast in flight, a channel, an auto-repeating magic wand), the bot stops it (`ACTION_EMERGENCY + 6`), read off its current spells' own targets with no scan; a bolt still the bot's current spell is dropped too. While 76307 is on him and he is among the group's attackers, the bot's pets and guardians with pet controls (the Shadowfiend's summon properties give it the controls) are called back and held passive with the fork's `SetMinionStancesForHold`, and get their own stances back once it ends; a minion its owner left passive stays so. A bot that leaves the map or the strategy while its minions are held does not give their stances back, the residue every fork hold shares (Maraudon, Karazhan, Black Temple). Known residue: DoT ticks already on him, weapon procs and totems still land; so does a bolt already in flight once the bot has begun another cast, and one a pet loosed before the hold; AoE channels with no unit target (Blizzard, Rain of Fire, Hurricane, Volley, Hellfire) go on; guardians without pet controls (Mirror Image, the Gargoyle, the Army of the Dead's ghouls) are not held. The dojo's gate G7 measures whether that heals him enough to matter. **Unrelenting Agony (R15):** 76339 is an aura he puts on himself, not a cast, so no stock interrupt fires on it; any spell with an interrupt effect that lands ends it (mod-leeroy's `SpellHit`). The interrupter is the nearest bot of the group with Kick, Pummel, Shield Bash, Counterspell, Wind Shear or Mind Freeze ready and in range (melee range for melee spells, the spell's range for the rest, as `Spell::CheckRange` measures), ties to the lower GUID, so every bot names the same one. This range is a little stricter than the core's (about 1 yd: `Spell::CheckRange` measures melee with `IsWithinMeleeRange(t, maxRange - 2 * MIN_MELEE_REACH)` and applies `SPELLMOD_RANGE`), and a bot mid-cast is never ready (`SPELL_IN_PROGRESS`); both only make it pick a nearer bot. Silences do not count: he is immune to them, and Silence, Silencing Shot and Strangulate carry no interrupt effect. Mind Fog (above). |
| Ozumat, with Neptulon (40792) | The encounter runs while its boss state (mod-leeroy's `DATA_OZUMAT`, 3) is `IN_PROGRESS`. **Phase 1** (no Ozumat): the damage dealers attack the Deep Murloc Invaders (44658) within 30 yd of Neptulon first (R9); the tank holds them, the Behemoths and the Mindlashers by threat (stock tank assist). **Phase 2** (Ozumat there, not selectable) ends when the three Faceless Sappers (44752) are dead, so the damage dealers attack the Vicious Mindlashers (44715) left from phase 1 first, then the sappers, all of them the same one: the first by guid, so nobody changes target before it is dead (R10, patch 0122). A sapper counts only within 40 yd of Neptulon, in three dimensions: they land 28 to 31 yd from him, and the script lets them fall from 77 yd above the floor, where a bot's way ends on the ground under the platform. A dealer that can't see that one takes the next. No order names the Blight Beasts (44841), which come without end while a sapper lives; a dealer that sees neither a Mindlasher nor a sapper falls back to the usual choice, which can be a Beast. The tank holds the Beasts and what phase 1 left by threat (stock tank assist). With nobody fighting the party it waits within 20 yd of Neptulon, walking back to 15 yd like phase 3's bots, and neither builds nor avoids threat on a sapper, since they fight nobody but Neptulon. Phase 2's Blight (above). **Phase 3** (Ozumat selectable): everyone attacks Ozumat (44566) from within 20 yd of Neptulon (R11, amended 2026-12-21): no stock move or close-to-cast runs, and melee never path to Ozumat. A melee bot out of his melee reach (the core's: both combat reaches plus 4/3 yd, in three dimensions; 82.8 yd for a player, his window sits 43 yd above the floor), or any bot without line of sight to him, first walks along the navmesh to Neptulon's Ozumat side: 8 yd from him toward Ozumat's point on that floor, else turned 30 degrees either way, 14 or 4 yd straight on, or turned 60 degrees, the first clear of every live hazard; within 2 yd of one of them, measured on the ground, it stays. From the third sapper's side of Neptulon melee would stand 86.6 yd from Ozumat; from the first spot, 67.8 yd. Otherwise a bot more than 20 yd from Neptulon walks back to 15 yd from him on its own side, if that spot is clear. The sappers and Ozumat keep `CANNOT_ENTER_COMBAT`, so no attacker list holds them: the strategy targets them by entry. |

A target a rule gives (R2, R8-R11) must be alive, selectable, hostile and in line of sight;
while one exists `dps assist`, `tank assist` and `dps aoe` are held so they do not pull the bot
back to the usual choice every tick. Healers get no target from R2 or R9-R11. The tank gets
none from R2, R9 or R10 (it holds those adds by threat), and gets R8's and R11's.

Patch 0103 makes R8's target stick. "Invalid target" refuses a charmed teammate, so a bot put on
the enslaved member was taken off again on the next tick, all through the enslave. The strategy now
names that member (`Strategy::GetForcedTarget`, read by the value `encounter forced target`), and
"invalid target" accepts that exact unit as the bot's current target while it is visible and open to
attack by the core's own check. Three clauses would refuse the member (a charmed player of the bot's
own faction, a player without a PvP flag, a zone where playerbots may not fight players). A few more
would refuse a member who is also polymorphed, feared, in Cyclone or Banish, or immune to all damage:
hits are what frees them, and R8 would name them again on the next tick. A bot whose strategies force
no target never reads the value. Nothing is kept between reads, so once the charm ends the old rule
applies at once. The other rules' targets are creatures the old rule accepts, and are not named.

What is already under way when the charm ends still lands on the freed member: damage over time, the
rest of a channel, and an Auto Shot or wand bolt in flight. Nothing takes the party's effects off
them; the public Cataclysm scripts that end this charm remove only its own auras. While it lasts the
member is an enemy like any other, so a mage's Spellsteal and a shaman's Purge can take their buffs.

A bot that hits the enslaved member gets the core's ordinary PvP flag, for about five minutes after
its last hit. On a PvP realm everyone in this dungeon carries it anyway.

## The elevator (R13)

The jellyfish elevator cannot run, so the Cataclysm conversion puts two area triggers in its
place (30000 up, a box over the platform at the bottom; 30001 down, on the top stop's east rim:
the jellyfish is spawned only at the bottom, so nothing stands in the shaft at the top). Each box is
8 yd high with its bottom face 2 yd below its floor, so a player standing there is inside it, not
on its face. A bot more than 60 yd below or above its group leader, on the
same instance and not told to stay (the `stay` strategy, in or out of combat), walks along the
navmesh to the floor under the box's centre (`Map::GetHeight` in the bot's phase, which counts the
elevator's own platform; the box's bottom if no floor is found) and, once within 3 yd of the box,
takes the trigger's own `areatrigger_teleport` row. Without the trigger and its teleport row nothing happens. A
summon from the leader (`SummonAction`) still runs.

A bot left below goes up before it eats or drinks (patch 0119). Its walk answers false on every tick
after the first, since the same move is under way, and the engine then came to "drink", which stopped
the walk and kept the bot from asking any trigger for 10 to 27 s, with the group split over two floors.
`TottRestMultiplier` holds food and drink meanwhile, and a bot that sat down before its leader went up
gets up: `Strategy::EndsRest`, asked by `PlayerbotAI::EndRestEarly` for a seated bot whose strategies
may end a rest (`MayEndRest`). It rests as before in combat, while its leader is dead or on the way
down (walking at the elevator down within 40 yd of it), and while a living hostile creature it can see
stands within 25 yd of the straight line to the elevator. A bot left above rests above first, as before.
The hold ends by itself: a bot that comes no nearer to the elevator, by 2 yd, for 10 s (no path, held
fast, or an elevator that doesn't take it up) rests where it is. Time in which the way isn't free doesn't
count. Given up, it stays so until the bot has rested (it hasn't wanted a rest for 10 s) or its leader is
on its floor again; a leader who paces about above, or a creature that walks by, changes nothing
(`TottRules::Climb`). All this holds under a real player as leader too, and the chat orders "drink" and
"eat" aren't obeyed below either while the leader is above. There is no switch for it.

`Map::GetHeight` looks down from the box's centre, so each centre must stand above the floor it
serves. The rows as first staged did not: 30000's centre was below the platform's walkable top and
30001's hung over the open shaft, so the probe could not find either floor, and the walk aimed below
it or at the box's bottom. The rows now stand on the floors of the dungeon's movement maps (the
platform's top at z 262.4, the rim at z 797.2-798.0, the arrivals at z 796.8 and 262.3), and the
bots follow them with no code change.

A clear resumed mid-instance (dungeon-clear patch 0015, after `dc on` or a world restart) goes on
from the instance's own boss states. They say what is finished, not which floor the party is on,
and each elevator's anchor is out of reach from the floor it goes to: a clear resumed upstairs
between Naz'jar and Ulthok passes up the elevator with one `dc skip`, one resumed downstairs
between Ulthok and Ghur'sha passes down the elevator with one, and one resumed upstairs before
Naz'jar passes the first invaders and up the elevator with two.

## Priorities and holds

Magic under way at Ghur'sha `ACTION_EMERGENCY + 6`; hazard step `ACTION_EMERGENCY + 5`; Magma
Splash `ACTION_EMERGENCY + 4`; Agony's interrupt `ACTION_RAID + 3`; a rule's target
`ACTION_RAID + 2`; to Neptulon `ACTION_RAID + 1`; the elevator `ACTION_RAID`.
`TottPositionMultiplier` holds every stock `MovementAction` and reach-spell action while the bot
is in a keep-out or Magma Splash, in phase 3 of Ozumat, or on its way to the elevator, and phase
2's tank while nobody fights the party; target
picking (`AttackAction`), `AvoidAoeAction` and a summon (`SummonAction`) always pass. Steps out
of a hazard or Magma Splash are cut short where something blocks the straight line; the walks to
Neptulon and to the elevator follow the navmesh.

The triggers look creatures up by entry each tick, like Blackrock Caverns' (patch 0092), only on
map 643; the hazard scans (five grid searches around each bot) follow that pattern, and the
dojo's `pmon` receipt is their measure. Neptulon and Ozumat are the exception: found once, each
is read by his GUID, kept for each instance, and while one is missing the instance looks for him
at most once a second; a bot more than 200 yd from Neptulon is not in his fight. Each bot checks
its line of sight to Ozumat at most once a second. The trigger for magic under way at Ghur'sha
reads the bot's current spells, and Ghur'sha by GUID from its attacker list, with no lookup. A
Magma Splash step scans the hazards once for every spot it weighs.

## Limits and open questions (dojo)

None of this has run in game. The checklist for the dojo gates (plan Task 10):

- Hazards: whether a bot that finds no clear spot walks out through `MoveAway`, and whether a
  step cut short by a wall leaves it inside.
- Erunak: whether melee reach him from 4 yd behind; whether ranged spots stay in line of sight.
- Ghur'sha: whether every Enslave is now broken at half health before its 20 s are up, whether the
  bots let the member go once the charm ends, and whether the freed member lives through what was
  under way (patch 0103); whether a held caster with a magic wand idles the whole of Absorb Magic;
  whether DoT ticks, procs, totems, bolts in flight, AoE channels or guardians without pet
  controls heal him enough to matter (G7); that the picked interrupter's kick lands (a dodge or
  parry gives no `SpellHit`, and the next tick picks again once its interrupt is on cooldown).
- Ozumat: whether melee reach Ozumat and every bot sees him from the spots on Neptulon's
  Ozumat side in phase 3 (plan finding 4; R14 is built only if gate C4 fails).
- Elevator: whether the navmesh path ends on the platform inside the lowered box, and whether
  playerbots' own far-follow teleports bots across first (gate G11).
