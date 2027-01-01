# The dojo

An isolated environment for training leeroy's combat policies with deep
reinforcement learning. It runs against its own AzerothCore worldserver,
databases and fixture characters, never the live realm. The current worker is
realtime; virtual-clock acceleration remains a future gate.

This is the foundation increment: an isolated layout and its preflight check;
the environment protocol with its lifecycle state machine and loopback
transport, written once in pure C++ (`modules/mod-dojo/src/Lib`, no
AzerothCore includes) and once in Python (`leeroy_dojo`); a deterministic fake
worker; a checksummed episode recorder; `mod-dojo` registered as a native
module that builds into an isolated core; a disposable training realm with two
synthetic fixture actors in a training-only arena; exclusive control of those
actors through a narrow executor that plays the part of a client (plan Task 6);
and each actor's observation under visibility and a perceptual delay, with
episodes that reset by tearing the arena and the actors down and building them
again (plan Task 7); and the worker's loopback protocol endpoint, outcomes and
rewards decided by the dojo, small controlled baseline policies, the native
stock playerbots system baseline, recorded episodes that replay without a game
client and the G1 evidence run (plan Task 8). The endpoint is the realtime
diagnostic controller's of milestone M1: the world does not pause between
steps, and nothing advertises a pauseable environment. The realm has no learner,
and no learned policy drives a bot. The offline micro-sim (below, "Micro-sim:
Death and Decay") trains small PPO policies with Torch, an optional install;
the package itself depends on nothing outside the standard library.

"The PM" in this file is whoever coordinates the dojo's work, not the owner: the
PM registers a gate's bars before its runs and rules on a disputed reading, and a
"PM ruling" is such a decision, with its date.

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

### Humanizer A/B

`realm --layout <layout> humanizer-ab --case toc-slime-pools|poison-cross|poison-clouds|poison-follow [--pairs N]` is the acceptance receipt for
mod-leeroy's humanizer (`Leeroy.Humanizer.*`). It runs the case in pairs on one candidate build and one fixture
checkpoint, with a fresh world for every run:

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

The decision is `invalid` (plumbing: incomplete pairs, a run error, a different candidate or checkpoint, a line with
the wrong switch, a knob off, an invalid switch, a torn line, missing receipts or pmon), else `kill`, else `keep` when
every measured target is met, else `hold`. Only `keep` exits 0. The report (`runs/<stamp>-humanizer-ab-<case>-<id>/
report.json`) keeps plumbing and behaviour problems apart, with each side's pooled and per-run numbers. Its notes name
each knob that never acted in the treatment (from the line's own counters), so a receipt says which knobs it covers.
Before each boot it reads the live realm's players as `deathwhisper-ab` does (`realm/presence.py`: none while no live worldserver.exe runs, else the live install's own `scripts/ac-soap.py "server info"`): a player stops the A/B there (conf restored, `not_exercised` on the complete pairs, note "stopped: owner online"); no answer is asked again every 60 s for 15 minutes.
pmon sees only the work inside the bots' AI updates; the humanizer's world-tick pass and the hazard and mechanic jobs'
held-cast scans are timed natively instead (`world_us`) and judged by the world cost line. The minutes span the whole
run while pmon's sample spans the job, so that figure errs high.

`--case poison-clouds` runs the clouds case above. The humanizer's purpose there is a human-paced reaction, so the
treatment takes more hits than the superhuman control by design, and the enable flip is judged on an absolute human
band instead of the A/B's hits lines (PM ruling, 2026-12-12). All five must hold for a keep:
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

What each case can show:
- **`toc-slime-pools`** is the primary hit test (the pools tick, so a slow exit costs hits). An offline raid's members
  are fenced from the humanizer's world pass (`busy:training_owner`), as they are live, so only H1 spacing and the H2
  urgent delay on mechanic moves act. Its control logs no `humanizer_minute` at all, and the stacking, herd and facing targets are
  not measured. A treatment that logs no line never answered a mechanic move: plumbing.
- **`poison-cross`** has the owner online (`Leeroy.HumanGuid`), so the world pass samples his party on both sides and
  the stacking targets are measured. Its control has no hits (Living Poison), so the floor sets its line. Living
  Poison walks, so an exit from it sets out at once, without the urgent delay; H1 on hazard exits and H3 facing act.
  The H2 follow delay cannot act there (see the follow case): its notes say so.
- **`poison-follow`** is the follow case: the owner walks his addN party a leg at a time, away from every hazard, so
  the H2 follow delay acts on stock follow under him. Its lines were pre-registered by the PM after the first window
  (1215b) was ruled instrument-limited (it timed starts from his set-out, counted an arrived spot as never moved, had a
  control that failed its own K2 line, and replayed one seeded stream in every treatment run). Every start is now timed
  from the member's own fall-behind to its first move (a never-moved one at its hold to the leg's close). A start
  carried over from the last leg is never timed: it is out of the timed starts, K2 and the keep median, and its outcome
  counts in K3. A start already seated, drinking, casting or channelling when it fell behind is set aside from K2 on
  both sides; one that turned busy only inside its hold (a conjure or a drink begun while held) stays in K2, since the
  hold opened that standing window. Busy starts (at the fall-behind and in the hold, apart), carried starts, the casts
  begun inside a hold and the set-out timing are reported per side.

  | poison-follow | Line |
  |---|---|
  | `not_exercised` | unless every treatment run drew at least 30 follow delays and timed at least 30 starts from fall-behind over at least 8 members, and the pairs ran on distinct salts (both arms staged the same one and each run's log states it); never a keep |
  | K1 (kill) | the mean follow draw, pooled over the treatment, outside 1250-1750 ms, judged over at least 100 draws; fewer is a miss |
  | K2 (kill) | more than 1% of the treatment's moved starts not busy when they fell behind (busy only inside the hold counts) more than 4000 ms + the control's p90 over the same kind of starts + that member's AI update (100 + guid % 201 ms) + one world tick after their own fall-behind: a hold that outlives its draw (a never-moved start has no first move: it is K3's) |
  | K3 (kill) | the treatment's never-moved share over the control's by more than 1 percentage point (arrived legs out on both sides, busy and carried starts in) |
  | K4 (kill) | the shared hits, deaths and cost lines |
  | keep | the median shift from fall-behind, treatment minus control, within 800-1600 ms; under 800 is a miss, over 1600 a kill |

  The order: absolute kills (K4, K1); then pairs not on distinct salts, `not_exercised` before K2, K3 or the shift can
  decide (their counts carry replayed draws; a kill they would have made is named in a note, even when K1 or K4 kills);
  then the relative kills (K2, K3, a shift over the band); then the other `not_exercised` floors; then `hold` or `keep`.
  There is no control gate, since K3 is relative to the control. Receipts from before the fix (no fall-behind) leave K2,
  K3 and the keep shift unread, a miss, and are `not_exercised`. Stacking, herd and facing are reported, not judged.
- **`poison-clouds`** is the urgent case: a static zone under every member of the owner's party, so the H2 urgent delay
  on the hazard exit acts, with every stock combat strategy on. Both sides sample the party.

Neither case uses `DojoHazardOwner`: the poison hall's party is the real owner's group, and offline members are fenced.
Only `raid-acceptance --scenario poison` (one bot) sets it, on its candidate side only.

#### Skill profiles (`--flip profiles`)

