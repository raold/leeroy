# The gate of Blackrock Caverns

What a build has to show before the bots' Blackrock Caverns (map 645) may go live, and the runs that say why one doesn't
show it. The sets are run as [gates.md](gates.md) says, which also holds the rules for every dungeon's judge (D, E and
H); the stimuli's common rules are in [stimuli.md](stimuli.md).

| `realm --layout <layout> ...` | What it plays | What its result says |
|---|---|---|
| `brc-stim` | [the stimuli](#the-stimuli) S1-S4 | G8, G9 and C8 |
| `sets --dungeon brc` | sets A, B and S5 ([gates.md](gates.md#the-dungeon-gates-sets)) | every bar below |
| `brc-rounds --plan <plan>` | [the registered rounds](#the-rounds) on a new build | whether its sets may start |
| `brc-live <reading>` | [the readings after the sets](#the-readings-after-the-sets) | how the bots do beside a person and under live's own settings; never a gate's answer |
| `diag` | [a few tries at each boss](#the-diagnosis) | what happened; never a verdict |
| `brc-control` | [runs in which a counter has to rise](#the-control-runs) | that a 0 behind a bar says something |

All of them start the dojo's world; the [README](../README.md) says when that is allowed. `--judge` and `--report` only
read.

## The judge

`realm/brc.py` judges from pre-registered bars. `judge(set_82, set_80, stimuli, boot, ids)` takes each run's
`dc_testruns.jsonl` record and the Server.log lines it wrote: mod-leeroy's `brc_encounter` and the training observer's
`dojo_brc_*` lines, whose fields and types the module's docstring fixes. The numbers live in its code; this table says
them in words.

| Bar | What it wants |
|---|---|
| G1 | no error or warning line from the world's start to the first run names a Blackrock Caverns id |
| G2 | 9 of 10 dungeon-clear test runs at level 82 clear within 45 minutes, with no crash and no hand on the wheel |
| G3 | 3 of 5 at level 80 |
| G4 | each boss's median kill inside its window, 45-120 s for Karsh and 40-100 s for the others, and no kill under 30 s |
| G5 | the median of the deaths a clear at most 2, of each boss's deaths in his kill pull at most 1, and each boss wiping the party in at most 2 of the ten runs |
| G6 | the tank losing at least 2% of its health a second on three bosses |
| G7 | Rom'ogg: chains killed first in every kill with a chain up, and the Skullcracker cast with nobody hit in 8 runs. Corla: no zealot evolved in 8, nobody mind-controlled in 9, Dark Command interrupted in 8. Karsh's armour broken in every kill. Both of Obsidius' transformations in every kill |
| G8 | Obsidius attackable and engaged after a wipe and after a restart |
| G9 | no aura of a boss left on a player after his quick kill |
| G10 | 30-36% of a level from a clear at 81 |
| C1 | Raz in area 2 before Obsidius, and dungeon-clear never stalled beside him |
| C2 | 5 stacks of 75846 on Karsh in 8 runs; how often a tank was released for want of a free spot is reported |
| C3 | seven wardens dead before Obsidius is engaged |
| C4 | a member who left a beam at 70 stacks from a post is back in one within 20 s, and a zealot is unbeamed over 15 s in at most 2 runs |
| C5 | a bot's beam or Karsh plan changes between Go and Stuck at most 3 times in 10 s |
| C6 | the flat amounts seen, reported and not judged |
| C7 | each of the 18 pools spawns its limit |
| C8 | Beauty stays out while one of her puppies is pulled twice |
| C9 | the beam on a player in every kill of Corla |

`pass` and `fail` say what they say; `no data` is neither, and releases nothing. It fails closed: a set of the wrong
size, a run missing or duplicating a line it must carry, a malformed field (a fraction where a count belongs, `nan`, a
key twice on a line) or a bar over an empty population reads `no data`, never a pass.

- Ratio bars count over the registered ten runs, so a run that never reached the boss counts against them, and every
  stimulus line is judged and must name its own stimulus (the xp stimulus runs at level 81).
- A known reporting asymmetry (PM ruling 2026-12-23, no change): C2 ("5 stacks of 75846" in >= 8/10) counts a run that
  never reached Karsh as a failure, the stricter reading of a ratio bar, while C1 reads only the runs with five kills
  and C3 only those that engaged Obsidius, each at least nine of them (rule E); a run whose lines are lost leaves C2 `no
  data` only if it could decide the bar. C2 has to pass anyway.
- G1 reads the boot log, which must reach `WORLD: World Initialized`, and its error and warning lines. A crashed run
  without a record counts as a failed run. Verdicts carry ids and counts only, never a log line's text or a raw value.
- C3 reads the runs that engaged Obsidius under rule E and names those that didn't, as G7's bars over every kill, C1
  and C9 read theirs. C1 reads each run with five kills in its record and in its lines, one over the time limit too;
  with five in only one of them, or an encounter line that can't be read, C1 is `no data`. Only a clear in time counts
  toward its nine (PM, 2026-12-31). C5 is `no data` unless 9 of set A's 10 fought
  both Corla and Karsh with plans heard from both (`beam_plans`, `karsh_plans`); its bar still reads every run.
- C4 needs a member who held a post to have left a beam at 70 stacks in nine of set A's ten runs, and only such members
  are on the 20 s clock (`beam_left`, `beam_return_s_max`); the others are printed beside them (`beam_left_other`,
  `beam_return_other_s_max`), never judged. A run without a post turn may be one of the two that leave a zealot
  unbeamed over 15 s. It also prints each run's post turns (`post_turns`: a member's turn at a beam post that reached
  50 Evolution stacks and that it left alive, Corla still fighting), never judged.
- The count behind a bar that wants a 0 must be shown to count (rule H, registered 2026-12-24), or its pass is `no
  data`; a fail stays one. `skull_hits`, `zealots_evolved` and `mind_controlled` (G7; the last since 2026-12-31),
  `zealot_unbeamed_s_max` (G7's zealots and C4's 15 s) and `stall_samples` (C1) have to be above 0 once in the build: in
  a line of either set, in a mech line of a stimulus's instance
  ([shows](stimuli.md#what-the-runner-reads-of-a-stimulus)), or in one of a run that `--shown-by` names ([the control
  runs](#the-control-runs)). A run with five kills needs three seconds of `raz_near_samples` (C1) or it is unread there.
  So is a leave at 70 stacks with a return of 0 s, which rounds up (C4), and `skull_hits=0` beside any line that tells
  of a hit by the Skullcracker's blow (G7). Where dungeon-clear's own record says that a run ended in a stall
  (`stallAtEnd`), `stall_samples` has to have one too, or C1 has no data, as it has none beside a record without that
  field.
- `flicker_max_10s` (C5) is the one named exception to that rule (PM, 2026-12-31): no setting is known that makes a beam
  or a Karsh plan change between Go and Stuck. In its place C5 wants `beam_plans` and `karsh_plans` heard in nine runs,
  as before, and one whole `dojo_brc_romogg` line of the build with `run_bots` and `stuck_bots` above 0, from the same
  places as above. Those take the same way in, so that line shows Go and Stuck told apart on it; without one C5 has no
  data. The count over ten seconds is shown by the native unit tests alone (`BrcFlicker...`), and C5's line says so
  until the counter has been above 0 once in the build. Where C5 passes, that line also says "accepted as an exception
  (PM, 2026-12-31)".
- G5 passes only if each run's lines agree (`gates.ends`): the script's wipe lines with the observer's fight lines per
  boss, the engages with the ends, the members missing at a kill with its deaths, and a pull in which the whole group
  died (`dojo_brc_death`'s `alive=0`) with a fight line of that pull.
- C7 needs exactly the installed rows' 18 pools in every run.
- The plan counters (`flicker_max_10s`, `tank_released`, `beam_plans`, `karsh_plans`) read `na` once a second instance
  was open beside the run: playerbots' plan hook names no instance. `na` is `no data`, never 0, and a run with it is
  never left out as one that didn't get to a fight: it is unread there.
- G8 prints how many of a stimulus's pulls were forced (`forced`), G9 that Karsh has no listed aura to check, and G10
  how many kills that paid XP gave each member nothing (`dead_kills`).
- G10 judges a member's share as if all five were alive (`gained5`, inside 30-36%), and only of members there and alive
  at every kill that paid XP (rule D). The core pays the living more while a member is dead, so the paid share is
  printed and never judged. With no such member, or a line whose `gained5` is missing or damaged, G10 is `no data`
  unless another member fails it.
- S5's xp lines have to name five different members (`member`, 1-5): a missing line, or one that names none, is `no
  data`, never a pass, unless another member fails G10. A line that can't be read at all, or stands at another level,
  counts as missing: it never hides another member's fail.

Each line has one formatter in mod-dojo's `src/Lib/DojoBrc.{h,cpp}`. The shared fixture
`modules/mod-dojo/tests/fixtures/brc_lines.jsonl` holds one case per line kind and stimulus: the native tests format
each case byte for byte, and `dojo/tests/test_brc_lines_golden.py` reads each back through the judge's own parsers. The
lines that no gate reads have their own fixture beside it, `brc_diag_lines.jsonl`. A rate below zero, not finite or too
large is written `invalid`, so the judge reads no data.

## The observer

`src/Runtime/DojoBrcObserver.cpp` writes the `dojo_brc_*` lines to `Server.log` under `module.dojo`, in training builds
with offline acceptance only. What each field means stands beside it in `src/Lib/DojoBrc.h`; below is what a line is for
and what it can't tell. Its ids are copies of mod-leeroy's, and `dojo/tests/test_brc_ids.py` checks them.

### A run and its pulls

- It keeps one run for each instance of map 645, from its first player entering (the pool lines) to its last one leaving
  (the mech line). A party back in a closed instance opens a second span for the same instance, which the runner calls
  no data rather than merging. A run still open when its map unloads is closed then, with a plain `module.dojo` warning,
  since that means its leave was missed.
- The bosses' states are read once a second. The watch starts from their states as the first player enters, so a pull
  begun before the first tick and still going on at it counts, from that tick on; a boss already in his fight as that
  player enters does not, until that fight ends. A pull's engage is still read at a tick, so it comes up to a second
  late and its `ms` up to a second short; hits and casts before that tick are not counted in it, and a pull that begins
  and ends between two ticks is never seen.
- A tank's loss counts each hit only up to the health it had, so a killing blow's overkill is no loss.

### The counters of `dojo_brc_mech`

- The counters whose bars read "in every X kill" (or "in X kills") come from that boss's kill pull: each starts afresh
  at the boss's engage and is kept at its kill, so a wiped pull, or one the party leaves, adds nothing. They are
  `chain_up`, `chain_first`, `karsh_armour`, `karsh_stacks_max`, `obsidius_69`, `obsidius_34`, `dark_command_interrupts`
  and `beam_on_player`. Every other counter covers the whole run.
- **`chain_up`, `chain_first`**: a chain (40447) seen alive or dying in the pull, sampled each second while he fights
  and once more as he dies, and every such chain dead before him. **`skull_hits`**: the hits on players with damage by
  Skullcracker or the spell it triggers.
- **`zealots_evolved`** counts each zealot of Corla's own whose Evolution reaches the spell's stack cap, with a scan for
  39987 near her each second as a backstop. Map 645 keeps evolved zealots on patrol of its own, which the scan used to
  count, so every `zealots_evolved` reading before 2026-12-23 is invalid (PM ruling). Its bar reads "no zealot evolved
  in >= 8/10", not per kill, so it covers the whole run and a wiped pull's evolution counts against the run.
- **`mind_controlled`** counts each Twilight Evolution on a player (a refresh is the same control).
  **`beam_on_player`**: Evolution stacks landing on players.
- **`dark_command_interrupts`** counts Dark Command cancelled while Corla's shadow school is locked out, so only a kick
  counts, never an evade or her death. **`dark_command_casts`**: how many she began in her kill pull, kicked or not.
  `na` means that she wasn't killed, never that she cast none. No bar reads it, but any value of it except `na` tells
  the judge that the run got to her.
- **`wardens_dead_at_engage`** (distinct wardens, so a respawned warden dying again counts once) and **`raz_area2`** are
  read at Obsidius' first engage. **`raz_stall_near`**: the seconds dungeon-clear's leader was stalled with Raz within
  15 yd. Two more say what a 0 there rests on (C1): **`raz_near_samples`**, the seconds it stood there and its stall
  reason was read, and **`stall_samples`**, the seconds of the whole run in which that reading found a stall anywhere.
- **`beam_left`** counts the Evolution of a member who held a post running out at 70 stacks or more (taken at death or
  at 100 is not leaving). A member holds a post when its last stack came within 3 yd of the spot 3 yd before a zealot on
  its beam's line, and it isn't the tank. Its clock stops at the player's next stack, Corla's end or the party leaving,
  never at a death (dying is not back), and `beam_return_s_max` is the longest.
- **`zealot_unbeamed_s_max`**: a zealot's own stacks come every 0.4 s while nobody stands in its beam; a gap of 1 s or
  more ends a stretch. Both are whole seconds rounded up, so a bar on them never passes a time over it.
- **What these can't tell.** `tank_released` counts every turn of a Karsh tank plan into Stuck, so one release with
  flicker counts more than once (report-only). `beam_left` runs its clock to Corla's end for a holder who never returns.
  A server hitch over 1 s between a zealot's own stacks ends its stretch early, which can only make C4 more lenient. The
  plan counters are credited to the one open run; with none or two open, a plan is nobody's.
- **`dojo_brc_flat`** is written once a run for each amount a flat spell's first stack on a player shows (C6).

### S5's xp line

When a run closes: one `dojo_brc_stim name=xp` for each player who entered the instance at level 81 below the cap, with
`needed` that level's XP and `gained` the kill XP the core then gave that player (the rested bonus is added later and
not counted). `paying_kills` is the run's count of the kills that paid the party, and `dead_kills` how many of them gave
that player nothing: it was dead, or not in the instance, which counts the kills before it first came in too. `gained5`
is the share of each kill as if five were alive, `na` once a kill came without its rate. At a cap of 81 or less no line
is written, and `brc.xp_lines(runs, cap)`, which takes the xp lines from a set's runs for the judge's `stimuli["xp"]`,
refuses below cap 82 with the reason, so G10 reads no data, never a fail.

### The lines that no gate reads

They say how each pull went, for choosing a repair. They change nothing the bots do, and the judge takes them only as a
trace of how far a run got and, for a hit, as rule H asks.

| Line | When | What it is for |
|---|---|---|
| `dojo_brc_romogg` | at each of Rom'ogg's pull ends, before the mech line | chains, Skullcrackers, Call for Help, what the bots planned |
| `dojo_brc_chain` | one per chain at his pull end, before his `dojo_brc_romogg` line | who was on the chain, when, and how its channel ended |
| `dojo_brc_spill` | one per chain, after his `dojo_brc_romogg` line | the damage that went into him while the chain was up |
| `dojo_brc_window` | every 500 ms while a chain is up or The Skullcracker is being cast | where each member stands, what it casts and at what |
| `dojo_brc_skull`, `_skull_hit`, `_skull_landed` | a cast begun; each player hit; the blow done | who was in reach, rooted, and died |
| `dojo_brc_beam`, `dojo_brc_unbeamed` | a leave of a beam in Corla's fight; a stretch over 15 s with nobody in one | the hand-offs |
| `dojo_brc_karsh`, `_beauty`, `_obsidius` | at the end of that boss's pull | his own mechanics' counts |
| `dojo_brc_roar` | at each Terrifying Roar of Beauty's | whether her tank and healer were feared |
| `dojo_brc_state` | at the engage, every 5 s, each second of a Skullcracker, as it lands, at the end | everybody's health, mana, place and target |
| `dojo_brc_trash` | a trash mob joins the pull or dies in it | which, and why |
| `dojo_brc_death` | each member's death, any boss or none | what killed it |
| `dojo_brc_end` | a pull's last line | `kill`, `wipe`, `reset` (the boss left the fight with members alive), `lost` (the party left), `unknown` |
| `dojo_brc_stage` | once, when the first member arrives at one of dungeon-clear's later starts | the run began there |
| `dojo_brc_follow` | each second of the console's `dojo brcfollow start <x> <y> <z> <past x>` | the follower check at Karsh's landing |

Every time is from the boss's engage. Rom'ogg's clock starts at his Call for Help (`clock=cfh`), else at the tick that
saw the engage (`clock=tick`, up to a second late).

**Before you compare or count by these lines:**

- **The danger zone.** The bots' danger zone is playerbots' `SKULLCRACKER_SAFE`, 13 yd 2D (`Dojo::Brc::BotDangerYards`;
  the blow itself reaches 12 yd, 3D, centre to centre), so `run_bots` and `stuck_bots` compare with `in_danger`, not
  with `in_reach`. The zone has moved twice, so the counts of two runs compare only at the same one: the
  `dojo_brc_skull` and `dojo_brc_romogg` lines carry it as `danger_yd=13`; without that field they counted to 17 yd
  (round 2 on, PM ruling 2026-12-23) or to 16 (rounds 0 and 1).
- **A bot's Skullcracker plan** (`plan`): `go`, `stuck` (in reach and rooted), `no_path` (free to run, but its search
  found no checked way out), `unsearched` (never searched in that cast), `stay` (its trigger did not run during that
  cast) or `none` (none was ever heard). Go-hits are hits with `plan` `go`, `no_path` or `unsearched`, every free bot
  that ran; `no_path` and `unsearched` are reported on their own as well (registered reading, dated 2026-12-23, before
  its runs).
- **`cut_by`** is `stun:<spell>`, `lockout` or `none`, which means that the channel ran out or that no hook could tell.
  It never proves that a channel ran its full time.
- **`helpers_fighting`** is a snapshot as the cast begins: an ally the core's own assistance pulls in during the 1.5 s
  cast counts as a Call for Help join. If he evades and engages again before the tick sees the wipe, the second call
  lands in the old pull's line.
- **Two instances open**: `heal_breaks`, `chain_bots`, `run_bots` and `stuck_bots` read `na`.
- **`dojo_brc_spill`**: what went in while two chains were up is in both their lines, so they must not be added up.
- **`dojo_brc_beam`**: `feared=0` doesn't mean that fear had nothing to do with the leave. Dark Command lasts 3 s and
  Evolution runs out 15 s after its last stack, so a holder feared off its post is free again about 12 s before the way
  back starts to count.
- **`dojo_brc_unbeamed`**: that the line is there means over 15 s. Don't filter on `to_ms - from_ms`, since `from_ms`
  counts from the reading that saw her engage, up to a second late. A beam taken in the last two seconds reads `over`,
  and a hitch of the server of a second or more reads `taken`, with nobody in the beam.
- **`dojo_brc_beauty`**: `pups_at_engage` counts Lucky, Spot and Buster alive as she is engaged. `pups_at_engage=0
  pups_joined=0` says that they died before her, not that they came one at a time, and a party that dies to the puppies
  alone has no line of hers at all: for that also read dungeon-clear's `first contact:` and `late joiner:` lines.
- **`dojo_brc_obsidius`**: `twitchy_*` counts hits worked out on a shadow before its absorb and, for melee, before the
  roll. It bounds the procs that can turn a shadow, but several hits by one attacker on one shadow in one tick count
  once.
- **`dojo_brc_state`**: a dead member shows 0 health; `na` stands for no mana, or for a boss that is gone. Yards read
  `invalid` on most wipes' `at=end` line, since all five bosses despawn when they evade.
- **`dojo_brc_death`** replaces the run record's `deaths[].opponent` for attribution: that is dungeon-clear's engagement
  latch, not the killer. `blow` is the last hit that landed, and `none` when no hook named it; a hit fully absorbed or
  missed is never it.
- **`dojo_brc_stage`**: the observer then marks the bosses before that start as done. They give no fight line and no
  kill here; mod-leeroy still logs a `brc_encounter ... event=done` for each, which is no kill either.
- A run recorded before these lines and fields existed judges differently today, never better: a bar may read `no data`
  for want of a field that run never wrote.

**The bots' escape searches** have a line of their own, `brc_escape_search`, playerbots' and in each session's retained
`Playerbots.log`: what was tried, why the rest was refused, the spot chosen and the way there. Its `ms=` is read before
any live release: from round 2's lines, the 99th percentile per search must be 10 ms or less and each cast's total (the
lines sharing an `instance` and a `cast`) 30 ms or less. Past either, a cap on path calls per cast goes in first (a
release check, not a gate bar).

## The stimuli

`realm --layout <layout> brc-stim` runs the gate's in-world stimuli S1-S4 (G8, G9 and C8) on the OfflineAcceptance build
with mod-leeroy off: its Blackrock Caverns scripts are registered whatever `Leeroy.Enable` says, and the human fixture,
Dojomaster at level 80, goes in alone. How a run of them goes, what refuses one, and when a stimulus may run again is
the same for every dungeon: [stimuli.md](stimuli.md). Here they are `wipe`, `quickkill` for each of `romogg`, `corla`,
`karsh`, `beauty` and `obsidius`, `puppy`, then `restart-prep`; the world restarts, and `restart <instance>` goes on in
the instance that `restart-prep` reported. `brc.stimulus_gates` judges the lines exactly as `judge()` does; the run
passes only if G8, G9 and C8 pass, every stimulus ended clean with no failure (notes do not fail it) and the world
stopped. G10 is S5's clear in the sets.

A setup that could not measure its bar ends in a failure and no line, so the judge reads no data, never a fail or a pass
(`DojoBrcStim` makes those calls). Since 2026-12-24 the thing under test going wrong is no such setup: it writes its
failing line beside the failure, so the gate fails instead of reading no data. That is Obsidius missing or not back
after S1's wipe, missing after S2's restart, and, after S4's first wipe, Lucky missing, not home, or not answering the
second pull.

- **Wardens.** Obsidius stays immune until his seven wardens are dead and his 60 yd scan finds none alive. The stimulus
  kills each; the facts tell a death row that never landed (`wardens_alive_after=0`, `obsidius_free_after_unlock=0`)
  from a silent G8 fail.
- **S1, wipe, and S2, restart.** The fixture walks up to Obsidius from 35-40 yd. If he hasn't engaged after 1.5 s it
  steps nearer, after 3 s it swings; the pull waits up to 10 s. `first_pull_forced` is written only when it took that
  swing, and no gate reads `first_pull_answer`. S1 then lets him kill the fixture, waits for him to go and come back,
  and pulls again: that second pull is the reading. S2 pulls once after the world's restart.
  - A first pull that never engaged ends `first_pull_failed`, and there is no reading. A reset that did not complete in
    45 s ends `obsidius_not_back` with a failing line.
  - A fixture found dead before its pull was read ends `fixture_died` with no line, unless the killer says more:
    Obsidius himself reads as his fight begun, and one of his wardens (40017), after the wipe or the restart and with
    him not attackable, as him locked again. A shadow's kill (40817) says nothing.
  - Once he was read with `attackable` false after the wipe or the restart, G8 has failed, and every later ending writes
    the failing line (both 0) beside its failure, a timeout, an abort and a stranger's kill too. `no_stage_spot` after
    the restart writes it too if a warden lives or he is dead.
- **S3, quick kill.** The fixture kills the boss 2 s into the pull (refused past 5 s, `quick_kill_late`), with each of
  the boss's `PlayerAuras` (mod-leeroy's list) put on it in that tick. It then leaves every pool on the ground, since a
  pool puts its aura back on whoever stands in it, and 1 s after the kill the line counts the auras left. A boss out of
  its fight before the kill (`boss_left_before_kill`), an aura not on the fixture (`aura_not_landed`) and no way out of
  a pool (`no_pool_exit`) end with no line.
- **S4, puppy.** Lucky is pulled to a spot 20-40 yd away that no hostile would see, twice, with a wipe between. Beauty
  must not join at any time across both pulls and the 10 s after; the line counts the pulls Lucky answered.
  - With no line: `lucky_missing` (no living Lucky within 40 yd of her after 10 s), `pull_spot_not_quiet` (already in
    combat there; `engaged` lists with whom) and `puppy_pull1_unanswered`. With the failing line:
    `puppy_pull2_unanswered`, and `lucky_not_home` (not home within 20 s of the wipe).
  - Once Beauty was seen in, from the first pull on, or killed the fixture herself, every ending writes the failing line
    (`beauty_out=0`) beside its failure, a timeout, an abort and a death by anybody too, so that C8's fail never reads
    as no data.

## The diagnosis

`realm --layout <layout> diag` plays a few tries at each Blackrock Caverns boss and writes down what happened. It is a
diagnosis and never a gate: both reports say so on their first line, and no judge reads its folder. It runs on a stopped
realm behind the sets' own checks, every party at level 82, ilvl 245, epic, one at a time. `--at-once` takes only 1: the
bots' plan reports name no instance, so with two parties nobody could tell whose they are. Code: `realm/brc_diag.py`.

In order, and by the names `--only` takes (repeat it for several):

- `romogg`: the ordinary run from the entrance, stopped at Rom'ogg's first `dojo_brc_end` line.
- `follow`: one `brc-karsh` run outside the tries. The dojo sets a follower down above the landing once the tank is past
  it, and the follower has to walk back to the tank. The run's first path to Karsh must be complete, and dungeon-clear
  must have opened the landing since the world started, with no failure to open it before the run ended. The spot,
  `493.33 821.60 116.45` once the tank is past x `450`, was registered before any run; `--follow X Y Z PAST_X` tries
  another one, and the report says which it was. If the run ends with the check still waiting, the runner stops the
  check, and starts a new world only when that fails. A "no" to one of the three questions is a fail, whatever else is
  wrong with the run. A check that reads "no data" may run once more in the same folder, by `diag --resume <dir>
  --follow-again` and never by itself; the report lists both. A pass or a fail is final, and a second "no data" stays
  open for a person. Two lost lines can't be noticed: one that says the landing stayed shut, when the log also says that
  it was opened, and one that says the first path was not complete, when a later path was.
- `corla`, `karsh`, `beauty`, `obsidius`: dungeon-clear's later starts `brc-corla`, `brc-karsh`, `brc-beauty` and
  `brc-obsidius`, which only a build that has them can run.

A boss gets seeds 1-5, then 6-10 in order until he has 3 kills or 3 lost pulls; if the seeds run out first he is
undecided. His first pull that ends decides a try, and later ones are only listed. A try is settled when he died or he
wiped the party in that pull, shown by the run's own lines and its own record, with nothing else found. Everything else
is "to look at", whatever its name, and counts neither way until a person rules on it; it still spends its seed. That
holds for a reset too.

A try is disturbed when a mob that the design names for its start (`NAMED` in the code, by spawn) was in that pull, from
its beginning or later, or when the party died before it. Such a loss counts as neither a kill nor a lost pull, without
a ruling; a kill stays a kill; a party that died on its way stays "no pull", to look at. The report names each mob with
its entry, its spawn and the time. A patrol killed before the pull, one that joins a later pull, and the same mob at
another start change nothing. Once a line names such a mob, nothing else that can't be read about the trash changes
that. A lost pull without one whose `dojo_brc_trash` lines can't all be read is to look at, never taken for undisturbed:
a line is cut or garbled, a mob died that never joined, a state line counts more living mobs than the lines account for,
or a named kind hurt a member and never joined. In a kill the report only says that nobody can tell. A mob whose joining
line is lost whole can't be noticed when it came after the last state line before a wipe and no death line names its
kind.

Two more can't be noticed with every line whole, since a mob that fought somebody else before the party writes no
joining line:

- It turned on the party after the last state line. With a state line after that, it reads as a lost line.
- Another mob of its kind did write one and has left the fight since, so the count in the state lines looks right. Of
  the named kinds, 39708, 39987 and 40084 have such mobs.

Rom'ogg's run and Obsidius' start have no named mobs, so their trash lines decide nothing.

A boss stops early when his first two tries end in the same fault 1, when two harness faults come in a row, or when two
of his tries were disturbed, won or lost and at any seed: then he goes to the PM. No ruling lifts an early stop, and
`--resume` starts nothing more for him.

The runner names two kinds of fault itself: fault 1 (no path, a stall, a boss never fought) and fault 5 (the server went
down, or a script logged an error). For the rest it gives the evidence: a boss who left the fight with members alive, a
kill with nobody left alive or where nobody read who was, a pull that its run's record contradicts (it counts no kill,
or one that no line shows, or blames him for a wipe), a pull whose run has no record, a mechanic that never came, more
than 15 s without a state line. A lost fight alone is never a fault. A harness fault says nothing about the dungeon: a
setup that failed, a run that was cut off, aborted or stopped at the runner's own limit before a pull, a pull at
Obsidius without Raz, no stage line at a later start, or lines and a record that don't show what the run was. A stage
line in a run from the entrance stops the whole session. Any other mob that fought already as a pull began is named by
entry and spawn, and changes nothing in what the try counts as; a group that was dead by then leaves no line.

The sets wait when a boss dies in 2 or fewer of his first 5 real pulls. "The sets wait: yes" is printed as soon as the
lost pulls alone decide it, with whatever is still open beside it. "The sets wait: no" needs everything to be there:
each boss has one try for each registered seed, settled or ruled on, and no early stop; the follower check passed at the
registered spot without a mark; no fault is left to fix, the guard's file can be used, and the last session ended
without an error or a pause. Whatever is not shown to be settled is listed as open, also where no ruling could change
the answer.

While a try is "to look at", the report gives the range ("kills 1 to 3 of 5"). Put the rulings in `rulings.json` in the
run's folder, with the plan and seed the report names, and run `realm --layout <layout> diag --report <dir>`. It starts
nothing and asks no realm; `--resume` reads the rulings too.
`ruling` is `kill`, `lost`, `disturbed` (neither, and one of the two that stop a boss) or `none` (neither), and an entry
that fits no open try is refused. Only a kill that the lines show can be ruled a kill, and only without a fault of any
kind, and a try with a named mob in the pull, or whose party died on its way, can't be ruled `lost` or `none`, also
beside a harness fault. A win beside a harness fault with a named mob can therefore only be ruled `disturbed`, and is
lost as a win. Once two of a boss's tries were disturbed, no ruling takes the stop back, even where the harness was the
real cause: he then needs a new folder. A harness fault that a person ruled `none` counts as neither a kill nor a loss,
the next seed runs, and "The sets wait: no" still needs three kills at every boss. The report shows such a try as ruled,
with the reason, and a fault 1 or 5 stays to be fixed:

```json
[{"plan": "<plan id>", "seed": 3, "ruling": "lost", "reason": "the tank was still alive at 70 yd", "by": "PM"}]
```

The machine's guard may pause the world under a try. It writes `guard-void.json` in the run's folder first, which is
read as for the sets ([gates.md](gates.md#the-dungeon-gates-sets)), and such a try is void: no kill, no loss, no fault.
The report lists it with its reason, and its seed runs again; after three paused tries of one seed the session stops for
a person. If the file can't be used, or only an older guard's notes tell of a pause, nothing is decided and no plan
starts until it is mended.

A world that ends by itself stops the diagnosis, as it stops the sets, whenever nobody of ours stopped it: under
a try, before a plan launched, between two tries, after the last one or under one of the runner's commands. The `error`
says `the world ended by itself`, with the try and the path of the last `Server.log`, and `world_ended` lists it. Only
`diag --resume <dir> --reason "<why it ended>"` goes on, also when nothing is left to run: until then the diagnosis
isn't finished. The crashed try stays a fault 5 and its seed never runs again; one whose plan never launched does, and
counts on after the resume: two such plans in a row stop the diagnosis.
A server that stops answering is the same: it needs a reason, and the try it hung under is a fault 5 with those words.

A lost pull whose run has its record counts at once, whatever became of the world in the same look (PM, 2026-12-30), and
no ruling takes it back; fault 5 stands beside it, to be mended before the sets. A mob of another room in the pull still
makes it a disturbed try, and a script's error or a mark beside it a person's to read. If nobody can read what the try's
group wore because its runner never closed that world (it ended by itself, it hung, or the runner was killed), the loss
counts all the same, while a win says nothing and is a harness fault. A record that names another rest setting than
registered is a harness fault for a loss too, and so is every follower check without gear.
`--report` shows an end that nobody has explained yet and returns 1 for it, but asks for no reason.

The rest is the sets' own rule too: only a hold of the guard's that names the try the world ended under excuses it, and
the end is listed with that reason; a try whose record is there is over, also when both come in the same look. Ctrl+C
after the world is gone hides no end. A world that ends while it starts is listed and needs no reason. Not seen is an
end after the runner's last look, as in a crash that is still writing its dump, or with no runner left: such a try reads
as cut off before its result.

For Corla the report also prints each pull's length and every leave of her beams in it (`dojo_brc_beam`: who left, with
how many stacks, and how long the way back took), whether the hand-offs worked (no zealot unbeamed over 15 s, none
evolved, no member charmed) and whether a post holder left at 70 stacks or more, then one line over all her fights. The
hand-off counts are the whole run's: where one of two pulls went wrong, neither pull's answer is known. That last line
says "not known", never 0, while the leaves or the length of a fight that matters are not known, or its try is still to
look at. The runner decides nothing from it. A build without the line reads "not reported", and a line that can't be
read is named.

"No data" means that nothing read the value; it is never 0. A Chains of Woe channel with `cut_by=none` ran out or was
cut by something no hook could see, and the report says that rather than choosing.

The folder is `<data>/runs/<stamp>-brc-diag-<id>`: `state.json`, each session's logs (Errors.log too, whole),
`diag-report.txt` and `diag-report.json` (there `rows` has each table's checksum). `diag --resume <dir>` goes on with it
on the same build and rows, from the same commit. Only three things run twice: a plan that never launched, a try the
guard paused, and a follower check that read "no data", by `--follow-again`. Ctrl+C stops the world and writes the
report. A runner that is killed leaves its world running: `realm world-stop` ends it, then `--resume` goes on. The
command returns 0 when nothing asked for is left and nothing went wrong.

## The rounds

`realm --layout <layout> brc-rounds --plan <plan>` plays the registered rounds on a new build, before its sets (PM,
2026-12-25). It is no gate either. It runs behind the diagnosis' checks and reads a try by [its rules](#the-diagnosis).
Which seeds run and when a round is over stand in one table (`PLANS` in `realm/brc_rounds.py`), so neither can be typed.
Only the plan's name is, and every new start needs it, so that no old plan starts by itself. A resume takes it from the
folder (`plan` in its `state.json`; one without it is `r4`), and another one typed with it is refused.

`r4` belonged to the first build and is over; its table is in the code.

`r5`, for the build after two repairs (PM, 2026-12-31). No answer of `r4` carries over to it:

| Round | Start | Seeds | Ends after | Answer |
|---|---|---|---|---|
| `romogg-again` | the entrance, to Rom'ogg's first pull | 48-52 | all five | 4 or 5 wins: the sets may start; 3: the next round; 2 or fewer: stop, to the PM |
| `romogg-more` | the same | 53-57 | all five | 8 wins or more of the ten: the sets may start; else to the PM |
| `corla-again` | `brc-corla` | 77-81 | three wins or three losses | which of the two |
| `beauty-again` | `brc-beauty` | 72-76 | three wins or three losses | which of the two |
| `full-again` | the entrance, to the end | 58 | one run | none |

`r5-rows`, for `r5`'s build once its world has other rows (PM, 2026-12-31): seven in `spell_custom_attr`, by which a
mark that several casters stack on one member counts for all of them. They change Obsidius most, whose shadows'
Crepuscular Veil is such a mark:

| Round | Start | Seeds | Ends after | Answer |
|---|---|---|---|---|
| `obsidius-rows` | `brc-obsidius` | 82-86 | all five | 4 or 5 wins: the full run; 3 or fewer: stop, to the PM |
| `full-rows` | the entrance, to the end | 59 | one run | none |

`full-rows` plays only where the five before it say so. The plan starts only once `r5` is over: the newest folder of
`r5` on the build is settled and finished, none of its rounds is left (`romogg-more` too, where it is due) or could
still become due by a ruling, and the world's rows are others than that folder's. It doesn't ask what `r5`'s rounds
said, and a resume doesn't ask for `r5` again. `r5` can't be resumed on the new rows, so everything of it has to be
played before they are loaded.

`romogg-more` plays only where the five before it are settled at exactly 3 wins. Then all five have to be won. With any
other number, or a try among them that is open, disturbed or not played, it is "not needed", never "not played to the
end", and the report says why. The rulings count as they are when the folder is read: one that turns 4 wins into 3 makes
the round due after all, and `--resume` plays it. If the round has run and a later ruling takes its reason away, the
first line says "no" and leaves it to the PM. Else a changed ruling could lift what the round showed.

The report's first line says whether the sets may start, for the folder's own plan. "Yes" needs every round of it played
that is due, the wins that its table asks for, no early stop, no try that waits for a person, no server that went down
or hung under a try, and a full run that cleared the dungeon as a set counts it, so within 2700 s, though the runner
lets it go on for an hour. "No" names everything that is missing (PM, 2026-12-30):

- a try that waits for a ruling, in Rom'ogg's readings too;
- a crash or a hang under a try goes to the PM, also after the try was ruled or its boss has won his round;
- a full run that is lost or has no usable result goes to the PM, wherever it was lost: Karsh has no round of his own in
  any plan and Obsidius only in `r5-rows`, so without a clear nobody has seen them on the build.

The readers skip a line that is glued to other text as if it had never been written, and one that was cut off may lack a
count. So a try with such a line in its run waits for a person, won or lost, and a full run with one has no usable
result. The diagnosis itself doesn't look for them.

A fault 1 or a script's error leaves its try open. Once that is ruled the first line only names it, as it names a world
that ended or hung under no try.

- **Open tries.** A try that is disturbed, a harness fault or "to look at" spends its seed and counts neither way. For
  Rom'ogg the count is then open, not lower: there is an answer only when every way the unsettled seeds could end gives
  the same one. Rulings go into `rulings.json`, then `brc-rounds --report <dir>`.
- **Beauty's puppies.** Each run's record tells who was alive as she came into her first pull (dungeon-clear 0039's
  `roomPull` fields). With a living puppy a win says nothing and a loss stays a loss, and both count towards the two
  disturbed tries that stop her. Where the record doesn't tell, a win waits for a ruling and a loss stands. So they do
  where the harness's own count (`pups_at_engage`) says some and the record none, or the other way round. The
  report shows all her room's fields beside each seed, `roomPullGivenUp` too, since whether 0039 took effect is a
  person's to say. The diagnosis itself doesn't read these fields.
- **Pulls given up at Rom'ogg.** The report counts them for each of his tries, from dungeon-clear's log, and says
  whether he was named after one: the tank's own first contact with him, nobody fighting yet, no pull of the tank's
  under way, mobs left in his room, the room not given up. If he came while others fought already, or into a pull, that
  is noted and proves nothing. The first line names each such seed for the PM; the answer about the sets doesn't change.
- **An early stop** ends its boss alone; the others and the full run still play. It counts over all his rounds, in the
  order his tries were launched in: a disturbed reading and a disturbed fresh try of Rom'ogg's stop him, and once his
  readings stopped him no fresh seed is spent. If `--only` played the fresh ones first, seed 41 comes before seed 1. The
  report's `launched` has each try's place.
- **Held by the guard.** Such a try is void and its seed runs again. The report lists it with what it read, a loss too.
- **One call starts one world.** Whatever took it down, the guard included, the rounds go on only with
  `--resume <dir> --reason "<why the last call ended>"`. The report keeps every reason with its time.
- **A seed is played once on a build.** A round doesn't start while another folder of the diagnosis or of the rounds has
  launched one of its seeds from the same start on the same build. What a folder is stands in its `state.json`, so a new
  name hides nothing, and one that looks like either and can't be read keeps every round from starting. One moved out of
  `<data>/runs` is not seen. The same commits under another configuration or binary need a `--reason` that names one of
  the things that changed, on a resume too; the refusal lists them. The report keeps it beside what differs by the
  fingerprints (a configuration file, the binary, the world's rows, the judge's commit), the older folder's name and how
  each of those tries read when the seeds were played again. The first line then never says "yes" but "to the PM" (PM,
  2026-12-30), or a changed setting would be a way to repeat lost tries. Known: with another binary a resume's own
  reason passes for this one where it says "worldserver". Seeds of a build of other commits are free.
- **The full run** is played as a set's run is. The sets' own judge reads it, with the boot log of its session, and the
  report says for each bar whether there was something to read, never what the bar says. The counts in those lines are
  of the one run taken as often as a set has runs. A setup that failed, gear that is wrong or that nobody can read,
  wrong rest settings, a crash or a hang, a missing record, encounter lines that can't be read, a torn line, or a record
  that counts other bosses than the lines is "no usable result", whether the run was won or lost. The run doesn't start
  again by itself, and no ruling changes it. A script's error in it, or anything else to look at, is named in the first
  line and doesn't keep the sets from starting.

`--only <round>` plays only the rounds named, all of the one plan. The answer needs all of them in one folder, so the
rest is played by a resume there. The folder is `<data>/runs/<stamp>-brc-rounds-<id>` with `rounds-report.txt` and
`rounds-report.json`; its name and kind are neither the sets' nor a stimulus's, so `realm sets` never takes the full run
for one of its own.

## The control runs

`realm --layout <layout> brc-control` makes three counters rise on purpose (PM, 2026-12-31), so that a 0 behind a bar
that wants one says something (rule H). It starts one world with two settings off and plays three tries in it:

| Control run | Start | Counter | Why it rises | Seeds |
|---|---|---|---|---|
| `zealots` | `brc-corla` | `zealots_evolved` | nobody stands in a beam, and a zealot evolves after 40 s | 91-93 |
| `stall` | `brc-karsh` | `stall_samples` | the landing stays shut, so dungeon-clear stalls above it for its 120 s | 94-96 |
| `skull` | the entrance, to Rom'ogg's first pull | `skull_hits` | nobody runs from the Skullcracker | 97-99 |

- **The settings** are `Playerbots.ApplyInstanceStrategies = 0` and `DungeonClear.SteepPass = 0`. They reach that one
  world through its environment, where the core looks before it reads its files, so no config and no fingerprint changes
  and the next start is the ordinary realm again. `world.start` takes only the names in `world.FROM_ENV`, each with the
  values listed there. Every start writes what it gave, nothing too, before the world runs, and then the world's PID
  with it: into `worldserver.settings.json` beside the PID record and into `worldserver-<start>.settings.json` beside
  that world's output. The sets, the diagnosis, the rounds, the readings, the stimuli, the Strand and the acceptances
  that join a world refuse a running one that was started with any, and one of which nobody knows: without that note, or
  with the note of another PID than the record's. A restart of the world clears both.
- **A control run is no win, no loss and no seed of a round or a set, and no bar reads it.** Its folder is a kind of its
  own, `<data>/runs/<stamp>-brc-control-<id>`, with `control-report.txt` and `.json`.
- **A try shows its counter** only if its own whole mech line has it above 0 and the logs prove that the settings were
  off: `beam_plans` and `karsh_plans` read 0 in that line, that world's `DungeonClear.log` holds the run from its start
  to its end, and neither log has a word of the steep pass, opened or refused. Rom'ogg's try ends before a beam could be
  planned, so there his own line has to read 0 for `chain_bots`, `run_bots` and `stuck_bots` too. What is missing, cut,
  doubled or unknown shows nothing, also beside a whole line, for a line that nobody can read may say what that one
  doesn't: any that the judge calls torn (`gates.torn`), a mech or Rom'ogg line, dungeon-clear's three of the run (its
  launch, its instance, its `END`), a line of that log without its time, any piece of the steep pass, and a record that
  the judge couldn't read. So do a harness fault, a run without dungeon-clear's record and a world that went down.
- **A try that shows nothing** is followed by the next seed, three at most; then the report says "to the PM". One that
  the machine's guard held runs again with its own seed.
- `--only`, `--resume <dir> --reason "..."` and `--report <dir>` work as for the rounds. One call starts one world. A
  build has one folder of control runs, and the same commits under another binary or configuration need a `--reason`.
  The exit code is 0 only if everything asked for is shown.

`realm sets --dungeon brc --judge <run> --shown-by <dir>` hands the judge the lines of such a folder, or of one of the
rounds; the option can be repeated. It can only turn "never above 0 in this build" into shown: no line of a named run
makes a bar fail or counts for anything else. The folder has to be of the run's own commits, worldserver and world's
rows. A run that the guard held, one without a result of its own, one with a line or a record that can't be read, a
control run without the proof above, and a log that isn't the one its runner kept give nothing. The report (`shown_by`)
and the printed lines name each folder with its worldserver's and its logs' hashes, each counter with its value and the
run it is from, and everything that gave nothing, with the reason. A folder that can't be read, that isn't settled or
that is of another kind is refused, and the old report stays. Other dungeons' judges take the option once their own
change adds it (`sets.Sets.shown_by`; their judges already take such lines, as `named`, from the stimuli).

## The readings after the sets

`brc-live <reading>` plays one of three readings (PM, 2026-12-30), and which seeds, which overlay and what each is read
for is one table in `brc_live.py`: `corla-human` (seeds 61 to 65, `dungeon-gate-lab`), `like-live` (66 to 68) and
`clash` (69 and 70, both `like-live`).

They come after the sets: the runner refuses until a run of `realm sets` on the same build has played every seed of A
and B. It runs from the sets' checkout and holds the world's rows from its first boot on, as they do. The report
(`live-report.txt` and `.json` in `<data>/runs/<stamp>-brc-live-<reading>-<id>`) gives a reading's answer and never a
gate's. Its first line names the bosses it was read at and those nobody met, its second the sets' runs on this build
with their verdicts, and whether one ran on another binary or other rows, which the runner also prints before the first
seed.

A try without the person, with somebody hidden, in other gear, played by a second party or in an older try's instance
says nothing, and neither does a run without a boss pull that can be read. A pull with a cut line, with more than 15 s
without the healer's mana before the first death, or missing in the numbers is named and counts neither way. A try that
was cut off with its group in the dungeon has spent its seed and is shown. At Corla a win with something missing in its
lines waits for a person, and a loss with a Flame Caller in the fight counts neither way. A clash run without a line of
proof for each of the four bots is empty, which is not the same as no clash, and a run of `like-live` needs the record
that shows its group dressed and rested as asked: what a run without its proof shows is named beside the answer and is
none.

For `clash` the runner makes the lab's character mod-leeroy's owner, unless that is the live owner's number, and takes
the four bots into the synthetic guild, and puts both back after each run; where the world went down first, the next
world of the reading clears the guild. While `mod_leeroy.conf` names that character its original lies in the run's
folder (`mod_leeroy.conf.original`), named in `state.json`. After a kill of the runner `--resume` puts it back before
anything is checked, with no world running and only over exactly what the runner wrote; until then the preflight refuses
every runner and names the folder. A file that somebody changed since is left as it is: the refusal names both, and
`provision` makes it right.
