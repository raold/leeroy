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

## Where the rest is

| File | What is in it |
|---|---|
| [`docs/gates.md`](docs/gates.md) | The dungeon gates. How a dungeon's sets are run and judged, who may judge them, and one full run. Each dungeon's own judge, observer and stimuli have a file of their own beside this one. |
| [`docs/gate-blackrock-caverns.md`](docs/gate-blackrock-caverns.md) | The gate of Blackrock Caverns. Its judge, its observer, its stimuli, and the diagnosis, the rounds and the control runs that led to it. |
| [`docs/gate-throne-of-the-tides.md`](docs/gate-throne-of-the-tides.md) | The gate of the Throne of the Tides. Its judge, its observer, its stimuli and the R8 capture, which is a diagnosis and no gate. |
| [`docs/gate-jade-serpent.md`](docs/gate-jade-serpent.md) | The gate of the Temple of the Jade Serpent. Its judge, its observer and its stimuli. |
| [`docs/gate-stonecore.md`](docs/gate-stonecore.md) | The gate of the Stonecore. Its stimuli. |
| [`docs/scenarios.md`](docs/scenarios.md) | Single checks in a running world. Open-world leading, a dead bot raised beside its owner, a fall through the floor, and a death beside a patrolling boss. |
| [`docs/raids.md`](docs/raids.md) | Raids and battlegrounds in a running world. The offline jobs with dungeon-clear, vehicles, Strand of the Ancients, Yogg-Saron, the Living Poison hall and Valithria. |
| [`docs/ab-runs.md`](docs/ab-runs.md) | A/B runs. The humanizer, the skill profiles, and the readout of every spell hit with the Deathwhisper A/B. |
| [`docs/level-90.md`](docs/level-90.md) | The level 90 foundation. Its checks in a running world. |
| [`docs/integration-tests.md`](docs/integration-tests.md) | The playerbots integration tests. What they are, the build with the harness, and how to run them. |
| [`docs/protocol.md`](docs/protocol.md) | From the native module to the worker. The native module, control and execution, observations and episodes, the endpoint, the protocol, the transport, and the fake worker. |
| [`docs/micro-sim.md`](docs/micro-sim.md) | The micro-sim. Death and Decay without a world: the simulation, its training and its checks. |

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
`dungeon-gate-karsh-off` is `dungeon-gate` with `Playerbots.BrcKarshFirst = 0`, for
the first six of the twelve tries at Karsh Steelbender (PM, 2027-01-01); the second
six run under `dungeon-gate`. `realm sets` refuses it as well. Between the two, name
the other overlay in the layout and run `provision --configs-only`.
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
