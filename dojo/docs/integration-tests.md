# The playerbots integration tests

Do the bots still spawn, gear up, group and fight as playerbots expects? Upstream's own test harness says so, in a world
of the dojo's.

| `realm --layout <layout> ...` | What it does |
|---|---|
| `pb-acceptance` | `self_test`, `bot_smoke` and `ready_check` |
| `pb-acceptance --scenario <name>` | the scenarios named, see [the patches](#the-patches) |
| `pb-acceptance --prepare-only [--fresh-db]` | prepares the schemas and stops |

It needs [a build with the harness](#build-with-the-harness).

**How to read a result.** Passed means that the worldserver exited 0, `test_results.json` exists and parses, every
result in it passed and every requested name, prefix or bench has a result. Anything else fails, a timeout included. The
receipt is in `<data>/runs/<stamp>-pb-acceptance-<id>/`.

## What it is

Upstream's playerbots integration-test harness (mod-playerbots PRs #2595 and #2596, by Yuof, GPL-2.0-or-later, both
still open upstream) is the dojo's bot-side acceptance suite. Inside a stock worldserver it spawns real add-class bots,
levels, gears and groups them, teleports them into their own instance per scenario, runs the scenarios in parallel and
writes `test_results.json`; when every scenario has finished it stops the world itself, with exit code 0 only if all
passed. It complements [the raid checks](raids.md): it measures generic bot behaviour and, with #2596, boss kills within
a time limit and per-spec dps, not the mechanics those gates isolate.

## The patches

| Patch | Upstream | Scenarios |
|---|---|---|
| `patches/dojo/mod-playerbots/0002-*` | #2595, the framework | `self_test` (the harness alone, no bots), `bot_smoke` (one bot spawned, geared, teleported, torn down), `ready_check` (an all-specs level-60 raid's ready check: blessings, mana potions, weapon imbues, soulstones) |
| `patches/dojo/mod-playerbots/0003-*` | #2596, stacked on it | `mc_<boss>` for the ten Molten Core bosses, each also `_bis66` and `_bis76`; `raid_boss` (a quick level-80 Lucifron); `patchwerk` (10-player) and `patchwerk_bis200`, `patchwerk_bis290` (25-player); `dps_dummy*` benches |
| `patches/dojo/mod-playerbots/0004-*` | ours, a fix on 0002 | none of its own: `HarvestBenchStats` records a zero dps sample for every non-healer bot of an engaged `name*N` bench run that dealt no damage (upstream skipped it, which raised the per-spec average); healers are told by requested spec (`holy`, `resto`, `disc`), not by damage |
| `patches/dojo/mod-playerbots/0008-*` | ours, a fix on 0003 | none of its own: `RaidBossScenario.h` compiles with clang too (a default argument used an initializer of the class it stands in, which only MSVC takes) |

0002 and 0003 follow 0001 in the dojo series and never enter `patches/mod-playerbots`. They keep upstream's author, and
stay byte-identical to the PR heads so drift can be tracked (our own fixes go in 0004 and later); 0002's one conflict
with our series is the registration in `src/Script/Playerbots.cpp`, which now follows our
`AddSC_RaidVehicleTraceScripts()` (production patch 0020). All harness code is in `src/Test` behind
`PLAYERBOTS_INTEGRATION_TESTS`, so a dojo build without the switch below compiles none of it; but every dojo checkout
must now carry 0002 to 0004 and 0008 too (`configure.ps1 -ApplyPatches` adds them), as `patches.ps1` requires the whole
series.

0002 and 0003 track PRs that are still open upstream. When upstream merges or reworks #2595 or #2596, or touches the
registration block in `Playerbots.cpp`, drop 0002/0003 and re-check 0004 and 0008 (merged: the harness arrives with the
next upstream move) or refresh them from the new PR heads. The nightly `patches` workflow then fails at its "Apply the
dojo's patch series" step, and the `patch-drift` issue it opens (whose text names `patches/mod-playerbots`) comes from
the dojo series, not from the production one: check which step failed before rebasing anything.

## Build with the harness

```powershell
pwsh -NoProfile -File scripts/dojo/configure.ps1 -Layout <layout.json> -Variant training -ApplyPatches -IntegrationTests
pwsh -NoProfile -File scripts/dojo/build.ps1 -Layout <layout.json> -Jobs 4
```

`-IntegrationTests` passes `-DPLAYERBOTS_INTEGRATION_TESTS=ON` (mod-playerbots.cmake's own option; without the switch
configure passes `OFF`, so a reconfigured tree never keeps an old `ON`). Configure checks that the value reached the
cache and the modules project and that the harness helpers were copied to `bin/RelWithDebInfo/integration-tests/`, and
records `integration_tests` in `dojo-configure.json`. Build refuses a cache that disagrees with that receipt and checks
the link both ways: with the switch, `modules.lib` and `worldserver.pdb` name `AddPlayerbotsIntegrationTestScripts` and
the helpers are present; without it, `modules.lib` does not define it. Any variant and acceptance switch may be combined
with it (a raid or offline acceptance build also carries mod-leeroy, which a harness run keeps off; see below). Flipping
it recompiles the modules target (its definition is on every module source); build only while the owner is offline. The
live build (`scripts/ac-build.sh`) never sets it, and CI's `build` workflow only for its compile check of the training
variant (`scripts/ci/dojo_syntax.py`), not for what it builds.

## Run it

Run it only while the owner is offline, like every dojo build and run: a run can hold up to ten concurrent bench raids
plus the first boot's pool build on the machine that serves the live realm (the
live world tick went from 100 to 700 ms under dojo load). No dojo job enforces this; it is the operator's rule.

On a realm already set up (`db-init`, `db-start`, `schema-build`; see [the training
realm](../README.md#training-realm)), with the dojo world stopped and the new build staged:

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
dojo instance's port or not the matching harness schema, a live schema, endpoint or user, a missing database or updates
key, an updates mask with the world bit, and any other key (ports and paths stay in the training configs); a malformed
line is refused without being echoed. For every job it also refuses a training `mod_leeroy.conf` that leaves the guild
bridge on anywhere but `127.0.0.1` and the layout's own `ports.leeroy` (so a layout without one cannot leave it on), and
on a live port (mod-leeroy's default 7878 and the live install's own `Leeroy.Bridge.Port` included). The guild's other
loopback services, 7879 and 7880 (the voice service) and 7881 (the console), are live ports to the preflight and to the
Python layout alike, whether or not the layout's production ports list them. It cannot judge a missing
`mod_leeroy.conf`, because whether the staged worldserver carries mod-leeroy is in the build receipts; the jobs that
start that world check those. `realm db-check` counts the three harness schemas and the user's grants on them once they
exist, and ignores harness names a layout cannot have (a 42-48 character schema leaves no room for `_pbtest`).
`test_env` holds the dojo password: it stays in the owner-only `secrets` folder and is never committed.
