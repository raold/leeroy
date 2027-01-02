# The stimuli

A stimulus makes one thing happen on purpose in a dungeon, such as a wipe or a quick kill, so that a bar over it has
something to read. This page is what holds for every dungeon: how a run of them goes, and when it counts. What each
stimulus does stands in its dungeon's own file beside this one.

| `realm --layout <layout> ...` | Dungeon |
|---|---|
| `brc-stim` | [Blackrock Caverns](gate-blackrock-caverns.md#the-stimuli) |
| `tott-stim` | [Throne of the Tides](gate-throne-of-the-tides.md) |
| `tjs-stim` | [Temple of the Jade Serpent](gate-jade-serpent.md) |
| `sc-stim` | [the Stonecore](gate-stonecore.md) |

The stimuli run on a build before its sets. **A failing line counts for good:** only a build of new commits clears it.
So mend what is wrong before you start them, not after.

## How a run goes

A run refuses a foundation overlay (such as `brc-foundation-stim`), a rendered `mod_leeroy.conf` that leaves mod-leeroy
on, and a running world. Before the fixture or a boot it refuses a dojo world without the dungeon's content: each
`--sql-out` file of the table's slugs (`blackrock-caverns`, `blackrock-caverns-creatures`) under `<data>/sql/`,
readable, with every row it names in the dojo world (`sql-load` them first); Throne of the Tides and the Temple of the
Jade Serpent refuse the same with theirs.

The Temple also refuses without its spell layer (`jade-serpent-spells.sql`, every `spell_dbc` row of it in the dojo
world; its other DBC tables' positional rows are passed over) and when its creatures file holds other than the 10 Bottom
volley triggers (npc 56542 on map 960) that Mari's stand counts on. Each dungeon's table also names the spells its judge
or observer counts as hits (`Dungeon.hits`): one that does no damage of its own in the dojo world refuses the run, since
a bar that counts it would read no hits and pass, and so does a table that names none (`()` says that nothing is
counted). The sets refuse the same before their first boot (`Sets.hits`), and so do the readings of `brc-live`. A spell
is read from those files, their `UPDATE`s applied, laid over the world's own `Spell.dbc` (`<assets>/dbc/`) as the core
lays them: a column a row leaves out keeps the original's value. A `Spell.dbc` that is missing or not a whole 3.3.5a one
refuses the run too, and so does a spell read from it that has a row of the core's own in the world's `spell_dbc`. The
report's `hits` names the file each spell was read from.

It restores or prepares the synthetic checkpoint (the whole characters schema, so a run that died between restart-prep
and restart leaves nothing behind), boots the world and runs each stimulus through the native `dojo <key> start
<stimulus> <token> [boss | instance]`, polling `dojo <key> status` (one `dojo-<key> {json}` line: `stimulus`, `token`,
`state`, `failure`, `notes`, `lines`, `facts`, `elapsed_ms`, `cleanup`) to `done`. It stops and boots the world again
and runs `restart <instance>`, the instance restart-prep reported in `facts.instance` (a restart-prep that failed is
never restarted into: its cleanup unbound the fixture). Before each boot the live realm must read 0 players
(`presence.owner_offline`, as the A/B wrappers ask); a player there refuses the run before any change, or stops it
before the second boot. Each stimulus enters a fresh normal instance through the map's entrance area trigger (any old
bind on the map is dropped first, noted `unbound_old_instance`) and ends with the fixture home on map 0 and unbound,
except restart-prep, which logs him out where he stands; a fixture not home in 30 s is the stimulus's failure
`home_unfinished`. A failure inside a stimulus is kept and the next one runs; a refused start, a lost token, a stimulus
past its limit (`dojo <key> abort`, then up to 60 s for its cleanup) or an unproved cleanup stops the run. The limit is
300 s in Blackrock Caverns and 480 s in the Throne, the Temple and the Stonecore. Three long ones of the last two have
600 or 720 s, and the dungeon's file names them.

Each stimulus's status trace and `report.json` are saved under `<data>/runs/*-<key>-stim-*/`, and the native logs of
each boot in a folder of its own there, kept before the next boot rewrites `Server.log`. Blackrock Caverns has
`before-restart/` and `after-restart/`; the others' files name theirs. The Throne and the Stonecore boot three times.

## What the runner reads of a stimulus

The runner also reads each stimulus's own instance from that log, by the instance that the native reported in `facts`
(`gates.Instance`, `stim.read_instances`; the Throne's, the Jade Serpent's and the Stonecore's stimuli do the same), and
keeps it in the report's `instances` by the stimulus's token:

- **`pulls`**: the instance's first line and the `dojo_<key>_end` line of each boss pull. Each table names the bosses
  that a stimulus pulls, those killed on the way too, and a boss twice where it pulls him twice. A gate judged from a
  stimulus passes only with an end line for each of them, whatever its `result`: a pull of under a second may end as
  `lost`. Without one the observer missed a pull, and that gate has no data; before the build's sets have begun, none of
  them starts ([below](#when-a-stimulus-run-counts); PM, 2026-12-31). So has the gate of a stimulus whose log can't be
  read (`unread` says why: no `Server.log`, no instance in the facts, one that two stimuli of a boot name, or lines that
  are no whole span), one that pulls no boss included. It is never a fail or an error of the run, it hides no fail, and
  it takes no other gate's reading away. A report from before this reading has no data here. The Stonecore's observer
  writes no such line, and its gates ask for none. Blackrock's wipe is asked for only one end of its two. Its first pull
  can't be seen for sure: the fixture dies as soon as Obsidius has engaged, 11 to 39 ms in the recorded runs, and the
  observer reads once a second. The end that has to be there is that of the second pull, which is played out: Obsidius's
  last one there, with `result=lost`, which only the pull that the party leaves in gets. The first pull's may be
  missing, unless the numbers of the pulls say that it was seen, and every end line there has to be whole.
- **`shows`**: the whole lines that show a count above 0 (rule H): the mech line that closes the instance, Blackrock's
  Rom'ogg lines and the Jade Serpent's and the Stonecore's hit lines. When the sets are judged, they show that a counter
  counts, as a line of the sets would, but only from the stimulus run that the sets are judged with, on the very same
  `source`, and never from a void stimulus. They are never read as a run, a kill or a clear. A line of the stimulus's
  own or of its `pulls` shows one too, but only as a whole line: one glued to the line before it shows nothing. The
  report's `shown_by` names the stimulus and the line. This is the one place where "never above 0 in this build" turns
  into a pass without another run; a count that is 0 there too stays `no data`.

A setup that could not measure its bar ends in a failure and no line: no data, never a fail or a pass. When the thing
under test goes wrong, its failing line is written beside the failure, so the gate fails.

## The same fault twice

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

## Two options of a dungeon's table

A dungeon's table (`stim.Dungeon`) can switch on two options:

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
  Until the PM has cleared the run in writing, no set starts ([below](#when-a-stimulus-run-counts)).
- **`carry`**, one word of numbers between commas (at most 500 characters) that the prep reports in `facts.carry`. It
  follows the instance in the restart's command. A prep without a sound one is never restarted into.

## When a stimulus run counts

The stimuli (PM, 2026-12-24) have to be repeatable without repeating them until they pass. A build without any stimulus
run isn't held: its sets start, and their gates over the stimuli have no data. With one, these rules hold:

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
  own judge:`), so a later commit's Python that reads the lines more kindly clears nothing. Only a run that the
  machine's guard held doesn't count here, nor one whose `guard-void.json` can't be read.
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
