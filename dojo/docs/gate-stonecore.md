# The gate of the Stonecore

What a build has to show before the bots' Stonecore (map 725) may go live. The sets run as
[gates.md](gates.md#the-stonecores-sets) says, which also holds the rules for every dungeon's judge (D, E and H); the
stimuli's common rules are in [stimuli.md](stimuli.md).

| `realm --layout <layout> ...` | What it plays | What its result says |
|---|---|---|
| `sc-stim` | [the stimuli](#the-stimuli) S1-S4 and S6-S9 | G8, G9, G11, C2b, C5b, C7 and C9's two, C9-S9 and C9-S8 |
| `sets --dungeon sc` | sets A, B and S5 | every bar below |

## The judge

`realm/stonecore.py` judges from pre-registered bars. Its docstring has every line and every rule for an unread run; the
numbers live in its code, and this table says them in words.

| Bar | What it wants |
|---|---|
| G1 | no error or warning line of a boot names an id of the dungeon's installed rows |
| G2, G3 | 9 of 10 runs at level 84 clear within 3000 s; 3 of 5 at level 82 |
| G4 | each boss's median kill inside its window: Corborus 90-220 s, Slabhide 120-300 s, Ozruk 120-280 s, Azil 95-250 s; no kill under 30 s |
| G5 | the median of the deaths a clear at most 2, of each boss's deaths in the kill pull at most 1, and each boss wiping the party in at most 2 of the ten runs |
| G6 | the tank losing at least 2% of its health a second on two of the four bosses |
| G7 | Corborus: a submerge in every kill, and nobody hit by Thrashing Charge in 8 runs. Slabhide: an air phase in every kill, and in 8 runs nobody hit by Lava Fissure and nobody but the tank by Sand Blast. Ozruk: in 8 runs nobody hit by Shatter and nobody but the tank by Ground Slam. Azil: in 8 runs Force Grip interrupted, nobody hit by a Seismic Shard and nobody in a Gravity Well 3 s in a row |
| G8 | S1 (Corborus) and S2 (Slabhide): after a wipe the boss is back within 40 s and within 5 yd of the spot and is killed, with never two copies alive; Slabhide's two walls are closed at the wipe and open within 2 s |
| G9 | S3: each boss killed within 5 s of the pull, and a second later no aura of that boss's own left and none that a creature of the Stonecore cast; a slower kill reads nothing |
| G10 | 30-36% of a level from S5's clear at level 83 |
| G11 | S4: after each of the two restarts the boss stands within 5 yd of the spot and can be attacked; after the first, rock door 207343 is open |
| C1 | in every run Corborus's intro moves, Millhouse and formations 5403002 and 5403075 are gone within 10 s, and the party kills nobody of the last group |
| C2 | Corborus's intro before Slabhide's in every run |
| C2b | S7: no intro of Slabhide's first and the event's index below 2, then a clear in order; read only with the fixture in 6070's box |
| C3 | both walls (204381) closed within 6 s of the engage and open within 2 s of the end, in every Slabhide kill |
| C4 | the follower pack's pull: the median of the deaths in it at most 1, and no wipe in it in 9 runs |
| C5 | none of Corborus's, Slabhide's or Azil's summons alive 5 s after the end, in every kill |
| C5b | S8: after a wipe 20 s or more into her phase 2 Azil's followers are gone within 10 s, and she is back within 40 s and within 5 yd of her spot, can be attacked and is killed |
| C6 | Gravity Well's hits by distance: reported, not judged |
| C7 | S6: all four members in Slabhide's room within 30 s |
| C8 | every kill of sets A and B drops one item, Azil's two, from that boss's own list, all of them installed; none of the dropped ids ever; each elite's gold 1673-11712 copper |
| C9 | no evade of Azil's in a run that killed her or saw one, and [S9's and S8's verdicts](#c9s-two-verdicts) |
| C10 | a melee hit on Azil after her landing in every kill |
| W | the watch lines: reported, not judged |

- The bars over every kill (in G7, C3, C5 and C10), C8 and C9 need the kill in nine of set A's ten (rule E). C2 leaves
  out at most one run that ended before Slabhide's intro.
- A row of G7 "in 8 runs" counts a run only if it has the kill and meets every clause. A run without the kill misses it,
  and a clean one in which a spell was never cast has no reading.
- C4 has no data while a run never engaged a follower, and C5 none for a kill pull that saw none of the boss's summons.
- **Rule H.** The counts that have to be above 0 once in the build: `corb_charge_hits`, `slab_fissure_hits`,
  `slab_sandblast_nontank_hits`, `ozr_shatter_hits`, `ozr_slam_nontank_hits`, `azil_shard_hits` and
  `azil_well_streak_s_max` (G7), `fol_deaths` (C4) and `azil_evades` (C9).

## The stimuli

`sc-stim` runs by [the common rules](stimuli.md), with the human fixture, its GM mode off (the wipe check counts every
player but game masters), and three playerbots for S6 only. Each boot reads the live realm twice, 5 min apart, before it
starts. Three boots:

- `first/`: `quickkill` for each boss (S3), `wipe` for `corborus` and `slabhide` (S1, S2), `azil-wipe` (S8),
  `softlock` (S7), `azil-evade` (S9), then `restart-prep corborus`, which leaves the fixture saved in 6076's box after
  Corborus's intro;
- `corborus-restart/`: `restart <instance>` into that instance (S4), then `restart-prep slabhide`;
- `slabhide-restart/`: `restart <instance>`, then `teleport` (S6).

Each goes through the native `dojo sc start <stimulus> <token> [boss | point | instance]` and `dojo sc status` (one
`dojo-sc {json}` line). The way in is the portal room's own area trigger 6196. A stimulus has 480 s, `azil-wipe` 600 s
and `softlock`, a whole clear, 720 s. Each walks its plan (`DojoStonecoreStim.h`'s `PlanOf`): the intros by their
triggers (6076, 6070) replayed as a client sends them, each boss reached by a near teleport with its answer kept and
pulled only once 2 s and 3 world ticks have passed (its first Update after its load or return runs its Reset). Every
step writes a `dojo_sc_step` line, `timeout` when it gave up, and every give-up waits on time and ticks both.
`forced=1` on it says a pull of that step was not answered by proximity and was forced: the gate's detail names it, and
no verdict moves on it (G11 names `restart-prep`'s too).

- S1 and S2: the fixture dies to the boss 5 s into the pull (S2 once both her walls read shut, at most 6 s after her
  engage, C3's bar: still open then is G8's FAIL). For 60 s the stimulus reads the boss's return against its respawn
  spot, the copies alive at each of its summons (an add-to-world hook, R10) and at each 1 s sample, and S2's
  two walls; then it kills the boss. A boss that never came back writes its line with the whole watch. One that
  came back but can't be pulled or killed (S8's Azil too) writes it as well, with `killed=0`; both after their step's
  `timeout` line.
- S3: 2 s into the pull, the boss's player auras go on the fixture, then the blow; the auras he holds 1 s later.
- S4: the restart reads the boss's distance from its respawn spot, whether it is attackable, rock door 207343 and, at
  the Corborus point, M5's path to Corborus and whether it passes within 20 yd of Millhouse (`na` with no path). A boss
  still not there 20 s later is what S4 looks for, so it writes its line too (`boss_dist=9999.00 attackable=0`, note
  `boss_not_back`) and G11 fails.
- S7: into 6070's box before Corborus's intro, a 10 s hold, then the clear in order. An intro or a landing that gives
  up after the hold writes the line with `cleared=0`.
- S8: Azil is held from her engage on; 20 s into her phase 2 (Earth Fury's shield) the fixture dies, and the stimulus
  reads her followers' going and her return before her kill. The stimulus refills the fixture every tick, so the line
  says what a tick took from him: `fixture_max_hp` at the start, `fixture_min_hp`, his lowest before the wipe, and
  `fixture_died=1` if he died before it. That is the stimulus's own fault: the line reads nothing, C5b is no data, and
  the stimulus fails as `fixture_died`. `evades` is the observer's count of her evades (C9's `azil_evades`) at the end
  of the watch after the wipe, before her second pull: 0 is expected, since a full party death is no evade.
- S9: shows that C9's count can rise. 5 s into Azil's pull the fixture goes to the entrance by a near teleport, which
  keeps his combat. He stands there half a second, and she must be in her fight all that time: if she isn't, the
  stimulus fails by name and writes no line, so the move is never what resets her. Then his combat ends, and at her next
  update she evades for want of anybody to fight. The line has `evades` (1 expected, `na` when the observer has no open
  run), then her return within 60 s: `back_ms` since he left, `back_dist` from her spot, `attackable` and `back_full`
  (full health). She is not killed. `fixture_alive=0` means he died on the way: nothing else on the line is read, and
  the stimulus fails as `fixture_died`.
- S6: the fixture gets a socketed login's PlayerbotMgr, the three are grouped under him, and they stand 30 yd of
  navmesh path from him toward Millhouse's first spot (the way in; a real path only, never a straight-line fallback),
  outside 30002's box, facing him (no such spot: `party_behind_unreachable`). He takes teleporter 30002 as a client does
  and they must come along. The line records their start's `path_yd` and `straight_yd`. Each member counts once seen
  within 30 yd of its arrival. A fixture in the trigger's box that is
  not moved within 5 s is the teleporter's fault, `teleport_not_taken` (its line, C7's FAIL); one that never reached
  the box is `fixture_not_at_trigger` (no data). S6 refuses a `SelfBotLevel` above 2 or `BotAutologin`.

### C9's two verdicts

`stonecore.stimulus_gates` judges the lines. Two of its verdicts are C9's, which takes both in as clauses:

- `C9-S9` passes with at least one evade in every S9 line whose fixture lived (`fixture_alive=1`), and so shows that
  C9's count can rise (rule H). Anything else is `no data`, never a fail, since S9 says nothing of Azil: no line, no
  evade, `na`, a dead fixture, a step that timed out (she never came back). C9 has no data then, also when a set's run
  counted an evade.
- `C9-S8` fails on an evade at S8's wipe. `evades=0` passes only in the registered wipe, 20 s or more into her phase 2
  with the fixture alive until then; `na` or no `evades` is `no data`. C5b reads a line without `evades` as before, but
  one that has it twice can't be read by either.

`sc-stim` still prints S9's line and S8's `evades` after the gates, as they were written, each beside what it should
say: no gate reads the rest of S9's line, her return. Reports go under `<data>/runs/*-sc-stim-*/`.

### Azil's summons

The mech line's `azil_followers_max` and `azil_wells_max` show that C5's count of Azil's summons can rise: the most of
her summoned followers (42428) and Gravity Wells (42499) alive at one sample of her kill pull, from the list C5 reads
5 s after her kill; `na` without that kill, or when it came before any sample of the pull.
No gate reads them yet. The observer samples every 200 ms on average, each
on a whole world pass, so a stalled world leaves a longer gap. What comes and goes between two samples is not counted:
both numbers are lower bounds. A well stands for 20 s, or until the followers it kills have shrunk it away and 1 s more,
so while Azil lives a sample misses one only when the world stalls for a second or longer.
