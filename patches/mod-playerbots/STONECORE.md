# The Stonecore (patch 0099)

The Stonecore is a Cataclysm 5-man ported to this server, as map 725. mod-leeroy scripts its four
encounters and the Millhouse event (`modules/mod-leeroy/src/Dungeons/Stonecore/`); patch 0099
teaches the bots the fights. `PlayerbotAI::ApplyInstanceStrategies` adds the `cata-stonecore`
strategy on map 725, like every other dungeon strategy. Healing, dispels and the bots' own
interrupts stay stock, except Force Grip's interrupt (R4).

The pure rules (the ids, the keep-outs, the cones, the roles, the core's reflect rule, the wait
spots, the steps) live in `src/Ai/Dungeon/STONECORE/STONECORERules.h` and are tested by
`tests/StonecoreRules.cpp`. The other tests compile real code from the patched module against
fakes: `StonecorePositionMultiplier.cpp` the position multiplier and the reach move's end it
predicts, `StonecoreBulwark.cpp` the reflect rule as the core's spell data feeds it, the Bulwark
multiplier and the stop of a cast already under way. The `patches` workflow builds and runs them on
the tree with the dojo series applied.

Each check reads the encounter's boss state first (mod-leeroy's `DATA_CORBORUS` 0, `DATA_SLABHIDE`
1, `DATA_OZRUK` 2 and `DATA_HIGH_PRIESTESS_AZIL` 3, through `EncounterHelpers::IsBossInProgress`),
so outside a running encounter no trigger looks at the world. The bosses, Corborus and Millhouse
(`DATA_MILLHOUSE_MANASTORM` 4) are read by the GUIDs the instance keeps (`GetGuidData`), not looked
for.

## Keep-outs (R1 to R4)

A bot keeps out of each hazard by the largest effect radius of the spell it hurts with, read from
`SpellInfo` at run time, plus 1 yd; without the spell, the radius it has in the converted data. A
dynamic object's aura and a cone reach a target whose edge is in them, so for those the bot keeps
its own size and half a yard instead of the yard, as Throne of the Tides does. A cone's arc is its
`spell_cone` row's, read with `SpellMgr::GetSpellCone` as the core reads it, else 104 degrees; within
3 yd of its caster a cone hits whatever the angle. Distances are the core's, in three dimensions,
except a stalactite's, which is measured on the floor.

