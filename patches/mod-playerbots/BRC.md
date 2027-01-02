# Blackrock Caverns (patches 0092, 0098, 0100, 0104, 0105, 0108, 0109, 0112, 0114 to 0116, 0118 and 0124 to 0128)

Blackrock Caverns is the first Cataclysm 5-man ported to this server, as map 645.
mod-leeroy scripts its five bosses (`modules/mod-leeroy/src/Dungeons/BlackrockCaverns/`);
patch 0092 teaches the bots the fights. `PlayerbotAI::ApplyInstanceStrategies` adds the
`cata-brc` strategy on map 645, like every other dungeon strategy. Interrupts, dispels and
healing stay stock.

The pure rules (thresholds, beam posts, the spots each move tries, Karsh's lava steps) live in
`src/Ai/Dungeon/BRC/BRCRules.h` and are tested by `tests/BrcRules.cpp`;
`tests/BrcPositionMultiplier.cpp` compiles the real `BrcPositionMultiplier::GetValue` (and 0098's
chain and burst multipliers) against fake triggers. 0098 adds `tests/BrcHealerGuard.cpp` (the healer
guard's memory), `tests/BrcActionNames.cpp`, which checks every playerbots action name the Rom'ogg
rules use against the patched module's action contexts (each held boost's action must also carry its
name, and the strategy's names must be in the dungeon's contexts), and `tests/BrcChainWiring.cpp`, which
compiles the real chain triggers, both chain actions, the chain's spell listener and the functions they
call against fake game boundaries. `tests/BrcEscapeWiring.cpp` does the same for The Skullcracker's
escape, 0108's repeated run order and its wake-up, with playerbots' own two checks that refuse a
repeated move taken from the module's source. `tests/BrcZealotWiring.cpp` (0112) runs the strategy's
list of units that are no target, playerbots' own pick with it, and "brc leave zealot".
`tests/BrcBeamWiring.cpp` (0105) has the walk to a post as well, with a ramp that no straight line leaves (0118).
`tests/BrcDefenses.cpp` and `tests/BrcDefenseWiring.cpp` hold 0115's rules and its real functions, with
the spells as the client's data has them. `tests/BrcKarshWiring.cpp` (0125) compiles Karsh's real tank plan and plays its
rule through 14 recorded fights. `tests/BrcKarshFirst.cpp` (0127) runs the strategy's list and the stock picks of a melee
bot and a caster with it. `tests/BrcKarshPath.cpp` (0128) has his tank's way round a corner: the limits, the memory of
the last answer, and the real plan and order on a made-up ramp. `tests/BrcPositionMultiplier.cpp` has all the holds on
stock actions, the army's (0126) with them. The `patches` workflow builds them all against the patched module.

A switch here (`Playerbots.Brc...`) changed in the file takes effect after `.reload config` and then
`playerbots rndbot reload`: the first only rereads the file. A value that is neither on nor off means off (0117).

## The fights

| Boss | What the bots do |
|---|---|
| Rom'ogg Bonecrusher (39665) | Damage dealers attack the nearest Chains of Woe (40447) within 40 yd. The chain never enters combat (`CANNOT_ENTER_COMBAT`), so no attacker list holds it: the strategy targets it by entry, and `dps assist` and `tank assist` are held while the bot has a chain to kill, so nobody flips back to Rom'ogg every tick. While he casts The Skullcracker (75543, 12 yd), a bot free to move within 13 yd of him (2D; 17 before 0109, 16 before 0100) runs out and stock moves (reach melee, formation) are held; a rooted bot keeps hitting its chain, and a ranged bot already 13 yd or more out keeps shooting it. Since 0100 the run follows a checked path: the escape goes to a spot the bot can walk to on rings of 17, 19 and 21 yd around him, every 22.5 degrees, tried nearest the bot first, each on a path of its own (the path generator is cleared before each, since it would splice the next path onto the last one's corridor). A spot counts only if the navmesh gives a whole path (no incomplete, short, shortcut or straight-line one), the path ends within 1 yd of it, no point of it is in lava or slime (the bots' navmesh filter excludes both; the map's liquid data is read too, a bridge over lava not counting), and it is on the bot's level: its floor, read through the map from 4 yd above the bot (the bot's own `GetMapHeight` would look from its height above that, 6 yd or more up), lies within 4 yd of the bot's height, and the path ends within 2 yd of that floor. A path the generator refuses (no floor found) counts as none. Since 0109 the way with the least time in the blast wins, its yards until it is out of the 12 yd for good, whether or not that is quick enough. Before, it was the shortest of the first 8 valid ways, which could lead past him. The search still stops after 8 valid ways once one of them is as quick as a way can be (within half a yard of straight out); otherwise it tries 16 spots on a close ring of 14 yd next, and then the rest of the 48, until one is. A close spot wins only when it saves more than half a yard; among ways that take the same time, the shortest does. The zone is 13 yd because a bot counts as there within 1 yd of its spot, so one at a close spot is out of it. `Playerbots.BrcSkullcrackerQuickestWay = 0` takes the shortest of the first 8 again; the zone stays. Each bot's escape is searched once per cast and kept for it, never per tick: as the cast starts (an `AllSpellScript` on `OnSpellPrepare` of 75543, for every free bot already within 13 yd) and as a bot's root drops while the cast comes (a `UnitScript` on `OnAuraRemove` of a root aura). A bot that will move (one not already within a yard of its spot) has its cast or channel cut, heals included, so the escape runs on its next tick: at once by the cast's listener, which runs in Rom'ogg's cast on the map thread that updates the bot and its AI, outside any aura code; after a root drops in the bot's next update, by an event of its own, since that listener runs inside the aura's removal (through `RequestSpellInterrupt()`, in the bot's own time, before 0108 and with its switch off). Since 0108 a bot whose root drops also decides at once: in the same update, or in its next when a cast has to be cut first. Its own time for it would be up to 0.7 s off, and after a cut that long once more. This is for a bot that is free, in the zone and about to move while he casts The Skullcracker, for nobody else. All roots drop together, so the searches are spread: an update of the map that has tried 32 paths begins no other search, and the bots still waiting decide nothing until theirs, in one of the next updates. Since 0115 the start of the cast keeps to that limit too. Neither acts for a bot leaving the world, teleporting, logging out or on another map. Each search logs `brc_escape_search instance= bot= cast= tried= valid= ms=`, and since 0109 the refused ways by reason, the spot it chose, that way's yards in all and in the blast, and what the shortest way would have cost (`dojo/README.md`). The move is a forced one, so an earlier move's wait never holds it back; with no checked way out (`NoPath`) or none searched in this cast (`Unsearched`), the old step-out to 14 yd runs (18 before 0109). The cache counts each Rom'ogg's casts by instance and guid. Since 0108 a run that broke off starts again. `MovementAction` refuses a repeated order for the time the walk should take, and the same spot for 5 s, by the clock alone; so a bot whose run a charge, a blink or a knockback ended stood in the blast until then. Now, on this run only, a bot that stands still gets its order again on its next update, and one that moves gets it on the second update in a row that brings it neither further from him nor nearer its spot (never on every update, which would start its path anew each time). A bot without a real player as master updates every 500 ms in combat. Each order after the first logs `brc_escape_again instance= bot= cast= order= yd= moving= casting=`: the order's number in this cast, the bot's distance from him, whether it moved, and the hard cast or channel it began since its last order (0 for none). And while the cast comes, a free bot casts nothing that takes it to its target: a spell with a charge effect in its data (96 or 149: Charge, Intercept, Intervene, Bear's Feral Charge, Demon Charge), or Killing Spree (51690), whose jumps its script makes, so its data does not show them. Blink and Disengage (effects 29 and 138) leap away from the bot's target, not from him, so they are held as well unless that target is he. A charge is held wherever it leads: one that would take the bot out of the zone, or a bot far outside it to a mob farther out, isn't told apart. Each spell held logs `brc_charge_held instance= bot= cast= spell=` once a cast. `Playerbots.BrcSkullcrackerKeepRunning = 0` turns all of this off, but for the log: `brc_escape_again` still tells of an order that playerbots' own refusals let through a second time. Since 0098: the tank attacks the chain while rooted and he attacks nobody (he has no victim, since mod-leeroy's Rom'ogg stops his swings at Chains of Woe, or he casts The Skullcracker); the healer attacks it while rooted, unless its guard has it healing (it breaks off when anyone living is below 50% or the tank below 60%, and goes back once everyone living is at 70% or more; mana never counts). A rooted melee bot out of melee reach shoots the chain with its class's own actions, the first that runs: death knight Death Coil, Icy Touch, Howling Blast; shaman Earth Shock, Flame Shock, Lightning Bolt; paladin Judgement of Wisdom, Exorcism, Hammer of Wrath; warrior Heroic Throw, Shoot; rogue Shoot; a cat druid nothing. A bot already auto-shooting its chain does not cast Shoot again (a recast restarts the auto-shot's timer). Turning to the chain cuts short a damage cast at Rom'ogg (never a heal or a buff, nor a cast at anything else, an area cast with no target included). The engine does not run while a cast is being cast, so a hard cast is stopped by a spell listener (`BRCScripts.cpp`, an `AllSpellScript` on `OnSpellCast` only): when a chain casts its own channel (75441) as it comes up, each bot on the map that `BrcChainToKill` sends to the chain with such a cast gets `RequestSpellInterrupt()` (the damage dealers: nobody is rooted yet, so not the tank or the healer), and takes it after the near teleport's pause, so only a cast still running then is cut. The attack action itself cuts a channel. The boosts and trinkets on `BrcRules::ChainBurstNames` (Bloodlust and Heroism among them; two exceptions below) wait while he is engaged and no chain is up within 60 yd of him, one window for every bot. Since 0104: a bot whose attack on a chain takes effect sends its pets and guardians to that chain too, one order a chain; once the chain is dead the core sends them on at their owner's next swing or harmful cast, so they get no order back. The order comes with the bot's own turn to the chain, so a bot whose target is the chain already, by a player's attack order, sends no pet. And a damage dealer that has just hit its chain, and has it in reach, fires the held boosts and trinkets it has ready, whatever the fight's "balance" says (the stock triggers wait for 50 or less): those without a global cooldown together, the others one at a time with a hit between them. Fire Elemental Totem and Summon Gargoyle are left out: the elemental and the gargoyle fight only what they are in combat with, and a chain never enters combat. For these two the hold is the other way round: they wait while a chain is up and are free on Rom'ogg when none is. Switching a bot's `boost` strategy off also stops this burst on the chain; hunters, warriors and death knights have no such switch. |
| Corla, Herald of Twilight (39679) | The posts are the three spots where mod-leeroy's Corla summons her Twilight Zealots (50284; the middle one kneels on heroic only). Bots hold them in turns (`BRCBeamTurns.h`, one ledger for each instance, which stays in its place when the fight is over, since another map's thread may be the one to notice (0124)): the damage dealers, ranged first, then by GUID, and the healer too while only one or two of them are alive. With no damage dealer alive nobody holds a post and the healer heals. Tanks and players are never given one, nor is a bot Corla has turned. A post belongs to the living zealot at its spot, so a zealot that evolves (39987, `UpdateEntry`) leaves its own post empty and moves nobody else. The post is 3 yd in front of the zealot on the line to its beam's source (the nearest 39842 stalker, as mod-leeroy picks it). Evolution (75697) gains a stack every 0.4 s in the beam, turns a player at 100, and goes 15 s after its last stack (DurationIndex 8 in the server's SpellDuration.dbc); its stacks never fall before that. A holder leaves at 82 stacks (damage dealer) or 57 (healer), so that it stays under 85 and 60 when it reacts a second late. Its relief, the next bot with no stacks and no post, is called 22 stacks sooner and walks to a spot 5 yd from the zealot on the same line, round a corner if it has to (0118, below). The beam goes to the player nearest its source, so the relief takes it on arrival; the old holder then steps out, and the relief moves up to the post. The first hand-offs are spread over the posts (at 30 and 60 stacks on normal), so that one relief can serve them all. With fewer bots free than posts in need, a post without a holder comes first, then the holder with the fewest stacks left. A relief that isn't on its spot 13 s after its call is let go: the next one is called, and the first casts again where it stands. (13 s leaves room for a fear on the way.) It is asked again only while nobody else is free. A bot can't act during a cast. So the cast of a holder that must leave is cut, the healer's too, and once for each call that of a damage dealer called as relief, which then starts no other before it stands on its spot. A called healer finishes its heal. A bot that takes turns but has no post now leaves any beam at once, even with no stacks. The healer leaves at 57 while it takes no turns (three damage dealers alive, or none), a tank at 70. With no zealot left nobody takes turns or is held. It steps to 4 yd from the beam's line, trying in turn straight out on its own side, straight out on the other, then 22.5 and 45 degrees each way, own side first. While a bot waits out its stacks, stock moves are held where it stands, so following or closing to cast never walks it back through a beam. A bot still in a beam with none of those spots free is not held: stock movement may find the way out before 100 stacks. Since 0112 nobody fights a zealot that still kneels (it takes 1% of any damage and fights nobody): no pick of something to attack chooses it, and a bot that is on one, by a pull or an order, turns to its own role's pick with its pet, just after its walk to a post (`brc_zealot_left` in the `playerbots` log). The list alone wouldn't free a tank, since stock lets one change only from a target that is fighting a tank. An evolved one is a target from the update in which its entry changes. Area spells may still hit a kneeling one. Even a player's "attack my target" on one doesn't hold: the bot goes back to its own pick. `Playerbots.BrcSpareKneelingZealots = 0` turns this off. |
| Karsh Steelbender (39698) | His tank (the bot he is attacking) walks him into the lava at (237.3, 784.8): it stands 2 yd past the middle on the side away from him, so he stops inside the 5 yd that heats his armour; else the middle, else 2 yd out turned 45 and 90 degrees each way. Once Superheated Quicksilver Armor (75846, 17 s) has 5 stacks and at least 5 s left, the tank walks out to 15 yd from the middle on its own side, else turned 45, 90, 135 or 180 degrees, else the same bearings at 18 yd; then back in when under 5 s are left or the stacks fall below 5. From 9 stacks on, on normal, it stays out until the armour has run out (0125, below). On normal the damage dealers leave his two Conflagrations (39994) for after him (0127, below). Stock moves of that tank are held while it is where it should be or has a free spot to walk to; with none free, stock tanking resumes. Everyone else keeps 6 yd (steps out to 8) from the lava. |
| Beauty (39700) | Ranged bots and healers move apart until nobody is within 8 yd, and stay near the tank (0114, below). Runty (40015) is never a target; Lucky, Spot and Buster (40008, 40011, 40013) are not targets while out of combat, since on normal each is pulled alone. |
| Ascendant Lord Obsidius (39705) | His shadows (40817) are never targets: they absorb all damage (76164) and turn on whoever hit them last (76167). A bot a shadow follows within 10 yd walks out to 12 yd from it, only to spots within 30 yd of a living healer. "Wardens first" needs no code: Obsidius (and his shadows) carry `IMMUNE_TO_PC` until mod-leeroy frees him at the last warden's death, and playerbots never picks an immune target. |

