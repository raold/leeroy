# Raids and battlegrounds in a running world

The offline jobs with dungeon-clear, vehicles, Strand of the Ancients, Yogg-Saron, the Living Poison hall and Valithria.

## Running-world raid acceptance

### Offline jobs with dungeon-clear

The separate `-OfflineAcceptance -RaidAcceptance -Variant training` build also
admits an isolated `mod-dungeon-clear` checkout. Add its absolute path as
`roots.dungeonclear`, its module name to `modules`, and a dedicated unused
`ports.leeroy` to the layout. Preflight refuses live links; configure/build
attest this fourth checkout alongside source, core and playerbots.

`realm --layout <layout> offline-acceptance --target naxx-gothik-pass` tests
the #476 route starting in Razuvious' room. Setup marks only Anub'Rekhan,
Faerlina, Maexxna, Noth, Heigan, Loatheb and Razuvious done and restores
ordinary bot strategies before measurement. These seven are fixture
prerequisites, excluded from earned kill accounting. Setup kills their real
creatures and Razuvious' two summoned understudies without player credit;
setting only instance states would leave a live boss on the return route.
The 45 explicitly listed trash spawns on the upper Military Quarter approach
and ramp before Razuvious are also prepared dead, with their spawn IDs recorded.
Leaving them fresh would require reclearing the prerequisite wing on the return
route. The lower Gothik corridor and Construct Quarter remain fresh. Missing,
changed or respawned prerequisite spawns fail setup or observation.
Any prerequisite reactivation fails the gate. The real offline job
must skip Gothik once and engage the real Patchwerk within 600 seconds;
Gothik must remain undefeated. No movement, healing, attack or skip command
is supplied during observation. The separate `naxx-gothik-pass-control`
exhausts the candidate's existing pass allowance before the job's first tick;
it must leave Gothik unskipped and terminate `dc_unreachable` through the
ordinary five-minute route-stall hold. Both require cleanup and shutdown.
Both refuse a candidate without #476. Neither proves a full Naxx clear.

`realm --layout <layout> offline-acceptance --target toc-beasts` prepares a
synthetic guild on `DOJORAID` and `RNDBOTDOJO`, using dungeon-clear's actual
level-80 spec/gear factory capped at item level 245. It restarts only its owned
world, enables the synthetic guild, sends the candidate mind's real playbook
through the real bridge/command handler, and starts the production offline job.
No model or live mind service is used. The connection must remain acknowledged
and alive throughout the pull. Targets also include `ulduar-xt`,
`icc-deathwhisper`, `icc-gunship`, and `icc-valithria`.

The trace includes native restart readiness, actual instance boss states,
positions and requested-damage counts by creature entry. A target needs the
named encounter DONE in the owned leader's actual instance, followed by real
job cleanup and world shutdown. A command acknowledgement, an arbitrary kill
count, missing telemetry, setup failure, or a wipe cap is a failure. Gunship
DONE is a scripted pass, not a boss kill. The Valithria target enables its
switch only in the isolated configuration, then restores it to off.

`--target ulduar-restart` waits for the actual XT-002 encounter to engage, then
uses a token-scoped native command to kill the ten owned synthetic raid actors.
This is a recorded test stimulus, not an earned combat outcome. The ordinary
offline job must enter `restarting`, revive and return the complete roster, then
remain `running` for five seconds with the actual driver and elected tank intact.
It exercises the recovery path behind `setup:restarting:timeout` without waiting
for an accidental wipe. The existing setup timeout and cleanup requirements apply.

`--target ulduar-tank-restart` separately waits for Razorscale's real main-tank
reassignment before applying that wipe. Recovery must restore the job's designated
tank as well as the complete roster and driver; it does not replace the XT check.

`--target ulduar-forced-tank-restart` is a separate deterministic role-recovery
check. After real Razorscale engagement it explicitly assigns the other tank's
ordinary group main-tank flag and records that setup before the full wipe.
Recovery must restore the designated job tank and satisfy the same restart gate.
The report marks the forced assignment; it cannot pass either natural-role or
XT target. This avoids depending on a role change that correct initial grouping
can prevent. It does not claim Razorscale was defeated.
The forced stimulus also declines pending self-resurrection offers after the
real deaths. Otherwise automatic Ankh/Soulstone use turns the intended full wipe
into a partial wipe. It records the number suppressed; Spirit of Redemption
expires normally, and the offline job alone performs the restart and revival.

`--target toc-full` and `--target ulduar-full` wait for the production job to
finish naturally. They require every encounter DONE, the earned kill count,
the `cleared` terminal, cleanup and shutdown; reaching the first boss or a
scripted restart cannot pass. These longer runs use a three-hour job limit with
the same three-wipe caps. The terminal retains the actual encounter-state vector
after actors return home. `--toc-worm-support` also works with `toc-full`.
The full ToC runner pins Twins interactions and worm support on before boot,
including when an older config snapshot has them off. Native admission refuses
disabled Twins support, and completion additionally requires enabled samples
and an observed essence aura on each of the ten raid members during Twins.

`--target toc-anub-intro` prepares the first four ToC encounters complete,
without earned kill credit, and lets the native Twins outro break the arena
floor and summon Anub'arak. After setup, ordinary strategies and dungeon-clear
alone must descend, enter the actual 5475 trigger volume, surface the same
native boss and engage him within two minutes. The receipt requires trigger
exposure, attackability and combat state, zero wipes, restored strategies,
cleanup and shutdown. This checks the chamber transition on either core
version; it does not certify an Anub'arak kill or a full ToC clear.

`--target toc-anub-pass` uses the same prepared arena and real floor scene,
then requires one earned Anub'arak kill with zero wipes within fifteen minutes
of measurement. The two-minute surface/engage deadline remains in force.
At least one native Frost Sphere must cast Permafrost and reach the floor;
at least one native spike must cast its failure spell, have both an idle
movement generator and a finished spline, lose its trail and clear its living
victim's mark. Ordinary bot actions supply all
damage and movement. Prepared encounter states never count as earned kills.
The 200 ms map-update bound, strategy restoration, cleanup and shutdown are
required. This focused gate does not substitute for a full offline ToC run.

`--target toc-full-anub-wipe` checks what follows dungeon-clear 0011's surface pull when the raid wipes on
Anub'arak. It runs the full ToC job; ten seconds into the real Anub'arak encounter it applies the token-scoped
full-wipe stimulus the Ulduar restart targets use (`dojo offline wipe-anub`): it kills the owned members still alive (a
member the fight already killed counts as wiped), declines Ankh and Soulstone offers and supplies nothing else.
Recovery, the regroup, the respawn and the retry belong to the job and dungeon-clear. It passes only on the ordinary
`cleared` terminal after that wipe, with every encounter DONE and at least one member killed by the stimulus, and with
dungeon-clear's own lines for the instance agreeing: one `dc_toc_anub_trigger` and one `dc_toc_anub_surface_pull` before
the wipe, no `dc_toc_anub_surface_gave_up`, no trigger or surface pull after it, and a raid muster at Anub'arak after it
by a run owner whose latest `run-instance transition` names the instance (the muster line names none). Every raid body
in an observation carries its dc 0011 surface latch read only (`toc_surface_latch`: instance, boss and spent instance;
null on a candidate without dc 0011). The latch must be seen held before the wipe, which ties the field to the log, and
no sample after the wipe may hold one. A stimulus refused 30 times (about 30 s; each refusal code is logged once and
counted in `anub_wipe_refusals`) fails the run as plumbing instead of waiting out the deadline.

What it proves: the ordinary path after the wipe (the respawn, the rest and muster, the pull) and that no latch is held
after a wipe that follows a completed surface pull. It does not test a latch held at wipe time: the pull itself ends the
latch, the stimulus needs him engaged, and nobody is in combat between the trigger and the pull, so a wipe there is
not a natural event; dungeon-clear's kernel tests cover a latch ended by a wipe. The plain `toc-full` still refuses the
stimulus.

