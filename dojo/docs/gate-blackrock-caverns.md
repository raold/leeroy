# The gate of Blackrock Caverns

Its judge, its observer, its stimuli, and the diagnosis, the rounds and the control runs that led to it.

### Blackrock Caverns gate: the judge

`realm/brc.py` judges the Blackrock Caverns dungeon gate from pre-registered bars: G1-G10
(no error or warning line from the world's start to the first run names a Blackrock Caverns id; 9 of 10 dungeon-clear test runs at level 82
clear within 45 minutes, with no crash and no hand on the wheel; 3 of 5 at level 80; each
boss's median kill inside its window, 45-120 s for Karsh and 40-100 s for the others, and
no kill under 30 s; deaths and wipes; the tank losing at least 2% of its health a second on
three bosses; the mechanics bars; wipe and restart; quick kills; 30-36% of a level from a
clear at 81) and the checklist C1-C9. `judge(set_82, set_80, stimuli, boot, ids)` takes
each run's `dc_testruns.jsonl` record and the Server.log lines it wrote: mod-leeroy's
`brc_encounter` and the training observer's `dojo_brc_fight`, `dojo_brc_mech`,
`dojo_brc_flat`, `dojo_brc_pool` and `dojo_brc_stim` lines, whose fields and field types
(counts, flags, rates) the module's docstring fixes. It fails closed: a set of the wrong
size, a run missing or duplicating a line it must carry, a malformed field (a fraction
where a count belongs, `nan`, a key twice on a line) or a bar over an empty population
reads `no data`, never a pass. Ratio bars count over the registered ten runs, so a run
that never reached the boss counts against them, and every stimulus line is judged and must
name its own stimulus (the xp stimulus runs at level 81). A known reporting asymmetry (PM ruling 2026-12-23, no change): C2
("5 stacks of 75846" in >= 8/10) counts a run that never reached Karsh as a failure, the stricter reading of a ratio
bar, while C1 reads only the runs with five kills and C3 only those that engaged Obsidius, each at least nine of them
(rule E below); a run whose lines are lost leaves C2 `no data` only if it could decide the bar. Round 1's C2
`fail 0/10` was all unreached runs; C2 has to pass anyway. G1 reads the boot log, which must
reach `WORLD: World Initialized`, and its error and warning lines. A
crashed run without a record counts as a failed run. The flat-amount check (C6) is
reported, not judged. Verdicts carry ids and counts only, never a log line's text or a
raw value.

Registered 2026-12-24, before any set of round 3's build; no bar's number moved. Rules D and E are the owner's
decisions of that day, for every dungeon's judge. Rule E: a per-run bar on a fight that a run may not reach reads the
runs that reached it, needs at least nine of set A's ten and is `no data` with fewer; a breach fails it at any count,
and a run whose lines are lost is unread, never one that didn't get there. So is one whose record (here) or done mask
(the other judges) can't be read to tell the two apart, and one that got past the fight by any trace of it: a later
boss, an end line, a death, a count or a step of the event behind it. A boss is told of by his name, or by his entry or
that of a mob that cannot be fought without him (each judge's `MET`; Beauty's puppies can), in any line and in whatever
boss's pull, torn or not, while the entry can still be read. And a run is only ever left out when it can be read in
full (2026-12-30): one with a line that may have told how far it got, but is glued to other text, lacks its head or a
field, or holds what never stands there, as a boss nobody knows, is unread (`gates.torn`; each judge's `LINES` names
these lines and their fields). Real console logs hold such lines. `tests/test_judge_traces.py` takes the names and the
fields of the lines from the native sources and wants each one sorted, as such a trace or as one that tells nothing.
Diagnostic lines are traces too, though no gate judges their numbers. dungeon-clear's own record is one as well: the
mobs that it names as the opponent of a wipe or a death, as a pull or as a kill. In every dungeon a pass that leaves a
run out of a boss's bars needs both to say that the run ended before his kill (PM, 2026-12-30; `gates.both_say`, each
judge's `LEAVES`): no line tells of a boss behind him, and the record can be read in full, is no success, names no kill
of him or of one behind him, and names none of them whose pull no line shows. Else the run is unread there. So it is
without a whole mech line, with a pull of his whose end no encounter line tells, for that run ended on him, or beside a
record that tells of a kill without an entry, of a wipe or a death on a boss without his, of more kills than it lists,
or that lists more kills than the lines show (PM, 2026-12-31). A run that ended before the first boss has no
encounter line. In Blackrock Caverns and the Throne every bar on a fight leaves it
out, the first boss's own too (G4, G6, G7: the owner's decision of 2026-12-30), and those over the whole run (G5, and
the bars that want no encounter line) read it as it is, if the record and the log both say that it ended there (the
PM's conditions of 2026-12-25; `gates.leave_out_early`): the record is whole, no success and names no boss, it holds
every pull and a timeline whose each row has a state that dungeon-clear writes (`gates.STATES`), and the log
has its opening lines and a whole mech line, with no count and no line of a fight. The trash's flat amounts and deaths
before him don't count as such. Every line of it can be read in full, and it still counts as a non-clear in G2. At most
one of set A's ten is read so, and only if the lines of the other nine show the first boss and the end of each of his
pulls; else such a run is unread. The Stonecore's C2 (one intro before the other) leaves out one run that ended before
Slabhide's, the second boss's, on the same two proofs (`stonecore.py`, `before_slabhide`), and with one whole XP line
for each of the five, at set A's level and all with the same `paying_kills`: fewer than in every clear of the set
(`fewer_paid`; PM, 2026-12-31). `tests/test_dc_record.py`
has all these cases. A crashed run has no line at all (`runs.py`), so it leaves every one of these bars `no data`.
Where the mask says that a boss was never killed, a bar over his kills has nothing to read in that run, unless another
line tells of his death, of a boss behind him, or of him while no encounter line does: then his lines are lost, and the
run is unread. In the Vortex Pinnacle, as in Blackrock Caverns and the Throne, a run that never pulled the first boss
is left out only beside nine others that show him and the end of each of his pulls. Rule D: G10 judges the members
alive at every paid kill.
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
  a line of either set, in a mech line of a stimulus's instance ("The stimuli" below), or in one of a run that
  `--shown-by` names ("The Blackrock Caverns control runs" below). A run with five kills needs three seconds of
  `raz_near_samples` (C1) or it is unread there. So is a leave at 70 stacks with a return of 0 s, which rounds up (C4),
  and `skull_hits=0` beside any line that tells of a hit by the Skullcracker's blow (G7). Where dungeon-clear's own
  record says that a run ended in a stall (`stallAtEnd`), `stall_samples` has to have one too, or C1 has no data, as it
  has none beside a record without that field.
- `flicker_max_10s` (C5) is the one named exception to that rule (PM, 2026-12-31): no setting is known that makes a beam
  or a Karsh plan change between Go and Stuck. In its place C5 wants `beam_plans` and `karsh_plans` heard in nine runs, as
  before, and one whole `dojo_brc_romogg` line of the build with `run_bots` and `stuck_bots` above 0, from the same places
  as above. Those take the same way in, so that line shows Go and Stuck told apart on it; without one C5 has no data. The
  count over ten seconds is shown by the native unit tests alone (`BrcFlicker...`), and C5's line says so until the
  counter has been above 0 once in the build. Where C5 passes, that line also says "accepted as an exception (PM,
  2026-12-31)".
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
  counts as missing: it never hides another member's fail, here or
  in the Throne's, the Stonecore's and the Vortex Pinnacle's judges.

