# A/B runs

Two sides of one build that differ in a switch, run in pairs in the dojo, each run in a fresh world. They say whether
the switch may stay on.

| `realm --layout <layout> ...` | What it judges |
|---|---|
| `humanizer-ab --case <case> [--pairs N]` | [the humanizer](#the-humanizer) against none |
| `humanizer-ab --flip profiles --case <case> [--pairs 5]` | [the skill profiles](#the-skill-profiles) against the humanizer alone |
| `deathwhisper-ab --pairs N` | [Deathwhisper spacing and stop-casts](#the-deathwhisper-ab) against none |

The cases of `humanizer-ab` are `toc-slime-pools`, `poison-cross`, `poison-clouds` and `poison-follow`.

**How to read a result.** Only `keep` exits 0. `kill` and `hold` are judgements on the switch; `invalid`,
`not_exercised` and `control_failed` say that the runs can't judge it. The report is `report.json` in the run's folder,
with plumbing and behaviour problems apart; its notes name what never acted.

## The humanizer

`humanizer-ab` is the acceptance receipt for mod-leeroy's humanizer (`Leeroy.Humanizer.*`). It runs the case in pairs on
one candidate build and one fixture checkpoint, with a fresh world for every run:

| Side | `Leeroy.Humanizer.*` in the dojo's runtime `mod_leeroy.conf` |
|---|---|
| control | `Enable = 0`, `Measure = 1` (the minute's counters still run), `Space`/`Delay`/`Facing` = 1 |
| treatment | `Enable = 1`, the rest as the control |

- **The flip.** The switches are written while the realm is stopped, before the run boots its world; `.reload config`
  has nothing to flip, since no world outlives a run. Every `humanizer_minute` line reports the switch it ran with
  (`on=`), and the judge requires it to be the side's. The previous values come back when the A/B ends.
- **Same fixtures, independent pairs.** Every run restores the same checkpoint, so the same characters (the judge
  requires one checkpoint hash and one candidate across all runs). Each member's humanizer stream is seeded from its
  guid and `Leeroy.Humanizer.SeedSalt` (dojo-only; 0, the default and live's, keeps today's stream): the A/B stages one
  random non-zero salt per pair, the same on both arms, so a pair's sides start from the same seeds and no two pairs
  replay the same draws. The receipt lists each pair's salt (`salts`, and each run's `seed_salt`), and every config load
  logs `humanizer_seed salt=`, so each run's log says the salt its world ran with. The dojo's `mod_leeroy.conf` must
  carry the key (a candidate's `.dist` from before it is refused).
- **Order.** Pair 1 runs the control first, pair 2 the treatment first, and so on, so drift over the window does not
  land on one side. Three pairs is the minimum; fewer is a sample, never a receipt. A run the realm did not stop from
  ends the A/B.
- **The runs.** `toc-slime-pools` is `offline-acceptance --target toc-slime-pools` (the mechanic responder on, both
  sides); `poison-cross`, `poison-clouds` and `poison-follow` are one `poison-acceptance` run of `cross`, `clouds` and
  `follow`. Each also samples pmon from the start command to
  the end of the run (`pmon_total.json` in the run's folder).

The judge reads each run's own receipts:
- **Hits:** for slime, `slime.hits` over the member-minutes with a live pool (a cast within 1.5 s) while the job ran,
  from the run's trace. For poison, the larger of the native and `living_poison_minute` hit counts, over 9 members ×
  `observe_ms`.
- **Deaths:** slime falls (alive to dead) of slots 1-10 while the job was active; the poison fixture's `deaths`.
- **pmon:** the `PlayerbotAI::UpdateAIInternal` rows' time over their count: microseconds per bot AI update.
- **World-thread time:** `humanizer_minute`'s `world_us` (the humanizer's own 4 Hz pass and the hazard and mechanic
  jobs' held-cast scans, timed natively), summed over the run and spread over pmon's count of bot AI updates.
- **`humanizer_minute`:** from the run's `Server.log`, summed.

| Kill (any) | Line |
|---|---|
| hits | treatment hits per member-minute above `max(1.5 × control, control + 0.1)`: +50%, with a floor for a zero baseline |
| deaths | any death on the treatment side (a control death is a note: its baseline is not clean) |
| cost | treatment minus control above 20 µs per bot AI update on average, and dearer in every pair (a mean over 20 µs that the pairs disagree on is a miss: a whole update costs hundreds of µs and moves by more than 20 between runs) |
| world cost | the treatment's `world_us` over its bots' AI updates above 20 µs, pooled over the pairs (one pair over with the pool under is a miss); a run with no `world_us` or update count is plumbing |

| Keep (all measured) | Target |
|---|---|
| hits | within +20% of control |
| `within1`, `exact` | both shares fall; `exact` under 2% |
| herd | `(herd_milli / 1000 / starts) / (starts / defined)` at most 1.5 |
| facing | `facing_turns / standing` rises, to 10-18% (his 14.5%) |
| the case's own outcome | every treatment run meets it: poison, the party walked the lanes to their end and every living member got there within 45 s of the leader; slime, the gate was reached (an entry, an escape, 3 s all outside), unless a late or unknown hit stopped the run. A control that misses it is a note |

The decision is `invalid` (plumbing: incomplete pairs, a run error, a different candidate or checkpoint, a line with the
wrong switch, a knob off, an invalid switch, a torn line, missing receipts or pmon), else `kill`, else `keep` when every
measured target is met, else `hold`. Only `keep` exits 0. The report (`runs/<stamp>-humanizer-ab-<case>-<id>/
report.json`) keeps plumbing and behaviour problems apart, with each side's pooled and per-run numbers. Its notes name
each knob that never acted in the treatment (from the line's own counters), so a receipt says which knobs it covers.
Before each boot it reads the live realm's players as `deathwhisper-ab` does (`realm/presence.py`: none while no live
worldserver.exe runs, else the live install's own `scripts/ac-soap.py "server info"`): a player stops the A/B there
(conf restored, `not_exercised` on the complete pairs, note "stopped: owner online"); no answer is asked again every 60
s for 15 minutes. pmon sees only the work inside the bots' AI updates; the humanizer's world-tick pass and the hazard
and mechanic jobs' held-cast scans are timed natively instead (`world_us`) and judged by the world cost line. The
minutes span the whole run while pmon's sample spans the job, so that figure errs high.

### The clouds case's own lines

`--case poison-clouds` runs [the clouds case](living-poison.md#the-clouds-case). The humanizer's purpose there is a
human-paced reaction, so the treatment takes more hits than the superhuman control by design, and the enable flip is
judged on an absolute human band instead of the A/B's hits lines (PM ruling, 2026-12-12). All five must hold for a keep:
- **No death** in the treatment (the shared line; a control death makes the decision `control_failed`).
- **Reaction.** The members' median reaction, from a cloud's poison to their first move out of it, at most 1250 ms (his
  own measured dodge, cue to first movement, median 1.02 s, plus 0.25 s), and their p90 at most 2000 ms; an exposure
  begun still that never moved out counts at 7000 ms, and one begun already moving out is not timed. If any run's mean
  world tick is over 100 ms, the move is too coarse to read, so the band reads the exit less the walk to the edge and
  the receipt says it is an estimate. Fewer than 30 reactions in the treatment is a miss (29 holds, 30 can keep).
- **Exit.** The treatment's median exit (first step out) at most the control's plus 1250 ms, the tolerance for one human
  reaction, so a delay that holds the exit itself cannot hide behind an early move. Time inside stays a readout.
- **Hits budget.** Poison 28241 hits per member-minute at most 2.0 x the control's (floor control + 0.1). The cloud
  ticks once a second from a second after its aura: the control steps out in about 0.85 s and takes the first tick
  perhaps a third of the time. The budget dates from the first urgent delay, which ran its whole draw (mean 0.50 s, at
  most 1 s) from first sight on top of that latency, moving a free member to about 1.35 s (the first tick about nine
  times in ten, about 1.7x with casters waiting out their casts in both arms), so a hits kill under 2.0x would only
  restate the designed delay. The draw now runs from the cloud's onset and waits only what the latency has not spent:
  on 2026-12-15 (3 pairs) the treatment's median first move was 0.67 s against the control's 0.38 s (p90 1.25 s
  against 0.90 s), with fewer hits than the control.
- **World cost.** The world-thread line unchanged.

Then the order. The absolute kills come first and stand whatever else holds: a treatment death, the cost lines and the
reaction band. Next a control run that failed its own case (a death, or members staying in over 2% of its exposures)
makes the decision `control_failed`, since nothing is judged against a dirty baseline: the relative kills (hits, exit)
that compare against it are set aside, named in a note. Then the relative kills; then EVERY treatment run must have
waited at least 30 urgent delays (its own minute lines) with at least 8 members a cloud began with inside it, else
`not_exercised`. Neither gate is ever a keep. The receipt shows each side's reaction (n, mean, median, p90, and which
reading) beside his 1.02 s, both readings apart, its exits and the exit line, the share of exposures begun moving out
(flagged when the sides differ by over 20 points, since the reactions are then timed over different exposures), each
run's world tick, walks back in per exposure, time inside per exposure, the treatment's realized urgent delay and the
fight's covariates; the stacking, herd and facing targets are reported, not judged (a fight under clouds is not his
walk). If the band kills, the first lever is the smaller urgent class (tau 0.08, mu 0.25).

### What each case can show

- **`toc-slime-pools`** is the primary hit test (the pools tick, so a slow exit costs hits). An offline raid's members
  are fenced from the humanizer's world pass (`busy:training_owner`), as they are live, so only H1 spacing and the H2
  urgent delay on mechanic moves act. Its control logs no `humanizer_minute` at all, and the stacking, herd and facing
  targets are not measured. A treatment that logs no line never answered a mechanic move: plumbing.
- **`poison-cross`** has the owner online (`Leeroy.HumanGuid`), so the world pass samples his party on both sides and
  the stacking targets are measured. Its control has no hits (Living Poison), so the floor sets its line. Living
  Poison walks, so an exit from it sets out at once, without the urgent delay; H1 on hazard exits and H3 facing act.
  The H2 follow delay cannot act there (see [the follow case](living-poison.md#the-follow-case)): its notes say so.
- **`poison-follow`** is the follow case: the owner walks his addN party a leg at a time, away from every hazard, so
  the H2 follow delay acts on stock follow under him. Its lines were pre-registered by the PM. Every start is timed
  from the member's own fall-behind to its first move (a never-moved one at its hold to the leg's close). A start
  carried over from the last leg is never timed: it is out of the timed starts, K2 and the keep median, and its outcome
  counts in K3. A start already seated, drinking, casting or channelling when it fell behind is set aside from K2 on
  both sides; one that turned busy only inside its hold (a conjure or a drink begun while held) stays in K2, since the
  hold opened that standing window. Busy starts (at the fall-behind and in the hold, apart), carried starts, the casts
  begun inside a hold and the set-out timing are reported per side.

  | poison-follow | Line | |---|---| | `not_exercised` | unless every treatment run drew at least 30 follow delays and
  timed at least 30 starts from fall-behind over at least 8 members, and the pairs ran on distinct salts (both arms
  staged the same one and each run's log states it); never a keep | | K1 (kill) | the mean follow draw, pooled over the
  treatment, outside 1250-1750 ms, judged over at least 100 draws; fewer is a miss | | K2 (kill) | more than 1% of the
  treatment's moved starts not busy when they fell behind (busy only inside the hold counts) more than 4000 ms + the
  control's p90 over the same kind of starts + that member's AI update (100 + guid % 201 ms) + one world tick after
  their own fall-behind: a hold that outlives its draw (a never-moved start has no first move: it is K3's) | | K3 (kill)
  | the treatment's never-moved share over the control's by more than 1 percentage point (arrived legs out on both
  sides, busy and carried starts in) | | K4 (kill) | the shared hits, deaths and cost lines | | keep | the median shift
  from fall-behind, treatment minus control, within 800-1600 ms; under 800 is a miss, over 1600 a kill |

  The order: absolute kills (K4, K1); then pairs not on distinct salts, `not_exercised` before K2, K3 or the shift can
  decide (their counts carry replayed draws; a kill they would have made is named in a note, even when K1 or K4 kills);
  then the relative kills (K2, K3, a shift over the band); then the other `not_exercised` floors; then `hold` or `keep`.
  There is no control gate, since K3 is relative to the control. Receipts from before the fix (no fall-behind) leave K2,
  K3 and the keep shift unread, a miss, and are `not_exercised`. Stacking, herd and facing are reported, not judged.
- **`poison-clouds`** is the urgent case: a static zone under every member of the owner's party, so the H2 urgent delay
  on the hazard exit acts, with every stock combat strategy on. Both sides sample the party.

Neither case uses `DojoHazardOwner`: the poison hall's party is the real owner's group, and offline members are fenced.
Only `raid-acceptance --scenario poison` (one bot) sets it, on its candidate side only.

## The skill profiles

`humanizer-ab --flip profiles` judges
mod-leeroy's skill profiles (`Leeroy.Humanizer.Profiles`) instead of the humanizer itself. Both sides run the
humanizer (`Enable`, `Space`, `Delay`, `Facing`, `Measure` = 1, `ProfileSpread = 1`); the control has `Profiles = 0`,
the treatment `Profiles = 1`, and each pair its own seed salt (`Leeroy.Humanizer.SeedSalt`, staged on both arms as in
every case above). The candidate's runtime conf must carry the three keys (re-provision from its `.dist`), and every
`humanizer_minute` line must say `on=1` and the side's `profiles=` (a line without `profiles=` is a candidate without
profiles: plumbing), as must every `humanizer_member` line.

- **The spread.** Each run's `humanizer_member` lines are summed per guid. Members with 5 or more follow delays count,
  and the spread needs 8 of them. Its ratio is the between-member sd of their mean delay over the within-member sd,
  with the sampling noise taken out (one-way random-effects ANOVA, `spread`): at a raid's 20 draws a member the
  members' means differ by chance by about a quarter of the within sd, the whole keep line, so the uncorrected ratio
  (reported as `raw_ratio`) passes on noise alone. Means stand in for medians: a profile scales a member's whole draw.
- **Beyond chance** (`spread_decision`). A ratio at the line is not enough: at 8 members of 5 draws noise alone reaches
  0.25 a quarter of the time. The members' means must also lie apart beyond chance (the one-way ANOVA F test, p < 0.05),
  and further apart than in the control beyond chance (`paired_spread`: the sides run the same guids, so each member's
  treatment mean is set against its own control mean; without a profile effect the differences are noise alone, whatever
  spread the humanizer's own member offsets give both sides). A seeded simulation (`SpreadDecisionTest`) keeps
  noise-only members in at most 2% of trials at 8x5, 10x10, 10x20 and 24x20, and members that differ only by those
  offsets in at most 2.2%; a real profile spread keeps in 87% at 24 members x 3 pairs of 20 draws.
- **Independent pairs** (`spread_basis`). Every run restores the same guids, so without a salt of its own each pair
  would repeat the same streams, and summing the pairs would count the same draws again. When the pairs ran on
  distinct salts (both arms staged the pair's salt, each run's `humanizer_seed salt=` states exactly it, and no two
  pairs share one, the check poison-follow gates on) and no member drew exactly the same delays in every run of a
  side, the basis is `pooled`: a side's members are summed over its runs and tested once. Otherwise (a world that
  states no salt, one salt for all pairs, or identical draws) it is `per pair`: each pair is tested alone and a
  majority of the pairs that can be tested must pass, so a repeated sample passes or fails as one; a note says so,
  with the count of members whose draws repeated (`identical_repeats`).
- **Kill:** the humanizer A/B's lines (hits, deaths, pmon, world cost), the control now being the humanizer alone.
- **Keep:** hits within +20% of control, every treatment run meets its case's outcome, and the follow spread at least
  0.25, its members apart and apart more than in the control beyond chance.
- **Scope.** A keep covers what acted in the treatment, and the report's `measured.scope` says which: `follow` (the
  spread was measured), `precision` (precision moved spots: `jittered`) and `urgent` only when the treatment waited
  30 urgent delays or more and 8 members had 5 or more (then the urgent spread is a target too). Otherwise a note says
  the reaction scale and lapses on urgent answers (hazard exits, mechanic moves) are not judged by this receipt.
  Neither `poison-cross` nor `toc-slime-pools` reaches them: Living Poison walks, so its exits never wait, and a Slime
  Pool has landed when the responder answers it, so its delay is skipped (`urgent_skipped`); an offline raid's members
  are fenced from the hazard exit. `poison-clouds` does (a static zone under every member, no landing deadline): on it
  the urgent spread is the target and the follow spread is not judged (nobody follows); on `poison-follow` the follow
  spread is, and the urgent spread never enters its scope (a note says urgent answers are judged on `poison-clouds`),
  each case judging the path it makes act (below). Its control already runs the
  humanizer, so its lines stay relative (PM ruling, 2026-12-12): hits within the 1.2x keep target and the shared 1.5x
  kill line, no death, and time inside a cloud paired by member, killed when the mean over pairs of the members' rise
  per exposure is over 250 ms and so is a majority of pairs (the profiles keep the population's mean reaction; a mean
  over it that the pairs disagree on is a miss). A band covers every profiled member: its median reaction (poison to
  its first move out, or the exit-based estimate on a coarse tick) kills when it is over 1500 ms and over that
  member's own control median by more than 250 ms (PM ruling 2026-12-15, pre-registered: on 2026-12-15 guid 8 took
  1586 ms with its profile and 1580 ms without, a caster as slow either way). A member with fewer than 5 reactions in
  the treatment is not judged, nor is one only the control timed, and one with fewer than 5 in the control (none
  included) is judged on the 1500 ms line alone; a note names each. The receipt lists every member over 1500 ms with
  both medians and both n (`members_over_line`), and the slowest (`worst_member`).
  A control run that failed its own case makes it `control_failed`, ahead of the relative kills (hits, paired time
  inside) and after the absolute ones (a death, the cost lines, the members' band), and it is `not_exercised`
  unless every treatment run waited 30 urgent delays, had 8 members a cloud began with inside it and 8 with an urgent
  draw in their own `humanizer_member` lines (`members_drew`; the lines count every draw whole, whatever the onset
  anchor left to wait). A failed control's medians count its stayed exposures at the cloud's life, so they can spare
  a member over 1500 ms; never a false keep, and a note names each member it spared.
- **`poison-follow`** (PM ruling, pre-registered 2026-12-16 before any run, refined before any run in round 4b) makes
  the follow delay act on stock follow, so the follow spread is its keep. Each start is timed from the member's own
  fall-behind, as in the enable flip's case; both arms of a pair share one salt and the salts differ across pairs. It
  runs **5 pairs** (`--pairs 5`): fewer are `not_exercised`, with any relative kill set aside in a note, since one
  member's median over 24 starts is too noisy for its line (a correct build was modelled to trip it in about 14% of
  3-pair A/Bs, 5% at 5 pairs).

  | poison-follow, profiles flip | Line | |---|---| | K4 (kill) | hits per member-minute over `max(1.2 × control,
  control + 0.1)`: the flip's own +20% above the shared floor, and below it the floor (against a control without hits,
  the treatment over 0.100 a member-minute); a treatment death beyond the control's; the shared cost lines | | K1 (kill)
  | the treatment's mean follow draw outside 1250-1750 ms over at least 100 draws, since the profiles keep the
  population's mean; fewer is a miss | | gates | `not_exercised` on missing, equal or unechoed salts, or fewer than 5
  pairs, the relative reasons set aside in a note | | K2 (kill) | over 1% of the moved starts free at their fall-behind
  (busy rules as the enable flip's) past 4000 ms + two of that member's AI updates (2 × (100 + guid % 201) ms: the arm
  and the release) + one world tick. No control p90: the humanized control's already holds the humanizer's draw, so it
  cannot stand in for un-held latency. A scaled or lapsed draw stays within the class's 4.0 s | | K3 (kill) | the enable
  flip's: the never-moved share over the control's by more than 1 point | | population shift (kill) | the treatment's
  median start from fall-behind more than 250 ms above the control's; more than 250 ms below is a miss (the profiles
  made everyone faster) | | worst member (kill) | a profiled member's median start from fall-behind over 1900 ms (the
  first window's population median 1254 ms x the slowest reaction scale 1.3 + 250, rounded up: 1254 x 1.3 + 250 = 1880)
  and over its own control median by more than 250 ms; with fewer than 5 control starts the 1900 ms line alone, with
  fewer than 5 in the treatment (or none, a member only the control timed) not judged, a note naming each; the receipt
  lists both medians and both n (`follow.members_over_line`, `follow.worst_member`) | | floors | every treatment run
  drew 30 follow delays and timed 30 starts from fall-behind over 8 members (else `not_exercised`); the follow spread is
  measurable, 8 members with 5 or more follow draws on both sides (else a miss) | | keep | the follow spread at least
  0.25, its members apart and apart more than in the control beyond chance, and no kill |

  The order: K4 and K1, the salt and pairs gates, the relative kills, the floors, then `hold` or `keep`. Stacking,
  herd, facing, the set-out timing and busy at the fall-behind against busy in the hold are reported, not judged.
- Use 5 pairs for `poison-cross`: at about 20 follow delays a member, 3 pairs can miss the line by chance; on
  `poison-follow` 5 pairs are required. On `poison-clouds` each run gives about 8 urgent delays a member, so 3 pairs
  suffice.

## The readout of every spell hit

Every `offline-acceptance` observation carries `spell_hits`, mod-dojo's readout of a watched spell list on the run's
own map: Death and Decay (71001, 72108, 72109, 72110), Fel Lightning (66528, 67029, 67030, 67031), Rain of Fire
(28794, 54099) and Grobbulus's cloud poison (28241, and its 25-man 54363). For each member slot (1-10) it counts the
landed periodic `ticks` (`ModifyPeriodicDamageAurasTick`, after the core's alive, immunity and miss checks) and direct
`hits` (`ModifySpellDamageTaken`, after the hit roll), so a Shadow Bolt from Lady Deathwhisper is never counted as her
Death and Decay. It counts each spell's `casts`, and for a spell that leaves an area (a persistent area aura) it keeps
each cast's landing: when (`at_ms` on the fixture clock, `clock_ms`), the caster's health and mana then, the members
under it at the landing (`landed`: applied within 250 ms of it; in this core they are applied inside the cast, before
its cast hook, and a walk-in comes at the aura's next 500 ms target update; the counter joins either order) and ever
(`bodies`), its `applications` and the ticks it dealt (`hits`). Losses are counted, never hidden: `landings_dropped`
(64 kept), `unjoined_casts` and `unattributed_ticks`. On ICC and ToC the observation also carries `boss_health`: every
Lady Deathwhisper (ICC) or Lord Jaraxxus (ToC) any member on the map sees, once per creature (up to 4), with its
instance, health and mana and the slot that saw it (`seen_from`), so a dead or released leader does not lose her.

## The Deathwhisper A/B

`deathwhisper-ab` is the receipt for Deathwhisper spacing and Death and Decay stop-casts. It needs a build whose
mod-leeroy has both switches, and main's has neither yet. It runs `offline-acceptance --target icc-deathwhisper` in
alternating pairs (odd pairs control first), writing `Leeroy.Mechanics.Spacing` and `Leeroy.Mechanics.StopCasts` (0 for
the control, 1 for the treatment) into the realm's staged `mod_leeroy.conf` only while the realm is stopped, and
restores them afterwards. Before each boot it reads the live realm's players (`realm/presence.py`, the layout's
`production.install_root`). While no process runs from the live install's `build/bin/RelWithDebInfo/worldserver.exe`
(compared as Windows compares paths) there are none: no worldserver, no world session, character select included (PM,
2026-12-22). While one runs, the live install's own `scripts/ac-soap.py "server info"` must give the count. Both are
read again at every boot. Anything but 0 stops the A/B there (conf restored, `not_exercised`, note "stopped: owner
online"). No answer, a failed process list or a worldserver.exe whose path cannot be read is unknown, never 0: it is
asked again every 60 s for up to 15 minutes, then the A/B goes on at 0 or stops. `deathwhisper-ab --receipts DIR...`
judges runs made another way, in run order, two to a pair (each run's arm is its `mechanic_spacing on` line's
`spacing=`), and keeps its report in `runs/<stamp>-deathwhisper-ab-receipts-<id>/`. A receipt counts once: the same
folder (resolved) or run token given again is plumbing before any pair is counted. Each run's report also lists its
whole readout by spell (`readout_totals`). The pre-registered lines (`deathwhisper.py`), pooled over complete pairs:

- **Pulls.** A run may pull her more than once (a wipe, then a re-pull, possibly in a new instance after the job's
  restart): one `on` line per pull (`boss=` her; another boss's lines are not hers), and her `boss_health` rows show
  each from her first row in combat to the row where the pull's instance shows her dead or reset, or another instance
  shows her engaged with her gone from it (that row opens the next pull). A row without her is skipped; her row in
  another instance otherwise (a straggler) is ignored. A pull's window ends at the row after its last engaged row, so
  the restart and re-clear after it are not hers. A wipe is the job's own count rising in the window or within 60 s of
  her last engaged row, in the phase she was in. Hits, deaths, wipes and churn pool across pulls; the kill time is the
  killing pull's `p2_seconds`.
- **Phases.** Phase one runs to mod-leeroy's `mechanic_spacing regroup` line, which it logs once she is at or under
  95% health. Server.log is not time-stamped here, so each Death and Decay cast is placed by her health at its landing
  (the same test; a re-pull's full-health casts are its own phase one) and its hits are its own ticks. Her row must
  agree, per pull: the regroup line exists exactly when the row falls to 95%, its `seconds=` is within 5 s of the row's
  phase one, no cast is on the wrong side of the row's fall, and her row is missing in at most 10% of a phase's rows.
  A disagreement is a plumbing line; so are the gate's own (one `on` line per pull with its arm's `spacing=`, and
  `stopcasts=` equal to it when the line carries it; an `off` line for each pull that ended; `moves=` and `stopped=`
  0 in the control, `moves=` above 0 in the treatment), a receipt naming no build or fixture checkpoint, and the
  readout's losses. Such a run is invalid and its pair incomplete. Deaths split on the same rows.
- **keep:** Death and Decay hits per member per cast at least 20% lower in the treatment in both phases; no rise in
  deaths or wipes in either phase; `p2_per_bot_min` at most 10 in every treatment run.
- **kill:** the treatment's rate above the control's in either phase; a rise in deaths or wipes in either phase; more
  wipes elsewhere than her pulls in the treatment than in the control, pooled (stop-casts act on every ground
  mechanic on the route, Marrowgar's included); the treatment's median phase-two kill time (`p2_seconds`, runs that
  killed her) more than 15% longer; `p2_per_bot_min` above 20 in any treatment run.
- **hold:** `p2_per_bot_min` above 10 up to 20, `p2_cut` more than half of `p2_moves`, a treatment run whose churn
  cannot be read though her phase two lasted 20 s or more (named), no treatment churn read at all, or neither keep
  nor kill.
- The churn lines name treatment runs and skip one whose phase two lasted under 20 s in all, with a note. Deaths
  outside her pulls are reported, not judged. Fewer than 4 complete pairs is `not_exercised`. One build means the same
  revisions, worldserver and every staged config's fingerprint but `mod_leeroy.conf`, which holds the two switches:
  the wrapper fingerprints it with their values masked, and runs must agree there; receipts made another way carry
  only the whole file's fingerprint, so it is compared within each arm (a note says so). Receipts of different builds
  or fixture checkpoints are `invalid`. Only `keep` exits 0.