Priorities: Skullcracker run `ACTION_EMERGENCY + 20` since 0100 (above every priority any strategy registers:
`brc_escape_priority_test` walks them all; `ACTION_EMERGENCY + 5` before); shadow `ACTION_RAID + 3`; chains and the
chain shot `ACTION_RAID + 2` (the attack only while the chain is not the target, the shot only while
it is); the burst on a chain, beam, Karsh and lava moves `ACTION_RAID + 1`; leaving a kneeling zealot (0112)
and Beauty's spread `ACTION_RAID`.
`BrcPositionMultiplier` holds every stock `MovementAction` and reach-spell action while one of
the holds above applies (The Skullcracker, a beam post, waiting out Evolution, Karsh's tank),
and since 0108 a cast that takes the bot to its target while The Skullcracker comes;
target picking (`AttackAction`) and `AvoidAoeAction` always pass.

A spot counts as free only if the map's collision check (`Map::CheckCollisionAndGetValidCoords`)
ends the way there within 1 yd of it: for a bot on the ground a navmesh wall cuts the move short
without failing it, so a move that "succeeds" can still leave the bot in the beam or the lava.

## Karsh's armour runs out at 9 stacks (0125)

Each new stack of his armour hits the whole group with a Heat Wave for 900 times their number. His tank took him back
into the lava with 5 s left, whatever the stacks, and each trip brought about two more. In 14 fights the dojo recorded at
item level 245 the trips ended about every 15.5 s. The sixth came at 86 to 87 s and hit everybody for 24,000 to 28,000
within two seconds, where a healer has 22,000 to 25,000. None of the eight shorter fights lost anybody in it; four of the
six longer ones did.

So from 9 stacks on (`KARSH_COOL_STACKS`) the tank stays out of the lava until the armour has run out, and then heats it
again as at the start of the fight. The stacks are all it goes by: it remembers nothing, and armour it can't read counts
as none, as before. Played through those 14 fights, the rule ends at 10 stacks instead of 16 and makes a fight about 7 s
longer; that is an estimate. What it costs is the time without armour, in which he takes almost no damage, and five or
six small waves as it is heated again.

Heroic has no such limit yet. There his Bound Flames come each time the armour runs out, and nobody has looked at whether
the party can take them.

## No Army of the Dead (0126)

The army is up to eight ghouls (24207) for 40 s. Each second every one of them taunts whatever stands within 15 yd
(43263). The game spares only creatures with the boss flag in `type_flags`, and none of the five bosses here has it, so
the army takes them off the tank. At Karsh that means nobody walks him back into the lava: in three of 14 recorded
fights his armour ran out by itself and he stood off it for 10 to 25 s. Each of the three had a death knight. Whether
the army was out then, those logs don't say; the dojo's log now names whoever he is on, a ghoul by its entry.

So `BrcBurstMultiplier` holds "army of the dead" for every bot in the whole dungeon, the blood tank with low health
included, on normal and heroic. A hold that only starts with the boss would come too late: 15 of 18 recorded pulls of
Obsidius had a pack big enough for the army in the 44 s before him, and the ghouls stay for that long. They also draw
packs on trash: in all four recorded sightings here, mobs still standing at their spawn 14 to 32 yd away went for a
ghoul. (The log shows ghouls only in such cases, so it doesn't say how often that happens.) What it costs is one long
cooldown on trash for unholy and frost. Left alone: an order by chat, and a player's own death knight.

Nothing else the bots call taunts a boss here. By the spells' data three more could: Twin Howl (58857) of an enhancement
shaman's Spirit Wolves and Taunt (53477) of a hunter's tanking pet, both of which playerbots switches off in a dungeon
group (`PetsAction.cpp`), and the Greater Earth Elemental, which no bot calls.

## Karsh before his Conflagrations (0127)

Two Conflagrations (39994) walk round his forge and join his fight, each with about a third of his health. A melee bot
picks whoever in reach has the least health, a caster whoever falls within 30 s, so the damage dealers turned to the two:
in 16 fights the dojo recorded at item level 245 they were on one in 428 of 513 readings while one lived. He lost about
0.7 % of his health a second in that time, and 2.2 % once both were dead. Fights in which both joined took 69 to 110 s,
those with one 56 and 61 s, the one with none 43 s. Of the 16 deaths 12 had a Heat Wave as the last blow; the waves grow
with the length of the fight. Three were Burning Metal and one his Cleave, on somebody who had just taken 23,760 from
waves. None came from a Conflagration.

So on normal the damage dealers and the healer's spare hits stay on him and leave the two for afterwards, while all of
this is so: his armour is hot, a living tank has him, and that Conflagration is on a living tank as well. What can't be
read counts as not so, and then everybody picks as before.

- **One that turns to somebody else** than a tank, a healer or a pet too, is a target in that same moment. The other one
  still waits.
- **A person's word comes first.** A bot goes to a Conflagration that carries the skull or the bot's own mark, or that
  it was ordered to attack. The other one still waits, and once the mark or the order is gone the bot goes back to Karsh at
  once. The game doesn't say who set a mark. So a tank that marks by itself (the strategy `mark rti`, which the guild's
  tanks get in raids only) would count as a person here.
- **No going back and forth.** What ends the rule ends it at once, and it begins again only after 3 s without a break
  (`KARSH_FIRST_HOLD_MS`). That's how long a taunt lasts, so he's on his tank by threat by then. While his victim or his
  armour changes every 3 s or faster, nobody turns to him.
- **With his tank dead** nobody takes him back into the lava: his armour lasts 17 s at most, and then he takes almost no
  damage. The stock picks suit that: a melee bot finishes him if he has less health left than a Conflagration, and else
  takes one of the two.
- The tank's own pick, area spells and heroic stay as they were.
- **If the Conflagrations get their fire aura (75083) back, this rule has to be looked at again**, because then it's no
  longer right to leave them alone. Their template has it: fire damage every 2 s to everybody within 15 yd. Today it
  never runs, because both spawns have a `creature_addon` row of their own whose `auras` are empty.

`Playerbots.BrcKarshFirst = 0` switches it off. How long his fights get with it, and whether he stays on the tank while
three damage dealers are on him, only a run can show.

## Karsh's tank on the ramp (0128)

A run in the dojo ended at its 60 minutes with Karsh at half health. Its tank had dragged him up the ramp east of the
forge, 49 yd from the lava. From there all six straight lines into the lava end at the ramp's foot, after about a yard.
So the plan had no spot, the tank stood still, his armour never got hot, and he took almost no damage. The navmesh has
a way of 50 yd.

Now a tank that none of the six straight lines takes into the lava asks the navmesh. It takes the way if all of this is
so:

- The way is whole, touches no lava or slime on its course, and ends within 1 yd of the spot and 2 yd of its height
  (0118's check).
- It is at most 70 yd long (`KARSH_WAY_MAX`) and at most 10 yd longer than the straight line (`KARSH_WAY_EXTRA`).
- **No idle enemy stands within 20 yd of any part of it** (`KARSH_WAY_CLEAR`), or the tank would bring Karsh to the next
  group. His own two Conflagrations don't count, nor does anything that fights already, is dead or can't be attacked.

Anything that can't be read counts as not so, and then the tank stays where it is, as before. So it does on the west
side of the forge, where most ways lead past the slaves at work. Where a straight line is free nothing is searched, and
the way out of the lava stays as it was. Heroic has the rule as well.

The plan is asked for with each of the bot's movements, so an answer holds for half a second (`BRCKarshWay.h`), for that
tank in that instance only. If somebody walks up to the way, the next answer gives no new order; one that is under way
is walked to its end. Once the tank hasn't had him for 5 s the fight is over, and the next one starts from nothing.

To the server his lava is plain floor. The forge's model has magma, but 1.5 yd below it, and the core counts a point as
in it only from 0.1 yd above the surface down. So no part of the way had to be exempt from the check on lava.

`brc_karsh_way instance bot yd way_yd` in `Playerbots.log` says that the way was taken: the tank's yards to the lava in
a straight line and those of the way. `brc_karsh_no_way instance bot yd why enemy` says why none was: `no_path`, `lava`,
`level` and `short` as in 0118, `long` or `detour` for the two limits, `enemy` with the entry of who stands there; or
playerbots refused the order: `cannot_move`, `earlier_move` or `refused`. Each comes once for a fight, and
`earlier_move` only until a way was taken: Karsh walks behind the tank, so the spot shifts a little with every answer,
and the order that still moves it is the walk's own. It doesn't use up the line for a real reason either. With neither
line a straight line was free, or the switch is off.

`Playerbots.BrcKarshPath = 0` turns it off. The places come from one recorded fight and the navmesh; no world has run it
yet.

## The way down Corla's ramp (0118)

In the dojo bots that were called to a post stood still on the ramp above her floor, one until 76 s into the fight, and
the beam fed the zealot meanwhile. A bot walks to its spot in a straight line, and where a navmesh wall cuts the line
short it walks to that point and stays there. The navmesh says that from the ramp above its foot at (588.8, 956.8) the
line to the west post is cut at the ramp's edge. From the ramp's west edge, where they stood, it is cut to the east post
as well (up to about x 591.2 at y 940 and 589.1 at y 952). So this is most likely why they stood.

Now a bot that no straight line takes to within 1 yd of its spot asks the navmesh for a way. It takes the way if it is
whole, touches no lava or slime, and ends within 1 yd of the spot and 2 yd of the zealot's floor. The move is then
ordered to the spot itself, and the core walks the navmesh round the corner. Without such a way the bot walks as before.
So it does wherever the straight line reaches, and then nothing is searched. The ramp is nowhere in the rule.

Each such order writes `brc_beam_way instance bot yd way_yd` to `Playerbots.log`: the yards in a straight line and those
of the way. playerbots takes the same order again after 5 s, so a long walk can write two. Such a line for the east post
is no fault: the ramp's west edge has no straight line there either.

Where the straight line is cut and the way isn't taken, `brc_beam_no_way instance bot yd why` says so, once for each call
to a post. `why` is the first reason that holds: `no_path` (no whole way), `lava`, `level` (it ends on another floor),
`short` (it ends beside the spot); or playerbots refused the order: `cannot_move` (rooted, feared and the like),
`earlier_move` (an earlier order still runs) or `refused` (for a reason of its own, such as a module's boss mechanic). The
same order within 5 s of the last one is no refusal and writes nothing. So for a called bot that stands without either line
the straight line was open from its place, or this action never ran (or the switch is off).

`Playerbots.BrcBeamPath = 0` turns it off. The places come from recorded tries and the navmesh; no world has run it yet.

## Beauty's spread (0114)

Until 0114 the spread was playerbots' `MoveFromGroup(8)`: straight away from the average place of everybody else,
without a limit. Bots that stood together all went the same way, so the gap between them didn't open and they went on.
In the dojo healers walked up to 70 yd from the tank, and stayed more than 38.5 yd away (`Playerbots.HealDistance`) for
up to 18 s. Now `BeautySpots` (`BRCBeautySpread.h`, no game objects) lists the spots, the best first, and the bot takes
the first it can walk to:

- **Which way:** away from the nearest member, to 9 yd from it. On the same spot (0.1 yd) each goes to its own side, by
  the order of their GUIDs, so that they don't swap.
- **A wall there:** the next of 16 directions, ever farther to either side. A way that the map's collision check cuts
  short counts as blocked. With none free the bot stays, and the rules below this one get their turn.
- **The tank:** no spot farther than 28 yd from it. A bot that is farther out already, or can't see the tank, is not
  taken farther out than it is. A healer that sees the tank only takes a spot from which it still does, since no rule of
  stock's brings a healer back to a member it can't see. With no living tank a damage dealer stays within
  `Playerbots.HealDistance` of the nearest healer.
- **Beauty:** no spot within 13 yd of her, since Flamebreak (76032) knocks back everyone within 12 yd. The old spread
  never went inward; this one may.
- **The gap:** every spot opens it. Those with 8 yd to everyone come first, then the widest. The way there may end up to
  a yard short, so all of these limits are asked again for the place where it ends.
- **A healer stays** if everyone within 8 yd of it is a bot that deals damage from range: those make room. Beside a
  person, a melee bot, a tank or another healer it goes itself.
- **On its way** a bot is left alone, and no spot is looked for.

It says nothing about her fear (Terrifying Roar, 4 s, the tank included) and her charge, which take bots away too. The
charge always goes to the farthest player, so the old spread also chose whom she charged.

Each step writes `brc_beauty_spread instance=77 bot=11 to_yd=9.0 tank_yd=23.0 tried=1` to `Playerbots.log`: how far the
place it ends at is from the nearest member and from the tank (-1.0 with none alive), and how many spots it took.
`Playerbots.BrcBeautySpreadNearTank = 0` brings the old spread back. `MoveFromGroup` itself is unchanged.

The rule was tried on the places recorded in two dojo fights and in a model, on flat ground. No world has run it yet.

## The healer at Rom'ogg's chain (0116)

The chain roots the group until it is dead, and whoever is still rooted when the blow lands dies. Until 0116 a healer it
held mostly stood there and healed nobody: 0098's guard had it off healing, and stock lets a healer attack only from 40%
mana and with everybody at 85% health. Now a healer that `BrcChainToKill` sends to the chain hits it:

- **Only while no other mob attacks anyone of the group.** Rom'ogg and his chain don't count: he swings at nobody while
  he casts. With mobs on the group stock's rule stays. In the recorded chains a member with mobs on it lost 69% of its
  health in its last 5 s (the middle one), so no limit on health would save it.
- **With everybody at 70% health or more,** itself included. The rule sits below every real heal and above what only
  tops somebody up.
- **From 25% mana.** A chain costs it 4 to 10 points.
- **With what:** instant and short spells of its class (`ChainHealerShots`), none longer than 2.5 s.
- **A druid leaves its tree for it,** since neither of its two spells can be cast there. Its next real heal takes it
  back in, which costs a turn and 13% of its base mana. So it stays in the tree once the chain is at 25% or less. A
  druid with the `blanketing` strategy is left to stock.
- **A cast it began is cut** when somebody is hurt and the group is attacked or somebody is below 70%, and the healer
  decides in its next update: a bot decides nothing during a cast. Stock's own casts are left alone. The core tells of a
  hit before it takes the health, so the hit that takes somebody below 70% shows at the next one, or at the healer's
  next turn. When the chain dies during a cast, stock cuts it at the healer's next turn and waits once more: up to 1.4 s
  without a heal, which is left as it is.

**How often it will act:** on about 28% of the chains, carried over from one batch to all 139 recorded ones. No other
mob was on the group in about 61 of 139 recorded chains (44%, an estimate). The healer was alive in 51 of these at most,
and it needs the mana, too: in the one batch that logs both, the rule would have acted in 8 of 21 chains, and in 4 of
those 8 stock's rule hit already. Read it from the line below, not from the mobs alone. No world has run it yet.

At each blow one line per healer goes to `Playerbots.log`, with the switch off too:
`brc_chain_healer instance bot cast hits own cut looks attacked heal_first low_mana in_tree mana mana_end low`.
`hits` counts every cast that hit the chain, stock's included, `own` the casts this rule began and `cut` those it cut
again. `looks` is how often the healer decided at the chain, the next four how often each reason kept it from hitting,
`mana` and `mana_end` its mana in % at its first and last look, `low` the lowest health it saw. `na`: it never looked.

`Playerbots.BrcChainHealer = 0` leaves it to stock's rule.

## Who cannot get out of The Skullcracker (0115)

The blow (75428) deals 57,000 to 63,000 physical damage before armour. Late in the cast a bot uses what its class has
for a member that cannot get out any more. `BRCDefenses.h` holds the rules.

- **Who counts:** a member that is rooted in the 13 yd zone, or that is free but has less time left than the
  straight way to 12 yd takes. No way out is shorter than that one, so a free bot that can still make it is never
  stopped.
- **When:** from 2.5 s before the end (a global cooldown, one of the bot's decisions, 0.3 s to spare). A bot with
  two members to save and two spells for them starts at 4 s.
- **For whom:** the healer, the bot itself, the other damage dealers, the tank. A bot with something of its own
  ready is left to itself. A person's own spells don't count, since no bot can tell whether they will use them.
- **Ready means that the game would let the bot use it:** no cooldown, the right stance, a shield for Shield Wall, the
  mana, no Forbearance (25771) and no mark of Avenging Wrath (61987). Only the global cooldown and a cast of its own
  are left out, since both are over in time. playerbots' `CanCastSpell` can't answer this: it leaves the spell's
  scripts unloaded, and the paladin's marks are checked there. A warrior who doesn't tank has nothing by this rule.
  Nor has a stunned member: the game would let a mage use Ice Block then, playerbots doesn't. Runes aren't asked for,
  which concerns only Bone Shield, and that saves nobody from this blow. A leap counts only if it ends out of the zone
  from where the member stands. A mage with walls all round has no Blink, so another bot sees to it.
- **With what,** in this order: a leap out of the zone, Deterrence, an immunity, Guardian Spirit, less damage. What
  only the bot itself can have goes first within a kind. Less damage is used only when the member survives with it,
  worked out from the most the blow can deal, its armour, its auras and its health now. The bot's glyphs count: Shield
  Wall takes off 40% with its glyph, not 60%. What a script adds, as to Icebound Fortitude, does not. Absorbs (Power
  Word: Shield, Ice Barrier) are left out on purpose: somebody may get help they didn't need, never too little. Health
  and armour from a buff count in full even if the buff ends before the blow, which matters only for a tank already low.
- **What is on a member already** (an immunity, Guardian Spirit, less damage, Deterrence) counts only if it lasts until
  the blow lands. A second Pain Suppression takes the first one's place, as the core keeps no two ranks of a spell and
  no two of an exclusive `spell_group` on one target. So it saves nobody the first one doesn't. Different spells
  multiply. Hand of Sacrifice moves 30% of the damage to the paladin. No bot uses it for this, and the sum leaves it
  out, so a member under it may get help it didn't need.
- **Never on a tank:** an immunity or a leap. He would turn to the others.
- **How a spell is recognised:** by its data. It is instant, has a cooldown, ends by itself, goes on the caster or
  an ally, and leaps, deflects spells, gives immunity to physical damage or lessens it. Guardian Spirit (47788) is
  known by its id, since a script does its work. Cloak of Shadows and Anti-Magic Shell don't pass: the blow is
  physical.
- **The root (82192) has no mechanic,** so freedom effects, trinkets and shapeshifts do nothing against it. An
  immunity to physical damage takes it off as it lands, and ends with the blow: a mage could do nothing in Ice Block
  for seconds more, nor a rogue hit anything under Hand of Protection. Blink works too. It goes straight away from him
  if it can, else in the next of 16 directions that ends 13 yd or more from him.
- **Deterrence** turns the blow aside only from the front, by the core's code. The bot turns to him and keeps facing
  him for the last 2.5 s. No world has shown yet that it works, so it counts as safe nowhere.
- **A cast in the way** is cut 3.9 s and 2.4 s before the end, only for a bot with something to use, and that bot
  decides at once. A bot immune until the blow has landed keeps its cast and isn't woken. Its way out is searched all
  the same, since it runs out at its next turn: no world has shown yet that the immunity holds. A channel isn't kept,
  since a bot that channels goes on deciding.
- **Avenging Wrath no longer waits for a chain** (it did since 0098, and 0104 cast it at the first hit on one). Its
  mark keeps Divine Shield, Divine Protection and Hand of Protection off the paladin for 30 s, and the blow lands
  within 15 s of a chain. Cast at the pull, it is over before the first one (45 s in). A second one, after the first
  blow, nearly always blocks them, since it goes off as soon as it is ready. That matters only in fights over about
  2.5 minutes.

`Playerbots.BrcSkullcrackerDefenses = 0` turns all of it off. Three lines about it go to `Playerbots.log`, and a fourth,
with the switch off too, tells how long a bot stood after its root dropped:

| Line | When | Fields |
|---|---|---|
| `brc_defense_used` | something was used | `instance bot cast spell kind target left_ms yd rooted` (`yd` and `rooted` are the target's, read before the spell lands) |
| `brc_defense_unused` | the blow comes and something ready was not used | `instance bot cast spell kind target why`: `gcd`, `casting`, `refused` (the game says no) or `turn` (the bot had none in time) |
| `brc_defense_result` | the blow was dealt, one line per use | `instance bot cast spell kind target struck miss alive`: `miss` is the core's code (7 immune, 9 deflected), -1 when not in reach |
| `brc_escape_start` | the blow comes, one line for each living bot | `instance bot cast freed_left_ms step_ms chain_left_ms`: what the cast had left when the bot's root dropped in the blast, the time from there to its first step, and what the cast had left when the last chain died |

For example `brc_escape_start instance=77 bot=11 cast=2 freed_left_ms=5000 step_ms=100 chain_left_ms=6100`.
`freed_left_ms` is `na` for a bot that was not rooted in this cast, whose root dropped outside the zone or by an
immunity, or that is still rooted. `chain_left_ms` is `up` while a chain still stands, and `na` when none died in this
cast. A root outlasts its chain by up to 2 s, so it says which roots would have ended in time without any help.
`step_ms` is `na` then too, and for one that never set off. A step is any way of leaving the spot, a leap included.
Only the first root of a cast is timed, to the update of the world in which the bot set off. A blow without these
lines means the log is broken, not that nobody was rooted.

`kind` is `leap`, `deflect`, `immune`, `spirit` or `reduce`.

## Limits and open questions (dojo)

None of this has run in game. The checklist for the dojo gates (plan Task 10):

- Rom'ogg: do bots hit the chain and not Rom'ogg while rooted; does anyone stand in The
  Skullcracker; does the held `dps assist` leave a bot idle after the chain dies (it should
  resume at once, since the multiplier only holds while a chain lives).
- Rom'ogg in the dojo (2026-12-22): every seed of the gate's sets ended at his pull, most of them
  to The Skullcracker's blow. What the mechanic does, read from the core and mod-leeroy's script:
  Chains of Woe (2 s cast) teleports every player on the map to him (75437) and raises the chain
  6 yd in front of him; the chain channels 75441 on itself for 20 s, rooting every player within
  12 yd each second (82192, 2 s). So while a chain lives, everyone is rooted inside the blow's
  12 yd, and The Skullcracker (begun about 3 s after the chain, landing about 12 s later) hits
  whoever is still rooted. The dojo's round-0 lines (`dojo/README.md`) say who hit the chain,
  when it died and who the blow killed.
- What counts as a Call for Help join in those lines, and when one lands in another pull: the
  round-0 block of `dojo/README.md`.
- The chain's spell listener reaches only the bots `BrcChainToKill` already sends to the chain when
  75441 is cast. Nobody is rooted yet then (the root is the channel's periodic 82192), so a tank's or
  a healer's cast at Rom'ogg is never cut; whether 75441 also ticks as it is applied is unchecked.
  And a bot takes the request only at its first AI pass after the near teleport's pause (1-2 s,
  `SetNextCheckDelay`), then one react delay, so only a cast still running by then is cut.
- The near teleport pauses a bot: its ack (`HandleTeleportAck`) calls
  `SetNextCheckDelay(urand(1000, 2000))`, so every bot stands idle for 1-2 s after Chains of Woe
  pulls it in, out of the 12-15 s before the blow lands.
- Bots stay out of minimal mode here (`AllowActive` is true off the overworld maps and in
  combat). One race remains, not fixed: with `RandomBotTalk = 1` the chat-packet handler
  (`SMSG_MESSAGECHAT` in `PlayerbotAI`) calls `AllowActivity()` outside `UpdateAI`, and an
  evaluation mid-teleport can cache false for up to 5 s. It is not systematic.
- Corla in the dojo (2026-12-25, item level 196, before 0112): with no evolved zealot alive, the tank
  or a damage dealer was on something other than Corla in 22 of 153, 439 of 512 and 713 of 732 readings
  of three won tries, and she lost 1,831, 1,265 and 961 health a second. Who opened on a zealot in the
  last two is open. Dungeon-clear doesn't read this list. Its pull scans skip what a living boss summoned, and
  since its patch 0033 its own list (`DcNeverTargetRegistry`) has the zealots too, as a safety net. Its two
  assists ask neither, so a first contact with a kneeling one can still happen; "brc leave zealot" ends it.
- Corla: the hand-offs come from a model, not from a run. It has a stack every 0.4 s, casts of
  up to 3 s, bots that react in 0.5 to 1 s and fights of up to 640 s (round 2's kills took 215,
  537 and 639 s). The dojo's gate allows a zealot 15 s of feeding in one stretch (C4); evolving
  takes 40 s. The longest stretch was about 5 s with three damage dealers. With two and the
  healer, or after one of three dies, it was 14.8 s with bots that react in 0.5 s. At 1 s it was
  15.6 s, and 5 of 40 and 11 of 40 long fights went over C4's bar. With one damage dealer and the
  healer every fight goes over it (20 s at worst); with none the posts stay empty and the zealots
  evolve. Holders peaked at 84 stacks, the healer at 59. Not in the model: Dark Command's fear
  (75823, 3 s; its 2 s cast can be kicked), knockback, lag, a party of players and bots. Whether
  any bot ever finds no free spot out of a beam, and what stock movement does then. An edge that
  stops a relief was found at the ramp (0118).
- Karsh: whether he really stops inside 5 yd of the middle, whether 5 stacks and the 5 s
  refresh suit the healer, and the tank's path back in through the lava. Whether he comes along as soon
  as his armour has run out (0125): in three recorded fights it ran out by itself, and he then stood 7 to 15 yd
  from the lava for 10 to 25 s, probably on somebody other than the tank (0126). Whether the
  fallback spots stay inside the forge, and whether the tank is ever released.
- Beauty: whether the 8 yd spread fights with stock ranged positioning in her small cave.
- Obsidius: whether the shadow walk keeps healers in reach, and whether stock melee hits a
  shadow that stands in front of Obsidius (the exclusion covers target picking, not cleaves).
