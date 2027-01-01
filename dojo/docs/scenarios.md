# Single checks in a running world

Each of these sets up one situation in the dojo's own world and says whether the bots answer it as they should.

| `realm --layout <layout> ...` | What it checks |
|---|---|
| `lead-acceptance` | [a bot leads the way in the open world](#open-world-leading) and waits for its player |
| `beside [--case N]` | [a dead bot is raised beside its owner](#a-dead-bot-raised-beside-its-owner) |
| `patrolrez [--only CASE]` | [a death beside a patrolling boss](#a-death-beside-a-patrolling-boss-dojo-patrolrez), after the fall watch's control |
| `patrolrez --only control` | that [the fall watch](#a-fall-through-the-floor-and-a-death-at-a-chosen-spot) sees a fall, once per build |

**How to read a result.** Each run's `report.json` under `<data>/runs/` has the verdict. "No data" is no pass: it says
that the run couldn't answer, and the report names why.

## Open-world leading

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

## A dead bot raised beside its owner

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

## A fall through the floor, and a death at a chosen spot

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
- **`dojo_lower`:** alive on a floor more than 3 yd below the party's leader, who stands on a floor within 40 yd
  sideways, in two readings in a row, and the navmesh knows no whole way up. `from_*` is where it stood before it came
  down, `move` its last action there and `move_off` the first one after it. A `from_z` no higher than `z` means that the
  leader went up. `path` is the core's path type: 4 ends short of the leader. The path is asked for once per stay below
  the leader. A stay ends when the member is level with the leader again, and one that steps more than 3 yd down from
  the highest place of its stay starts a new one. The falls bar doesn't read this line.
- **`dojo_fell_watch`:** one per member and stay, at the reading after it left the instance: from when to when (unix ms)
  it was read, how often, the longest time between two readings, and the longest time without one that could tell (no
  floor known yet, or carried). Without this line nobody watched, and no `dojo_fell` line means nothing.

The lines only report. No dungeon's judge reads them, and they change nothing in a run. `realm/falls.py` holds the falls
bar and its limits for the gate that asks for zero falls. It takes the number of runs the gate should have, and fewer
are no data. A ledge is judged from one moment, so a person reads every ledge the bar names.

**What stays unseen.** Members sink at walking speed, about 7 yd/s (calculated over every phase of the one-second
clock):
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

`dojo killat start <instance> <name> <x> <y> <z>` puts one bot down at a spot and, once it stands there, kills it
without an attacker and without wear on its gear. It takes only a playerbot nobody plays, alive, of the party in the
five-man instance the command names, and leaves the self-res it has. Each step is written before it happens:

```text
dojo_killat instance= map= player= state=placing|strike|struck|failed x= y= z= [dead= spirit= self_res=<spell>] [why=]
```

`struck` says what came of it; `spirit=1` is a priest in Spirit of Redemption, who isn't dead yet. A run with any of
these lines is the harness's doing: the shared reader gives it no data unless its caller expects them (`runs.pair`).
`dojo killat status` says `state=idle|placing|done|failed` and why it failed.

**The watch's control, once per build** (`falls.control`; `realm patrolrez --only control` runs it): two bots killed
under Rom'ogg's room, neither of them a holy priest. In Spirit of Redemption one isn't dead yet, and the control says
no.
- One at 150.4 933.7 -489.1, where a wrong order once led. It must get a `dojo_fell` line with `dead=1`, and a
  `dojo_under` line whose `ground_z` is that ground.
- One at 150.4 933.7 176, 15 yd under the room with nothing below. Its `dojo_under` line must count, so its `ground_z`
  must not lie under its feet.

## A death beside a patrolling boss (`dojo patrolrez`)

Dungeon-clear holds a self-res beside an idle boss, raises from outside his way, and brings the party back to the
entrance when nobody can. `dojo patrolrez start <instance> <case>` sets that up in Blackrock Caverns, where Rom'ogg
walks a closed round of 87 s (`src/Lib/DojoPatrol.h` holds the cases and the order of the steps,
`src/Runtime/DojoPatrolRez.cpp` the world side). It takes a party of five bots in an ordinary `brc` run, one case per
run:

| Case | Who dies, and where | Rom'ogg at the blow |
|---|---|---|
| `H` | the shaman, on a node of his round | 2 to 5 s from having the spot within 23 yd |
| `R1`, `R2`, `R3` | the tank, where members died in three earlier runs | 20 s or more from it |
| `R4` | the tank, where no raise from outside his disc reaches | 20 s or more from it |

The steps are `waiting` (the run on, all five there, alive and out of a fight), `gathering` (the run paused, the packs
on the entrance's side of his room taken away, the five set down outside his disc), `ready`, `striking` (the run goes on
and `dojo killat` kills the member) and `watching`, 240 s, or until the next pull in `R4`, 610 s at most. A step that
can't be done ends as `failed` with its reason, and the run goes on; so does one in which anybody fights before the
blow. The lines:

```text
dojo_patrolrez_step instance= case= ms= unix_ms= state= why=
dojo_patrolrez      instance= case= ms= player= alive= spirit= hp= mana= x= y= z= path_yd= fighting=
dojo_patrolrez_boss instance= case= ms= alive= x= y= z= node= victim= victim_player=
```

The last two come once a second while it is watched; `path_yd` is the member's distance from his round, and
`victim_player=0` marks a pet's number, which can be a member's too. `stop` ends a case at any point, `status` says its
step.

- `realm patrolrez [--only CASE]` runs the fall watch's control, then the cases, on a stopped realm, seed 1, one run
  each, in a folder of its own. The control fails only when the watch had a poll's time after both kills and still
  missed one. A failed case never runs again on the same commits, whatever else changed since. A pass counts only where
  nothing else did: after a new provision, a build of the same commits or with another judge the case runs again, and
  the report says what differs. A case without data runs again; twice in a row stops the session, over every session of
  the build since the last `--go-on`. A run in the wrong gear, at other settings or with another run's record is no data
  that a person looks at first. The report says "passed" only once the control and all five cases have passed on the
  build, and names those that have not run. At least one of `R1` to `R3` must have passed by a raise from outside: three
  regroups show nothing of the raise from outside (dungeon-clear 0047), and the report says so.
- An attempt that ended before the command had judged it (Ctrl+C, an RA error, no END line, a killed runner) is read
  from its session's logs: a contact they show broken is a fail for good, and nothing in them is a pass. Where one of
  the two logs is missing, or a line that matters was cut short, a person looks at it first, and the refusal names it.
- A world that ended by itself or hung stops everything, by the sets' own rule and code: the end is kept in `state.json`
  before the guard's file is read, and only a hold of an attempt that had no record yet excuses it. After that, on any
  build, and after a run's end nobody knows, the next start needs `--go-on "<reason>"`. The report names each end with
  its place and time. A reason given on one build doesn't clear what another build stopped for. A folder without a
  `state.json` is named with what it holds and needs a reason once; one whose `state.json` is torn, or has a field that
  is null or unknown, stops every start, and so does one under another name: its `state.json` says what it is.
- A dungeon-clear test run gives up after 60 s of pause, and waiting for his place can take longer. So these worlds get
  `DungeonClear.TestRun.PauseGraceS = 300` through their environment (`AC_DUNGEON_CLEAR_TEST_RUN_PAUSE_GRACE_S`), which
  the core asks before its files. The realm's file says 60 at every moment: the preflight and `realm sets`, `realm diag`
  and this command refuse any other value and a file that names the key twice. It is one of the settings that
  `world.start` takes for one world alone (`FROM_ENV`, with 300 as its only value; see [the control
  runs](gate-blackrock-caverns.md#the-control-runs)): they are written down beside the PID record, `realm world-status`
  prints them, and no command joins such a world, or one of which nobody knows what it was started with.
- Nothing but a run's record says which limit a world works with. So each new world plays one short run first (the
  read-back), and no case begins in it before that record says 300; each case's own record must say it too. The shared
  reader gives a run whose record names another limit than 60 no data (`runs.pair`), and in `realm diag` a try whose
  record doesn't say 60 is a harness fault.
- `realm/patrolrez.py` judges one case from these lines, dungeon-clear's log and the run's record. The first contact
  with Rom'ogg after the blow must come after all five stood alive outside his disc. For 30 s after that it must be the
  tank's own pull and no pet's, with all five alive: whoever else he meets then is still on a walk that the raise left
  behind. Later anybody may begin it, a pet too, if all five are alive and nobody is more than 36 yd from the tank, in
  three dimensions. He walks his round and goes for whoever is next: in 21 tries of 2026-12-31 the tank made the first
  contact 6 times, and nobody on the floor stood more than 29.1 yd from the tank. Such a contact goes to a person if the
  party was resting or looting (`round-join from=rest`, `from=loot`) or no line says what it did. `R4`'s pull after the
  wait goes by the same rule. The verdict lists every contact: which member, when, how far from the tank, and whether it
  was the raised one or the raiser.
- Whatever an intact line after the blow shows broken is a fail, and no gap, later failure or stop of
  ours undoes it; of an attempt the machine's guard held, only what broke before the hold began counts. A run that ended
  before the answer goes by who ended it: dungeon-clear giving up is a fail, our own stop is no data, and an end the
  list doesn't know is no data that a person looks at first (`ask`). A world that is gone without the runner's or the
  guard's own record of stopping it crashed (`crashed`): never a pass, and nothing runs again before somebody has read
  why. Without a record the log names the party, and the blow's line says which member died. A holy priest in Spirit of
  Redemption (`spirit=1`) is not alive. A fail rests on whole lines that agree: where a line that was cut, is missing
  or is there twice could have said otherwise, or the log shows two regroups and the record one, a person looks.
- A run whose blow fell holds `dojo_killat` lines, so no dungeon's judge reads it. One that failed before it, and the
  run that reads the limit back, hold none; a set reads its own folder alone.