`--target icc-anchor-fall` and `--target icc-anchor-fall-dead` are #628's proof of dungeon-clear 0014 (never send the
raid down to a tank that fell through the floor). Each is the `icc-deathwhisper` run with one token-scoped stimulus.
The first time an observation shows the leader on the Lower Spire floor (x -215 to -118, z 34 to 37: past the entrance
ramp, before the ramp up to Marrowgar), Marrowgar not started and all ten members alive, owned, pinned and out of
combat, the driver sends `dojo offline drop-tank <token>` once (`drop-tank-dead` for the second target). The native
admission rechecks all of it and its trial. `drop-tank` clears the motion of dc's elected leader tank and teleports it
to D1's stop, (-135.7, 2217.8, -98.8), where dc's stuck-combat clear left the tank on 2026-12-17. `drop-tank-dead` does
that to every tank bot of the raid, the run owner last, and once each has landed kills it there (no killer, so a PvE
death) and declines a Soulstone or Ankh offer, so dc's anchor is the run owner's corpse. Nothing else is supplied. A
refusal is retried while the observation says it is due and counted by code; 30 fail the run as plumbing, and a raid
that leaves the hall without the drop fails it as `anchor_drop_never_applied`.

The verdict is read after the run from its observations and this boot's DungeonClear.log lines for the instance the
drop was made in (the job reports 0 until the raid enters; a fan-out line counts through its anchor's latest
`run-instance transition`). A refusal counts only with `anchor_z` below 0, the anchor under the floor, so it is tied to
the drop by position as well as by time. "On the floor" is z >= 20: every legitimate spot before Marrowgar is at z >=
27.9 (trailing members are often still in the entrance corridor or on the ramp when the leader reaches the hall), and
every spot under the floor is at z <= -59. `icc-anchor-fall` passes on Deathwhisper's kill with: exactly one
`dc_stranded_anchor_refused map=631` for the dropped anchor with `alive=1 recovered=1` onto another member, within 240
s of the drop; no `stranded-recovery: ... teleported to the tank` line after the drop; the tank back on the floor from
2 s after that line; and every other living member on the floor from the drop until Marrowgar's state moves (or the
job restarts or leaves the instance). The job's own time to the kill is reported against the clean runs' 1578 s and
1524 s, not judged. `icc-anchor-fall-dead` passes with at least one refusal and every one a corpse hold for the run
owner (`alive=0 recovered=0 target=0`), the first within 240 s, no fan-out and every living member on the floor. The dead
target's observation ends when the job's restart is back to running, the job ends, Deathwhisper is down, or 900 s after
the drop, and the receipt says which (`anchor_window`), without judging it. These bars were fixed on 2026-12-17, before
any receipt. Observations carry `anchor_drop` (trial, state, the dropped tanks, where they landed, kills, declined
offers) and `guard`, true when the candidate's dungeon-clear has 0014's run
state. A candidate without it never passes: its receipt is the baseline, with `baseline.fan_out_reproduced` true when
every member the recovery could move was sent down to the anchor.

`--target offline-native-stall` requests the ordinary ten-minute native stall
limit and records a plateau by holding the ten owned synthetic bots through the
external-control fence. It changes no clock or deadline. The actual job must
end with `stalled` after the full interval and perform ordinary cleanup; an
operator stop, overall timeout, early stop or unreleased hold cannot pass.
The harness supplies no stop command to achieve this milestone. Older native
candidates refuse the target before starting a job.

Ulduar's current offline route only covers Ignis, Razorscale, XT-002, Kologarn and
Auriaya. `--target ulduar-route` checks completion of that entire supported route
with the native `cleared_reachable` terminal. Its receipt explicitly lists the
nine unverified encounters. A route pass cannot pass `ulduar-full` or establish
that all Ulduar bosses work.

Offline Ulduar observations include `ulduar.bosses` for Ignis and Razorscale
(health, position, encounter state, casts and selected mechanic auras) and
`ulduar.harpoons` for the four harpoon entries (object state, flags and position).
`ulduar.support` records at most eight commander, engineer and repair-marker
creatures, including health and burning state, to distinguish lost engineers
from a normal rebuild phase.
The bounded `spell_damage_samples` ring also covers Ulduar's synthetic raid
members. These are pre-application damage calculations, not confirmed lethal
hits. The existing `damage` counters measure incoming damage by attacker entry;
they do not measure raid DPS. These read-only fields add evidence without
changing any completion rule.

Run both `--target toc-slime-pools-control` and `--target toc-slime-pools` to check
Slime Pool avoidance during the actual Northrend Beasts pull. The control disables
only the isolated mechanic responder and must take real pool damage. The enabled
case requires a successfully cast pool to grow by at least four yards over twenty
seconds, an observed entry and escape, three seconds with all ten owned actors
outside the current pool radii, and no damage after each pool's initial two-second
reaction window. Unknown damage sources, missing cast evidence, sampling gaps over
200 ms, lost actors, cleanup failure or shutdown failure cannot pass. The native
observer reads the spell's actual radius multiplier; it never moves a bot or
changes a pool. These checks do not claim the whole Beasts encounter was cleared.

Add `--toc-worm-support` to a ToC target to test the candidate toxin/Bile support.
The native fixture refuses if that feature is absent from the compiled candidate,
enables it only in this owned run, records active samples, and must restore the
previous value during cleanup. Both the full Beasts target and the two Slime Pool
cases accept the option. It never changes the runtime configuration files or a
live feature switch.

`--target icc-valithria-frontier` is a focused offline-driver check, separate from
the full-route `icc-valithria` target. The real job must first admit the complete
synthetic raid into a fresh instance. Before measurement, the fixture stops its
driver, temporarily sets the actors' ordinary stay/passive strategies, selects the ten prior boss-state prerequisites without
encounter credit, and places the raid together in Valithria's room. It then
restores each actor's original strategies and resumes the ordinary driver. No healing, health writes,
position changes or target completion are supplied by the fixture during
measurement. Passing requires real raid heals, observed dragon health gain,
native Valithria DONE, restored strategies, job cleanup and shutdown. The report
labels this setup explicitly; it is not evidence of clearing the earlier bosses.

`--target icc-saurfang-intro` checks dc patch 0010 on the real offline job. After
the job admits the synthetic raid into a fresh ICC instance, the fixture stops its
driver, holds the actors with stay/passive, kills Lord Marrowgar and Lady Deathwhisper
without player credit (a living boss whose grid loads later resets its own state),
sets the Gunship Battle DONE through the base instance setter as a saved instance
holds it (no ship victory, armory or encounter credit), primes the job's prepared
states so none counts as an earned kill, and places the raid on Deathbringer's Rise
at the stock teleporter's point. Should the faction captain still be hidden, the
fixture replays the script's own saved-instance entry recovery once and says so.
It then requires the captain alive, visible and offering his gossip, and the boss
alive, immune and out of combat, restores every actor's strategies and resumes the
ordinary driver. Measurement supplies nothing: dungeon-clear alone must click the
captain (his gossip drops), hold the leader within ten yards while the boss stays
immune, and engage the real boss (`IN_PROGRESS`, in combat) within 300 s of
measurement, with no pull during the intro, no wipe and no earned kill. Its
`DungeonClear.log` must name `dc_icc_saurfang_intro` for that instance, with no
refused or stuck line. `--target icc-saurfang-intro-control` prepares the same
fixture, then latches the candidate's own intro record refused (or runs a candidate
without dc 0010); the captain must never be clicked and the run must end
`dc_door_blocked` through the ordinary five-minute door hold, with cleanup. A
candidate without dc 0010 refuses the positive target. Neither proves a Saurfang kill.

ToC observations include at most sixteen nearby Beasts actors and pools with health,
enrage, current cast/channel, target and position. Raid actor observations also retain
health/mana limits, healer role, casts/channels and targets. Movement diagnostics retain
the AI state, ability to move, root and spline state, and the last movement's destination,
priority, age and delay; they never call the movement planner or issue an action.
A ring keeps the last thirty-two spell-damage
calculations against the synthetic raid. Each calculation carries a sequence,
run-relative time, instance, actor slot and spell ID. Sort by sequence and deduplicate
across observations; the ring can overwrite events between polls. These calculations
precede final damage application and are diagnostic evidence, not landed-hit or
lethal-damage assertions. They do not change an acceptance verdict or any actor.

`--target offline-reserves` starts with nine primary members and offers the
fixed benched healer through the production reserve field. Its gate requires
ten distinct owned members, including that reserve, alive in the same running
instance for five seconds with the correct elected leader. Cleanup must return
the reserve to the open world without a group, master or offline-job ownership.
This proves reserve admission and return, not an encounter kill.

