# From the native module to the worker

How a learner sees and moves two bots: the native module in the worldserver, the control it takes of a bot, what an
actor may know, what an episode is, and the protocol between the world and the program that decides. Two synthetic mages
in an arena are its only scenario so far, and no learned policy drives a bot.

| Command | What it does |
|---|---|
| `realm --layout <layout> control-acceptance --scenario <json>` | checks [control and execution](#external-control-and-execution) |
| `realm --layout <layout> reset-acceptance --scenario <json> [--resets N]` | checks [the resets](#episodes-and-their-reset), 100 by default |
| `realm --layout <layout> g1 --scenario <json> [--quick]` | plays [the diagnostic episodes](#diagnostic-episodes-and-g1) and writes the G1 report |
| `replay <episode dir>` | [replays a recording](#diagnostic-episodes-and-g1) without a game client |
| `protocol-smoke --fake` | [the whole protocol](#fake-worker-recorder-and-smoke) against a worker without a world |
| `verify-episode <dir>` | checks a recording's chunks, hashes and footer |

Each starts with `python -m leeroy_dojo`. **How to read a result:** an exit code of 0 is a pass; the run's folder under
`<data root>/runs/` has the evidence. An aborted or incomplete episode is excluded, never a lost game.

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

The runtime (`src/Runtime`) reads them once at start and logs one line: `off` (`Dojo.Enable = 0`), `refused` (on, but a
disabled build, a missing marker or instance, or scenario keys that are not an absolute path and a 64-digit lower-case
hash; logged as an error) or `armed` (a training build with its training configuration). Off and refused start nothing
and control no bot. Armed loads [the pinned scenario](../README.md#scenarios-and-fixtures); once it is ready [the
endpoint](#the-endpoint) opens, and the fixture actors move only through it and the console's `dojo` commands. A config
reload is reported and never applied. `src/Lib` stays pure and is compiled into the core as well as into the standalone
tests. The disabled variant compiles no fixture, arena, command or tick code at all.

The build has two variants, chosen by the CMake option `AC_ENABLE_DOJO`
(default `OFF`). Off is the disabled variant every core containing mod-dojo
gets: it refuses `Dojo.Enable = 1`. `ON` is the training variant, which
`mod-dojo.cmake` configures only when the core's other modules are absent or
disabled (playerbots and dojo). The switch reaches the runtime sources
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

## External control and execution

### The playerbots hook

The dojo's own change to mod-playerbots is an external-controller interface in `PlayerbotAI`
(`src/Bot/PlayerbotAI.{h,cpp}`), shipped as a reviewed patch series in
[`patches/dojo/mod-playerbots/`](../../patches/dojo/mod-playerbots) (never `patches/mod-playerbots/`, which
`scripts/ac-snapshot.sh` owns). The same series also carries upstream's integration-test harness (0002 and 0003, see
[the integration tests](integration-tests.md)). The interface is inert until a caller acquires a bot:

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
one. The beam plan is Stay while a bot holds a post or walks to one, so its leaving is heard as a change too.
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

Masks are a pure function of what the actor knows (`ActorKnowledge`, taken from its delayed observation; see below) and
mask only what cannot succeed; the noop never is. A wait (cooldown, global cooldown, a cast in progress) masks only when
it outlasts the knowledge's age (the 100 ms perceptual delay), the command delay and the core's spell queue window
together; mana only when one regeneration tick could not cover the cost; range only beyond a 3-yard slack. Facing with
`keep`, roots, stuns and immunity are left to execution, and so is line of sight as a rule; but an enemy out of the
actor's sight is not visible to it (see the observation below), so once that has been perceived its enemy-targeted
actions are masked as `no visible enemy`, and a forced one is still the core's to refuse. Turning away while casting a
front-facing spell is the one combination masked in every state. The knowledge read calls only getters, and the cost and
range lookups pass no spell, so `ApplySpellMod` registers and drops no charge; `dojo control maskcheck` fingerprints
both actors (selection, auras with stacks and charges, cooldowns, global cooldowns, the current spell, the spell queue,
position, splines) before and after any number of queries. Both languages run the shared cases in
`modules/mod-dojo/tests/fixtures/action_cases.json`.

`DojoActionQueue` holds one pending command per actor: it becomes due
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
--scenario <json>` runs the acceptance of control and execution and writes its evidence to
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

Each world tick, after the maps have updated, the runtime (`src/Runtime/DojoObservation.*`) reads both actors'
authoritative state with getters only and gives each actor a percept: itself, the enemy only while it is visible (in the
map, detectable and in line of sight from eye height), and the cast starts, casts and interruptions its own session was
told of whose caster it could see. The enemy's cooldowns, global cooldown, spell queue and pending command never enter a
percept; neither does where it is while out of sight. A percept matures 100 ms after it was taken (the perceptual
delay), and only matured percepts update the actor's memory (the enemy last seen, its kit uses seen, recent events) and
make its observation and mask knowledge at a decision, so any change reaches an actor no sooner than 100 ms later and a
hidden one not at all. The delay is checked from timestamps, not by waiting, so it holds unchanged on simulation time.
The authoritative state is kept as separate debug records and printed on separate console lines; it is never part of an
observation.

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
--scenario <json> [--resets N]` runs the acceptance of the resets and writes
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
back to stock playerbots for the rest of it. The dojo still decides its
outcome, and both actors are owned again when it ends.

## The endpoint

Once the scenario is ready, the worker opens [the protocol](#protocol) on
`127.0.0.1` with an ephemeral port (`src/Runtime/DojoEndpoint.*`) and writes
a process receipt next to the worldserver's `PidFile`
(`<runtime>/run/dojo-endpoint.json`: pid, host, port, scenario and its
hash). One controller at a time; the transport's io thread only frames and
decodes lines, and everything else runs on the world thread, once per tick,
after the episode's own update.

This is a realtime diagnostic controller, not a pauseable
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

`leeroy_dojo.policies` holds the controlled baselines, each a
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
[--quick]` runs the diagnostic episodes on the training realm and writes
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