mod-dojo's `src/Lib/DojoBrc.{h,cpp}` writes those lines for the training observer: one
formatter per line, the C5 flicker window (the most Go/Stuck changes one bot's beam or
Karsh plan made in any 10 s, a change exactly 10 s earlier being outside) and the pull
tracker (each boss's pulls numbered from 1, the tank's loss in percent of its maximum health
per second of the pull), and the boss watch, which turns each boss's encounter state, read on the map's
update, into engage, wipe and kill (the first reading is the starting point: a pull already under way then is
ignored until it ends, so no pull starts mid-fight, and a boss done without a pull it saw start is no
event, never an invented fight). A rate below zero, not finite or too large is written
`invalid`, so the judge reads no data. The pool and mech lines, which open and close a run's span, also
name the instance (`instance=`): the runner pairs each span with the dc record of that `instanceId`, and
the judge does not read the field. The shared fixture `modules/mod-dojo/tests/fixtures/brc_lines.jsonl`
holds one case per line kind and stimulus: the native tests format each case byte for byte,
and `dojo/tests/test_brc_lines_golden.py` reads each line back through the judge's own
parsers to the same fields, with the mech counters in `MECH_COUNTERS` order. Round 3's diagnosis lines, which no gate
reads, have their own fixture beside it, `brc_diag_lines.jsonl` (below).

### Blackrock Caverns gate: the observer

`src/Runtime/DojoBrcObserver.cpp` (training builds with offline acceptance only, so dungeon-clear is in the core;
it needs playerbots' production patches 0092 and 0100 and the dojo's 0005, 0006 and 0007, which every dojo checkout of
main carries) writes
those lines to `Server.log` under `module.dojo`. It keeps one run (`Dojo::Brc::Run`, in the Lib with native tests) for
each map 645 instance: its first player entering opens it with a pool line for each pool that has a creature spawn on
map 645 (spawned count, `max_limit`, the entries spawned; the pools roll in the map's constructor, so an instance made
and never entered opens nothing), and its last player leaving closes it. A player counts as gone once out of the world:
a far teleport leaves the player on the map's list until it is acknowledged, and dungeon-clear sends its five home in
one loop. The close reads the five encounter states once more (a boss dead in the second before is a kill), then writes
the fight line of each pull still open (a wipe) and the mech line. A run still open when its map unloads is closed then,
with a plain `module.dojo` warning, since that means its leave was missed. A party back in a closed instance opens a
second span for the same instance, which the runner calls no data rather than merging. The boss watch starts from the
encounter states as the first player enters, so a pull begun before the first tick and still going on at it counts, from
that tick on; a boss already in his fight as that player enters does not, until that fight ends. A pull's engage is
still read at a tick, so it comes up to a second late and its `ms` up to a second short; hits and casts before that tick
are not counted in it, and a pull that begins and ends between two ticks is never seen. Each second on the instance's
own map update it reads the five encounter states into the boss watch, Raz's area, dungeon-clear's leader (a bot whose
run is enabled) and its stall reason, Rom'ogg's live chains while he fights and every evolved zealot near Corla. Every
hook returns at once off map 645; the runs sit behind one lock, since map threads, the world thread and playerbots' plan hook reach
them. Its ids are in `Dojo::Brc::Id` in the Lib, which the native tests build without the core (mod-leeroy's
`BlackrockCaverns.h` pulls in core headers); `dojo/tests/test_brc_ids.py` checks the copy against mod-leeroy's scripts,
patch 0092 and the judge.

