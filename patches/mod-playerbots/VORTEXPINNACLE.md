# The Vortex Pinnacle (patches 0101 and 0123)

The Vortex Pinnacle is a Cataclysm 5-man for this server, as map 657. Patch 0101 teaches the bots
its three bosses and its trash. It needs mod-leeroy's scripts for them (#754,
`modules/mod-leeroy/src/Dungeons/VortexPinnacle/`) and does nothing without them.
`PlayerbotAI::ApplyInstanceStrategies` adds the `cata-vortex-pinnacle` strategy
on map 657, like every other dungeon strategy. Healing, dispels and interrupts stay stock.

The pure rules (the ids, the keep-outs and keep-ins, the sweep, the cones, the triangle, the drag
spot, the gale's shooter, the steps) live in `src/Ai/Dungeon/VORTEXPINNACLE/VORTEXPINNACLERules.h`
and are tested by `tests/VortexPinnacleRules.cpp`. The other tests compile real code from the patched
module against fakes: `VortexPinnaclePositionMultiplier.cpp` the position multiplier and the follow
or reach move's end it predicts; `VortexPinnacleWorld.cpp` the encounter wiring: the five hazard
scans, the boss and tank lookups, the per-tick cache, the stop for a keep-out that just came up, the
follow end, the Skyfall Star, the drag out of a Healing Well, the gale's shooter, the target
exclusions, the spell listener and the actions. The `patches` workflow builds and runs them on the
tree with the dojo series applied.

Each boss's check reads its encounter's boss state first (mod-leeroy's `DATA_GRAND_VIZIER_ERTAN` 0,
`DATA_ALTAIRUS` 1 and `DATA_ASAAD` 2, through `EncounterHelpers::IsBossInProgress`), and the bosses
are read by the GUIDs the instance keeps (`GetGuidData`), not looked for. The Young Storm Dragons
and the Howling Gales are trash and need no boss state; a gale's phase is the instance's data under
the gale's spawn id (5404055 and 5404056), as mod-leeroy publishes it.

"The tank" is the group's main tank (`PlayerbotAI::IsMainTank`), so a second tank spec dealing
damage keeps the non-tanks' rules.

## Keep-outs and keep-ins (R1 to R5)

A radius is read from `SpellInfo` at run time, the spell's effect radius or value; without the
spell, the source's own. The source gives each target of an effect its own radius and 3.3.5 holds
one an effect, so converted data can carry the wrong one: the gales' knockbacks name 50000 yd first
and 17 or 5 yd second. So a radius past its rule's ceiling, how far the rule's scan looks (60 yd for
Ertan, the dragons and the gales, 120 yd for Altairus), is not used: the rule keeps the source's own
and logs it once a spell: `vp_radius_fallback spell= effect= radius= ceiling=`. A keep-out is that
radius and 1 yd; a cone reaches a target whose edge is in it, so a cone's reach is its radius and
the bot's own size and half a yard. A cone's arc is its `spell_cone` row's, read with
`SpellMgr::GetSpellCone`, else 120 degrees; within 3 yd of its caster a cone hits whatever the
angle. A keep-in is its radius less 1 yd.

| Hazard | Spell | Who | With the converted data |
|---|---|---|---|
| Ertan's keep-in: within 25 yd of him, measured flat as mod-leeroy's 86284 script measures it | 86284's value | everyone | 24 yd, flat |
| Ertan's Vortex (46007): round it, and round the way it sweeps in the next second while its spline runs (entry 6) | 86292, read through the trigger of the vortex's aura 86267 (entry 1) | everyone | 4 yd |
| Storm's Edge's knockback round Ertan, from 86329's cast (or its aura) until 86310 has come and gone (entry 2) | 86311, effect 1 | everyone | 6 yd |
| Safe Area's keep-in round the stalker (42844) that owns the aura, by the enemy aura's own measure: 3D, the stalker's size left out, the bot's counted (entry 7) | 88350 | everyone | 49 yd and the bot's size |
| Chilling Breath's cone, from Altairus toward the breath's target, from its cast start (entry 3) | 88308, its effects' largest radius (effect 1's, the cone's damage) | everyone but its target | 120 degrees, 80 yd and the bot's size and half a yard |
| Asaad's triangle: a yard inside every edge of the triangle of the three storm targets (46387) his AI names, flat, from the Unstable Grounding Field's (46492) appearance, or the Grounding Field (47000) it becomes, until Supremacy (86930) ends | 87553 | everyone | the corners' own spots |
| Chilling Blast's cone, from a Young Storm Dragon (45919) toward its cast's target, else ahead, while it casts it | 88194 | non-tanks | 120 degrees, 50 yd and the bot's size and half a yard |
| A Howling Gale (45572) that is not quiet: its knockback and 2 yd, flat (entry 4) | 85159 strong, 85085 weak | everyone | 19 yd strong, 7 yd weak, none quiet |

86310 falls due as 86329 ends, but Ertan first finishes a Lightning Bolt he is casting (1.5 s, or
1.95 s under a 30% cast slow), and meanwhile neither is on him. The bots remember when 86329 was
last up and keep the knockback's ring for 3 s after it, or until 86310 comes, so nobody walks back in
between the two.

Distances are the core's, in three dimensions, except Ertan's keep-in, the triangle and the gales,
which are flat. The triangle needs all three corners: with one the AI cannot name, or with Asaad's
AI off, there is none. A gale whose phase the instance has not published counts as strong, the
instance's own default.

A bot in any keep-out, or outside any keep-in, steps to the nearest spot clear of every live hazard,
not only the one it stands in. Outside the triangle its middle comes first, at the bot's own height.
Then rings 4, 7, 10, 13 and 16 yd around the bot, each tried straight away from the hazard (out of a
zone, straight off its line, square off it on the line itself; out of a cone, square off its line on
the bot's own side; outside a ring or the triangle, toward its middle), then turned 45 and 90
degrees each way, then 135, then back. A step is cut short where something blocks the straight line,
and the spot the walk then ends on is the one that must be clear; only a spot that is clear itself,
and whose straight walk enters no keep-out the bot does not already stand in and leaves no keep-in it
stands in (checked every half yard), gets that wall check, eight at most. When every clear spot's walk
crosses a hazard, it takes the nearest of those spots, with the same wall check. When no spot is
clear, the bot takes the one farthest from the nearest hazard's edge, checks its walk once, and steps
if the walk's end beats where it stands, logging it once per hazard per bot:
`vp_hazard_step reason=least_bad bot= hazard= from= to=`. `hazard` is the spell, or the creature's
entry for a vortex or a gale (the triangle logs 46387); `from` and `to` are the yards outside the
nearest edge (below 0 on its wrong side) where the bot stands and where it steps.
A spot more than 3 yd below the bot counts only if a whole way over the mesh leads there, no longer
than twice the straight distance (0123); one refused for that uses up none of the eight wall
checks. With none left the bot stays, and the log says so once a minute: `move_no_floor door=step`.

## The fights

| Encounter | What the bots do |
|---|---|
| Grand Vizier Ertan (43878) | **R1:** the keep-in, the vortices and the knockback above. While Storm's Edge pulls the vortices in to 5 yd of him, the ring between the knockback's 6 yd and the keep-in's 24 yd stays open between them (`R1ContractedRegionIsNotEmpty`, at every stage of the way in). |
| Altairus (43873) | **R2:** Safe Area and Chilling Breath above. |
| Asaad (43875) | **R3:** the triangle above. A living Skyfall Star (52019) is a ranged member's first target: a ranged bot not already on it attacks it. |
| Young Storm Dragon (45919) | **R4:** Chilling Blast above. The tank drags a dragon on it that stands in its Healing Well (88201, a dynamic object; the dragon heals within its radius, its own size counted): the well's keep-out for the dragon is that radius, the dragon's size and half a yard (8 yd and both with the converted data), and the tank walks to the spot its melee range from the dragon past that, on its own side of the well, so the dragon following it stops outside. |
| Howling Gale (45572) | **R5:** its knockback above. A harmful hit quiets a gale for 10 s (85084 procs on any harmful hit; mod-leeroy's GaleHit keeps the 10 s): "unquieted" is a gale whose published phase is not quiet. The bots hit a gale the party passes, within 40 yd of the group's leader (of the bot, with no leader on the map): the nearest ranged member with a shot ready and in range fires, ties to the lower GUID, so every bot names the same one. A shot is the first of Arcane Shot, Fire Blast, Ice Lance, Moonfire, Earth Shock, Shadow Word: Pain, Frostbolt, Shadow Bolt, Smite, Wrath, Lightning Bolt and Shoot (a wand) that the member has, can cast at the gale (`CanCastSpell`) and has in range: `CanCastSpell` lets a target out of range through, so the range is checked against the spell's own. A member filling a cast bar is passed over, since its engine waits for the cast. Once a shot starts, nobody else fires at that gale for the shot's cast time and 1.5 s, its flight; a shot that did not quiet it is fired again after that. |

The hazard creatures are never targets: Ertan's vortices while his encounter runs, the air currents
(47305) while Altairus's runs, the storm targets and both grounding fields while Asaad's runs, and the
grounding prisms (47085) and the gales always.

The memory of Storm's Edge and of the shots is shared by every bot, whichever map thread runs it,
behind a lock, and kept by instance id and GUID: a creature's GUID is its map's own, so two
instances' creatures can share one.

When Storm's Edge's visual, Chilling Breath or Chilling Blast starts, a spell listener asks each bot
filling a cast bar while it stands in any hazard to stop the cast, so its engine runs and steps it
out.

## Priorities and holds

Hazard step `ACTION_EMERGENCY + 5`; the gale's shot `ACTION_RAID + 3`; the Skyfall Star
`ACTION_RAID + 2`; the drag `ACTION_RAID + 1`.

`VpPositionMultiplier` holds every stock `MovementAction` and reach-spell action while the bot stands
in a hazard, and a stock follow, reach move or charge whose end is not clear, or whose straight walk
to its end crosses a hazard (entry 6, R5). A follow ends where `FollowAction` walks: at the unit the
bot's formation names, else at the formation's spot. A reach move stops at the range it was built
with (`ReachTargetAction::GetDistance`) past both combat reaches; a charge
(`CastReachTargetSpellAction`) at the target's edge. The strategy's own moves, target picking
(`AttackAction`), `AvoidAoeAction` and a summon (`SummonAction`) always pass.

Other stock moves (`tank face`, `set behind`, dungeon-clear's own moves) have no end the multiplier
can predict, so one of them can walk a bot back into a hazard it just left; the hazard step then takes
it out again, as in the Stonecore (patch 0099).

The scans run only while their boss's encounter runs, except the dragons' and the gales': vortices
within 60 yd, stalkers within 120 yd, the grounding fields and the star within 100 yd, dragons and
wells within 60 yd, gales within 60 yd. One tick's triggers, multipliers and actions share one scan:
each map thread keeps each bot's scan for 50 ms. The listener's stop reads a fresh scan, since its
keep-out has just come up.

## Limits and open questions (dojo)

None of this has run in game. The checklist for the dojo gates:

- Ertan: whether a second's lead keeps the bots out of the vortices' way at their speed, and whether
  the bots find the open ring while the vortices close in (`reason=least_bad` lines).
- Any `vp_radius_fallback` line: the converted data carries a wrong radius, which the spell itself
  then has too; fix the data.
- Altairus: whether the bots keep inside Safe Area when the stalker that owns it changes, and whether
  the members the breath is not aimed at clear its cone before it lands.
- Asaad: whether the bots reach the triangle before Supremacy's damage starts, from where they stand
  when the field appears; whether the ranged switch to the star quickly enough.
- Dragons: whether the drag takes a dragon out of its well before it heals much, and whether the
  dragon follows the tank out.
- Gales: whether the shooter fires early enough as the party passes, and whether a wand's Shoot, an
  auto-repeat, quiets the gale.
- Every fight: which stock moves walk a bot back into a hazard it just left, and the scans' cost in
  the dojo's `pmon` receipt.