`realm --layout <layout> humanizer-ab --flip profiles --case poison-cross|toc-slime-pools|poison-clouds|poison-follow
[--pairs 5]` judges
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
- **Beyond chance** (`spread_decision`). A ratio at the line is not enough: at 8 members of 5 draws noise alone
  reaches 0.25 a quarter of the time. The members' means must also lie apart beyond chance (the one-way ANOVA F test,
  p < 0.05), and further apart than in the control beyond chance (`paired_spread`: the sides run the same guids, so
  each member's treatment mean is set against its own control mean; without a profile effect the differences are
  noise alone, whatever spread #597's member offsets give both sides). A seeded simulation (`SpreadDecisionTest`)
  keeps noise-only members in at most 2% of trials at 8x5, 10x10, 10x20 and 24x20, and members that differ only by
  #597's offsets in at most 2.2%; a real profile spread keeps in 87% at 24 members x 3 pairs of 20 draws.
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

  | poison-follow, profiles flip | Line |
  |---|---|
  | K4 (kill) | hits per member-minute over `max(1.2 × control, control + 0.1)`: the flip's own +20% above the shared floor, and below it the floor (against a control without hits, the treatment over 0.100 a member-minute); a treatment death beyond the control's; the shared cost lines |
  | K1 (kill) | the treatment's mean follow draw outside 1250-1750 ms over at least 100 draws, since the profiles keep the population's mean; fewer is a miss |
  | gates | `not_exercised` on missing, equal or unechoed salts, or fewer than 5 pairs, the relative reasons set aside in a note |
  | K2 (kill) | over 1% of the moved starts free at their fall-behind (busy rules as the enable flip's) past 4000 ms + two of that member's AI updates (2 × (100 + guid % 201) ms: the arm and the release) + one world tick. No control p90: the humanized control's already holds #597's draw, so it cannot stand in for un-held latency. A scaled or lapsed draw stays within the class's 4.0 s |
  | K3 (kill) | the enable flip's: the never-moved share over the control's by more than 1 point |
  | population shift (kill) | the treatment's median start from fall-behind more than 250 ms above the control's; more than 250 ms below is a miss (the profiles made everyone faster) |
  | worst member (kill) | a profiled member's median start from fall-behind over 1900 ms (1216a's population median 1254 ms x the slowest reaction scale 1.3 + 250, rounded up: 1254 x 1.3 + 250 = 1880) and over its own control median by more than 250 ms; with fewer than 5 control starts the 1900 ms line alone, with fewer than 5 in the treatment (or none, a member only the control timed) not judged, a note naming each; the receipt lists both medians and both n (`follow.members_over_line`, `follow.worst_member`) |
  | floors | every treatment run drew 30 follow delays and timed 30 starts from fall-behind over 8 members (else `not_exercised`); the follow spread is measurable, 8 members with 5 or more follow draws on both sides (else a miss) |
  | keep | the follow spread at least 0.25, its members apart and apart more than in the control beyond chance, and no kill |

  The order: K4 and K1, the salt and pairs gates, the relative kills, the floors, then `hold` or `keep`. Stacking,
  herd, facing, the set-out timing and busy at the fall-behind against busy in the hold are reported, not judged.
- Use 5 pairs for `poison-cross`: at about 20 follow delays a member, 3 pairs can miss the line by chance; on
  `poison-follow` 5 pairs are required. On `poison-clouds` each run gives about 8 urgent delays a member, so 3 pairs
  suffice.

### Per-spell hit readout and the Deathwhisper A/B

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

`realm --layout <layout> deathwhisper-ab --pairs N` is #606's receipt (Deathwhisper spacing and Death and Decay
stop-casts). It needs a build of that pull request: mod-leeroy on main has neither switch yet. It
runs `offline-acceptance --target icc-deathwhisper` in alternating pairs (odd pairs control first),
writing `Leeroy.Mechanics.Spacing` and `Leeroy.Mechanics.StopCasts` (0 for the control, 1 for the treatment) into the
realm's staged `mod_leeroy.conf` only while the realm is stopped, and restores them afterwards. Before each boot it
reads the live realm's players (`realm/presence.py`, the layout's `production.install_root`). While no process runs
from the live install's `build/bin/RelWithDebInfo/worldserver.exe` (compared as Windows compares paths) there are none:
no worldserver, no world session, character select included (PM, 2026-12-22). While one runs, the live install's own
`scripts/ac-soap.py "server info"` must give the count. Both are read again at every boot. Anything but 0 stops the A/B
there (conf restored, `not_exercised`, note "stopped: owner online"). No answer, a failed process list or a
worldserver.exe whose path cannot be read is unknown, never 0: it is asked again every 60 s for up to 15 minutes, then
the A/B goes on at 0 or stops.
`deathwhisper-ab --receipts DIR...` judges runs made another way, in run order, two to a pair (each run's arm is its
`mechanic_spacing on` line's `spacing=`), and keeps its report in `runs/<stamp>-deathwhisper-ab-receipts-<id>/`. A
receipt counts once: the same folder (resolved) or run token given again is plumbing before any pair is counted. Each
run's report also lists its whole readout by spell (`readout_totals`). The pre-registered lines (`deathwhisper.py`),
pooled over complete pairs:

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
  wipes elsewhere than her pulls in the treatment than in the control, pooled (#606's stop-casts acts on every ground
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

### Open-world leading

`realm --layout <layout> lead-acceptance` uses the same synthetic guild checkpoint
and OfflineAcceptance build. A fixed `DOJORAID` character is loaded through the
core login path with no playerbot AI attached. Two fixed guild bots start with
that player as their master. The real command decoder and `lead_do` handler
request travel from Dalaran's fountain to its bank.

The enabled case requires actual leader and follower displacement, a three-second
wait when the stationary player is over 40 yards behind, renewed walking after
that scripted player catches up, and both bot masters restored at the end.
The harness never moves a measured bot during observation; implausible steps or
observation gaps above 200 ms fail. The disabled control must refuse with `off`
after fixture readiness, leaving the master relationships intact. Both cases
require group/session cleanup and world shutdown. The switch is changed only in
this isolated configuration and restored afterwards.

This checks native command handling and game behaviour; it does not exercise
Discord or the mind's natural-language recognition. Reports and timestamped
observations are saved under `<data>/runs/*-lead-*/`.

### A dead bot raised beside its owner

`realm --layout <layout> beside [--case 5]...` plays the cases for
`Leeroy.GroupRez.RaiseBesideOwner` with the same synthetic guild and build: the
owner and four fixed bots at level 80 in a fresh copy of Blackrock Caverns.
Every case is played twice, each time in a world of its own, about two hours for
all of them. `beside.py` has the cases and the rule each one is judged by.

The harness makes the deaths. For case 2 it holds Rom'ogg at full health and the
living out of danger for 90 seconds, then it takes the living back to the
entrance, leaves the body in the boss's room and ends the fight. What happens
after a death is the server's own doing. The first `dojo_beside struck` line of a
command has to say `dead=1`; otherwise stop it, since no run would show anything.

`mod_leeroy.conf` is changed for each run and put back. Should the command itself
be killed in between, the original lies in the run's folder as
`mod_leeroy.conf.original`; until it is back, the cases refuse to start. Runs are
kept in `<data>/runs/*-beside-*/`: `report.json`, and for each one its
`Server.log` and the driver's status lines.

### The level 90 foundation's in-world checks

`realm --layout <layout> found` runs phase 0's in-world stimuli (brc-dojo-gate
2b: F4 in world, F6, F7, F8, F9's in-world half and F10) on the OfflineAcceptance
build, with the layout under the `brc-foundation-stim` overlay (the level 90 cap
and mod-leeroy on for the synthetic guild; see the rules overlay above). The world
must be stopped. It switches mod-leeroy off, restores or prepares the synthetic
guild's checkpoint, has `provision` fill mod-leeroy's identity from that guild's
rows (and refuses the run unless they name the guild it prepared, and unless
mod-leeroy's follow rule on map 645 and its arena sign-up are on), loads F6's
dojo-only item with `load_sql` (`dojo/sql/found_f6_item.sql`, entry 990085), then
boots the world. It runs each stimulus in turn through the native
`dojo found start <stimulus> <token> [item]`, polling `dojo found status` (one
`dojo-found {json}` line) to `done`: `regen`, `equip` (with 990085), `regear`,
`arena`, `lift`, `charter`. The regear waits at `ready` while a fake mind sends one
`gear_up` with `"regear": true` through the dojo's own bridge (127.0.0.1 on
`ports.leeroy`, never 7878), then `dojo found finish <token>` lets it record. A
failure inside a stimulus is kept and the next one runs; a refused start, a lost
token, a stimulus past 300 s (`dojo found abort`, then up to 60 s for the trial's
cleanup and logout before the world is stopped) or an unproved cleanup stops the
run. The lift's after shot waits 15 s past the level change, for the level-up
upkeep playerbots runs on a later AI update (after a far teleport's 2-5 s hold),
and its two bodies go back to the preparation point on map 0 before they log out.
The packets the stimuli hand to the core are built in the Lib, field for field as
each handler reads them; a handler that reads past one anyway is caught and noted
`packet_parse`, as the core's own session update does. `found.judge` reads the stimuli's `dojo_found_*` lines and the regear job's
events; the run passes only if all six gates pass, every stimulus ended clean
with no failure, and the world stopped. mod-leeroy is switched off again after.
Each stimulus's status trace, the native logs and `report.json` are saved under
`<data>/runs/*-found-*/`. The native trials refuse unless the cap is 90, the
playerbots level reset is off and mod-leeroy answers to Dojomaster's Dojo
Acceptance.

The separate raid acceptance build exercises the real playerbots strategies,
core encounter scripts and mod-leeroy hazard filter. It uses a dedicated dojo
layout, MySQL instance, synthetic `DOJORAID` account and two fixture characters.
It cannot adopt an already running worldserver. It does not use the live guild,
mind, GPU, training lab or raid scheduler. Keep the G1 arena layout separate.

The layout's isolated core must have `mod-playerbots`, `mod-dojo`, and
`mod-leeroy` linked to the isolated source checkouts. Record a current production
baseline with preflight, then apply the dojo controller patch on top of the
candidate playerbots series. No other modules are admitted to this variant.
Older production revisions lack `Playerbots.EnablePeriodicOnlineOffline`.
The config checks allow that option to be absent from both files; when present,
both the build's `.dist` and the runtime config must keep its reviewed value `0`.

```powershell
pwsh -NoProfile -File scripts/dojo/preflight.ps1 -Layout <raid-layout.json> -WriteProvenance
pwsh -NoProfile -File scripts/dojo/configure.ps1 -Layout <raid-layout.json> -Variant training -RaidAcceptance -ApplyPatches
pwsh -NoProfile -File scripts/dojo/build.ps1 -Layout <raid-layout.json> -Jobs 4
cd dojo
python -m leeroy_dojo realm --layout <raid-layout.json> db-init
python -m leeroy_dojo realm --layout <raid-layout.json> db-start
python -m leeroy_dojo realm --layout <raid-layout.json> provision
python -m leeroy_dojo realm --layout <raid-layout.json> schema-build
python -m leeroy_dojo realm --layout <raid-layout.json> accounts --fixture-account DOJORAID
python -m leeroy_dojo realm --layout <raid-layout.json> raid-acceptance
```

Commit the candidate before configuring/building. The gate verifies clean source,
core and playerbots revisions against both configure and successful link receipts,
and hashes the staged worldserver against the linked artifact. Configure and build
check clean trees before and after their work. An old,
unattested or interrupted build forces a clean rebuild before it can supply a
receipt; reverting a dirty experiment cannot certify its existing binary.
Provision without
an arena manifest; it disables `Leeroy.Enable` so no guild bridge starts.
`AC_DOJO_RAID_ACCEPTANCE` defaults off and requires `AC_ENABLE_DOJO=ON`.

| Scenario | Actual runtime assertion | Negative control |
|---|---|---|
| Valithria | At least two effective heals on her GUID, with stock healer strategies and a distant injured raid member competing for heal reach | Remove the ICC strategy; no effective dragon heals |
| Twin Val'kyr | Light Essence acquired through the core interaction (SpellClick, or gossip on older cores), then Dark Essence in response to the core's Dark Touch spell | Disable Twin interactions; no essence acquired |
| Living Poison | At least two completed hall crossings, real moving slimes present, no damage from them, sampled clearance above their 1.5-yard trigger radius | Disable the hazard group context; require a real poison hit |
| Lich King: Terenas | At least two effective heals on the real Terenas in Frostmourne, with ordinary follow targeting a leader outside the room | Disable `LichKingMechanics`; require no effective Terenas healing |
| Lich King: Defile | Actual exposure to a real Defile cast; leave its scaled radius within four seconds, remain outside and take no damage after a one-second escape grace | Disable `LichKingMechanics`; require real Defile damage |

The default invocation keeps the original three scenarios. Select the Lich King
probes explicitly with `raid-acceptance --scenario lk-terenas --scenario lk-defile`.
The Terenas setup casts the actual Harvest Soul on the healer and observes its
damage aura and native strangulate vehicle before the core teleports the actor.
Both controls must then supply the existing room-exposure evidence; a direct
teleport or manually summoned Terenas cannot establish this entry.
The scripted outside anchor uses the stock `bear pve` talent template, native
epic equipment capped at item level 245 and Dire Bear Form. It retains the same
100,000-health reserve used by the other mechanic probes; all native damage and
death checks remain active. The measured paladin is unchanged. The boss starts
at the native intro's final platform point with its post-intro aggression, and
every observation requires the anchor and boss to remain engaged. The receipt
requires the anchor's actual armour/item-level preparation and continuous combat.

This fixes a supporting-fixture defect: diagnostic run
`20261127_091419-lk-diagnostic-c202e29b` reproduced the original failure class in
its third disabled control. At 33,072 ms a Shambling Horror (37698) killed the
ungeared, externally held restoration anchor (slot 1), after 3,553 ghoul damage
and a 159,644 Horror hit in the same update. The measured healer (slot 0) remained
alive. The native death callback and terminal snapshot agree. This is evidence
about the probe's supporting actor, not a stock playerbots healer defect or proof
of a full raid kill; the older trace cannot identify its attacker retroactively.
Lich King receipts retain the last 32 damage observations with sequence, actor,
spell and current/maximum health counters: stage 0 is `OnDamage`, 1 is spell calculation and 2
is periodic calculation. These precede final application and are not lethal-hit
assertions. Separate native death callbacks retain the actual victim and killer
entry, position and clock. Up to 64 aura IDs per actor accompany each snapshot,
with the full count to expose truncation. On a failure during Harvest Soul or
observation, `fixture_failure` preserves both actors' connection, life, world-removal,
AI and teleport state, health, position, aura IDs and available boss state before
cleanup resurrects or logs them out. It survives cleanup and resets at the next run.
Native Lich King and Terenas snapshots also record engagement, combat, victim slot,
health and current spell. A forced `IN_PROGRESS` boss state alone does not prove
that the outside anchor actually engaged the native boss; inspect these facts when
comparing control failures with later diagnostic runs.
An empty death list alone cannot rule out a lost actor; use this terminal snapshot
to distinguish a dead actor from one that is disconnected or leaving the world.
None of these diagnostics changes a verdict or makes a failed control acceptable.
Each selected scenario always runs both controls. These probes establish specific
mechanics only; they do not certify an entire Lich King kill, heroic Frostmourne,
Val'kyr rescue or spirit handling. Release acceptance requires passing campaign
receipts for the intended encounter scope. Existing live enablement, adding these
gates or passing their verdict tests does not establish that runtime evidence.

Every normal case and negative control must pass. A missing boss, stalled bot,
absent slimes, insufficient samples, login failure or unproved cleanup fails the
gate. Poison samples more than 200 ms apart cannot certify a crossing. Controls
prove sensitivity to these disabled behaviours, not detection of every possible
raid regression. The scripted leader's ordinary AI is fenced; the measured bot
keeps its stock AI. Valithria uses a holy paladin assigned to the dragon and a
restoration druid reserved for the raid, held at 65% health beyond heal range;
this exercises the stock heal-reach competitor without changing its thresholds.
Fixture health/mana reserves are refilled during observation
(never Valithria's HP, and never the recorded damage counters); these are
mechanic integration checks, not DPS, healing throughput, full raid-clear or
difficulty-parity claims. The initial suite uses 10-player normal difficulty.

The training-only hazard seam supplies the synthetic owner and same-account
members in place of the live guild roster. The real scan, reconciliation,
playerbots movement callbacks and navmesh execute unchanged. Guild roster
discovery and production scheduler integration are outside this gate.
The filter serves only bots whose master is the owner, a game client: their AI
takes a turn every `Playerbots.ReactDelay` (0.1 s). Under a bot master
playerbots waits 1-3 s between turns out of combat (`GetReactDelay`), which no
member of his group meets, so between teleports the Living Poison case holds its
leader as a self-bot (its own master), which playerbots counts as a game client
master; a self-bot's teleport waits for a client's acknowledgement, so the
leader is an ordinary bot while it moves. Under a game client master
playerbots also gives the combat engine `avoid aoe` (`Playerbots.AutoAvoidAoe`),
which runs the hazard exit; the fixture's engines are built under a bot master,
so the case adds it. A Sludge Belcher patrol pulls the leader into combat
about 55 s in, so the crossing under way then is made in the combat engine. The negative control keeps a bot master and neither.

Reports and polled native observations go under `<data>/runs/*-raids-*/`.
`report.json` includes candidate revisions, binary/layout hashes, all selected case
verdicts and shutdown confirmation. The native `OnHeal` hook counts the core's
effective health gain; neither a requested heal nor an action success counts.
`dojo raid status` reports the current token and observations; `dojo raid abort`
requests fixture cleanup. A failed cleanup refuses further scenarios.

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
    hits on members not the tank.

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
  `at=end` line shows them as last read while she fought.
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

### A fall through the floor, and a death at a chosen spot

Every five-man run is watched for members that fall through the floor (`src/Runtime/DojoFellWatch.cpp`;
`src/Lib/DojoFell.h` says what counts as a fall). A member is read once a second, and four lines come of it:

```text
dojo_fell       instance= map= player=<guid> x= y= z= from_x= from_y= from_z= off_ms= dead=0|1 move= move_off=
dojo_under      the same fields, then ground_z=<height>|na
dojo_lower      the same fields, then leader_x= leader_y= leader_z= path=<type>
dojo_fell_watch instance= map= player= from_ms= to_ms= readings= gap_ms= blind_ms=
```

- **`dojo_fell`:** off the navmesh and more than 30 yd under the place it last stood on it. `from_*` is that place,
  `off_ms` the time since, `move` the last action it ran there and `move_off` the last one at the first reading off it.
- **`dojo_under`:** the same at 8 yd, since a member that walks back up, or is brought back, often never gets to 30.
  `ground_z` is the ground the map data shows about the spot: a ledge without a navmesh is no fall.
- Both need two readings in a row, or one of a dead member, and come once until the member stands on a floor again.
- **`dojo_lower`:** alive on a floor more than 3 yd below the party's leader, who stands on a floor within 40 yd sideways,
  in two readings in a row, and the navmesh knows no whole way up. `from_*` is where it stood before it came down, `move`
  its last action there and `move_off` the first one after it. A `from_z` no higher than `z` means that the leader went
  up. `path` is the core's path type: 4 ends short of the leader. The path is asked for once per stay below the leader.
  A stay ends when the member is level with the leader again, and one that steps more than 3 yd down from the highest
  place of its stay starts a new one. The falls bar doesn't read this line.
- **`dojo_fell_watch`:** one per member and stay, at the reading after it left the instance: from when to when (unix ms) it
  was read, how often, the longest time between two readings, and the longest time without one that could tell (no floor
  known yet, or carried). Without this line nobody watched, and no `dojo_fell` line means nothing.

The lines only report. No dungeon's judge reads them, and they change nothing in a run. `realm/falls.py` holds the falls
bar and its limits for the gate that asks for zero falls. It takes the number of runs the gate should have, and fewer are
no data. A ledge is judged from one moment, so a person reads every ledge the bar names.

**What stays unseen.** Members sink at walking speed, about 7 yd/s (calculated over every phase of the one-second clock):
- a member that keeps sinking has its `dojo_under` line after 2.2 to 3.7 s where nothing lies under the floor, as under
  Rom'ogg's room. If a regroup, a raise, the way out of the instance or the run's end comes first, there is no line;
- where a second floor lies under the first, it stands on that one while it sinks past, and the count starts again. So
  under Karsh, 24 yd over a real floor (z 72), it gets no line within 6 s, and 7.6 s at the latest. In the Throne of the
  Tides a pool does the same 8 to 40 yd under about 440 yd2 of floor, out of 2.8 million;
- a member that walks back up by itself within about 1.5 s is never seen, from 3 s on always;
- one that stays or dies less than about 8 yd down (13 yd at worst, because a floor up to 5 yd away still counts as its
  floor) gets no line;
- a member that lands on a lower floor stands on it. The ground under Blackrock Caverns has a navmesh in 8 of its map's
  9 tiles, all but the one of Rom'ogg's room, and so has the ground under the Throne of the Tides and the Temple of the
  Jade Serpent. A member put down there at once, instead of sinking past the marks, gets a `dojo_lower` line at most.
  Use the bar in another room or dungeon only with that in mind;
- `dojo_lower` misses a leader that comes down itself, a member that dies within the first two readings, and one whose
  leader walks on to a place without a way after the question was asked. A way of more polygons than the core looks at
  (148 with playerbots) counts as none;
- ground, steep ground and water count as a floor, slime and magma don't. A sheet of slime lies 25 yd under Rom'ogg's
  room and hid falls over it for 6 to 8 s; at the Throne's entrance the navmesh has nothing but water;
- water excuses nobody: the core knows of swimming only from a client's movement, and a bot has none. A bot that dives
  more than 8 yd under its last floor gets a line.

`dojo killat start <instance> <name> <x> <y> <z>` puts one bot down at a spot and, once it stands there, kills it without
an attacker and without wear on its gear. It takes only a playerbot nobody plays, alive, of the party in the five-man
instance the command names, and leaves the self-res it has. Each step is written before it happens:

```text
dojo_killat instance= map= player= state=placing|strike|struck|failed x= y= z= [dead= spirit= self_res=<spell>] [why=]
```

`struck` says what came of it; `spirit=1` is a priest in Spirit of Redemption, who isn't dead yet. A run with any of these
lines is the harness's doing: the shared reader gives it no data unless its caller expects them (`runs.pair`). `dojo
killat status` says `state=idle|placing|done|failed` and why it failed.

**The watch's control, once per build** (`falls.control`; `realm patrolrez --only control` runs it): two bots killed under
Rom'ogg's room, neither of them a holy priest. In Spirit of Redemption one isn't dead yet, and the control says no.
- One at 150.4 933.7 -489.1, where a wrong order once led. It must get a `dojo_fell` line with `dead=1`, and a
  `dojo_under` line whose `ground_z` is that ground.
- One at 150.4 933.7 176, 15 yd under the room with nothing below. Its `dojo_under` line must count, so its `ground_z`
  must not lie under its feet.

### A death beside a patrolling boss (`dojo patrolrez`)

Dungeon-clear holds a self-res beside an idle boss, raises from outside his way, and brings the party back to the entrance
when nobody can. `dojo patrolrez start <instance> <case>` sets that up in Blackrock Caverns, where Rom'ogg walks a closed
round of 87 s (`src/Lib/DojoPatrol.h` holds the cases and the order of the steps, `src/Runtime/DojoPatrolRez.cpp` the
world side). It takes a party of five bots in an ordinary `brc` run, one case per run:

| Case | Who dies, and where | Rom'ogg at the blow |
|---|---|---|
| `H` | the shaman, on a node of his round | 2 to 5 s from having the spot within 23 yd |
| `R1`, `R2`, `R3` | the tank, where members died in three earlier runs | 20 s or more from it |
| `R4` | the tank, where no raise from outside his disc reaches | 20 s or more from it |

The steps are `waiting` (the run on, all five there, alive and out of a fight), `gathering` (the run paused, the packs on
the entrance's side of his room taken away, the five set down outside his disc), `ready`, `striking` (the run goes on and
`dojo killat` kills the member) and `watching`, 240 s, or until the next pull in `R4`, 610 s at most. A step that can't be
done ends as `failed` with its reason, and the run goes on; so does one in which anybody fights before the blow. The
lines:

```text
dojo_patrolrez_step instance= case= ms= unix_ms= state= why=
dojo_patrolrez      instance= case= ms= player= alive= spirit= hp= mana= x= y= z= path_yd= fighting=
dojo_patrolrez_boss instance= case= ms= alive= x= y= z= node= victim= victim_player=
```

The last two come once a second while it is watched; `path_yd` is the member's distance from his round, and
`victim_player=0` marks a pet's number, which can be a member's too. `stop` ends a case at any point, `status` says its
step.

- `realm patrolrez [--only CASE]` runs the fall watch's control, then the cases, on a stopped realm, seed 1, one run each,
  in a folder of its own. The control fails only when the watch had a poll's time after both kills and still missed one.
  A failed case never runs again on the same commits, whatever else changed since. A pass counts only where nothing else
  did: after a new provision, a build of the same commits or with another judge the case runs again, and the report says
  what differs. A case without data runs again; twice in a row stops the session, over every session of the build since
  the last `--go-on`. A run in the wrong gear, at other settings or with another run's record is no data that a person
  looks at first. The report says "passed" only once the control and all five cases have passed on the build, and names
  those that have not run. At least one of `R1` to `R3` must have passed by a raise from outside: three regroups show
  nothing of dungeon-clear 0047, and the report says so.
- An attempt that ended before the command had judged it (Ctrl+C, an RA error, no END line, a killed runner) is read from
  its session's logs: a contact they show broken is a fail for good, and nothing in them is a pass. Where one of the two
  logs is missing, or a line that matters was cut short, a person looks at it first, and the refusal names it.
- A world that ended by itself or hung stops everything, by the sets' own rule and code: the end is kept in `state.json`
  before the guard's file is read, and only a hold of an attempt that had no record yet excuses it. After that, on any
  build, and after a run's end nobody knows, the next start needs `--go-on "<reason>"`. The report names each end with its
  place and time. A reason given on one build doesn't clear what another build stopped for. A folder without a
  `state.json` is named with what it holds and needs a reason once; one whose `state.json` is torn, or has a field that is
  null or unknown, stops every start, and so does one under another name: its `state.json` says what it is.
- A dungeon-clear test run gives up after 60 s of pause, and waiting for his place can take longer. So these worlds get
  `DungeonClear.TestRun.PauseGraceS = 300` through their environment (`AC_DUNGEON_CLEAR_TEST_RUN_PAUSE_GRACE_S`), which
  the core asks before its files. The realm's file says 60 at every moment: the preflight and `realm sets`, `realm diag`
  and this command refuse any other value and a file that names the key twice. It is one of the settings that
  `world.start` takes for one world alone (`FROM_ENV`, with 300 as its only value; see `realm brc-control` below): they
  are written down beside the PID record, `realm world-status` prints them, and no command joins such a world, or one of
  which nobody knows what it was started with.
- Nothing but a run's record says which limit a world works with. So each new world plays one short run first (the
  read-back), and no case begins in it before that record says 300; each case's own record must say it too. The shared
  reader gives a run whose record names another limit than 60 no data (`runs.pair`), and in `realm diag` a try whose
  record doesn't say 60 is a harness fault.
- `realm/patrolrez.py` judges one case from these lines, dungeon-clear's log and the run's record. The first contact with
  Rom'ogg after the blow must come after all five stood alive outside his disc. For 30 s after that it must be the tank's
  own pull and no pet's, with all five alive: whoever else he meets then is still on a walk that the raise left behind.
  Later anybody may begin it, a pet too, if all five are alive and nobody is more than 36 yd from the tank, in three
  dimensions. He walks his round and goes for whoever is next: in 21 tries of 2026-12-31 the tank made the first contact
  6 times, and nobody on the floor stood more than 29.1 yd from the tank. Such a contact goes to a person if the party
  was resting or looting (`round-join from=rest`, `from=loot`) or no line says what it did. `R4`'s pull after the wait
  goes by the same rule. The verdict lists every contact: which member, when, how far from the tank, and whether it was
  the raised one or the raiser.
- Whatever an intact line after the blow shows broken is a fail, and no gap, later failure or stop of
  ours undoes it; of an attempt the machine's guard held, only what broke before the hold began counts. A run that ended
  before the answer goes by who ended it: dungeon-clear giving up is a fail, our own stop is no data, and an end the
  list doesn't know is no data that a person looks at first (`ask`). A world that is gone without the runner's or the
  guard's own record of stopping it crashed (`crashed`): never a pass, and nothing runs again before somebody has read
  why. Without a record the log names the party, and the blow's line says which member died. A holy priest in Spirit of
  Redemption (`spirit=1`) is not alive. A fail rests on whole lines that agree: where a line that was cut, is missing
  or is there twice could have said otherwise, or the log shows two regroups and the record one, a person looks.
- A run whose blow fell holds `dojo_killat` lines, so no dungeon's judge reads it. One that failed before it, and the run
  that reads the limit back, hold none; a set reads its own folder alone.

### Throne of the Tides gate: the judge

`realm/tott.py` judges the Throne of the Tides gate from its pre-registered bars, G1-G12 and the checklist C1-C7, the
way `brc.py` judges Blackrock Caverns; the parts both share (the `key=value` line contract, runs, the boot log, and the
load, clears, fight-length, deaths, not-trivial, stimulus and XP bars) live in `realm/gates.py`, and `gates.judge("tott"
| "brc", ...)` picks the dungeon. `judge(set_82, set_80, stimuli, boot, ids, counts)` reads mod-leeroy's
`tott_encounter`, `tott_enslave` and `tott_enslave_end` lines and the observer's `dojo_tott_fight`,
`dojo_tott_neptulon`, `dojo_tott_mech`, `dojo_tott_enslave`, `dojo_tott_flat`, `dojo_tott_regen` and `dojo_tott_stim`
lines, whose fields the module's docstring fixes. A clear is the instance's own four boss states done (the mech line's
`done_mask`), never dungeon-clear's `bossesKilled`, which counts objectives. G1's `counts` are the installed rows' sizes
the dry run printed; without them G1 is `no data`. Ozumat has his own floor (no kill under 110 s: his first phase is
fixed at 96 s), and G12 names O2 once three set A kills miss it. C1 reads every run: door 1's samples begin with the
first invaders, before the first boss, so a run without one is unread. C2 and C3 read the runs that got there (rule E,
see Blackrock Caverns' judge): a run that ended before the defense system was used or before the fourth sentry died is
left out and named, at least nine of set A's ten have to be left, and one that tells of that point or of anything behind
it (`COURSE` and `TOLD`: the event's progress and next steps, a sentry, a door, a later boss, his spells and his
victims, a mob's entry, the deaths of four sentries; and dungeon-clear's record: the mobs that it names, by `MET` too,
and, by `STEPS_DONE`, its `bossesKilled`, which is 5 once the defense system is used and 9 once the sentries are dead)
did get there and is unread. A run closed before the corruptions' 120 s reading after door 4 opened got there without a
reading and still makes C3 `no data`. C3 also takes S4's restart line, or its prep's when door 4 stayed shut. A failed
prep ends its stimulus run with an error; its line fails C3 in the sets all the same, as any failing line of the build
does (below, "The dungeon gates' sets"). G7's bars over every kill, G12 and C4 need their kills in nine runs too, and C5
needs nine that engaged Ghur'sha. A run whose lines a bar needs are unusable is unread the same way (G7 and G12 need the
fight lines, which carry every kill-pull reading), and a known fail beats `no data`: a count the unread runs could not
rescue, a read run failing an every-run bar, or one part failing while another has no data fails the bar; the median
bars (G4-G6) stay `no data`. In every dungeon's judge a pull whose end line is lost, or that was still open as the run
closed, may hold one more wipe or kill of its boss than the lines tell. So G5 passes neither its deaths nor its wipes
when such a run could still fail them, and names the count (`with a pull whose end is lost`); what the lines do tell
still fails it. The counts of casts, the members charmed as Ghur'sha ended, the Enslave lines and the stimuli's
`left_over`, `forced`, `missed`, `member`, `gained5` and `paying_kills` are read on their own: one that cannot be read
takes a pass away and hides no fail that other lines show, but a run's Enslaves are read only up to its first bad
Enslave line. A run's `done_mask` must name exactly the bosses with done lines, and Ozumat needs a fight line for each
engage. Ghur'sha's kill pull needs as many of his script's `tott_agony_interrupted` lines as the mech line's
`agony_interrupts`, or G7 has no reading for the run, and an Enslave may run past 20 s by Ghur'sha's update interval
when it ended, at most 500 ms (his script ends it at that update). A bar that passes on zero hits or heals (Geyser, Dark
Fissure, Absorb Magic) needs the cast to have begun: a clean kill with none begun is no success and no miss, and one
whose casts can't be read leaves the bar without data. C5 likewise needs a run that reached Ghur'sha and a member
charmed as he ended. The 20 s bar needs an Enslave the observer timed in at least one run, and names each run whose
lines tell of one it never timed: no data, never a pass. The count behind a bar that wants a 0 must also be shown to
count (rule H, registered 2026-12-24), or its pass is `no data`; a fail stays one. `geyser_hits`, `fissure_streak_s_max`
and `absorb_heal_pct` (G7) and `stall_samples` (C2) have to be above 0 once in the build: in a line of either set, or in
a mech line of a stimulus's instance. A run needs two seconds of `before_ulthok_samples` (C2) and a corruption seen
before door 4 opened (C3), or it is unread there; so is a phase 3 of 0 ms with dealers in it (G12) and a longest Enslave
of 0 ms beside any Enslave line (G7). Where dungeon-clear's own record says that a run ended in a stall (`stallAtEnd`),
`stall_samples` has to have one too, or C2 has no data, as it has none beside a record without that field. G5 passes
only if each run's lines agree (`gates.ends`): the script's wipe lines with the observer's fight lines per boss, the
engages with the ends, the members missing at a kill with its deaths, and the deaths that an event inside a pull tells
of with those at its end. So in every dungeon's judge a pull without its end takes G5's pass even where it could not
decide the bar, and a run that ended on a boss isn't left out of his bars. Every counted Enslave must also be broken by
damage, in every run, killed or not: the member at half health and free before the 20 s timer. Not counted, but listed
by run with the reason: a member taken at half health or less (Ghur'sha lets go of it at once), fewer than two living
free non-healers at any point, and an Enslave that ended because the member died or left, he died, or the fight or the
run ended. A Ghur'sha kill without one counted Enslave has no reading. An unbroken one is named with its cause, which
changes no verdict: `level` when the free non-healers had the member as their target in at least 90% of the looks (one a
second, from the third second on), `R8` under that, and `too short to tell` from fewer than three looks. One that ended
as `charm_gone` fails even without the observer's line, which may lack there, so the number of free non-healers is then
unknown (the strict reading). An Enslave still open at Ghur'sha's wipe or done line lost its end line, which his script
writes first: the run has no Enslave reading then, but an unbroken one before that line still fails, and what comes
after it is not read. Ozumat's end readings come from the last second before his beaten blow, which strips Tidal Surge 3
s before his done. G12 reads no reach in a kill with no damage dealer left, but still its phase 3 time. S3 is one quick
kill of each boss within 5 s of its pull (Ozumat's: of phase 3); a slower kill reads nothing. Its Ozumat kill also
proves that he and his sappers do not heal themselves, as a creature out of combat does (a third of its health every 2
s): each is halved and read 3 s later, and health that went up fails G9. G10 judges `gained5` alone, a member's share of
each kill as if five members were alive (`Tjs::Gained5`, from the rate the core shows just before each payment), and
only of members that missed no paid kill (rule D): the core pays the living more while one is dead, so what each was
paid is printed, never judged. It prints how many of the run's paid kills each member left out has missed, and with
nobody left it is `no data`. Its lines have to name five different members, 1-5: a missing line, or one that names none,
is `no data`, unless another member fails. G8 prints how often S2's pull was forced, which is no bar. It fails closed
the same way, and C6 (Tidal Surge's flat amounts) and C7 (Ozumat's reach) are reported, not judged.

### Throne of the Tides gate: the observer

mod-dojo's `src/Lib/DojoTott.{h,cpp}` writes the judge's ToT lines: one formatter per line kind, and a run
(`Dojo::Tott::Run`, with native tests) on the pull tracker and boss watch it shares with Blackrock Caverns
(`src/Lib/DojoDungeon.h`). The shared fixture `modules/mod-dojo/tests/fixtures/tott_lines.jsonl` holds one case per
line kind: the native tests format each case byte for byte, and `dojo/tests/test_tott_lines_golden.py` reads each line
back through the judge's parsers, with the mech fields in `MECH_FIELDS` order. `src/Runtime/DojoTottObserver.cpp`
(training builds with offline acceptance, registered with raid acceptance's scripts, since ToT's scripts are
mod-leeroy's) writes them to `Server.log` under `module.dojo`. As the Blackrock Caverns observer does, it opens a run
for each map 643 instance on the first player entering, with `dojo_tott_open instance=<id>`, and closes it with the
mech line on the last player leaving (out of the world counts as gone) or the map unloading (with a warning); a party
back in a closed instance opens another run, with another open line under the same instance id. As there, the boss watch
starts from the states at that entry, here with the event progress (past the defense system's use at the entry, that use
is not this run's), and a pull's engage is read up to a second late. The two lines bound a
run's span as `dojo_brc_pool` and `dojo_brc_mech` bound BRC's: `runs.spans` cuts either dungeon's spans by its
(open, close) tags and `runs.pair` pairs them with dungeon-clear's records (`realm sets`, below, under ToT's table
`sets.TOTT`). An instance whose spans are each whole (the party left the map and came back: a full-party release, a
recall) is named `split: the party left the map and came back (N spans)` (`runs.SPLIT`, every dungeon) and, as any
record without its one span, gets no lines.

Each second, on the instance's own map update, it reads the four encounter states and a sample: the event progress
(instance data 4), doors 1 and 4, each living boss's health, whether Erunak has turned friendly, Neptulon's health,
whether Ozumat is attackable (alive and selectable) and his combat reach, whether every living player has Tidal Surge
(and who lacks it),
the living players, the living damage dealers, the charmed players, the living free non-healers with each one's attack
target, whether any dungeon-clear bot is stalled, and the living Unstable Corruptions
(spawns the instance script despawns and respawns under the same spawn id). The hooks add Waterspout Shield's casts,
Shock Blast's kicks (the school lockout tells a kick from the cast's other ends, as for Corla), Unrelenting Agony's
kicks as Ghur'sha's script counts them, Geyser Eruption's and Dark Fissure's (76085) hits on players (before absorbs),
Absorb Magic's heals on Ghur'sha as cast, each of those three's casts as it begins, players' and their pets' damage to
Ozumat, Erunak's hold (76616) with his health as it ends, Enslave and
Tidal Surge as auras, Ghur'sha's update interval, deaths (the sappers', the sentries', Ghur'sha's and Neptulon's),
the players' deaths and raises, every hit on Ozumat (for his beaten blow as it lands), and
kill XP for the xp stimulus. Unrelenting Agony is an instant self-aura that no kick cancels: his script ends it on the
hit of any spell with an interrupt effect while it runs and logs `tott_agony_interrupted`, and an instant spell's hits
come before its cast hook, so a landed hit (not missed or immune) in the tick his Agony ended is that kick; the judge
checks the count against the script's lines. A spell that makes its caster cast 32747 Interrupt (Hammer of Justice,
Silencing Shot, Maim and Feral Charge's bear form) ends his Agony too, even when the spell itself missed, so both the
script and the observer count it as a kick (accepted, PM 2026-12-21). Two rare cases make the counts differ, and that
run's G7 then has no reading, never a pass: a pet's interrupt (a Felhunter's Spell Lock) on the Absorb Magic cast
Ghur'sha starts in the map update his Agony ends, which the observer counts and the script does not; and Agony's own 10
s expiry while his script still holds it running (its end event held over 4 s, as at a wipe), after which the script
counts the next interrupt hit and the observer does not. A tick handles the boss events before it reads the sample, so a
boss's done second is not one of its pull's samples. Ozumat's end readings (`neptulon_alive`, `surge_all`, `p3_dealers`,
`p3_dealers_hit` and the Neptulon line's lowest health) come from the last second before his beaten blow (the first
sample that finds him alive at 1 HP), which strips Tidal Surge from every player three seconds before his done; without
a blow seen, from the last second before his done. Every hook returns at once off map 643. Its ids are in
`Dojo::Tott::Id` in the Lib, and `dojo/tests/test_tott_ids.py` checks the copy against mod-leeroy's scripts,
`LeeroyTottPolicy.h`, patch 0094 and the judge; it also checks that each creature and door the observer reads by
instance data is registered under that data in `Instance.cpp`, and that the instance's encounter names are the judge's.

The bosses' own counters come from their kill pull: each starts afresh at the boss's engage and is kept at its kill, so
a wiped pull adds nothing. They are `nazjar_shields`, `geyser_casts`, `geyser_hits` and `shock_interrupts` (Naz'jar),
`fissure_casts` and `fissure_streak_s_max` (Ulthok: each fissure ticks as its own caster, and a player's streak is the
larger of two
readings, each a run of hits within 1.5 s of the one before: one fissure's ticks on him, and the whole seconds his hits
from any fissure span, plus the first. A player who steps from one fissure into the next keeps his streak, and a second
spent in two overlapping fissures counts once, whatever the offset between their ticks), `erunak_release_pct` (his
health, rounded to nearest, as his hold ends), `erunak_friendly`, `absorb_casts`, `absorb_heal_pct` and
`agony_interrupts` (Ghur'sha), and `neptulon_alive`, `surge_all`, `sappers_killed`, `p3_ms`, `p3_dealers`,
`p3_dealers_hit` and `ozumat_reach` (Ozumat; the Neptulon line, after each of his fight lines, carries the pull's lowest
Neptulon health, rounded down, 0 if he died). `p3_ms` runs from the second before Ozumat is first seen attackable to the
first second his beaten blow is seen (to his done if none is): it errs long, by under two seconds, so a phase 3 over 90
s never reads under it; the three seconds after the blow are his outro. His script caps every hit after the blow to
nothing, so `p3_dealers_hit` stops at the blow too. The rest cover the whole run: `enslave_ms_max` and
`enslave_update_ms` (the longest Enslave, and Ghur'sha's update interval it ended in: his script ends it at his first
update 20 s in; one still on at close ends then, with 0), door 1 sampled outside Ulthok's fights, the defense system and
Ulthok's summon (transitions after the first reading only, timed from the second before the use was seen, so it errs
long) and the stalls between them (one already on when the use is seen counts), door 4 timed from the fourth sentry's
death (opened only if it was seen shut at the sample before), the corruptions read at the first samples 65 s and 120 s
after door 4 opened (`corruptions_read` once both are taken), the players charmed at the last second before each of
Ghur'sha's ends (`charmed_at_end`), and the longest a player stayed charmed after his kill or wipe, read long: from his
death (a wipe: the second before it was seen) to the first second the player is seen free, or to the run's close if
never. Three more say what a 0 among these rests on, which the judge wants shown (C2, C3):
`before_ulthok_samples`, the seconds between the defense system's use and Ulthok in which a bot running dungeon-clear
had its stall reason read (for `stalls_before_ulthok`), `stall_samples`, the seconds of the whole run in which that
reading found a stall anywhere, so that it can find one at all, and `corruptions_before_max`, the most corruptions
alive at one look before door 4 was seen open (for the readings after it; not the last look, since the party can kill
them all just before the fourth sentry falls).

At an Ozumat kill it writes one
`dojo_tott_surge pull= lacking= player= spirit= died_ms= raised_ms= renewed_ms= blow_ms=` line for each
member who was alive without Tidal Surge at the last reading before his beaten blow: whom `surge_all=0` stands on. A
death takes the surge off, and the script gives it back up to 500 ms after a raise, so a reading can fall between the
two. `died_ms` and `raised_ms` say how long before that reading the member last died in this pull and was raised after
it, `renewed_ms` and `blow_ms` how long after it the surge came back and the blow landed (timed as it lands, in this
line only). Each is `na` when it was not seen; a 0 is the reading's own world update. `lacking` is how many such lines
the kill has, so that a lost one shows. `spirit=1` is a priest in Spirit of Redemption: dead, though the core has them
alive for its time, with no raise to see.

A kill with `surge_all=0` fails G7, but for one case (PM, 2026-12-25 and 12-31): the surge was missing only as after a
raise. Then the kill is neither a miss nor a reading, G7 has no data, and a person reads the kill; Neptulon and the
sappers are judged in it as in any other. The kill's own lines have to show all of this, or the fail stays:

- as many whole lines as their `lacking` says, one a member, and no other line of the run damaged, nor any count of its
  mech line;
- without those with `spirit=1`, who are excused as they are, at most one member;
- who died in this pull and was raised before the reading (`died_ms` and `raised_ms` read): no longer before it than
  the pull lasted, and with a death at the kill's own end line;
- whose surge came back, or whom the blow found, within 500 ms of the reading (`renewed_ms` or `blow_ms`), the script's
  renewal;
- and with `raised_ms` plus the smaller of the two at most 750 ms: that renewal and 250 ms for a step of the server's.

A kill with `surge_all=1` and any `dojo_tott_surge` line, also one that lost its front, contradicts itself, for both
come from the same reading: G7 has no data then either.

Beside the script's own Enslave lines it writes one `dojo_tott_enslave` line as the aura goes: the fewest living free
non-healers there were, and how often one of them had the member as its attack target. Every boss pull also ends in one
`dojo_tott_end` line (kill, wipe, reset, lost or unknown, its time, the boss's last health while it fought and the
members alive), for reading a lost pull. The stimuli's gates ask for one of each pull that a stimulus makes; every
other bar reads it only as a trace of how far a run got.

`dojo_tott_trash instance= event= entry= spawn= ms=` says which of the dungeon's own mobs fought the party, and when
(`ms` into the run), so that a short try at a boss shows whether a patrol was in it. No bar counts it, but the judge
reads it as a trace: a fight with a Tainted Sentry, Ghur'sha or Erunak shows that the run got past the defense system,
and four sentries' deaths that it got to door 4. The events:

- `join`: the mob starts on a player or a player's pet. One that starts on somebody else joins at the first reading,
  one a second, that finds it fighting the party.
- `died`: it died in that fight.
- `left`: it no longer fights the party, but didn't die in the fight: it evaded, despawned, or the party got away. Read
  once a second, so it comes up to a second and one world update late.

A mob that is already fighting gives no second `join`; one that left and comes back begins another fight, with another
`join`. A fight still on as the run closes has no last line. A spell on its way begins no fight before it hits. Bosses
get the line too: a boss's `join` is his engage on the same clock, which the script's own engage line doesn't give
(Erunak's for Ghur'sha's fight). Summoned mobs give no line. Ulthok and Ozumat are summoned and give none.

Seven more lines say what Ozumat's fight did to the party, in a lost pull as in a won one, and one what is left of the
hall before Ghur'sha. No judge reads what they say, and they have hooks of their own (`DojoTottWatch.cpp`). But that one
stands there tells that the run got to Ozumat, or to Ghur'sha, so no late bar leaves that run out. Each begins
`instance= pull=`; `ms` is into the pull, which begins and ends with the reading, one a second, that finds it on or over.

- `dojo_tott_hurt phase= player= from= spell= hits= damage= hit_max=`, as the pull ends: what one member took from one
  source in one phase (2 from Ozumat's arrival, 3 once he can be attacked). `from` is the attacker's creature entry, 0
  for a player or nobody. `spell=0` is melee, `na` damage the core named no spell for. `damage` is the health it cost,
  so a killing blow counts up to the health left; `hit_max` is the hardest hit in full.
- `dojo_tott_dealt phase= player= to= hits= damage= hit_max=`, as the pull ends: the same for what a member, pets and
  totems included, dealt to one kind of creature, by its entry.
- `dojo_tott_pace player= s= moving= idle=`, as the pull ends: of the `s` readings, one a second, that found that member
  alive in phase 2, those on the move and those after an idle second, in which they neither swung nor cast nor waited
  for the global cooldown or, at a target in reach, for their next swing. A tick of an earlier spell, a proc and a
  pet's swing count as nothing done, and so does a hunter's time between two auto shots. Phase 2 has some 12 s with no
  Sapper to hit (before they come, and after the last one dies), and they count too. So do a priest's as the Spirit of
  Redemption, and those of a player whose far teleport is still open.
- `dojo_tott_death phase= player= ms=`: that member died, as it comes. One who was raised can die again. A priest
  gets it with the blow, not as their Spirit of Redemption ends.
- `dojo_tott_sapper sapper= event= pct= ms=`: a Faceless Sapper `died`, as it comes; or a living one's health, `alive`,
  every 10 s and as the pull ends.
- `dojo_tott_beast beast= event= after= alive= ms=`: a Blight Beast `comes`, `turns` to somebody else, `died`, or is
  `gone` without dying. `after` is the player it is after, `pet` a member's pet, totem or guardian, `npc` any other
  creature, `na` nobody; `alive` the Beasts alive then. Those that go with a wipe give no line. A kill despawns them 3 s
  before the pull is over, so each living one is `gone` then.
- `dojo_tott_puddle player= s=`, as the pull ends: the readings, one a second, that found that member in a phase 2
  Blight of Ozumat, by a hit at most 0.6 s old. A Blight hits every half second, and what it leaves stays 6 s on whoever
  walks out, so the aura alone wouldn't tell.
- `dojo_tott_hall alive= dead= absent= living=`, as Ghur'sha's pull begins: the hall's ten mobs before him, with the
  living ones' spawn ids. `dead` counts those seen to die since the map was made and not alive again; their bodies are
  gone minutes later. All others are `absent`: not in the world, or a body nobody saw die. So the hall is cleared only
  with `dead=10 absent=0`.

### Throne of the Tides gate: the stimuli

`realm --layout <layout> tott-stim` runs the gate's in-world stimuli S1-S4 and S6 (G8, G9, G11 and C3's S4 half) with
the Blackrock Caverns stimuli's rules, above: the OfflineAcceptance build, mod-leeroy off (its Throne of the Tides
scripts are registered whatever `Leeroy.Enable` says), the same refusals, the human fixture (alone, except S6's four
playerbots from the synthetic RNDBOTDOJO account), and the live realm
asked for 0 players before each boot. Both share one runner, `realm/stim.py`, which takes a dungeon's table
(`brc_stim.DUNGEON`, `tott_stim.DUNGEON`): its native command, its boots in order, its gates and its judge. Throne of
the Tides needs three boots, because a normal dungeon keeps one saved instance a character and S2 and S4 each restart
into their own:

- `before-restarts/`: `wipe` (S1), `quickkill` for each of `nazjar`, `ulthok`, `ghursha` and `ozumat` (S3), then
  `restart-prep`, which leaves the fixture saved where the defense system is used and Ulthok not yet summoned;
- `defense-restart/`: `restart <instance>` into that instance (S2), then `sentries-prep`, which leaves him saved in
  another with the four sentries dead;
- `sentries-restart/`: `sentries <instance>`, door 4 and the corruptions after the restart (S4), then `elevator` (S6),
  last because its party and the fixture's PlayerbotMgr carry the most new cleanup: a failure there costs no other
  stimulus. Its report says what each member was doing at the trigger (`party_at_trigger`) and once the leader is up
  (`party_leader_up`): health, mana, sitting, a bot AI that waits 5 s or longer, and its last action. No bar reads it.

Each goes through the native `dojo tott start <stimulus> <token> [boss | instance]` and `dojo tott status` (one
`dojo-tott {json}` line, the BRC fields). A prep that failed is never restarted into, and the run stops there with the
gates its lines allow. When the thing a stimulus tests goes wrong, it writes the failing line; only a fault of its own
setup ends without one: S1's second attempt does not start or last, or Neptulon never offers his gossip again; Ulthok
is gone before S2's pull; the fixture dies before S2's or S3's pull is read, `fixture_died by=<entry> spell=<id>
at_ms=<ms>` with its killer, the last blow's spell (0 for a swing) and the stimulus's own clock, unless Ulthok or one he
summoned killed him in S2, whose line then reads `engaged=1`, for that fight had begun; door 4 stays shut on the fourth
sentry in S4's prep, whose line C3 reads in this run's own report only (the sets don't, see above); S6's elevator
leaves the leader below. S1 also reads whether the wiped attempt's Ozumat is still alive as the second one starts
(`left_over`): his phase 2 then reads nothing. A stimulus has 480 s (S1 reaches Ozumat's phase 2 twice, 96 s into each
pull) before `dojo tott abort`. `tott.stimulus_gates` judges the lines; the run passes only if G8, G9, G11 and C3-S4
pass, every stimulus ended clean with no failure, and the world stopped. G10 is S5's clear at level 81 in the sets
(`tott.xp_lines`). Reports go under `<data>/runs/*-tott-stim-*/`.

A creature the stimulus loads (`Map::LoadGrid`) runs its `JustRespawned`, hence its `Reset`, at its first `Update`:
in the first full pass of its dungeon map after the load, near a player or not. A dungeon map gets a full pass only in
`MapMgr::Update`'s step 2, every third world tick. Neptulon's `Reset` sets his encounter back to NOT_STARTED, so each of
his gossips (S1's two, S3's Ozumat) waits 2 s and 3 world ticks from the tick he was loaded or seen back
(`GossipSettled`). From his start to the stimulus's own wipe or kill (his beaten blow, for S3's Ozumat), an encounter
out of IN_PROGRESS with the fixture alive fails at once as `neptulon_reset_after_start`, with
`ozumat_state_after_start` naming the state it fell to, `start_undone_phase` the phase that saw it, and
`start_undone_ms` the time since his start. On 2026-12-23 the wipe stimulus (S1), in the stim run on the S3 build,
gossiped in the tick before that pass: started, set back 11 ms later, and no phase 2 (`phase2_not_reached` after
110 s). It cannot happen live: a player's approach loads his grid and runs his first update long before any gossip.

The other starts the stimuli make on a freshly loaded grid, and why each is safe without the wait:

| Start | What a late first `Reset` does | Why it is safe |
|---|---|---|
| Naz'jar's pull (S3) | `BossAI::_Reset` returns at once for an engaged boss; her own `Reset` tail still runs | it sets no boss state back |
| Naz'jar's kill in S2's prep and S3 Ulthok's prep | `BossAI::_Reset` returns at once for a dead boss | nothing of hers runs |
| Erunak's pull and blow (S3 Ghur'sha) | his `Reset` sets no boss state, but clears the release his blow set (`_releasePending`) | the visibility notify delay puts his first full pass before a proximity pull, and the forced pull is at 3 s (5/5 runs released in 11-22 ms); with no release after 5 s and 3 world ticks, `erunak_release_lost` only when the tick shows that cause (Ghur'sha still unselectable, Erunak alive and not evading, the blow at his floor), else `ghursha_not_released`; a dead fixture fails at once as `fixture_died` |
| Blackrock Caverns' bosses (`brc_stim`) | the same `BossAI::_Reset` guard; derived tails still run (Romogg's area index, Karsh's armor, Beauty's puppies and Obsidius's shadows at `JustRespawned`) | none sets a boss state back. `BOSS_RESET` is **not** in `brc_stim`'s core pins (its registration is untouched): a ToT run refusing on it is the canary, and BRC's own pins belong to its fight-from stimuli |

`tott_stim.BOSS_RESET` pins `BossAI::_Reset`'s opening (ScriptedCreature.cpp:648-656 at 020e207d), so a core move
that drops either guard refuses the ToT run. A text pin cannot say what `Creature::IsEngaged()` means; that stays a
limit.

### Throne of the Tides: the R8 capture (diagnostic, no gate)

`realm --layout <layout> tott-diag ghursha` records why no bot attacked the member Ghur'sha holds under Enslave (R8,
patch 0094) in the sets. It is diagnostic only: no gate and no verdict on the dungeon, and the registered stimuli
and judge stay byte-identical (`test_tott_diag.py` pins their files). `tott-diag ghursha nazjar` also records Lady
Naz'jar's fight (below), both cases in one boot. It runs through the stimuli's shared runner (`tott_diag.dungeon`:
one boot, one session per case; `tott_diag.DUNGEON` is Ghur'sha's alone) with their refusals, under its own rules
overlay `tott-r8-trace`:
dungeon-gate's keys plus the playerbots engine trace, `Logger.playerbots = "5,Playerbots"` (every action each bot
tries each tick, at debug, to Playerbots.log only) and `Playerbots.LogInGroupOnly = 0`. `realm/trace.py` holds the
one refusal, and `world.start` applies it after preflight for every runner that boots a world: none boots with that
overlay named or either key set unless its caller opts in (`trace_ok`), and only the capture's runner does, for its
own boots and for the fixture checkpoint's boot when none is saved yet (`offline.prepare_fixture`). It refuses a
traced `Dungeon` that carries a gate, and `tott_diag.dungeon` builds the only traced ones. The stimuli's shared runner,
the sets (`tott.sh`, the BRC and TJS chains) and the foundation's stimuli also refuse it early, before they touch the
world. The check fails closed: a missing `worldserver.conf` or `modules/playerbots.conf`,
a logger level it cannot read, or a `LogInGroupOnly` that is not one of the core's true spellings (`1`, `y`, `on`,
`yes`, `true`, any case) is refused. So a capture's configuration never reaches a gate's measurements. After a
capture, name `dungeon-gate` again and `provision --configs-only` before the next gate run.
The capture's runner also refuses, before the world, a realm where mod-leeroy may be on (`tott_diag.leeroy_refusal`):
a missing `modules/mod_leeroy.conf`, or a `Leeroy.Enable` other than one of the core's false spellings (`0`, `n`, `off`,
`no`, `false`, any case). It defaults to on, and its group rez (GroupRezJob) releases dead bots, which would end a case.
A `Leeroy.Enable` set twice is refused too: the core keeps a key's first value in a file, the check's parser its last.

The native `dojo tottdiag start ghursha <token>` puts four level-80 playerbots from RNDBOTDOJO (a prot paladin, a holy
priest, a fire mage, a combat rogue) under the human fixture, S6's way, in a fresh normal instance. The fixture is a
GM for the fight (SetGameMaster's flag on its player session: never an Enslave pick, never attacked; no faction,
visibility or security change) and stands beside the party. The bots pull Erunak (forced on the tank after 3 s),
S3's blow with the tank as attacker lets Ghur'sha go, and from then on:

- each tick, first, the end of a hold is read: on the first tick the capture sees the member free (Ghur'sha freed it
  in the map update that just ran), before the hold heals anyone, it writes one `dojo_tott_r8_release` line (the
  hold's length by the capture's own per-tick clock, the member's health and maximum health then, and who last took
  it from above half to half or less, with that one's role) and one `dojo_tott_r8_damage` line per source of damage
  on it during the hold (a pet's or totem's hit counts as its owner's; a hit of 0 counts for none). A hold still open
  at the end is written with `cut=1`. The
  damage comes from a unit hook that is inert unless the capture is watching a member of its own party, in its own
  instance, under 76207 or just freed from it;
- a freed member is then left alone for 15 s and gets one `dojo_tott_r8_after` line, at its death or when they are
  over: alive or not, its lowest health, what it lost and how much of that was the party's doing. Ghur'sha's death,
  another Enslave on it or the capture's end cuts the reading short;
- the hold keeps every living member not under Enslave whole each tick by setting its health (no spell, heal, threat
  or combat event); the member under Enslave is never touched, so the bots' damage on it is the reading, and a freed
  one is not healed in its 15 s, or nobody could die of what the party still does to it;
- every 200 ms the sampler writes one `dojo_tott_r8_party` line and one `dojo_tott_r8` line per bot (its current
  target, its victim, R8's `TottForcedTarget`, `TottEngaged` on Ghur'sha, whether the enslaved member is a valid
  enemy for it, and R8's own reasons to refuse it: within 60 yd, in line of sight, selectable) through the playerbots
  logger, in order with the engine's trace; a `dojo_tott_r8_roster` line maps each bot's guid to its role. Ids, roles
  and codes only. The sampler only reads.

It ends at Ghur'sha's death or reset, three closed Enslave windows (about 10, 40 and 70 s after his release) or 120 s,
the last two only once a freed member's 15 s are over, then cleans up as S6 does, removing 76213 beside 76207. The
fixture stops being a GM once home on map 0, and a fixture still a GM when it logs in again fails the run
(`fixture_gm_left`). `tott_diag.readings` reads the retained Playerbots.log and Server.log by the readings re-registered
after review r1 and ruled after review r2, before any run. Each whole release line is checked against the next
`tott_enslave_end` of mod-leeroy's for the same member, within 1 s, or the window reads `error: cross-check`; end lines
nothing pairs (a resisted Enslave logs one at once) are listed as `unseen_holds`. A hold the capture cuts short
(`cut=1`) lists its later end line there too: that is no resisted Enslave. A window is full when his clock reached 20 s,
and it broke when it ended early with the member alive at 50% or less. Per window: `error: no release`, `inconclusive:
unsampled` (a hold shorter than one sample: its release line and no samples), `inconclusive: cut` (cut by the capture's
end, or ended early without a break), `inconclusive: died` (the member died before the hold ended), `inconclusive:
party` (fewer than two free non-healers; these four are left out of the overall reading), `H1` (a full window in which
every free non-healer alternates `tott attack forced target` and `drop target` at least three times), `R8 works` (a
break after R8's attack, with the tank's and damage dealers' damage in the window at least half the member's maximum
health; which hit crossed half decides nothing), `inconclusive: healer` or `inconclusive: other damage` (a break short
of that, named by the largest other source of damage: the priest, or anyone else), `inconclusive: level` (R8 holds its
target but the window runs full), `H4`/`H3`/`H2` (R8 never attacks: never engaged, never a valid enemy, or forced but
never triggered), `R8 refuses the target` (forced stays 0 in every engaged and hostile sample, with the sampled reasons
counted) or `unexplained`. Each window also keeps R8's failed results, the multipliers that made its attack useless, the
healer's samples on the enslaved member and the damage by source. Overall: the first error, else the reading every
decisive window agrees on, `mixed`, or `inconclusive` (one re-run). A missing Playerbots.log, no samples or a malformed
line is an error and fails the run, never a reading. What became of the freed members changes no reading; it is the
capture's own verdict (`accepted`). A member who died within 15 s of its release with any damage by the party in that
time, or was already dead as its release was read with any by the party in the hold (printed as its own case: it was not
freed at all), means the capture is not accepted. So does a free bot, the healer included, whose current target or
victim is the freed member in any sample after the bot's second AI tick since the release, up to that member's own line.
There is no verdict while a whole release lacks its line, when none was read for its 15 s or to a death, or when a
living free bot was never read after its second tick. Every free bot is due from the release on unless its last sample
was dead, so one the samples lose leaves no verdict either. A capture runs clean only when it is accepted: one without a
verdict, for any of these reasons or because it has no release line at all, does not. Reports and `readings.json` go
under `<data>/runs/*-tottdiag-stim-*/`.

#### Lady Naz'jar's case

`dojo tottdiag start nazjar <token>` (its readings registered before any run, corrected before any data) puts the
same four, at level 80, 25 yd from her spawn along its facing, just outside her aggro of about 22 yd. If she has
not engaged after 3 s and 5 world ticks the capture forces her onto the tank, and it gives up after 10 s and 10 ticks
(after a long tick her dungeon's next full update can come on the 4th world tick: the 5th is one spare).
When she is first seen engaged, every bot's health and power are set full once, directly. The `nz_pull` line records
whether she engaged first (`early=1`, which the report names as "pulled early") and the nearest living bot's distance
(`yd=na` with none alive). The capture holds no one: it records the fight as the bots play it, through two Waterspout
shields (75683, at 60% and 30%), each with its three adds. Every tick, in order, it writes:

- the spell hooks' lines, in their order: her raises (`shield_raise wave=`, her shield cast begun, where her script
  restarts its add counter), and Shock Blast's (76008): cast, completed (each with its victim), every cancel
  (`shock_cut kick=1` when the cast's own school is locked, a kick; else `kick=0`), and kicked, naming the party member
  whose interrupt landed on her (`by=0` when nothing names one);
- `shock_failed` for a cast whose bar emptied with neither its cast nor its cancel hook: its check failed at completion
  (its victim dead or out of range), which fires no hook;
- her adds, tracked by guid once seen: each death (`add_died`) or despawn (`add_despawned`, an add gone while alive, as
  her evade leaves them), with its own wave;
- each shield's `shield_up` and `shield_down`. The down line carries the core's removal mode (`expire`, `default`,
  `cancel`, `death` and so on, from an aura-remove hook), the adds still alive after this tick's, and those of the
  shield's own wave (`wave_alive`, report-only);
- each party member's death, with her health as last seen.

The aura and spell hooks are inert outside the capture's open Naz'jar watch in its own instance. Every 200 ms the
sampler writes one `nz_boss` line (her cast bar: her generic slot, else her channel), one `nz_party` line per member
(health, power, alive), one `nz_add` line per add of hers still alive (its health, its victim, how many living members
have it as their victim) and #728's bot line per bot. It ends at the wipe, her kill (her boss state DONE), her reset or
420 s after the pull (the whole trial is capped at 600 s; the runner allows 720 s). Her evade despawns her (dynamic
respawn: her one spawn is in the default spawn group), so her absence after the pull is her reset, never a missing
boss. A dead bot never releases mid-fight: its master, the fixture, is a real player in the same dungeon.

`tott_diag.nazjar_readings` reads each shield from her raise to its down line, in log order, by its removal mode:

- `timer`: removed by `expire` with adds alive. `expire` with no adds alive is still `timer`, marked `tie=1` (the last
  add died on the tick the shield lapsed);
- `inconclusive: superseded`: removed by `cancel` with her next wave's raise in the same update (its ms, before the down
  line): her next shield's raise interrupting this one's channel (a health threshold crossed while it held). Counted
  apart, never an error;
- `inconclusive: moved`: removed by `cancel` with no such raise. The shield's channel breaks on any move of hers
  (ChannelInterruptFlags 8: a knockback, a script's move). Counted apart (`moved`), never an error;
- `inconclusive: cut`: still up at the end, or removed otherwise at the wipe or her reset, within 1 s of the end or
  with no sample of hers after it (her evade's default removal, its adds despawned). A deadline is not the fight's end;
- `handled`: removed by `default` after three add deaths since her raise, of any wave, as her script counts them; each
  death's wave is reported. Deaths are counted by log position, so an old wave's add that died in the update that
  raised her shield (logged after the raise line) counts toward the new shield. That only loosens the error guard:
  `default` itself still needs her script's third death;
- `error: shield`: any other removal. A held time of 59 s or more cross-checks the mode, and a disagreement is this
  error, with its cause named.

A timer shield is read further: `inconclusive: party` with no living non-healer in its samples, `inconclusive: no dps
samples` with no damage dealer in them, `inconclusive: level` when the living non-healers had an add as their current
target in at least half the samples, else a targeting reading, from the damage dealers:

- `drop target` when one alternates three times or more;
- `R8 named no add` when R8 named no add in at least half their samples;
- else `R8 lost to another action`, with their competing actions counted.

Then Shock Blast: casts, kicks by whom, completions, other cuts, failures, and `kicks` when at least two completed on
the tank in a row before its death. Each cast is read by its state at the death: completed on the tank by then adds to
the run; resolved by then any other way (a kick, a cut, a failure, a completion on another victim) resets it; still in
flight then neither, and is reported as `open_at_death` with its cast ms; one begun after the death is not read. Then
the healer's mana at each shield and at the first death (from the last sample strictly before it with the healer
alive; `mana` at 10% or less), and the outcome.

These are errors, in this order, before the shields' own: a missing pull or end line; a roster other than one tank, one
healer and two damage dealers; a shield sample no shield line covers, or a raise, shield or add line out of order (a
silent hook); cast lines that disagree (an outcome with no cast open, a cast before the last one's outcome, a kick's
cut without its kicker or the reverse, or her cast bar showing Shock Blast outside a cast's span; a cast still open at
the end is allowed); a kill before her second shield ended. A case that ends at a wipe or the deadline with no shield,
or at the deadline before the second shield ends, allows one re-run: `tott-diag nazjar-held` (`start nazjar <token>
held`). The re-run holds the party whole as Ghur'sha's case does, until her second shield ends, and is read for the
shields alone. Each case writes its own `dojo_tott_diag_case` line before its roster, so the readings split one
Playerbots.log by case. A case with no line reads `error: no case line`.

### Temple of the Jade Serpent gate: the judge

`realm/tjs.py` judges the Temple of the Jade Serpent gate from its pre-registered bars, G1-G12 and the checklist C1-C8,
through `realm/gates.py` as Throne of the Tides does; `gates.judge("tjs", ...)` picks it. `judge(set_86, set_85,
stimuli, boot, ids, counts)` reads mod-leeroy's `tjs_encounter` lines and the observer's `dojo_tjs_fight`,
`dojo_tjs_hit`, `dojo_tjs_xp` and `dojo_tjs_mech` lines, whose fields (Task 10's contract as the PM ruled it on
2026-12-22) the module's docstring fixes, and `DojoTjs.h`'s `Format*` writes (pinned to the judge by the shared golden
`tjs_lines.jsonl`); `dojo_tjs_open` bounds a run's span for the sets runner. G10's `gained5` is each kill's amount times
0.28 over the rate the core paid it at (`Gained5`), the share of five living members. Set A's runs 1-5 force the suns
and 6-10 the trial, and Lorewalker's bars are read per forced variant (R7): a run that told the other variant is unread
for them and named. A bar on a fight that a run may not reach reads the runs that got there (rule E, the owner's
decision of 2026-12-24): G7's, C3's, C4's and C5's bars over every kill, G12, C1's three doors, C2, C6 and C8 each need
nine of set A's ten and are `no data` with fewer; a breach fails them at any count, and a run whose lines are lost, or
that got past the fight by any trace of it (a later boss, an end line, a mob's entry, the courtyard's kills, an open
door behind it), is unread, never one that didn't get there. Each upper bound reads a kill pull only at or above its
floor (R8), and below it that run has no reading. G7 also needs S7, C1 is the AND of its set clauses and the stimuli's
`C1-S2` and `C1-S4`, and C2, C4 and C8 take their stimulus clauses the same way; G8, G9 and G11 are `stimulus_gates`'
own verdicts. The Sha's kill pull needs as many of his script's `bounds_end` lines, by reason, as the mech line's
counts, or that run has no G7 reading and is named with both counts. G10 reads each member's five-member share
(`gained5`) in every clear, skipping a member dead at a paying kill; a run that is not a clear gives it no reading, and
a variant with no judged member is `no data`, as is a clear with a member's line missing or a damaged `gained5`, unless
a judged member fails. Times from an event to one that never came read long, to the run's close, beside a flag for the
event (Liu's summon, the doors' opening). It fails closed as Throne of the Tides' judge does, and C7 (hit sizes, Mari's
reach, wading Corrupted Waters hits) is reported, not judged. C6 reads a run with a Corrupted Waters hit on a floor the
observer could not find (`waters_hits_unknown`) and none on dry floor as unread, named; a dry hit still fails it. Four
rows pass with nobody hit, so a pass needs proof that a hit would be counted (rule H, as A29 registered it on
2026-12-24): one `dojo_tjs_hit` line of the row's own spells in either set or a stimulus's instance, for Hydrolance,
Wash Away and Jade Fire (G7) and Corrupted Waters (C6). C6 needs a second one, of any of Mari's spells with
`floor_band=dry`, which shows that the floor reading knows dry floor. Without them the pass is `no data` and a fail
stays a fail; a hit line from any other run of the build is read by a person. The hit lines and the counts of these four
rows have to agree too, since one call writes both: lines that show on their own what the row forbids fail it, whatever
the count says (a Corrupted Waters hit on dry floor in set A, a fifth Wash Away hit on one member, a fourth member hit
at one time by Hydrolance, three seconds of Jade Fire in a row on one member), and lines that only say more than the
count leave the run unread for that row. For Mari's and Liu's rows that needs a boss pulled once, as a hit line names no
pull. A dry hit in set B is named beside C6 and judges nothing. C5 reads a Liu kill only with the script's
`event=beaten` line in its pull, the one line that would show a pull stuck after she was beaten. G5 passes only if each
run's lines agree (`gates.ends`), as in the other dungeons. The judge reads a kill field's `na` as None
(`tjs.KILL_FIELDS`, `LAST_PULL`; `gates`' `<kind>|na`). A boss with a done line needs every one of its kill fields. With
the fight lines usable, a boss without its kill needs `na` in the others, and its last-pull fields set exactly when the
observer wrote a fight line for it. Otherwise the run's mech line is unusable, so the run is no data for the bars that
need it, never a pass (the stricter reading, PM 2026-12-23); G2, G3 and G10 still read a done mask short of all four
that agrees with the done lines as a non-clear. The done mask is checked against the done lines first: when the
observer's last read came before a DONE the script logged, that boss's strict kill fields are `na` too (Mari's and Liu's
last-pull ones come from the cut pull) and the mask is suspect, so the run is no clear reading rather than a non-clear.
C5 names as unread a last Mari pull, or a last Liu pull that reached her beaten blow, that the script saw and the
observer did not.

### Temple of the Jade Serpent gate: the observer

mod-dojo's `src/Lib/DojoTjsRun.{h,cpp}` holds the run (`Dojo::Tjs::Run`, with native tests in `TestTjsRun.cpp`) that
writes the judge's TJS lines through `DojoTjs.h`'s formatters, on the pull tracker and boss watch Blackrock Caverns and
Throne of the Tides share. `src/Runtime/DojoTjsObserver.cpp` (training builds with offline acceptance, registered beside
ToT's observer) feeds it from the core's hooks and writes its lines to `Server.log` under `module.dojo`. As ToT's does,
it opens a run for each map 960 instance on the first player entering, with `dojo_tjs_open instance=<id>
forced=<story>`, and closes it with the mech line on the last player leaving or the map unloading. It reads the
encounter states at that first entry too, so a pull begun before the first tick and still going on at it is the run's,
from that tick on; its engage is still read there, up to a second late. Later entries change nothing. Each second it reads
the four encounter states and a sample: Lorewalker's told story, the script's Hydrolance volley, Wash Away and Corrupted
Waters counts, Mari's Water Bubble, Wash Away and reach, Liu's health and Jade Essence, Yu'lon present and beaten
(NON_ATTACKABLE), the selectable suns, any figment with Gathering Doubt, the five doors (kept by guid as they load,
with no grid load; a door not loaded is no reading), the living members, and each boss's health and distance from home
while he fights (alive, in combat, not evading; Lorewalker's health is his foes'). `door_mari_samples` and
`door_sha_samples` count the samples of doors 213545 and 213548 in their own boss's fight: a run with none and no wrong
sample has no reading of that door for C1. The hooks add the casts (Bubble Burst's start and end, Ultimate
Power, Cleansing Breath, every Touch of Nothingness pulse), the summons, the auras (with the remove mode; a creature's
evade comes first, so a reset is never a scripted remove), the deaths (with the loot and whether the kill paid), Release
Doubt's heals, the doors' openings with the bosses' states as the hook sees them, each boss's credit
(`OnAfterUpdateEncounterState`'s `updated`), and each kill's XP and rate (`OnPlayerRewardKillRewarder`, whose only user
in the dojo build it is, pinned by a test). Bubble Burst's own effect (164) takes Water Bubble off before its cast's
hook, in the same millisecond, so the bubble's going counts from the burst's start and `burst_end_to_bubble_gone_ms`
reads it as 0 when it comes before the cast's end (r1 C2). A burst without an end reads from when it was due, 4 s after
its last start, and none reads from later than 9 s after its first start: one cut and its recast are forgiven, a burst
cut again and again fails C5 even when a cast ends at last. A Mari beaten during the cast, which only a stimulus can do,
reads as stuck, because her death comes about 11 s later. Each member's death and resurrection come from
`OnPlayerJustDied` and `OnPlayerResurrect` on any map, so a paying kill's `dead_kills` counts every member down at it,
dead in the instance or a ghost on a corpse run; a member living elsewhere is not excused, and G10 judges that member
(r1 I1).

The watched spells' hits on players come from the spell-hit hooks, before armor and absorb: a hit that landed counts
even when absorbed to 0 (C6's dry-floor hits need that). The run keeps each such hit on a member and writes its
`dojo_tjs_hit` line at the damage that follows from the same attacker in the same millisecond, with `pct` from what the
member lost; damage of 0, another attacker or a later millisecond writes none. The floor band is the collision height at
the victim's x, y searched down from its z + 2 (never the victim's own z), classed by mod-leeroy's Corrupted Waters
bands about Mari's room centre, which `test_tjs_ids.py` pins equal to `LeeroyTjsPolicy.cpp` and `WiseMari.cpp`. A floor
GetHeight cannot find (at or below the core's `INVALID_HEIGHT`, the Lib's `NoHeight`) is its own band, `unknown`, never
dry, and its Corrupted Waters hits count in `waters_hits_unknown`: the judge reads such a run as unread for C6, named,
unless a dry hit fails it (r1 M3, a change to #710's contract). A pull's chains read long to its close: the earlier of
the party's wipe (a death with no member left living) and the tick that ends it; a kill closes at its tick. Without a
kill, Mari's waters, burst and chains and Liu's chains come from the last pull, Liu's `lethal_seen` with them. Each of
the 47 fields a kill pull writes (`KillOnly`, those seven included) prints `na` when nothing wrote it, so a run without
that boss's kill never reads as a measured 0, and those seven are `na` only for a boss never pulled (PM 2026-12-23).

Each boss pull ends in a `dojo_tjs_end` line right after its fight line (PM 2026-12-24). The stimuli's gates ask for one
of each pull that a stimulus makes; no other gate reads it:
`result` (`kill`; `wipe`, the whole party dead, even if it then left; `reset`, the boss gone with members alive; `lost`,
the party gone alive; `unknown`), `ms`, the boss's last health (`boss_pct`) and distance from home (`home_yd`) while he
fought, the living members (`alive`), and `evade`, the core's reason (`OnUnitEnterEvadeMode`) when he left the fight by
one, with the distance read in that hook, before he walks home. A boss who fights on after an evade clears it. On a
`lost` line `alive` counts only who was still on the map as the last one left, so it can be lower than the number who
lived.

The run setup is the observer's only change to the world. `.dojo tjs force suns|trial|clear` (console) leaves a force
for the next map 960 instance made, which takes it once, at its creation, as `DATA_LOREWALKER_FORCED_VARIANT`; the open
line names it. An instance made while the stimulus runs (`DojoTjsStimulusActive()`, from its start until its last phase)
takes none and leaves the force for the sets instance after it (r1 M4). A force still pending refuses the next (`refused
force_pending`), so a plan that never made its instance stops the runner. Each member's XP is zeroed at the member's
first entry into an instance, so a corpse run's return keeps what was gained; `ApplyLoadout` is unchanged, and
`test_tjs_observer.py` pins BRC's and ToT's golden lines and the runtime's only `PLAYER_XP` writers. The zeroing applies
to a game master too, which only the dojo's fixtures ever are (r1 M5).

### Temple of the Jade Serpent gate: the stimuli

`realm --layout <layout> tjs-stim` runs the gate's in-world stimuli S1-S7 (G7's S7 and S5 clauses, G8, G9, G11, C1's
restart and Scroll clauses `C1-S2` and `C1-S4`, C2's restart clause, and C4 and C8 at S5) through the same runner
(`tjs_stim.DUNGEON`), with the rules above: the OfflineAcceptance build, mod-leeroy off (its temple scripts are
registered whatever `Leeroy.Enable` says), the human fixture with its GM mode off (Lorewalker's wipe check counts every
player but game masters), and four playerbots from RNDBOTDOJO for S5 and S6 only. Two boots:

- `before-restart/`: `wipe` (S1), `quickkill` for each of `mari`, `lorewalker`, `liu` and `sha` (S3), `lorewalker-wipe`
  for each of `suns2`, `strife6`, `peril-dead` and `scroll-decay` (S4), `s7` parts `a` and `b`, then `restart-prep`,
  which leaves the fixture saved with Mari and Lorewalker done and nine courtyard kills;
- `restart/`: `restart <instance>` into that instance (S2), `figments` (S5), then `entrance` (S6), last for the same
  reason as Throne of the Tides' elevator.

Each goes through the native `dojo tjs start <stimulus> <token> [boss | case | part | instance]` and `dojo tjs status`
(one `dojo-tjs {json}` line). The way in is the entrance's own area trigger 7854. A stimulus has 480 s, except
`scroll-decay`, which waits out the Scroll's corpse (more than 310 s) and has 600 s. The moments a tick could miss come
from hooks that fire in the map's thread and are read in the next world tick: Bubble Burst's start and Ultimate
Power's cast (`AllSpellScript`), Intensity's stacks, Bounds of Reality and Touch of Nothingness (`UnitScript`'s aura
hook), Bounds of Reality running out (`OnAuraRemove` by expiry) and the Sha's evade (`OnUnitEnterEvadeMode`), Release
Doubt's heal on the Sha, Nothingness's hits for Touch's holders, the Sha's swings, and S6's level message at 79
(`OnPacketSent`, which sees the socketless fixture's packets). S5 keeps every living member and the Sha whole, so the
second Bounds is read with the party the stimulus chose. `scroll-decay` waits in the suns' story, whose rooted suns
burn only a foe on their threat list, beside the corpse so its cell keeps updating and the corpse decays.
`tjs.stimulus_gates` judges the lines. C1's verdict is the AND of its registered clauses, and these stimuli report two
of them. S4 times the Scroll's return and the foes' going from the wipe, each on its own clock (`scroll_back_ms`,
`foes_gone_ms`), and reads the Scroll's returns again 6 s after the reset held; S2 needs the courtyard count kept at 9,
and a restart that found another count writes its line with Liu's whole wait, a fail. S1 waits its 90 s whether or not
Liu has left her fight, and writes a line that fails when she never does; she is back only with both NOT_SELECTABLE and
NON_ATTACKABLE gone (A23). Once S1 has read Liu back, a new attempt that cannot pull her or loses her writes its line
with `phase2_again=0`, a fail. S3's Sha must die with his Bounds still on (`bounds_gone` otherwise). S3's Mari needs Sha
Residue on the fixture, which only a pool gives: the fourth water dies by a blow, so it splits and leaves one, and the
fixture steps into the nearest pool before the kill. No pool in 5 s is `residue_pool_missing` and no aura
`aura_not_landed` (or `residue_pool_not_reached`, `residue_pool_teleport_refused`); the report has `water_killers`,
`pool_yards` and `pool_yards_at_kill`. S5's fixture goes into the Sha's room first (`sha_room_not_reached`,
`sha_room_teleport_refused`) and the party joins it there; the reading starts once all five are inside and door 213548
is shut, else it ends `party_outside_room`, with their guids in `outside_room`, or `sha_door_open`. In S5's first Bounds
of Reality the fixture kills every figment but one after 2 s and the last one a second later; until then it keeps them at
full health. The line `name=bounds` says whether the Bounds held as long as a figment lived (`held`), when they ended
after the last death (`back_ms`, 0 when his script ends them within the kill), when the Sha next swung at a member or
began Wither Will on one (`fights_ms`, `na` after 10 s without), and why they ended (`reason`): `figments` by the last
one's death, `expired` when the aura ran out by itself, `reset` when he evaded before the line was written, `early`
when neither was heard and a figment lived or none was ever made, `na` while they still hold. `G7-S5` judges it and
needs `reason=figments` and one figment for each living member. A member's death before that ends S5 with `party_lost`
or `fixture_died`, unless he was at fault already: then the line is written. Figments killed by another hand leave no
line of the first Bounds (`first_bounds` in the report says `figments_gone`), and S5 goes on to the second. No
stimulus shows a figment of an earlier Bounds beside a later one; that rests on unit tests. S7 (a) counts casts
until the first Ultimate Power ends, waiting only while its reading can pass (one cast, no stack left; `ultimate_held`
past 120 s), and writes a cast short of the 10th stack past every bar; its line also says whether Ultimate Power's aura
was seen on Strife, without which it fails, and whether Intensity was on him one second after the first blow that
landed, which is only printed. A stall of 10 s without a new stack writes the line too, a fail, when the fixture's
blows landed on Strife in his fight and Intensity was never on him; `blows_landed` and `since_blow_ms`, from the first
of them, show that he was exposed (PM 2026-12-24). Otherwise it ends `no_blow_landed`, `strife_left` or
`stacks_stalled`, with no line. When a stimulus, or its part of S7, left no line at all, its verdict in the stimulus
report names how it ended (`figments ended sha_door_open`); one missing case of several isn't named. S7 (b) ends
`fixture_died`, with no line, when the fixture dies during the watch. S6's
party starts 30 yd of navmesh path from the portal, on the way from Dalaran's landing (`party_path_yards`,
`party_straight_yards`; `no_party_spot` without a real path), and a portal that moves nobody writes its line with
`arrived=0`, a fail. Every report has the fixture's `weapon_skill` and `weapon_skill_max`. S6 refuses to start unless
`DungeonAccessRequirements.PrintMode` is 1 (`print_mode_not_1`), the only mode that sends the level refusal as an
area-trigger message. Cleanup resurrects and heals every member, so S5's dead
bot does not stop S6. Mari's stimuli stand the fixture where every Hydrolance volley leaves the most room in her room
(`DojoTjsStim.h`'s `MariStand`: the Bottom volley's triggers as her script finds them, their grids loaded first, the
side volleys' spots and the three pulse lines, each kept out by its spell's radius and 4 yd; candidates every 15
degrees from 22 to 30 yd, on ground in her line of sight). Fewer than the 10 triggers fails `stand_triggers_short` and
no clear landing `no_clear_stand`, both with `stand_triggers`. Each placement is a player's near teleport with its
answer kept (`NearTo`; the run refuses a core whose `Unit::NearTeleportTo` changed), read once a later tick finds the
fixture within 1 yd (flat) of it, within 5 s. The core moves the fixture as it sends the teleport, so the 5 s bound is
really on the acknowledgement and the 1 yd check is defence. A refused stand fails `stand_teleport_refused` and one never reached
`stand_not_reached`; only a reached one writes `stand_triggers`, `stand_offset`, `stand_distance`, `stand_clear`,
`stand_z` (the landing's floor) and `stand_dz` (its height over her, diagnostic only). Once her pull was seen, a dead
fixture reads `fixture_died` before anything else, and losing her pull reads `fixture_died` or `mari_wiped`. The
trial's fixture is placed inside the core's melee range of Strife, both combat reaches read live, again from the next
angle while out of it or never reached. Three placements in a phase is the ruled bound: the third ends it with
`strife_out_of_reach`, or `melee_not_reached` when it was never reached; a refused teleport fails
`melee_teleport_refused` at once, and a teleport still unacknowledged after 5 s ends either stimulus at once with its
placement's `_not_reached` name (no new placement can go while it is pending). The stall clock (`stacks_stalled`) starts once the fixture is in place, so a slow
placement never reads as a stall. S3's Sha goes on from Liu's phase 3 through her beaten
blow, as S7 (b) does. A Liu fight that never ends (a return that never comes, `liu_not_done`) writes her
state in `liu_state`: her boss state, combat, engagement, evade, react state and root, each combat reference by the
other's entry (0 for a player), her threat list's size and Yu'lon's combat. Reports go under
`<data>/runs/*-tjs-stim-*/`.

### Stonecore gate: the stimuli

`realm --layout <layout> sc-stim` runs the gate's in-world stimuli S1-S4 and S6-S9 (G8, G9, G11, C2b, C5b, C7
and C9's two, C9-S9 and C9-S8) through the same runner (`stonecore_stim.DUNGEON`), with the rules above: the
OfflineAcceptance build, mod-leeroy off (its `instance_stonecore` is registered whatever `Leeroy.Enable` says), the
human fixture Dojomaster with its GM mode off (the wipe check counts every player but game masters), and three
playerbots from RNDBOTDOJO for S6 only. Each boot reads the live realm twice, 5 min apart, before it starts. Three
boots:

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

The mech line's `azil_followers_max` and `azil_wells_max` show that C5's count of Azil's summons can rise: the most of
her summoned followers (42428) and Gravity Wells (42499) alive at one sample of her kill pull, from the list C5 reads
5 s after her kill; `na` without that kill, or when it came before any sample of the pull.
No gate reads them yet. The observer samples every 200 ms on average, each
on a whole world pass, so a stalled world leaves a longer gap. What comes and goes between two samples is not counted:
both numbers are lower bounds. A well stands for 20 s, or until the followers it kills have shrunk it away and 1 s more,
so while Azil lives a sample misses one only when the world stalls for a second or longer.

### Vortex Pinnacle gate: the observer

`src/Runtime/DojoVortexPinnacleObserver.cpp` (training builds with offline acceptance only) writes the lines the judge
(`vortex_pinnacle.py`, whose docstring names each one) reads from a run on map 657, to `Server.log` under
`module.dojo`. It reads the world and changes nothing in it. The counting is in the Lib (`Dojo::VortexPinnacle::Run`,
with native tests); the runtime file is compiled in no CI job, so `test_vortex_pinnacle_observer.py` reads its source
and holds every call it makes against a list.

- **A run** opens when the first player enters the instance and closes when the last one leaves, with the mech line
  last. The close reads the boss states once more and ends a pull still open. A player whose far teleport isn't
  acknowledged yet counts as gone. A map unloaded with its run still open closes it on its last sample, with a plain
  `module.dojo` warning.
- **Every 200 ms**, on the instance's own map update: where each member stands, the four Air Currents, the Howling
  Gales' phases, the bosses' living summons, each boss's trash with its saved respawns, and the bosses' health.
- **The hooks** bring the boss states (before the instance sets them, so a kill finds its trash as the death left it),
  the teleports inside the map, casts begun and gone off, auras, hits on members, deaths, credits and kill XP.
- **A kill's counters** come from the kill pull alone. The summons, the trash and its respawns are read 5 s after the
  kill, the Air Currents 10 s after each of Altairus's pulls ends.
- **Trash** counts as dead only once it was seen alive in this instance, lies there as a corpse or has a respawn
  saved: a creature in a grid nobody has loaded is not dead.
- **The islands** come from the three platforms' measured hulls in mod-leeroy's `VortexPinnacle.h`. While those are
  empty there are no island lines, and C1 and C10 have no data.
- **For people only:** one `dojo_vp_end` line per boss pull, with how it ended, its time, the boss's health and the
  members alive.

A game master is no member, but one who stays inside keeps the run open, as in the Stonecore: no mech line until they
leave.

## Playerbots integration tests

Upstream's playerbots integration-test harness (mod-playerbots PRs #2595 and #2596, by Yuof, GPL-2.0-or-later, both
still open upstream) is the dojo's bot-side acceptance suite. Inside a stock worldserver it spawns real add-class bots,
levels, gears and groups them, teleports them into their own instance per scenario, runs the scenarios in parallel and
writes `test_results.json`; when every scenario has finished it stops the world itself, with exit code 0 only if all
passed. It complements the raid gates above: it measures generic bot behaviour and, with #2596, boss kills within a
time limit and per-spec dps, not the mechanics those gates isolate.

| Patch | Upstream | Scenarios |
|---|---|---|
| `patches/dojo/mod-playerbots/0002-*` | #2595, the framework | `self_test` (the harness alone, no bots), `bot_smoke` (one bot spawned, geared, teleported, torn down), `ready_check` (an all-specs level-60 raid's ready check: blessings, mana potions, weapon imbues, soulstones) |
| `patches/dojo/mod-playerbots/0003-*` | #2596, stacked on it | `mc_<boss>` for the ten Molten Core bosses, each also `_bis66` and `_bis76`; `raid_boss` (a quick level-80 Lucifron); `patchwerk` (10-player) and `patchwerk_bis200`, `patchwerk_bis290` (25-player); `dps_dummy*` benches |
| `patches/dojo/mod-playerbots/0004-*` | ours, a fix on 0002 | none of its own: `HarvestBenchStats` records a zero dps sample for every non-healer bot of an engaged `name*N` bench run that dealt no damage (upstream skipped it, which raised the per-spec average); healers are told by requested spec (`holy`, `resto`, `disc`), not by damage |
| `patches/dojo/mod-playerbots/0008-*` | ours, a fix on 0003 | none of its own: `RaidBossScenario.h` compiles with clang too (a default argument used an initializer of the class it stands in, which only MSVC takes) |

0002 and 0003 follow 0001 in the dojo series and never enter `patches/mod-playerbots`. They keep upstream's author, and stay byte-identical to the PR heads so drift can be tracked (our own fixes go in 0004 and later); 0002's one
conflict with our series is the registration in `src/Script/Playerbots.cpp`, which now follows our
`AddSC_RaidVehicleTraceScripts()` (production patch 0020). All harness code is in `src/Test` behind
`PLAYERBOTS_INTEGRATION_TESTS`, so a dojo build without the switch below compiles none of it; but every dojo checkout
must now carry 0002 to 0004 and 0008 too (`configure.ps1 -ApplyPatches` adds them), as `patches.ps1` requires the whole series.

0002 and 0003 track PRs that are still open upstream. When upstream merges or reworks #2595 or #2596, or touches the
registration block in `Playerbots.cpp`, drop 0002/0003 and re-check 0004 and 0008 (merged: the harness arrives with the next upstream move) or
refresh them from the new PR heads. The nightly `patches` workflow then fails at its "Apply the dojo's patch series"
step, and the `patch-drift` issue it opens (whose text names `patches/mod-playerbots`) comes from the dojo series, not
from the production one: check which step failed before rebasing anything.

### The dungeon gates' sets

`realm --layout <layout> sets --dungeon brc|sc|tjs|tott` runs a dungeon gate's sets: A (10 clears at level 82, ilvl 245,
seeds 1-10), B (5 at level 80, ilvl 232, seeds 11-15) and S5 (one at level 81, ilvl 245, seed 16), as brc-dojo-gate.md
registers them (sections 2c and 3) and Throne of the Tides takes them over, on a stopped realm under the
`dungeon-gate` overlay with mod-leeroy off. Blackrock Caverns' own A and B run on seeds 17-26 and 27-31 since its third
round (PM, 2026-12-24): its fixes were built from how parties 1 to 15 died, so those can't judge them. Throne of the
Tides' set A runs on 17-26 for the same reason: seeds 1 to 3 ran before, and fixes came from those runs. Its B and S5
never ran and keep their seeds. One runner, `realm/sets.py`, takes a dungeon's table (`sets.BRC`, `sets.TOTT`,
`sets.TJS`, `sets.STONECORE`): its dungeon-clear token, its sets, its span tags, its `install_cata.py` slugs, its
layers, its stimuli report's kind, its xp lines, its judge, its clear rule and its forces. A table holds A, B and S5
with xp lines or `s5_runs`, or A and B without. ToT's spans run from `dojo_tott_open` to `dojo_tott_mech`, its slugs
are `throne-of-the-tides` and `throne-of-the-tides-creatures`, its stimuli come from a `realm tott-stim` report
(`dojo-tott-stim`), its judge is `tott.judge` at G1's pinned counts (`tott.LOAD_COUNTS`), and its clear is
`tott.cleared`: all four bosses done within 3000 s, never a crashed or manual run.

Under `dungeon-gate-pulltrace` (B's gate, PM rulings 2026-12-24) the sets run the same way with dungeon-clear's
pull trace written. It is `dungeon-gate` plus two logging keys in worldserver.conf:
`Logger.playerbots.dungeonclear.pull = "6,DungeonClear"` and `Appender.DungeonClear = "2,6,1,DungeonClear.log"`
(an appender drops every message above its own level). `Logger.playerbots.dungeonclear` stays at info and the
playerbots engine trace stays off, so `realm/trace.py` lets it through. The sets accept it for every table pinned to
`dungeon-gate`, and no other overlay is added to the sets; the stimuli run under it as they do under `dungeon-gate`. A
run keeps the overlay it began under in its state: it resumes only under that overlay, and its report, `--judge`
included, names it. Provision `dungeon-gate` again after the gate's runs
(`realm provision --configs-only`, then preflight). The trace grows DungeonClear.log every tick, and the runner reads
that log whole at each poll: check its size after the first run.

Temple of the Jade Serpent's table (`sets.TJS`, PM 2026-12-23) holds two sets and no S5: A (10 runs at level 86, ilvl
308, A24's seed list below) and B (5 at level 85, ilvl 264, seeds 11-15). G10 reads set A's own `dojo_tjs_xp` lines, and
the report's `xp` says so; `--only S5` and `--seeds S5=N` are refused. Its spans run from `dojo_tjs_open` to
`dojo_tjs_mech`, its slugs are `temple-of-the-jade-serpent` and `temple-of-the-jade-serpent-creatures`, its stimuli come
from a `realm tjs-stim` report (`dojo-tjs-stim`), its judge is `tjs.judge` at `tjs.LOAD_COUNTS` (G1 is no data when the
ids lack `instance_temple_of_the_jade_serpent`), and its clear is `tjs.cleared`.

- **Forces.** Before each plan the runner names the Lorewalker's story, `.dojo tjs force suns|trial` (set A: the suns in
  its first five seeds, the trial in the rest; set B: suns, trial, suns, trial, suns), and requires the observer's exact
  answer. A refusal (`force_pending`, `bad_force`), the other variant or any other answer stops the sets before the
  plan, with the answer's code in the report (never the console's text); fix the cause and `--resume`. After a setup
  fault or a failed setup in a world still up, `.dojo tjs force clear` must answer `cleared` or the sets stop; the clear
  is logged and kept on the fault or the run in `state.json` (`force: cleared`, or `world down` on a fault whose world
  went down, since a new world holds no force). `state.json` keeps each seed's planned variant too.
- **Seed list and party rule** (PM, 2026-12-24, A24). A set may list its seeds in order (`SetSpec.listed`) instead of
  running on from its first, and no table names a seed twice. Set A is 1, 2, 3, 19, 22 (suns), then 24, 7, 8, 25, 10
  (trial). Its recorded party must have a priest or paladin healer, and in a suns run a melee damage dealer too. A
  record that breaks this (dungeon-clear substitutes a class its pool lacks) is not the seed's run: the sets stop as
  for another compSeed, and it is never a pass or a fail. `state.json` keeps each set's seeds; `--resume` and `--judge`
  refuse a run begun on others. A state from before the lists names none: it began on 1-10, 11-15 and 16, whatever its
  table holds now. So Blackrock Caverns' rounds 1 and 2 and Throne of the Tides' runs of 2026-12-22 to 24 are refused
  here; the judge of their own commit reads them. The report's `limit` states what set A says nothing about: druid and
  shaman healers.
- **Layers.** `jade-serpent-960` and `jade-serpent-spells` hold positional DBC rows, so they are read only through G1's
  own tables (`ids.ID_TABLES`): the spell layer gives its `spell_dbc` spells, the map layer the instance script its
  UPDATE sets. Both are refused when missing; the spell layer's spells are asked of the dojo world with the slugs'
  ids, and the map layer's rows by themselves (`world_rows`: `map_dbc` 960, and `instance_template` 960 with its
  script). Both are fingerprinted with the slugs, so re-staging either (a spell `--revise-scale`, say) refuses
  `--resume` and `--judge`.

The Stonecore's table (`sets.STONECORE`, `--dungeon sc`; PM, 2026-12-31) holds A (10 runs at level 84, ilvl 245, seeds
1-10), B (5 at level 82, ilvl 232, seeds 11-15) and S5 (one at level 83, ilvl 245, seed 16). Its spans run from
`dojo_sc_open` to `dojo_sc_mech`, its slugs are `stonecore` and `stonecore-creatures`, its stimuli come from a
`realm sc-stim` report (`dojo-sc-stim`), and its clear is `stonecore.cleared`.

- **Its name.** dungeon-clear calls the dungeon `stonecore` (`.dc test plan start stonecore ...`, the table's `token`);
  everything of the dojo's says `sc`.
- **S5 goes to the judge whole** (`s5_runs`), a clear or not: `stonecore.judge` takes its runs as a set of their own,
  and its G10 reads them.
- **The loot's items.** Before the first boot, each of the 19 ids in `stonecore.LOOT` must have its row in the dojo
  world's `item_template`, or nothing starts, and the message names the ones without. The core skips the loot of an item
  it doesn't know, so no kill would show C8 that one is missing. `state.json` keeps the ids (`items`), and every
  judgment goes by them: no boot runs on other rows than the first (`rows`). If the list in the code has grown since,
  `--judge` asks for the ids again, but only while `item_template` still has the run's checksum; else it refuses.
- **The rows in the world.** The rows of 2026-12-24 have the same ids as those of 12-31, so no id tells them apart. The
  start therefore also asks for one of the eight `spell_custom_attr` rows that are new, and for the map's own two
  (`map_dbc` and `instance_template` 725). Blackrock Caverns' and the Throne's tables ask for one new row each in the
  same way (76189 and 83561).
- **G1's counts belong to files.** `stonecore.LOAD_COUNTS` holds the sizes, `stonecore.LOAD_FILES` the sha256 of each
  `--sql-out` file they were taken from. On other files neither a run nor a `--judge` starts, so rows staged anew can't
  be judged by old counts. When they are, take the hashes from the files in `<data>/sql` and the sizes from
  `ids.load_ids` over them, both in one commit. A table whose `counted` is empty refuses to start and says so.

Each run of every table also gets its own part of `DungeonClear.log` (`sets.dc_spans`), from its plan's launch line
through its END line. The Stonecore's judge names from it an intro hook that fired and was never done (C1, C2 and the
watch line W). A run without one has none, and W says why: `no launch line`, `no END line` (its world died) or
`no DungeonClear.log`. Such a run, or one with a hook line that can't be read, is no proof for C2 that it ended before
Slabhide. A run that counts for nothing, because the harness killed a member in it or it ran under another pause limit,
hands its part to no judge.

Each seed is its own one-run plan, `.dc test plan start brc total=1 concurrent=1 level=L ilvl=I quality=epic seed=S`.
Dungeon-clear seeds a plan's launches `seedBase + launched`, so seed S alone is the registered plan's run S, comp
included, and the runner holds the realm between runs:

- **Before the first boot** it refuses another overlay, mod-leeroy on, a world already running, `DC_TESTRUNS_FILE` or
  `DC_TESTPLANS_FILE` set (dungeon-clear would write its records elsewhere), and a missing or
  unreadable `--sql-out` file (`<data>/sql/<slug>.sql`, the files `sql-load` took). It reads G1's ids from those files
  (`realm/ids.py`: creature and gameobject entries, creature and gameobject spawn guids, `spell_dbc` spells and script
  names), and asks the dojo world (SELECT only) for every one, each in its own table (a creature and a gameobject may
  share a guid), refusing the run while any is missing. A script name an UPDATE sets counts too
  (`ids.updated_scripts`): comment lines (`--`, `#`) aside, any line holding UPDATE, in any case and outside its
  literals, that names a script table or column, does not end at its `;`, holds a second statement or names a
  qualified table must read as one canonical `` UPDATE `t` SET `c` = <value>, ... WHERE ...; ``, even when it sets no
  script, or the file is refused with its line number; so is any line left with a quote open (a quote inside a
  backticked identifier opens none). An UPDATE never gives an id. The reader is stricter than the installers need on
  purpose: an annotated UPDATE (a trailing `-- comment`) or a hand-edited one refuses the file loudly, never quietly.
- **Each boot** waits for an empty live realm. It then counts the add-class pool on the driver's side by SELECT, up to
  ten times 30 s apart (a fresh realm's first boot may still be writing it), and stops if any class still has fewer
  than two. It keeps `Server.log` and `Errors.log` as they stand before its first plan, as that session's boot log. G1
  is judged on every boot: an id named in any of them fails, and otherwise a boot that never reached World Initialized
  is no data. A world that fails to start keeps its boot log too, but only logs written since it began. A session
  whose world wrote neither log is not a boot: G1 leaves it out, and the report counts it (`not_booted`).
- **Each run** is followed in DungeonClear.log by its plan's `TESTPLAN <plan> launched <run>` and `TESTPLAN END <plan>`
  lines. A seed is the sample's from its launch, and is kept in `state.json` then. It ends when its record reaches
  `dc_testruns.jsonl`, and the record must be the seed's run (compSeed, level, gear ilvl and quality, and the table's
  party rule), or the sets stop. A plan still running 3600 s after it started is marked manual, then stopped (`.dc test
  plan stop`). No plan starts before the last one's END line (up to 300 s after its record).
- **What the group wears** (`realm/gear.py`; PM, 2026-12-25). All runs before that day were at item level 196, whatever
  their set names: the plans named no quality, the server then allows blue at most, and no blue item lies between 201
  and 245. So the plans ask for epics now, and after each run the runner reads from the dojo's own database what the
  five really wear. An average more than 15 below what the set expects or above its cap (the plan's `ilvl`), or a
  member more than 30 below, is a harness fault, and so is a group that can't be read: the run counts for nothing, the
  sets stop and name the number, and the seed runs again on `--resume`. A set expects its cap; the Jade Serpent's set A
  expects 277 under a cap of 308 (`SetSpec.worn`), because few pieces at 308 exist and epics end at 284. An empty slot
  counts as 0, but for the off-hand beside a two-hander. The bots put on what they win, and the bosses drop more than
  the cap: a piece on the record's `loot` list counts as at most the cap for the member who got it (`looted` says how
  many), and any other piece above the cap counts in full (`above`). The run's result plays no part, and
  `failed_setups` lists every run ruled out for its gear with its result (`gear fault`). `state.json` keeps each run's
  reading (`gear`), the report all of it but the members. A run folder from before takes no new run; it is judged as it
  was. A run whose world crashed, or whose setup failed, has no reading, and one that can't be read since its runner
  never closed its world is a crash (below). The Blackrock Caverns diagnosis goes by the same bounds and stops too;
  there the run is a harness fault like any other, no try, and its seed does not run again. Only if nobody can read the
  group because the runner never closed that world is it a harness fault for a win alone, and a loss counts (below).
- **How the group rests** (`realm/rest.py`; PM, 2026-12-25 03:08). dungeon-clear waits between fights until everyone
  has 65 % mana, but without the food cheat a bot drank only below 40 %, so a member between the two held the group
  up. The gates' overlays now set `DungeonClear.RestManaPct = 65`, and dungeon-clear 0037 writes into each run's
  record what applied to its tank: `settings` (`restManaPct`, `restHealthPct`, `smartRest`), beside
  `watchdog.pauseGraceS`. A value other than registered (65, 0, off, 60 s), or one the record doesn't name, is a
  harness fault as for the gear: the run counts for nothing, whatever its result, the sets stop, and `failed_setups`
  lists it as `settings fault` (or `gear and settings fault`). So the sets need a build with 0037. The values are
  those of the run's start: a `.reload config` or an override later in the run doesn't show. A crashed run and a setup
  lost in the instance have no reading either; they count as lost all the same. A run folder from before takes no new
  run; it is judged as it was, and its report says `settings: not measured`. The two never count together. The
  diagnosis goes by the same values, and its report names them. `--resume` runs such a seed again only when the file
  was right and the world was older than it. Mending the file changes what the run was begun with (`source` holds the
  config's fingerprint), so `--resume` is refused: start a new run, stimuli included. Beside `mod_leeroy.conf`,
  `mod_dungeon_clear.conf` is the only file outside the rules that an overlay may set, and of it only this one key;
  `conf.py` and `preflight.ps1` each hold that list. Every provision first puts the four keys behind these values back
  to the module's stock (its `.dist`), then writes the overlay's, since the file is rendered from the realm's own
  copy. Preflight compares all four before each start: a difference fails in a realm whose overlay sets the file, and
  is a note elsewhere, where `realm poison` sets `SmartRest` for its rest case. A poison run that is killed leaves it
  at 1; the next provision puts it back.
- **RA, one session at a time.**
  - The core serves RA one session at a time: its acceptor arms the next accept only once a session ends. So the
    runner opens RA only to send a command (a plan's start, its stop), never across its 30 s polls.
  - `world.running` asks the worldserver's PID first, and probes the RA port only when no live PID answers. A probe
    made while a session is held waits in the backlog, about 1.3 s each.
  - On 2026-12-23 a 1059 s run's queued probes timed out the next seed's connection.
  - A timeout (the run's error or its stop's) after probes this process made to a listening RA port, while it held
    a session and no live PID answered (a missing or stale PID record), is reported as `RA backlog: ...` with their
    count (`world.RaHeld`). It is never retried. It is a narrow tripwire: the runner itself holds no session across
    `running()`, and probes from another process (a watcher, another checkout's `world-status`) are not counted, so
    a backlog they make still reads as a plain timeout.
- **A setup fault is never a run.** A plan that ends with no launch (a refused comp, a stall, no driver), a world that
  goes down before the launch, or no launch within 600 s (the plan is stopped) is a fault. So is, in every table, a
  launched run whose record's `result` is `setup_failed` at a `setupStage` in which nobody of the party can be in the
  instance: `spawning_bots`, `provisioning` or `grouping`. The fault is kept in `state.json`, and the seed runs again,
  after a resume with a reason if the world went down by itself (below). Two faults in a row stop the sets with the seed
  left to run, so a systematic fault burns no seeds; the first still counts after such a resume, until a run launches.
- **A setup that failed later is a lost run** (PM, 2026-12-24): it never runs again, and proof mode counts it as lost
  even where the table can't read it. In `teleporting` the tank stands in the instance alone before the others are sent,
  and in `starting` `dc on` is refused while a member is dead, so a death may be why. `monitoring`, `lab`,
  `tearing_down`, a stage `sets.SETUP_FAULTS` does not name and a record without one count the same: doubt never hides
  a loss. A failed setup is never a party mismatch, since its party is only as far as it got. The report's
  `failed_setups` lists every fault with its cause and every such lost run, with dungeon-clear's `setupStage` and
  `failReason`.
- **An attempt the guard held is void** (PM, 2026-12-22 and 2026-12-24), whatever its result, a clear included. The
  machine's guard suspends the world while a game runs, and names each attempt in flight in the run folder's
  `guard-void.json` first; without that file nothing below applies. Only `world_guard.py` counts as a guard. If an older
  one's `guard-notes.json` names a void, or leaves one open, and there is no `guard-void.json` beside it, that is a
  `void_error`.
  - A void names an attempt by its plan's id, never a seed. A held run moves from the state's `runs` to its `voids`, so
    no gate, count, xp line or proof stop reads it, and its seed runs again, on a resume too. A held fault stays a fault
    but doesn't count for two in a row. A proof stop decided on a run since known to be void is decided again.
  - Three voids of one seed stop the sets (`void_cap`, and an `error`, never a pause); `--resume` tries the seed once
    more. A held setup in `failed_setups` counts as `void`.
  - The report lists every void (`voids`) with the reason and the time of each hold, the attempt's state then, and its
    result: `clear`, `lost`, `crashed`, `manual`, `fault`, or `unread` when the table can't tell. The command's `void:`
    line also says how many were losses (`lost`, `crashed` and `manual`).
  - The runner reads the file before each plan, at a fault, when the sets settle and at `--judge`, which refuses a run
    with a void's seed left to run. If the file can't be read, isn't of the guard's format, or has an attempt the guard
    couldn't name, nothing more starts and every gate is `no data`, never a pass or a fail (`void_error`).
  - Only the PM puts such a file right: a copy of the original stays beside it as `guard-void.original.json`, the
    attempt is named by its plan, set and seed (or its try taken out), `unreadable` and `lost` are both taken out, and
    the PM log gets a line. There is no switch. A void that the runner has already taken stays void, though its try is
    taken out later.
  - A held stimulus run is void as a whole, whatever it left: it isn't sound (below), and its failing lines are listed
    but don't count. The same holds if its file leaves open whether it was held. One that an earlier judgment kept is
    given up when it is void; a sound one kept stays the run's.
  - **A release step** reads `voids` and `void_error` from the report. Every report of a set run has both, a paused or
    an unfinished one too: an empty list and null when there is nothing to say. A missing field means a report from
    before they were always written, and the release refuses it.
  - The release step also calls `sets.voids` on two folders, since a hold can become known after the report was written.
    On the run's own folder, a void that the report doesn't list means the report is out of date, and the release
    refuses; one it lists has run again. On the stimulus folder named in `stimuli_report`, any void refuses. So does
    `VoidsUnread` from either. A newer held stimulus run that the report doesn't name blocks no release.
  - It calls `sets.failing` for the report's build too, and refuses over a failing stimulus line that the report's
    `attempts` don't count: one they don't list, or one they list for a run with `voids` or `void_error` beside it, for
    the guard's file may have been put right since. The same goes for `sets.uncleared`: any run it names refuses the
    release.
  - No judgment overwrites an earlier report: the one before it is kept as `report.<its time>.json`. It stays
    `report.json` too until the new one, written beside it, takes its place in one step. When `--judge` refuses a run,
    it leaves the report where it is, and its message says when that report is out of date, with the void attempts, the
    void stimulus run, or the failing stimulus lines it doesn't count, by name. Whether the guard held a line's run is
    asked afresh each time: if the report took it for held and that file has been put right since, the line is among
    them.
  - **How the run ended** (PM, 2026-12-31) stands only in the report its runner wrote: whether its world was seen down
    (`stopped`), its `preflight`, how many `sessions` it had, and its `error`, `shutdown_error` and `settle_error`.
    `--judge` takes them from the report before it, and `taken_over` names the fields and that report's sha256. A run
    with one of those errors, or whose world was not seen down, is never `ok`, however often it is judged. Without the
    run's own report of its last session (none, an unreadable one, one that lacks a field, another run's by its folder's
    name or its `source`, or an earlier session's, whose runner was killed before it wrote its own) nothing is taken,
    `taken_over` says why, and the run is not `ok`. `--resume` clears both: with nothing left to play it boots nothing
    and writes a whole report. A `judge_error` is no error of the run: the new judgment takes its place, and
    `taken_over` names it.
  - A hold while a world boots names no attempt; if that boot then fails, G1 stays `no data` for the whole run, which is
    rare and never a wrong pass.
- **The stimuli** (PM, 2026-12-24) have to be repeatable without repeating them until they pass:
  - **Passes come from one report:** the build's last stimulus run, or the one the set run already has. The last run
    decides, whatever it ran on (PM, 2026-12-24): from another commit's Python (`judge`), on other rows of the world, or
    on rows nobody knows, it gives no pass, no older run stands in for it, and all stimuli run again. This is asked
    before every boot, on a resume too. A set run that has its report keeps it over a later run that is only unsound,
    but never one on rows nobody knows.
  - **A newest run that isn't sound stands for nothing, and no older one stands in for it:** the guard held it, it ended
    with an `error`, `verdict_error`, `logs_error` or `shutdown_error`, it left no readable report, or its lines can't
    be judged. The same holds if the folders' names and their files' times disagree on which run was the last (the clock
    was set back). Until a later sound run no set starts (a resume keeps the last session's logs, settles, and pauses),
    and a judgment has no stimuli: its gates over them are `no data`, and `stimuli_report` names each such run. A run
    named ahead of the PC's clock stays the last until the clock has passed that name, and one whose files are dated
    ahead leaves the last unknown until then. So a new run doesn't help, and the refusal names the folder and the clock
    instead. Nor does a stimulus run start while a folder of its dungeon is named ahead: the sets would go on with the
    older run, however the new one ended. The clock never passes a name such as `backup-...`, which has no date in
    front and sorts after every date, so there the refusals ask for the folder's old name back.
  - **A failing line counts from every stimulus run of the build,** finished or not, older or newer than the one judged,
    also when the set run already has its report. It fails its gate, names its run, and no set starts, a partial one
    neither. Only a build of new commits clears it; there is no switch. A failing line is found beside a damaged one
    too, since each line is also judged by itself. A gate that the run's own judge failed counts in the same way (`its
    own judge:`), so a later commit's Python that reads the lines more kindly clears nothing.
  - **For a failing line a build is its commits** (`revisions`, which `raids.provenance` takes from clean checkouts
    only). Building them again clears none, though the worldserver's hash may differ, and neither does another overlay,
    layout or config, or a corrected world row by itself. If a build itself was broken, the PM decides. For the passes
    the whole `source` counts, the binary, the layout and the configs included. A stimulus run under another binary or
    configuration is passed over: its passes don't count, its failing lines do, and it asks for no new build. That holds
    only on the same rows: as the last run, one on other rows or on rows nobody knows holds the sets, whatever else it
    ran under (PM, 2026-12-31).
  - **`attempts` lists every run of the build,** stimuli and sets, and `differs` names what a run had other than this
    one: `judge`, `binary`, `rows`, `rows unknown`, `configs` or `layout` (with its overlay).
  - **A run whose rows nobody knows** (from before 2026-12-25) stops the sets only while it is the last one. Its passes
    never count and its failing lines always do, also when `--judge` reads a set run that has no rows itself or that
    kept this run's report (PM, 2026-12-31). The log and the report name it in `rows_unknown`, and before the sets a
    person writes for each what shows which rows it ran on.
  - Never move or rename a stimulus run's folder while its build is in use: its failing lines go with it, and nothing
    says so.
  - **A stimulus nobody could judge holds the sets too.** In a dungeon with `log_tags` that is one the log made void,
    one whose logs couldn't be read, or one of a run killed before they were. In a dungeon with `live_guards` it is one
    that the runner's own guard stopped without an answer, and in any dungeon all those of a run whose `progress.json`
    can't be read. The line it reported may be a failing one, and one that began and reported nothing may have left a
    line in the log that nobody saw. In any dungeon an entry of a report that can't be read is one too, a stimulus or a
    gate of the run's own judge: it may be a fail, and the fails beside it count all the same. So are stimuli or gates
    that a finished report lacks, for a run always writes both; one killed before its report has no gates, nor has one
    that ended with a `verdict_error`, and neither is held for that. A stimulus refused at its start holds nothing, and
    neither does a run the guard held.
    - The runner's own guard (`live_guards`: the Vortex Pinnacle and the Stonecore) counts as the machine's when it
      stops a stimulus for a game or because the owner came online: `attempts` lists that one's lines (`guarded_lines`),
      with or without `log_tags`, and they hold nothing. A game is only what the check names: it says "busy" too when it
      can't read the process list. If the guard had no answer, nobody knows whether anything disturbed the stimulus.
    - The refusal and the report's `attempts` (`unread_lines`) list what each of them reported. No set starts, and no
      report judged from then on is `ok`. One from before keeps what it says until it is judged again; a refused
      `--judge` names the runs that came since.
    - Only a person clears a run, after reading its lines, with a `cleared.json` in the stimulus run's folder that names
      the run, why in words, and who says so. Each run needs its own, and every report prints it (`clearing`):

      ```json
      {"run": "<the stimulus run's folder>", "reason": "killed=0 is the log's own count", "by": "PM"}
      ```

    - Without a reason or a name, for another run or unreadable, it clears nothing, and the refusal says why. It never
      clears a line that was judged, and it doesn't make the run sound: the stimuli still have to run again.
  - A stimulus run writes what it has to `progress.json` as each stimulus begins and ends, so one killed before its
    report still tells its failing lines and the stimulus it was in. `report.json` comes at the end only, since the
    machine's guard takes it for the end of the run. If `progress.json` is there but can't be read, and no report tells
    more, nobody knows the run's build either, so it holds the sets of every build until a person clears the run. A run
    from before 2026-12-24 has none and holds nothing by that.
  - **A finished run that only lacks something** (`no data`) is read as it is, and a later sound one clears it. But no
    sets begin on it (PM, 2026-12-31), since the release check wouldn't take them. Before its first run a set run asks
    its last stimulus run for two things, and all stimuli run again if it lacks one:
    - No line may be missing from a stimulus's own instance, its first one or the end of a boss pull, if a gate would
      pass with it. The refusal names the stimulus, the gate and what is missing, and it says so if the report is from
      before those lines were read. The judge's own reading decides (`gates.ended`). A count that is 0 in the stimuli
      holds nothing here.
    - Its report has to say `ok: true`. If it doesn't, the refusal says why: the gates without a pass, the stimuli that
      failed, were void or weren't cleaned up, or a world that was not seen down.

    Once a run of these sets was launched, one that the guard held too, neither is asked again, for no stimulus runs
    after that (gate rule F): a resume goes on, `--judge` judges, and the gate has no data. Other sets of the build lift
    nothing, however far they are.
  - **A refusal that asks for the stimuli again says what that costs.** The release check goes by the folders' times and
    takes no sets that a stimulus run of their source commit came after (gate rule F). So the refusal lists the other
    sets with a counted run that would be lost, those on another configuration, binary or judge too. It leaves out
    `--seeds` runs, which release nothing, and sets that a stimulus run came after already. A set run that has its
    folder already is told that new sets have to be started after the stimuli: it can go on then, but it can't be
    released.
- **A seed cut off** before its result (RA dropped, the runner died) keeps its place once its run launched: its record
  if one came, a crashed run otherwise, and it never runs again. One cut off before its launch is a fault, and runs
  again on resume. If the world goes down under a launched run, the run is crashed (a failed run, not missing data). A
  session's native logs are kept when its world stops, even when the stop fails. If the runner died before keeping
  them, `--resume` keeps them before its first boot, but only if that session's boot log still heads `Server.log`
  (otherwise they are another world's, and the session records them as lost).
- **A world that ends by itself stops the sets** (PM, 2026-12-24), whether under a run, before a launch, between two
  runs or under one of the runner's commands. The `error` says `the world ended by itself`, with the seed and the path of
  its last `Server.log`; the report lists it in `world_ended`, and nothing is judged. A crashed run stays lost and a seed
  that never launched runs again, so no bar gets looser. Only `--resume <run dir> --reason "<why it ended>"` goes on, and
  every later report keeps the reason; without one, `--resume` and `--judge` refuse. The runner's own stops (proof's, a
  session's end) are none of these, and neither is Ctrl+C in a world that runs. Ctrl+C after the world is gone, or an
  error nobody foresaw, hides nothing: the runner looks once more before it closes the session.
  - **A hang holds the sets like a crash** (PM, 2026-12-30): a world that was up and still runs after the runner's stop
    failed is listed in `world_ended` too (`hung`), as `the server stopped answering`, and all of the above goes for it.
    Its world has to be ended by hand first. A world that never came up is no hang, and neither is Ctrl+C in the stop.
  - **A record without its characters** (PM, 2026-12-30): if the world ends before a run's characters are saved, nobody
    can read what its group wore. That is a crash and no harness fault: the run stays lost whatever its result, and its
    seed never runs again. The same holds whenever the runner never closed that world: it was killed while it read the
    gear, or the world hung after the record. `failed_setups` lists it as a lost run, with the record's result. So is
    one whose record doesn't name how the group rested. Only a record that names another rest setting than registered is
    still a harness fault: that proof was saved, so the run says nothing either way and its seed runs again.
  - **New sets instead of a resume** ask for no reason, since a person starts them. Every report of theirs names each
    earlier folder of the build whose world ended by itself, with the place and the time (`earlier_ends`; whole in
    `attempts`).
  - **A hold of the guard's excuses the end of the attempt it names**, and of no other: its file is read again 10 s
    after the world is gone (`GUARD_WAIT_S`), and if it names the attempt by then, the end is listed with the reason
    `held by the guard (<why>)` and the next boot goes on. Once the attempt is over, no hold excuses anything (PM,
    2026-12-25): the guard ends the runner before it shuts a world down. The run's record is its end, also when the
    runner finds both in the same look.
  - **A file that cannot be read** is a `void_error`, and the end stays to be explained unless the mended file names the
    attempt it was under. If the runner never learned that attempt's plan, no hold explains it later: `--resume`
    asks for a person's reason then.
  - **A world that ends while it starts** stops the sets with its own error. The report lists it, and no reason is asked.
  - **Not seen:** a world that ends after the runner's last look at it or during its own shutdown (no run was in it), and
    one that ends while no runner is left to look.
- **After each run** the live realm is asked again. The owner coming online stops the world and pauses the sets;
  `--resume <run dir>` goes on with what is left, refused under another build, another commit's Python, changed rows,
  other `--sql-out` files or another `MaxPlayerLevel`. For the same build it keeps the last session's logs and asks why
  a world ended first, and only then refuses for the Python or the rows, so no end stays unexplained. `--only A`
  (or B, S5; repeatable; a set the table lacks is refused) runs some sets now and leaves the rest for a resume.
- **A partial run** (PM, 2026-12-22, for diagnostics such as BRC's round 0): `--seeds A=5 --seeds B=2` runs only the
  named sets, each its first N seeds, as one run. `state.json` and `report.json` both carry `partial` (the counts) for
  good. Once its seeds are done the judge still runs, but every gate reads `partial` ("partial run: no gate verdict"),
  never a verdict or a quiet no data, and the report is never `ok`, so no release gate takes it. A resume keeps the run's
  own seeds (`--seeds` again must match them), a full run never resumes as a partial one, and `--seeds` beside `--only`
  or `--judge`, or outside 1 to the set's own count, is refused before anything changes.
- **The mode** (PM, 2026-12-24): `--mode read`, the default, runs everything. `--mode proof` starts no run once a set's
  clear bar is out of reach: the runs lost (a crash, a run stopped at the cap, a run that did not clear) leave fewer
  than the 9 of 10 (set A) or 3 of 5 (set B) that G2 or G3 needs. An unread run is no clear, but never counts as lost.
  The stopped set and every set after it start nothing more, on a resume too. Its gate reads `fail` (`stopped: 2 clears
  in 4 runs, 9 needed`), every gate over runs that did not happen reads `no data` (`stopped early`), and the others keep
  their verdict. A set that was not stopped reports the same in both modes. `state.json` and `report.json` name the
  mode, a resume never changes it (a state from before the modes is `read`; one that names its seeds and no mode is
  refused), and `proof` does not go with `--seeds`.

Once no seed is left, the judge reads the run's directory alone, so `--judge <run dir>` judges it again. Each session's
`Server.log` is cut into spans and paired with that session's records (`runs.pair`). A span that is missing, broken or
not unique (a party back in a closed instance, named a split when its spans are each whole) leaves its run without
lines: every gate reading lines is no data for it, and the report counts each reason. A run in which the harness killed a
member (`dojo_killat` names its instance anywhere in the log, a failed try too) leaves its record out as well, so it is
neither a clear nor a wipe nor a death for any gate, nor a lost run for the early stop, timed out or crashed or not; only
a caller that asks for such runs (`killat_expected`) reads them. A torn `dojo_killat` line, or two in one, may be any
run's, so it counts against every run of its session; and one in an instance no record names may be a crashed run's.
The stimuli are those of the build's newest stimulus run if that is sound, else none, with the reason ("The stimuli",
above). S5's xp lines come from its run only if it was a clear, by the table's rule (BRC's is G2's: five bosses in time,
never crashed or manual), and replace any xp the stim report holds; otherwise G10 is no data, with the reason in the
report's `xp`. A run is called crashed only after its record is read once more past its END line or the world's end
(dungeon-clear writes the record first). They are read at the `MaxPlayerLevel` the run began at. The first stimuli
report a judgment finds is kept in `state.json`, so judging again never reads a newer one, or another cap. A judgment
that finds none says so (`none found`) and keeps nothing, so `--judge` after the stimuli reads theirs. A report found is
kept before the judge runs, so one that raises can't lead to another. Every judgment's report lists the build's
`attempts`, whatever the judge used: each stimulus folder with its gates' verdicts, its failure codes, its abort keys
and its failing lines by gate (`failing`, which the command prints too), and every other set folder with its runs,
faults, stop and gates, each with its voids. A folder that can't be read is named as such.
Rows and a later commit's Python (PM, 2026-12-24; `basis.py`). A run's `source` names, beside its build and configs,
the commit of the Python that runs it (`judge`) and one hash over the rows of the dojo world (`rows_sha256`; `rows` has
each table's checksum), so a pass counts only on the same ones. The rows are read before every boot of the stimuli, the
sets and the diagnosis; a run whose rows changed stops there and names the tables. No set starts on other rows than the
build's last stimuli ran on: all stimuli run again, which helps only while none of them has a failing line ("The
stimuli", above). Two tables are left out by name, since the server writes them itself
(`SERVER_WRITES`): `version`, at every boot, and `updates`, the updater's list; what an update changed shows in the
other tables. New updates that a build's first boot applies are changed rows too, so let that boot be the provisioning's
(`schema-build`), not the stimuli's.
The judges aren't in the binary, so a merged change to them needs no new build, and a native merge after the build holds
up nothing. A judge's checkout is the build commit's tree with only `dojo/` from a commit of main:
```bash
git worktree add --detach <dir> <build commit> && cd <dir>
git rm -rq dojo && git checkout <main commit> -- dojo && git commit -qm "Judge: <main commit>"
```
Name the main commit by all 40 digits. Run every command from that checkout's `dojo/`, not from its root, where a venv's
editable install may bring another checkout's Python; the layout's `source` stays where it was built. The realm refuses
it unless that commit is on `origin/main`'s own line as last fetched (a merge, not a commit inside its pull request) and
follows the build's, `dojo/` is that commit's, everything else is the build's and nothing is uncommitted. All stimuli
run again from it, and its sets start only on the rows that every stimulus run of the build had, as far as they are
known; other rows take a new build, since only the Python may have changed. The report names both commits in its
`source`, and `judged_by` is the commit that judged it, by `--judge` later too (there with `-dirty` after a checkout's
own commit if it held changes). What the build's scripts and the layout give is read from the layout's `source`. What
the Python expects of the binary's lines isn't checked. So the stimuli's and the sets' logs at their start, and their
reports in `merges`, list each merge between the two commits that changed `modules/`, `patches/` or `scripts/dojo` (its
number, commit and title, and in `sides` whether it changed `dojo/leeroy_dojo` as well, `both`, or not, `binary only`;
`null` when the checkout cannot tell, or when the commit that judges is neither the build's nor main's own), and before
such sets a person writes of each why the lines still mean the same. A merge that changed only a judge, a bar of it too
(such as #857), is not among them: `judged_by` stands for all of those. So the release step also asks that `judged_by`
is the report's `source.judge`, the commit that the sets ran from.
`--judge` refuses an unfinished run, and one whose last session has not kept its logs or whose last record is not read
yet (its runner still holds it, or died: `--resume` it), and leaves its report as it was. `state.json` is written whole
or not at all (a temp file, then a rename, tried five times 1 s apart while Windows refuses it because another process
reads the file; a rename still refused stops the sets), and keeps the runs' records. `--judge` writes it only when it
changed: the machine's guard takes every run of this start of the world that has an open attempt, and a finished run is
not to look like one. `report.json` keeps ids and counts: the `--sql-out` files' sha256, the gates, the runs left, the
crashed, manual, fault and not-booted counts, and the boots; only `failed_setups` holds dungeon-clear's own words.
The gates are judged even when the last stop failed, but the run passes only with its world confirmed down and every
attempt settled (no `shutdown_error`, `settle_error` or `judge_error`).

### One full run

`realm --layout <layout> full-run --dungeon <key> --seed <n>` plays one run of a dungeon of `realm sets`, from its
entrance to its end, and writes down what happened (PM, 2026-12-31). It is for a person to read and never a gate: the
report says so on its first line, and no gate takes its folder, `<data>/runs/<stamp>-<key>-full-<id>`, for a run of its
own. **Never delete or rename that folder:** the release check takes its time as the border between two runs' worlds.
- It runs behind the sets' own checks, so on a stopped realm under `dungeon-gate` with the dungeon's rows loaded, at the
  level and gear of its set A. It asks for no stimuli, refuses no party and forces no story.
- `LEEROY_DOJO_FG_GAME` has to name the check for a game in the foreground, as for every start of the world; without it
  the start refuses. With it a start can wait hours for a game to end.
- **A judged run that was broken off is resumed first** (`sets --resume`). Any start of the world overwrites the realm's
  native logs, and that session's runs are then left without their lines.
- Seeds start at 101 (`FIRST_SEED`). The lower ones belong to registered plans, and a new plan takes its seeds from
  there too; a test compares it with every seed the code registers.
- `report.txt`, also printed, and `report.json` say which bosses fell and when, who died and what the group was fighting
  then, the time, why it ended, what the group did last and where the tank stood. Whoever they were fighting is often
  not the one that killed them; dungeon-clear doesn't write down who did. `steps` counts dungeon-clear's bosses and
  objectives together. The session's native logs lie beside them.
- The command ends with 0 when there is a result, won or lost. With 1 there is none, and the report says why. A record
  that is there is shown all the same, and its headline begins with "no result" and the kind of fault: a run that the
  machine's guard held (`void`), a group in other gear or a run cut off by Ctrl+C (`error`), a world that didn't stop.
- It plays one plan and never tries again by itself. After 60 minutes (`HARD_CAP_S`) it stops the run and reads what its
  record holds by then. Ctrl+C stops the world and writes the report; a runner that is killed leaves its world running,
  and `realm world-stop` ends it.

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

### Build with the harness

```powershell
pwsh -NoProfile -File scripts/dojo/configure.ps1 -Layout <layout.json> -Variant training -ApplyPatches -IntegrationTests
pwsh -NoProfile -File scripts/dojo/build.ps1 -Layout <layout.json> -Jobs 4
```

`-IntegrationTests` passes `-DPLAYERBOTS_INTEGRATION_TESTS=ON` (mod-playerbots.cmake's own option; without the switch
configure passes `OFF`, so a reconfigured tree never keeps an old `ON`). Configure checks that the value reached the
cache and the modules project and that the harness helpers were copied to `bin/RelWithDebInfo/integration-tests/`, and
records `integration_tests` in `dojo-configure.json`. Build refuses a cache that disagrees with that receipt and checks
the link both ways: with the switch, `modules.lib` and `worldserver.pdb` name `AddPlayerbotsIntegrationTestScripts`
and the helpers are present; without it, `modules.lib` does not define it. Any variant and acceptance switch may be
combined with it (a raid or offline acceptance build also carries mod-leeroy, which a harness run keeps off; see below). Flipping it recompiles the modules target (its definition is on every module source); build only
while the owner is offline. The live build (`scripts/ac-build.sh`) never sets it, and CI's `build` workflow only for
its compile check of the training variant (`scripts/ci/dojo_syntax.py`), not for what it builds.

### Run it

Run it only while the owner is offline, like every dojo build and run: a run can hold up to ten concurrent bench raids
plus the first boot's pool build on the machine that serves the live realm (the
live world tick went from 100 to 700 ms under dojo load). No dojo job enforces this; it is the operator's rule.

On a realm already set up (`db-init`, `db-start`, `schema-build`; see *Training realm*), with the dojo world stopped
and the new build staged:

```bash
cd dojo
python -m leeroy_dojo realm --layout <layout.json> provision
python -m leeroy_dojo realm --layout <layout.json> pb-acceptance                       # self_test bot_smoke ready_check
python -m leeroy_dojo realm --layout <layout.json> pb-acceptance --scenario raid_boss --scenario patchwerk
python -m leeroy_dojo realm --layout <layout.json> pb-acceptance --prepare-only [--fresh-db]
```

`--scenario` takes what `run_test.py` takes: names, prefixes (`mc` is every Molten Core boss), `name*N` benches and
`all`, repeated or space or comma separated. `--prepare-only` runs the preflight and step 2's mod-leeroy and arena
refusals, then steps 3 and 4, and stops; it needs no committed candidate. The job:

1. refuses a running dojo world, runs the preflight and requires a committed candidate: clean checkouts matching the
   configure and link receipts of an `-IntegrationTests` build, and a staged worldserver that is the linked one;
2. requires mod-leeroy provably off and no arena scenario, as raid acceptance does: when the build carries mod-leeroy
   (`-RaidAcceptance` or `-OfflineAcceptance`, or `mod_leeroy` in the configure receipt's loader list), the runtime's
   `mod_leeroy.conf` must say `Leeroy.Enable`, `Leeroy.HumanGuid` and `Leeroy.GuildId = 0` (without the file the
   module runs its compiled defaults: enabled, its guild bridge on 127.0.0.1:7878, the live bridge's port), and
   `mod_dojo.conf` must pin no `Dojo.Scenario.Manifest`; then checks the dojo MySQL instance's identity and the dojo's
   free world and RA ports;
3. creates the three harness schemas in the dojo instance, `<auth>_pbtest`, `<characters>_pbtest` and
   `<playerbots>_pbtest` (`dojo_auth_pbtest` with the example layout), and grants the dojo's restricted user on them;
   `--fresh-db` drops and recreates those three first. The world schema is the dojo's own, shared and never updated;
4. writes the harness's `test_env` (upstream's `KEY=VALUE` format) to `<runtime>/secrets/test_env`: the three
   `AC_*_DATABASE_INFO` overrides on those schemas, `AC_UPDATES_ENABLE_DATABASES=3` (login and characters, never
   world) and `AC_PLAYERBOTS_ADD_CLASS_ACCOUNT_POOL_SIZE` at the build's stock value, because the training rules keep
   that pool at 0 and the harness draws its bots from it;
5. starts the staged worldserver with the instance's configs (working directory the runtime), its environment cleared
   of every inherited `AC_*` override and given exactly `test_env`, `AC_PLAYERBOTS_INTEGRATION_TEST_RUN`,
   `AC_CONSOLE_ENABLE=0` and `AC_LEEROY_ENABLE=0` (mod-leeroy off whatever its file says); the harness enforces its own
   bot settings in code (random bots off, react delay, autogear). On Windows the process runs in a job object that
   kills it when the job's handle closes, so it dies with this tool (a closed terminal, a stopped background task)
   instead of running on unattended; `kill_on_close` in the receipt says whether Windows accepted that;
6. waits until the harness stops the world (default 3600 s, `--timeout` 60-21600), or kills it and fails the run.

The first boot on empty harness schemas creates the add-class bot pool (50 accounts by default) and takes several
minutes; later runs reuse it. The world's PID record and the updater's option file are cleared after the run. A PID
record that another world changed meanwhile, or a world still alive 60 s after its kill (its PID record is then kept),
fails the run; the receipt is written either way.

Should a harness world ever outlive its job (`kill_on_close` false, or the tool killed between spawn and assignment),
`realm world-stop` cannot end it: RA authenticates against the dojo's own auth schema, which the harness world does not
use. Stop it by its executable path, which is the dojo runtime's, never the live one, and by the PID it recorded:

```powershell
$rt = '<runtime>'   # the layout's roots.runtime, never F:/azerothcore/build
$exe = (Resolve-Path "$rt/bin/worldserver.exe").ProviderPath
Get-Process worldserver | Where-Object Path -eq $exe | Select-Object Id, Path
Stop-Process -Id (Get-Content "$rt/run/worldserver.pid")   # only after the line above showed that Id and path
```

A `test_env` left by an older layout (another dojo port, user or schema names) fails the preflight, and with it every
dojo job. `pb-acceptance` and `pb-acceptance --prepare-only` recover by themselves: when that file is the preflight's
only failure they rewrite it, then run the strict preflight again. Deleting `<runtime>/secrets/test_env` is also safe;
the next run writes it again.

Passed means: the worldserver exited 0, `test_results.json` exists and parses, every result in it passed and every
requested name, prefix or bench has a result. Anything else fails, a timeout included. The receipt is
`<data>/runs/<stamp>-pb-acceptance-<id>/`: `report.json` (scenarios, candidate revisions and hashes, preflight, schemas,
`test_env` without its password, exit code, timeout, the parsed results and every problem), `test_results.json`,
`worldserver.out` and the run's `Server.log`, `Playerbots.log`, `Errors.log` and `DBErrors.log` where written. A
`test_results.json` left in the runtime by an earlier run is moved into the new receipt as `stale-test_results.json`.

Upstream's `run_test.py` is not used: it starts the worldserver beside it without the instance's configs, and refuses
while any `worldserver.exe` runs, which here is always the live one. The dojo's own checks replace it. The preflight
also reads `<runtime>/secrets/test_env` whenever it exists and refuses a database target that is not loopback, not the
dojo instance's port or not the matching harness schema, a live schema, endpoint or user, a missing database or
updates key, an updates mask with the world bit, and any other key (ports and paths stay in the training configs); a
malformed line is refused without being echoed. For every job it also refuses a training `mod_leeroy.conf` that leaves
the guild bridge on anywhere but `127.0.0.1` and the layout's own `ports.leeroy` (so a layout without one cannot leave
it on), and on a live port (mod-leeroy's default 7878 and the live install's own `Leeroy.Bridge.Port` included). The
guild's other loopback services, 7879 and 7880 (the voice service) and 7881 (the console), are live ports to the
preflight and to the Python layout alike, whether or not the layout's production ports list them. It cannot judge a missing `mod_leeroy.conf`, because whether the staged worldserver
carries mod-leeroy is in the build receipts; the jobs that start that world check those. `realm db-check` counts the
three harness schemas and the user's grants on them once they exist, and ignores harness names a layout cannot have
(a 42-48 character schema leaves no room for `_pbtest`).
`test_env` holds the dojo password: it stays in the owner-only `secrets` folder and is never committed.

## Layout

The dojo keeps everything apart from the installed server. A layout file
names each root by absolute path (see
[`scripts/dojo/layout.example.json`](../scripts/dojo/layout.example.json)):

| Root | Holds |
|---|---|
| `source` | a worktree of this repository (`modules/mod-dojo`, `dojo/`) |
| `core` | a separate AzerothCore checkout, from the recorded baseline commit |
| `playerbots` | a separate mod-playerbots checkout, likewise |
| `build` | a fresh CMake build tree, never the installed `build/` |
| `runtime` | binaries, private configuration, ports, process receipts and logs |
| `data` | manifests, trajectories, checkpoints and evaluation output |

The core's `modules/` holds `mod-playerbots` and `mod-dojo`, each a junction
into the isolated checkouts; an acceptance build adds mod-leeroy and, for
offline jobs, an isolated mod-dungeon-clear. The training realm has its own MySQL
instance (its own data folder and loopback port, `database.server`), schemas
and restricted database user, built from the dojo core's own SQL; it never
connects to the live database server. `runtime/dojo.marker` marks a training
instance:

```json
{"marker": "leeroy-dojo-training", "instance": "dojo-01"}
```

## Preflight

`scripts/dojo/preflight.ps1` (PowerShell 7.2+) checks a layout and prints one
`ok`/`FAIL`/`note` line per check. It never starts a server, connects to a
database or prints a credential; the only programs it runs are git (rev-parse,
remote, status, merge-base, with fsmonitor off) and the version queries of
cmake, Python and vswhere.

```powershell
pwsh -NoProfile -File scripts/dojo/preflight.ps1 -Layout <layout.json>                    # check
pwsh -NoProfile -File scripts/dojo/preflight.ps1 -Layout <layout.json> -Json              # machine-readable
pwsh -NoProfile -File scripts/dojo/preflight.ps1 -Layout <layout.json> -WriteProvenance   # record baselines
```

It refuses rather than passes whenever it cannot positively identify what it
protects: the layout's `production` paths must exist, the live core must be a
git checkout, the live `CMakeCache.txt` must name that core, and the live
`worldserver.conf` must yield readable database targets (a named pipe or an
unparseable value is refused). It then refuses a root that is, is inside or
contains the live install, its core, build, configuration, modules or
protected folders; a module set other than playerbots and dojo (plus listed
experiment modules); a module whose `.cmake` or `Add<dir>Scripts()` loader does
not follow its folder name (CMake would skip the one silently and the link
would miss the other), or a `mod-dojo` that does not ship `Dojo.Enable = 0`;
a module linked anywhere but to its place (the playerbots and dungeon-clear
roots, for any other the source's `modules/<name>`);
a file git ignores where the build or the database updater would read it (below
`src`, `conf`, `deps` or `data/sql` or a CMake file, in the core, playerbots,
dungeon-clear and each of the source's modules, and anything in the core's
`modules/` that is not behind a link), since a plain `git status` is silent
about it and the checkout counts as clean: AzerothCore ignores
`src/server/scripts/Custom/*`, `conf/*`, `data/sql/custom/*` and `modules/*`
(`.rej`, `.orig` and `.pyc` may stay; a tracked file marked `assume-unchanged`
or `skip-worktree`, and a folder git cannot open, are not seen);
a junction or symlink that leaves the isolated checkouts,
including one nested anywhere inside the core or a module; a missing or
mismatched marker; a training database that is not on loopback, names a live
schema (this machine under any name: loopback, host name or interface address,
is the live server) or uses the live database user; a production or busy port,
whether the layout requests it or a training `worldserver.conf` or
`authserver.conf` would bind it (a missing key means AzerothCore's default);
a non-loopback dojo endpoint; a `runtime/bin/configs` that is not a link to the
training configs (core #28351 reads module configs there); missing client data; and a core or playerbots
checkout that does not descend from the baseline commits in the provenance
manifest. A candidate for a core move is rebased onto a newer upstream and no
longer descends from the live checkouts: its layout names those upstream commits
in `bases` (`{"core": sha, "playerbots": sha}`, either or both). `-WriteProvenance`
then records each base beside the live baseline, after checking that the isolated
checkout descends from it; the descent check and `patches.ps1` count from the
recorded base, and a layout that stops naming the same base fails until the
provenance is written again. `-WriteProvenance` records the branch, commit, remotes and SHA-256
fingerprints of every dirty file for the live checkouts the dojo derives from
and for the isolated checkouts. It writes nothing until every live-install and
root check has passed, and then only inside the data root, never over a file
that is not a provenance manifest. Later runtime commands require that
manifest and the marker. Exit status is 0 when nothing failed, 1 on a failed
check and 2 for an unreadable layout.

## The native module

`modules/mod-dojo` follows mod-leeroy's shape: `CMakeLists.txt` hands `src/`
to the script loader, `mod-dojo.cmake` sets up the core's `modules` target,
`src/mod_dojo_loader.cpp` defines `Addmod_dojoScripts()` and
`conf/mod_dojo.conf.dist` ships the keys:

| Key | Default | Meaning |
|---|---|---|
| `Dojo.Enable` | `0` | the master switch |
| `Dojo.Marker` | `""` | must be `leeroy-dojo-training` for `Dojo.Enable = 1` |
| `Dojo.Instance` | `""` | the layout's instance, 1-64 of `A-Za-z0-9._:-` |
| `Dojo.Scenario.Manifest` | `""` | a scenario manifest by absolute path |
| `Dojo.Scenario.Sha256` | `""` | its pinned hash; both or neither |

The runtime (`src/Runtime`) reads them once at start and logs one line: `off`
(`Dojo.Enable = 0`), `refused` (on, but a disabled build, a missing marker or
instance, or scenario keys that are not an absolute path and a 64-digit
lower-case hash; logged as an error) or `armed` (a training build with its
training configuration). Off and refused start nothing and control no bot.
Armed loads the pinned scenario (see below); once it is ready the endpoint
opens (see *The endpoint* below), and the fixture actors move only through it
and the console's `dojo` commands. A config reload is reported
and never applied. `src/Lib` stays pure and is compiled into the core as well
as into the standalone tests. The disabled variant compiles no fixture,
arena, command or tick code at all.

The build has two variants, chosen by the CMake option `AC_ENABLE_DOJO`
(default `OFF`). Off is the disabled variant every core containing mod-dojo
gets: it refuses `Dojo.Enable = 1`. `ON` is the training variant, which
`mod-dojo.cmake` configures only when the core's other modules are absent or
disabled (playerbots and dojo, D02). The switch reaches the runtime sources
alone as `DOJO_TRAINING_BUILD`, so flipping it recompiles only those, and they
refuse to compile without it, which also catches a skipped `mod-dojo.cmake`.
CI's `build` workflow builds the disabled variant and then checks the training
variant with all three switches on, for compile errors only
(`scripts/ci/dojo_syntax.py`, clang). That covers the playerbots series' test
scenarios too, which else only a build configured with `-IntegrationTests`
compiles. It refuses to pass while a file of mod-dojo or mod-leeroy asks for a
`DOJO_` switch that its compile command does not set, a file of the series for
such a `PLAYERBOTS_` switch, or any of them for a header (`__has_include`) that
is not on its include path. It sees no Windows macros and no linker errors, so
the MSVC syntax check before a dojo build stays.
The core's own time and control hooks will read the same switch: their patch
series (`patches/azerothcore/`) declares it beside the other options in the
core's `conf/dist/config.cmake`, reports it in `src/cmake/showoptions.cmake`
and adds its definition there, as `WITH_COREDEBUG` does; `mod-dojo.cmake`'s
own declaration then does nothing.

mod-leeroy and mod-dojo both put their `deps/` on the `modules` target, and
the first include directory wins, so their vendored `nlohmann/json.hpp`
copies must stay byte-identical: `tests/test_module.py` and `mod-dojo.cmake`
both refuse a difference.

## Isolated build

`scripts/dojo/configure.ps1` and `scripts/dojo/build.ps1` build the layout's
core into its own build root. Both run the preflight first and stop unless it
passes; neither uses `ac-build.sh` or touches the live build.

```powershell
pwsh -NoProfile -File scripts/dojo/configure.ps1 -Layout <layout.json> [-Variant disabled|training] [-IntegrationTests]
pwsh -NoProfile -File scripts/dojo/build.ps1 -Layout <layout.json> [-Jobs 4]
```

`configure.ps1` configures a missing build root fresh (Visual Studio 2022,
x64, RelWithDebInfo only, static scripts and modules, both servers, no tools)
with Boost, MySQL and OpenSSL from the layout's `toolchain` section, and
reconfigures an existing one only when its cache names the dojo core and the
same generator. It checks that the generated script loader registers exactly
`mod_playerbots` and `mod_dojo` and that the variant reached the cache and the
runtime sources, then writes `dojo-configure.json` in the build root.

Both also run `scripts/dojo/patches.ps1` (below) and stop unless the isolated
playerbots checkout carries exactly the dojo's playerbots patch series;
`configure.ps1 -ApplyPatches` lets it apply a missing tail first.

`build.ps1` lowers its own priority to below normal (cmake, MSBuild and every
compiler inherit it), builds with a true global compiler cap (`-m:N`,
MultiToolTask, `EnforceProcessCountAcrossBuilds`, `CL_MPCount=N`, no node
reuse; default 4, at most 16) and reports the peak number of compilers its
build ran. Never
interrupt it mid-compile (CLAUDE.md, build trap 4); stopping the script leaves
the build running. It then checks the link, not just the exit code:
`modules.lib` defines `Addmod_dojoScripts`, `AddSC_dojo_world` and
`Addmod_playerbotsScripts`, `worldserver.pdb` names them,
`worldserver.exe` carries the configured variant's tag and not the other's,
and the copied `mod_dojo.conf.dist` keeps `Dojo.Enable = 0`. Its receipt goes
to the build root's `dojo-build.json` and to the data root's `builds/`; its
`compilers` are the path and file version of each `cl.exe` seen running in the
build (sampled every 3 s) and, when it kept objects, those of the receipt before
it, for a Visual Studio update changes the server of the same commits.
`compilers_note` says when objects were kept from a build whose receipt names
none. A `cl.exe` that ran and can't be named, or has no version, is a problem.
`build.ps1` looks for ignored files (as the preflight does, above) in every root
of the layout before it starts, and stops there if it finds one. It looks again
when it is done, and one found then is a problem in the receipt. One that came
and went in between is not seen.
Building starts nothing: running the worldserver needs the training realm and
its configuration.

## Training realm

`python -m leeroy_dojo realm --layout <layout.json> <command>` (Python 3.12,
stdlib only) provisions and runs one disposable realm. It never connects to
the live server: the layout's `database.port` may not be a live database port,
every client call refuses any other port before it runs, and anything that
changes data first checks the server's port, datadir and recorded
`server_uuid`. Credentials are generated locally, live only in git-ignored
files under the dojo runtime (client option files and the instance's configs)
and reach `mysql.exe`/`mysqladmin.exe` through `--defaults-file`, never a
command line or a log.

| Command | Does |
|---|---|
| `db-init` | writes `<server root>/my.ini` (loopback, its own port and data folder, X plugin, named pipes, shared memory, binary log and performance schema off, a small buffer pool) and initializes a fresh data folder with the installed MySQL binaries; an `--init-file` sets the root password, creates the four dojo schemas and a user with `ALL` on exactly those (`_` escaped in the grants) and nothing else |
| `db-start` / `db-stop` / `db-status` | runs `mysqld --defaults-file=<my.ini>` as a hidden below-normal-priority process (never a Windows service), shuts it down with `mysqladmin shutdown`, reports it |
| `db-check` | the instance's identity and options, its schema set, its users, the restricted user's exact grants and four refusals (create a schema, read `mysql.user`, grant itself more, drop another schema's table) |
| `provision` | copies the dojo build's worldserver and the DLLs it loads into the instance's `bin/`, then writes `configs/` from the build's `.dist` files and `scripts/dojo/training-rules.json` and links `bin/configs` to it (below); `--scenario` pins a manifest's hash in `mod_dojo.conf` |
| `schema-build` | runs the staged worldserver with `--dry-run`: the core's own auto-setup builds and updates the dojo schemas from the dojo core's SQL (`SourceDirectory`), the playerbots module's included, then loads the world once and exits |
| `sql-load --file <path> [--schema world]` | loads one `.sql` file into one dojo schema (world by default) as the restricted dojo user, once the server on the dojo port has shown it is the dojo instance; a file that names a live `acore_` schema or another dojo schema, switches schema with `USE` at any statement's start (after a `;`, a comment, or inside an executable `/*! */` comment), uses a mysql client command (`connect`, `source`, a backslash command) or leaves a quote or comment unterminated is refused before MySQL sees it; names inside strings and comments are not read. For rows the core's SQL does not carry, such as an installer's `--sql-out` file or another module's data |
| `accounts` | creates the RA admin (gm level 3, password kept in `secrets/ra.json`) and the fixture account (its password discarded) and points realm 1 at the dojo world port |
| `world-start` / `world-stop` / `world-status` / `ra <command>` | starts the worldserver after the preflight passes (working directory the instance, `AC_*` overrides stripped from its environment but for the settings one start is given by name, `bin/configs` linked first; `world-status` shows those settings), drives it through RA on loopback, and stops it with `server shutdown` so players are saved |
| `acceptance --scenario <json>` | opens the training arena, verifies both actors, closes it and compares the fixture rows before and after (see below) |

The training configs are each `.dist` with a reviewed set of differences:
loopback `BindIP` and `Ra.IP`, `MapUpdate.Threads = 0`, no console, RA on,
SOAP off and no raised process priority for the worldserver, and live's
`Death.CorpseReclaimDelay.PvE = 0` (core #28716 holds a rez accept for the
delay, which live never has; PvP keeps the stock delay; an instance provisioned
before that rule fails the preflight until `provision --configs-only --only
worldserver.conf` rewrites its config), and `AccountInstancesPerHour = 1000` (the core
refuses a non-GM, such as the SEC_PLAYER fixture or a bot, a sixth new non-raid instance in
an hour, stock 5; only a GM is let through, `MapMgr::PlayerCannotEnter`; a fixture enters a
fresh Blackrock Caverns instance for every stimulus and clear; raid maps never count; an
instance provisioned before that rule fails the preflight until the same `provision
--configs-only --only worldserver.conf` rewrites its config); for playerbots,
no random-bot population, accounts, guilds or arena teams, no queues and no
cheats (`Playerbots.BotCheats = ""`, empty world-buff matrix). `Playerbots.CommandServerPort
= 0` switches the bot command server off (the stock 8888 listens on every
address, and worlds would share it; an instance provisioned before that rule
fails the preflight until `provision --configs-only --only
modules/playerbots.conf` rewrites its config), and `MaxCoreStuckTime = 0` keeps
a suspended world from ending itself on resuming. Every world tick over 100 ms is
written with its time to the instance's `logs/Ticks.log`, five lines each, and no
longer to `Server.log`: the stock core writes one in 5 minutes at most, without a
time (`RecordUpdateTimeDiffInterval = 1`, `Appender.Ticks`, `Logger.time.update`; an
instance provisioned before that rule fails the preflight until `provision
--configs-only --only worldserver.conf` rewrites its config, with the world stopped.
That file belongs to a gate's build, so never do it between a gate's stimuli and its
last set). A session's copy in the run's folder holds its own ticks only, and an empty one
says that none was slow. A world that was suspended writes its whole pause as one tick when
it goes on. Gameplay keys
keep their stock WotLK values; the rules file lists the ones that must, every
other key must equal its `.dist` value and every `.dist` key must be present
so no compiled-in default can differ unseen. The preflight enforces the rules
before any start, and the armed worker checks the effective values again
(rates, expansion, level cap, arena preparation, map threads, bot cheat mask,
world buffs, random-bot settings) and refuses its scenario if any differs.

A layout may opt into one named overlay from the rules file's `overlays`
section with `"rules_overlay": "<name>"`: a reviewed exception where each key
has its own value and reason, held to that value instead of its stock or
training one. `provision` writes it and the preflight checks it like any
training value. An unknown name, a key without a value and a reason, a file
the rules do not cover and an isolation key are all refused, and every overlay
in the file is checked on each load whether a layout names it or not.
`brc-foundation` (`MaxPlayerLevel = 90`) is the level 90 foundation's boot
test, the first phase of the Blackrock Caverns gate. The armed worker still
refuses a scenario at any cap but 80. A layout that switches overlays needs
`provision --configs-only` before its next start.
`like-live` and `dungeon-gate-lab` belong to the readings between a dungeon's
sets and its release, never to a judged run: `realm sets` refuses both.
`like-live` is `dungeon-gate` with mod-leeroy on for the synthetic guild and a
named list of keys (`conf.LIVE_KEYS`) that no one types in: each entry says
`"from": "live"`, `provision` reads the value from the live install's own config
file at that moment, and the preflight reads it there again, so a realm fails
once live has changed until it is provisioned again. A key that stands in live's
file not at all or twice is refused. No other overlay may read live or set
`MapUpdate.Threads`, and never an identity, a port or a secret comes from there.
`dungeon-gate-lab` is `dungeon-gate` with the gear quality the plans ask for by
name, for dungeon-clear's lab, which can't name one. The lab's scenarios are in
`dojo/lab`; a world finds them by `DC_LAB_DIR`, never in the module's checkout,
since a file added there makes it dirty and no run starts on a dirty checkout.
`realm --layout <layout> brc-live <reading>` plays one of Blackrock Caverns'
three (PM, 2026-12-30), and which seeds, which overlay and what each is read for
is one table in `brc_live.py`: `corla-human` (seeds 61 to 65, `dungeon-gate-lab`),
`like-live` (66 to 68) and `clash` (69 and 70, both `like-live`). They come after
the sets: the runner refuses until a run of `realm sets` on the same build has
played every seed of A and B. It runs from the sets' checkout and holds the world's
rows from its first boot on, as they do. The report
(`live-report.txt` and `.json` in `<data>/runs/<stamp>-brc-live-<reading>-<id>`)
gives a reading's answer and never a gate's. Its first line names the bosses it was
read at and those nobody met, its second the sets' runs on this build with their
verdicts, and whether one ran on another binary or other rows, which the runner also
prints before the first seed. A try without the
person, with somebody hidden, in other gear, played by a second party or in an older
try's instance says nothing, and neither does a run without a boss pull that can be
read. A pull with a cut line, with more than 15 s without the healer's mana before
the first death, or missing in the numbers is named and counts neither way. A try that
was cut off with its group in the dungeon has spent its seed and is shown. At Corla
a win with something missing in its lines waits for a person, and a loss with a
Flame Caller in the fight counts neither way. A clash run without a line of proof
for each of the four bots is empty, which is not the same as no clash, and a run
of `like-live` needs the record that shows its group dressed and rested as asked:
what a run without its proof shows is named beside the answer and is none. For
`clash` the runner makes the lab's character mod-leeroy's owner, unless that is the
live owner's number, and takes the four bots into the synthetic guild, and puts both
back after each run; where the world went down first, the next world of the reading
clears the guild. While `mod_leeroy.conf` names that character its original lies in
the run's folder (`mod_leeroy.conf.original`), named in `state.json`. After a kill of
the runner `--resume` puts it back before anything is checked, with no world running
and only over exactly what the runner wrote; until then the preflight refuses every
runner and names the folder. A file that somebody changed since is left as it is:
the refusal names both, and `provision` makes it right.
`brc-foundation-stim` is the same cap plus mod-leeroy on, for the foundation's
in-world stimuli (`dojo found`, below) on the OfflineAcceptance build. An
overlay may set `modules/mod_leeroy.conf`, which the rules do not render, but
never its bridge (that stays on `ports.leeroy`), and its `Leeroy.HumanGuid` and
`Leeroy.GuildId` only as the fill markers `fixture-owner` and `fixture-guild`:
`provision` reads them from the dojo's own schemas by fixture name (Dojomaster
on DOJORAID, leader of Dojo Acceptance; exactly one row each) and refuses them
if either equals the live install's own value, read only from the live
`mod_leeroy.conf`. On a collision, change the fixture. The native factory
creates the fixture's human last (`DojoFixtureOrder.h`), so a fresh realm,
whose characters number from 1 like the live install's, never gives him its
first guid. A realm prepared before that keeps its fixtures' guids, since only
missing names are created: one whose human holds the live `Leeroy.HumanGuid`
is refused until its fixture is prepared again on fresh schemas. `provision`
and the preflight both refuse mod-leeroy on with its bridge anywhere but
`127.0.0.1:<ports.leeroy>`, and the preflight refuses a training
`mod_leeroy.conf` that leaves mod-leeroy on for the live install's human or
guild, overlay or not. Because the fill reads the synthetic guild's rows,
`provision --configs-only` under this overlay needs the dojo's mysqld up and the
guild prepared: on a fresh realm it stops at `mod_leeroy.conf` with "prepare the
synthetic guild first", the other configs already written and `mod_leeroy.conf`
as it was. `realm found` needs no such step, since it prepares the guild with
mod-leeroy off and fills after. Under the overlay it takes
mod-leeroy off (the synthetic guild's preparation boot, before the fill), or on
at the overlay's value with both ids filled.
`dungeon-gate` is the Cataclysm dungeon gates' realm (Blackrock Caverns,
brc-dojo-gate D1, D3 and 2c; Throne of the Tides): live's cap 90 and
`Playerbots.AddClassAccountPoolSize = 20`, with mod-leeroy off, so one realm
runs both dungeons' stimuli (`realm brc-stim`, `realm tott-stim`) and their
sets' `.dc test plan` runs with no new provision between them. The pool is where
`.dc test start` finds its party: one character per class, five distinct
classes, from the driver's faction only (the dojo's Dojodriver, which
dungeon-clear creates as a human warrior, so Alliance), one run at a time. A
bot's faction is a coin flip when playerbots creates it, so 20 accounts leave
every class at least two characters on that side with odds of about 0.9998 (2 in
10,000 against). The accounts and their characters are created at the realm's
first start under the overlay. It also writes G1's warnings where the sets
runner reads them (PM ruling 2026-12-22, stricter than live): `Appender.Errors`
keeps level 3 (warnings) as well as errors, and root (which maps, entities,
spells and scripts fall to), `server`, `mmaps`, `module` and `spells.scripts`
all reach it at warning level or more. `sql.sql` stays as live has it, errors
only, so SQL warnings are invisible on both sides.
`TempDir` stays inside the instance, because the core's updater writes its
mysql option file there.

Where the worldserver finds its module configs depends on the core. Up to
03fe7958 it reads `configs/modules/` relative to its working directory, the
instance. Core #28351 (36f812e9e, in 020e207d) reads them on Windows from
`<exe dir>/configs/`, which is the instance's `bin/configs/`, and a first boot
without them dies ("Not found modules config files", "Playerbots database is not
specified"). So `provision`, `schema-build`, `world-start` and `pb-acceptance`
make `bin/configs` a junction (a directory symlink elsewhere) to the instance's
`configs/` before the worldserver runs: both cores read the one copy the
preflight checks. It is idempotent and refuses anything else already at
`bin/configs` and a `configs/` inside the live configs or build. The preflight
fails a `bin/configs` that is not a link to the training configs, since that core
would load module configs (the playerbots database among them) no check had read.

### Scenarios and fixtures

A scenario manifest (`scenarios/*.json`) freezes the arena (map, battleground
type, arena type, bounds, preparation and match time, unrated), the two
synthetic fixture actors (account, names, arena side, start positions, a
staging point outside the arena) and their one shared loadout: level, race,
class, gender, appearance, talents with ranks and spell ids, glyphs, equipment
by slot, the kit's spells and ranks, the whole active spellbook and the
initial maximum health and mana. `python -m leeroy_dojo scenario
check|hash|pin <json>` validates its shape and pins the SHA-256 of its
canonical JSON next to it (`<name>.sha256`); mod-dojo's pure parser computes
the same bytes and refuses the same malformed documents
(`modules/mod-dojo/tests/fixtures/scenario_cases.json`). At start the armed
worker loads the manifest, refuses a hash other than the pin and validates
every id against the installed data: the map is an arena and the
battleground's start positions are the manifest's, the bracket exists, race
and class exist together, each kit spell has its name and rank and is the
highest rank for the level, each talent is the class's and its rank is the
talent's last, each glyph casts its spell, each item exists by name without
random properties and fits the race, class and level. A failed lookup refuses
the scenario; nothing is substituted.

`frost_mirror_small_v1` is two level-80 Human Frost Mages (71 points in Frost,
the Frost Nova and Ice Lance glyphs, Savage and Hateful Gladiator gear with no
gems or enchants) with the kit Frostbolt, Ice Lance and Frost Nova at their
highest ranks. The spellbook also freezes what ordinary rules give every such
character at each login (general abilities, the racial, the class skill
lines' first ranks of Fireball and Frost Armor, the talents' own spells); the
action catalog, not the spellbook, restricts what an actor may use.

The worker's console commands (RA or console only):

| Command | Does |
|---|---|
| `dojo status` | state, scenario hash, actors, arena, job and result, and the last evidence as one `dojo-evidence {json}` line |
| `dojo scenario` | every rule and id check, `ok` or `FAIL` |
| `dojo fixture create` | creates the named characters on the fixture account, refusing a name another account holds |
| `dojo fixture build` | logs them in, moves them to the staging point, applies the loadout under the core's own rules (`LearnTalent` checks points, tiers and dependencies), clears transient auras, verifies the result against the manifest, saves and logs out |
| `dojo arena open` | logs them in, verifies both against the manifest and each other, creates an unrated instance of the stock arena that no queue can join (registered for updates, never offered to the free-slot queue), invites and sends one actor to each side, and verifies them in the map: on their side, at their start (within 1 yd), on the ground, in bounds, loadout as frozen, full health and mana, identical to each other |
| `dojo arena close` | takes them out, during preparation or after the gates opened, removes the auras and the raid-leader flag the arena left behind, restores the staging baseline (nothing on cooldown, full health, mana and durability), logs them out and waits for the empty instance to go |
| `dojo fixture restore` | logs them in, moves them to the staging point, restores the staging baseline without touching items, talents or spells, verifies the loadout, saves and logs out |

The arena's stock win check stays off for the dojo's own instance for as long
as it exists, so leaving, logging out or dying there ends no match and records
no outcome or achievement criterion; the dojo will decide outcomes itself. A
fixture earns no achievement progress anywhere (the criteria and completion
hooks refuse it). A logged-in fixture is owned by the external controller
(below) from its AI's first tick. Every untriggered cast by a fixture that no
executor command produced is counted as a stock cast and reported; an owned
fixture's count is 0. This is ordinary arena entry, preparation and leaving
for one actor per side, not a claim that a stock queue supports 1v1.

`acceptance` snapshots every row of the fixtures (character, achievements,
arena stats and teams, quests, reputation, skills, spells, talents, glyphs,
items, mail, cooldowns, auras, groups) and realm-wide counts (characters,
arena teams and logs, battleground statistics, accounts, random-bot accounts
and characters, guilds) before opening and after closing. A progression change
fails it; position, played time, logout time and similar bookkeeping are
reported. It also fingerprints the live install before and after (config
hashes, the shared `Data` folder's listing, the live servers' processes and
the MySQL service) and records the worker's established TCP peers, which must
all be the dojo instance. Its report goes to
`<data root>/runs/<stamp>-realm-acceptance/`.

## External control and execution

### The playerbots hook

The dojo's own change to mod-playerbots is an external-controller interface
in `PlayerbotAI` (`src/Bot/PlayerbotAI.{h,cpp}`), shipped as a reviewed patch
series in [`patches/dojo/mod-playerbots/`](../patches/dojo/mod-playerbots)
(never `patches/mod-playerbots/`, which `scripts/ac-snapshot.sh` owns). The
same series also carries upstream's integration-test harness (0002 and 0003,
see *Playerbots integration tests*). The interface is inert until a caller
acquires a bot:

- `AcquireExternalControl(owner)` returns an epoch, unique for the process's
  lifetime, or 0 for a self-bot, a bot with a game-client master or one that
  is already owned. It drops what was queued for stock behaviour: reactions,
  chat commands and replies, queued packets and a pending interrupt request.
  `ReleaseExternalControl(epoch)` takes only the current epoch, so a stale
  owner cannot release a newer one, and resets the AI as a far teleport does
  (`Reset(true)`), so stock behaviour resumes from a clean state. Ownership
  lives in the `PlayerbotAI` and ends with it: a logout or shutdown ends it.
- The gate sits in `UpdateAI` right after the state checks and the fall
  information, before the cheat refill, `UpdateAIReaction`, the
  preparing-cast handling (cast cancellation and facing), the transport and
  group-master updates and `UpdateAIInternal` (chat replies, commands, packet
  handlers, the engines). Owned with no command is simply this gate's idle
  state.
- While owned, `HandleCommand` (both forms), `QueueChatResponse`,
  `DoSpecificAction`, `DoNextAction`, `CastSpell`, `CastVehicleSpell`,
  `RequestSpellInterrupt` and the master's packet handlers refuse their input
  and count it; the bot's own outgoing packets are dropped except root,
  unroot, knockback and dismount, which emulate what a client does.
- Housekeeping stays outside the gate: teleport and world-port acks and the
  bot session's packets (`PlayerbotHolder::UpdateSessions`), login and logout.

`scripts/dojo/patches.ps1 -Layout <layout.json> [-Apply] [-Json]` checks the
isolated checkout against the series: tracked files clean, and its commits
since the unchanged production provenance baseline exactly the uninstalled tail
of `patches/mod-playerbots`, followed by the dojo series, by stable patch id.
Installed production entries are recognized by commit ancestry and content or
by stable patch id in baseline history. A rewritten installed entry, a hole in
the installed prefix, duplicate patches, merge commits, unrelated changes or
the wrong order are refused. `-Apply` applies a missing tail with `git am
--3way` and never resets or drops a commit. Keep unreleased production fixes in
the committed production series before building their isolated candidate;
do not rewrite the provenance baseline to make a candidate pass.

When the layout names `roots.dungeonclear` and `mod-dungeon-clear`, `patches.ps1` also checks (never applies) that
clone: tracked files clean and its last N commits, N being the source's `patches/mod-dungeon-clear` series, equal the
series by stable patch id in order. A candidate whose `patches/` holds extra dc patches expects them in the clone; the
failure names the first differing patch with both ids.
It also checks the gate's place in `UpdateAI` on every run, as the pin
guard check does. The nightly `patches` workflow applies the series on top of
`patches/mod-playerbots` and runs the playerbots codestyle check.

0005 is the Blackrock Caverns plan hook. Production patch 0092 decides each bot's Corla beam and Karsh tank moves as a
plan (Stay, Go or Stuck) that its public queries reduce to yes or no. 0005 adds `BrcPlanHook::Plans()`
(`src/Ai/Dungeon/BRC/BRCPlanHook.h`), which remembers each bot's last plan of each kind and calls the observer a caller
sets with the plan before and after whenever one changes; `BRCTriggers.cpp` notes the plan at all four places it reads
one. Since 0105 the beam plan is Stay while a bot holds a post or walks to one, so its leaving is heard as a change too.
The first plan after an observer is set, or after `Clear()`, is no change, and with no observer nothing is
remembered or called. The gate's C5 counts Go/Stuck changes from it. Its tests are in
`patches/dojo/mod-playerbots/tests` (the tracker, and a check that all four reads are noted), built against a checkout
with both series applied.

### The controller and its executor

`src/Runtime/DojoExecutor.*` owns the scenario's two fixture actors, and only
them: the director registers the characters it resolved on the fixture
account, and the controller acquires a registered actor as soon as its AI
exists, unless the console handed it back. It never holds a pointer across
ticks; each tick it looks the actor up and compares epochs, so a logout or a
new AI shows as ownership lost. Acquisition neutralizes what stock behaviour
may have started (a cast, the spell queue, movement, auto-attack, a pet) and
traces it.

The executor plays the part of a client, so ordinary server rules apply. A
cast is a `CMSG_CAST_SPELL` request with the actor's cast count handed to
`WorldSession::HandleCastSpellOpcode`: costs, cooldowns, the global cooldown,
the spell queue window, range, line of sight, facing, crowd control and
immunity are the core's, and the result is what the server tells the session
(`SMSG_CAST_FAILED`, `SMSG_SPELL_START`, `SMSG_SPELL_GO`). Stop-cast is
`CMSG_CANCEL_CAST`, selection `CMSG_SET_SELECTION`, auto-attack
`CMSG_ATTACKSWING` and `CMSG_ATTACKSTOP`, each through its handler.
Facing turns in place with an orientation-only spline; movement is a spline at
the actor's own run (or run-back) speed for `250 ms`, keeping its facing, to the
first collision along the direction (`MovePositionToFirstCollision`). Movement
is refused while dead, stunned, rooted or without control; turning only while
dead or without control (a rooted client can turn). A command's parts run in
the order stop-cast, hold, facing, ability, movement, so a move launched with
a cast-time spell cancels it under the core's own rule. PlayerbotAI's
`CanCastSpell` and `CastSpell` (facing adjustment, pet autocast) are never
used, and nothing else is castable: pets are unsupported and a pet found at
acquisition is dismissed.

### Catalog, masks and the command queue

The v1 catalog (`src/Lib/DojoActionCatalog.*`, `leeroy_dojo.actions`, schema
`leeroy-dojo-actions-v1`) is entry 0, the noop, then every
`<ability>/<movement>/<facing>`: abilities `none`, one cast per kit spell in
manifest order, `stop_cast`, `target_enemy`, `clear_target`, `attack_on`,
`attack_off`; movements `hold` and eight directions relative to the facing;
facings `keep`, `toward`, `away` (the visible enemy). A cast's target slot is
fixed by its spell: the enemy for a spell that needs an explicit unit target,
the caster otherwise. For `frost_mirror_small_v1` that is Frostbolt, Ice
Lance and Frost Nova only, 244 actions, SHA-256
`60d4f7e4b05d7548bb142bb2e71e0a862809658470fd61dbe499fde86242712a`; the
acceptance publishes it as `<data root>/manifests/actions-<scenario>.json`.

Masks are a pure function of what the actor knows (`ActorKnowledge`, taken
from its delayed observation; see below) and mask only what cannot succeed
(D23); the noop never is. A wait (cooldown, global cooldown, a cast in
progress) masks only when it outlasts the knowledge's age (the 100 ms
perceptual delay), the command delay and the core's spell queue window
together; mana only when one regeneration tick could not cover the cost; range
only beyond a 3-yard slack. Facing with `keep`, roots, stuns and immunity
are left to execution, and so is line of sight as a rule; but an enemy out of
the actor's sight is not visible to it (see the observation below), so once
that has been perceived its enemy-targeted actions are masked as `no visible
enemy`, and a forced one is still the core's to refuse. Turning away
while casting a front-facing spell is the one combination masked in every
state. The knowledge read calls only getters, and the cost and range lookups
pass no spell, so `ApplySpellMod` registers and drops no charge; `dojo
control maskcheck` fingerprints both actors (selection, auras with stacks and
charges, cooldowns, global cooldowns, the current spell, the spell queue,
position, splines) before and after any number of queries. Both languages run
the shared cases in `modules/mod-dojo/tests/fixtures/action_cases.json`.

`DojoActionQueue` holds one pending command per actor (D30): it becomes due
150 ms after its input; a new command replaces a pending one that has not run
and is recorded as superseding it; a noop keeps whatever is pending; an
executing command is never superseded. Release, logout and shutdown drop the
pending command and record why.

### Tracing

Every action is traced with its producer, origin, action id, input, due and
execution times and the outcome or reason: `executor`, `acquire`, `release`,
`harness` (acceptance set-up), `core` (a cast the core cancelled because the
actor moved, a selection or auto-attack the core ended) or `stock` for
anything no one here asked for, which is what a gate failure would look like:
an untriggered cast, a movement spline or motion generator the executor did
not start, a new selection, auto-attack or pet. Each record carries the episode
generation it was made in and is kept in a bounded buffer of 4096 that the
tooling drains into its run files with `dojo control trace since <seq>`; a gap
in sequence numbers is reported as lost records. Only ownership, generation
and neutralize records, dropped or refused commands, changed fingerprints and
stock actions are also logged to `Server.log` as `dojo-trace {json}` lines.

| Command (console or RA) | Does |
|---|---|
| `dojo control status` | ownership, epochs, the AI's skipped updates and refused inputs, the pending command, counters and each actor's state, as one `dojo-control {json}` line |
| `dojo control own <0\|1\|all>` / `release <...>` | acquire again, or hand an actor back to stock behaviour |
| `dojo control act <0\|1> <action>... [force]` | submit commands by name or index; a masked action is refused unless forced |
| `dojo control masks <0\|1> [all]` | the actor's knowledge, the reason per ability and facing, and with `all` the mask bits |
| `dojo control maskcheck <0\|1> <n>` | n mask queries, and whether either actor's fingerprint changed |
| `dojo control trace [n]` / `trace since <seq> [max]` / `actions` | the last trace records, or those after a sequence number; the catalog's canonical JSON |
| `dojo harness place\|mana\|restore\|los\|kill\|cooldowns\|disconnect` | acceptance set-up in the training arena, each traced as `harness`: placement, mana, the staging baseline, a line-of-sight probe, a death by the actor's own hand (no kill credit), clearing an actor's cooldowns and global cooldown (returns the time), and ending an actor's session as a dropped connection would |

`python -m leeroy_dojo realm --layout <layout.json> control-acceptance
--scenario <json>` runs the plan's Task 6 acceptance and writes its evidence to
`<data root>/runs/<stamp>-control-acceptance/`: owned idle actors produce
nothing; a released actor resumes stock behaviour and stops when re-owned;
mask queries change nothing; the global cooldown, insufficient mana, rooted
movement, line of sight, interruption, a superseded command and a target
moving behind a cast are refused or carried out by the core's rules with the
reason recorded; and the worldserver shuts down while both actors are owned,
its logs showing ownership held to the end. Fixture rows are compared before
and after and the live install is fingerprinted, as in the realm acceptance.

## Observations and episodes

### The actor observation

`leeroy-dojo-observation-v1` (`src/Lib/DojoPerception.*`, `leeroy_dojo.observation`)
is an ordered list of numbers, each a raw quantity divided by its field's
scale and clipped to the field's bounds, with a defined value for when what it
describes is missing. Both languages build the same schema from the action
catalog and hash its canonical JSON
(`modules/mod-dojo/tests/fixtures/observation_cases.json`); for
`frost_mirror_small_v1` it has 137 values, SHA-256
`81802928597a300914e6b0004747a07c7ebb07fa87884556cb8191287c9e41a0`. In order:

| Group | Fields |
|---|---|
| context | class one-hot (the ten WotLK classes), level, talent points per tree |
| match | the time left of the scenario's match limit |
| self | alive, health, mana, global cooldown, casting and which kit spell, cast time left and progress, a request in the core's spell queue; per kit spell known, cooldown, cost and in range; position in the arena frame, facing, distance to the edge, velocity, moving, run speed; rooted (and for how long), stunned, silenced, frozen, in combat, Fingers of Frost charges; the pending command (present, ability, moves, due) |
| enemy | present, visible, age since last seen; health, mana and alive as last seen; its position relative to the actor's own; while visible, whether it faces the actor, its velocity, its cast bar, its effects (rooted, stunned, frozen, slowed) and whether it targets the actor; per kit spell a cooldown inferred only from uses the actor saw, with an unknown flag |
| events | the four newest kit casts (started, completed, stopped) and deaths the actor saw, newest first: present, age, by self, kind, kit spell |

Each world tick, after the maps have updated, the runtime
(`src/Runtime/DojoObservation.*`) reads both actors' authoritative state with
getters only and gives each actor a percept: itself, the enemy only while it
is visible (in the map, detectable and in line of sight from eye height), and
the cast starts, casts and interruptions its own session was told of whose
caster it could see. The enemy's cooldowns, global cooldown, spell queue and
pending command never enter a percept; neither does where it is while out of
sight. A percept matures 100 ms after it was taken (the perceptual delay,
D30), and only matured percepts update the actor's memory (the enemy last
seen, its kit uses seen, recent events) and make its observation and mask
knowledge at a decision, so any change reaches an actor no sooner than 100 ms
later and a hidden one not at all. The delay is checked from timestamps, not
by waiting, so it holds unchanged on simulation time. The authoritative state
is kept as separate debug records and printed on separate console lines; it
is never part of an observation.

### Episodes and their reset

An episode is a generation. `dojo episode reset` starts the next one and
returns at once; the reset completes over later ticks. It first drops every
pending command and in-flight cast record of the old generation and holds both
actors' perception, so nothing of the old episode can execute, be traced to it
or be perceived in the new one; an action id from before the generation is
refused if it ever reaches the executor. The director then tears down
whatever is there (out of the arena, the dead revived by leaving, the staging
baseline restored, both logged out, the old instance closed with no outcome)
and reconstructs it: fresh logins (new `Player` and `PlayerbotAI` objects, so
no aura, diminishing return, threat, combat, spell event, projectile, motion or
AI cache survives), the staging baseline restored and the loadout verified, a
new unrated instance with one actor per side. After the stock preparation the
gates open; the episode then verifies the clean state of both actors (loadout,
full health and mana, no transient aura, cooldown, global cooldown,
diminishing return, combat, selection, auto-attack, movement, spell, spell
queue, pet or pending command, freshly owned, at its start and facing, on its
side), starts their perception, and becomes ready only once each actor has an
observation made under the delay and both still stand at their start. Until
then nothing reports the reset complete; a failure leaves the episode failed,
and the next reset starts from whatever is there. A running episode is aborted
(never scored) when an actor goes offline or loses ownership, perception
stops, or the core ends the arena; the scenario's match limit ends it.

| Command (console or RA) | Does |
|---|---|
| `dojo episode reset [reason]` | starts the next generation's reset; `dojo-episode-reset {json}` with its generation and token |
| `dojo episode status` / `evidence` | phase, generation, timings and counts; the last reset's clean-state evidence and both initial observations |
| `dojo episode observe [full]` / `decide <a0> <a1> [force]` | both actors' observations now (with the values and mask bits); one decision for both actors answering the same observations, masked actions refused unless forced |
| `dojo episode schema` / `debug [n]` | the observation schema and the actor context; the last n authoritative debug records |
| `dojo episode abort [reason]` / `fault <leave\|arena\|none>` | abort the episode (an abandoned reset's completion is then ignored); arm a one-shot teardown fault for the next reset |

`python -m leeroy_dojo realm --layout <layout.json> reset-acceptance
--scenario <json> [--resets N]` runs the plan's Task 7 acceptance and writes
`<data root>/runs/<stamp>-reset-acceptance/`: a reference reset straight after
a worldserver restart, then N consecutive resets from idle, mid-combat, a
death, a cast in progress, a root, a command inside its delay, a projectile
in flight, an actor's session ended, the console connection dropped mid-reset,
both teardown faults, an abort mid-reset and hidden changes (the actor's own
cooldown cleared, the enemy's cooldown cleared, the enemy moved out of sight),
then a second restart reference. Each completed reset must pass the worker's
checks, equal the reference in clean state and initial observations, equal the
manifest's own expectation, change no progression row and show no stock action
or old-generation record after it began. The run keeps actor observations
(`observations.jsonl`) and authoritative debug records (`debug.jsonl`) in
separate files, beside the drained trace, every reset's record and the
worker's logs.

On the controller's side `leeroy_dojo.memory.EpisodeMemory` holds every
actor's history and every policy's memory for one episode, clears them all
when a reset result arrives and refuses a result from another episode or an
older generation afterwards.

### Outcomes and rewards

The dojo decides every outcome itself (the arena's stock win check stays off),
each world tick from both actors (`src/Lib/DojoOutcome.*`,
`leeroy_dojo.outcome`, shared cases in
`modules/mod-dojo/tests/fixtures/outcome_cases.json`): a team is alive while
any member is; no team alive is a simultaneous death, exactly one alive is a
death won by that team, and otherwise the scenario's 180 s limit is a draw (a
death on the limit's tick still decides). The episode then ends; an ended
episode keeps its senses until the next reset, so its terminal observations
can still be read. The terminal reward is +1 to the winner, -1 to the loser
and 0 on a draw; the optional shaping is `0.05 * (Phi(next) - Phi(current))`,
Phi being team 0's mean health fraction minus team 1's with the dead counted
as 0, and 0 at every terminal state, so it telescopes to nothing over an
episode. Both are computed from the authoritative state, never shown to an
actor, and reported separately.

The core's arena scoreboard still counts damage done, deaths and killing
blows; the episode keeps its own tallies of the same (damage after absorbs as
the scoreboard counts it, from the `OnDamage` hook; completed untriggered
casts by spell from the end of `Spell::_cast`) and keeps both, as they were
when it ended, for reconciliation (`dojo episode score`).

An episode has a mode. `console` is the console's `reset` and `decide`;
`protocol` is the endpoint's reset and steps, which the console may then
neither reset nor decide for (it may abort); `stock` is the native system
baseline: `dojo episode stock` hands both actors of a running console episode
back to stock playerbots for the rest of it (D25). The dojo still decides its
outcome, and both actors are owned again when it ends.

## The endpoint

Once the scenario is ready, the worker opens the protocol below on
`127.0.0.1` with an ephemeral port (`src/Runtime/DojoEndpoint.*`) and writes
a process receipt next to the worldserver's `PidFile`
(`<runtime>/run/dojo-endpoint.json`: pid, host, port, scenario and its
hash). One controller at a time; the transport's io thread only frames and
decodes lines, and everything else runs on the world thread, once per tick,
after the episode's own update.

This is milestone M1's realtime diagnostic controller, not a pauseable
environment, and `hello` says so: `clock` is `{mode: realtime, paced: true,
pauseable: false, decision_ms: 200, tick_ms, command_delay_ms: 150,
perceptual_delay_ms: 100, spell_queue_ms: 400, time_limit_ms: 180000}` and
`rng` promises neither scenario seeds nor combat replay. The schemas are
named with their hashes (`leeroy-dojo-observation-v1:<sha256>`,
`leeroy-dojo-actions-v1:<sha256>`), so `hello`'s `expect` checks them
exactly, and the action names are the catalog's with `/` written as `.`
(protocol ids allow no `/`).

- **reset** is the episode's own (fresh instance, fresh logins, clean-state
  checks) and is answered only once the episode is ready, with both actors'
  delayed observations and masks; a refused or failed one is
  `aborted`/`reset_failed`.
- **step** queues both actors' commands through the controller (producer
  `protocol`, origin `step:<generation>:<decision>`) when the world thread
  takes the step, under the ordinary command delay. The world keeps running:
  the step completes on the first tick at least 200 ms of game time later, or
  at once when the episode ends. `elapsed_ms` and `substeps` are the game time
  and world ticks that actually passed since the observations the commands
  answered, controller time included.
- **events** are the controller's trace records since the last boundary
  (commands queued, superseded, kept, executed, rejected or dropped, casts
  started, completed, cancelled or failed, the core's own cancellations, and
  anything stock), with the protocol's `action_id` and the executor's own id,
  plus the episode's `damage` (actor, target, amount) and `death` events.
- An episode the worker aborts (an actor offline or no longer owned,
  perception stopped, the core ending the arena, a console abort) is a worker
  fault to the lifecycle (`aborted`, reason `fault`), never a lost game.
- The authoritative state at every decision boundary (the observer's debug
  record and both actors' health) is kept apart, never in a result:
  `dojo endpoint boundaries [from] [max]` serves it to the tooling's separate
  debug stream.

| Command (console or RA) | Does |
|---|---|
| `dojo endpoint status` | listening port, receipt, session, lifecycle state, the protocol episode and counters, as one `dojo-endpoint {json}` line |
| `dojo endpoint boundaries [from] [max]` | the authoritative state at each decision boundary of the latest protocol episode, `dojo-boundary {json}` lines |
| `dojo episode stock` | hands a running console episode to stock playerbots as the system baseline |
| `dojo episode score` | the outcome, the core's scoreboard and the dojo's tallies, live or as they were when the episode ended |

## Diagnostic episodes and G1

`leeroy_dojo.policies` holds the controlled baselines (D25), each a
deterministic function of its seed, the episode and the observations and
masks it is given, and never asking for a masked action: `noop`,
`random_legal` (uniform over the open actions, SplitMix64 seeded by seed and
episode) and `frost_duelist`, a small authored Frost Mage script that is the
controlled baseline for later learning (closes in while out of Frostbolt
range, Frost Novas an enemy within 9 yards, spends Fingers of Frost or a
frozen enemy on Ice Lance, otherwise Frostbolts facing the enemy, and never
interrupts its own cast or pending command).

`python -m leeroy_dojo replay <episode dir> [--json]` replays a recording
without a game client: it verifies the chunks and footer, rebuilds the catalog
and schema from the header and checks them against the published hashes,
checks every observation against the schema, every mask (noop open, requested
action open), every action id, the continuity of each observation into the
next decision, the terminal rewards and the events' action ids, and rebuilds
the header's policies to show that each one requests exactly what was
recorded. An aborted or incomplete episode is reported as excluded.

`python -m leeroy_dojo realm --layout <layout.json> g1 --scenario <json>
[--quick]` runs the plan's Task 8 on the training realm and writes
`<data root>/runs/<stamp>-g1/`: frost_duelist against itself three times,
random_legal against frost_duelist on both sides, both actors idle to the
limit (a draw), both killed by the harness on one tick (simultaneous death),
the controller's connection dropped right after a committed step and an
actor's session ended mid-episode (both aborted and excluded), and two stock
baselines. Each recorded episode's header carries the scenario manifest,
catalog kit, schemas, the worker's `hello`, every code version (source, core
and playerbots commits, the build receipt and the worldserver's hash), the
policies with their versions and seeds, and the seeds. Each finished episode
is reconciled with the core: damage and death events against the scoreboard
and the dojo's tallies, completed casts against the core's completed-cast
hook, the outcome against the scoreboard's deaths, and the shaping rewards
against the health at each boundary. The run keeps `g1-report.json` and
`G1.md` (the gate's checks, citing the latest `reset-acceptance` and
`control-acceptance` runs), `scenario-description.json` (one complete,
reproducible description), `episodes/`, `debug/` (boundary state, apart from
the recordings), `replays/`, `trace.jsonl`, `control-audit.jsonl` (each
requested command and its final outcome), `reset-results.json` and
`protocol-results.json` (the plan's evidence files, each naming the gate and
its input hashes), `outcomes.jsonl`, the RA transcript and the worker's logs.

The stock baseline is a separate system benchmark, not a controlled
comparison: stock playerbots reads the server's own unit state (no perceptual
delay, visibility model or masks), reacts on its own timing, uses the whole
spellbook, talents and pets, and casts through playerbots' own helpers (which
turn it to face its target); bot cheats stay off.

## Protocol

Version 1 is NDJSON on a loopback socket between one controller and one
worker. Each line is a JSON object of at most 256 KiB (UTF-8, without the
newline) with `"v": 1`, a `"type"` and a request `"id"` (1-64 characters of
`A-Za-z0-9._:-`). Unknown fields, more than 64 nested containers, NaN, a byte
order mark, invalid UTF-8 and an integer that no double can hold are refused;
such a number makes the whole line not JSON, so its id is not echoed. A line
of only spaces, tabs and carriage returns is skipped; anything else, a lone
vertical tab or form feed included, is decoded. Every request line gets
exactly one response line: `<type>_result` with `"ok": true`, or
`"type": "error"` with a `code` and a free-text `message` of at most 256
bytes (an echoed field name or worker reason is clipped).

| Request | Fields | Result |
|---|---|---|
| `hello` | `protocol {min,max}`, optional `client`, `expect {observation_schema, action_schema, scenario}` | `session`, `protocol`, `state`, `bounds`, `worker`, `scenario`, `schemas`, `actors`, `actions`, `clock`, `rng` |
| `reset` | `session`, `episode` (new), `decision` (0), `scenario_seed`, optional `scenario` | `episode`, `decision`, `generation`, `scenario`, `scenario_seed`, `sim_ms`, `observations` |
| `step` | `session`, `episode`, `decision`, `actions`: one `{actor, action}` per controlled actor | `decision`, `next_decision`, `generation`, `requested` (with `action_id`), `elapsed_ms`, `substeps`, `sim_ms`, `observations`, `events`, `rewards`, `terminated`, `truncated`, `outcome` |
| `status` | optional `session` | `state`, `session`, `episode`, `decision`, `generation`, `in_flight`, `draining`, `abort_reason` |
| `close` | `session`, optional `reason` | `session`; the worker then closes the connection |

The connection's session comes from `hello`, and reset, step and close must
carry it. The worker reports its scenario, observation and action schemas,
the actor slots and teams, the action catalog (`actions[0]` is always
`noop`), the clock (`substep_ms`, `decision_ms`, paced or not) and what its
RNG can promise (`scenario_seed`, `combat_replay`) separately. `observations`
is one `{actor, obs, mask}` per actor in slot order: `obs` is that actor's
permitted numbers and `mask` one 0 or 1 per catalog action, with noop always
open. A step must name a command, an explicit noop included, for every actor;
commands for one decision share the observation they answer. Each command's
`action_id` is `decision * actors + actor`, and every execution event that
results from it, possibly in a later step, carries that id. `rewards` is one
`{actor, terminal, shaping}` per actor. `outcome` is null while the episode
runs, else `{reason, winner}`: `death` (winner is a team),
`simultaneous_death` or `time_limit` (no winner) end it as `terminated`;
`external` is a known-valid cutoff and sets `truncated` instead.

Lifecycle: `booting -> ready -> resetting -> awaiting_action -> stepping ->
awaiting_action | terminal`, with `aborted` and `closing` exits. A reset is
accepted in `ready`, `awaiting_action`, `terminal` and `aborted`, never while
an abandoned operation is still draining. A step is accepted only in
`awaiting_action`. Disconnecting, closing, a worker fault, a failed reset or
an invalid or oversized result aborts the episode: the worker is told to tear
it down, and it is never delivered as a lost game. The next session starts a
fresh episode with a reset.

Exactly-once rules:

- One reset or step is in flight at a time; another gets `busy`.
- An exact duplicate (same id, same canonical payload) of the request in
  flight is answered when it completes, up to `max_copies` answers in all
  (the original included; the transport's inbox capacity, 16); a copy beyond
  that gets `busy` at once. A duplicate of a recent result is answered from
  the bounded cache, without touching the world. A different payload under a
  known id is `conflicting_duplicate`. A duplicate whose result has left the
  cache is validated afresh and fails as `wrong_step` or `stale_episode`.
- A request refused before it was applied leaves no trace; resending it
  after a fix is a new request.
- Each reset and abort starts a new generation. Completions and world
  callbacks carry the generation they began under and are ignored once it
  is old, so an abandoned operation cannot touch the next episode.
- Each `begin_reset` and `begin_step` effect carries a `token`, unique for the
  worker's lifetime, and a completion names the generation and token of the
  operation it finishes. Anything else is stale, so a late or repeated
  completion of decision N can never answer decision N+1, and only the
  abandoned operation's own completion ends a drain.
- Reconnecting never guesses which step was applied: the old session's
  episode is aborted.

| Error | Meaning |
|---|---|
| `malformed` | not JSON, not an object, a missing, unknown or ill-typed field |
| `line_too_long` | over the line bound; the connection is closed after it |
| `unsupported_version` | a protocol, schema or scenario the worker does not speak |
| `not_ready` | not allowed in the current state (no hello yet, booting, terminal, draining) |
| `bad_session` | not this connection's session |
| `busy` | another reset or step is in flight, or `max_copies` copies of this one already are |
| `stale_episode` | not the current episode, or an episode id used in the last 64 resets |
| `wrong_step` | not the expected decision index |
| `conflicting_duplicate` | a known request id with a different payload |
| `invalid_action` | a missing, repeated or unknown actor, or an unknown or masked action |
| `aborted` | the episode was aborted; `reason` is `disconnect`, `closed`, `fault`, `reset_failed` or `invalid_result` |
| `result_overflow` | the result would exceed a bound; the episode is aborted, never truncated |

Bounds, published in `hello_result`: 256 KiB per line, 2 controlled actors,
64 events per step result, 8 cached results, 64 remembered episode ids, one
request in flight and 16 answers owed to it (`max_copies`).

The worker adapter performs the state machine's effects: `begin_reset` and
`begin_step` (each with its generation and token), `abort`, `release` (the
session ended) and `close_connection`. Worker payloads are typed as strictly
as requests: an actor slot, mask bit or millisecond count is an integer,
never a bool or a float, and a result that cannot be encoded aborts the
episode. Both implementations run the golden cases in
`modules/mod-dojo/tests/fixtures/dojo_protocol.jsonl` (worker descriptions,
line framing, decoding and whole sessions); its expectations are written out
in `make_dojo_protocol.py` without importing either one.

## Transport

`Dojo::Transport` (C++, header-only Boost.Asio) and `leeroy_dojo.transport`
(Python, for the fake worker) are the worker's side of the socket. They bind
loopback only, port 0 for an ephemeral port that the worker records in its
process receipt. One controller at a time: another connection gets a `busy`
error line and is closed. The io thread only frames lines and decodes them
into pure data; the worker thread polls connect, line and disconnect events
and sends responses. Nothing is dropped to relieve pressure: while the worker
has not taken 16 lines, or 64 responses wait unwritten, reading stops and TCP
pushes back on the controller. Each connection has a serial, and a response
for a connection that has gone is dropped, since its session has ended.

## Fake worker, recorder and smoke

`leeroy_dojo.fake_worker` runs the transport, the lifecycle machine and
`fake_game.FakeDuel`, a deterministic two-actor duel that is not WoW but has
the contract's shape: 10 ms substeps in 200 ms decisions, a 150 ms command
delay, one pending command per actor (a new one supersedes it, noop keeps
it), a bolt whose damage lands after its cast with the action id that started
it, an instant lance, a global cooldown, rejections with a reason,
simultaneous death and time limits, the +1/-1/0 terminal reward with
optional potential shaping, a worker-lifetime clock that a reset does not
rewind, and seeded combat that replays exactly. Its records of what the world
did keep at most 100 000 entries each. `leeroy_dojo.client` is a blocking
controller that resends an identical line after a timeout (never more copies
than the worker's `max_copies`), discards the extra answers it is owed, and
raises `UnexpectedAnswer` for any answer it never asked for.

`leeroy_dojo.recording` writes an episode as `header.json` (scenario, seeds,
worker and schema versions, clock and RNG capabilities, bounds, policies),
chunks of up to 64 decision records each closed by a trailer with its
SHA-256 and a hash chain that starts from the header's SHA-256, and
`footer.json` with the outcome, the header's hash and every chunk's hash,
written last. A chunk is renamed into place only when complete. The episode's
directory is named after its id, which must be one safe path component (no
leading or trailing dot, no colon, no Windows device name). `verify_episode`
names a missing, unfinished, altered or foreign chunk, a replaced header, a
missing footer, a terminal record that is not the last, and a last record
whose flags do not match the footer's `terminated` or `truncated` outcome
(an aborted episode may end anywhere); `load_transitions` refuses an episode
that is incomplete or aborted.

```bash
.venv/Scripts/python -m leeroy_dojo protocol-smoke --fake [--out DIR] [--json]
.venv/Scripts/python -m leeroy_dojo verify-episode DIR/episodes/smoke-a
```

The smoke plays three recorded episodes against an in-process fake worker:
one with a step delivered twice and a result replayed from the cache, one cut
by dropping the connection right after a step was sent, and one on a new
session that must replay the first exactly. It checks that every decision
advanced the world once, that the old session is refused, that the cut
episode is aborted and excluded, and that a deleted final chunk and a crash
before the footer are both caught. It writes only under its output directory
(a new temporary directory by default) and exits 0 when every check passes.

## Micro-sim: Death and Decay

`leeroy_dojo.microsim` is an offline simulator of one raid mechanic, Lady Deathwhisper's Death and Decay, used to
optimise the bots' answer to it before anything is built natively. It needs no server: numpy (the `microsim`
extra) for the simulator, its fidelity gate and the sweep, and Torch for the trainer only. Nothing else in the
package imports it, and its package, CLI and `extract` need neither (`test_package.py` enforces both).

- **Arena** (`arena.py`). Facts from the core script and Spell.dbc: cast on a random member of the threat list,
  first at 10 s and then every 22-30 s; 8 yd radius plus the target's 1.5 yd reach (9.5 yd); 10 s; a tick on
  landing (`SPELL_ATTR5_EXTRA_INITIAL_PERIOD`) and every second after, 11 in all; who holds the aura is re-read
  every 500 ms of map time, rounded up to a map update. Clocks are drawn at reset, so a step is deterministic and
  resolved exactly between its start and end.
- **Current rule** (`rules.py`). The bots' answer as mod-leeroy's mechanic responder gives it: perceive on the next
  AI update (`ReactDelay` 100 ms plus up to 200 ms, a floor every rule shares), a further delay and a caster's
  cast lock, a straight walk to 11.1 yd from the centre, and the mechanic guard holding them out (with a leak).
  `evaluate(rule)` is the shared evaluator and the hook for a program-search loop: any callable from a view to
  velocities.
- **Fidelity gate** (`fidelity.py`). The rule is calibrated on his combat log (its Death and Decay at the
  millisecond) and his stored `tg_` Deathwhisper pulls; every check is labelled as a calibration target or held
  out (offline raids, per-role time inside, stays, random targets, first tick to exit), and the gate passes only
  when all are within 2x. Pulls whose recorded boss cast list is full (the recorder keeps 64) are left out: their
  later casts are missing while the members' totals cover the whole pull.
- **Optimisers.** `sweep.py`: CMA-ES over the rule's constants (X2). `ppo.py`: one small shared policy, PPO in the
  batched Torch environment (`torch_env.py`; a test holds its float64 step to the numpy reference exactly, and its
  float32 step in aggregate), rewarded for fewer ticks and less DPS lost, with a KL pull toward a behaviour-cloned
  model of his movement (`style.py`, from his tap read on a bot's clock). `compare.py` runs everything on the same
  layouts, targets and clocks, with a discriminator's AUC between his steps and each one's.

Data and outputs live outside the repository, in the directory given by `--data` (or `$LEEROY_MICROSIM_DATA`);
here that is `F:/azerothcore/dojo-data/microsim/`. `extract` reads the live databases read-only (a `mode=ro` URI,
and SQLite's backup API for the tap).

```bash
uv venv --python 3.12 F:/azerothcore/dojo-runtime/microsim-venv
py=F:/azerothcore/dojo-runtime/microsim-venv/Scripts/python.exe
uv pip install --python $py -e "dojo[test,microsim]"
uv pip install --python $py torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
export LEEROY_MICROSIM_DATA=F:/azerothcore/dojo-data/microsim
$py -m leeroy_dojo.microsim extract --mind-db F:/azerothcore/mind-data/mind.db \
    --log <combat log> --move-db F:/azerothcore/mind-data/telemetry/move.db
$py -m leeroy_dojo.microsim calibrate && $py -m leeroy_dojo.microsim gate
$py -m leeroy_dojo.microsim style && $py -m leeroy_dojo.microsim sweep
$py -m leeroy_dojo.microsim train --lam 0.1 --seed 0 --iterations 200 --envs 256
$py -m leeroy_dojo.microsim compare
```

**Halion arena** (`--arena halion`: `halion_arena.py`, `halion_rules.py`, `halion_gate.py`). Fiery Combustion in
the physical realm, 10/25 and heroic: the 30 s debuff adds a mark every 2 s; when it ends (here: the RS strategy's
own removal at one of its two fixed spots, expiry or death) a blast hits the carrier's allies within 12 yd and a fire
of 6 x (1 + 0.1 x stacks) yd burns for 60 s, ticking every second (heroic adds a stacking 16 s debuff); Meteor Strike
and Flame Breath are obstacles. The current rule is playerbots' RS answer (Nitro Boosts to the spot, the scripted
removal there, no dispel) plus stock `avoid aoe`, which reads the fire at its unscaled 6 yd plus both reaches. Its
gate first scouts the stored pulls (a full boss cast list, the owner's own carries, a raid down through the casts
each rule a pull out) and then needs a combat log: `extract --arena halion --mind-db ... --log <log>` reads every
carry and links it to the fire it summoned, and `gate` replays each one on the real layout, calibrated on carry time
with the rest held out. Through each replay every member's realm follows its logged (or inferred) twilight spans, the
RS spot in use follows the logged meteors' ping-pong (a marker placed mid-carry turns the carrier), and nothing after
the end of the log window the measured counts come from is simulated; a carry whose fire outlives that
window is kept, and the listing counts it as truncated. A count check is judged within 2x once it reaches 10, by an exact Poisson test below that;
PASSED needs two informative held-out checks that do not follow from carry time, else the gate is INCONCLUSIVE (data)
and says about how many more bot carries it needs. Without a log it reports BLOCKED (data) and what would close it.
No optimiser runs for this arena until its gate passes;
`compare` evaluates the current rule only, each recorded pull under its own difficulty (a pull whose difficulty
cannot be read is listed and left out). Its data lives in its own directory (here
`F:/azerothcore/dojo-data/microsim-halion/`).

```bash
$py -m leeroy_dojo.microsim --data $DH --arena halion extract --mind-db F:/azerothcore/mind-data/mind.db --log <log>
$py -m leeroy_dojo.microsim --data $DH --arena halion gate
```

Every command runs at below-normal priority with at most `--threads` (4) math threads. `train` writes
`runs/<lam>-<seed>/` (`pid`, `log.jsonl`, `ckpt.pt`, `policy.npz`, `summary.json`), resumes from its checkpoint,
and stops cleanly at the next iteration when `<data>/STOP` or the run's own `STOP` file appears.

**GPU.** `train` runs on the CPU unless given `--device cuda`; it never picks the GPU on its own. The GPU is used
only on the owner's explicit go: his go for this trainer is recorded in the PM log on 2026-12-12 ("go ahead and use
the GPU for the RL training", a 2 GB cap, beside the live Ollama model). With `--device cuda` install the CUDA wheel
instead (`--index-url https://download.pytorch.org/whl/cu126`) and keep `--vram-gb 2`: it caps Torch's caching
allocator (`set_per_process_memory_fraction`), and the CUDA context (about 0.3-0.5 GB) comes on top of it. The run
logs its VRAM peak in `summary.json`. Never touch Ollama to make room.

## Development

The package is standard library only (the optional micro-sim aside, see
above) and targets Python 3.12, which current PyTorch wheels support and
which is already installed here for the voice service; its environment is
kept apart from the mind's and the voice service's.

```bash
uv venv --python 3.12 dojo/.venv
uv pip install --python dojo/.venv/Scripts/python.exe -e "dojo[test]"
cd dojo && .venv/Scripts/python -m pytest -q
```

The pure C++ library builds without AzerothCore (Visual Studio 2022 or GCC);
the transport needs Boost's headers:

```bash
cmake -S modules/mod-dojo/tests -B build-dojo-tests -DDOJO_BOOST_INCLUDE_DIR=F:/azerothcore/boost_1_92_0
cmake --build build-dojo-tests --config RelWithDebInfo --parallel 4
build-dojo-tests/RelWithDebInfo/dojo_tests.exe
```

CI builds the same tests with GCC and `-DDOJO_WARNINGS_AS_ERRORS=ON`
(`-Wall -Wextra -Werror`; `/W4 /WX` with MSVC).

The tests run without AzerothCore, MySQL, Torch or a running server.
`test_module.py` checks the module's source tree statically: names, defaults,
the runtime's includes and the shared `json.hpp`. The preflight tests build a
synthetic install in a temporary directory and are
skipped when `pwsh` or `git` is missing; one of them runs the preflight with
only logging shims on `PATH` and listeners on every database and game port,
and another checks that nothing outside the data root changes. They link
directories with junctions on Windows and symlinks elsewhere, so CI (Linux)
covers the symlink paths only. After changing a golden case, run
`python modules/mod-dojo/tests/fixtures/make_dojo_protocol.py`; a test
fails when the committed fixture differs from its generator.
