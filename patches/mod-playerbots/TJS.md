# Temple of the Jade Serpent (patches 0097 and 0132)

Temple of the Jade Serpent is the first Mists of Pandaria 5-man ported to this server, as map 960.
mod-leeroy scripts its four encounters (`modules/mod-leeroy/src/Dungeons/TempleOfTheJadeSerpent/`);
patch 0097 teaches the bots the fights. `PlayerbotAI::ApplyInstanceStrategies` adds the `mop-tjs`
strategy on map 960, like every other dungeon strategy. Healing and interrupts stay stock; the one
dispel the strategy adds is Touch of Nothingness's (R10).

The pure rules (the ids, the hazards and their keep-outs, the volleys, the target ranks, the pool's
floor) live in `src/Ai/Dungeon/TJS/TJSRules.h` and are tested by `tests/TjsRules.cpp`. The other
tests compile real code from the patched module against fakes: `TjsPositionMultiplier.cpp` the
position multiplier, `TjsWashAway.cpp` `TjsWashAwayUp`, `TjsLeaveHazard.cpp` the hazard step and
its least-bad fallback, and `TjsWorld.cpp` the hazard scans, steps, climb out of the pool, targets,
dispel, exclusions, forced-target multiplier and the rest beside a pool in a fake world.
`WalkRefused.cpp` and `NoFloorDoor.cpp` hold who asks a strategy about a walk. The `patches` workflow
builds and runs them all.

Each check reads the encounter's boss state first (mod-leeroy's `DATA_WISE_MARI` 0,
`DATA_LOREWALKER` 1, `DATA_LIU` 2 and `DATA_SHA_OF_DOUBT` 3, through `EncounterHelpers::IsBossInProgress`),
so outside a running encounter no trigger looks at the world, except for Sha Residue (patch 0132,
below). The bosses are read by the GUIDs the instance keeps (`GetGuidData`), not looked for.

## Hazards (R2, R3, R7)

A bot keeps out of each hazard by the radius of the spell it hurts with, read from `SpellInfo` at
run time, plus 1 yd; without the spell, the radius it has in the converted data. A spell a creature
casts at a spot hits a target whose middle is within its radius; a dynamic object's aura (Sha
Residue) reaches a target whose edge is, so for it the bot keeps its own size and half a yard
instead of the yard, as Throne of the Tides does. Distances are the core's, in three dimensions,
except a wave's path, which runs along the floor.

| Hazard | Spell | Keep-out with the converted data |
|---|---|---|
| Hydrolance, Left and Right: five fixed spots on that side of Wise Mari (56448) | 106105 | 6 yd |
| Hydrolance, Bottom: every Hydrolance trigger (56542) within 50 yd of Mari | 106267 | 9 yd |
| Hydrolance's pulse: 7 spots along the volley's facing, from Mari's combat reach out every 2 yd (16.5 to 28.5 yd from her) | 106104 | 4.5 yd |
| Sha Residue: the pool each Corrupt Living Water (56511, and 59873 in front of Mari) leaves where it dies, a dynamic object | 106653 | 7 yd for a player (5, its 1.5 yd size and half a yard) |
| Liu's Jade Fire (56893) | 107110 | 4.5 yd |
| A Serpent Wave (56789): 5 yd either side of its path, from where it is to 100 yd ahead | none | 5 yd |

