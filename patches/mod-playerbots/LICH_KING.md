# Lich King mechanics (experimental, opt-in)

Patch 0018 adds `Playerbots.LichKingMechanics = 0` to the playerbots config template.
It is off by default; shipping the patch does not enable it. An approved native
release and a supervised pull are required before enabling it in the installed
playerbots config. No live config or service is changed by this PR.

The encounter in this AzerothCore version has two different Frostmourne fights:

- **Normal:** one player enters with Terenas and a Spirit Warden. Healers heal
  Terenas with spells they know and can afford; bots interrupt Soul Rip when
  their class can, and damage the Warden through their ordinary rotation.
- **Heroic:** the raid enters together. Terenas is immune; there is no Warden
  healing objective. Every role dodges falling Spirit Bombs and approaching
  Wicked Spirits, while ranged damage roles shoot attackable spirits. The
  encounter script returns players to the platform.

The new action preserves the room boundary during transport, inside the room,
and after return. It prevents outside follow/assist targets from pulling a bot
back to the platform. The old LK actions cannot teleport victims out, snap their
height, kill spirits instantly, force a falling bot's death, grant Nitro Boosts,
or grant the old defensive/stun auras while this switch is on. Normal spell
costs, cooldowns, immunity and cast checks still apply. Other encounters are
unchanged. Real players and self-bots are excluded; since patch 0086 a bot
ordered to stay in combat or to be passive still dodges and only gives up its
attack and heal slots (see below). Emergency dodges use the reaction engine so
an ongoing cast or channel does not postpone Defile or bomb avoidance.

On the platform:

- Defile uses the core's `10 * object scale` damage radius, plus two yards,
  instead of estimating it from aura stacks. Paths cannot cross another
  puddle, deepen exposure to the current puddle, or leave the central platform.
  The actual navigation path is checked as well as its destination; missing or
  incomplete paths fail closed.
  The cast target moves away from the raid before the puddle spawns.
  The bounded search spans the whole platform diameter, so a grown puddle is
  not mistaken for a blocked route merely because its edge is over 28 yards away.
- Val'kyr rescue uses the actual passenger seat. Available damage bots and
  off-tanks all focus one carrier (patch 0086; they used to split across them)
  and use real learned stuns/slows. Main tanks keep the boss; healers keep
  healing and, since patch 0086, also use Hammer of Justice on a carrier in
  reach.
  The core releases the passenger on heroic below 50%; an empty carrier stops
  being a rescue target immediately. The allocation uses the same eligibility
  checks as execution, so a bot without slots (a combat stay or passive since
  patch 0086, a self-bot) never consumes a rescue slot; a bot with a non-combat
  stay takes one as usual. Target acquisition consumes one tick; an already
  selected target
  yields to the ordinary damage rotation.
- Ranged damage bots shoot Vile Spirits. Low, approaching spirits are avoided
  by every role instead of assigning an off-tank to soak them with free auras.
- If no validated route exists, the bot takes the best validated partial step
  outward (`partial_step`, patch 0086), or else reports `no_safe_path`; it
  never invents an unsafe fallback. `no_safe_path` is a failure to
  investigate, not a successful avoidance result.

## Supervised checks before leaving it on

1. Start with a normal pull and verify the imported LK strategy is active.
   In Frostmourne, observe genuine Terenas healing, Soul Rip interrupts, and
   Warden health falling from combat damage. Check that return happens only
   through the encounter's Restore Soul.
2. Check Defile at the edge and with an existing puddle in the escape direction.
   The target must move before the drop; no bot or owner should receive a free
   speed aura. Watch for `no_safe_path`, excessive movement, or follow actions
   undoing a dodge.
3. Observe a carrying Val'kyr: damage/stuns must come from actual casts, healers
   must continue healing, and released carriers must stop stealing targets.
4. On a heroic pull, verify bomb avoidance for healers, melee, tanks and ranged,
   plus real Wicked Spirit damage. Check that normal class casts still run
   between dodges and nobody attempts to heal immune Terenas.
5. Check Vile Spirit collision damage and deaths against the raid debrief and
   training hurt, including return from heroic Frostmourne. Compare both raid
   sizes; movement geometry is shared, encounter damage is not.

