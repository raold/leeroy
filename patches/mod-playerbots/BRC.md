# Blackrock Caverns (patch 0092)

Blackrock Caverns is the first Cataclysm 5-man ported to this server, as map 645.
mod-leeroy scripts its five bosses (`modules/mod-leeroy/src/Dungeons/BlackrockCaverns/`);
patch 0092 teaches the bots the fights. `PlayerbotAI::ApplyInstanceStrategies` adds the
`cata-brc` strategy on map 645, like every other dungeon strategy. Interrupts, dispels and
healing stay stock.

The pure rules (thresholds, beam posts, Karsh's lava steps) live in
`src/Ai/Dungeon/BRC/BRCRules.h` and are tested by `tests/BrcRules.cpp`, which the `patches`
workflow builds against the patched module.

## The fights

| Boss | What the bots do |
|---|---|
| Rom'ogg Bonecrusher (39665) | Damage dealers attack the nearest Chains of Woe (40447) within 40 yd. The chain never enters combat (`CANNOT_ENTER_COMBAT`), so no attacker list holds it: the strategy targets it by entry, and `dps assist` is held while a chain lives so they do not flip back to Rom'ogg every tick. While he casts The Skullcracker (75543, 12 yd), a bot free to move runs to 17 yd and stock moves (reach melee, formation) are held; a rooted bot keeps hitting its chain, and a ranged bot already outside 16 yd keeps shooting it. |
| Corla, Herald of Twilight (39679) | Each living Twilight Zealot (50284) is paired with one bot damage dealer, ranged first, then by GUID; zealots by GUID. Tanks, healers and players are never given a post. The post is 3 yd in front of the zealot on the line to its beam's source (the nearest 39842 stalker, as mod-leeroy picks it). A bot on its post stays there (stock moves held). At 70 stacks of Evolution (75697) a bot steps sideways out of whichever beam it stands in, to 4 yd from its line; it walks back on only once the aura is gone. A bot within 6 yd of its post steps back on; one farther off waits for the aura to expire. While it waits (anyone at 70 stacks, or a post holder kept away from its post with stacks left), stock moves are held where it stands, so following or closing to cast never walks it back through a beam. |
| Karsh Steelbender (39698) | His tank (the bot he is attacking) walks him into the lava at (237.3, 784.8): it stands 2 yd past the middle on the side away from him, so he stops inside the 5 yd that heats his armour. Once Superheated Quicksilver Armor (75846) has 5 stacks and at least 5 s left, the tank walks out to 15 yd from the middle, then back in when under 5 s are left or the stacks fall below 5. Stock moves of that tank are held throughout. Everyone else keeps 6 yd (steps out to 8) from the lava. |
| Beauty (39700) | Ranged bots and healers move apart until nobody is within 8 yd. Runty (40015) is never a target; Lucky, Spot and Buster (40008, 40011, 40013) are not targets while out of combat, since on normal each is pulled alone. |
| Ascendant Lord Obsidius (39705) | His shadows (40817) are never targets: they absorb all damage (76164) and turn on whoever hit them last (76167). A bot a shadow follows within 10 yd walks out to 12 yd from it, only to spots within 30 yd of a living healer. "Wardens first" needs no code: Obsidius (and his shadows) carry `IMMUNE_TO_PC` until mod-leeroy frees him at the last warden's death, and playerbots never picks an immune target. |

Priorities: Skullcracker run `ACTION_EMERGENCY + 5`; shadow `ACTION_RAID + 3`; chains
`ACTION_RAID + 2`; beam, Karsh and lava moves `ACTION_RAID + 1`; Beauty's spread `ACTION_RAID`.
`BrcPositionMultiplier` holds every stock `MovementAction` and reach-spell action while one of
the three holds above applies; target picking (`AttackAction`) and `AvoidAoeAction` always pass.

## Limits and open questions (dojo)

None of this has run in game. The checklist for the dojo gates (plan Task 10):

- Rom'ogg: do bots hit the chain and not Rom'ogg while rooted; does anyone stand in The
  Skullcracker; does the held `dps assist` leave a bot idle after the chain dies (it should
  resume at once, since the multiplier only holds while a chain lives).
- Corla: how fast Evolution stacks; whether 70 leaves enough margin before 100 (the mind
  control), and whether the zealots evolve during the 15 s a bot waits out the aura. With
  fewer bot damage dealers than zealots (a human in the group), one zealot has no post.
- Karsh: whether he really stops inside 5 yd of the middle, whether 5 stacks and the 5 s
  refresh suit the healer, and the tank's path back in through the lava.
- Beauty: whether the 8 yd spread fights with stock ranged positioning in her small cave.
- Obsidius: whether the shadow walk keeps healers in reach, and whether stock melee hits a
  shadow that stands in front of Obsidius (the exclusion covers target picking, not cleaves).