A volley is coming while Mari casts its warning (106055, 4 s) or carries its pulse (106098). It is
the one mod-leeroy's `DATA_HYDRO_PHASE` (13) names (1 Bottom, 2 Left, 3 Right), read through the
instance script; with no answer, the one whose facing (Left 5.25, Right 3.55, Bottom 1.23 radians)
is nearest hers, since she turns to it as she starts it. Each pulse tick lands at her combat reach
plus 2 yd a tick, because the core's `GetNearPoint2D` adds the caster's reach. The side or bottom
hits land 250 ms after the pulse drops, on her next update, so the volley seen coming stays a
hazard 750 ms after it was last seen; by then the instance names the next volley, so the one held
is the one seen, not read again. A bot in any keep-out steps to the nearest spot
clear of every live hazard, not only the one it stands in: rings 4, 7, 10, 13 and 16 yd around it,
each tried straight away from the keep-out it stands in, then turned 45 and 90 degrees each way,
then 135, then back (out of a wave's path, square off the way it runs). A step is cut short where
something blocks the straight line, and the spot the walk then ends on is the one that must be clear.
When no such end is clear, the bot weighs those ends and takes the one farthest from the nearest live
hazard's edge, but only if that beats where it stands (2026-12-22). It logs this once per hazard per
bot: `tjs_hazard_step reason=least_bad bot= hazard= guid= from= to=`. `hazard` is the spell for
Hydrolance and Sha Residue, or the creature's entry for Jade Fire and a wave; `guid` is the creature's
low GUID, or 0 for a fixed spot or a pool; `from` and `to` are the yards outside the nearest edge
(below 0 inside it) where the bot stands and where it steps. The triggers (56542, 56861, 56789,
56893) are never targets.

### Resting beside Sha Residue (patch 0132)

The waters in front of Mari leave a pool as well, 60 s long and about 1,500 health a second, just
where the group rests. So a pool counts everywhere in the temple, whatever encounter runs:

- A bot in one steps out, as in her fight, and one that eats or drinks there stops first (`EndsRest`).
- While a bot has no fight, no walk takes it into one: `MoveTo` and `Follow` ask the strategy
  (`RefusesWalkTo`) where the walk ends. That covers the loot in the pool's middle, the place beside
  the leader and dungeon-clear's moves. What a walk only crosses does not count, a forced move is not
  asked, and a bot standing in a pool may take any way out.
- The tank's own way stays open, loot and following excepted: dungeon-clear calls a step refused 8
  times stuck, and leaves a foe the tank gets no nearer to in 8 s alone for 60 s. Instead the tank
  waits while it stands within 5 yd of a pool's keep-out and has no fight.

Each way into a pool is one line in the log: `tjs_pool_entered bot= x= y= times= combat=`, with the
bot's low GUID, the pool's middle, how often this bot has gone into this pool, and whether it was in
combat. The count starts again when the pool has gone or the bot has been more than 30 yd away; to
count a run, count the lines.

A follow already under way can still carry a bot in when its leader moves on. The step takes it out,
and the next follow is refused.

## The fights

| Encounter | What the bots do |
|---|---|
| Wise Mari (56448) | **R1:** the damage dealers and the tank attack the Corrupt Living Water (56511) first, then the droplets it splits into (56658 summoned by a 56511; a 56658 the room spawned is trash, no part of the order). **R2, R3:** above. **R4:** while Mari carries Wash Away (106331, a self-aura, not a channel), a bot whose height is at or below the wading pool's top (z 174.45; the wading pool's floor is at 174.16-174.17, the lower pool's at 170.19-170.21, the walkway's at 174.70) walks to a dry spot (along a navmesh path where the core finds one, to its end if the path is partial, else straight), one whose floor (`Map::GetHeight` from 5 yd above the walkway, in the bot's phase) is above 174.45 and clear of every live hazard: first on a ring in reach of Mari (her combat reach and its own, less a yard), from straight behind her round to her front, 30 degrees a step, the left first; else the nearest about the bot, rings 5 to 25 yd, from straight away from Mari round the full circle. Mari turns all through Wash Away, so the climb keeps its spot while the spot stays clear and the bot walks to it; a bot standing still in the pool has stopped short of it (a partial path's end, or a move refused) and picks afresh, and so does a climb broken off for 2 s. With no dry spot anywhere, nothing holds the bot in the pool. |
| Lorewalker Stonestep (56843) | **The suns (R5):** ranged attack the suns (56915) once they can be selected, then the Haunting Shas (58856); melee and the tank attack the Haunting Shas first; then everyone attacks Zao (58826). **The trial (R6):** a damage dealer leaves Strife (59051) or Peril (59726) once it has 8 or more stacks of Intensity and the living other has fewer, and attacks the other; the tank keeps both. |
| Liu Flameheart (56732) | **R7:** above. **R8:** once Yu'lon (56762) can be hit, the damage dealers and the tank attack her. |
| Sha of Doubt (56439) | **R9:** while Bounds of Reality (117665) is on him, he is a target exclusion and the figments fall by their member's role: the healer's first, then the damage dealers', then the tank's. A figment's member is its summoner (each member casts 106936 on itself). **R10:** a healer with Dispel Magic or Cleanse takes Touch of Nothingness (106113) off a member within that dispel's own range (from `SpellInfo`) and in sight. In 3.3.5 only priests (Dispel Magic) and paladins (Cleanse) take Magic off a friend: a shaman's Cleanse Spirit and a druid's cures do not, so a group healed by neither keeps it on. |