`lk_mechanic` native log records include instance, bot GUID, room, code, success
and target entry. They are sampled at most once per five seconds per bot, not a
complete count of casts. Codes include `terenas_heal`, `soul_rip_interrupt`,
`frostmourne_dodge`, `defile_drop`, `platform_dodge`, `partial_step`, `valkyr_stun`,
`valkyr_slow`, `valkyr_rescue`, `spirit_attack`, and `no_safe_path` (`valkyr_cc`
before patch 0086). `lk_mechanic_inactive` (patch 0086) names each raid member
the layer leaves out, once per reason and pull. There are no player names or
chat messages.

To roll back behavior, set `Playerbots.LichKingMechanics = 0` through the usual
approved native configuration procedure. That restores upstream LK behavior,
including its existing shortcuts; it does not undo an encounter in progress.

## Validation and limits

The patch includes a portable C++ policy harness (room/transport boundaries,
role/difficulty decisions, passenger release, Defile scale, route intersections,
platform edges and blocked routes). CI runs it beside the existing raid tests.
Native translation units are also checked with the Windows compiler.

These checks do not reproduce a full raid. A normal/heroic live pull is still
required to validate timing, spell throughput, navigation and encounter tuning.
This change neither awards nor guarantees an achievement or a Realm First.

## Remorseless Winter (patch 0084)

Both winters (68981 and 72259, with their 25-man and heroic ids) put an aura on
the Lich King that hits everyone within 45 yards of him every second
(68983/73791/73792/73793). The cast takes 2.5 s, so the first tick lands about
3.5 s after it starts. Upstream's winter action held every non-tank bot for 4 s
at one of the Vile Spirit spots, 29-38 yards from him: the first tick always
found the raid there. Without the heroic cheat buffs most of the raid died on it.
The patch applies whether `Playerbots.LichKingMechanics` is on or off.

- **No staging.** A non-tank inside 45 yards plus its reach plus 1.5 yards
  (48 yards for most players) drops its fight once and walks out: straight out
  from him, or straight for its winter spot when that costs at most one more
  yard inside. Leaving outranks its other actions. A forced move still pending
  from another action (a dodge, a plague delivery) is cleared first. A refused
  exit is cleared and retried the same tick, unless the pending move is that
  same exit and the bot is still moving; a reset, stun, root or knockback that
  stopped it counts as pending elsewhere. Higher-priority emergency dodges can
  still move it for a moment.
- **Early start.** When he turns passive and walks to the platform center for a
  winter (below 70% and again below 40%), non-tanks start leaving. From near him
  the cast and the first tick alone are too short; a bot 26 yards out at the
  cast still makes it. Tanks keep their usual flow until the cast.
- **Around, never through.** Every winter move, a tank's included, is routed: a
  spot inside the radius moves out to 50 yards on its bearing, and a path that
  would cut back in walks the ring in chords that stay outside. Detour steps
  around Defile and Shadow Traps keep the same limits. A non-tank's ordinary
  move toward a unit inside the radius (reach to melee, to cast, to heal, to
  resurrect) is dropped while the winter lasts.
- **Tanks** still hold the Raging Spirits and Shambling Horrors at the frost
  spots, 57-59 yards out; the assist tank taunts from the ring instead of
  walking in after an add. A tank keeps out of the damage line only (45 yards
  plus its reach), so a frost spot that line does not block is a straight walk,
  and it heads straight for the spot when that costs at most 7 more yards
  inside (from within 3.5 yards of the center it always does). Worst case, a
  tank just over 3.5 yards out on the far side leaves straight out and walks
  half the ring: about 28 s, holding no adds on the way.
- **Necrotic Plague.** During the winter (and the walk before it) a non-tank
  carrier only walks to a Shambling Horror at least 52 yards out; with none
  left it holds, and healers may dispel it. Known limit: the walk to such a
  horror is a plain move, not routed around the radius, so a carrier across the
  platform from it could cut through the winter. It is rare, since the horrors
  gather on the main tank at his frost spot.
