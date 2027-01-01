# The Stonecore (patches 0099 and 0129)

The Stonecore is a Cataclysm 5-man ported to this server, as map 725. mod-leeroy scripts its four
encounters and the Millhouse event (`modules/mod-leeroy/src/Dungeons/Stonecore/`); patch 0099
teaches the bots the fights. `PlayerbotAI::ApplyInstanceStrategies` adds the `cata-stonecore`
strategy on map 725, like every other dungeon strategy. Healing, dispels and the bots' own
interrupts stay stock, except Force Grip's interrupt (R4).

The pure rules (the ids, the keep-outs, the cones, the roles, the core's reflect rule, the wait
spots, the steps) live in `src/Ai/Dungeon/STONECORE/STONECORERules.h` and are tested by
`tests/StonecoreRules.cpp`. The other tests compile real code from the patched module against
fakes: `StonecorePositionMultiplier.cpp` the position multiplier and the reach move's end it
predicts; `StonecoreBulwark.cpp` the reflect rule as the core's spell data feeds it, the spread of
an area or a chain, the Bulwark multiplier, the stop of a cast already under way and the spell
listener; `StonecoreWorld.cpp` the encounter wiring: the four hazard scans, the boss and air-phase
lookups, the tank, the per-tick cache, the interrupter's pick, the reach round a keep-out, the stop
for a keep-out that just came up, the untouchable targets, the target exclusions and both moving
actions. The `patches` workflow builds and runs them on the tree with the dojo series applied.

Each check reads the encounter's boss state first (mod-leeroy's `DATA_CORBORUS` 0, `DATA_SLABHIDE`
1, `DATA_OZRUK` 2 and `DATA_HIGH_PRIESTESS_AZIL` 3, through `EncounterHelpers::IsBossInProgress`),
so outside a running encounter no trigger and no target exclusion looks at the world. The bosses,
Corborus and Millhouse (`DATA_MILLHOUSE_MANASTORM` 4) are read by the GUIDs the instance keeps
(`GetGuidData`), not looked for.

"The tank" is the group's main tank (`PlayerbotAI::IsMainTank`: the main-tank flag, else the first
living tank spec), so a second tank spec dealing damage keeps the non-tanks' rules.

## Keep-outs (R1 to R4)

A bot keeps out of each hazard by the largest effect radius of the spell it hurts with, read from
`SpellInfo` at run time, plus 1 yd; without the spell, the radius it has in the converted data. A
dynamic object's aura and a cone reach a target whose edge is in them, so for those the bot keeps
its own size and half a yard instead of the yard, as Throne of the Tides does. A cone's arc is its
`spell_cone` row's, read with `SpellMgr::GetSpellCone` as the core reads it, else 104 degrees; within
3 yd of its caster a cone hits whatever the angle. Distances are the core's, in three dimensions,
except a stalactite's, which is measured on the floor (its shade lies there, but one left up with its
trigger 55 yd above still keeps the floor under it).