The counters whose bars read "in every X kill" (or "in X kills") come from that boss's kill pull: each starts afresh at
the boss's engage and is kept at its kill, so a wiped pull, or one the party leaves, adds nothing. They are `chain_up`
and `chain_first` (Rom'ogg: a chain (40447) seen alive or dying in the pull, sampled each second while he fights and
once more as he dies, and every such chain dead before him), `karsh_armour` (each fresh 75846 on Karsh) and
`karsh_stacks_max` (his most stacks), `obsidius_69` and `obsidius_34` (the pull's first and second Transformation
casts), and `dark_command_interrupts` and `beam_on_player` (Corla). Every other counter covers the whole run.
`skull_casts` counts Rom'ogg's Skullcracker casts that went off, `skull_hits` the hits on players with damage by it or
the spell it triggers. `zealots_evolved` counts zealots that evolved: each one whose Evolution reaches the spell's stack
cap (Corla's evolution script turns it into 39987 on that hit), with the second's scan for 39987 near Corla as a
backstop, so an evolution counts even if Corla's evade despawns the zealot first. The scan counts only Corla's own
summons (summoner her guid), seen during her encounter: map 645 keeps evolved zealots on patrol of its own, which the
scan used to count, so every `zealots_evolved` reading before 2026-12-23 is invalid (PM ruling; no Corla kill was ever
judged on one). Its bar reads "no zealot evolved in >= 8/10", not per kill, so it covers the whole run and a wiped
pull's evolution counts against the run. `mind_controlled` counts each Twilight Evolution on a player (a refresh is the
same control). `dark_command_interrupts` counts Dark Command (school mask 32, shadow) cancelled while Corla's shadow
school is locked out: an interrupt locks the cast's school before it cancels the cast (`Spell::EffectInterruptCast`), so
only a kick counts, never an evade or her death. `raz_area2` and `wardens_dead_at_engage` (distinct wardens, so a
respawned warden dying again counts once) are read at Obsidius' first engage; `raz_stall_near` counts the seconds
dungeon-clear's leader was stalled with Raz within 15 yd (a no-progress stop ends the run uncleared, which C1 does not
read). Two more say what a 0 there rests on, which the judge wants shown (C1): `raz_near_samples`, all the
seconds it stood there and its stall reason was read, stalled or not, and `stall_samples`, the seconds of the whole
run in which that reading found a stall anywhere, so that it can find one at all. `dark_command_casts` (2026-12-25)
counts the Dark Commands Corla began in her kill pull, kicked or not, so what `dark_command_interrupts` is out of.
`na` means that she wasn't killed, never that she cast none; whom the members fought in a lost pull is in its
`dojo_brc_state` lines. No bar reads it, but any value of it except `na` tells the judge that the run got to
her. `beam_on_player` counts Evolution
stacks landing on players. `beam_left` counts the Evolution of a member who
held a post running out at 70 stacks or more (taken at death or at 100 is not leaving). A member holds a post when its
last stack came within 3 yd of the spot 3 yd before a zealot on its beam's line, and it isn't the tank. Its clock stops
at the player's next stack, Corla's end or the party leaving, never at a death (dying is not back), and
`beam_return_s_max` is the longest. A zealot's own stacks come every 0.4 s while nobody stands in its beam; a gap of 1 s
or more ends a stretch, and a stack timed before the last one starts a fresh one; `zealot_unbeamed_s_max` is the longest
stretch. Both are whole seconds rounded up, so a bar on them never passes a time over it. A tank's loss counts each hit
only up to the health it had, so a killing blow's overkill is no loss. Two of these are looser than their bars and fail
closed: `tank_released` counts every turn of a Karsh tank plan into Stuck, so one release with flicker counts more than
once (it is report-only), and `beam_left` runs its clock to Corla's end for a holder who never returns. The tick throws
away what runs over each second, so under load ticks drift longer than 1 s (only `raz_stall_near`'s zero or not
matters), and a server hitch over 1 s between a zealot's own stacks ends its stretch early, which can only make C4 more
lenient. `flicker_max_10s` comes from the plan hook, credited to the one open run (with none or two open, a plan is
nobody's, and a run that ever had another beside it writes its plan counters `na`), and `tank_released` counts Karsh
tank plans turning Stuck (the first plan a bot has is no change, as the hook defines it). A flat line is written once a
run for each amount a FLAT spell's first stack on a player shows.

Each leave of a beam in Corla's fight, from a post or at 70 stacks or more, also gets a `dojo_brc_beam` line: when the
player left, how long it took to be back (`back_ms`, from its Evolution's end; -1 with `ended=over`, when the fight
ended first), and whether it died or had her Dark Command's fear on it on the way. No gate judges it; C4 prints how
many returns took over 20 s, and a run with a post holder's line at 70 stacks that its `beam_left` lacks is unread
there. `feared=0` doesn't mean that fear had nothing to do with the leave: Dark Command lasts 3 s and Evolution runs
out 15 s after its last stack, so a holder feared off its post is free again about 12 s before the way back starts to
count.

The observer also writes S5's xp line when a run closes: one `dojo_brc_stim name=xp` for each player who entered the
instance at level 81 (`Dojo::Brc::XpStimLevel`, which `test_brc_ids.py` checks against the judge's `XP_LEVEL`) below
the cap, with `needed` that level's XP and `gained` the kill XP the core then gave that player (`OnPlayerGiveXP` with
a kill source, counting only what `Player::GiveXP` keeps: not dead, no XP-gain flag off, under the cap, a victim with
a loot recipient; the rested bonus is added after the hook and is not counted). `paying_kills` is the run's count of the
kills that paid the party, and `dead_kills` how many of them gave that player nothing: it was dead, or not in the
instance, which counts the kills before it first came in too. `member` numbers the players with a line from 1 in order
of entry. `gained5` is `Tjs::Gained5` of each kill, summed: `na` once a kill came without its rate
(`OnPlayerRewardKillRewarder`). A player's first entry stands, and a tally past the largest count is capped there. At
a cap of 81 or less no line is written, and `brc.xp_lines(runs, cap)`, which takes the xp lines from a set's runs for
the judge's `stimuli["xp"]`, refuses below cap 82 with the reason, so G10 reads no data, never a fail.

Round 0 (registered 2026-12-22, after set A's seeds wiped at Rom'ogg on #700's build and before round 0's own run;
review r1's additions, 2026-12-22, before its rebuild) adds Rom'ogg lines for choosing the first tuning change. No gate
reads them, the mech line keeps its counters as they were, and Rom'ogg's plan kinds never reach C5's flicker or
`tank_released`.

Every time in them is from his engage: Call for Help's cast begun (`OnSpellPrepare` of 82137, which his engage starts;
`clock=cfh`), else the tick that saw the engage (`clock=tick`, up to a second late). Before either, a time is 0.

- `dojo_brc_chain`, one per chain at his pull end, in the order they came, before his romogg line:
  - `up_ms`, with `anchor=aura` when it comes from the chain's own channel (75441, applied to itself as it is
    summoned), `scan` from the observer's 1 s scan, or `late` when only its first damage or its death showed it;
  - `end_ms` and `end=death|channel|pull`: its death (then `killed=1`), else its channel's end, else his pull's end;
  - `dps_alive`, the damage dealers alive as it came (one who dies later still counts), `-1` on a `late` line, which
    has no such count; and `dps_hit`, how many of them did it any damage (AoE, DoT and pets included); `tank_hit` and
    `heal_hit`;
  - `dmg_d`, `dmg_t` and `dmg_h`, the damage it took as it landed (`OnDamage`), by role; a pet's or a charmed unit's
    damage counts for its owner. Roles are playerbots' (`PlayerbotAI::IsTank`, `IsHeal`; everyone else deals damage).
  - Round 1 (registered 2026-12-23, before its run; playerbots' patch 0098), after `dmg_h`:
    - `end_cause`: `killed` at its death; else how its channel ended, read from its aura's removal: `channel_end` when
      it expired, `interrupted` when it was cancelled (the core's interrupt, `Spell::cancel`, removes a channel's aura
      that way), `other` for any other removal; and `other` at his pull's end;
    - `first_d_ms`, `first_t_ms` and `first_h_ms`, from `up_ms` to that role's first damage to it, `-1` for none;
    - `on_chain`, `melee_far` and `no_los`, read at the observer's first 1 s scan at least 2 s after it came up, while
      it was still up: the living players whose target or melee victim it was, the rooted melee players (playerbots'
      `IsRanged` false) beyond melee reach of it, and the living players without line of sight to it; `-1` when it was
      gone by then;
    - `heal_breaks`, how often a healer's chain plan went Go to Stay while it was up (0098's healer guard);
    - `ranged_on_chain`, the rooted melee players whose spell at it went off from beyond melee reach while it was up
      (0098's chain shots; an auto-repeat shot counts);
    - `burst_on_chain`, the players who cast a held boost while it was up: a spell named as one of 0098's
      `ChainBurstNames` (`BrcRules::HeldForChain` of its English name: the boost actions are named after their spells)
      or a trinket's, cast rather than triggered.
  - Round 3 (registered 2026-12-24, before its run), last on the line:
    - `pet_dmg`, the part of the damage above that pets, totems and guardians did;
    - `channel_end_ms`, when its channel ended whether or not it died first, `-1` while it still channelled;
    - `cut_by`: `stun:<spell>`, `lockout` (an interrupt locked its school) or `none`, which means that it ran out or that
      no hook could tell. It never proves that a channel ran its full time.
    - With a second instance open, `heal_breaks`, and the romogg line's `chain_bots`, `run_bots` and `stuck_bots`, read
      `na`, as the mech line's plan counters do.
- `dojo_brc_romogg`, at each of his pull ends (kills, wipes and a pull lost at close; before the mech line):
  - `clock`; `helpers`, the allies his Call for Help hit, read from the spell's own targets, and `helpers_fighting`,
    how many of them were already fighting as it began;
  - `chains` and `chains_killed` (the chain lines' count and their kills);
  - `skull_begun`, `skull_landed` (casts that went off: a wipe or an evade cuts one short) and `skull_hits`;
  - how many bots' chain plan went Go, and how many bots' Skullcracker plan went Go or Stuck (dojo patch 0006's
    `Chain` and `Skull` kinds, which report each bot's first plan too). Since round 2 a NoPath or Unsearched plan
    (below) counts among `run_bots`.
- `dojo_brc_skull`, at each Skullcracker cast begun: its number in the pull, `at_ms`, the chains alive, the players
  `alive`, of them `in_reach` of the blow and `rooted_in_reach` (rooted as playerbots' BRC strategy reads it), and
  `in_danger`, those inside the bots' own danger zone.
- `dojo_brc_skull_hit`, for each player the blow hits, as it is worked out: the player's guid, `role` (`t`, `h` or
  `d`), yards from Rom'ogg, rooted, `plan` (that bot's last Skullcracker plan, its first included: `stay`, `go`,
  `stuck`, `no_path`, `unsearched`, or `none` when none was ever heard, which means its trigger never ran or no run was
  open to take it; a victim is inside the bots' 13 yd zone, so `stay` means its trigger did not run during that cast).
  Round 2 (the dojo's patch 0007 on playerbots 0100): `no_path`, the bot was free to run but its escape search found no
  checked way out; `unsearched`, it was free to run but never searched in the cast (it came into reach later, with no
  root dropping); in both the old step-out ran. A bot within a yard of its escape spot reads `go`. Round 2's go-hits
  are hits with `plan` `go`, `no_path` or `unsearched`, every free bot that ran, as `go` alone was before 0100;
  `no_path` and `unsearched` are reported on their own as well (registered reading, dated 2026-12-23, before its runs).
  `raw_dmg` (before armour, block, resilience and absorbs: whether it killed is the landed line's), the health it met
  and the player's maximum. Round 2 (registered 2026-12-23) adds `free_ms` and `yd_at_free`: for a victim free at the
  hit, how long before it and how far from Rom'ogg (3D, as the yards) it last lost a root (an aura that roots, removed)
  in this pull, never one its death removed; -1 when it was rooted at the hit or never rooted in the pull.
- `dojo_brc_skull_landed`, at each Skullcracker that goes off (`OnSpellCast` of 75543 comes after its blow, 75428,
  cast at its launch, is done): the players `alive` when the blow came (a victim counts, even one it killed), of them
  `in_reach` and `rooted_in_reach`, those out of reach `free_out` or `rooted_out`, `hits`, the victims dead after it
  (`killed`, and by role `killed_t`, `killed_h`, `killed_d`), and `died_in_cast`, players who died while it was cast,
  none of them its victims. A victim counts with the root and yards of its hit.
- `dojo_brc_death` (round 2, PM ruling 2026-12-23), at each member death in a run, any boss or none:
  - the boss pull open (`pull`, `boss`, `at_ms` from its engage as the tick saw it; `0`, `none`, `-1` without one; of
    two pulls open at once, the one engaged last), the member's guid (`player`) and `role`;
  - `killer`: the killer the core passed to the death, filed under a creature's entry or its owner's (a pet, totem or
    guardian), `player` for a player (a charmed member included), `env` for the victim itself (lava, a fall, its own
    spell's backlash), `none` for no killer;
  - `blow`: the last hit that landed, its kind from the hook that came before its damage for the same attacker in the
    same game-time ms (`melee`, `spell:<id>`, `dot:<id>`), `none` when no such hook came; `blow_dmg` and `overkill`
    (that hit past the health it met). The game-time ms is set once per world tick, so a hook and its own damage share
    it, and a tag left by a swing that missed (the melee hook runs before the roll) or a hit fully absorbed is never
    taken by a later tick's hit. A tag lasts its whole ms, so both parts of a two-school melee hit are `melee`. The
    core runs the periodic damage hook for heal ticks too, so each heal drops its pair's tag
    as it lands (`OnHeal`, on every heal path, a full overheal included): a member's own HoT never becomes the blow of
    the lava or fall that follows;
  - `taken5`: the damage landed in the 5 s before the death by source (`<filed>/<blow kind>`, filed as `killer` is,
    `none` for harm with no attacker at all, such as a DoT outliving its caster), the top 4 first, then `other`;
    `heal5`, the effective healing taken in those 5 s; `alive`, the other members alive.
  - It replaces the run record's `deaths[].opponent` for attribution: that is dungeon-clear's engagement latch, not the
    killer. Ids and counts only.
- The later bosses' counters (round 2, PM ruling 2026-12-23), diagnostic only: no gate judges them. Each counts in its
  own boss's open pull only (two bosses' pulls open at once each keep their own) and gives that pull's line as it ends
  (or at the close, for a pull still open), after its fight line, with `instance` and `pull`:
  - `dojo_brc_beauty`: `splash_hits`, Magma Blast (76070, what each Magma Spit missile triggers, cast by the Spit's
    target) on a member other than that target; `roar_fears` and `roar_fears_t`, Terrifying Roar (76028) on members
    and on the tank; `charge_t`, `charge_h`, `charge_d`, Berserker Charge (76030) hits by role; `breath_tank_raw`, the
    pups' Little Big Flame Breath (76665, a dot) on the tank, before absorbs. Then her puppies, which no
    `dojo_brc_trash` line tells of, since she summons them: `pups_at_engage`, how many of Lucky, Spot and Buster
    (40008, 40011, 40013) are alive as she is engaged (on heroic she has no Buster, so 2 are all of them);
    `pups_joined`, how many were in her fight; `pup_deaths_ms`, when each died in her pull, `none` without a death;
    `runty_hit`, 1 once a member or its pet has damaged Runty (40015) since her last pull ended. Without a reading as
    she is engaged they are `na`, but a hit seen on Runty is 1. `pups_at_engage=0 pups_joined=0` says that they died
    before her, not that they came one at a time, and a party that dies to the puppies alone has no line of hers at
    all: for that also read dungeon-clear's `first contact:` and `late joiner:` lines.
  - `dojo_brc_obsidius`: `twitchy_t`, `twitchy_h`, `twitchy_d`, hits with damage worked out on a shadow (40817) by a
    member or its pet, by the member's role, one per attacker (a pet its own), shadow and game-time ms (a player's
    swing works out two damage parts). They are counted before the shadows' absorb (76164 takes all damage, so none
    lands) and, for melee, before the roll, so misses, dodges and parries count. That bounds the procs that can turn a
    shadow (Twitchy, 76167, turns it on its last attacker), but it is not a strict upper bound on them: several hits by
    one attacker on one shadow in one tick (two DoTs ticking together, a swing and an instant strike, an extra-attack
    burst) count once. A repeat proc in the same tick names the same attacker, so no turn is missed; `veil_max_t`,
    `veil_max_h`, `veil_max_d`, the most Crepuscular Veil (76189, healing taken down) stacks on a member, by role;
    `shadow_melee`, the shadows' landed hits on members, counted as Veil applications and stacks (76190 procs one on
    each); `shadows_engage`, `shadows_t1`, `shadows_t2`, each shadow's victim (in guid order: `t`, `h`, `d`, `-` for
    none or not a member) at the first second one has a victim, and at the first second 6 s or more after each
    Transformation; `none` when not read, or read with no live shadow in reach.
  - `dojo_brc_karsh`: `heatwave_hits` and `heatwave_nontank`, Heat Wave (75851) hits on members and on those not the
    tank; `reheat_stacks`, the Superheated (75846) stack each reheat reached, a reheat ending when no stack comes for 2
    s (`none` without one). Round 3 (registered 2026-12-24, before its run) adds `cleave_nontank`, his Cleave (15284)
    hits on members not the tank. Since 2026-12-31 `armour_ended_ms`, when his armour ran out, in ms from his engage,
    and `cold_ms`, how long he then had none (to the end of the fight where it wasn't heated again), two lists in the
    same order, `none` if it never did. The tries' report (`realm diag`) tells each time with whom he was on by the
    state lines. No bar reads them.

Round 3's diagnosis (registered 2026-12-24, before any run) adds lines on how each pull went, for every boss. No gate
reads them, and they change nothing the bots do. A run from the entrance differs only by them. Their fields and exact text
are in `modules/mod-dojo/tests/fixtures/brc_diag_lines.jsonl`, with the meaning of each in `src/Lib/DojoBrc.h`:
- `dojo_brc_stage`, once, only when the first member arrives within 10 yd of one of dungeon-clear's later starts
  (`brc-corla`, `brc-karsh`, `brc-beauty`, `brc-obsidius`): `from`. The observer then marks the bosses before that start
  as done and puts Raz where he stands by then, so a boss's own fight can be tried without the way there. The bosses it
  marks give no fight line and no kill here; mod-leeroy still logs a `brc_encounter ... event=done` for each, in staged
  runs only, which is no kill either. The place alone decides: a party that left an instance and comes back in within
  10 yd of a later start would be staged as well, which no test run does.
- `dojo_brc_state`, the pull as it stands: at the engage, every 5 s, each second of a Skullcracker, as it lands, and at
  the end (`at=engage|tick|cast|blow|end`). `boss_pct`; `trash`, the living trash in the fight as `entry:count`; and
  `m`, each member as guid/role/health %/mana %/yards from the boss/z/rooted/target (`boss`, `chain`, `none`, or
  the entry of any other mob, where a log from before 2026-12-25 says `trash`), parted by `;`. A dead member
  shows 0 health; `na` stands for no mana, or for a boss that is gone or lies dead
  without his encounter being done (all five despawn when they evade). Yards read `invalid` when no boss is there to
  measure from: on most wipes' `at=end` line, for every member. Since 2026-12-25 `xy` gives each member's place as x/y,
  in the order of `m`; it is a field of its own because a reader from before it wants eight parts in `m`. Corla's lines
  also have `zealots`, those she summoned (two, on heroic three), as guid/entry/health %/x/y/stacks (50284 kneels, 39987
  has evolved; the stacks are of its own Evolution). They leave with her, so her
  `at=end` line shows them as last read while she fought. Karsh's lines since 2026-12-31 have `victim`, whom he attacks: a
  member's guid, `other/` and the entry of a pet or guardian (24207 is a ghoul of the Army of the Dead) or `none`.
- `dojo_brc_unbeamed` (2026-12-25), one for each stretch over 15 s in which nobody stood in a zealot's beam: `zealot`,
  `x` and `y`, where it kneels (its post is 3 yd before it), and `from_ms` and `to_ms`, the first and the last of its
  own stacks from her engage. `ended` says how: `taken` (somebody stepped into the beam), `evolved` or `died` (the
  zealot did) or `over` (her fight). It is written once the beam is empty again, or at her pull's end; that is read up
  to a second late, so a beam taken in the last two seconds reads `over`. That the line is there means over 15 s:
  don't filter on `to_ms - from_ms`, since `from_ms` counts from the reading that saw her engage, up to a second late
  (an opening stretch of 15.4 s can read 0 to 14900). A hitch of the server of a second or more also reads `taken`,
  with nobody in the beam. It has no
  `boss=` field, for the same reason as the chain window's lines below.
- `dojo_brc_roar` (2026-12-30, before any build with it), one for each Terrifying Roar (76028) of Beauty's, as it goes
  off: `ms` from her engage, by the clock of her `dojo_brc_state` lines, and `tank` and `heal`, whether her fear was on
  that member then (`na` when it is dead or not there). A roar that nobody was feared by has its line too. The fear
  lasts 4 s, less when it is dispelled, which the line doesn't tell. It has no `boss=` field, as the line above, but
  it is written in her pull alone, so the judge takes it as a sign that the run got to her.
- `dojo_brc_window` (2026-12-25, before any build with it), every 500 ms while one of Rom'ogg's chains is up or The
  Skullcracker is being cast: `ms` from his engage, `chains` up, `casting`, `camp_yd`, how far dungeon-clear's tank is
  from the camp it set last (3D; `na` when it is dead or has none), and `m`, each living member as
  guid/role/yards/x/y/z/rooted/moving/motion/casting/spell/on/ago, parted by `;`. The yards are 3D from him, `motion` is
  the core's movement type, `casting` the spell it is casting or channelling right now (0 for none; a bolt in flight
  isn't one), `spell` the member's last cast that went off and was no trigger of another, `on` what it went at
  (`none`, `self`, `member`, `boss`, `chain`, `trash`; `none` is a spot on the ground or no target) and `ago` how many
  ms ago; `0/none/-1` when none was seen.
- `dojo_brc_spill` (the same date), one per chain at his pull's end, after his `dojo_brc_romogg` line: the damage that
  went into him while that chain was up, as it landed. `chain` is the chain line's number, `ms` how long it was up, then
  `total`, `early`, what of it fell into the chain's first 2 s, in which hardly anyone can have turned yet, `pets`, and
  `by`, each source as guid/role/entry/blow/damage/early, most first. The guid and the role are the member's, `entry`
  its pet's, guardian's or totem's, 0 for the member itself. `blow` is as in `dojo_brc_death`: `none` where no hook
  named it, as for a damage shield or a split hit. It is written with nothing
  in it as well (`by=none`). What went in while two chains were up is in both their lines, so they must not be added up.
  Neither line has a `boss=` field: `brc_diag.py` takes a line with one for his fight's own.
- `dojo_brc_trash`, a trash mob joining the pull or dying in it: `event`, `entry`, `spawn` and `reason`, the first that
  holds of `fighting` (before the boss did), `call_for_help`, `hit` (a member's damage started it) and `unknown`.
- `dojo_brc_end`, a pull's last line: `result=kill|wipe|reset|lost|unknown` (`reset`: the boss left the fight with
  members alive; `lost`: the party left), the boss's last health in the fight, the members `alive`, and `raz`, his area
  as the pull began. Once a reading has found the whole party dead, the pull is a `wipe` with `alive=0` and the boss's
  health at that reading, whoever stands up later; if the encounter stays on until the party has left, `ms` ends there
  too. The Throne's and the Vortex Pinnacle's end lines do the same. The stimuli's gates ask for one of each pull that a
  stimulus makes ("The stimuli" below); every other bar reads it only as a trace of how far a run got.
- `dojo_brc_follow`, each second of the console's `dojo brcfollow start <x> <y> <z> <past x>`, Karsh's follower check:
  once the tank stands west of `past x`, one living damage dealer, a playerbot, is set down at the spot, once. Its
  clock starts when it stands there. `result` is `pass` within 10 yd of the tank past the landing, `teleported` after
  a second in which it moved over 15 yd, `late` after 60 s, `died` (it or the tank died, or either left the instance),
  or `walking`. The check belongs to the first party it finds alone in the map, and ends with `party_gone` if that
  party leaves before the member stands there. `dojo brcfollow stop` ends it at any time (`stopped`), so that no later
  run starts with it armed; `dojo brcfollow status` answers its state and why it failed.

A run recorded before these lines and fields existed judges differently today, never better: over the last two full set
runs, some bars that passed or failed then give `no data` now, for want of fields they never wrote.

Reach is the blow's own rule: 3D, centre to centre, no combat reach (the core's area check for a creature caster). The
bots' danger zone is playerbots' `SKULLCRACKER_SAFE`, 13 yd 2D since 0109 (`Dojo::Brc::BotDangerYards`, which
`test_brc_ids.py` keeps equal to the newest strategy patch that sets it), so `run_bots` and `stuck_bots` compare with
`in_danger`, not with `in_reach`. It has moved twice, so the three counts of two runs compare only at the same zone; the
diagnosis's report shows it for each try and says so when two tries differ. The `dojo_brc_skull` and
`dojo_brc_romogg` lines carry it as `danger_yd=13`; without that field they counted to 17 yd (round 2 on, PM ruling
2026-12-23) or to 16 (rounds 0 and 1). Both moves were registered before any run with them.
Each escape search's own line, `brc_escape_search`, is playerbots' and lands in each session's retained
`Playerbots.log`, with its `instance`, `bot`, `cast`, `tried`, `valid` and `ms`, and since 0109 why the others were
refused (`no_path`, `lava`, `level`, `short`), how far from him the bot stood (`from_yd`), the spot it chose (`to`,
`to_yd` from him), the way there and its part in the blast (`way_yd`, `blast_yd`; -1 with no way), whether that is
another way than the shortest (`changed`) and what the shortest would have cost (`shortest_blast_yd`). Its `ms=` is
read before any live release: from round 2's lines, the 99th percentile per search must be 10 ms or less and each cast's
total (the lines sharing an `instance` and a `cast`) 30 ms or less. Past either, a cap on path calls per cast goes in
first (a release check, not a gate bar).

What his Call for Help does is kept for the pull that ends next, and its cast begun starts that pull's clock. Its edges:

- `helpers_fighting` is a snapshot as the cast begins: an ally the core's own assistance pulls in during the 1.5 s cast
  counts as a Call for Help join. The snapshot searches 18 yd plus both combat reaches; the spell reaches 18 yd, 3D,
  centre to centre. Only allies it hit count, so the wider search changes nothing.
- If he evades and engages again before the tick sees the wipe, the second Call for Help lands in the old pull's line
  and leaves its clock alone.
- A Call for Help from a pull the boss watch ignored (`DojoDungeon.h`: a pull it never saw engage) lands in the next
  pull, which also takes the last such cast's clock.

### Blackrock Caverns gate: the stimuli

`realm --layout <layout> brc-stim` runs the gate's in-world stimuli S1-S4 (G8, G9 and C8) on the OfflineAcceptance
build with mod-leeroy off: its Blackrock Caverns scripts are registered whatever `Leeroy.Enable` says, and the human
fixture, Dojomaster at level 80, goes in alone. It refuses the `brc-foundation-stim` overlay or a rendered
`mod_leeroy.conf` that leaves mod-leeroy on, and a running world. Before the fixture or a boot it refuses a dojo world
without the dungeon's content: each `--sql-out` file of the table's slugs (`blackrock-caverns`,
`blackrock-caverns-creatures`) under `<data>/sql/`, readable, with every row it names in the dojo world (`sql-load`
them first); Throne of the Tides and the Temple of the Jade Serpent refuse the same with theirs. The Temple also
refuses without its spell layer (`jade-serpent-spells.sql`, every `spell_dbc` row of it in the dojo world; its other
DBC tables' positional rows are passed over) and when its creatures file holds other than the 10 Bottom volley triggers
(npc 56542 on map 960) that Mari's stand counts on. Each dungeon's table also names the spells its judge or observer
counts as hits (`Dungeon.hits`): one that does no damage of its own in the dojo world refuses the run, since a bar that
counts it would read no hits and pass, and so does a table that names none (`()` says that nothing is counted). The sets
refuse the same before their first boot (`Sets.hits`), and so do the readings of `brc-live`. A spell is
read from those files, their `UPDATE`s applied, laid over the world's own `Spell.dbc` (`<assets>/dbc/`) as the core lays
them: a column a row leaves out keeps the original's value. A `Spell.dbc` that is missing or not a whole 3.3.5a one
refuses the run too, and so does a spell read from it that has a row of the core's own in the world's `spell_dbc`. The
report's `hits` names the file each spell was read from. It restores or
prepares the synthetic checkpoint
(the whole characters schema, so a run that died between restart-prep and restart leaves nothing behind), boots the
world and runs each stimulus through the native `dojo brc start <stimulus> <token> [boss | instance]`, polling
`dojo brc status` (one `dojo-brc {json}` line: `stimulus`, `token`, `state`, `failure`, `notes`, `lines`, `facts`,
`elapsed_ms`, `cleanup`) to `done`: `wipe`, `quickkill` for each of `romogg`, `corla`, `karsh`, `beauty` and
`obsidius`, `puppy`, then `restart-prep`. It stops and boots the world again and runs `restart <instance>`, the
instance restart-prep reported in `facts.instance` (a restart-prep that failed is never restarted into: its cleanup
unbound the fixture). Before each boot the live realm must read 0 players (`presence.owner_offline`, as the A/B
wrappers ask); a player there refuses the run before any change, or stops it before the second boot. Each stimulus
enters a fresh normal instance through map 645's entrance area trigger (`brc_entrance_missing` without one; any old
bind on map 645 is dropped first, noted `unbound_old_instance`) and ends with the fixture home on map 0 and unbound,
except restart-prep, which logs him out where he stands; a fixture not home in 30 s is the stimulus's failure
`home_unfinished`. A failure inside a stimulus is kept and the next one runs; a refused start, a lost token, a stimulus
past 300 s (`dojo brc abort`, then up to 60 s for its cleanup) or an unproved cleanup stops the run.
`brc.stimulus_gates` judges the lines exactly as `judge()` does; the run passes only if G8, G9 and C8 pass, every
stimulus ended clean with no failure (notes do not fail it) and the world stopped. G10 is S5's clear in the sets,
above. Each stimulus's status trace and `report.json` are saved under `<data>/runs/*-brc-stim-*/`, and each session's
native logs in its `before-restart/` and `after-restart/`, kept before the next boot rewrites `Server.log`.

The runner also reads each stimulus's own instance from that log, by the instance that the native reported in `facts`
(`gates.Instance`, `stim.read_instances`; the Throne's, the Jade Serpent's and the Stonecore's stimuli do the same), and
keeps it in the report's `instances` by the stimulus's token:

- **`pulls`**: the instance's first line and the `dojo_<key>_end` line of each boss pull. Each table names the bosses
  that a stimulus pulls, those killed on the way too, and a boss twice where it pulls him twice. A gate judged from a
  stimulus passes only with an end line for each of them, whatever its `result`: a pull of under a second may end as
  `lost`. Without one the observer missed a pull, and that gate has no data; before the build's sets have begun, none
  of them starts ("The stimuli" of the sets; PM, 2026-12-31). So has the gate of a stimulus whose log can't be read
  (`unread` says why: no `Server.log`, no instance in the facts, one that two stimuli of a boot name, or lines that are
  no whole span), one that pulls no boss included. It is never a fail or an error of the run, it hides no fail, and it
  takes no other gate's reading away. The observers count a pull that began before their first reading since #833 and
  #834, so an older build's stimuli have no data here, as has a report from before this reading. The Stonecore's
  observer writes no such line, and its gates ask for none. Blackrock's wipe is asked for only one end of its two. Its
  first pull can't be seen for sure: the fixture dies as soon as Obsidius has engaged, 11 to 39 ms in the six recorded
  runs, and the observer reads once a second. The end that has to be there is that of the second pull, which is played
  out: Obsidius's last one there, with `result=lost`, which only the pull that the party leaves in gets. The first
  pull's may be missing, unless the numbers of the pulls say that it was seen, and every end line there has to be whole.
- **`shows`**: the whole lines that show a count above 0 (rule H): the mech line that closes the instance, Blackrock's
  Rom'ogg lines and the Jade Serpent's and the Stonecore's hit lines. When the sets are judged, they show that a counter
  counts, as a line of the sets would, but only from the stimulus run that the sets are judged with, on the very same
  `source`, and never from a void stimulus. They are never read as a run, a kill or a clear. A line of the stimulus's
  own or of its `pulls` shows one too, but only as a whole line: one glued to the line before it shows nothing. The
  report's `shown_by` names the stimulus and the line. This is the one place where "never above 0 in this build" turns
  into a pass without another run; a count that is 0 there too stays `no data`.

A setup that could not measure its bar ends in a failure and no line, so the judge reads no data, never a fail or a
pass: `DojoBrcStim`'s `PullFailure`, `ReturnFailure`, `HomeFailure`, `PuppyPullFailure` and `KillFailure` make those
calls, and its native tests pin them. Since 2026-12-24 the thing under test going wrong is no such setup
(`FailureWritesLine`): it writes its failing line beside the failure, so the gate fails instead of reading no data. That
is Obsidius missing or not back after S1's wipe, missing after S2's restart, and, after S4's first wipe, Lucky missing,
not home, or not answering the second pull.

A stimulus that ends so twice in a row on one build is not run a third time (PM, 2026-12-30), or a setup fault would be
a way to repeat a stimulus until it passes: `realm <key>-stim` refuses while the last two runs that began the same
stimulus (a quick kill's boss included, and a run's second restart apart from its first) both ended it on a fault with
no line for its gate, and names both. One cut off by a crash or a lost connection has no reading either (`cut off in
<state>`). A stimulus whose runner is killed hard leaves no reading and doesn't count; one ended by Ctrl+C does. A void
stimulus or a run with a `guard-void.json` counts neither way, and other commits are another build. Only a person lets
one more run go, with an `again.json` in the folder of the build's newest stimulus run that names the two runs, the
earlier first (`runs`), the `reason` and who says so (`by`). The next run uses it up, a held one too. The file names one
pair of runs, so when two stimuli are stopped over different pairs, no file serves both: only a build of new commits
does. A run whose `report.json` and `progress.json` are there but can both not be read may hide a fault: nothing starts
over it until a person has cleared it in its `cleared.json`, the same word the sets take (`run`, `reason`, `by`).

A dungeon's table (`stim.Dungeon`) can switch on two options that no dungeon used before the Vortex Pinnacle:

- **`log_tags`**, the words its judge reads lines by. A stimulus's lines are then those of its own boot's kept
  `Server.log` that carry one of them, between the two marks its native writes: `dojo_stim_mark token=<token> at=start`,
  and `at=end` on every way out, an abort and a failed cleanup included. So the instance's own lines stand among the
  stimulus's. Marks that are missing, doubled or out of order, another mark between them, or a line the native reported
  and the log lacks make the stimulus void, and the report carries `logs_error` with the reason and the lines the native
  reported. Logs that can't be read at all do the same for every stimulus not read. Such a report never counts as a
  finished run.
- **A failing line in a stimulus the log voided doesn't count by itself**, because the runner can't tell which of its
  fields rest on the log. A person decides: the report is refused, the lines are printed, and the PM reads them. If the
  line fails by its own fields, the build is held, and only a build of new commits clears it: a later clean run doesn't.
  Until the PM has cleared the run in writing, no set starts ("The stimuli", under the sets).
- **`carry`**, one word of numbers between commas (at most 500 characters) that the prep reports in `facts.carry`. It
  follows the instance in the restart's command. A prep without a sound one is never restarted into.

What the stimuli build on:

- **Wardens.** Obsidius stays immune until his seven wardens are dead: each warden's own SmartAI death row sets data
  on his spawn, and he frees himself when his 60 yd scan finds none alive. The stimulus loads his grid and every
  warden's, then kills each warden (a self-kill runs the death row like any other). The instance keeps no warden
  count, so the facts carry `wardens_spawned`, `wardens_alive_before`, `wardens_killed`, `wardens_alive_after`,
  `obsidius_free_after_unlock` and `raz_area`: a death row that never landed reads as no warden alive with Obsidius
  still not free, not as a silent G8 fail.
- **S1 wipe and S2 restart.** From a spot 35-40 yd from Obsidius that he can reach and no hostile sees, the facts take
  `wardens_alive`, `obsidius_free`, `raz_area` and `attackable` (`_after_wipe` the second time). The fixture steps up
  beside him, 4 yd past both reaches. The server tells him of a fixture that stands still only once, and of one that
  moves each time, so if he hasn't engaged after 1.5 s, the fixture steps 1.5 yd nearer; if he hasn't after 3 s, it
  steps inside his melee range (0.5 yd past both reaches), faces him and swings. The pull waits up to 10 s
  (`first_pull_engaged`, `first_pull_ms`). `first_pull_forced` is written only once that swing put them in combat or he
  engaged after it; without it the reading is proximity's alone. `first_pull_answer` says what he answered: `standing`,
  `step` (that one, or into his melee range before a swing), `press` or `none`. No gate reads it. The wipe kills the
  fixture by Obsidius' hand, waits for him to leave and come back to his post (`obsidius_gone`, `obsidius_back`),
  revives the fixture at the staging spot and pulls again; that second pull's reading is the wipe line. Restart-prep
  kills the wardens and logs the fixture out bound to that instance; after the world restart, `restart` checks that he
  is still bound there, logs him back in where he stood, loads the wardens' grids (one warden stands across a grid line
  from Obsidius) and pulls once. A first wipe pull that never engaged ends `first_pull_failed`, since there is no wipe
  to read after it, and a reset that did not complete in 45 s (Obsidius gone at his evade, back, and in no fight) ends
  `obsidius_not_back` with a failing line, since the second pull would read the first fight; the second pull's and
  restart's readings are lines engaged or not.
  The fixture is healed while it waits to pull. One found dead before its pull was read ends the stimulus as
  `fixture_died by=<entry> spell=<id> at_ms=<ms>` with no line, unless the killer says more: Obsidius himself reads as
  his fight begun (`engaged=1`; before the wipe, as the wipe itself), and one of his wardens (40017), after the wipe or
  the restart and with Obsidius not attackable, then or at this round's reading, as him locked again (both 0). A
  shadow's kill (40817) says nothing: Obsidius brings them into his fight, but nothing brings him into theirs.
  Once he was read with `attackable` false after the wipe or the restart, G8 has failed, and every later ending writes
  the failing line (both 0) beside its failure, a timeout, an abort and a stranger's kill too. Wardens who are back
  after the restart can leave no staging spot at all: `no_stage_spot` then writes that line too if one of them lives
  (`wardens_alive`) or he is dead. Whether he is immune isn't asked there, since the same tick loads him and reads him,
  and he frees himself only a second after he appears. With no warden left it is the setup's fault.
  From the staging spot he is read once the fixture has stood there for 3 s, in the third world tick from then on. His
  second runs only in his map's full passes, every third world tick, so time alone could read him still locked after a
  stall, and G8 would fail for that.
- **S3 quick kill.** Beside the boss, pulled by walking up or, after 3 s, by the boss's own `AttackStart`
  (`forced_pull`). The fixture kills the boss 2 s into the pull (refused past 5 s, `quick_kill_late`), in a tick that
  first puts each of the boss's `PlayerAuras` (mod-leeroy's list) on him, cast by the boss, so none can break, run out
  or move him first and the boss gets no update in between: Corla's 75732 Twilight Evolution charms him, a charmed
  fixture is no enemy of hers, and on her next update she would evade and despawn. `auras` reports each one on him at
  the kill or not, and `charmed` the charm. Beauty's 76628 Lava Drool is a persistent area aura, which `AddAura` cannot
  place, so it lands as in her fight: at the engage one of her puppies (`drool_caster`, `drool_cast_ok`) stands behind
  the fixture facing him and casts it, and its pool (2 yd ahead of the caster, 5 yd across) takes him in at the next
  map update. A boss out of its fight before the kill ends `boss_left_before_kill` and an aura not on him at the kill
  `aura_not_landed`, both with no line; a charmed fixture keeps his line. In the kill's tick he then leaves every pool
  of a persistent area aura a creature cast, since a pool puts its aura back on whoever stands in it (Lava Drool's
  within half a second): G9 counts what the kill leaves on a player standing in no live hazard. He stays if his spot
  is at least each pool's radius plus 5 yd from its centre, else he is moved to the first such spot on the ground and
  in sight on rings about him (`pools_at_kill`, `left_pool`); none ends `no_pool_exit` with no line. 1 s after the
  kill the line counts each of that boss's auras each player in the instance still has; a 76628 still on him then is
  a stuck aura. `pool_alive_at_count` and `in_pool_at_count` say whether a pool still stood then and whether he was in
  one, reported, not judged. `boss_state_after` is the instance's encounter state then.
