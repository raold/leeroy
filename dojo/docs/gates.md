# The dungeon gates

How a dungeon's sets are run and judged, who may judge them, and one full run. Each dungeon's own judge, observer and stimuli have a file of their own beside this one.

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
  (`map_dbc` and `instance_template` 725). The first rows of 12-31 lacked three object displays: that of Corborus's
  door (`gameobjectdisplayinfo_dbc` 10265) stands for those. Blackrock Caverns', the Throne's and the Temple of the Jade
  Serpent's tables ask for one new row each in the same way (76189, 83561 and 107223).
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

### A run whose party regrouped

The PM's rule of 2026-12-24, in all five judges (`gates.after_regroups`). With dungeon-clear 0048 a party gives
up raising its dead beside a boss and starts again at the entrance; its record holds when, and at which boss
(`regroups`, from schema 15 on). From that second on nothing helps a bar: a kill is none of the needed ones and
carries no median, and the clear is no clear, here and for the three full runs that the shorter release rule asks
for (`cleared()`; PM, 2027-01-01). A line that breaks a bar still fails it. So the bars are read twice, as if no run
had regrouped and without what came after a regroup, and the worse verdict stands, so no fail becomes `no data`;
what was left out is printed beside every bar that it changes. A kill left out was seen, so its lines aren't lost. A
kill that the record doesn't time is late once the run regrouped. A record leaves its run unread if it is of schema
15 and lacks the field, if it lacks it and its schema is no number, or if it names a regroup at a creature that is
no boss of the dungeon or more than 60 s after the run's end. Those 60 s (`CLOCKS_APART_S`; PM, 2027-01-01) are there
because the run's length is the PC's clock and every time in the record adds up the world's ticks: two of 171 kept
records have an event 3 and 5 s after their own end. Whether a kill is late doesn't hang on it, for kills and regroups
lie on the same clock. One of an older schema could not regroup. A run that did is never left out as one
that ended before the first boss, for a party regroups only at a boss. And a regroup at a boss says that the run
got to him: without a line of his pull, the run is unread in his bars and in those of the bosses before him that
it didn't kill (`gates.unsaid`). Blackrock's C1 reads a run with five kills after a regroup as it reads a clear
over the time limit: its breaches count, it isn't one of the nine.

**Numbers of the whole run** (PM, 2027-01-01; `gates.before_regroup`). Many bars read a number that the observer
writes once, at the run's end, and nobody can tell what of it came after the regroup. For these:
1. A number that can only grow (a count, a sum, a longest time) broke nothing before the regroup if it broke nothing
   in the whole run. So the run breaks the bar by its whole number or not at all, and it never helps: it is none of
   the good ones and shows nothing.
2. Any other number (a share, an average, a median within the run, a minimum, "at least so much of the time") can
   hide a bad first part behind a good second one. It leaves the run unread.
3. In "at least N of ten" the run is one of the ten and not a good one. In a bar over every run it is left out like a
   lost run, and the bar needs as many others as it does beside a lost run, never fewer: nine of set A's ten.
4. If the boss whose death ends the count was killed before the regroup, the run counts as usual, but only with a
   readable time for both.
5. A run whose regroups are missing or can't be read is unread in all of these bars.
6. The report names the run, with the time of the regroup, at each bar that left it out ("not read here, the party
   regrouped: A3 at 1000 s").

| Bars over numbers of the whole run | Ends with the death of | Kind |
|---|---|---|
| Blackrock C3 | Obsidius | one reading, at his first engage |
| Blackrock C4, C5 | Corla; Corla and Karsh | grows |
| Throne C1, C3 | nobody, the run's end | grows |
| Throne C2, C5 | Ul'thok; Ghur'sha | grows |
| Throne G7, the longest Enslave | Ghur'sha | grows up to 20 s; over that see below |
| Jade Serpent C1 | Mari; Mari and the Lorewalker; the Sha | grows, or one reading |
| Jade Serpent C2, C6, C8 | Liu; Mari; the Sha | grows |
| Jade Serpent C5, a pull stuck in the bubble | Mari | grows |
| Stonecore C1, C2 | Corborus; Slabhide | grows, or one reading |
| Stonecore C4 | nobody, the run's end | grows; the median is one over the runs |
| Vortex Pinnacle C1, C2, C10, and C7 at the run's end | nobody, the run's end | grows; C7's is one reading, at the end |
| Vortex Pinnacle C3 | Altairus | grows |

**One regrouped run can leave the Throne's G7, and so its whole set, without a verdict** (PM, 2027-01-01: rather that
than a hidden Enslave that lasted too long). It takes three things at once: the party regrouped, Ghur'sha wasn't dead
before it, and the run's longest Enslave lasted over 20,000 ms, within what its update interval allows. That interval
is the longest one's alone, so a shorter Enslave with a smaller interval could have been over its own limit before the
regroup, and nobody would see it. At 20,000 ms or less none can.

Every other bar reads kills, pulls or single lines, each with its own place in the run. That a counter counts at all
(gate rule H) may be shown by any run of the build, one that regrouped too: that says something of the observer and
nothing of the party.

### One full run

`realm --layout <layout> full-run --dungeon <key> --seed <n>` plays one run of a dungeon of `realm sets`, from its
entrance to its end, and writes down what happened (PM, 2026-12-31). It is for a person to read and no gate: the report
says so on its first line, and no set and no gate of a set takes its folder, `<data>/runs/<stamp>-<key>-full-<id>`, for
a run of its own. Only the release check may count it, and only for the Temple of the Jade Serpent, the Stonecore and
the Throne of the Tides: as one of the three clears of the owner's shorter rule (2027-01-01), if every boss died,
dungeon-clear itself calls the run a success and its party didn't regroup. The report's headline says so when a run with
every boss dead does not count: its party regrouped, or nobody can tell whether it did. **Never delete or rename that
folder:** the release check takes its time as the border between two runs' worlds.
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