| Hazard | Spell | Who | Keep-out with the converted data |
|---|---|---|---|
| Thrashing Charge: the cone of each charge stalker (43743), along the stalker's own facing, while it casts the charge (2.9 s of its 6 s life) | 81828 | everyone | 30 degrees, 40 yd and the bot's size and half a yard |
| Crystal Barrage's pools, dynamic objects | 86881 | everyone | 5 yd and the bot's size and half a yard |
| Lava Fissure (43242), from its appearance | 80800 | everyone | 6 yd |
| Sand Blast, ahead of Slabhide (43214), while she is not in the air phase | 80807 | non-tanks | 60 degrees, 15 yd and the bot's size and half a yard |
| Stalactite: round each stalactite's shade (dynamic object 80654, 6 s on the floor where it lands), in the air phase, until its rock lands (while more than 3 s of the shade is left; the rock lands about 2.4 s in, later on slow map ticks) | 80647 | everyone | 3 yd, on the floor |
| Shatter, round Ozruk (42188) | 78807 | non-tanks while Spike Shield (78835) is up or he casts it; the tank while he casts it | 17 yd (15 and 2) |
| Ground Slam, round a spot ahead of Ozruk: its radius or his combat reach, the larger, cut short by a wall as the core cuts it | 78903 | non-tanks always; the tank while he casts it | 5 yd |
| Gravity Well (42499): the pull's radius, the well's scale, 2/3 (mod-leeroy's radius mod) | 79332 | everyone | 7.67 yd at full size |
| Seismic Shard's landing spot: the marker dynamic object | 80511, radius of 79021 | everyone | 4.5 yd |

A bot in any keep-out steps to the nearest spot clear of every live keep-out, not only the one it
stands in: rings 4, 7, 10, 13 and 16 yd around it, each tried straight away from the keep-out it
stands in (out of a cone, square off its line on the bot's own side), then turned 45 and 90 degrees
each way, then 135, then back. A step is cut short where something blocks the straight line, and
the spot the walk then ends on is the one that must be clear; only a spot that is clear itself, and
whose straight walk enters no keep-out the bot does not already stand in (checked every half yard),
gets that wall check, eight at most. When every clear spot's walk crosses another keep-out, it
takes the nearest of those spots, with the same wall check (review r3, N4). When no spot is clear, the bot takes the one farthest from the
nearest keep-out's edge, checks its walk once, and steps if the walk's end beats where it stands,
logging it once per hazard per bot: `sc_hazard_step reason=least_bad bot= hazard= from= to=`.
`hazard` is the spell, or the creature's entry for a Gravity Well or a fissure; `from` and `to` are
the yards outside the nearest edge (below 0 inside it) where the bot stands and where it steps.

A melee bot other than the tank, clear of every keep-out, whose stock reach toward its target would
end in one (in front of Ozruk, within Ground Slam's circle; ahead of Slabhide, in Sand Blast) goes
round instead. It takes the bearings of the spots on its melee circle round the target, half a yard
inside it, from its own bearing outward 15 degrees at a time both ways, and picks the first whose
spot is clear and from which both legs enter no keep-out, checked every half yard. The first leg is
a straight chord to that bearing at the bot's own distance from the target; the second is the reach
in along the radius. It walks the chord, with the same wall checks, and stock reach then closes in
along the radius; `set behind` takes over from there. When no bearing passes, it does nothing that
tick. Within Shatter's 17 yd no spot is clear, so the melee stay out. The tank is left out: its
keep-outs last only a cast, and R3 brings it back by stock reach once the cast is over, which the
position multiplier holds until then (review r2, N1).

## The fights

| Encounter | What the bots do |
|---|---|
| Corborus (43438) | **R1:** the charge cones and barrage pools above. While he is submerged (not selectable, or Submerge 81629 on him) he is a target exclusion, and a bot with him as its target drops it. |
| Slabhide (43214) | **R2:** the fissures, Sand Blast and stalactites above. Her air phase is the time she is passive (`REACT_PASSIVE`) while her encounter runs: from her move to the middle until 1.2 s after she lands. In it every melee bot (the tank too) waits on the nearest spot, clear of every live keep-out, within 5 yd of her landing spot (1280.73, 1212.31): the spot itself first, then rings of 2.5 and 4.5 yd. Ranged bots stay where they are. |
| Ozruk (42188) | **R3:** Shatter and Ground Slam above, by role (PM, 2026-12-23). A tank in melee range runs 7 yd/s, so it is past 17 yd about 1.7 s into Shatter's 3 s cast; Ozruk runs 11.1 yd/s, so the tank cannot leave when Spike Shield comes up without him following it. He does not turn while he casts Ground Slam, so the tank steps out of the fixed circle when the cast starts and comes back after it lands. Under Elementium Bulwark (78939) no spell the core can reflect reaches him: a magic damage-class spell that is not an ability, is not marked unreflectable (`SPELL_ATTR1_NO_REFLECTION`) or immunity-piercing (`SPELL_ATTR0_NO_IMMUNITIES`), is not passive, and is harmful or a dispel (`Spell.cpp`, `m_canReflect`). The core rolls the reflect for every unit a spell reaches, so a spell aimed elsewhere waits too when its area or chain could reach him from where it lands: its largest radius, or its chain's jumps (10 yd, or the spell's own jump distance), and his size. A persistent area on the ground is an aura and is never rolled. Melee, physical abilities, ranged attacks and wands go on. One already under way when Bulwark comes up stops, by one of two paths: a bot's engine does not run while it fills a cast bar, so a spell listener on Bulwark's cast asks each bot casting such a spell to stop (`RequestSpellInterrupt`); a channel, or a bolt already in flight, is stopped by the trigger. |
| High Priestess Azil (42333) | **R4:** the wells and shard landing spots above. While she casts or channels Force Grip (79351; she is interruptible from the cast bar on), the member nearest her with an interrupt ready and in range interrupts it, ties to the lower GUID so every bot names the same one: Kick, Pummel, Shield Bash, Counterspell, Wind Shear or Mind Freeze. A member filling a cast bar is passed over, since its engine waits for the cast. A silence carries no interrupt effect and does not count. Each bot picks at its own moment of the tick, so now and then two interrupt; that costs nothing. |
| Millhouse Manastorm (43391) | **R5:** while Blur (81216) or Tigule and Foror's Special Blend (81220) is on him he is a target exclusion, and a bot with him as its target drops it: he is immune, or he is running to the next group. |

Curse of Blood (79345) stays stock: a mage, druid or shaman removes it with the curse removal it
already has. A party with none of them keeps it on (known limit, PM 2026-12-23).

The hazard creatures are never targets while their boss's encounter runs: Corborus's stalkers
(43743), Slabhide's fissures and stalactite triggers (43242, 43159), Ozruk's Bouncer Spikes (42189),
Azil's wells and shards (42499, 42355).

When the charge, Ground Slam or Shatter starts, a spell listener asks each bot filling a cast bar
while it stands in any keep-out to stop the cast, so its engine runs and steps it out. That is any
keep-out, not only the one the cast brings: a healer mid-cast in a barrage pool gets its engine back
too, and only a bot boxed in on every side loses its cast for nothing (review r2, N2).

## Priorities and holds

Stop a reflectable cast `ACTION_EMERGENCY + 6`; hazard step `ACTION_EMERGENCY + 5`; the wait under
Slabhide `ACTION_EMERGENCY + 4`; Force Grip's interrupt `ACTION_RAID + 3`; dropping an untouchable
target (stock `drop target`) `ACTION_RAID + 2`; the walk round a keep-out `ACTION_HIGH + 2`, above
stock `reach melee` (`ACTION_HIGH + 1`).

`ScPositionMultiplier` holds every stock `MovementAction` and reach-spell action while the bot
stands in a keep-out or waits under Slabhide, and a stock reach move or charge that would end in a
keep-out: a reach move stops at the range it was built with (`ReachTargetAction::GetDistance`, a
one-line accessor the patch adds) past both combat reaches (`MovementAction::ReachCombatTo`), a
charge (`CastReachTargetSpellAction`) at the target's edge. The strategy's own moves, target
picking (`AttackAction`), `AvoidAoeAction` and a summon (`SummonAction`) always pass.
`ScBulwarkMultiplier` holds a spell the core can reflect that reaches Ozruk while Bulwark is on him.

Other stock moves (follow, `tank face`, `set behind`, dungeon-clear's own moves) have no end the
multiplier can predict, so one of them can walk a bot back into a keep-out it just left; the hazard
step then takes it out again. A refusal at `MoveTo`, as the mechanic guard does, needs one of:
a second guard slot, or a chain, in shared code (the one slot is mod-leeroy's); stock moves that
expose their destinations; or mod-leeroy's own guard taking on map 725, since mod-leeroy already
scripts the Stonecore, at the cost of a second copy of the keep-outs. The dojo shows which of these
moves do it (review r1, M4; r2), and the refusal is chosen from that. It is not dungeon-clear's: its
patch for the Stonecore (dc 0017) does not know the keep-outs and cannot refuse a stock move.

The scans follow Throne of the Tides' and the Temple of the Jade Serpent's and run only while their
encounter's boss state is `IN_PROGRESS`: dynamic objects, fissures and wells within 30 yd, charge
stalkers within 60 yd, stalactite shades within 80 yd in the air phase only (that search is flat,
so it also finds a shade left 55 yd up with its trigger). One tick's triggers, multipliers and
actions share one scan: each map thread keeps each bot's scan for 50 ms. The listener's stop reads a fresh scan, since its keep-out has just come up.

## The teleporter (0129)

Once Slabhide is dead, the teleporter at the entrance takes a player to her room, and the one there takes them back.
Without it the way is about 720 yd. They are area triggers 30002 and 30003, which mod-leeroy answers with a script, so
the core has no row that says where they lead. A bot took them for a trigger like any other: it sent the packet from
where it stood, and the core dropped it. Then it ran after its leader on foot.

Now a bot whose leader took one walks to it and steps on it, as with any other portal (0107). It knows both by
`src/Ai/Base/Util/ScriptedPortals.h`, and that the leader went through by where he is: nearer to where it leads than to
the teleporter. The two are some 515 yd apart. A bot that eats or drinks hears of it up to 27 s later, and its leader
may have run 190 yd by then, in any direction. While Slabhide lives the script refuses him, he stays on his side, and
nobody walks anywhere. A teleporter that leads to where the bot already is isn't taken. There is no switch: nothing else
on the server uses the two ids. Bots still outside the dungeon when the leader takes it walk; `summon` brings them.

A group that dungeon-clear leads doesn't take it, because its tank is a bot and sends no area trigger of its own.

## Limits and open questions (dojo)

None of this has run in game. The checklist for the dojo gates:

- The teleporter (0129): the dojo's S6 takes it with the leader and three bots, and measures how long
  each needs.
- Corborus: whether the stalker faces along Corborus's line, as the cone assumes from its own
  facing, and whether the bots are out of the cone within its 2.9 s cast; whether a bot steps out
  of one barrage pool into the next.
- Slabhide: whether the air phase's wait spot is reachable from everywhere in the room; how often a
  melee bot is boxed in by stalactites near the landing spot (`reason=least_bad`); whether each
  stalactite's shade (80654) appears where it lands, and early enough, and how long its 6 s outlives
  the stalactite.
- Ozruk: whether the tank is out of Shatter before it lands, and comes back before Ozruk turns on
  another member; how much melee damage the 17 yd hold during Spike Shield costs; whether the tank
  sidesteps Ground Slam in time from where it stands; whether melee in front of him walk round to a
  flank; whether a Bulwark listener stop lands before the cast does.
- Azil: whether the chosen member's interrupt lands inside the grip's cast bar; whether the
  shards' marker appears early enough to step out of.
- Every fight: which stock moves walk a bot back into a keep-out it just left (M4), and the scans'
  cost in the dojo's `pmon` receipt.
- A melee just outside the slam circle's far edge (within 10 to 26 degrees of his facing, a band of
  0.35 yd at a 6 yd reach to 1.1 yd at 1.5 yd) finds no bearing whose chord at its own distance and
  reach in are both clear, so it waits out of melee, outside every keep-out, until Ozruk turns; the
  hazard step out of the slam's far side can leave it there. Safe, but it costs damage (review r3,
  N3). The fix sketched: when no bearing passes, try the same bearings with the chord pushed out (its
  own distance plus 2, 4, 6 and 8 yd). The dojo line that shows it: melee idling out of reach in
  front of Ozruk after a slam step.
- The wait under Slabhide walks straight to its spot, with no path check: the walk can be long, and
  through a field of shades a path check would often keep a melee from going at all. The dojo shows
  whether the walk crosses shades, and Task 7 decides.
- A channel that triggers a spell each tick (Mind Sear, 48045, whose ticks hit 10 yd round its
  target) spreads only by its own effects in the Bulwark rule. Ozruk has no adds, and Mind Sear on
  him is held as aimed at him.
- Millhouse: whether the bots stop chasing him before they reach the next group.