- **S4 puppy.** Lucky is pulled to a spot 20-40 yd away that the fixture can reach and that no hostile, Lucky
  included, would see (`spot_from_lucky`, `spot_from_beauty`). Registered 2026-12-22, before the next run, after the
  first two real runs faulted in S4 (`pull_spot_not_quiet`, then `lucky_missing`):
  - Beauty summons her puppies when she appears, so the spot waits up to 10 s (`LuckyWaitMs`) for a living Lucky
    within 40 yd of her (`lucky_wait_ms`) and ends `lucky_missing` only after it;
  - the grids about her are loaded first, out to 120 yd (Lucky 40 yd from her, the watchers 80 yd about him), since
    she stands about 50 yd from a grid line;
  - Lucky is a watcher: he wanders 5 yd about his post, and his aggro range plus the 8 yd margin keeps the fixture
    quiet until the pull, which is why the rings reach 40 yd.

  A fixture found dead before the pull was read ends `fixture_died` as above, with no line; from the first pull on, a
  kill by Lucky (40008), whom the stimulus sends, reads as that pull answered. Once Beauty (39700) was seen in, from the
  first pull on, or killed the fixture herself, every ending writes the failing line (`beauty_out=0`) beside its
  failure, a timeout, an abort and a death by anybody too, so that C8's fail never reads as no data. The 10 s after the
  second pull need him alive, or she has nobody to join against: he is healed at each look, and dead before their end,
  by Lucky at the second pull too, he ends `fixture_died`, with a line only if she was in.

  The first pull ends with the fixture killed, Lucky goes home, the fixture
  is revived there and pulls again. Beauty must not join at any time across both pulls and the 10 s after; the line
  counts the pulls Lucky answered (`pull1_answered`, `pull2_answered`). An unanswered first pull ends
  `puppy_pull1_unanswered` with no line; an unanswered second one ends `puppy_pull2_unanswered`, and Lucky not home, out
  of his fight and done evading, within 20 s of the wipe ends `lucky_not_home`, each with its failing line, so a second
  pull never counts the first fight still going. Each pull is Lucky's own `AI()->AttackStart` on the fixture rather than the approved `EngageWithTarget`: for a
  creature it engages through `EngageWithTarget` too, and adds only `CallAssistance`, which the puppies'
  `CREATURE_FLAG_EXTRA_DONT_CALL_ASSISTANCE` blocks, so the reading is the same. A fixture already in combat at the
  spot before the first pull ends `pull_spot_not_quiet`, and its facts say why (2026-12-22, after the first real run
  ended there):
  - `engaged` lists every creature in his combat references, nearest first, each as `entry`, `guid`, `distance`
    (centre to centre in 3D, as the spot's check measures), `aggro` (its aggro range against him), `in_los` and
    `watcher` (whether the spot was chosen against it);
  - `engaged_refs` counts every combat reference, so a combat flag with nobody listed shows as such.

### The Blackrock Caverns diagnosis

`realm --layout <layout> diag` plays a few tries at each Blackrock Caverns boss and writes down what happened. It is a
diagnosis and never a gate: both reports say so on their first line, and no judge reads its folder. It runs on a
stopped realm behind the sets' own checks (`dungeon-gate`, mod-leeroy off, the same `--sql-out` files), every party at
level 82, ilvl 245, epic, one at a time. `--at-once` takes only 1: the bots' plan reports name no instance, so with two
parties nobody could tell whose they are. Code: `realm/brc_diag.py`.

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

The machine's guard may pause the world under a try. It writes `guard-void.json` in the run's folder first, which is read
as for the sets (above), and such a try is void: no kill, no loss, no fault. The report lists it with its reason, and
its seed runs again; after three paused tries of one seed the session stops for a person. If the file can't be used, or
only an older guard's notes tell of a pause, nothing is decided and no plan starts until it is mended.

A world that ends by itself stops the diagnosis, as it stops the sets (above), whenever nobody of ours stopped it: under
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

### The Blackrock Caverns rounds

`realm --layout <layout> brc-rounds --plan <plan>` plays the registered rounds on a new build, before its sets (PM,
2026-12-25). It is no gate either. It runs behind the diagnosis' checks and reads a try by the diagnosis' rules (above).
Which seeds run and when a round is over stand in one table (`PLANS` in `realm/brc_rounds.py`), so neither can be typed.
Only the plan's name is, and every new start needs it, so that no old plan starts by itself. A resume takes it from the
folder (`plan` in its `state.json`; one without it is `r4`), and another one typed with it is refused.

`r4`, for the first build:

| Round | Start | Seeds | Ends after | Answer |
|---|---|---|---|---|
| `romogg-readings` | the entrance, to Rom'ogg's first pull | 1-5 | all five | none |
| `romogg` | the same | 32-41 | all ten | 8 wins or more: the sets may start; 4 to 7: improve first; 3 or fewer: question the approach |
| `corla` | `brc-corla` | 1-5 | three wins or three losses | which of the two |
| `beauty` | `brc-beauty` | 42-46 | three wins or three losses | which of the two |
| `full` | the entrance, to the end | 47 | one run | none |

`r5`, for the next build, after two repairs (PM, 2026-12-31). No answer of `r4` carries over to it:

| Round | Start | Seeds | Ends after | Answer |
|---|---|---|---|---|
| `romogg-again` | the entrance, to Rom'ogg's first pull | 48-52 | all five | 4 or 5 wins: the sets may start; 3: the next round; 2 or fewer: stop, to the PM |
| `romogg-more` | the same | 53-57 | all five | 8 wins or more of the ten: the sets may start; else to the PM |
| `corla-again` | `brc-corla` | 77-81 | three wins or three losses | which of the two |
| `beauty-again` | `brc-beauty` | 72-76 | three wins or three losses | which of the two |
| `full-again` | the entrance, to the end | 58 | one run | none |

`r5-rows`, for `r5`'s build once its world has other rows (PM, 2026-12-31): seven in `spell_custom_attr`, by which a mark
that several casters stack on one member counts for all of them. They change Obsidius most, whose shadows' Crepuscular
Veil is such a mark:

| Round | Start | Seeds | Ends after | Answer |
|---|---|---|---|---|
| `obsidius-rows` | `brc-obsidius` | 82-86 | all five | 4 or 5 wins: the full run; 3 or fewer: stop, to the PM |
| `full-rows` | the entrance, to the end | 59 | one run | none |

`full-rows` plays only where the five before it say so. The plan starts only once `r5` is over: the newest folder of `r5`
on the build is settled and finished, none of its rounds is left (`romogg-more` too, where it is due) or could still
become due by a ruling, and the world's rows are others than that folder's. It doesn't ask what `r5`'s rounds said, and a
resume doesn't ask for `r5` again. `r5` can't be resumed on the new rows, so everything of it has to be played before
they are loaded.

`romogg-more` plays only where the five before it are settled at exactly 3 wins. Then all five have to be won. With any
other number, or a try among them that is open, disturbed or not played, it is "not needed", never "not played to the
end", and the report says why. The rulings count as they are when the folder is read: one that turns 4 wins into 3 makes
the round due after all, and `--resume` plays it. If the round has run and a later ruling takes its reason away, the
first line says "no" and leaves it to the PM. Else a changed ruling could lift what the round showed.

The report's first line says whether the sets may start, for the folder's own plan. "Yes" needs every round of it played
that is due, the wins that its table asks for, no early stop, no try that waits for a person, no server that went down or
hung under a try, and a full run that cleared the dungeon as a set counts it, so within 2700 s, though the runner lets it
go on for an hour. "No" names everything that is missing (PM, 2026-12-30):

- a try that waits for a ruling, in Rom'ogg's readings too;
- a crash or a hang under a try goes to the PM, also after the try was ruled or its boss has won his round;
- a full run that is lost or has no usable result goes to the PM, wherever it was lost: Karsh has no round of his own in
  any plan and Obsidius only in `r5-rows`, so without a clear nobody has seen them on the build.

The readers skip a line that is glued to other text as if it had never been written, and one that was cut off may lack a
count. So a try with such a line in its run waits for a person, won or lost, and a full run with one has no usable result.
The diagnosis itself doesn't look for them.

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
- **Pulls given up at Rom'ogg.** The report counts them for each of his tries, from dungeon-clear's log, and says whether
  he was named after one: the tank's own first contact with him, nobody fighting yet, no pull of the tank's under way,
  mobs left in his room, the room not given up. If he came while others fought already, or into a pull, that is noted and
  proves nothing. The first line names each such seed for the PM; the answer about the sets doesn't change.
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
  2026-12-30), or a changed setting would be a way to repeat lost tries. Known: with another binary a resume's own reason
  passes for this one where it says "worldserver". Seeds of a build of other commits are free.