After preparation and shutdown, the runner checkpoints the synthetic auth,
character and playerbots schemas under `secrets/offline-fixture`. Each later
pull restores that same guild, equipment and unbound instance state while the
owned world is stopped. Realm identity and every dump hash must match before
any import. These dumps contain synthetic account credentials and must remain
private. The report records the checkpoint hash for comparison. These runs are
prepared with version 2 talent-rank evidence: the native factory must train the
final spec's abilities, including rank 12 Pyroblast for both fixed fire mages.
A checkpoint without that evidence is refused before import. With the owned
world stopped, archive the old private `secrets/offline-fixture` directory and
run preparation again; keep its original bytes with the earlier receipts.
Do not edit a checkpoint or grant spells to make the check pass. These runs are
10-player normal checks; they do not certify other difficulties or enable live
features. Automatic random population remains disabled; only `RNDBOTDOJO` gets
the type-1 account assignment that ordinary guild pinning requires.

### Vehicle mechanics

`realm --layout <layout> vehicle-acceptance` runs the Flame Leviathan and Malygos
probes against the same synthetic checkpoint and OfflineAcceptance build.
`--scenario leviathan` or `--scenario malygos` selects one encounter. Each runs
with the ordinary raid strategy enabled and disabled. `RaidVehicleSupport` is
enabled only within this isolated native fixture and restored at cleanup.

Flame Leviathan starts from the core's post-gauntlet reset. Its real vehicle
summons, accessories and spell-clicks supply the seats. A fixed player without
bot AI boards first; the measured melee and ranged bots must board siege and
demolisher driver seats themselves. Both must move, damage the actual boss while
moving, and keep damaging it after the scripted player dies. The disabled
strategy must leave both bots unboarded despite that same valid boarding cue.

Malygos uses the core's focusing-iris event and phase transitions. Setup selects
the phase-two health boundary and kills its six adds; the core destroys the
platform and summons the actual drakes. Player health reserves during setup
keep the three-player fixture alive. Observation begins only once the native
phase-three mounts and boss are ready. It requires real drake healing, damage,
Engulf in Flames, shielding during actual Surge of Power, an observed static
field escape within four seconds and movement into the safe ring. The disabled strategy must show surge/field
exposure without drake healing, damage or shielding; a resulting drake death
is an expected control outcome, never a positive pass.

The harness never moves the measured vehicles, casts their abilities or changes
health during observation. It records native effects and positional samples,
rejects observation gaps above 200 ms, and requires cleanup and world shutdown.
Movement uses the map-update interval and both observed endpoint speeds, so
expiry of a native speed aura cannot apply the slower final rate retroactively.
The original distance margin is unchanged, and unexplained jumps still fail.
Numeric vehicle snapshots include separate rider and vehicle positions, active Static Field positions/radii,
current exposure timers, movement destination and spline timing, and the native
speed aura/cooldown. These read-only diagnostics distinguish slow flight from a
route through another field; they do not change the four-second escape verdict.
These are mechanic probes, not full boss kills. They do not certify Leviathan's
opening gauntlet, nested gunners, pyrite supply, hard modes or 25-player coverage.
Adding them or passing their verdict tests does not authorize live enablement.

The optional `vehicle-acceptance --scenario leviathan-reset` probe explicitly
tests a native evade and second pull. Both controls first board and engage with
ordinary bot strategies. The positive requests the boss's native evade, observes
all original nested accessories disappear and an equally sized fresh set return,
then stages a second pull. Its damage, moving-hit and human-death checks count
only that second pull. The negative omits the evade and must show no replacement.
This exposes the core hard-reset behavior directly; installing its commit alone
is not a passing receipt. Reset staging is outside measured combat.
The surviving actors withdraw to the setup point immediately after the evade;
they cannot re-aggro a respawn before its idle state is observed. No healing,
resurrection or boss/accessory creation is supplied at this boundary.
Boarding waits for the map to finish removing the vehicle set retired by setup;
the scripted human clicks the replacement on a subsequent map update. Measured
boarding and combat retain the same cadence and effect requirements.

### Strand of the Ancients

`realm --layout <layout> sota-acceptance [--size 7|15] [--matches N] [--no-negative] [--no-switch-control] [--no-led]
[--no-ab-baseline] [--probe]`
judges the Strand of the Ancients tactics (playerbots patches 0095-0096) in a real battleground on the
OfflineAcceptance build. mod-dojo's `dojo sota` trial (`DojoSota.cpp`) owns 30 synthetic characters on
`RNDBOTDOJO`, `Sotala`..`Sotalo` and `Sotaha`..`Sotaho`, a fixed class and spec per slot rolled at item level 245
by the dojo's own factory. `dojo sota prepare` makes them once. The stopped realm is then checkpointed under
`secrets/sota-fixture`, beside the offline guild's `offline-fixture`, with a receipt of the 30 level-80 fixtures,
and every case restores it before a fresh world start.

The cases run in this order: the path probe (`--probe`), the positive matches, the no-`strand` control (unless
`--no-negative`), the switch-off control (unless `--no-switch-control`), the led match (unless `--no-led`), then one
15v15 Arathi Basin match as the cost baseline (unless `--no-ab-baseline`). Before every boot, the checkpoint's (which
may prepare the fixtures) and each case's, the run calls `presence.owner_offline` with the label `SotA acceptance`:
if the live realm has anyone on it, or its state is unknown, the run stops with `error` and stops the realm. Each case
restores the checkpoint and starts the world. It switches `playerbots pmon` on (the monitor's state is read first,
because `toggle` flips it) and resets it, then sends `dojo sota start <token> <size> <mode> <sa|ab>`. It polls the
status every 0.5 s until `done` or `cleanup_failed`, runs `pmon stack` and stops the world. Every poll loop is capped
by count as well as time (its seconds / interval + 20 polls); the trial is aborted at either cap. `<case>.jsonl` keeps
the first poll, every tenth, each change of state and the last. Each case keeps that world's `Server.log`,
`Playerbots.log` and `pmon_total.json`. `report.json` goes to `data/runs/<stamp>-sota-<hex>/` at the end; `source.json`
is there from the start and names the build, also for a run that is killed.

`realm/sota.py` judges each observation. A plumbing problem means the observation breaks the contract or cannot be
judged: the token, a type, the fixtures, a native failure, a single gap above 1000 ms between the observer's
200 ms samples, or fewer samples than one per 400 ms of live match. A behavior problem means the bots did not play.

- **15v15, every round:**
  - nobody is at sea 15 s after the start, and at least 80% of the attackers are 100 yd from the docks at 90 s;
  - at most a fifth of the attackers (3 of 15) reach the shore by a fallback teleport (`teleported_ashore`,
    counted by the observer from `Player::TeleportTo`'s hook, not from the planner's own lines). Registered
    2026-12-21 before any receipt run: without it, the at-sea bar would pass on the teleport alone. A fallback is
    any teleport of a living attacker to the shore from a boat, docked or not, or from the sea: R9's straggler
    teleport and the jump's own fallback when it finds no dry step (review r2, Codex P2 and N3). It counts for the
    round whose clock it fell in: one in the warm-up, or on the tick that opens the round before the observer's first
    sample, is carried into that round; one on the tick a round ends belongs to the next round's warm-up, never to
    the round that ended (N7). The rules are `DojoSotaRules.h`'s, tested in `TestSotaRules.cpp`;
  - no non-healer defender is at the spawn at the start;
  - at least 3 beach demolishers are driven by 30 s, and an outer gate takes damage within 60 s;
  - an outer gate falls, and the graveyard behind the first one to fall is taken by 90 s after the fall (West
    for Green, East for Blue); taking it before the fall counts too;
  - a workshop demolisher is driven;
  - while a gate is under attack, 2 cannons are manned and a defender is posted.
- **15v15, every match:** the defenders destroy a demolisher, round 2 swaps the sides, the match ends with a
  winner, nobody is in a vehicle or aboard a boat after the 10 s end grace, and the cleanup is proved.
- **7v7 (the smoke):** nobody at sea, at most 1 of 7 teleported ashore, no stacking at the docks, one beach
  demolisher, outer damage within 90 s, both rounds and a clean end. The gate, graveyard, relic and defence receipts, defenders at the spawn included,
  are 15v15 only.
