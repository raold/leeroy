# Blackrock Caverns (patches 0092, 0098, 0104, 0105, 0108, 0109 and 0112)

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
list of units that are no target, playerbots' own pick with it, and "brc leave zealot". The `patches`
workflow builds them all against the patched module.

## The fights

| Boss | What the bots do |
|---|---|
| Rom'ogg Bonecrusher (39665) | Damage dealers attack the nearest Chains of Woe (40447) within 40 yd. The chain never enters combat (`CANNOT_ENTER_COMBAT`), so no attacker list holds it: the strategy targets it by entry, and `dps assist` and `tank assist` are held while the bot has a chain to kill, so nobody flips back to Rom'ogg every tick. While he casts The Skullcracker (75543, 12 yd), a bot free to move within 13 yd of him (2D; 17 before 0109, 16 before 0100) runs out and stock moves (reach melee, formation) are held; a rooted bot keeps hitting its chain, and a ranged bot already 13 yd or more out keeps shooting it. Since 0100 the run follows a checked path: the escape goes to a spot the bot can walk to on rings of 17, 19 and 21 yd around him, every 22.5 degrees, tried nearest the bot first, each on a path of its own (the path generator is cleared before each, since it would splice the next path onto the last one's corridor). A spot counts only if the navmesh gives a whole path (no incomplete, short, shortcut or straight-line one), the path ends within 1 yd of it, no point of it is in lava or slime (the bots' navmesh filter excludes both; the map's liquid data is read too, a bridge over lava not counting), and it is on the bot's level: its floor, read through the map from 4 yd above the bot (the bot's own `GetMapHeight` would look from its height above that, 6 yd or more up), lies within 4 yd of the bot's height, and the path ends within 2 yd of that floor. A path the generator refuses (no floor found) counts as none. Since 0109 the way with the least time in the blast wins, its yards until it is out of the 12 yd for good, whether or not that is quick enough. Before, it was the shortest of the first 8 valid ways, which could lead past him. The search still stops after 8 valid ways once one of them is as quick as a way can be (within half a yard of straight out); otherwise it tries 16 spots on a close ring of 14 yd next, and then the rest of the 48, until one is. A close spot wins only when it saves more than half a yard; among ways that take the same time, the shortest does. The zone is 13 yd because a bot counts as there within 1 yd of its spot, so one at a close spot is out of it. `Playerbots.BrcSkullcrackerQuickestWay = 0` takes the shortest of the first 8 again; the zone stays. Each bot's escape is searched once per cast and kept for it, never per tick: as the cast starts (an `AllSpellScript` on `OnSpellPrepare` of 75543, for every free bot already within 13 yd) and as a bot's root drops while the cast comes (a `UnitScript` on `OnAuraRemove` of a root aura). A bot that will move (one not already within a yard of its spot) has its cast or channel cut, heals included, so the escape runs on its next tick: at once by the cast's listener, which runs in Rom'ogg's cast on the map thread that updates the bot and its AI, outside any aura code; after a root drops in the bot's next update, by an event of its own, since that listener runs inside the aura's removal (through `RequestSpellInterrupt()`, in the bot's own time, before 0108 and with its switch off). Since 0108 a bot whose root drops also decides at once: in the same update, or in its next when a cast has to be cut first. Its own time for it would be up to 0.7 s off, and after a cut that long once more. This is for a bot that is free, in the zone and about to move while he casts The Skullcracker, for nobody else. All roots drop together, so the searches are spread: an update of the map that has tried 32 paths begins no other search, and the bots still waiting decide nothing until theirs, one update later. Neither acts for a bot leaving the world, teleporting, logging out or on another map. Each search logs `brc_escape_search instance= bot= cast= tried= valid= ms=`, and since 0109 the refused ways by reason, the spot it chose, that way's yards in all and in the blast, and what the shortest way would have cost (`dojo/README.md`). The move is a forced one, so an earlier move's wait never holds it back; with no checked way out (`NoPath`) or none searched in this cast (`Unsearched`), the old step-out to 14 yd runs (18 before 0109). The cache counts each Rom'ogg's casts by instance and guid. Since 0108 a run that broke off starts again. `MovementAction` refuses a repeated order for the time the walk should take, and the same spot for 5 s, by the clock alone; so a bot whose run a charge, a blink or a knockback ended stood in the blast until then. Now, on this run only, a bot that stands still gets its order again on its next update, and one that moves gets it on the second update in a row that brings it neither further from him nor nearer its spot (never on every update, which would start its path anew each time). A bot without a real player as master updates every 500 ms in combat. Each order after the first logs `brc_escape_again instance= bot= cast= order= yd= moving= casting=`: the order's number in this cast, the bot's distance from him, whether it moved, and the hard cast or channel it began since its last order (0 for none). And while the cast comes, a free bot casts nothing that takes it to its target: a spell with a charge effect in its data (96 or 149: Charge, Intercept, Intervene, Bear's Feral Charge, Demon Charge), or Killing Spree (51690), whose jumps its script makes, so its data does not show them. Blink and Disengage (effects 29 and 138) leap away from the bot's target, not from him, so they are held as well unless that target is he. A charge is held wherever it leads: one that would take the bot out of the zone, or a bot far outside it to a mob farther out, isn't told apart. Each spell held logs `brc_charge_held instance= bot= cast= spell=` once a cast. `Playerbots.BrcSkullcrackerKeepRunning = 0` turns all of this off, but for the log: `brc_escape_again` still tells of an order that playerbots' own refusals let through a second time. Since 0098: the tank attacks the chain while rooted and he attacks nobody (he has no victim, since mod-leeroy's Rom'ogg stops his swings at Chains of Woe, or he casts The Skullcracker); the healer attacks it while rooted, unless its guard has it healing (it breaks off when anyone living is below 50% or the tank below 60%, and goes back once everyone living is at 70% or more; mana never counts). A rooted melee bot out of melee reach shoots the chain with its class's own actions, the first that runs: death knight Death Coil, Icy Touch, Howling Blast; shaman Earth Shock, Flame Shock, Lightning Bolt; paladin Judgement of Wisdom, Exorcism, Hammer of Wrath; warrior Heroic Throw, Shoot; rogue Shoot; a cat druid nothing. A bot already auto-shooting its chain does not cast Shoot again (a recast restarts the auto-shot's timer). Turning to the chain cuts short a damage cast at Rom'ogg (never a heal or a buff, nor a cast at anything else, an area cast with no target included). The engine does not run while a cast is being cast, so a hard cast is stopped by a spell listener (`BRCScripts.cpp`, an `AllSpellScript` on `OnSpellCast` only): when a chain casts its own channel (75441) as it comes up, each bot on the map that `BrcChainToKill` sends to the chain with such a cast gets `RequestSpellInterrupt()` (the damage dealers: nobody is rooted yet, so not the tank or the healer), and takes it after the near teleport's pause, so only a cast still running then is cut. The attack action itself cuts a channel. The boosts and trinkets on `BrcRules::ChainBurstNames` (Bloodlust and Heroism among them; two exceptions below) wait while he is engaged and no chain is up within 60 yd of him, one window for every bot. Since 0104: a bot whose attack on a chain takes effect sends its pets and guardians to that chain too, one order a chain; once the chain is dead the core sends them on at their owner's next swing or harmful cast, so they get no order back. The order comes with the bot's own turn to the chain, so a bot whose target is the chain already, by a player's attack order, sends no pet. And a damage dealer that has just hit its chain, and has it in reach, fires the held boosts and trinkets it has ready, whatever the fight's "balance" says (the stock triggers wait for 50 or less): those without a global cooldown together, the others one at a time with a hit between them. Fire Elemental Totem and Summon Gargoyle are left out: the elemental and the gargoyle fight only what they are in combat with, and a chain never enters combat. For these two the hold is the other way round: they wait while a chain is up and are free on Rom'ogg when none is. Switching a bot's `boost` strategy off also stops this burst on the chain; hunters, warriors and death knights have no such switch. |
| Corla, Herald of Twilight (39679) | The posts are the three spots where mod-leeroy's Corla summons her Twilight Zealots (50284; the middle one kneels on heroic only). Bots hold them in turns (`BRCBeamTurns.h`, one ledger for each instance): the damage dealers, ranged first, then by GUID, and the healer too while only one or two of them are alive. With no damage dealer alive nobody holds a post and the healer heals. Tanks and players are never given one, nor is a bot Corla has turned. A post belongs to the living zealot at its spot, so a zealot that evolves (39987, `UpdateEntry`) leaves its own post empty and moves nobody else. The post is 3 yd in front of the zealot on the line to its beam's source (the nearest 39842 stalker, as mod-leeroy picks it). Evolution (75697) gains a stack every 0.4 s in the beam, turns a player at 100, and goes 15 s after its last stack (DurationIndex 8 in the server's SpellDuration.dbc); its stacks never fall before that. A holder leaves at 82 stacks (damage dealer) or 57 (healer), so that it stays under 85 and 60 when it reacts a second late. Its relief, the next bot with no stacks and no post, is called 22 stacks sooner and walks to a spot 5 yd from the zealot on the same line. The beam goes to the player nearest its source, so the relief takes it on arrival; the old holder then steps out, and the relief moves up to the post. The first hand-offs are spread over the posts (at 30 and 60 stacks on normal), so that one relief can serve them all. With fewer bots free than posts in need, a post without a holder comes first, then the holder with the fewest stacks left. A relief that isn't on its spot 13 s after its call is let go: the next one is called, and the first casts again where it stands. (13 s leaves room for a fear on the way.) It is asked again only while nobody else is free. A bot can't act during a cast. So the cast of a holder that must leave is cut, the healer's too, and once for each call that of a damage dealer called as relief, which then starts no other before it stands on its spot. A called healer finishes its heal. A bot that takes turns but has no post now leaves any beam at once, even with no stacks. The healer leaves at 57 while it takes no turns (three damage dealers alive, or none), a tank at 70. With no zealot left nobody takes turns or is held. It steps to 4 yd from the beam's line, trying in turn straight out on its own side, straight out on the other, then 22.5 and 45 degrees each way, own side first. While a bot waits out its stacks, stock moves are held where it stands, so following or closing to cast never walks it back through a beam. A bot still in a beam with none of those spots free is not held: stock movement may find the way out before 100 stacks. Since 0112 nobody fights a zealot that still kneels (it takes 1% of any damage and fights nobody): no pick of something to attack chooses it, and a bot that is on one, by a pull or an order, turns to its own role's pick with its pet, just after its walk to a post (`brc_zealot_left` in the `playerbots` log). The list alone wouldn't free a tank, since stock lets one change only from a target that is fighting a tank. An evolved one is a target from the update in which its entry changes. Area spells may still hit a kneeling one. Even a player's "attack my target" on one doesn't hold: the bot goes back to its own pick. `Playerbots.BrcSpareKneelingZealots = 0` turns this off. |
| Karsh Steelbender (39698) | His tank (the bot he is attacking) walks him into the lava at (237.3, 784.8): it stands 2 yd past the middle on the side away from him, so he stops inside the 5 yd that heats his armour; else the middle, else 2 yd out turned 45 and 90 degrees each way. Once Superheated Quicksilver Armor (75846, 17 s) has 5 stacks and at least 5 s left, the tank walks out to 15 yd from the middle on its own side, else turned 45, 90, 135 or 180 degrees, else the same bearings at 18 yd; then back in when under 5 s are left or the stacks fall below 5. Stock moves of that tank are held while it is where it should be or has a free spot to walk to; with none free, stock tanking resumes. Everyone else keeps 6 yd (steps out to 8) from the lava. |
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
  any bot ever finds no free spot out of a beam, and what stock movement does then. Whether the
  floor between the posts has an edge that stops a relief.
- Karsh: whether he really stops inside 5 yd of the middle, whether 5 stacks and the 5 s
  refresh suit the healer, and the tank's path back in through the lava. Whether the
  fallback spots stay inside the forge, and whether the tank is ever released.
- Beauty: whether the 8 yd spread fights with stock ranged positioning in her small cave.
- Obsidius: whether the shadow walk keeps healers in reach, and whether stock melee hits a
  shadow that stands in front of Obsidius (the exclusion covers target picking, not cleaves).