- **The second winter's floor.** A Quake leaves only the central platform; the
  second winter rebuilds the ring 1.5 s after it lands. Until 2 s after that,
  no winter move goes past 42 yards. Bots wait at the edge, inside the winter,
  heals keep running, and they walk out once the ring is back. The first tick
  of the second winter can still catch them there.
- **The Quake.** The winter ends as the Quake starts (62.5 s after the cast
  began), so nothing holds the raid out past it. The Quake's 1.5 s cast plus the
  5 s before the edge shatters leave time to walk from any frost spot (at most
  64 yards out) in to 40 yards in under 3.5 s. A pending forced winter move that
  would refuse that walk is cleared and the walk retried.

Supervised checks: on both winters, deaths and hits from the tick spells above
should stop in `training hurt`; non-tanks should be outside 48 yards before the
first tick and stay out; the second winter's wait at the edge should end when
the ring returns; and everyone should be inside 40 yards before each Quake
shatters the edge. The policy and its timing are in `LichKingMechanicsPolicy.h`
and run in `tests/lich_king_mechanics_test.cpp`.

## Heroic Infest (patch 0085)

Heroic Infest (73780 on 10-player, 73781 on 25-player) stays on a raider until
one of its ticks finds them above 90% health (`spell_the_lich_king_infest_aura`),
and each tick hits 15% harder than the last. Healer bots topped up only to
`Playerbots.AlmostFullHealth` (85% by default), so a raider at 85-90% kept it
until the climbing ticks, or the first Remorseless Winter tick on top, killed
them.

- A healer bot near the Lich King tops up only the gap the ordinary heals
  leave: a group member above `AlmostFullHealth` and at or below 90% who carries
  heroic Infest. It picks the lowest such member within 40 yards, then the
  nearest, and checks sight last. It skips a member another healer is already
  casting a heal on, and with the `focus heal targets` strategy (the guild
  command, the training lever) it keeps to that list.
- It holds back below its own mana floor (`SaveManaThreshold` while
  `AutoSaveMana` is on, else `MediumMana`) and while it stands inside a
  Remorseless Winter, leaving or waiting at the edge.
- It casts the fastest single-target heal it knows and can afford (Flash of
  Light, Flash Heal, Riptide, Lesser Healing Wave, Nourish, Regrowth), through
  the same helper the Lich King mechanics use.
- The trigger checks every 500 ms and hands its member to the action, so the
  group is scanned once. The action queue may deliver that pick up to 5 s
  later, so the action checks again (still infested, still in the gap, healer
  still above its mana floor and out of the winter) and otherwise drops it. The action runs at `ACTION_LIGHT_HEAL`, below every
  party heal (the lowest, resto druids' almost-full heals, sit at 10.1-10.3).
  During a winter's cast it is held like every non-heal action.
- It applies only while heroic Infest is on someone, which happens in phases
  one and two and the transitions after them. Normal Infest (70541, 73779)
  clears the same way and is left alone, as ruled.

Supervised check: on a heroic pull, Infest should fall off raiders soon after
each cast instead of ramping, with no drop in tank healing.

## Phase 2: Defile and the Val'kyrs (patch 0086)

His 25-man normal raid wiped in phase 2 every time, to Defile and the Val'kyrs.
With `Playerbots.LichKingMechanics = 1` only this layer handles both, and on
that day it never acted: no `lk_mechanic` line in the log since 12-05. A bot
with the `stay` strategy in either engine or `passive` in combat was left out
without a trace, and mod-leeroy and mod-dungeon-clear set those strategies on
raid bots. Then nobody ran out of Defile or attacked a Val'kyr, while center
stacking held the raid in one place for the puddle.

- **Who answers.** There are two duties. Every bot answers the hazards (real
  players and self-bots are still left out): it drops and dodges Defile and
  dodges Vile Spirits and the heroic bombs. A bot ordered to stay in combat, or
  passive, gives up only the slots: Val'kyr and spirit targets, stuns and
  slows, Terenas. A non-combat stay is an idle hold and changes nothing. This
  rule is the PM's ruling and is one line, `LichKingMechanics::OrderExcludes`:
  `return true;` there restores the old exclusion of all three orders from
  both duties (and nine test expectations flip).
- **The passive hook.** The mechanics action says `AllowedWhilePassive()`, and
  `PassiveMultiplier` lets such an action through. Three multipliers use it:
  the passive strategy's, the move-from-group strategy's
  (`MoveFromGroupStrategy`) and a mage's pull (`MagePullMultiplier` while a pull
  target is set). So, at the Lich King, a bot under any of the three keeps its
  Defile and spirit dodges; before 0086 all three zeroed them. If the rule above
  is vetoed, passive bots no longer answer at all (the mechanics trigger does
  not fire for them), but a move-from-group or mage-pull bot still dodges: the
  hook stays in force for those two.