| Hazard | Spell | Who | Keep-out with the converted data |
|---|---|---|---|
| Thrashing Charge: the cone of each charge stalker (43743), along the stalker's own facing | 81828 | everyone | 30 degrees, 40 yd and the bot's size and half a yard |
| Crystal Barrage's pools, dynamic objects | 86881 | everyone | 5 yd and the bot's size and half a yard |
| Lava Fissure (43242), from its appearance | 80800 | everyone | 6 yd |
| Sand Blast, ahead of Slabhide (43214), while she is not in the air phase | 80807 | non-tanks | 60 degrees, 15 yd and the bot's size and half a yard |
| Stalactite: on the floor under each stalactite trigger (43159, 55 yd up), in the air phase | 80647 | everyone | 3 yd, on the floor |
| Shatter, round Ozruk (42188) | 78807 | non-tanks while Spike Shield (78835) is up or he casts Shatter; the tank while he casts it | 17 yd (15 and 2) |
| Ground Slam, round a spot ahead of Ozruk: its radius or his combat reach, the larger | 78903 | non-tanks always; the tank while he casts it | 5 yd |
| Gravity Well (42499): the pull's radius, the well's scale, 2/3 (mod-leeroy's radius mod) | 79332 | everyone | 7.67 yd at full size |
| Seismic Shard's landing spot: the marker dynamic object | 80511, radius of 79021 | everyone | 4.5 yd |

A bot in any keep-out steps to the nearest spot clear of every live keep-out, not only the one it
stands in: rings 4, 7, 10, 13 and 16 yd around it, each tried straight away from the keep-out it
stands in (out of a cone, square off its line on the bot's own side), then turned 45 and 90 degrees
each way, then 135, then back. A step is cut short where something blocks the straight line, and
the spot the walk then ends on is the one that must be clear. When no such end is clear, the bot
takes the end farthest from the nearest keep-out's edge, but only if that beats where it stands,
and logs it once per hazard per bot: `sc_hazard_step reason=least_bad bot= hazard= from= to=`.
`hazard` is the spell, or the creature's entry for a Gravity Well or a stalactite or fissure trigger;
`from` and `to` are the yards outside the nearest edge (below 0 inside it) where the bot stands and
where it steps.

## The fights

| Encounter | What the bots do |
|---|---|
| Corborus (43438) | **R1:** the charge cones and barrage pools above. While he is submerged (not selectable, or Submerge 81629 on him) he is a target exclusion, and a bot with him as its target drops it. |
| Slabhide (43214) | **R2:** the fissures, Sand Blast and stalactites above. Her air phase is the time she is passive (`REACT_PASSIVE`) while her encounter runs: from her move to the middle until 1.2 s after she lands. In it every melee bot (the tank too) waits on the nearest spot, clear of every live keep-out, within 5 yd of her landing spot (1280.73, 1212.31): the spot itself first, then rings of 2.5 and 5 yd. Ranged bots stay where they are. |
| Ozruk (42188) | **R3:** Shatter and Ground Slam above, by role (PM, 2026-12-23). A tank in melee range runs 7 yd/s, so it is past 17 yd about 1.7 s into Shatter's 3 s cast; Ozruk runs 11.1 yd/s, so the tank cannot leave when Spike Shield comes up without him following it. He does not turn while he casts Ground Slam, so the tank steps out of the fixed circle when the cast starts and comes back after it lands. Under Elementium Bulwark (78939) no spell the core can reflect is cast at him: a magic damage-class spell that is not an ability, is not marked unreflectable (`SPELL_ATTR1_NO_REFLECTION`) or immunity-piercing (`SPELL_ATTR0_NO_IMMUNITIES`), is not passive, and is harmful or a dispel (`Spell.cpp`, `m_canReflect`). A cast or channel of one already under way at him stops. Melee, physical abilities, ranged attacks and wands go on. |
| High Priestess Azil (42333) | **R4:** the wells and shard landing spots above. While she casts or channels Force Grip (79351; she is interruptible from the cast bar on), the member nearest her with an interrupt ready and in range interrupts it, ties to the lower GUID so every bot names the same one: Kick, Pummel, Shield Bash, Counterspell, Wind Shear or Mind Freeze. A silence carries no interrupt effect and does not count. |
| Millhouse Manastorm (43391) | **R5:** while Blur (81216) or Tigule and Foror's Special Blend (81220) is on him he is a target exclusion, and a bot with him as its target drops it: he is immune, or he is running to the next group. |

Curse of Blood (79345) stays stock: a mage, druid or shaman removes it with the curse removal it
already has. A party with none of them keeps it on (known limit, PM 2026-12-23).

The hazard creatures (43743, 43242, 43159, 42189, 42499, 42355) are never targets.

## Priorities and holds

Stop a reflectable cast `ACTION_EMERGENCY + 6`; hazard step `ACTION_EMERGENCY + 5`; the wait under
Slabhide `ACTION_EMERGENCY + 4`; Force Grip's interrupt `ACTION_RAID + 3`; dropping an untouchable
target (stock `drop target`) `ACTION_RAID + 2`.

`ScPositionMultiplier` holds every stock `MovementAction` and reach-spell action while the bot
stands in a keep-out or waits under Slabhide, and a stock reach move or charge that would end in a
keep-out: a reach move stops at its range past both combat reaches (`MovementAction::ReachCombatTo`),
a charge (`CastReachTargetSpellAction`) at the target's edge. The strategy's own moves, target
picking (`AttackAction`), `AvoidAoeAction` and a summon (`SummonAction`) always pass.
`ScBulwarkMultiplier` holds a cast at Ozruk of a spell the core can reflect while Bulwark is on him.

The scans follow Throne of the Tides' and the Temple of the Jade Serpent's and run only while their
encounter's boss state is `IN_PROGRESS`: dynamic objects, fissures and wells within 30 yd, charge
stalkers within 60 yd, stalactite triggers within 80 yd in the air phase only (a grid search
measures in three dimensions, and they hang 55 yd up). Each move the position multiplier rates
runs the scan; the dojo's `pmon` receipt is its measure, and a per-tick cache is on the polish list.

## Limits and open questions (dojo)

None of this has run in game. The checklist for the dojo gates:

- Corborus: whether the stalker faces along Corborus's line, as the cone assumes from its own
  facing, and whether the bots are out of the cone within its 2.9 s cast; whether a bot steps out
  of one barrage pool into the next.
- Slabhide: whether the air phase's wait spot is reachable from everywhere in the room; how often a
  melee bot is boxed in by stalactites near the landing spot (`reason=least_bad`); whether the
  stalactite keep-out is held too long (a trigger stays 11 s after its stalactite falls).
- Ozruk: whether the tank is out of Shatter before it lands, and comes back before Ozruk turns on
  another member; how much melee damage the 17 yd hold during Spike Shield costs; whether the tank
  sidesteps Ground Slam in time from where it stands.
- Azil: whether the chosen member's interrupt lands inside the grip's cast bar; whether the
  shards' marker appears early enough to step out of.
- Millhouse: whether the bots stop chasing him before they reach the next group.