A target a rule gives (R1, R5, R6, R8, R9) must be alive, selectable, attackable, hostile and in
line of sight; while one exists `dps assist`, `tank assist` and `dps aoe` are held so they do not
pull the bot back to the usual choice every tick. Healers get no target from any rule.

## Priorities and holds

Hazard step `ACTION_EMERGENCY + 5`; out of the pool `ACTION_EMERGENCY + 4`; Touch of Nothingness's
dispel `ACTION_DISPEL + 1`; a rule's target `ACTION_RAID + 2`. `TjsPositionMultiplier` holds every
stock `MovementAction` and reach-spell action while the bot stands in a keep-out, or in the pool
under Wash Away while a dry spot is found. On dry floor under Wash Away it refuses every formation
move (`CombatFormationMoveAction`: set behind, tank face), since the beam turns and her turning
would walk melee in, and a stock reach move or charge that would end in the pool: a reach move
stops at its range past both combat reaches (`MovementAction::ReachCombatTo`), a charge
(`CastReachTargetSpellAction`) at the target's edge. Target picking (`AttackAction`),
`AvoidAoeAction` and a summon (`SummonAction`) always pass.

The scans follow Throne of the Tides' (patch 0094) and run only while their encounter's boss state
is `IN_PROGRESS`: Mari's fight scans the dynamic objects within 30 yd for Sha Residue, and the
Hydrolance triggers around Mari during a Bottom volley only; Liu's scans for puddles (30 yd) and
waves (105 yd); a rule's target is looked for by entry within 60 yd. Under Wash Away, each move the
multiplier rates runs the dry-spot search (a live-hazard scan and up to 72 floor probes; the first
ring spot usually answers). The dojo's `pmon` receipt is their measure; a per-tick cache is on the
polish list.

## Limits and open questions (dojo)

None of this has run in game. The checklist for the dojo gates (plan Task 10):

- Hydrolance: whether the bots are out before the volley lands (the warning is 4 s); whether a
  step cut short by a wall leaves a bot inside; how often a bot is boxed in (`reason=least_bad`),
  and whether the least-bad step takes it out of the hit; whether a step out of a side zone lands
  a bot in the pools' Corrupted Waters or drops it 4 yd into the lower pool (outside R1-R10).
- Wash Away: whether the walkway spot the floor probe finds is reachable along the navmesh from
  both pools (the probe starts 5 yd above the walkway, so it can find a raised rim), whether a
  partial path strands a bot that picks the same spot again, and whether every bot is out before
  it is washed; whether "behind her first" sends a bot through the pool's middle past dry floor
  close by; what else in the pools hurts a bot that waits there for a dry spot.
- The trial: whether holding at 8 stacks keeps Strife and Peril within the encounter's limit.
- Liu: whether a bot stepping square off a wave's path clears it in time.
- Sha of Doubt: whether the figments' summoner is still their member when the bots look (a member
  who died or left leaves its figment ranked as a damage dealer's).