- **Why a bot is left out.** While the Lich King is in combat and the
  encounter is in progress, `lk_mechanic_inactive instance= bot= reason=
  dodges=` names each raid member the slots leave out, once per reason and
  pull. Reasons, first that applies: `switch_off`, `map` (not on his map),
  `no_ai`, `realplayer`, `selfbot`, `stay_combat`, `stay_noncombat` (only if the
  rule above is reverted), `passive`. `dodges=true` says it still answers the
  hazards. With `Playerbots.LichKingMechanics = 0` there is one line a pull,
  `bot=0 reason=switch_off`, for the whole raid. A member on another map is
  reported as `map` without reading anything else of it (it updates on another
  thread).
- **Val'kyrs.** In 25-man normal three carriers come a second apart, each with
  693k health, flying 4.9 yd/s toward a drop point 64-68 yards out; the floor
  ends about 43-48 yards out, and only a kill over the floor saves the
  passenger. Bots used to split evenly across the carriers and reshuffle as
  each one appeared, which saves nobody at about 90k raid damage. Now all
  rescuers focus one carrier, savable first: a carrier is savable when its time
  to the lost line (43 yards, the platform radius melee may chase to; at its
  speed now, plus any stun left) is at least its kill time (its health over
  the group's own damage estimate, `estimated group dps`, else 90k; at least
  3 s; in heroic only the health above half, where the core drops the
  passenger). Among the savable ones the raid takes the one with the least time to
  spare; with none savable, the one nearest the center. It keeps that focus
  until the carrier stops carrying or passes 43 yards (lost); a new carrier
  never takes it. Every eligible bot stuns or slows any carrier in reach, the
  least time to the line first: the next stun as the last one ends (creatures
  get no stun diminishing returns), and a slow only on a carrier that has none
  (Wings of the Damned keeps it at half speed or more). Stuns: Deep Freeze,
  Hammer of Justice, Kidney Shot, Shadowfury, Concussion Blow, Shockwave, Bash,
  Maim, War Stomp, a ghoul's Gnaw and a hunter's Intimidation (through the
  pet). Slows: Chains of Ice, Frost Shock, Concussive Shot, Slow, Hamstring,
  Piercing Howl, Curse of Exhaustion, Wing Clip. A self-centred area (War
  Stomp, Piercing Howl, Shockwave) is cast only when its radius plus the
  carrier's 8 yd reach covers it. Healers use Hammer of Justice only; the main
  tank keeps the boss.
- **The Defile cast.** It takes 2 s and the puddle lands where its target
  stands as the cast ends. During that window every other bot keeps off a
  14-yard disc around the target, and nobody center-stacks, so the stack opens
  before the puddle lands; the target still runs away from the raid.
- **The dodge.** A forced move still pending (center stacking, a chase) used
  to refuse the dodge until its delay ran out; now it is cleared and the dodge
  sent again (the `CommitMove` helper from patch 0084), unless the pending move
  is that dodge under way or, for a bot that is not the target, another move
  that already leads straight out. The Defile target keeps the run it started
  while that run still leads clear (moving, its end on the floor and outside
  every grown puddle, the line clear), so it runs one line out instead of
  re-planning every tick. With no validated way out, a bot takes the best
  validated partial step outward (`partial_step`) instead of standing in the
  puddle.