- **The full run** is played as a set's run is. The sets' own judge reads it, with the boot log of its session, and the
  report says for each bar whether there was something to read, never what the bar says. The counts in those lines are of
  the one run taken as often as a set has runs. A setup that failed, gear that is wrong or that nobody can read, wrong
  rest settings, a crash or a hang, a missing record, encounter lines that can't be read, a torn line, or a record that
  counts other bosses than the lines is "no usable result", whether the run was won or lost. The run doesn't start again
  by itself, and no ruling changes it. A script's error in it, or anything else to look at, is named in the first line
  and doesn't keep the sets from starting.

`--only <round>` plays only the rounds named, all of the one plan. The answer needs all of them in one folder, so the
rest is played by a resume there. The folder is `<data>/runs/<stamp>-brc-rounds-<id>` with `rounds-report.txt` and
`rounds-report.json`; its name and kind are neither the sets' nor a stimulus's, so `realm sets` never takes the full run
for one of its own.

### The Blackrock Caverns control runs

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
  values listed there. Every start writes what it gave, nothing too, before the world runs, and then the world's PID with
  it: into `worldserver.settings.json` beside the PID record and into `worldserver-<start>.settings.json` beside that
  world's output. The sets, the diagnosis, the rounds, the readings, the stimuli, the Strand and the acceptances that join
  a world refuse a running one that was started with any, and one of which nobody knows: without that note, or with the
  note of another PID than the record's. A restart of the world clears both.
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
- **A try that shows nothing** is followed by the next seed, three at most; then the report says "to the PM". One that the
  machine's guard held runs again with its own seed.
- `--only`, `--resume <dir> --reason "..."` and `--report <dir>` work as for the rounds. One call starts one world. A
  build has one folder of control runs, and the same commits under another binary or configuration need a `--reason`.
  The exit code is 0 only if everything asked for is shown.

`realm sets --dungeon brc --judge <run> --shown-by <dir>` hands the judge the lines of such a folder, or of one of the
rounds; the option can be repeated. It can only turn "never above 0 in this build" into shown: no line of a named run
makes a bar fail or counts for anything else. The folder has to be of the run's own commits, worldserver and world's
rows. A run that the guard held, one without a result of its own, one with a line or a record that can't be read, a
control run without the proof above, and a log that isn't the one its runner kept give nothing. The report (`shown_by`) and the
printed lines name each folder with its worldserver's and its logs' hashes, each counter with its value and the run it is
from, and everything that gave nothing, with the reason. A folder that can't be read, that isn't settled or that is of
another kind is refused, and the old report stays. Other dungeons' judges take the option once their own change adds it
(`sets.Sets.shown_by`; their judges already take such lines, as `named`, from the stimuli).