- **The no-`strand` control** (mode `negative`) strips `strand` from every fixture and must show the bug in round 1:
  attackers at sea or stacked, and no beach demolisher driven. A control that plays fails with "stock control did not
  show the bug". It keeps `battleground`, so it is not quite the state before the tactics.
- **The switch-off control** (`sa-off`) is a normal match on a world booted with `Playerbots.SotaTactics = 0`, the
  state before the tactics (AiFactory gives Strand neither `battleground` nor `strand`). The run sets the key in the
  instance's `playerbots.conf`, checks it, and puts the stock 1 back after the case, even when the case fails.
  The preflight refuses a non-stock key the rules do not cover, so this case alone boots from a copy of the layout,
  `sa-off-layout.json` beside its records, that names the reviewed overlay `sota-switch-off`
  (`training-rules.json`); the layout itself is never edited, and a layout that names its own `rules_overlay`
  cannot host the control (run it with `--no-switch-control`). A hard kill during the control skips that restore:
  the next run puts exactly that 0 back to 1 before its preflight (whose rules check would refuse it), and each case
  checks again; a missing key or any other value stops the run as it is, naming the switch and the fix,
  `realm provision --configs-only`. It is judged like the no-`strand` control and fails with "switch-off control
  did not show the bug".
- **The led match** (`sa-led`, mode `led`, SotA only) exercises spec point 4. Dojomaster, mod-dojo's scripted human
  (`DojoHuman`, account `DOJORAID`), takes the last Alliance slot, and the trial makes him the master of the first
  Alliance fixture. In the Alliance's attack warm-up the trial moves him to the start of the boat the bot is not on;
  when the round goes live it puts him ashore at his boat's beach. It never moves the bot. Bars, registered
  2026-12-21 before any receipt run:
  - the led bot is ashore within 15 s of the start, as every attacker is (its boat work is the planner's, I-1);
  - from 20 s after it is ashore (attacking) or after the start (defending), it is within 20 yd of him in at least
    80% of its samples, with at least 300 samples (60 s) a round;
  - it is never seated, never carries a seaforium charge and never casts an objective spell;
  - every other round bar except the spread, the beach demolishers, the gates, the graveyards and the defence
    (his side is one bot short and he holds the beach) still applies, the teleport share included.
  Plumbing: Dojomaster joins, the bot attacks in exactly one round, he is put ashore in it, the bot's master
  never changes, and as the round starts the bot and he are on different boats (`bot_boat` and `human_boat` in the
  round's `led` receipts, review r2 N4; read at the round's first sample, the one his landing is taken from, or at
  the warm-up's last if either is still between places, review r3). A party an interrupted case left him in comes
  back with the checkpoint, so the led start has him leave it, as it resets his level, health and deserter; a
  battleground or its queue still fails the case as `unclean_human` (N9).
- **The AB baseline** needs at least 2 minutes of live match and a cleanup. Its 14 min cap may stop it before a
  side wins.
- **The probe:** every planner route (`probe`, `Sota::ProbeRoutes`) is a `PATHFIND_NORMAL` path that reaches its
  target and crosses no standing gate, and both relic-floor routes end within 4 yd of the floor. Each route is probed
  with the gate state of the phase in which the planner (or the executor's hold at a closed gate) lets a bot walk it.
  The region model's walls are a separate, typed list (`walls`, `Sota::WallChecks`, `WALL_CHECKS` in `sota.py`):
  walks the planner never takes, each naming the set of standing gates that separate its ends in the region model
  (`east-gy-to-post-green` Blue or Red; `defender-spawn-to-cannon-3`/`-4` and `defender-spawn-to-post-yellow`/
  `-chamber` Yellow). A wall check is a normal path that reaches its target and meets a gate of its set first; one
  that gets through without meeting a gate (the wall leaks) or meets one outside the set fails. A wall check among
  the routes, or a route among the wall checks, is plumbing. The case report's `probe` keeps the two lists' counts
  and problems apart. The planner tests audit every route and wall check against the region model, so a route whose
  mask leaves a needed gate standing fails there before it reaches the probe.
- **The series** is enforced only for `--size 15` with at least 3 matches and the AB baseline; otherwise it is
  `skipped`. It needs at least 6 rounds, the yellow gate and the chamber destroyed in at least half of them, and
  one proved relic capture. A capture is proved by the attackers' capture message (10063/10064) or criterion
  65246, with no End of Round cast (52459, the timeout's) in that round. The round's `relic_uses` in the
  `sota_minute` lines corroborate it as a note, not in the verdict.
- **The cost** has the same condition. pmon runs from its reset just before `dojo sota start` to the `stack`
  after the cleanup, so its `Total` is divided by fixtures x the trial's `elapsed_ms`, the same window for SotA
  and AB. The worst positive match must be at most 1.25 x the AB baseline, and no `sota*` name may be among
  pmon's five most expensive. That ranking covers every metric type, with each name's stacks summed from
  `pmon_total.json`. The reference is ruling R17's: a bar relative to a battleground the bots already play, with no
  absolute budget, so a costly or a very cheap AB match weakens it in one direction; the top-five rule backs it up.

`ok` needs every planned case, the series and the cost where they are enforced, and a stopped realm. A probe-only
run is its probe. Each case also keeps diagnostics:

- its `sota_minute` lines, with landing jumps against teleports;
- per round, the Unknown-region time and the RegionOf mismatches;
- the core's `pvpstats_players` counters (`attr_1` demolishers destroyed, `attr_2` gates destroyed), which the
  training rules switch on with `Battleground.StoreStatistics.Enable = 1`.

Run notes:

- Run it only while the owner is offline. A full 15v15 run takes about 2 h.
- Random bots never queue for a battleground in the dojo: `Playerbots.RandomBotJoinBG = 0` (a training rule) and
  the stock `RandomBotAutoJoinBG = 0`. The run refuses any other setting. A live leave (the cap, an abort, the
  probe) puts the battleground in the core's free-slot queue, and only an empty queue keeps it shut.
- An instance provisioned before the statistics rule fails its preflight until `realm provision --configs-only`.
- To stop a case early: `realm --layout <layout> ra "dojo sota abort"`, then `world-stop`.
- What it cannot see: the owner's own client (Dojomaster is scripted, and his moves are teleports, not a player's
  walk); a bot given a master by a group rather than by the trial (the other fixtures log in masterless); the
  `stay`/`follow`/`guard`/`runaway` command exemption (the planner's `TestLed` covers it); and the order in
  which the gates fall (a graveyard taken before its gate fell passes, so a bot that skipped the gates for the
  graveyards would too).
- The plan's commands, each with the cases it plans: the probe
  `--probe --size 7 --matches 0 --no-negative --no-ab-baseline --no-switch-control --no-led` (probe), the smoke
  `--size 7 --matches 1 --no-ab-baseline` (sa-normal-1, sa-negative, sa-off, sa-led), and the receipts
  `--size 15 --matches 3` (sa-normal-1, sa-normal-2, sa-normal-3, sa-negative, sa-off, sa-led, ab-normal). The
  smoke runs both controls and the led case at 7v7.

### Yogg brain teams

`realm --layout <layout> gate-campaign --gate yogg --runs 3` requires consecutive
complete control/enabled pairs on the same committed source, built and staged
binary, layout and configuration. It stops at the first failed pair, including
an infrastructure failure; it never retries or replaces a failed receipt.
Yogg and vehicle campaigns also require the same valid synthetic fixture
checkpoint hash in every control and enabled case, across all repetitions.
The campaign retains and hashes each fresh child report and rechecks its native
observations, cleanup and shutdown. Reports separate infrastructure and behavior
failures; either fails the campaign. A run count of 3-100 can be selected.
Yogg additionally requires all three actual native rooms within that fixed run
budget and reports their individual counts. Repeating only one room cannot pass;
one exposure per room is not a claim of repeated coverage of every room.
The same command accepts `valithria`, `twins`, `poison`, `lich-king`,
`leviathan-reset` and `malygos`; Lich King includes both Terenas and Defile pairs
in every repetition. Use campaign receipts for release acceptance; individual
commands retain their focused diagnostic reports. A campaign never changes feature switches.

`realm --layout <layout> yogg-acceptance` observes one native portal wave with
nine synthetic bots and a scripted player outside portal-selection range. Setup
selects Sara's phase boundary and kills a real guardian whose native death nova
triggers the transformation. The core supplies sanity, the brain, illusion adds,
four portals and the Induce Madness deadline. The ordinary raid strategy must
send exactly four bots, including one healer and no tank, retain a healer above,
kill actual influence tentacles, damage the brain and use real exit portals
before the cast finishes. All actors must remain alive and retain sanity.

The observer recognizes Killing Spree movement only with both its native spell
and teleport callbacks, the aura at both callbacks, a valid hostile target and
arrival at the witnessed destination. Blink requires its real Leap cast and
native teleport callback, a destination along the cast facing within the spell's
modified radius, and arrival at that exact destination. Both witnesses expire
after 200 ms, apply once and require continuity before the cast and the same
floor afterward. A recent cast alone is insufficient. Room geometry,
actor facing and targets are recorded to diagnose failed illusion clears.
Each actor also reports Brain Link duration, sanity, movement/control state and
the last movement request. The eight recent casts retain target GUIDs, allowing
link partners and failed approaches to be checked without changing tactics.
Sampling follows the actual map-update clock. Native Charge uses the core's
ground speed cap only with a real charge spell, charge state and matching active spline;
ordinary movement retains the original speed bound and distance margin.
Knockback requires the actor's native packet, a matching effect spline and
packet-origin continuity. Its path must follow the packet direction within the
collision-clipped range, and each position must match the native parabolic arc.
Spline identity, duration and elapsed time remain bound across samples; a stale
packet, replacement spline or unrelated jump cannot supply this proof.
A constrictor grab requires its native ride-aura callback after boarding, summon and spell
witnesses, and arrival at a witnessed seat transform. The observer retains the
boarding destination because the base can turn before the next sample without
relocating its passenger. The existing arrival tolerance and single-use limit
remain unchanged.

Both cases keep the Ulduar strategy, including ordinary Brain Link handling.
The negative control blocks execution of only `yogg brain support`, through an
engine-owned fixture listener; it never changes an action's result to success.
The listener becomes inert before cleanup and is freed with the logged-out bot's
engine. Both cases count actual attempts; the negative case must block every
attempt and the enabled case must block none. The same real encounter stimulus,
sanity, survival, portal-effect and timing requirements remain. Both cases require
cleanup and shutdown. Reports separate
`plumbing_problems` (receipt, exposure or observation failures)
from `behavior_problems`; either list makes the case fail. A native encounter
failure does not hide an observation gap in the same run. All original limits
and required effects still apply. Optional `--profile` captures fresh native
`playerbots pmon` JSON for each case to investigate slow actions and triggers;
it does not alter the scenario, deadlines or verdict. Actor health
and numeric knockback packets remain observable throughout the wave. Offline
traces also record the active spline's next point, endpoint, speed and id so a
replacement movement can be distinguished from the last requested move.
Offline reports retain and hash only native logs written after that trial
attempted boot; a pre-boot failure cannot attach the preceding run's logs.
Actor health reserves are setup-only; the harness never heals, attacks or teleports on their
behalf during the measured wave. The report names the randomly selected native
illusion. One successful wave does not certify the other two illusions, later
waves, a complete kill, keeper variants or 25-player teams. Live enablement
requires actual passing receipts for the required coverage.

### Living Poison hall, dungeon-clear led

`realm --layout <layout> poison-acceptance --case cross|rest|rez|rez-dc|rez-solo|clouds|follow|lead-cross` runs the production path that the single-bot
`poison` case above cannot: the synthetic owner (`Dojomaster`, the guild's online human) leads a raid group of nine
geared bots in Naxxramas (10-player normal) with the raid habits mod-leeroy gives a filled raid, mod-leeroy is enabled for the synthetic guild with its hazard job and
group rez, Smart Rest is on (as the live install runs it) in the `rest` case only, and the elected tank leads with `dc on`, sent to every
member as party chat sends it. The core's own lane table sends Living Poison (npc 16027) south from three points on the hall's north wall, one
wave every 5 s in each lane, across the strip a clear walks, rests and rezzes in on its way from Patchwerk to
Grobbulus (the owner's 2026-12-05 run met the slimes with dungeon-clear targeting Grobbulus, then Gluth). Everything up
to Patchwerk is set DONE and Patchwerk killed as setup, never earned, so the clear's next boss is Grobbulus and its
route is the lanes. The earlier gates used one bot behind a teleporting leader with no dungeon-clear and so never met the
owner's 2026-12-05 live failure (5-12 `living_poison_minute hit_events` a minute with the hazard exit live).

| Case | Stimulus, once `dc on` leads | Pass |
|---|---|---|
| `cross` | none: the party starts between the first two lane heads, the corridor's trash already dead, and the clear walks the lanes | no hit event, no death of any kind, every member reached the lanes' ends (y <= -3162) alive within 45 s of the leader (a 20 s food-cheat drink, the walk and a margin), judged from the fixture's per-member snapshot kept through cleanup |
| `rest` | four members hurt to 30% and every caster drained to 5% mana, so Smart Rest latches the whole party halfway down a lane (120 s) | Smart Rest latched and its first rest held at least 10 s (two waves of every lane pass any point in 10 s; the stimulus' food-cheat recovery holds a real rest about 20 s); no hit, no death of any kind, and while that first rest holds at least 90% of member samples within 12 yd of where each member stood when it latched |
| `rez` | one member killed where the party stands in the lane, then `dc off` | dungeon-clear was off once the body lay, no hit, no death beyond the staged one, the body is raised, and every rez group rez STARTED (prepare succeeded) had its caster outside each slime's 5 yd blast along its walk for the spell's own cast time; refused prepares and playerbots' own rez casts are counted and reported (refusals by reason). The set passes only if group rez started a cast in at least two thirds of its runs (2 of 3, 4 of 6) |
| `rez-dc` | as `rez`, with dungeon-clear leading throughout | outcome only: no hit, no death beyond the staged one, the body is raised, whoever cast; every start is counted (dungeon-clear's own rez casts with its caster in a lane, 2026-12-20), none is judged |
| `rez-solo` | the party waits on the clear's way out of the hall, about 66 yd from the rez case's body spot in the middle lane; that member is moved there and killed, then `dc off` | the `rez` rules, plus: group rez started at least one cast (`group_rez_exercised`), the body was up within 35 s of falling, and the raise is group rez's: a paired group rez start on the body whose cast completed at most 0.5 s after and at most 3 s before the raise |
| `clouds` | the humanizer's urgent case, away from the lanes (see below): no clear; the party fights a summoned training dummy (31146) on the clear's way out of the hall, and Grobbulus's real poison cloud (16363) is set under every living member every 10 s, 8 times | no death, every exposure answered (each member left each cloud while its poison was on), 8 rounds placed with no summon refused, the cloud's poison seen and the fight kept up; no slime or `living_poison_minute` is needed |
| `follow` | the humanizer's follow case, farther from the lanes (see below): no clear; the members take the owner's addN habits (stock follow under him, the arrow formation), and in Patchwerk's room he walks a leg of about 15 yd, stands 8 s and walks the next, 8 legs out and back | no death, members followed his legs (at most 2% of the starts from rest never moved before the next leg), all 8 legs walked, no fight and no slime within 70 yd of any member; no `living_poison_minute` is needed |
| `lead-cross` | the owner's own lead (see below): no clear; the members take his addN habits and stand where the core's clamp toward him stops them against the trench's ledge, lane 1's slimes within 20 yd; he stands across the trench 10 s, then walks to (3050, -3136), unattackable | no hit, no death, at least 5 members against the ledge when the lead began, no member held still while stock follow wanted it to move more than 3 s in a row (nor by mod-leeroy's own `hold_max_ms`), every member within 10 yd of him within 15 s of his stop |

Until 2026-12-20 the rez case kept dungeon-clear leading, and its own rez reached the body before group rez in nearly every run, so "rez 6/6" said little about group rez's start check; that case is `rez-dc` now, outcome only. `rez` sends `dc off` once the body lies, as `rez-solo` does, but keeps the party at the body, so playerbots' own rez (within 57 yd and in sight) can still win it: a run where group rez started no cast passes unexercised, and the set (gate and campaign) needs at least two thirds of its runs exercised. Each run reports `group_rez_starts`, `dc_rez_starts` and `group_rez_exercised`, and the gate and campaign lines say how many runs exercised group rez's start check, and how many `rez` needed. A start is group rez's when its `dojo_poison_rez_start` line is the latest earlier one with the caster guid, body guid and spell of group rez's own `group_rez_cast` line; a cast line without such a start, or a start that the log and the observation do not both carry, is a plumbing failure. Each start line also carries `slimes=` and `walking=`: the distinct live slimes the fixture judged it by, and how many of them were walking, to set beside mod-leeroy's `group_rez_scan` line for the same cast.

`rez-solo` makes group rez the only rezzer, so its start check, lane bands and walk to a cast spot run in a world. Dungeon-clear's own rez is out with the clear: the fixture sends `dc off` the moment the body lies. That is the least invasive option because `DungeonClear.PostCombatRez = 0` would only make the clear switch itself off at the death too, through its death path and a config change, and the two end the same. Playerbots' own rez needs no switch: it only looks for a dead member within twice its `SpellDistance` (57 yd) and in sight, while group rez walks a rezzer in from up to 100 yd and holds its AI while it walks. So the party waits about 66 yd away, on the clear's own route out of the hall (the cross runs walked through it), and the owner stays within playerbots' 100 yd auto-release distance. The lanes, Patchwerk's death and the corridor are as in the other cases; the rezzer walks into the lanes to the body.
The fixture reports `solo` (dc off, the nearest other rezzer's distance to the body when it fell, as playerbots measures its reach, and that reach), `raised_ms`, and for each start how far its caster walked from where it stood when the body fell and its distance to the body. The log counts carry each `group_rez_spot` line's yards. A run that did not isolate group rez is a plumbing failure, never a verdict on it: dc still on, a rezzer within the reach when the body fell, or any start that is not group rez's (a walker group rez released for a passing slime could still start its own rez). The 35 s bound is #544's dc-off hall replay's slowest raise (12 s, rezzers beside the body), plus the walk-in at the 7 yd/s run speed taken whole (66 yd, 10 s, since a cast spot can lie past the body), plus two lane waves (10 s) for a start refused for a passing slime, plus 3 s for group rez's 1 s pass, the walk-in hold and the accept. The raise is tied to the cast so that a body that came up another way (a corpse run, a self-rez) after an interrupted or refused group rez cast never passes: the fixture's clock moves once a world tick and a cast never ends before its prepared cast time out of combat (0.5 s early), and the dead bot accepts on its next AI tick (the receipts show 92-112 ms; 3 s covers a slow or held tick). The report carries `group_raise_lag_ms`. From core #28716 (in 020e207d) the core refuses a rez accept during the corpse-reclaim delay and playerbots #3116 holds the accept until it ends: at the stock `Death.CorpseReclaimDelay.PvE = 1` every body came up about 29 s after it fell, some 14 s after group rez's only cast had finished, and the case failed 0/3 (2026-12-17). The window stays as it is, because it is what ties the raise to the cast; the training rules set live's `PvE = 0` instead (no delay, so the accept follows the cast as on the old core), and a raise with no cast before it still fails.

**The clouds case.** Codex asked (#603, thread 4901153582) for a running-world receipt of the humanizer's urgent delay
on hazard exits, with competing stock strategies on, and no other case makes it act: Living Poison walks (its exit goes
at once), and a mechanic the responder answers once it has landed never waits. A static ground zone with no landing
deadline is where mod-leeroy's hazard exit waits the urgent delay (`HazardJob`'s `ExitWaits`). Grobbulus's poison cloud
is such a zone, and the real one: npc 16363 with its own script, aura 28158 a second after it appears and Poison 28241
on everything within a reach that grows from 2 yards (0.25 a second); stock's avoid aoe skips it (its radius is past
`Playerbots.MaxAoeAvoidRadius`), so mod-leeroy's `LargeHazard` rule is what sees it. The setup is the other cases'
(Patchwerk dead, the corridor clear); then the party stands on the clear's way out of the hall (the `rez-solo` spot,
about 50 yards from the lanes' ends, where no slime comes), with no clear, attacks a summoned training dummy with
playerbots' own attack (as mod-leeroy's dummy trials do) under mod-leeroy's raid habits, so stock combat strategies
compete wherever a member fights. The hazard exit itself needs no fight (mod-leeroy adds the non-combat avoid aoe to
every aware member, and healers in Naxxramas stay out of a fight with a dummy that hits nobody), so the case starts once
every member is present, alive and within 20 yards of the spot (after 3 s); the shares of member ticks in combat and
fighting the dummy are covariates in the receipt, never a gate. From 3 s and every 10 s, a cloud is set under every
living member, 8 rounds; each goes after 8 s. The run loads no mechanic table: the responder would answer a landed
cloud at once and never wait, and the case is about the hazard exit's own urgent path. Each exposure (one cloud under
one member) times two things from the cloud's poison, sampled every world tick: the member's reaction, to its first move
out of the cloud (a movement spline begun since the poison began whose destination lies outside the cloud's current
reach, or a displacement that leaves it more than 0.5 yards farther from the cloud's centre: cue to first movement, as
his own dodge is timed; a melee chasing the dummy or a caster's step that stays inside or closes in is not one, since
the urgent delay holds only the move out), and its exit, to its first step out by the cloud's own hit test
(`IsWithinDist3d` with no extra distance, as its spell script's target filter). The exit includes the walk to the edge;
the fixture also keeps, for each exit, the exit less that walk at the member's run speed, an estimate of the reaction
for runs whose world tick is too coarse. A member already moving out when the poison began has no reaction to time
(`moving_at_start`, reported apart). Pure accounting in `DojoPoisonGeometry.h` (`CloudSample`, `CloudEnd`, `MovesOut`,
`MovingOut`, `CloudMoveOf`, `CloudJudged`) with native tests. An exposure begun with the member inside ends answered (it
stepped out), stayed (it never did and the cloud expired), lost (the cloud went early: raid AoE can kill it, no verdict)
or died; one the member was already out of when the poison began is clear (no answer, so no 0 ms in the quantiles), and
one whose poison never began is unstarted. Only the exposures begun inside and not lost count toward time inside, walks
back in and reactions, so every ratio covers the same exposures. The observation's `clouds` block gives each member's
exposures by outcome, how many began with it inside, its exits (each one, and their sum and sum of squares), its moves
out (moved, still, moving out at the start, and each one), its exit estimates, its walks back in, its time inside and
the poison's hits on it. The case fails when members stay in over 2% of the exposures (a channel such as Divine Hymn
holds a member where it stands, and a hazard exit never interrupts a cast for a zone that stays); more than 2 clouds
that never started their poison, a round short or a refused summon is plumbing.

**The follow case.** H2's follow delay (`HumanizerFollowHolds`) never acted in `poison-cross`: 0 follow delays in every
run of the 2026-12-14 windows, both sides. The members' master was the owner there (the world pass sampled them), but
the delay has one door, mod-leeroy's hazard filter answering playerbots' own follow (`SafeFollowSpot`, from
`FollowAction`'s formation spot, patch 0011), and the crossing never opens it: the fixture gives the members a filled
raid's habits, which take stock `follow` away, and dungeon-clear walks them behind its tank with its own follow; the
owner is set down beside the leader, never walks; and the delay stands down whenever a walking hazard is in the
member's snapshot (`FollowWaits`), which every slime in the hall is. `follow` opens it. The members take his addN
habits (mod-leeroy's own `RaidHabits`: him as master, stock follow, the arrow formation), there is no clear, and once
the setup has killed Patchwerk the party is set down at the start of a walk through his room on the clear's own way
(the cross runs walked it), every point of it at least 85 yards from each lane (`DojoPoisonGeometry.h`'s `WalkPoints`,
with a native test: the hazard job's 70-yard scan plus the formation behind him). The owner, the fixture's player, is
moved by the server as his client would move him (a run to each point): from 5 s he walks a leg of about 15 yards,
stands 8 s once he is there and walks the next, 8 legs out and back. The run loads no mechanic table. Each leg times
every member that stood at rest when he set out to the tick that first sees the member move (a new movement spline that
ends more than half a yard from where it stood, or a displacement of more than half a yard; a facing turn, the
humanizer's own nudge among them, is neither), twice: from the world tick of his first step (`setout_ms`), and from the
member's own fall-behind (`fall_ms`), the last tick before that move on which stock follow's own test turned true (its
formation spot, unfiltered, farther than the formation's stop: `GetDistance(spot) > GetMaxDistance()`, the test the
humanizer's gate arms on). On the turnaround leg his reversed arrow sweeps a healer's spot back through it, so its gate
re-arms; the start is timed from the last fall-behind. A member still walking in from the last leg is not timed
(`moving`); one that never moved with its spot still beyond the stop at the leg's close is `still`; one whose spot came
back inside the stop and stayed (or never left) is `arrived`, neither still nor timed; one that died is `lost`. A spot
that comes back inside the stop resets the humanizer's gate, so no fall-behind stands until the next one: a move seen in
between is no follow start (`fall_ms` -1, untimed, its outcome still counted). A member at rest but still beyond the
stop when he sets out never reached its spot in the last leg, so its gate armed there: that start is `carried` (its
fall-behind is the set-out; its spot coming back inside ends the carry). The tick that sees the move reads the world
after it, so it never ends a hold or a carry. Each closed start also records what kept the member busy (bits for seated
1, drinking 2 (a drink's aura, which a stand removes), casting 4, channelling 8): at its fall-behind (`busy_fall`) and
over its hold (`busy_hold`, every kind seen on the ticks from its fall-behind up to, not including, the tick that sees
its first move, or to the leg's close if it never moved; `busy_last_ms` the last such tick, -1 none). The move's own
tick always reads free (moving clears a seat, and no cast-time spell is cast while moving), so it is never read. It also
records the casts and channels begun in that hold (`casts`: spell and ms, the first 4; `cast_count`). Pure accounting in
`DojoPoisonGeometry.h` (`FollowBegin`, `FollowSample`, `FollowEnd`, `FollowOwnMs`, `FollowBusy`, `FollowAtRest`,
`FollowMoves`) with native tests. The observation's `follow` block gives the legs walked and each leg's walk, each
member's starts by how they ended, its first moves from his set-out and a record of each start, and the member ticks in
combat; each body's `last_action` is the tail of playerbots' action buffer (its newest entries). A walk short of 8 legs,
a fight, a slime within 70 yards of a member, or no start from rest at all is plumbing; members that never followed over
2% of the timed starts (arrived legs out) fail the case. A block from a build before the fall-behind fix (no records) is
still read, from his set-out only.

**The lead-cross case.** On 2026-12-19 the owner's party stood at the hall's ledge while the slimes walked (report
`2026-12-19-naxx-poison-stuck`). Mod-leeroy's hazard filter answered playerbots' own follow with the bot's own spot
because the navmesh cut every straight leg toward him: from a spot against a ledge, the core's raycast comes back
`INCOMPLETE` on that whole ray. No other case can show this: dungeon-clear leads `cross`, `rest` and `rez-dc`, so follow
never asks for the spot, and `follow` keeps 85 yards from every lane. In `lead-cross` the members take his addN habits
(as in `follow`), with no clear. Once the setup has killed Patchwerk:
- He is set down across the trench that runs the length of the hall east of the lanes' ends (`DojoPoisonGeometry.h`'s
  `LedgeOwner`, (3116, -3188)). South of about x 3166 the navmesh does not join the trench to the floor in a straight
  line: every raycast from the floor across it comes back `INCOMPLETE`, while the walk round to him goes through the
  trench's south end (about 120 yards for 26 to 28 in a straight line). He is made unattackable for the case, so no
  slime blows up on him: the real player dodges his own, and his party is what is judged.
- Each member starts on the floor west of the trench (`LedgeStarts`, one row 1.5 yards apart) and is set down where
  the core's own clamp from there toward him stops (`Map::CheckCollisionAndGetValidCoords`, as live's spot pickers
  clamped the bots onto the ledge): on the trench's ledge, 9.5 to 18 yards from lane 1's walk, so its slimes engage
  the filter's moving leg (20 yards). A clamp that fails, or lands within 7 yards of a lane's walk or out of every
  lane's 20, fails the run (`lead_clamp_failed`, `lead_clamp_unsafe`).
- The party is set down on its clamps only once a living slime walks lane 1 30 to 33 yards from its head, within 3
  yards of its walk (`LedgeSlimeDue`): from there it comes within the moving leg's 20 yards of 7 to 9 of the 9 clamps
  and still has at least 1.5 s of lane left. A fresh instance's spawner puts a slime on each lane every 5 s, the first
  5 s after the instance loads, so a lead begun at once met no slime near the clamps. No such slime within 45 s fails
  the run (`lead_slime_not_seen`). The lead block keeps the wait (`slime_wait_ms`), the slime's yards down lane 1
  (`slime_along`) and the most living slimes seen at once (`slimes_seen`).
- The lead begins on the first tick every member stands on its clamp. He stands across the trench 10 s
  (`LeadStandMs`), with follow wanting every member on, then walks (the server's own movement, as in `follow`) to
  (3050, -3136), on the hall's floor and beyond the hazard job's 70-yard scan of every lane. A path cut short is
  walked on from where it ended, 3 walks in all.

The fixture records:
- `ledge_members`: how many members stood against the ledge when the lead began. A straight raycast 4 yards toward
  the member's own follow spot (the filter's first candidate, the formation spot playerbots asks it about) came back
  cut short.
- `walk_ms`: when he first walked, in the lead (at least 10 s; -1 if he never did).
- Each member's longest hold (`hold_max_ms`) and where it began. A tick is held when the member neither has a spline
  nor moved since the last tick, while stock follow's own test wants it to move and nothing keeps it busy.
- When each member first came within 10 yards of him after his stop (`near_ms`).
- How long in the lead stock follow wanted each member on while the navmesh cut short the leg toward its follow spot
  (`cut_ms`): the probe that counts the ledge members, taken every tick of the lead.
- Each member's `track` of the whole lead (up to 110 s), one sample a second: where it stands, whether a spline runs
  and where it goes, its motion type, what keeps it busy (FollowBusy's bits), stock follow's test (`away`), the
  nearest living slime within 70 yards (`slime`, 2D yards, with the lane it walks, 1 to 3, or 0 off every lane) and how
  many living slimes stand within the moving leg's 20 yards (`slimes_near`). It is for reading what moved or held the
  party and plays no part in the verdict; the readout counts the members a slime was within 20 yards of in their first
  sample (`slime_reach_members`).

The case ends 3 s after every living member is near him, or 20 s after his stop. Pure accounting in
`DojoPoisonGeometry.h` (`LeadHeld`, `LeadSample`, `LeadNear`) with native tests. The verdict also reads mod-leeroy's
own `living_poison_routes` lines for the instance: the refused paths and their types (`path_rejected`,
`rejected_types`) and the filter's holds (`waits`), which every build logs, and `hold_max_ms` with the held, yielded
and skipped counts, which newer builds log. mod-leeroy writes those lines per minute on one timer for every instance,
so the fixture flushes them at each edge of the lead (mod-leeroy's own `FlushHazardSummary`) and logs
`dojo_poison_lead_mark map=533 instance=<id> at=begin|end` after each flush: the lines between one begin and one end
mark count the lead alone, with no setup or cleanup in them. The readout keeps them as `routes_lead` beside the whole
run's `routes`. An early flush changes no hold, since a member's hold clock lives outside the window. It is plumbing
if:
- the lead never began, or he never reached his stop;
- fewer than 5 members stood against the ledge (the run met no navmesh refusal);
- no member's `cut_ms` is above 0: the lead itself never met a navmesh refusal. mod-leeroy's routes lines are per
  minute from its job's start, so they also count the placing before the lead; only the fixture's count scopes the
  refusal to the lead (review r1fix M11);
- mod-leeroy's own lines show no navmesh refusal: no path cut short (`path_rejected` with `PATHFIND_INCOMPLETE`, 4,
  in `rejected_types`). The fixture's probe takes only the filter's first candidate, while the filter tries six, so the
  filter's own lines must show the refusal too (review r1 I3);
- on a build that logs `yielded`, its moving leg gave no walk back (`yielded` 0): the run never showed the fix's own
  effect (the PM's bar for #659, 2026-12-20: both the cut and a yield, where a build can log one). A build from before
  the yield counters, the red baseline, has only the cut to show;
- or the lanes' rules are not met (a slime seen, `living_poison_minute` windows).

It fails the candidate on:
- any hit or death;
- any member held more than 3 s in a row, by the fixture or by mod-leeroy's own `hold_max_ms`;
- any member not within 10 yards of him within 15 s of his stop.

The gate is a red baseline and then the candidate:
- `poison-acceptance --case lead-cross --baseline --runs 1` on the baseline build passes only if every run is red
  (`lead_red`):
  - it met the hold: no plumbing problem, so a member's `cut_ms` is above 0 and mod-leeroy's lines show the refusal;
  - no member died (a dead member is never near him, so a death is never red);
  - mod-leeroy's filter held members itself (`waits` above 0), so the stillness is the filter's and not playerbots'
    own;
  - and it failed on a hold over the limit or on reaching him. A hit alone is no red.
- then `poison-acceptance --case lead-cross` (3/3) on the candidate;
- and, since the fix changes how the exit judges every walk under way (the rest of its path, review r1fix N1),
  `cross`, `rest` and `rez-solo` at 3/3 each and `rez` with at least two thirds exercised, 0 hits, on the same candidate.

fc56544b's own `mod-dojo` has no lead-cross fixture, so the baseline build is this case's `mod-dojo` and `dojo/`
with `modules/mod-leeroy` exactly as at fc56544b, committed as one local commit (record its hash with the receipt).
It compiles, since `RaidHabits` is there already. Its playerbots is the candidate's: the production series, then
the dojo's own.

It has not reproduced live's hold. The first layout (members against the ledge north-east of the trench, him beside
them) ran twice on 2026-12-20 and met no hold: his path went round the trench's head, so the follow spots stayed on
his trail and no leg was cut. This layout, with the clamp putting the members where live's spot pickers put them,
ran four times the same day, each one plumbing: mod-leeroy logged no `living_poison_routes`, so its moving leg never
engaged. The tracks show each member idle on its clamp for 1 to 3 s, then walking the long way round to its own
unfiltered formation spot. The filter's snapshot did not see lane 1's slimes from the clamps, where live's did on
2026-12-19, and why is still open. Until it is found, the fix is judged on `cross`, `rest`, `rez` and `rez-solo`,
and on mod-leeroy's own hold counters live.

The setup kills the corridor's trash only (a pure bounds rule, `DojoPoisonGeometry.h`, with its own native tests: no boss, Grobbulus and Gluth included, is ever killed, and the verdict requires exactly the intended encounters DONE afterwards). It sets the encounters before Patchwerk's wing DONE as `DojoNaxxPass` does (script indices 3-8 and 10) plus Gothik (11), so dc does not detour to him, and kills Patchwerk (0) as setup, with the completed-encounter mask 0x2ff (bits 0-7 and Patchwerk's 9); Thaddius (9) is not touched. With Patchwerk alive (the first receipt, 2026-12-10) dungeon-clear's target was Patchwerk, so the crossing did not match live. The fixture reads back that his spawn is loaded and no living Patchwerk is left (`patchwerk_dead`); a run without it is a plumbing failure. A rez's cast time is read from the spell's own `CalcCastTime`, since the prepare hook runs before the spell computes it.

`poison-acceptance --case <case>` runs the case 3 times by default (`--runs N`) and the case passes only if every run passes; fewer than 3 runs is a sample, never a pass. `gate-campaign --gate poison-cross|poison-rest|poison-rez|poison-rez-dc|poison-rez-solo|poison-lead-cross` runs consecutive passes on one immutable candidate like the other gates.

Every case but `clouds` and `follow` also needs a slime seen near the party, mod-leeroy's own `living_poison_minute` windows for the measured
instance with hazard samples from aware bots, at least 20 samples and a continuous world tick; anything missing is a
plumbing failure, not a pass. The report keeps the native counts (poison hit events and damage by slot, deaths with
the killer entry, raised bodies, rez casts with their slime distance, exposure samples, spread, park fraction) and
the log counts side by side. A build without the fix is expected to fail: its numbers are the baseline. Where the slimes are when the party arrives depends on the instance's timing, so one crossing can pass by luck:
judge a candidate over several runs of each case. The whole
Naxxramas clear is not claimed, and the cases are mechanic checks of the hall, not DPS or healing parity.

### Valithria encounter: the healer focus and her adds

`realm --layout <raid-layout.json> valithria-encounter [--run 10n:after] [--owner-buffs] ...`
pulls the whole Valithria encounter with one fixed ten-player raid of synthetic
bots on `DOJORAID`: a Discipline priest, a Holy paladin and a Restoration shaman
(the 10-player healer template of the owner's guild fill, created in that order,
so with no druid the priest is the reserved raid healer, as in the 2026-11-25
10-heroic wipe), a Protection warrior and paladin, and a Fire mage, Marksmanship
hunter, Affliction warlock, Combat rogue and Elemental shaman. The first run
gears each with playerbots' own factory (its premade spec and glyphs, epic gear
capped at item level 245) and later runs keep that gear; every run refills
potions and reagents, clears the fixtures' Icecrown binds and fills the
10-heroic door's achievement prerequisite. The mage leads as a self-bot, so the
others have a game-client master as in his raids. In place of a cleared lower
spire, the synthetic account gets the core's permission to skip an instance's
required bosses (RBAC 13, isolated auth database only; without it an archmage
that sees a raider before the pull starts the fight as a sequence break and
ports everyone out), and the lower-spire states are also set in the tick of the
pull. The raid zones in beside her and waits up to 15 s out of combat (the first
heal on her ends the wait, as it starts the fight in a real raid); then the real
combat trigger zones the raid in, every 3 s until the encounter is in progress.
Nothing then heals, damages, moves, casts or writes health for anyone: the run
ends at her own `DONE` (healed to full), a reset or wipe, or a 15-minute cap.
The one thing the harness does for a fixture is what the owner's client does
for him: the self-bot leader has no client, so the harness acknowledges his near
teleports (his Blink). Playerbots leaves a self-bot's acknowledgement to its
client, and while the leader waited every bot with him as master skipped its
turn, so before this one Blink froze the whole raid for 30 s or until the wipe
(`leader_teleport_acks` counts them; every pull up to the healer-focus proof of
2026-11-25 ran with it).
`before` pulls with `Playerbots.ValithriaHealerFocus` off and the adds handling
off, `after` with the focus on and `Playerbots.ValithriaAdds` off (patch 0021
alone), `adds` with both on (patch 0022's adds handling), `turns` like `adds`
with `Playerbots.ValithriaPortalTurns` on (patch 0022's portal turns; every
other mode runs with it off), and `noportals` like `after` with
`Playerbots.ValithriaPortals` off; every switch is restored at cleanup. The
default runs four: 10-player normal and heroic, each `after` (patch 0021) and
`turns` (all of patch 0022).
`two_in_dream_ms` and `none_on_her_ms` count the time with two or more healers
in the dream and with no healer out of it in reach of her.
`--owner-buffs` gives the fire-mage leader the owner's own auras (spells 6560,
51040, 31750 and 23434: 200% haste, +3000 spell power, +50% spell crit) to
approximate his raid; it is a separate variant and never replaces a plain run.
A repeated run keeps its own files (`10h-adds`, `10h-adds-2`, ...).

Each pull's `<data>/runs/*-valithria-*/` holds the polled trace (each poll also
lists her living adds with position, health and victim, the raid's skull and
cross and each fixture's target), the final observation (her health every 10 s,
deaths, and per healer: portal trips, time in the dream, time in reach and sight
of her, effective healing on her from the core's `OnHeal`, mana cooldowns and
potions, lowest mana, top Emerald Vigor and Twisted Nightmares stacks), the
raid's damage taken by spell before mitigation and each death's killer, and
`report.json`. A full observation adds the adds' detail: per fixture the final
damage it took by source and by spell (periodic ticks included), the healing it
got by healer, the most adds on it at once, its casts and its damage on each kind
of add; per add (`add_list`) when it came and went, how long it was on a tank, a
healer, a damage dealer or her, and its damage done and taken; per death the ten
hits before it; the adds' own casts begun, finished and cancelled (an interrupt
cancels one); and a 10 s timeline of living adds and both tanks' health. A run is `killed` only with her
own `DONE` and full health. The live install runs `Playerbots.BotCheats` with
`raid` (a taunt fixes the add on the tank); the dojo's configuration keeps stock
rules, so the pull gives the ten fixtures that one cheat to match the live raid.
It touches no healer's mana, health, cast or target.

CI tests the verdict contract and the ordinary disabled build. A green unit test
job is **not** a running-world acceptance receipt: the private extracted game
assets and dedicated realm are required to run this gate before a raid release.