- **The second winter.** A phase-2 puddle can still be on the ground when the
  second Remorseless Winter starts: the core does not despawn them at 40%, a
  puddle lasts 53 s and Defile comes every 32.5 s, so one or two are down for
  the walk to the center and the winter's first 20-50 s. The mechanics
  multiplier holds a bot's moves while puddles are down unless the line to the
  move's target is safe, and the winter action's target is the bot itself, so
  it held the winter's escape too. The winter action is now the one exception,
  because its moves keep clear of Defile themselves. Every check it makes
  judges a puddle the same way, by its core reach plus 3 yards (a yard past
  the dodge's own hazard, so a bot the winter action parks is never one the
  dodge moves on): a destination, the direct line, the orbit and arc steps,
  the probes, the small nudge, the last-resort step, the straight move, a melee
  flank slot, and whether a bot must evacuate. A line is checked along its whole length; it may leave a
  margin it starts in, straight away from that puddle, and enters no other.
  With no clear step the bot stays put rather than step into a puddle. Every
  other self-target move, such as a combat-stay bot's return to its stay spot,
  is still held, so it does not walk back into a puddle.
  - **A covered spot.** When a puddle's margin covers a winter spot (a frost
    spot, the ranged spot or the melee midpoint), the bots use the nearest
    clear point between the ring (50 yards out) and the spot's own distance,
    with a yard to spare. Each bot keeps the point it chose while that point
    is still clear, so one or two more stacks do not move it again, nor does
    it go back and forth between two near-equal points. Before, a destination needed 6 yards past the reach while a detour step
    needed 3, so a bot circled a spot it could never step onto: in 25-man a
    puddle 40 yards out on the frost spot's bearing kept the main tank from
    his adds and the ranged bots off sphere duty.
  - **A puddle on the way out.** A bot inside the winter whose way out crosses
    a puddle's margin leaves by the nearest clear exit round the side (48
    points round the ring, or round the floor's edge while the ring is
    missing). The winter action holds the tick only while that move is under
    way; boxed in by puddles, or waiting at the edge for the ring, the bot lets
    the rest of its turn run, heals included. A bot 17 yards out with a puddle
    30 yards out on its way now leaves after 36 yards of walking (31 straight
    out); before, it stood in the winter. A bot on the boss at the very
    center, where every exit is as near, takes the one nearest the raid's
    side. The Defile evacuation outside the winter holds the tick only on a
    move it sends.
  - **A puddle on the ring.** A puddle on the ring between a bot and its spot
    used to send the ring walk round in a loop: the smallest clear turn took a
    step out past it, then the next one took a step back in (and a tank's
    detour went back into the winter, where its way out brought it straight
    back). The bot now walks round the puddle on a circle a yard outside its
    margin, along the tangent first, and keeps going round the same way until
    its line to the spot is clear; a puddle that overlaps it is walked round
    the same way, and a way that runs into the winter or off the floor turns
    the walk round. It keeps that side for 10 s after its last detour step. A
    walk that would turn round a second time (the winter on one side, the
    floor's edge on the other) holds the bot where it stands, outside the
    winter, until it forgets that side or its line clears, instead of pacing
    between the two; if the puddle grows until its margin reaches the held
    bot, the steps after the orbit take it out instead. A tank outside the
    winter never detours back in. With the floor guard below, dropping that
    rule would turn 2 of its 386 tank holds in the reviewer's wide layouts
    into reaches (with 37 and 60 more yards inside the winter) and the other
    384 into loops, besides 192 walks it brings to the spot, and 1,150 of the
    2,197 blocked ring walks would loop.
  - **The floor's edge.** The throne has no navmesh, so a winter move is a
    straight shortcut and the core puts its end on the ground it finds below
    (from 2 yards above the height the move is sent at): the platform, or past
    its edge the map's flat ground at Z 0, so the bot sinks through the
    platform. With `LichKingMechanics` on, nothing lifts it back (the old
    height snap is off) and the encounter kills it below Z 700. Round the
    second winter's rebuilt ring the floor ends 68-74 yards out. From about
    158 to 202 degrees the throne stairs rise from the platform's edge, about
    48.5-49 yards out, too high for that search to find, so the ring there (50
    yards) has no floor; lower stairs and rim ledges lie past the edge on
    either side of them. Every winter step and its whole line, every yard, now
    needs the platform's own floor: ground at most 2 yards below the
    platform, looked for the way the core looks for that move's end, from 2
    yards above the move's own height and never from above the platform's.
    That holds for the direct and final moves, the orbit and arc steps, the
    probes, the nudge, the last-resort step (which now needs sight as well)
    and the exits out of the winter. It refuses the void, the stairs and
    ledges below the platform, and the ground the core finds under the throne
    stairs (its ray hits a surface from either side). Inside the winter a way
    out with no floor under it is treated like one across a puddle: the bot
    leaves by the nearest exit with floor. A ring walk goes the other way
    round when the short way crosses the throne stairs (when both ways cross
    as much of them, the short way), so a tank's worst walk to its frost spot
    grows from about 28 s to 36 s.
- **Between puddles** (most of phase 2), DPS assist, tank assist and raid-target
  attack run again, so a bot whose Val'kyr died picks the boss up; the
  safe-target and safe-move checks still keep them out of the puddles.
- **Finding the puddles.** The old LK actions read the `nearest hostile npcs`
  list, which keeps only units in the bot's line of sight, a test a puddle
  lying on the floor can fail. Every Defile lookup (the winter action's checks,
  evacuation and last-resort step, center stacking, Raging Spirit flanking, the
  adds multiplier, and the switch-off Defile and Vile Spirit handlers) now
  searches the grid by entry within 100 yards on the bot's level, as the
  mechanics action does (`IccDefiles`), and finds every puddle in range. A
  puddle counts only while it carries its damage aura (72743, the same id on
  every difficulty): the aura ends at 45 s, 8 s before the puddle goes.
- **Legacy code.** Center stacking and the second winter's spots use the core's
  Defile reach: 10 yards, plus 0.5 a stack in 25-man and 1 a stack in 10-man
  (the old model was 4 yards short at spawn). A step that finds no way around
  a puddle stays put instead of walking through it, and center stacking then
  leaves the tick to other actions. `SPELL_VALKYR_CARRY`
  (30440) was a marker of the old edge dive, not the carry (74445): renamed.

Acceptance, on his next pull (tg_pull/tg_track and his combat log): at most one
carried death per Val'kyr wave, and no first-tick Defile hit on anyone but the
target. Watch `lk_mechanic` codes `valkyr_stun`, `valkyr_slow`,
`valkyr_rescue`, `defile_drop`, `platform_dodge`, `partial_step` and
`no_safe_path`, and any `lk_mechanic_inactive` line. On the second winter, no
bot should circle its spot or walk back and forth beside a puddle, or stand
in the winter beside one, none should drop through the platform (far
below Z 840) or step down the stairs past its edge, and none should stop or
pace by the throne stairs. The rules are in `LichKingMechanicsPolicy.h` and run
in `tests/lich_king_mechanics_test.cpp`, including the winter moves round
leftover puddles (in 900 random layouts round the frost spots, about 1,100
with the puddles on the ring between a bot and its spot, and all 2,197 of
the reviewer's blocked ring walks for a tank and a non-tank, every walk on a
floor without an edge reaches its spot or the point standing in for it, and
none enters a puddle) and on a model of the rebuilt platform's floor (from
the reviewer's collision model, as the core finds a move's ground: on it
7,049 of those 8,788 ring walks reach and the rest hold outside the winter,
and of the reviewer's wide layouts, 6,000 per role, 5,637, 5,635 and 5,647
reach and the rest hold outside the winter, while all 3,000 of the
realistic ones reach for every role, with no loop, no step off the floor,
no puddle entered and nobody held within 45 yards),
a simulated 20-member stack (with the disc nobody is within 10 yards
as the puddle lands; without it, 2 are) and modelled 25-man waves with
scattered grabs (693k health, 90k raid damage, slows, no stuns, lost past
43 yards). Over all 1,458 layouts of grabs 0-40 yards in 5-yard steps (at once
or a second apart), savable-first loses fewer carriers in total than the old
edge-first focus (2,854 against 3,205; an even split loses 3,530), though 25
layouts lose more (for example grabs at 0/20/20 at once: 2 against 1). With
grabs at 40/30/20 yards at once it loses 2 of 3 where edge-first loses all 3
(it chases 40, then 30, then 20, which is by then too far out). In heroic a
carrier drops its passenger once a hit takes it below half health, so only
the health above half counts toward its kill time.
