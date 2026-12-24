# Ambient chat combat fence

Native advertises `combat_quiet` in `hello`. A `say` command may include
`"quiet_in_combat": true`; it is strictly boolean and defaults to false.
`ExecuteSay` checks the current owner and speaker `IsInCombat()` on the world
thread immediately before any chat transport. Combat refuses the command with
`combat_quiet` and publishes no chat echo. An offline owner does not block an
idle speaker. Commands without the flag retain their previous behavior.

The mind sets this for ambient game turns when `[talk] combat_quiet` is enabled;
direct answers, tactical callouts, urgent turns and Discord retain their own
delivery rules. See `mind/leeroy_mind/talk/README.md` for release/rollback steps.

# Offline raid stop and progress

`offline_raid_stop` is a bridge command with the normal `v`, `type`, `ts` and
unique `id` envelope plus `raid_id`, the original `start_offline_raid` command id.
For example: `{"v":1,"type":"offline_raid_stop","ts":0,"id":"stop1","raid_id":"raid1"}`.
Only the connected mind's bridge can dispatch it. It cannot stop a benchmark or
another raid. Native checks the exact instance's encounter state again at command
execution; an engaged boss or unavailable state refuses the stop. It uses the
same teardown as the native timeout, ending in the original raid's `job` event
with reason `stopped`. An ack alone is not a cleanup receipt.

A repeated stop while that raid tears down for `stopped` succeeds without another
mutation. An already finishing run for another reason returns `raid_finishing`;
the most recently finished offline id returns `raid_finished`; other unknown ids
return `unknown_raid`. This bounded diagnostic history is process-local. After
a native restart all old ids are unknown. Mind retries use new envelope ids and
the same raid id because its bridge forbids reuse of issued command ids.

Running offline `job` progress is published every 60 seconds and on entering
running. It adds `members_in_instance` (admitted members actually in the exact
map/copy, even if they left the group), `last_progress_ts` (Unix milliseconds,
initialised at encounter baseline and advanced by boss engage, kill or wipe),
and `boss_engaged` when the instance's encounter state is readable. Loading an
unvisited boss grid or repeatedly seeing the same state is not progress. Kills,
wipes, the participant manifest and instance id remain the existing fields.
Unknown encounter state omits `boss_engaged`; it never means disengaged.

The configured limit defaults to 30 minutes without progress (`[guild] offline_stall_minutes`,
10-360). When hello advertises `offline_raid_native_stall`, the mind sends that
limit as `start_offline_raid.stall_timeout_min`. The native job measures elapsed
world time from its encounter baseline, resetting on a new engagement, completion
or wipe. It stops only with known disengaged boss state, after the existing
stop/restart, reachable-clear and route-hold rules. It keeps working when the
mind's heartbeat is delayed; a changed wall clock cannot reset or expire it.
The native terminal remains `stalled`, with a `no_progress idle_ms= limit_ms=`
log line. Benchmark and member-dungeon jobs do not use this stop.

An older mind omits the field, disabling this native timer so its own configured
watchdog still governs. An older native omits the feature and receives the old
command; the updated mind retains its existing heartbeat watchdog for that run.
Operator stops still use the existing command and safety checks.

Members leaving the instance is native's own too_few stop, which fires
before a heartbeat is sent, so the mind has no scatter rule. Stale,
malformed or engaged observations never authorize a stop. The run closes through
the existing terminal path as `stalled`, with its cause in the log (below); native cleanup
errors keep their reason. Raid history already displays this outcome. Native's earlier
leader/member loss, wipe limits and timeouts keep their existing priority.

Old native lacks these fields: the mind logs unsupported once per run and keeps
the existing timeout. A command-level unsupported response has the same fallback.
After mind restart no saved heartbeat authorizes a stop; fresh native evidence is
required. Lost-terminal handling (deadline plus 15 minutes) is unchanged. No schema
migration. **Deploying this feature requires a native rebuild and updated mind.**

# Offline raid admission reserves

The planner already fills all 10 or 25 raid seats. Members can become unavailable
before native grouping, which used to start at the 80% minimum without drawing
from the bench. `[guild] offline_reserves = 2` allows up to two eligible bench
members to fill those setup losses; `1` allows one, and the default `0` preserves
the current behavior. This requires an updated mind and a **native rebuild**
advertising `offline_raid_reserves`; the mind omits reserves on older servers.
No migration is needed.

Native tries the pre-approved reserves only while forming an offline raid, until
it has the minimum plus the requested reserve count (capped at the raid's normal
capacity). It never removes a usable planned member, lowers the running minimum,
replaces the required tank or loot lead, or brings in replacements during a run.
Owner lockouts, absence and the planner's exclusions apply to the bench too.
Native rechecks the exact bot session, Realm/day ownership, training/heroic
recovery, queued commands, existing groups, PvP, instances, combat and travel before admitting a
reserve. It does not preempt a reserve's day plan. Member heroics and benchmarks
do not use this feature.

The job's manifest accounts for each reserve: admitted members join ordinary
ownership, cleanup and attendance; unused members report `reserve_unused` and
remain on the bench. The log reports admitted counts as
`leeroy: raid <id> reserves=<n> members=<n> minimum=<n>`.

# Offline raid admission: every unavailable member at once

A `start_offline_raid` refused for one roster body (`busy:realm_owner:<guid>`, `busy:realm_group:<guid>`,
`busy:<guid>`, `busy:string:<guid>`, `not_cast:<guid>`, `in_instance:<guid>` or
`leader_unavailable:<code>`) keeps that error and adds `"unavailable": [{"guid", "code"}, ...]` to its ack:
every requested body the start cannot use now, in request order, coded by the first check that applies
(pure `OfflineBodyCode`: the Realm, its group's Realm owner, a dummy trial, his come_to_me stay, not the
cast's, in or bound for a dungeon, then `offline`, `not_available`, `in_bg`, `dead`, `in_flight`,
`in_lfg`, `teleporting`, `in_instance` or `in_combat`). A Grouping failure for one body (in or bound for
a dungeon, a Realm owner) puts the same list in the failed job's `skipped`; `too_few` already lists every
skip. The field is additive: an older mind ignores it. On 2026-11-29 six members still inside his ICC copy
were refused one at a time, a quarter hour apart, and the first pull came 92 minutes late; the mind now
holds every listed member out and replans from the bench a minute later (`guild/README.md`). **Native
rebuild and updated mind required; no migration.**

# Trial of the Crusader and Ulduar offline raids (patches/mod-dungeon-clear)

The local mod-dungeon-clear commits (`patches/mod-dungeon-clear`, exported by `scripts/ac-snapshot.sh` and applied
to its upstream by the `patches` and `build` workflows) teach dungeon-clear both raids, and advertise it in
`Ai/Dungeon/DungeonClear/DcCapabilities.h`. `mod-leeroy.cmake` probes that header (configure line
`[mod-leeroy] dungeon-clear offline raids: toc 1, ulduar 1`) and the hello lists `dc_toc` and `dc_ulduar`
(`LeeroyDcRaidFeatures`, pure `DcRaidFeatures`); the mind plans each raid only on a hello that lists its feature.

- **Trial of the Crusader (649).** Five arena objectives, one per stage, each held until the instance script's own boss
  slot reads DONE; Barrett Ramsey's gossip starts each stage and is clicked by a conditional driver whenever he offers
  it, the raid muster ready and the last kill looted (bounded); the faction champions and the twins, released 25-45 yd
  off and never coming on their own, are pulled when a stage is in progress and nothing is engaged; when the Lich King
  breaks the floor, the bots (who have no client to fall with) are put on Anub'arak's chamber floor; Anub'arak is an
  ordinary boss row. A wipe needs nothing new: the script summons Barrett again with his retry option. Every stage is a
  kill (boss states 0-4), so a full clear ends `cleared`. The Champions' Cache and heroic's Tribute Chest are looted
  like boss corpses (DcEncounterChests). Known gap: after an Anub'arak wipe the script resummons him only when a player
  enters the map, which a restart's same-map teleport is not, so such a run stalls until the mind stops it.
- **Ulduar (603).** Flame Leviathan is a siege-vehicle fight bots cannot drive (stock playerbots boards a vehicle only
  when the bot's master sits in one, and an offline raid's members are mastered by the driver outside the instance).
  The ruling: he is never fought, killed or credited (skipped by design); a raid of bots only, with no member a person
  controls, is moved past his gate to the Ulduar Teleporter's Colossal Forge destination (spell 64028's
  spell_target_position), which the instance itself offers only once he is dead. No loot, kill, achievement or boss
  state comes of it; every boss after him is fought for real; a group a person is in keeps the gate exactly as before.
  Razorscale is started at the Expedition Commander. Dungeon-clear's roster then reaches Ignis, Razorscale, XT-002,
  Kologarn and Auriaya; the rest are spell-credit encounters it never lists or lie behind the tram and the Keepers'
  gate, so with those five done native ends the run `cleared_reachable` (`DcUnreachableBosses(603)` = 0, 4, 7-13).
  Kologarn's Cache of Living Stone is looted.

Neither raid is in the default rotation: add `toc10`, `ulduar10` (or the 25-man keys) to `[guild] offline_rotation` once
a run has been watched live.

**Mimiron's completion credit (`LeeroyRaidCompletion.cpp`).** Both Mimiron rows of DungeonEncounter.dbc (754/768)
credit the Leviathan Mk II (33432), which despawns alive: the core's script sets Mimiron DONE and awards his
achievement, but the kill never reaches `UpdateEncounterState`, so the save's `completedEncounters` lacked bit 10
while every other Ulduar boss had its bit (the owner's 2026-11-29 save read 15359, not 16383). A map-update hook on
Ulduar (603) sets the missing bit, persisted, once boss slot 10 reads DONE, also repairing a save loaded that way;
it replays no kill, loot or achievement and logs `raid_completion_reconciled map= instance= boss= mask=`.

# Offline raids dungeon-clear cannot run, and named stalls

Dungeon-clear drives the offline raid's tank, so a raid it cannot route is a raid the guild
cannot do without the owner. Two rotation raids were such raids:

- **Trial of the Crusader.** Dungeon-clear builds its boss list from static spawns of the map's
  kill-credit encounters; the herald's event summons every ToC boss and none is spawned, so
  `dc on` is refused ("No bosses found for this map") on every try. On 2026-11-11 a 25-man run
  waited out the 60 s starting timer (`setup:starting:timeout`). Starting now checks the
  leader's roster once (`DungeonBossesValue::AllWings`) and fails at once with
  `setup:starting:dc_no_bosses` (pure policy `DcRosterRefusal`).
- **Ulduar.** The first boss on its route, Flame Leviathan, is a siege-vehicle fight behind a
  gate (194630) only that event opens. On 2026-11-13 a 25-man run fought courtyard trash for
  21 minutes, then dungeon-clear logged `door-blocked: can't open ... -> auto-pausing` and held
  there until the mind's 30-minute watchdog stopped it `stalled` with no kill.

Every offline Running tick now reads dungeon-clear's leader run as a phase (`DcPhase`: off, on,
paused, door, stalled; `dc_phase=<to> from=<from>` is logged on change, first 20 then every 50th). The
heartbeat carries it as `dc_state`; entering Running (a start or a restart) resets the phase to
`unknown` and the hold, so the first heartbeat never repeats a pre-restart `off`. A pause out of
every boss fight (an encounter known to be disengaged) for `OfflineDcHoldStopMs` (5 minutes)
stops the run under its own name, `dc_door_blocked` (paused at a door), `dc_paused` (any other
pause) or `dc_unreachable` (`stalled`: an unpaused run whose leader carries a stall reason that is not
a door's, dungeon-clear's "Can't path to <boss>" / "Stuck near <boss>" waiting for a `dc skip`; it
clears the reason itself as soon as it moves again). On 2026-11-23 a Naxx 10 run read `on` for 24
minutes in front of Gothik until the mind's 30-minute watchdog stopped it. Nobody types `dc pause` in
an offline raid, so `paused` is dungeon-clear's null-door
fallback or, once the Training Ground acts (`[training] act` and 28 days of pulls), its boss hold:
the training listener sets WaitAtBoss on every offline run's tank and releases each hold, native
resuming it after 20 s, so `dc_phase=paused` then appears at every boss and only a stuck hold
reaches the 5 minutes. The clock counts held time for one dungeon-clear target (its next boss, read
while held) until the run makes real progress: a boss engaged, killed or wiped, an engaged boss or a
new target restarts it, while time in any other phase is neither counted nor lost (pure `DcHold`).
Dungeon-clear clears a route stall itself whenever it moves again, so a stall that comes and goes before
the same boss still ends after 5 held minutes: on 2026-11-27 a Naxx 10 run sat 4 minutes stalled
before Gluth, 9 s on, then held at his door, and the reset cost it 4 more minutes. It does not stop a
run that stays `on` without progress (2026-11-30, Naxx 10: 21 minutes en route to Gluth, one 23 s
stall, 9 minutes replanning its route): that remains the 30-minute no-progress stop's. Every existing
stop and restart rule still wins. Benchmarks keep their own rules (the hold stop,
the reachable clear and the phase are offline only; the roster check applies to both).

Naxxramas's Sapphiron and Kel'Thuzad (instance bosses 13 and 14) are reached only by the hub's
teleporter after the four wings, which dungeon-clear does not use: its route stalls there with
the run still enabled. Gothik the Harvester (11) waits on his balcony (2642, -3387, z 285.5, 18
yards above his room's floor), passive until struck; dungeon-clear finds no navmesh route up to him
(2026-11-23: `path rebuilt -> Gothik the Harvester ... UNREACHABLE: no navigable route`) and stalls,
and the Four Horsemen (12) are a spell-credit encounter its roster never lists, behind the two gates
only Gothik's death opens. When every other boss is done and one of those is not (and none is
engaged, failed or mid-event, as a manual `dc skip` could make it), native ends the run
`cleared_reachable` (pure `DcUnreachableBosses`, `ClearedReachable`; logged
`cleared_reachable kills= out_of_reach=11,12,13,14`) instead of idling into the mind's stall stop or
the timeout. Gothik sits in the middle of dungeon-clear's order (Military Quarter, before the
Construct Quarter), so the job types the `dc skip` his stall asks for as soon as dungeon-clear heads
for him (pure `OfflineDcPassEntries`, `OfflineDcPassDue`: creature 16060, run enabled and unpaused,
no boss engaged, leader out of combat, checked once a second, at most `OfflineDcPassLimit` 16 times a
job since a restart's `dc on` forgets the skip; logged `dc_passed entry= passes= kills= enabled=`):
the run goes on to Patchwerk, Grobbulus, Gluth and Thaddius.

The mind never plans `toc` or `ulduar` on a worldserver whose hello lacks `dc_toc` /
`dc_ulduar` (`guild/offline.py` `UNSUPPORTED`, `RUNNABLE_WITH`; logged once per hello as
`offline_raid_unsupported raid= reason=`), whatever `[guild] offline_rotation` says (see the next
section for the build that lists them), and the default rotation is now `icc25, icc10, naxx10` (Naxxramas bosses all have static
spawns; none sits behind a vehicle event before it; `naxx25` is left out because he raids it
himself). A rotation of only unsupported raids holds the day. The planner also passes over, for
the day, any raid at a size he holds a permanent save for this lockout week (heroic or not;
`armory.saved_sizes`, the saves his add command reads; `offline_raid_skipped raid=
reason=owner_saved`): an offline run would save its members to another copy and his add command
would leave them out (`locked`) until the reset. `setup:starting:dc_no_bosses`, like
`no_fresh_encounters`, voids the run and passes the raid over for the rest of the day; so does a
native `dc_door_blocked` or `dc_unreachable` stop with no kill and no wipe, which also takes back the attendance and
its DKP recorded when the run reached running (`RaidSession.retract_attendance`; bench memories
already written stay) and marks the run not raided. A stall the mind stops names its cause from
the last fresh heartbeat: `offline_raid_stop raid_id= reason=stalled cause= idle_s= inside=
members=`, with `cause` one of `dc_door_blocked`, `dc_paused`, `dc_unreachable` (`dc_state=stalled`), `dc_off`, `members_out`,
`no_boss_reached` (dungeon-clear on, no boss engaged) or `unknown` (an older worldserver sends
no `dc_state`); an operator stop is `cause=operator`. The cause is kept in the owned stop
receipt and the day receipt (`stall_cause`); the raid row keeps the stable outcome `stalled`.
Every finished run logs `offline_raid_ended raid_id= outcome= cause= kills= wipes= raided=`.
No outcome code reaches the wrap-up line's prompt: `guild/lines.py` `OUTCOME_WORDS` gives native
stops, the mind's own and a called raid night's ends plain words (`dc_door_blocked` reads "got
stuck at a door we couldn't open"), and any other code reads "the raid is over".

Every offline raid enters a new copy: Teleporting unbinds every member from the map's four
difficulties before the leader's worldport, so a leader's earlier saves can never leave a
planned raid with nothing fresh to kill (members saved to the owner's copy are already left
out by the mind). `no_fresh_encounters` on 2026-11-05 was the TO_BE_DECIDED misreading fixed
that day. **Native rebuild and updated mind required; no migration.**

# Offline raid ownership and stuck cleanup

The driver is a self-mastered bot outside the raid group. Stock playerbots'
`ResetAiAction` clears a master outside the bot's group and `FindNewMaster` finds
none in an all-bot raid, so a member could be left masterless: slow thinking, no
protection from an arena captain's gather (which skips only members with a game-client
master), and a failed teardown ownership proof. Each world tick native restores the
driver for a member it still holds whose master is empty (`master_reasserted`).

A restart drops a member still absent after 30 s from its gate when the present
members meet the minimum (`restart_dropped`), else stops `too_few`. A member no longer
held and without a training journal is abandoned 60 s after it was first found lost, each
body on its own clock (`cleanup_abandoned reason=restore_ownership`). A member heroic also
abandons a body it lost in its handback, such as one that wandered off before its leader
entered and then lost the group (`cleanup_abandoned reason=handback_lost`); a body it took out of its group itself
is not lost. Ten minutes after `cleanup_failed`, an ordinary offline raid
releases its slot (`cleanup_released`) unless a member is still held (`cleanup_held`);
journals and the cleanup receipt are retained. A member heroic first returns each body
it still holds that wandered off, neither in its copy nor at its origin, to the origin it
recorded (`cleanup_return guid= issued= returns= after_ms=`, retried every 30 s, at most
20 times a body, then `cleanup_return_exhausted guid=` once and `cleanup_held`), so its
teardown finishes on its own proofs. It does so only while it still has its driver and
its own group, and never for a body with a training journal, another owner, between maps,
or busy that tick (a fight, a duel or other PvP, a trade or invite, a pending bind, a
queue). Past its disband it keeps its slot while a body's handback is unfinished or
unpersisted, for at most ten minutes (`cleanup_slot_waits_handbacks guid= pending=`, once),
and on release it ends its leader's training-run registration before the job goes, even
past a cleanup receipt a logout revoked (`training_run_cleared=`). Its pending training cleanup fences only its own five
(`busy:training_cleanup`), not the whole cast; the death-loop rescue's
`cast_death_loop_skipped reason=training_cleanup` line says which (`scope=heroic_roster` or `all`). Recovery settles a
receipt whose bodies were abandoned once their group is gone, unless one carries a
training journal. A member heroic holds
each body where it stands from the tick it records the body's origin until it sends it, its
AI paused a second at a time and renewed each tick, a pending receipt write included, for at
most its stage's 60 s setup bound, and
stops it again if it finds it moving, so the entry check finds it at its origin. It lets a
body go at once when it fights, dies, rides (a taxi flight, a transport or a vehicle) or is
on its way, and every body on its first tick after setup ends. A heroic that is already
tearing down is never a guild add's or string's handoff: a stop cannot end it, so its
members keep their own fences and the add fills from others. `Leeroy.CastArenaTeams.Leave` (default 1)
takes pinned cast members out of rated teams the owner does not captain
(`cast_arena_team_left`); a cast captain of a bot team is kept (`cast_arena_team_kept`).
Logs carry raid ids, guids, team ids and counts only. **Native rebuild required.**

# Offline raid roster rules and full wipes

A running offline raid counts a member as inside its copy while the body is in the job's group, in the world
and on the run's map and copy; a near teleport (same map, same copy) keeps it inside and only a worldport takes
it out until it arrives. Dungeon-clear moves members that way: its stranded recovery teleports strays to the
tank, its raid-wipe regroup revives and teleports the whole raid to the entrance, and the Trial of the
Crusader floor drop and Ulduar Leviathan pass move every member, the tank included. Each such tick used to
stop the run `too_few` or `leader_lost` (2026-11-14, Naxx 10, three members; 2026-11-16, ICC 25, sixteen;
2026-11-17, Naxx 10, the tank at the regroup). Setup gates, ownership proofs and cleanup still require no
teleport at all.

`leader_lost` and `too_few` now end a run only after the leader has been out, or the roster under the
minimum, for 10 s without a break (`short leader_present= present= min= members=` logs each time it goes
short, first 20 and every 50th); until then the run waits without restarting or claiming a clear. The
timeout and his login never wait.

When every member inside is dead, no boss is engaged and dungeon-clear is still on for 30 s, nobody is left to
run its rez recovery or regroup (2026-11-15, ICC 10: all nine died at Lady Deathwhisper and lay there until the
mind's 30-minute stall stop). The job switches dungeon-clear off (`full_wipe dead= inside= restarts= kills=`),
and its existing `dc_stopped` restart revives the raid at the entrance 30 s later, within the run's restart and
wipe limits. Benchmarks never take this full-wipe regroup. **Native rebuild required.**

# Kills in raids whose script keeps no boss states

The mind hears a boss kill as a `boss` event, sent from `SetBossState`. Vault of Archavon's instance script keeps
no boss states (it uses `SetData`), so no VoA kill ever reached the mind: on 2026-11-25 his VoA 25 raid killed
Emalon and Koralon and kept `kills 0`, with no kill DKP. The core still credits each kill through the encounter
table (`instance_encounters`, creditType 0) into the instance's saved completed-encounter mask, and mod-leeroy
now reports that credit (`OnAfterUpdateEncounterState`, policy `CreditedKill`) as the same `boss` event, state
`killed`, with `boss_id` the encounter's `DungeonEncounter.dbc` bit (VoA's own order: Archavon 0, Emalon 1,
Koralon 2, Toravon 3) and `boss_name` the DBC's name. Only in a raid whose script has no boss states, so a script
that sets DONE is never reported twice; only when the mask gained the bit just now, so a re-kill, a reload or an
evade reports nothing. Such raids still send no `engaged` or `wiped`. **Native rebuild required.**

# Rezzes in the owner's group

Stock playerbots leaves a member of a real player's group lying dead: it never releases
within 100 yards of him (or inside his instance), and its paladins, priests, shamans and druids
rez only out of combat, unmounted, unmoving, within 57 yards and in sight. While he rides,
his bots ride too, and a mounted player cannot cast, so nobody rezzes. The pinned bots'
revive-in-place timer skips every grouped bot.

`Leeroy.GroupRez.Enable` (default 1) checks his group once a second (`GroupRezJob`, pure
policy `LeeroyGroupRezPolicy`). A member lying dead (not released, not in a battleground)
waits while someone of his group fights near the body: a member within 100 yards of it
engaged with an enemy, or any member engaged with an enemy within 100 yards of it. Engaged
means a combat reference to a living, non-evading unit within 80 yards of the member; the
combat flag alone is not enough, since inside a dungeon the core never ends combat by distance
(`Player::Update` does that outside one only), so a creature a wing away, or a reset
encounter's trigger, can keep a member flagged for good.

Otherwise the rezzers are his group's paladin, priest, shaman and druid bots (alive, knowing a
rez) on the body's map within 100 yards of it. One that is casting, in a vehicle, on a taxi,
teleporting, mounted in the air, owned by the Realm or training, walking in to another body or
passed over after a refusal is busy. One still flagged in combat by nothing it is fighting has
its combat references beyond 80 yards ended, as the core does outside dungeons
(`CombatManager::EndCombatBeyondRange`, `group_rez_combat_cleared guid= refs= in_combat=`); one
still in combat after that is not used. A rezzer needs the mana its rez costs now
(`SpellInfo::CalcPowerCost`; 72% of base mana, more than a freshly rezzed healer has). Of the
free rezzers with that mana, the one already walking in to the body keeps it, unless another is
already within its spell's range and in sight: that one, the nearest, is put down from its mount
or Flight Form (only within 3 yards of the ground), out of Shadowform, Ghost Wolf or a druid form,
stopped and made to cast its highest-rank rez (`group_rez_cast`). With none in range and sight
the nearest walks to the body (`group_rez_approach guid= body= yards= path=`, once per pair): a
point move to the end of its navmesh path, with playerbots' AI held 1.5 s on each pass so its
follow does not take it back, until it is in range and sight. No path, or one that ends out of
the spell's range of the body (`path=0`; a plain point move would cut straight through walls or
off a ledge), or a walk-in that has not got there within 25 s, gives that rezzer up for the body
for a minute. A walk-in given up for any reason (a fight near the body, another rezzer's cast, the
body up) stops where it is when the walker is out of combat. With no free rezzer that has the mana, the nearest short of it is asked to
drink through playerbots' own `drink` action (its food cheat sits it down to regain mana; a
mount or form is dropped first; `group_rez_drink guid= body= mana= cost= ok=`, once per pair),
again after 25 s while still short, and is used once it has the mana. A refused cast passes that
rezzer over for every body for 30 s (a global cooldown, a cast in progress or moving: 3 s);
`group_rez_cast_refused guid= body= result=` is logged at most once a minute per rezzer and
result code. His own body is offered a rez the same way.

While a body gets no rez, `group_rez_blocked reason=<code> dead=<bodies> casters=<rezzers in
his group>` is logged once a minute per reason (`fence=<codes>` too for `fenced`): `combat` (a
fight near it), `fenced` (a Realm lease or training owns it), `awaiting_answer` (a rez landed
and waits to be accepted), `self_res` (a soulstone or reincarnation to use), `no_caster` (no
living rezzer on its map), `no_caster_in_range` (none within 100 yards), `all_oom` (every free
one in reach is short of mana; they are asked to drink), `unreachable` (every free one in reach
failed to walk in to range and sight), `caster_combat` (every one in reach is still in combat),
`casters_busy` (every one in reach is busy), `hazard` (the rezzer in range stands where a moving npc
such as a Living Poison comes before its rez would end, so it walks on toward the body, to a spot it may
cast from, on no approach clock: never benched as unreachable for it). A rez being cast or the 3 s gap
between casts on one body logs nothing.

A bot outside a dungeon or raid that has lain dead through `Leeroy.GroupRez.ReleaseSeconds`
(default 60, at most 600, 0 never) of quiet with no rez under way or waiting releases as
playerbots' own auto-release does, and runs back from the graveyard (`group_rez_released`);
a fight nearby restarts that clock. Inside an instance it waits for a rez, as before (stock
playerbots never releases a bot there while he is on the map). Reloadable with `.reload config`.
Logs carry guids, spell ids, counts and codes only. **Native rebuild required.**

# The owner's own auras (`Leeroy.OwnerAuras`)

A GM aura such as 6560 "LeCraft Test Spell" (infinite duration, dispel type Poison) does not
stay on him: his healer bots' cleanses and poison totems take it as a poison, and it drops when
he dies like any aura. `Leeroy.OwnerAuras` (a comma list of spell ids, default empty = off,
`.reload config`) keeps the listed auras on the owner's character (`Leeroy.HumanGuid`) only
(`Guild/OwnerAuras`, pure policy `Lib/LeeroyOwnerAuras`).

- **When.** On the world tick about every 2 s, while he is in the world with a session, alive and
  not a ghost, not teleporting, not on a taxi, not in a vehicle and not in a battleground or arena
  (`OwnerAuraBlock`), each listed aura he lacks (any caster's counts) is put back with
  `AddAura(spell, him)`. Combat does not matter.
- **At once after a removal.** A `UnitScript` aura-remove hook (map threads) notes how a listed aura
  came off him (`AuraRemoveMode`: enemy spell = `dispelled`, `death`, `expired`, `cancelled`, the
  rest `unknown`) and wakes the next world tick; it never re-applies inside the removal (the core
  is iterating his aura lists there). Passes stay at least 500 ms apart, so an aura that cannot
  stay on is tried at most twice a second; a death waits until he is alive again.
- **Checks.** The ids are read at each config load and checked against the spell store on the
  next tick (at startup the config loads before the spells): an unknown id or one with no
  unit aura effect is skipped with one `owner_aura_invalid spell= reason=unknown_spell|not_an_aura`
  line, 45365 (the carrier of `Leeroy.Owner.InstantBolts`, which keeps it itself) with
  `reason=reserved`, an entry that is not a positive number with
  `owner_aura_invalid entry= reason=not_a_spell_id`;
  the ids in force are logged `owner_auras spells=6560`.
- **Logs.** `owner_aura_reapplied spell= why=`, and `owner_aura_refused spell= why=` when
  `AddAura` gave nothing (immunity, a spell that cannot apply to him), each at most once a minute
  per spell.
- **Permanent.** An aura with a finite duration (a short proc) is made permanent the moment it is put on
  (max and current duration -1, the client updated), so it never expires and is not re-added, with its
  sound, on a timer; the same for his pet's and guardians' auras. A dispel, death or cancel still takes it off
  and it is put back as above; an aura used up by its charges is simply re-added. An aura a zone or area
  check strips (Hellscream's Warsong, Shadow Crash) is still stripped: keep those out of the list.
- **Limits.** Nobody else is ever touched, and his bots still cleanse it: the aura is put back after
  each cleanse rather than shielded from it. `Leeroy.Enable = 0` stops it. Removing an id (then
  `.reload config`) is the only way to keep its aura off: `.unaura` or a cancel is undone.
- **Bots.** A character a playerbot plays (`GET_PLAYERBOT_AI`, his own self-bot excepted) takes
  nothing (`bot`), should `Leeroy.HumanGuid` ever name one.

**Native rebuild required.**

## His pet's auras (`Leeroy.OwnerPetAuras`)

The same for his pet: `Leeroy.OwnerPetAuras` (a comma or space list of spell ids, default empty =
off, `.reload config`) keeps the listed auras on the pet the owner controls (`Player::GetPet()`:
the permanent Water Elemental that Glyph of Eternal Water, aura 70937 in his `Leeroy.OwnerAuras`,
makes `spell_mage_summon_water_elemental` summon as 70908 / `NPC_WATER_ELEMENTAL_PERM`, or a
hunter's pet) and on the guardians he summons (units of his `m_Controlled` that are guardians:
Mirror Image, a ghoul, treants). Totems, companions and puppets are not guardians, and a unit he
charms belongs to someone else, so none of them is touched. It shares the parse, the spell-store
check, the pass timer, the wake and the log gate with `Leeroy.OwnerAuras` (`Guild/OwnerAuras`
holds both lists in one `Keeper` each; pure policy `Lib/LeeroyOwnerAuras`).

- **When.** On the same world tick (about every 2 s, its own timer), while he can take his own
  auras (`OwnerAuraBlock`: online, not a bot, alive, not teleporting, on a taxi, in a vehicle or in
  a battleground or arena), each pet of his that is in the world, alive, summoned by him
  (`GetOwnerGUID()` is his character) and not under someone else's control (`OwnerPetAuraBlock`:
  `no_pet`, `not_his`, `pet_dead`, `charmed`) gets each listed aura it lacks, cast by the pet on
  itself (`AddAura(spell, pet)`, as the core puts the ICC buff on pets). His controlled pet goes
  first, then each guardian once (`OwnerPetTargets`); each is looked up again by guid before its
  turn. An offline owner has no pet in the world, and nobody else's pet is ever visited.
- **At once.** The aura-remove hook also notes how a listed aura came off one of his pets or
  guardians (dispel, death, expiry, cancel) and wakes the next tick; a `PetScript` wakes it when one
  of his pets or guardians is summoned (`OnInitStatsForLevel`) or added to the world
  (`OnPetAddToWorld`: a resummon after a death, or the pet coming back after a teleport or a
  zone change). Passes stay at least 500 ms apart; a dead pet waits until it is alive or summoned
  again.
- **Checks.** As for his own list:
  `owner_pet_aura_invalid spell= reason=unknown_spell|not_an_aura|reserved` once per load,
  `owner_pet_aura_invalid entry= reason=not_a_spell_id` for an entry that is not a
  positive number (so a comment written after the value shows up here: config values take no inline
  comments), and `owner_pet_auras spells=6560,51040,31750` for the ids in force (`owner_pet_auras
  off` when emptied).
- **Logs.** `owner_pet_aura_reapplied spell= pet_entry= why=` and `owner_pet_aura_refused spell=
  pet_entry= why=`, at most once a minute per spell and outcome for his pet, and apart from that
  once for his guardians (a Mirror Image cast does not hide the elemental's line). `why` is the last
  way the spell came off one of his pets (`unknown` for a fresh summon).
- **Limits.** Removing an id (then `.reload config`) stops putting it back; an aura already on a
  pet stays (the core saves it with the pet like any aura) until it comes off: a dispel, the pet's
  death, or `.unaura` with the pet targeted. `Leeroy.Enable = 0` stops it.

## His Water Elemental (`Leeroy.WaterElemental.*`)

Three keys for the owner's Water Elemental (the permanent one, entry 37994 from Glyph of Eternal
Water, or the summoned 510), all on by default (`Guild/OwnerAuras`, pure policy
`Lib/LeeroyOwnerPet`).

- **Range** (`Leeroy.WaterElemental.Range = 50`, whole yards; 0 keeps the stock 45). A Water
  Elemental stands off at Waterbolt's maximum range (`PetAI::_canMeleeAttack` takes
  `GetMaxRange()` of 31707 / 72898, `SpellRange.dbc` row 36, 45 yd). A `GlobalScript`
  `OnLoadSpellCustomAttr` hook points both spells' `RangeEntry` at the row with no minimum and the
  configured yards as both maxima (`PickSpellRange`: 50 is row 37 "Extended Range"); with no such
  row it logs `water_elemental_range_invalid yards=` and keeps stock, and in force it logs
  `water_elemental_range yards=50 spells=31707,72898` once at startup. Spell data is shared, so
  **every** Water Elemental on the realm gets it (other mages', bots'), and it is read only while
  the spells load: a change needs a worldserver restart (`.reload config` does not apply it).
  `Leeroy.Enable = 0` at startup keeps stock too.
- **Spell power** (`Leeroy.WaterElemental.OwnerSpellPowerScale = 2.0`; 1 or less is off). The pet
  inherits 33% of his frost spell power (aura 35657, `spell_mage_pet_scaling`, every 2 s), plus
  what `Leeroy.OwnerPetAuras` adds (live: 51040 + 31750, +3000). A pass of its own on the world
  tick (every 2 s; sooner when his Water Elemental is summoned or comes back after a teleport)
  keeps aura 43922 "Increase Spell Dam 473" (passive and hidden, `MOD_DAMAGE_DONE` for every magic
  school) on his controlled pet (his pet slot, `GetPetGUID()`, entry 510 or 37994: `GetPet()` never
  returns the summoned 510, a controllable guardian) at `PetSpellPowerCarrier`: (total - carrier) x
  (scale - 1), total being the pet's `SpellBaseDamageBonusDone(frost)`, so the carrier never feeds
  itself; at 2.0 it equals the rest, doubling it. The amount changes (`AuraEffect::ChangeAmount`)
  only when it differs. Same conditions as his pet's auras: he can take his own auras
  (`OwnerAuraBlock`) and the pet is in the world, his, alive and not charmed away.
- **Haste** (`Leeroy.WaterElemental.OwnerHasteScale = 2.0`; 1 or less is off). The same pass keeps
  aura 44400 "Netherwind Presence" (passive and hidden, `MOD_CASTING_SPEED_NOT_STACK`) on it at
  (scale - 1) x 100 % (100 at 2.0; at most 999, since 1000 makes the core cast instantly).
  Cast-speed percents multiply `UNIT_MOD_CAST_SPEED`, so this doubles whatever haste it has. That
  alone would change nothing: 6560 (+200%) already brings Waterbolt's 2.5 s cast to 0.83 s, and
  the core hastes a 1.5 s GCD the same way and then clamps it to 1 s
  (`Spell::TriggerGlobalCooldown`), so the pet was GCD-bound at one cast a second. An
  `AllSpellScript` `OnSpellPrepare` hook (map threads, right after the core set the GCD) therefore
  gives his Water Elemental's casts (`StartRecoveryTime` > 0, not `TRIGGERED_IGNORE_GCD`, not
  charmed away) `PetGcdMs`: start recovery x `UNIT_MOD_CAST_SPEED`, at least 250 ms, and only when
  that is shorter than what is left of the GCD running now (`PetGcdToSet`: never a new GCD, never a
  longer one). With 6560 and 2.0: cast
  speed 1/3 x 1/2 = 1/6, Waterbolt casts in 0.42 s (416 ms) on a 0.25 s GCD, so the pet is
  cast-time bound at about 2.4 Waterbolts a second against 1 before. Without 6560: 1.25 s casts on a
  0.75 s GCD. The GCD follows its actual cast speed, whatever auras it has at the time. Each
  Waterbolt costs 1% of the pet's base mana, so it spends mana about 2.4 times as fast.
- **Logs.** `owner_pet_scale sp_scale= haste_scale=` at each config load (`owner_pet_scale off`
  when both go off); `owner_pet_scale_applied entry= sp= haste_pct=` when a pass put a carrier on or
  changed its amount (at most once a minute); `owner_pet_scale_refused spell= entry=` when a carrier
  would not go on and `owner_pet_scale_removed spell= entry=` when one was taken off (each at most
  once a minute per carrier). The GCD hook does not log.
- **Reload and rollback.** Both scales are read at every config load: set one to 1 (or 0) and
  `.reload config`; the next pass takes its carrier off his pet, and for haste the GCD hook stops at
  once. The range needs `Leeroy.WaterElemental.Range = 0` and a worldserver restart.
  `Leeroy.Enable = 0` stops the passes and the GCD hook; carriers already on stay until the pet is
  next summoned (passive auras are not saved with it).

**Native rebuild required.**

## His instant bolts (`Leeroy.Owner.InstantBolts`)

Fireball, Frostbolt and Frostfire Bolt, every rank, cast instantly for the owner's character
(`Leeroy.HumanGuid`, a mage) and for nobody else, so he casts them on the move
(`Leeroy.Owner.InstantBolts = 1`, on by default, `.reload config`; `Guild/OwnerAuras`, pure policy
`Lib/LeeroyOwnerBolts`).

- **Why `.cheat casttime` does not do it.** It zeroes only the server's cast time (`Spell::prepare`);
  his client keeps its own cast time, shows the bar and stops the cast when he moves. The server
  refuses a cast on the move only for a spell with a cast time (`SPELL_FAILED_MOVING` in
  `Spell::prepare`, the cancel in `Spell::update`), so both sides need a cast time of 0.
- **How.** A spell modifier, as Presence of Mind's: `SPELL_AURA_ADD_PCT_MODIFIER`,
  `SPELLMOD_CASTING_TIME`, -100 %, on the three bolts' mage family bits: Fireball 0x1 and Frostbolt
  0x20 of the first word, Frostfire Bolt 0x1000 of the second (never the third word's 0x8, which
  they share with Pyroblast, Presence of Mind and most mage spells). `Player::AddSpellMod` sends it to
  his client (`SMSG_SET_PCT_SPELL_MODIFIER`), so his client casts them with no bar, the server's
  `m_casttime` is 0, and neither moving check applies. Nothing else he casts has those bits (his
  spellbook against Spell.dbc; the other mage-family spells with them are npc and test spells), nor
  does anything his Water Elemental (warlock family) or Mirror Images (no family) cast.
- **The carrier.** 45365 "Mod Crowd Damage Test", a mage-family test aura: passive (so never sent to
  a client and never saved), hidden, permanent, one `ADD_PCT_MODIFIER` effect on its caster, and
  given by nothing on the realm (no item, trainer, talent, glyph, item set, script or world database
  row). A `GlobalScript` `OnLoadSpellCustomAttr` hook rewrites that effect while the spells load (the
  op, -100 and the mask), whatever the switch says, so turning it on needs no restart.
  `InstantBoltsCarrierProblem` refuses a carrier that is not such an aura: then nothing is rewritten
  or applied, and startup logs `owner_instant_bolts_invalid spell= reason=`. In force, startup logs
  `owner_instant_bolts_carrier spell=45365 bolts=34` (the bolt ranks the modifier reaches).
- **Keeping it on him.** A pass like `Leeroy.OwnerAuras`' (every 2 s; sooner when it comes off him):
  while he can take his own auras (`OwnerAuraBlock`) and is a mage, the carrier goes on him
  (`AddAura`) when he lacks it. A passive aura survives death and teleports and is not saved, so it
  goes on again within about 2 s of each login; `.unaura` is undone the same way. Not a mage, it
  comes off (his client would read the mage bits as his own class's spells).
- **Only him.** An `OnAuraApply` hook (map threads) queues any other player that gets the carrier (a
  GM's `.aura` or `.learn`) and the next world tick takes it off (`reason=not_his`); one on a loading
  screen stays queued until it is back in the world, or logs out (the passive goes with it). Listed
  in `Leeroy.OwnerAuras` or `Leeroy.OwnerPetAuras`, 45365 is skipped (`reason=reserved`), so the two
  keepers never fight over it. A creature
  takes no spell modifier (`Player::AddSpellMod` only), so it never casts faster for it.
- **GCD and procs.** The GCD stays (1.5 s, hasted, at least 1 s), so a bolt every GCD, each with its
  full damage: the spell power coefficient is the spell's own (`BonusMultiplier`,
  `spell_bonus_data`), never taken from the cast time he gets. Hot Streak is
  Pyroblast's alone and untouched. Brain Freeze ("Fireball!", 57761) is still spent by his next
  Fireball or Frostfire Bolt, and its cost half (-100 % mana) still makes that bolt free. Presence
  of Mind: `Player::ApplySpellMod` skips a casting-time modifier once the cast time is already 0, but
  it visits a player's modifiers in an `unordered_set`, so with Presence of Mind up a bolt sometimes
  spends it and sometimes leaves it for his next spell with a cast time. That order is the core's
  and is not changed here: keep Presence of Mind for Pyroblast, Arcane Blast or Polymorph.
- **Logs.** `owner_instant_bolts on spell=45365` at each config load (`owner_instant_bolts off` when it
  goes off); `owner_instant_bolts_applied spell=`, `owner_instant_bolts_refused spell=` (`AddAura`
  gave nothing) and `owner_instant_bolts_removed spell= reason=off|not_mage|not_his guid=`, each at
  most once a minute.
- **Check in game.** `/run for _, id in ipairs({42833, 42842, 47610}) do print(id, select(7,
  GetSpellInfo(id))) end` prints a cast time of 0 for Fireball 16, Frostbolt 16 and Frostfire Bolt
  2 (`GetSpellInfo(133)` for rank 1 the same), their tooltips say Instant, and each casts while he
  runs.
- **The switch.** Read at each config load as the core reads a boolean (1/0, y/n, yes/no, on/off,
  true/false, any case), except that any other value is off rather than the default: `GetOption<bool>`
  would fall back to on, so the switch is read as text (`BoolSwitch`, pure `Lib/LeeroySwitch`) and
  logs `owner_instant_bolts_invalid reason=switch_not_boolean` once per load. Unset is on.
- **Reload and rollback.** `Leeroy.Owner.InstantBolts = 0` and `.reload config`: the next pass takes
  the carrier off him and the bolts have their cast times again. On a loading screen he is out of the
  world but still carries it (a passive aura survives a map change), so the passes go on every 2 s
  until one finds him in the world, or he logs out. `Leeroy.Enable = 0` stops the pass;
  a carrier already on stays until he logs out.

**Native rebuild required.**

# His instance map (`Leeroy.InstanceMap.Enable`)

The 3.3.5 client has no map for many dungeons and raids (Molten Core, Blackwing Lair, the Ahn'Qiraj
raids, Karazhan, ...). The `InstanceMapM` addon draws such an instance's floor from
the server's navmesh and needs to know where he is, which the client cannot tell it there; so
mod-leeroy sends the owner's character (`Leeroy.HumanGuid`) his own position and his group's
(`LeeroyInstanceMap.cpp`, a `PlayerScript` on `PLAYERHOOK_ON_UPDATE`; pure policy
`Lib/LeeroyInstanceMapPolicy`).

- **When.** While he is in the world on a map whose `Map::IsDungeon()` is true (dungeons and raids;
  never battlegrounds, arenas or the open world): at once on his first update on a map instance
  (entering, moving to another instance, logging in inside on a new connection), then every
  `Leeroy.InstanceMap.IntervalMs` (default 500, clamped to 200..5000). Uneven world ticks carry
  their remainder over; a long stall sends once, never a burst. Leaving the instance stops the feed,
  and entering again sends at once. A relog through character select keeps the connection (the
  `WorldSession`) and the feed's state, so back in the same instance the tick goes on and the first
  `P` waits for the running interval (one interval at most). Nobody else gets anything, and nothing
  is logged.
- **What** (the instance-map plan's Contract A). Addon whispers, `CHAT_MSG_WHISPER` + `LANG_ADDON`
  from him to himself, so his client fires `CHAT_MSG_ADDON("LIM1", body, "WHISPER", <his name>)`.
  Always `SMSG_MESSAGECHAT` with no chat tag, even though he is a GM (the GUID overload of
  `ChatHandler::BuildChatPacket`; the WorldObject one would send a GM's as `SMSG_GM_MESSAGECHAT`).
  The text is `LIM1\t<body>`, at most 254 bytes in all; numbers have one decimal place with `.`
  whatever the locale, rounded half away from zero, and anything that rounds to zero is `0.0`.
  - `P <tick> <mapId> <x> <y> <z>`: his position. `tick` is a uint32 that goes up by one per `P`
    (and wraps) for the whole connection, also across instances and across a relog through
    character select; a new connection starts it again at 1.
  - Right after each `P`, zero or more `G <tick> <entries>` with the same tick: `entries` are
    `;`-joined `<guidLow>,<x>,<y>,<dead>` (`dead` 0 or 1) for every other member of his group in
    the world on the very same `Map` object (the same instance), packed greedily into as many `G`
    messages as the 254-byte limit needs, an entry never split. No `G` when there is nobody.
    Members elsewhere are never read: his update runs on his map's thread, which owns only the
    players on that map.
  - Example: `LIM1\tP 17 409 1073.3 -488.8 -102.0`, then `LIM1\tG 17 77,1070.0,-490.0,0;78,1100.0,-500.0,1`.
- **The maps.** `modules/mod-leeroy/tools/instance_maps.py` (Python 3, standard library only) draws
  every instance the client has no map for:
  `python modules/mod-leeroy/tools/instance_maps.py --out <addon dir> [--maps 409,249] [--size 512] [--no-db] [--data <server Data dir>] [--conf <worldserver.conf>] [--install <addon source dir>]`.
  `--data` and `--conf` default to `F:/azerothcore/build/bin/RelWithDebInfo` (`Data/`,
  `configs/worldserver.conf`), both read only. It draws only the floor the instance uses: the
  navmesh polygons walkable within 150 yards (neighbour links, joined across tile borders) from a
  creature spawn or an entrance (`areatrigger_teleport` target), so the terrain copied around a
  dungeon, filler planes and roofs stay out. Floor apart by about 40 yards or more is a separate
  region (wing), but regions the addon could not tell apart (a smaller one's square over another's
  floor at a height that fits) are drawn as one. The spawns and the boss labels come from two
  read-only queries of the world database; `--no-db` (or a failed query) draws all floor with no
  labels, and each map's printed line says which, with its regions' sides in yards. It writes only
  `<out>/Maps/<mapId>-<region>.tga` and `<out>/MapData.lua`, and nothing it draws from game data
  belongs in this repository (`.gitignore` keeps both out of the addon's source folder).
  - **`MapData.lua`** (the instance-map plan's Contract B) sets one global, `InstanceMapMData`,
    keyed by map id: `[409] = { name = "Molten Core", regions = { { tex =
    "Interface\\AddOns\\InstanceMapM\\Maps\\409-1", minX = ..., maxX = ..., minY = ..., maxY = ...,
    minZ = ..., maxZ = ... }, ... }, bosses = { { name = "Lucifron", x = ..., y = ..., region = 1 },
    ... } }`. Regions are largest first; a boss's `region` indexes them. Each region's extent is
    square (`maxX - minX == maxY - minY`) and is the whole image, `minZ`..`maxZ` its floor's height
    range. The image is north (+X) up and east (-Y) right: `u = (maxY - y) / (maxY - minY)` and
    `v = (maxX - x) / (maxX - minX)`, with `(u, v) = (0, 0)` its top-left corner. `tex` names
    `Maps/<mapId>-<region>.tga` beside `MapData.lua` without the extension (32-bit uncompressed,
    square: `--size` pixels, at least 1024 when the floor spans over 600 yards; bottom-left origin).
- **The addon** (`modules/mod-leeroy/addon/InstanceMapM`: `InstanceMapM.toc`; `Core.lua`, pure,
  tested by `tests/test_core.lua` under `lua5.1` in CI; `InstanceMapM.lua`, the frames). It takes
  only `CHAT_MSG_ADDON` with prefix `LIM1`, distribution `WHISPER` and his own name as sender.
  - **M** inside a party or raid instance: when a `P` for a map `MapData.lua` has arrived in the
    last 5 seconds, M opens the floor plan instead of the world map (M again, Escape or the close
    button shuts it; with Atlas open, M closes Atlas). Otherwise as before: Atlas where the client
    has no map levels for the instance (`GetNumDungeonMapLevels() == 0`), else the normal world
    map. The client's world-map patch (`Data\enUS\patch-enUS-M.MPQ`, since 2026-11-28) gives
    Molten Core and the other classic instances map levels without a player position, so with the
    feed running the floor plan takes over there. The WotLK instances have no entry in
    `MapData.lua` and keep the normal world map.
  - **The frame** (540 x 560 at scale 1, draggable; position, scale and zoom kept in
    `InstanceMapMDB`; `/imm scale <0.5-2>`): the instance's name; the picture of the region (wing)
    he is in, the one whose extent holds him and whose z range fits (the smallest such extent when
    several do, else the nearest extent); his arrow, turned by `GetPlayerFacing()` every frame;
    his group as squares in their class colour (grey when dead, the name on mouse-over); skulls
    with the bosses' names; an Atlas button when Atlas is loaded; "position lost" once the last `P`
    is over 3 seconds old. A `P` for another map or region switches the picture and clears the
    dots; a loading screen forgets the position and closes the frame, so a previous instance's
    map or dots never show.
  - **Zoom.** The mouse wheel over the map steps 1x, 1.5x, 2x, 3x, 4x, centred on him and held
    inside the picture. The dots and skulls follow the same view and hide outside it; his arrow
    stays on the view's edge when he stands beyond the picture.
  - Bosses without a spawn row (summoned by a script, such as Ragnaros and Majordomo Executus in
    Molten Core) have no label in this version.
- **Install.** From the repository root:
  `python modules/mod-leeroy/tools/instance_maps.py --install modules/mod-leeroy/addon/InstanceMapM --out "<WoW>/Interface/AddOns/InstanceMapM"`
  (copies `InstanceMapM.toc`, `Core.lua` and `InstanceMapM.lua`, then draws the maps beside them),
  then restart WoW: a running client does not see new files. Without `MapData.lua` the addon
  behaves as before. Leave out `--maps` here: it draws only the maps it names and rewrites
  `MapData.lua` with only those, so every other instance loses its floor plan (M falls back to
  Atlas or the world map there, and their old pictures in `Maps/` go unused) until a run without
  it.
- **Rollback.** `Leeroy.InstanceMap.Enable = 0`, then `.reload config`: nothing more is sent
  (`Leeroy.Enable = 0` stops it too). The addon then has no position and M behaves as before:
  Atlas where the client has no map levels, else the normal world map.

**Native rebuild required.**

# The aura browser (client addon)

`modules/mod-leeroy/addon/AuraBrowser` is a client addon for a GM account (the owner's): a window
(`/auras`, the minimap button, or a key binding) that lists helpful auras, puts one on a unit with a
click and can keep it there. It needs no native code: it drives the core's own `.aura` and
`.unaura` (security 2) through the core's addon command channel (`AddonChannelCommandHandler`): the
addon whispers itself `AzerothCore	i<4-digit echo><command>` and the server answers on that
prefix with `a<echo>`, `m<echo><text>` lines, then `o<echo>` or `f<echo>`. Nothing shows in chat
and the mind never sees it (commands are consumed before any chat hook).

- **Tabs.** *Recommended* (`Picks.lua`, the mage list checked against this server's Spell.dbc on
  2026-11-30, with a note each), *Autocast* (every kept aura and its state), *Class buffs* and
  *Cooldowns* (below) and ten stat categories from `AuraData.lua`: damage, spell power, crit, haste,
  stats, mana, hit and penetration, survival, speed, ratings, strongest first. The search box
  searches all of them (name, summary, note, a class's name, or an exact spell id). Each row shows
  the duration and its notes: "arena" when arena entry keeps the aura, "used up" when charges or an
  absorb run out (casting, crits, the damage it soaks), "drawback" when one of its effects hurts
  (the summary's last part, such as Arcane Power's "+20% mana cost"). Its tooltip is the spell's
  own plus those facts. A name in green is on the unit a click would reach right now.
- **Class buffs and cooldowns.** Every class's and race's own auras, all ranks, his class first (in
  the class's colour; then the others by class): *Class buffs* has armors, shields and wards
  (Ice, Molten and Mage Armor, Fire and Frost Ward, Mana Shield, Ice Barrier, Power Word: Shield,
  Inner Fire, Fear Ward, Demon and Fel Armor, the shaman shields), blessings, seals, paladin auras,
  aspects, presences, Arcane Intellect and the like; *Cooldowns* has those with a cooldown of 45 s
  or more whose aura lasts at most 2 minutes or until used (Arcane Power, Icy Veins, Combustion,
  Presence of Mind, Bloodlust and Heroism, Power Infusion, Avenging Wrath, Innervate, Barkskin,
  Berserking, Blood Fury, ...). `.aura` applies only a spell's aura: no Sated, Forbearance or
  Weakened Soul, no cooldown, no reagent. The generator's rule (docstring of
  `tools/aura_catalog.py`): a non-passive spell a player casts from a class's or race's spell line
  (`SkillLineAbility.dbc`, `SkillRaceClassInfo.dbc`), not triggered by another spell, not
  channelled, whose effects are all auras on the caster or a friend, of no type that locks him out,
  changes his form, model or action bar (so no forms, stances, stealth or Shadow Dance), heals over
  time or hurts; summons (Mirror Image) are out.
- **Clicks.** Click: `.aura <id>`; right-click: `.unaura <id>` (and stops that aura's autocast on
  that unit); shift-click links it in chat. *Cast on Target* puts it on the target, or on him
  with no target; *Cast on Me* always means him: with something else targeted the click waits
  up to 60 s for the target to clear (repeat clicks replace it), because both commands act on the
  selection. The browser takes the first Esc, so clear the target by clicking the ground or a
  second Esc.
- **Autocast.** The Auto box keeps an aura on whoever a click would reach, and shows and changes only
  that recipient's autocast (the same aura can be kept on several units): him and his pet by role
  (a resummoned Water Elemental keeps them), anyone else by GUID. Every 0.25 s the addon reads the
  unit's auras (`UnitAura`, spell id) and re-sends `.aura` when the aura is gone or about to end:
  "Renew seconds early" (default 30), shortened to a fifth of a short aura's duration (at least
  1.5 s, never more than half); 0 means only once it is gone. A permanent aura is put back only when it is gone (death,
  arena entry, a dispel). It sends only while the server would act on that unit (the unit
  targeted, or him with nothing targeted) and otherwise shows "waiting". A passive aura is never
  sent to the client and logout drops it, so it is applied once and again after each loading
  screen, a pet resummon, or the unit leaving sight and coming back. An autocast pauses after 3 refusals in a row (the server's words in chat) or 5 accepted
  sends the aura never showed after; untick and tick it to retry. "Autocast on" pauses all of them (the boxes stay ticked).
  Unlike `Leeroy.OwnerAuras` this also works in battlegrounds and arenas, and only while he is
  online with the addon.
- **Uncheck all.** The bottom-bar button asks once, naming the count by recipient, then unticks every autocast on
  every recipient. It sends no `.unaura`, so auras already up stay and run out by themselves, and "Autocast on" is left
  as it is.
- **Used up.** An aura with charges or an absorb ("used up": Presence of Mind, Combustion, the wards
  and shields) is put back each time it is spent, at most once every 4 s (the retry spacing after
  every send), and never pauses as "never showed": the server accepting it counts as seen, because
  an instant cast or a hard hit can spend it before the client looks.
- **Only one of a kind.** Auras that cannot stay on one unit together (one mage armor, one shaman
  shield, seal, paladin aura, aspect or presence, two ranks of a buff, Arcane Intellect and
  Brilliance, one blessing from one caster, Dampen and Amplify Magic) would take each other off
  for ever. `AuraData.lua` names them (`ex` and `groups`: the spell specific from the spell's family
  flags, `spell_ranks` and the exclusive `spell_group` rules, as `Aura::CanStackWith` decides; `.aura`
  makes the unit its aura's caster, so per-caster rules count). Ticking Auto on one stops the
  older autocasts on that unit it clashes with (status line and chat say which and why; the row
  and Auto tooltips warn first). At login, saved autocasts that clash keep the newest (by tick
  time; older saves without one keep the higher spell id). Clashes the data does not know are
  caught as they happen: an aura leaving the unit early (more than 1 s before it would run out, so
  not an ordinary expiry) within 0.6 s of another arriving, 3 times in a minute, stops the older of
  two autocasts, or his autocast when the other aura is kept on by
  something else (`Leeroy.OwnerAuras`, a caster), with one chat line; untick and tick to retry.
- **Saved.** `AuraBrowserDB` (window, mode, lead, minimap) per account, `AuraBrowserCharDB.auto`
  (the autocasts) per character.
- **Install.** From the repository root:
  `python modules/mod-leeroy/tools/aura_catalog.py --install modules/mod-leeroy/addon/AuraBrowser --out "<WoW>/Interface/AddOns/AuraBrowser"`
  copies the addon's files and writes `AuraData.lua` (about 3,800 auras from the server's
  `Data/dbc/Spell.dbc`: every spell whose effects all apply helpful stat auras, without ones that
  end on moving, casting or the like, deduplicated by name and summary; the class buffs and
  cooldowns (about 340 and 76, from the skill DBCs); every pick; and the exclusivity groups). It
  reads `spell_ranks`, `spell_group` and `spell_group_stack_rules` from the world database (read
  only, credentials from `--conf`, default the live `worldserver.conf`, handed to `mysql` only);
  `--no-db`, or a failed query, groups a class spell's ranks by name and leaves the database's
  groups out (the last output line says which). It refuses `--out` set to the source folder: that
  file is game data and stays out of the repo. Then restart WoW on a first install, or `/reload`
  after an update (no file was added). Without `AuraData.lua` only *Recommended* and *Autocast*
  have rows.
- **Rollback.** Untick "Autocast on", or delete the addon folder. An aura already on stays until it
  ends or `.unaura`.

# Gear-up and the one-time regear

Playerbots' `autogear bis <ilvl>` destroys everything equipped and every weapon and armour
piece in the bags. It gears the empty bot at the cap, then puts on the BiS list of the nearest
tier at or below it. A tier's list holds items above it: 27 of the 204 entries of the 245 list
are 264-284. `PlayerbotFactory::AutoGear(bot, EPIC, ilvl, incremental)` picks the best item under
the cap for each slot and stores the replaced item in the bags. It keeps the old item when the
bags are full or nothing capped fits the slot. Incremental mode replaces an item only for a pick
scoring 1.2 times as much.

**Ordinary gear-up** (role change, under level, below average, theorycrafter; native whose hello
lists `regear`, `GearUpToCap`) never uses `autogear bis`. Its capped incremental `AutoGear`
fills empty slots and upgrades slots under the cap without destroying bag items. The separate
under-level step still calls `Randomize(true)` first, whose inventory reset can clear bag items;
that older behavior is outside the capped gear pass.
- Items already at or above the cap are protected before selection, including their enchants
  and gems. A two-handed main-hand candidate is refused while the offhand is protected, so the
  offhand stays equipped even with full bags. Compatible one-handers and unrelated slots can
  still upgrade. This needs playerbots patch `0015` and a native rebuild.
- Anything this gear-up put on above the cap is stripped, and the slot is refilled from the capped
  search with the same original protections (pure policies `GearUpSlotStep`, `GearUpProtectedSlots`).
- Nothing it equips is above its cap, and nothing the bot already holds at or above it is removed.
- Log `gear_up_member guid= ilvl= avg= stripped= returned= empty= kept=`.

**The regear** (`"regear": true`, ilvl 200-300) is the only gear-up that removes or destroys gear
above its cap (`RegearToCap`). It runs `autogear bis <cap>`, else the plain `AutoGear`, then:
- destroys weapons and armour above the cap in the backpack and four bags (never the bank, the
  mail or the guild bank);
- strips anything still equipped above the cap;
- refills emptied slots from the capped search;
- gives a slot that nothing capped can fill its old item back, never left empty, counted as `kept`.

Shirt and tabard are never touched. Only the cast's bots (pure policy `RegearRefusal`): the owner
(`owner:<guid>`), anyone outside the cast (`not_cast:<guid>`) or a character on a player's account
(`not_bot:<guid>`) refuses the whole command before anything moves. A regear while he is online is
refused `owner_online`, and his login mid-job ends it `owner_online`. Members log `regear_member`.
A member above level 80 is never regeared, since what she has won there is above any cap the regear
has: she is skipped with `above_80`, and the rest of the batch goes on. So is a member back at 80 who still
wears or carries weapons or armour above her level (`gear_above_level`): the regear would destroy them.

Fences, in every mode (`SkipFor`): each member is checked just before it is touched. It is skipped
for the body checks (grouped, battleground or queue, instance, teleport, dead, combat, flight,
trade), then for every Realm/training fence (`RealmModule::MutationReason`: a Realm lease, an
offline raid or dummy trial owning it, training cleanup, training journals, pending bot jobs, his
group). A held member is a skip in the job's terminal, never a refusal of the batch. **Native
rebuild required.**

The mind sends the regear once per value of `[guild] regear_to` (0 = never), meta
`guild:regear:<ilvl>`, only in gear-up's windows (he has been offline 10 minutes, no raid night or
offline raid).
- **Who and when.** The cast's members at level 80 at its start (145 live). Theorycrafters go to
  `theorycrafter_ilvl` when that is higher. Batches of 40, two minutes apart.
- **Landing.** A member lands when its average is within 20 under and 6 over its target; its
  `geared`/`tc_geared` flags are replaced.
- **Retries.** Skipped members wait 30 minutes. Three landings out of bounds (or failures) give a
  member up and clear its `geared` flag, so gear-up revisits it by its average. Members still
  pending three days after the start are given up and reported. Members who leave the cast or go
  past level 80 are dropped. With nobody eligible the regear is done at once.
- **Gear-up meanwhile.** It goes on for everyone the regear is not still holding.
- **Receipts.** Ordinary gear-ups take a floor of ilvl - 20 and no ceiling, since kept loot can lift
  the average. An older native keeps the old floors.
- **Restarts.** A hello from a restarted worldserver releases any gear-up batch the old process held.
- **Deadline.** A member still unavailable at the three-day deadline keeps its previous gear.
  Ordinary gear-up will not lower it later; a new `regear_to` value is needed to retry the regear.
- **Health.** The `regear` line shows members done of the total (a note), and FAILs a regear
  running over two days.
- **Logs.** `regear_started`, `regear_batch`, `regear_member`, `regear_out_of_bounds`,
  `regear_dropped`, `regear_gave_up reason=tries|deadline`, `regear_batch_done`,
  `regear_done ilvl= guids= avg= gave_up= dropped= kept=`.

# His group follows his level (`Leeroy.LevelFollow.*`)

While he is on a listed map past level 80, the guild members in his group are raised to his level, and
again whenever he levels up there. `Leeroy.LevelFollow.Enable` (default 1) and `Leeroy.LevelFollow.Maps`
(default `"960,645,643,725"`) apply on `.reload config`. Pure policy is `Lib/LeeroyLevelFollowPolicy.*` (unit tests
`TestLevelFollowPolicy.cpp`); the world-thread side is `Guild/LevelFollow.cpp`, once a second and at most
five members a pass. `TestLevelFollowAdapter.cpp` runs that file's rule, journal, restore and commands.

- **Who.** The cast only (level 80 and above, in his guild), in his group and in the same copy of the
  map. Never a random bot outside his guild, a rival, a character on a player's account or anyone a
  person plays.
- **What.** `Player::GiveLevel` to his level, up to the server's `MaxPlayerLevel`, then weapon and defence
  skills to the new level's maximum. Never lower, and nothing is re-rolled. `GiveLevel` fills health and
  mana, so it waits until she is alive, out of combat and not teleporting.
- **The upkeep is held off.** Playerbots answers a level-up by picking talents, purging consumables and
  equipping upgrades. Playerbots patch 0090 stops that past 80, and when a level is lowered. Without
  the patch a lifted member could lose what she won to the upkeep's own picks.
- **Journal.** Her level before the first lift goes into `leeroy_level_journal` (characters database, made on
  first use) and is read back before anything changes. Without that receipt nobody is lifted.
- **Putting levels back.** `.leeroy level list` and `.leeroy level restore <name|all>` (GM 2 and above, also in the
  console and over SOAP). A member still with him on a listed map is refused (`with_him`), as the rule
  would lift her again; so is one who is offline, dead, in combat or teleporting. Gear that needs the
  higher level stays on until her next login, when the core mails it to her. Her journal row goes in the same
  transaction as her save, so a crash in between keeps it.
- **Her talents on the way back.** A build that spent points past 80 (`maintenance` does) costs more than level 80
  has, and the core then takes every talent. A bot on a random-bot account gets playerbots' template for the tree
  she was in, so a tank stays a tank, but a build of her own is not rebuilt. One that still fits is left alone.
  Only the active spec is looked at.
- **Regear after a restore.** She keeps what she won past 80, and the regear skips her while she wears or carries it
  (`gear_above_level`). Once it is in the bank or the mail, the regear treats her as any level-80 member.
- **Elsewhere she keeps the level.** Offline Wrath raids take level-80 members first
  (`mind/leeroy_mind/guild/README.md`), the regear skips her, and the food top-up gives her what a level-80
  member gets. Member heroics still take level-80 members only.
- **Keep off.** Playerbots' `ResetBotLevel` and `LevelBrackets` change bots' levels by their own rules; with
  either on, a lifted member can lose hers. A reload warns about `ResetBotLevel.Enabled`, unless
  `ResetBotLevel.IgnoreGuildBotsWithRealPlayers` spares his guild.
- **Logs.** `level_follow_lifted guid= from= to= map=`, `level_follow_restored guid= from= to=`,
  `level_follow_talents guid= spec=` (the template she got back), `level_follow_conflict key=`,
  `level_follow_unrecorded guid= from= to=`, `level_follow_journal_unreadable`,
  `level_follow_refused guid= level=` (another module's hook refused it, and no record is kept; asked again after a reload),
  `level_follow_invalid reason=switch_not_boolean` (`Enable` holds no boolean: off).

# The raid lead (his orders to his own group)

`Leeroy.RaidLead.Enable` (default 1, reloadable with `.reload config`) is the native half of the
mind's `[raidlead]` (`mind/leeroy_mind/raidlead/README.md`). Pure policy is
`Lib/LeeroyRaidLeadPolicy.*` (unit tests `TestRaidLeadPolicy.cpp`); the world-thread side is
`Guild/RaidLead.cpp`. Hello lists `features: [..., "raidlead"]` so the mind knows the build has it.
With the key at 0 every raid lead action is refused `raidlead_off` (Bloodlust included) and every
hold is lifted at once; only `lift` (undoing a hold) still runs. **No raid assistant flag is ever
set**, and the leader flag is never touched.

- **`bot_do` action `"order"`**, param one of the fixed list `kRaidOrders`: `follow`, `come_back`,
  `stay`, `stack` (`target_guid` a member of his group, or 0 for him), `spread`, `run_out`,
  `back_off`, `hold`, `attack`, `kill_skull`, `taunt`, `lust`, `release`, and the mind's own
  `lift`. Anything else fails the parser (`bad field: param`); co/nc strategy strings keep their own
  signed whitelist. Each order is built from existing playerbots strategies, values and actions:
  the strategy strings of playerbots' Follow and Stay chat shortcuts (without their whisper), its
  `stay`/`return` positions (at the bot, at him or at the named member), the `rti` value `skull`,
  its `attack my target` action (a bot already on his target, or out of sight of it, counts as
  done), each class's taunt (`taunt`, `hand of reckoning`, `dark command`, `growl`) on his hostile
  selection unless that tank already holds it (`has_aggro`), the faction's `bloodlust`/`heroism`
  on itself, and for `release` the repop GroupRezJob uses (the one order, with `lift`, for a dead
  bot; `alive`/`released` otherwise). The job's terminal lists the bots it changed in `guids` and
  the rest in `skipped` with the reason; every "+x"/"-x" of an order is checked afterwards.
- **Only `hold` adds `passive`, and never on a tank or healer** (`PlayerbotAI::IsTank`/`IsHeal` by
  spec: `not_damage`). `spread` and `run_out` are one playerbots `move from group` of 10 and 30
  yards (a bot already that far from everyone is done); `back_off` is one move to just behind him.
  None leaves the passive `move from group` strategy behind. A hold is recorded on the world
  thread and lifted (`raidlead_hold_lifted guid=`) when his group's fight starts or ends after it,
  after 30 seconds (`kRaidHoldMs`), when the bot leaves his group, or when the switch is off; a
  later stay, stack, follow, come back, attack, kill skull or lift order clears it too. A bot out
  of the world (between maps, or logged out: playerbots keeps its strategies) keeps its record
  until it is back, then is lifted: a hold is never dropped unlifted.
- **Fences at the mutation boundary** (TickBotCommands, after the ack): he is online and leads a
  group that is no battleground or battlefield group, the bot is in that group and on his map
  (`not_leader`, `not_in_group`, `elsewhere`), no Realm lease on it or its group
  (`busy:realm_owner`), and `NativeOwnershipReason` (offline raid, dummy trial, training cleanup,
  journals, pending bot jobs: `busy:training_*`). `lift` is cleanup and is fenced by Realm leases
  only. A bot an order needs as his own gets him as master, as RaidHabits does.
- **`raid_lead`** `{action: "mark", guid, icon}` puts a raid icon (kRtiIcons, skull is 7) on his
  hostile selection, set server-side by `guid` (the lead he named, or him), who must be in his
  group (`not_in_group`, `no_target`). `{action: "probe"}` answers whether the switch is on.
  `{action: "sync"}` also publishes his group as a `group` event (nothing while he is in a
  battleground's raid), so the mind knows his group without waiting for a change. The ack is the
  result; the mind's `guid: 0` and `icon: ""` mean none. The ready check stays the existing
  `raid_control ready_check` with him as `leader_guid`.

Logs carry ids, guids and codes only. **Native rebuild required** (`ac-release.sh --native`).
## Members' heroic parties

`Leeroy.MemberDungeon.Enable = 1` enables the guild party runner after `.reload config`. It defaults to 1. The separate `Leeroy.Strings.Enable` key controls the owner's in-game strings. The mind's `[life] dungeons` switch admits a party after members agree on Discord. Halls of Lightning heroic uses normal entry and a dedicated DungeonClear test driver. The party tank leads. The native receipt records the original start, party, copy and return evidence in the characters database. Deploy the native module and mind together with `ac-release.sh --native`.

Receipt reads, schema creation and checkpoint transactions run through the asynchronous Characters
database pool. A start's positive acknowledgement waits for its first durable receipt before changing any member;
each later checkpoint waits for an independent exact-ID/revision/payload readback. A slow or failed
read keeps that transition pending while the world thread continues. Partial party construction
resumes at its saved member index. Recovery polls at most four receipts per pass, retaining every
unresolved receipt and each member's verified handback; it never rewrites the first terminal event.
An initial failed insert receives a negative acknowledgement only after its absence is verified.
Pending status queries remain unproven, never `unknown_dungeon`. Repeated original starts do not
consume the prepared owner token twice. Deferred replies keep their originating bridge connection
serial; a disconnect before admission leaves untouched bodies for normal exact-ID reconciliation.
Database waits still count toward job/setup deadlines: a late verified start may immediately enter
teardown rather than begin grouping after its deadline.
Cancellation, admitted owner requests, deadlines and configuration shutdown remain live during pending receipt
I/O. They stop an independently proved DungeonClear run immediately; group changes and returns
still wait for persistence. Recovery publishes terminal and return transitions after asynchronous
verification, including the settled receipt's final event before dropping it from recovery.
Logging in alone still leaves an accepted member heroic active.

An unavailable initial store read refuses new heroic admission and retries. It does not claim the
entire cast: known outstanding, unreadable or unverified receipts still fence their own rosters
(an unreadable receipt without a recoverable roster remains conservative). Offline returns use a
0.01 coordinate tolerance for MySQL FLOAT round trips, while still requiring the same offline,
groupless character, map, instance, difficulty, flags and exact receipt revision. The character return
and its handback proof share one guarded transaction. No migration or configuration change is needed;
this follow-up requires a native rebuild before enabling member heroics.
Restart recovery still retains a partial party whose identity cannot be proved: a reused numeric
group ID, leader and roster subset do not authorize disband. Live cancellation can instead restore
each independently owned member through the existing handback path.

Heroic receipt and Realm mail transactions require the updated core database handling from
`c8bd1f28c20c72560fa5014eda3b0aa7c3d63dec` (`fix(Core/Database): Restart lost transactions`,
upstream #28020). Check that this commit is an ancestor of the core revision used for the native
build. The core retries connection losses before COMMIT, but treats a lost COMMIT acknowledgement
as an unknown outcome. These module transactions must leave COMMIT to the core: a raw COMMIT
inside the statement batch would look like a retryable query and could replay an already-committed
character, inventory or mail snapshot.

Independent persisted readback remains the proof of completion, including when the transaction
callback reports failure. Realm mail accepts only the existing exact mail, attachment, source and
money evidence; failed, absent or mismatched readback remains unknown without another transfer.
This compatibility fix needs a native rebuild before enabling member heroics or Realm mail;
it adds no migration or setting and does not enable either feature.

# Ground hazards in the owner's group

Stock playerbots adds its `avoid aoe` strategy to the combat engine only (`AutoAvoidAoe` with a game-client
master). Between pulls the non-combat engine runs, including while a bot takes damage from a hazard it never
attacked, and `follow` walks it to its formation spot beside him, through and into fire or poison. Stock
`avoid aoe` is also reactive (a dynamic object's area only once its aura is on the bot; a trap or trigger npc
only when its centre is within 15 yards) and ignores anything above `Playerbots.MaxAoeAvoidRadius` (15).

`Leeroy.Hazards.Enable` (default 1, `.reload config`) changes that for the cast bots of his group only
(`HazardJob`, pure policy `LeeroyHazardPolicy`). A member qualifies while it is a cast bot (not a self-bot),
in his group (not a battleground or battlefield group) with him as its master; a Realm lease, offline raid,
training state or pending bot command leaves the body to its owner (nothing added or removed).

- **Out of combat too.** Every 500 ms the world tick adds `avoid aoe` to a qualifying member's non-combat engine
  where it is absent, and so does `RaidHabits` right after its strategy reset (the owner's `add5/10/25/40`, a
  raid night he leads). The journal holds only additions this job made, per body, AI and session: a strategy
  someone else added is never removed, a reset that dropped ours is forgotten and re-added while the member
  still qualifies (`hazard_avoid_readded`, the first and every 50th), and a member who stops qualifying (left
  his group, another master, key off) loses only ours (`hazard_avoid_off guid= reason=`). A logout forgets it;
  a member between maps is decided when it lands.
- **Zones** (needs the local playerbots patch `0011`, `PlayerbotHazardFilter`, and `0069` for an exit that holds
  against other modules' movers; without `0011` the start log says the filter is unavailable and only the
  non-combat strategy works). Each pass scans 70 yards around him and around
  any member farther than 15 yards from him for the three kinds stock knows, measured as stock measures them:
  a hostile persistent area dealing damage (`DynamicObject` radius; dummy marker areas are left to stock's
  reactive case), a damaging trap that a player can see (half its diameter), and an unselectable hostile trigger
  npc whose periodic aura triggers a damage spell (that spell's radius plus the npc's own reach, as stock's edge
  to edge distance counts it). Each counts up to `Playerbots.MaxAoeAvoidRadius`, never one on
  `Playerbots.AoeAvoidSpellWhitelist`, plus the allow-list below, which matches a spell's difficulty versions
  (and, for a trigger npc, the spell its aura's first difficulty version triggers) as well as the listed id.
  A fourth kind stock never sees: an add (a selectable, attackable unit) whose own periodic aura triggers an
  allow-listed damage spell (`HeldAuraHazard`; today the Living Inferno's Blazing Aura, 75886/75887, heroic 25-man
  Halion), that spell's radius plus the add's reach, up to 35 yards. A tank holds such an add in its fire, so its
  zone concerns everyone but bots playerbots reads as tanks (`held`). A fifth: an allow-listed npc that goes off
  when a player comes near (`ProximityHazardFor`, by creature entry, below), its trigger distance or its blast's
  radius (this difficulty's version of the spell) when larger; nobody holds one, so tanks keep out too. Such npcs
  walk, so each pass places the zone where the npc is and, while its spline runs, stretches it a second ahead
  toward its next path point (`HazardLeadZone`: the circle round both). Each zone keeps its object's phase mask and
  a body meets only the zones of its own phases (Halion's two realms share the room; `HazardApplies`), where the
  scan used to keep only what the owner's phase saw. Map threads read that snapshot; its version changes only
  when the zones do, so answers are reused between passes.
- **Follow spots and detours.** `FollowAction` lets the filter move a formation spot that lies within a zone's
  radius plus the bot's reach plus 1.5 yards to the nearest spot clear of every zone (straight out first, then
  rings of 2 yards up to 40 yards, ties toward the bot), checked against the navmesh. While the straight walk
  from the bot to that spot (moved or not) would cross a zone, follow walks to a waypoint round it instead: on a
  ring 1 yard beyond the clearance, the shorter way round first, as far round as a clear straight line reaches
  (at most 90 degrees a step), beyond the distance at which follow stops (its follow distance past the bot's reach, plus half a yard; at least 2.5), navmesh-checked
  and kept until the bot is near it. A bot behind a hazard he walked through goes round it. With no way round
  that makes progress (a second hazard shutting both ways), or once six waypoints in a row gain less than a
  yard on the goal (a pocket between hazards, where greedy steps would circle), it walks straight as stock until
  his spot moves 3 yards.
- **Moving npcs** (2026-11-24). A zone that moves is never a pocket: while the first zone across the straight way
  moves (`HazardFirstCrossingMoves`) the detour never gives up, and with no way round it the bot waits for the way
  to clear, but only where it may stand: no moving npc comes within its own radius, the bot's reach and 1.5 yards in
  the next 2 s (`HazardStandClear`); else it steps aside, up to 10 yards, to the nearest such spot, rather than
  leave a bot waiting in a slime's way to the exit. While a moving zone lies within 20 yards, follow walks short
  legs (`HazardMovingLeg`): playerbots commits a bot to the leg it sets out on for that leg's walk time, up to
  `Playerbots.MaxWaitForMove` (5 s, 35 yards at run speed), so a short leg makes it plan again from each fresh pass.
  A leg is 4 yards, or longer to lie beyond where follow stops: the bot's own formation distance from its edge
  (`FollowStop`; playerbots' default chaos formation widens `Playerbots.FollowDistance` by up to 3.5 yards every
  3 s), and so is a detour step; a nearer spot made follow judge itself done, and the bot stood still beside the
  lanes. Across a lane a leg runs on to the first spot where the bot may stand, so it crosses in one walk instead of
  stopping in a slime's path. A walk (a leg, a detour step, a crossing) is judged as both move
  (`HazardSegmentClear`): the bot at run speed to its end and standing there a second, the npc on its way from a
  pass up to 500 ms old; it is not clear when they come within the npc's own radius plus the bot's reach, so
  stepping into a slime's way is refused and passing behind it is not. Map threads take only the bots of the master
  whose group the last pass made aware (before, `Leeroy.HumanGuid`'s, which left the dojo's synthetic leader's bot
  without zones).
- **Exits.** `avoid aoe` (after its three stock cases, in combat as well) walks a bot standing in a zone to the
  nearest clear spot and keeps that exit while it stays clear. Out of combat the exit ranks by the follow goal:
  one from which the goal is in plain view (his side) beats a nearer one unless the nearer saves more than 4
  yards, so a bot just inside the near edge steps back and goes round, and one past the middle finishes the
  crossing. In combat, ties go toward him. An exit never loops with a lower-relevance mover (follow, or
  dungeon-clear's `.dc on` route at relevance 15-57) that walks the bot back into the same hazard: entries are
  counted per hazard, into a hazard the bot did not stand in at its last answer (an exit planned again inside the
  same hazards counts nothing; a bot walked from one overlapping hazard into the other counts each) and never into
  a moving npc's zone, which walked onto the bot (`NoteHazardZoneEntry`; it is always stepped out of), and a
  hazard's third entry within 20 seconds yields it to the bot's own movers for 20
  seconds; a bot standing only in yielded hazards is let through, overlapping ones included
  (`hazard_exit_yield guid= zones=`). A moving npc coming onto its spot overrides that yield for its escape only
  (`HazardExitPlanFor`, EscapeOnly: no exit from the yielded hazards, whose entries still count and whose yield holds
  for the answers after), so a yielded bot is not left in a slime's way.
- **The exit guards against moving npcs, whoever moves the bot** (2026-12-05). In a dungeon-clear run follow never
  runs (dungeon-clear zeroes playerbots' `FollowAction` for every member of an active run and holds, rests, rezzes and
  glides the group itself), so the follow rules above never reached his bots: dungeon-clear parked them where the
  Living Poison lanes end and each slime walked onto them, its 5-yard blast catching several (28 hits, 9 deaths
  between 04:52 and 05:00, 23 of the hits in the last minute). So the exit also answers when a moving npc will come
  onto the bot's spot, within its own radius, the bot's reach and 1.5 yards in the next 2 s, and the walk another
  mover has the bot on does not reach a spot to wait on first (`HazardMovingThreat`; the bot's own movement's end,
  unless it is the exit's own walk). Near a moving npc, in its zone or so threatened, it escapes as the step aside
  does (`HazardEscapeSpots`): rings of 2 yards out to 10, to a spot no npc comes near for the rest of its walk, by a
  walk that crosses no zone it is not in and never comes nearer a moving npc than its radius plus the bot's reach (or,
  a bot already that near, than it is now), not "straight out" down a lane ahead of the slime; navmesh-checked by the
  same test, 12 candidates, and when walls clip every one of the strict ones, the other tier; the escape under way is
  kept while its spot stays one to wait on and the rest of the walk keeps out of the npc's own radius and crosses no
  zone that stays. Only a bot standing in a zone with no escape at all falls back to the exit as before. A Living
  Poison at its lane's end (it stands there until it despawns) stays a mover (`ProximityHazardRule::walks`,
  `HazardHaltedZone`): never yielded, no spot near it one to wait on. The local playerbots patch 0069 keeps the exit's
  tick while the bot walks to the spot the exit last set out for (dungeon-clear's follow-tank, relevance 25, otherwise
  replaced the walk 0.1 s in); while the exit's own move is the last one recorded, its wait and duplicate are cleared
  and it sets out, for a fresh answer during its walk or after a mover that records none (a module's point move, a
  follow, a glide) took the bot elsewhere; another mover's recorded walk, at any priority, leaves the tick to the
  other actions as before (and a combat or forced walk is not replaced until its own wait ends); and while a cast
  holds the bot where it stands (`Unit::IsMovementPreventedByCasting`) it sends no move at all. A bot cannot move
  while it casts: playerbots waits a cast-time spell out, and a channel without the action-allowed attribute holds the
  bot where it stands (the core's point move stalls until it ends). Each pass (`HazardInterruptCast`;
  `RequestSpellInterrupt`; `interrupt_members=`) interrupts a cast-time spell that would still run when a moving npc
  arrives, less the escape it then needs, unless the exit found no way out from where the bot stands, an answer that was
  fresh (2 s) when the cast began (`HazardExitStateForCast`: a casting bot asks the exit nothing, so it stands for the
  whole cast; lapsing mid-cast, it let a 10 s rez be cut every 2 s for nothing); and a channel only when the exit would
  move the bot now (a moving npc within the guard's 2 s and an exit spot for it), so a long channel is not cut seconds
  early; a channel the bot may move in is left alone; the request ends any hold on the bot's AI, so it is taken at once.
  The exit runs in the bot's own AI update, which an action can hold for seconds: playerbots' food cheat sits a bot down
  to eat and drink for up to 20 s, dungeon-clear's Smart Rest sits the whole party down where it stopped, and an item
  used on an item (a warlock's spellstone) holds it for the cast. Each pass (`HazardWakeHeld`) ends the hold of a member
  the exit would move now (a moving npc comes onto its spot within the guard's 2 s and its own walk, if any, does not
  take it off first, judged on every zone that concerns it, moving or not, as the exit and group rez's walk-in release
  judge it: `HazardThreatenedFor`), unless the exit found no way out from where it stands in the last 2 s
  (`HazardExitStateAt`: a held bot asks the exit nothing, so an older answer would stand for its whole hold while a
  later slime may leave it a way); it then stands up, steps aside and sits down again off the lane. Between two of its
  updates a free bot's AI waits too (playerbots' react delay, 0.1 s plus up to 0.2 s per bot), so a pass brings nearly
  every threatened member's next update forward, which is harmless; `wake_members=` counts only a member whose real hold
  a pass ended (`HazardWakeCounts`): seated (the food cheat's sit or a meal; not a bot that sits only because its master
  sits, which playerbots does each update with no hold), a cast-time spell whose interrupt the pass also requested (a
  woken caster's next update just waits its cast out; such a member is in `interrupt_members=` too; a channel never
  holds the AI), or held at least playerbots' MaxWaitForMove (5 s, the only hold length playerbots shows; a shorter
  walk's wait is woken but not counted). The dojo gate (#583,
  2026-12-10) showed the hole: in the rest case every member sat in the lane, its AI held for the whole wait, and the
  exit never ran; in a crossing a warlock parked in a lane applied its spellstone, held for the cast, and the slime it
  set off caught three members that had stepped aside (`Hazard_ADungeonClearSmartRestInALaneSetsNoSlimeOff`, the ring
  latched on its slots in each lane, 120 runs: nothing waking a held member 347 slimes set off, 2012 members caught;
  woken, 0, the party within 12 yards of its park 99.9% of the time). Group rez does not begin a rez where a walking
  npc's blast reaches the caster before the cast and 1 s after it end (`HazardBlastComes`: the caster stands still all
  that time, and anyone setting a slime off near it catches it): Living Poison's Explode, 5 yards (`burst` 28433), plus
  the caster's reach, not the 1.5-yard trigger the step aside keeps (dojo 065000 began a 10 s rez 4.5 yards off a
  slime's walk); a walker with no burst spell counts its zone plus the margin. It is judged on a scan round the caster
  at that moment (`HazardBlastersNear`, once a rezzer a pass), not the last pass: dojo 072354 began a 10 s Redemption
  2.5 yards off the middle lane on a pass that missed the slime spawned 0.08 s before the cast. Nor does it begin one
  where the caster stands in a lane band (below; `HazardRezStartRefused`): the scan sees only the slimes there now, and
  the next one spawning at the head of a stretch now empty behind it would pass it within its blast. That rezzer walks
  on (`group_rez_blocked reason=hazard`) to the nearest spot it may cast from (`group_rez_spot guid= body= yards=`, once
  a rezzer and body): within the spell's range of the body less 2 yards, in sight of it, reached by the navmesh, and out
  of every lane band; the job tries the nearest in each of 8 sectors round the body, so a wall or pillar at the nearest
  exit leaves the other side of the lane, and keeps the spot it walks to while it stays in range, out of the bands and
  in sight (`HazardRezSpotHolds`), searching again only when it does not (`HazardLaneBands`, `HazardRezSpots`: each
  slime the scan sees marks its lane, the line through where it is and where it walks to, carried 40 yards back toward
  its head, 6.5 yards wide, so the spot stays clear of the slimes that spawn after the scan too; only lane walkers, a
  rule's `walks`, mark lanes: Yogg-Saron's circling Ominous Clouds mark none and are judged by their blast alone, with
  no spot search); to the body only when there is no such spot. Round 5 walked it to the body: the step aside left it
  4.5-6 yards off the line, still in the band, follow took it back, and with dungeon-clear off the body was never raised
  (`Hazard_AGroupRezInTheHallWithDungeonClearOffRaisesTheBody`: he stands by a member dead on a lane, his two rezzers
  following him, 90 runs: round 5 raised 0 in 60 s; walked to a spot, 90, the slowest 12 s, no cast within 6.5 yards of
  a lane's walk, no slime set off). The walk-in is on no approach clock, so a passing slime never benches it as
  unreachable (with no path, it waits and casts once its spot is clear), and a walker whose AI the walk-in holds is let
  go, every world tick, the moment a moving npc threatens it (`HazardThreatenedFor`), for the exit to step it aside;
  left free near a lane regardless (round 1), follow took the walk back each tick and the rezzer never came into range.
  A replay of the dungeon-clear
  rest (`Hazard_ADungeonClearRestInTheHallSetsNoSlimeOff`: the tank parked in each lane, six members round it, a
  rezzer and a member raised on a body in the lane, 120 runs): as released 747 slimes set off, 5061 members caught;
  the guard alone 759; 0069 alone 0 (with its own wait cleared, the exit as released also clears this open floor; the
  hall's walls and the casts are the guard's); both 0, the party within 12 yards of its park 97% of the time. With the
  rezzer's 10 s rez cast modelled: as released 710 set off, 4764 caught; guard and 0069 without the cast rules 6 and
  19 (the rezzer frozen in a lane); all 0, the body raised within the 30 s in 106 of 120 runs. With a ring member
  channelling an 8 s Blizzard wherever it stands: never cut, 38 set off (the channeller frozen in a lane); cut at its
  remaining time plus 1 s, 0 and 1287 s channelled; cut only when it must move, 0 and 1475 s. A rezzer walked in from
  out of range (`Hazard_AGroupRezWalkInNearALaneStillComesIntoRange`, 80 runs): round 1's rule rezzed 0, holding it
  and letting it go on a threat 80, nothing set off. The dojo's hall crossing replay with the guard still sets none
  off and stalls no crossing. Moving npcs elsewhere (Yogg-Saron's Ominous Clouds) now move bots out of their way
  before they arrive, too.
- Logs once a minute while it acts: `hazards_minute aware= zones= spot_members= detour_members= exit_members=
  escape_members= interrupt_members= wake_members= offline=` (escapes from moving npcs; casts they would have outlasted;
  members whose real hold a pass ended: seated while its master is not, an interrupted cast, or held 5 s or more;
  `offline=` is the running offline raid's fighters in its instance, whom the tick does not cover yet).
- Living Poison emits `living_poison_minute map=533 instance= window_ms= hit_events= bot_samples= hazard_samples=
  all_hit_events= offline_members=`. `hit_events` and the samples are for the hazard-aware bots of the owner's group,
  including zero-hit windows with observed poison. `all_hit_events` counts every player hit in that instance, aware
  or not (the owner and offline raid members included), so an instance where only uncovered players are hit gets its
  own line with `bot_samples=0`. `offline_members` is how many of the running offline raid's fighters are in that
  instance at the minute's end (0 elsewhere, and in the shutdown flush). Counts come
  from positive native damage events by creature 16027, before final health application; they are not damage
  totals or proof of a lethal hit. Fully absorbed/immune events and god-mode actors do not count. Exposure is
  sampled by the existing 500 ms hazard scan; a zero without exposure does not prove a safe crossing. Counters
  drain every 60 seconds of world time and at shutdown, with the actual interval recorded. At most 64 instance
  windows are retained; `living_poison_overflow ... unrecorded_updates=` makes any loss explicit.
  Near moving hazards, at most six navmesh raycasts check candidate legs/step-aside spots per answer, with
  dynamic collision checks and no incomplete/direct-path fallback. If none is reachable, the filter returns
  the current position instead of an unchecked follow goal. `living_poison_routes` reports attempted routes,
  path/endpoint/collision refusals, exhausted candidate budgets and requested waits for the same instance
  window; these are planning decisions, not proof the bot stopped or avoided damage. Endpoint diagnostics
  retain the maximum height discrepancy in millimetres and rejected path-type flags. Hazard geometry is
  evaluated outside the shared memo and snapshot locks.

**Larger hazards (measured, 2026-11-14).** From the live `Spell.dbc`/`SpellRadius.dbc` and the core's raid
scripts and world SQL for Naxxramas, Ulduar, Trial of the Crusader, Icecrown Citadel, the Obsidian Sanctum, the
Eye of Eternity and the Vault of Archavon, the ground-effect damage spells with a radius above 15 and up to 35:

| Spell (aura -> damage) | Where | Radius | Decision |
|---|---|---|---|
| 28158/54362 -> 28241/54363 Poison | Naxx, Grobbulus's cloud (10/25) | 30 (script hits within the cloud's reach, 2 -> 17 over 60 s) | **allowed**, radius = the cloud's combat reach |
| 69788 -> 69789 Ooze Flood (71215, 71587, 71588) | ICC, Rotface's flooded corner | 25 | **allowed** (see below) |
| 57428 -> 57429 Static Field | EoE, Malygos phase 3 | 30 | no: the raid rides drakes |
| 70460 -> 70461 Coldflame Trap | ICC, jets after Saurfang | 25 (cone target) | no: a jet line, not a circle |
| 62016 -> 62017 Lightning Shock | Ulduar, Thorim's charged pillar | 35 | no: arena mechanic |
| 62393 -> 62392 Lightning Destruction | Ulduar, Thorim's gauntlet orb | 35 | no: an orb sweeping a corridor |
| 29350 -> 30122 Plague Cloud, 61887/61869 Tendrils/Overload, 62546 Scorch, 64167 Lunatic Gaze, 65084 Self Destruct | Heigan, Brundir, Ignis, Yogg-Saron, a mob | 18-30 | no: on a selectable boss or mob, not a ground hazard |

**Burning adds (Ruby Sanctum, 2026-11-20).** The Living Inferno (40681) that each heroic 25-man meteor wakes
carries Blazing Aura (75885, also its creature addon aura), triggering 75886 every 2 s (75887 on 25-man), 15
yards round it; the boss tank holds it beside Halion, where his melee stand. Stock's trigger npc case and this
scan's skip it (it is selectable), so it is allow-listed as a held hazard: 15 yards plus its reach, never for a
tank. Halion's meteor crater (40029, 74713 -> 74712) and the flames its script spreads (40041-40044, 40055,
74718 -> 74717), Combustion (40001) and Consumption (40135) are unselectable trigger npcs within 15 yards and
were measured already.

**Npcs that go off when a player comes near (2026-11-21).** In Naxxramas the owner's bots walked straight into
the Living Poison of the Construct Quarter's hall (`hazards_minute ... zones=0`): an unselectable npc with no
aura, so none of the four kinds saw it. From the core's scripts, the live `Spell.dbc`/`SpellRadius.dbc` with the
core's `SpellInfoCorrections` and the world database (`creature_template`, its addon auras and SmartAI rows):

| Npc | Where | Script: what sets it off | Then | Zone |
|---|---|---|---|---|
| 16027 Living Poison | Naxx, Construct Quarter hall | `npc_living_poison`: `SelectNearestTarget(1.5)`, a player's centre within 1.5 yards; it walks one of three lanes (`LivingPoisonDataList`, one every 5 s each, 2.5 yards a second, gone after ~15 s) | Explode 28433, 5 yards (radius index 8), ~30k nature, and it dies | **1.5**: the trigger, not the blast: 5 yards round slimes 12.5 yards apart would shut every lane, and a bot that sets none off is caught in none of its own; a rez caster, which cannot move, keeps out of the blast (`burst`) |
| 34362 Proximity Mine | Ulduar, Mimiron phase 1 (ten from the Leviathan Mk II at a time) | `npc_ulduar_proximity_mine`: a player within 1.9 yards (`SelectTargetFromPlayerList`), checked every 500 ms; else it goes off after 35 s | Mine Explosion 66351 (63009 on 25-man), 3 yards (index 15) | **3**, the blast |
| 33292 Ominous Cloud | Ulduar, Yogg-Saron phase 1 | `boss_yoggsaron_cloud`: drifts in circles round the room (`MoveCirclePath`); every 500 ms a player within 6 yards of its edge (`SelectNearbyTarget(6)`) | Summon Guardian of Yogg-Saron 63031 | **6 + its reach** |
| 39137 Shadow Trap | ICC, the Lich King phase 1 | its periodic aura 73525 casts the searcher 74282 every 500 ms, 3 yards by the core's correction | 73529, 10 yards of damage (index 13) and a knockback (10 yards by correction) | **10**, the blast; playerbots' own Lich King strategy also keeps 12 yards |

A replay of the hall from `LivingPoisonDataList` (`Hazard_AFollowerCrossesTheLivingPoisonLanesWithoutSettingOneOff`:
a follower at run speed across all three lanes, 120 starts over every phase of the waves, the zones 500 ms old)
reaches the far side every time and never comes within 3 yards of a slime; walking straight sets one off in 57.
Its first run counted each re-planned exit as an entry (the job counted whenever its exit memo was not reusable),
so a slime walking onto a bot yielded the bot to follow within a second; hence the per-hazard entry rule above.
`Hazard_TheDojoHallCrossingSetsNoSlimeOff` replays the dojo's crossing (below) with legs committed as playerbots
commits them, a turn of the bot's AI every 0.1 s and both formations, over 200 phases of the waves: no slime goes
off and no crossing stalls; #424's rules alone set off 5, stock 954. A slime that appears on a bot standing at its
pipe (a lane's start) is not foreseen. While such an npc is within the scan the zones change every pass, so follow
spots and detours are worked out again every 500 ms (as when an area appears or ends).

**The dojo's crossing (#452, 2026-11-24).** The isolated raid dojo walks a stock bot after a held leader across the
hall for 70 s. As first measured it set off 3-6 slimes a run: the filter took only `Leeroy.HumanGuid`'s bots
(the dojo leaves it 0), so the bot walked straight. Given its zones (#424 as released) it still set off 2-5 a run:
long legs walked blind and crossings given up as pockets. With the rules above every crossing out of combat was
clean, but 7 of 24 runs still set off 2-4: a Sludge Belcher patrol pulls the leader into combat about 55 s in, and
the bot's combat engine, built under a bot master, had no `avoid aoe`, so no exit ran while it stood on lane 1.
Given it, as playerbots gives it under a game client master: 0 in 14 runs (43 crossings, two full gate runs among
them), nearest 1.7 yards; the stock control set off one in 9 of 10. The filter serves bots whose master is the
owner, a game client, whose AI takes a turn every 0.1 s; under a bot master playerbots waits 1-3 s between turns
out of combat (`GetReactDelay`), which no bot of his group meets, so the dojo holds its leader as a self-bot (its
own master) between teleports to measure that cadence.

Looked at and left out: Fallout Slime (16290, Grobbulus) and Sewage Slime (16375, Construct Quarter trash) carry
Disease Cloud (28156 -> 28153, 15 yards) and Embalming Slime (16024) casts Embalming Cloud in combat, but each is
an attackable add the raid kills inside its cloud; Mimiron's Bomb Bot (33836, SmartAI: explodes within 3 yards of
its victim), Lady Deathwhisper's Vengeful Shade (38222: Vengeful Blast procs on its one fixated target),
Putricide's Volatile Ooze and Gas Cloud and the Blood Princes' Kinetic Bomb chase or are struck by chosen players
(playerbots' ICC strategies); the Twin Val'kyr's orbs (34628/34630: `SelectNearestPlayer(2.75)`) are collected by
colour; Valithria's Dream Clouds (`SelectNearestPlayer(5)`) are flown through on purpose; Sapphiron's Blizzard
(16474, `trigger_periodic`) drops 3-yard Chill areas the dynamic object kind already sees; Algalon's black holes
are the mechanic responder's (`nearest` areas). The same search of the Northrend 5-man scripts and SmartAI rows
found none (Xevozz's Ethereal Spheres empower him, not a player).

Rotface's own playerbots strategy (`IccRotfaceMultiplier`) zeroes every `avoid aoe` action, this exit included,
for a bot with Rotface on its threat list, so in that fight Ooze Flood mainly moves the follow spots of members
not yet engaged. No dynamic object in those raids exceeds 15 yards in the DBC (the largest are 13: Rune of Death,
Ulduar trash Blizzard). Putricide's Slime Puddle (70346, 2.5 x the puddle's scale) and the Lich King's Defile
(72754, 10 x its scale) are sized by their scripts with DBC radii of 100 and 200; playerbots' own ICC strategies
handle them, so the generic rule leaves them alone. Above 35 (Shroud of Sorrow 40, Remorseless Winter 45, Unholy
Aura 45, the spews 55, ...) nothing is ever fled. Allowed spells still stop at 35 yards.

Limits: the detour plans round one hazard at a time with straight legs and does not plan round walls (the
navmesh check refuses a waypoint it cannot reach straight, and then follow walks straight as stock, stepping out
again at the exit until the yield lets it through); a navmesh path between two clear points can still bend into
a hazard. `melee` and `queue` formations follow a unit, not a spot, so only the exit applies. Encounter
multipliers that silence `avoid aoe` during a mechanic silence the exit too, and in combat a melee bot whose
target stands in a hazard can step back in to reach it (after two exits the yield lets it stay). A Living Poison
the owner himself sets off still catches the bots within 5 yards of it, and a moving npc's zone is up to a pass
(500 ms) old plus its one-second lead. Logs carry
guids, counts and reason codes only. **Native rebuild required, with the playerbots patch applied first.**

# Boss mechanics at cast start (the mechanic responder)

Stock playerbots meets most boss mechanics only after standing in them: `avoid aoe` steps out once an effect has
landed (and only with a real-player master), and nothing at all handles the mechanics the raid playbooks mark
`handled_by = "none"`. `Leeroy.Mechanics.Enable` (default 1, `.reload config`) moves the cast bots of the owner's
group and of a running offline raid when the boss **starts casting**, from the playbooks
(`mind/leeroy_mind/raidplay/README.md`, the mind's `[raidplay] respond`). The world side is `Guild/MechanicJob.*`,
pure policy and geometry `Lib/LeeroyMechanicPolicy.*` (unit tests `TestMechanicPolicy.cpp`); the bodies move
through the local playerbots patch `0012` (`PlayerbotMechanicGuard`; without it the start log says the guard is
unavailable and nobody moves). Hello lists `features: [..., "mechanics"]`.

- **`raid_mechanics {map, difficulty, mechanics: [{id, kind, area, roles, spells, radius, range, angle,
  duration, landing}]}`**: one instance's whole table (difficulty 0 10, 1 25, 2 10 heroic, 3 25 heroic),
  replacing the last one for that map and difficulty; at most 64 rules of at most 16 spell ids each, 36 tables,
  yards up to 100, `duration` up to 120 seconds. Kinds and their areas: `avoid_ground` (`dest`: a circle round the
  cast's destination, else its target; `caster`: round the caster, following it, ending with it; `line`: a band
  `radius` either side and `range` long from the caster toward its target, else its destination, else its facing;
  `ring`: a ring `range` from the destination, `radius` either side, as Infernal Eruption's blasts land 15 yards
  from the volcano), `move_out_cone` (`cone`: `angle` degrees wide and `range`, else `radius`, long, aimed the same
  way), `spread` (`group`), `stack` (`dest`: gather within `radius` of the cast's target, following it, else its
  destination), `run_out_debuff` (`target`: the member the cast or its aura lands on keeps `radius`, else
  `range`, from every other member) and `los` (`caster`: out of its sight); `stack` and `avoid_ground` also take
  `nearest` with `entries` (1-8 creature entries, required with it and refused elsewhere: `bad field: entries`):
  a circle `radius` round whichever live creature of those entries stands nearest the bot within 40 yards, which
  a stack gathers in from anywhere within those 40 yards and an avoid_ground leaves (Algalon's Black Holes at Big
  Bang, hello feature `mechanics_nearest`). `landing: true` means the place is
  known only when the cast completes (Shock Vortex lands 13 yards from its target in a random direction): such a
  rule binds nobody until then. A malformed field is refused `bad field: <key>`. The table is accepted with the
  switch off too (the switch gates only the responses), and it belongs to the mind connection that sent it: a new
  connection, or none, drops it (`mechanic_tables_dropped tables=`), and the new mind sends its own at hello, or
  nothing when its switch is off. Each accepted table logs `mechanic_table map= difficulty= rules=`.
- **Who moves.** Every 250 ms the world tick takes the members of his group (no battleground or battlefield
  group) and of a running offline raid (its members in its group inside its instance; never a benchmark) on a
  raid map whose map and difficulty have a table. A member responds while it is a cast bot (not a self-bot, never
  him), alive, in the world, not teleporting, on no vehicle or transport (the gunship's deck), and not fenced:
  for his group a Realm lease or `NativeOwnershipReason` (training, an offline raid, a pending bot job); for an
  offline raid a Realm lease, a dummy trial, the global training cleanup fence, a pending bot job, or a training
  DC run or job of any leader but the raid's own (`TrainingDcOwners`: every offline raid registers one over its
  whole group, and its training run's journals are its own). A bot with `stay` or `passive` in its combat
  strategies is held (his own stay, the raid lead's `stay` or `hold`, a dungeon-clear camp hold) and is left where
  it is. Its role is playerbots' reading of its spec (tank, healer, ranged, melee). Random bots and anyone outside
  his group or the offline raid are never in the snapshot, and a bot not in it is answered at once.
- **Cast start, completion and cancel.** On every spell's `OnSpellPrepare` (map thread; an atomic check first) a
  creature casting in a raid instance with responders looks the spell up in the table; each rule it starts becomes
  a mechanic in force for the cast time plus its hazard's linger: the rule's `duration`, else the spell's own up
  to 120 seconds, else 3 seconds, never under 1.5 (at most 64 at once). `OnSpellCast` reads the cast's destination
  and target again once its targets are chosen, so a destination offset from the target is where it really lands,
  and a `landing` rule binds from then on. `OnSpellCastCancel` (the boss stopped the cast, or broke off a channel
  such as Hellfire) ends what that cast started at once (`cancelled=1`; a debuff already on a member stays). A
  `run_out_debuff` needs a player target; when the debuff (a rule spell) lands on a player as an aura, that starts
  or extends it too. An instant cast has hit before any hook runs, so the playbooks leave instant cones out.
- **Moving.** Playerbots' `mechanic move` trigger (in every class combat strategy) asks the guard whether a
  mechanic in force binds the bot (its role; for a run out only the debuffed member; a stack only within 20 yards
  of its point, so a horseman's tank in another corner is left alone); the `mechanic move` action
  (`ACTION_RAID + 9`: above stock's raid positioning while it lasts, below every emergency and stock's own
  `ACTION_EMERGENCY` mechanic moves) then makes a forced move to the nearest spot that keeps every duty with 1.5
  yards to spare: out of each area (beyond the bot's reach), within the stack radius less 2 yards, beyond the
  spacing from every other member of the group or raid within 60 yards (a chain such as Holy Wrath or Fel
  Lightning jumps between both bodies' edges, so its 10 yards are 10 plus twice the reach, 13 for players; a burst
  such as Mana Detonation reaches the other's edge, 10 plus one reach), out of the caster's sight; straight out
  first, then rings of 2 yards up to 40 yards (spreading: away from the others' middle between equals), clear of
  the ground hazards `HazardJob` measures (scanned round the responders while a mechanic is in force, whatever
  `Leeroy.Hazards.Enable` says), and checked against the navmesh. A bound bot standing in one of those hazards is
  not "kept" and moves out with the rest. The chosen spot is kept while it still holds; a search that found
  nothing is tried again after a second. When the mechanic ends nothing is restored: no strategy, value or master
  was changed, and the bot plays on as stock.
- **Refusals.** Meanwhile `MoveTo` refuses an ordinary (not forced) move whose destination lies in an area a
  mechanic in force makes the bot leave, and nothing else: never while the bot stands in a known ground hazard
  (stock `avoid aoe`'s one way out comes first), never for spacing or a gather (the mechanic move serves those),
  and never a forced move.
- **Phases.** A mechanic binds only bots in its caster's phase while the caster is there (Halion's physical and
  twilight realms share the room: a meteor or an inferno in one never moves a body in the other), except a
  `nearest` area, whose refuge is what takes the bot out of the caster's phase (a Black Hole phases it); the world
  tick scans those creatures in every phase round the responders while one is in force. The known
  ground hazards a bot's spots keep clear of are those of its own phases; an add's own burning aura
  (`HeldAuraHazard`) is no hazard for a tank, who holds the add in it.
- **Never fight stock.** A bot whose last move is a forced move the guard did not issue, made since a mechanic
  began (a stock raid strategy's own positioning), is yielded from that mechanic for the rest of it: the guard
  stamps its own forced moves through `MechanicMoved`. The raid lead's `spread`, `run_out` and `back_off` orders
  (#299) yield their bots for 10 seconds first (`MechanicYield`), so neither refuses nor undoes the other, and
  neither reports the other as a failure.
- **Stop casts (`Leeroy.Mechanics.StopCasts`, default 1, `.reload config`).** Playerbots runs no action while a
  cast is being prepared, so a bot that a ground area landed on finished its cast inside before it walked out. When
  an `avoid_ground` cast lands (`OnSpellCast`, the boss's map thread), and again on every 250 ms pass while it is in
  force, a bound responder standing in its area (its own area as its mechanic move resolves it: for a `nearest` area
  such as Algalon's black holes, the hole nearest that body, from the same scanned anchors; `MechanicLeaveAreaFor`)
  with a cast being prepared (or a channel that holds it still) gets
  playerbots' `RequestSpellInterrupt` and `ResetActionDuration`, but only when all of these hold
  (`MechanicStopsCast`): the area is live (the cast landed, or its start plus the boss's cast time has passed, so a
  Meteor Strike's or a Cosmic Smash's pre-landing window leaves casts alone); the bot can move (playerbots'
  `CanMove`, not rooted, so a rooted, charmed or cycloned bot is never cut again and again); the mechanic move's own
  search found it a reachable spot out (`ExitSpotFor`, the same search and memo its AI uses, which also leaves a bot
  the raid lead's order or stock owns alone); and the cast's remaining time is longer than the walk to that spot at
  its run speed (one that ends sooner is finished). Death and Decay, an instant, is live at once. With the humanizer
  (#597), its urgent delay holds a bot only before a landing (its deadline), which is never live here, so the two
  never meet. 0 lets every bot finish its cast first. Pure policy in `Lib/LeeroyMechanicSpacing.*`.
- **Encounter spacing (`Leeroy.Mechanics.Spacing`, default 1, `.reload config`).** A boss whose ground effect drops
  on a random member hits everyone within its reach of that member, so the fewer bodies stand near each other, the
  fewer it catches. While a listed boss is alive and in combat round the responders (Lady Deathwhisper, creature
  36855 on map 631: Death and Decay's 8 yards plus a body's 1.5-yard reach, 9.5 yards; the boss is looked for only
  while one of them fights), the responder's healers and ranged keep that distance from every other member of the
  group or raid within 60 yards (the owner included), and from the fresh steps (under 2 seconds old) the others are
  walking to. It exists only where the mind sent the raid's table (`[raidplay] respond`), as the responder does.
  - **When a bot spaces.** Only while no mechanic binds it (a Death and Decay in force pauses it for everyone there),
    never a tank or a melee member (they stay on the boss), and only while it is idle: never while it prepares a cast
    or channels (Penance, Divine Hymn, Blizzard), since a step would end it. Stock's own moves come first: a bot a
    hostile creature other than the boss has as its victim (an add chasing it: stock's add evasion), one whose last
    move was a normal, combat or forced move the responder did not issue less than 3 seconds ago (stock's phase-two
    regroup, its add evasion, a shade's kite, its 3-yard ranged spacing: `SpacingYieldsToStock`), one the raid lead's
    order owns, and one standing in a known ground hazard are left alone.
  - **The step.** Through the same `mechanic move` (a forced move), to a spot weighed among 16 directions (straight
    away from the members inside the spacing, each weighted by how far inside it stands, then turned either way in
    22.5-degree parts), each at the length that clears the nearest straight away and at 1.5, 3, 4.5 and 6 yards: the
    shortest that clears every member by the spacing plus half a yard, least turned first; when none does, the one
    that clears most (spots within half a yard of the best count as one; least turned, then shortest), and only if it
    gains half a yard on where the bot stands, else it stays. Only spots that keep its ranges and stand clear of the
    known ground hazards (scanned while the spacing is engaged) are weighed; the first of the best eight that passes
    the navmesh check is taken. At the regroup ring's edge the old step (a turn of 30-90 degrees at the length that
    cleared the nearest, at most 3 yards) gained a median 0.15 yards of clearance a yard walked. The 6-yard reach is a
    deliberate choice (#606 round 3): at 3 yards the phase-two replay's 90th percentile stayed over the dojo's keep
    line (12.8 steps per bot a minute, 10.1 at 6), and its cost (longer phase-one steps, a longer wait before a D&D
    exit can replace a step) is what the dojo's A/B measures in both phases. When no spot clears, a spot clear of 8
    yards is preferred whenever one is on offer. It keeps walking to a chosen step for its walk window (2 seconds, longer
    for a slowed bot) while its last move still goes there: a move of anyone else's ends it, so it never walks a bot
    back over stock. A new step comes at most every 250 ms (its own AI cadence may be slower).
  - **The hold.** A bot that got spaced (it reached its step, or no member stands inside the spacing) holds that spot:
    while it stands within a yard of it only a member inside 8 yards (`kSpacingHoldYards`) moves it again, and moved
    off it (stock's regroup, a mechanic exit) it spaces at the full distance until it holds again
    (`SpacingTriggerYards`); the dojo's 1216d A/B read two thirds of phase two's steps as such re-steps at the line. A
    hold is stamped with its run and instance (`SpacingHoldIn`), a step the navmesh clipped short of clearing holds
    nothing (`SpacingLandingHolds`), and a step reached only after its walk window (2 seconds, or half again the walk
    at the bot's run speed when a slow makes that longer: `SpacingWalkWindowMs`) holds nothing either. From the spot
    it holds, a step that clears no one must get past 8 yards or gain 1.5 (`kSpacingHoldGainYards`), else it stays:
    the 1216f A/B's one run over the keep line (10.1) was bots pinched on the ring's edge stepping again and again
    to spots still inside 8 (#606 round 5).
  - **Its ranges (`SpacingLeashes`).** A ranged bot no farther than 28 yards from the boss and from its own target; a
    healer no farther than 38 yards from every tank responder and from the owner when he is in the instance, alive
    and tanking by spec (`PlayerbotAI::IsTank(owner, true)`), else from the boss (playerbots' `SpellDistance` 28.5 and
    `HealDistance` 38.5 less half a yard); and both, once the boss is at or under 95% health (stock's phase-two test),
    no farther than 17.5 yards from stock's `ICC_LDW_TANK_POSTION`, inside its 18-yard regroup. Each range holds as
    "within it, or no farther than the bot already stands".
  - Stock disables its own `disperse` (`combat formation move`) at Deathwhisper and keeps a 3-yard spacing between
    ranged, which this one contains; a Vengeful Shade on a bot zeroes every action but stock's kite, this one too.
    0 leaves them where stock puts them. Pure policy `Lib/LeeroyMechanicSpacing.*` (unit tests
    `TestMechanicSpacing.cpp`); the micro-sim's Death and Decay check (X2b) puts hits per member and cast **about 41%**
    under the current rule with the phase-two ring: between −40.7% with no cast stopped and −41.6% with every cast
    inside stopped, the scoped stop-casts sitting between the two. That is within about a point of its 40% target, on
    layouts that are almost all phase one (in its 2 phase-two layouts the ring costs about 5 points and 50% more
    steps). **25-man is unverified**: the dojo's `icc-deathwhisper` fixture is 10-man, so the gate must hold for
    10-man and live 25-man pulls are watched (phase-two `p2_per_bot_min=` and `p2_cut=`, deaths). The gate's churn
    lines (keep at 10 or fewer steps per bot per minute in phase two, kill above 20) skip any run whose `p2_seconds` is
    under 20, where a few steps read high; its kill-time line counts only runs that end in a kill (DONE).
- Logs: `mechanic_response id=<playbook mechanic> spell= kind= members=<moved> map= instance= cancelled= inside=
  stopped=` when each ends, `members` counting the bots whose forced move was issued (the training ground's
  per-mechanic checks measure the effect), `inside` the bound responders standing in its area to leave when it
  landed, `stopped` the casts it stopped; one an aura's periodic tick started (Blazing Aura, every 2 s) only when it
  moved someone or was cancelled (`MechanicEndLogged`). A listed encounter's lines are logged whatever
  `Leeroy.Mechanics.Spacing` says, so both arms of an A/B split at their own boss timing:
  - `mechanic_spacing on map= instance= boss= responders= spacing=0|1` when its boss is first seen alive and in
    combat round the responders;
  - `mechanic_spacing regroup map= instance= seconds= moves= reissues= cut= members= bots= per_bot_min=` once, when
    the boss first reaches stock's phase-two line (95% health): `seconds` since engage, and the running counts, so
    phase one is this line and phase two the end line's `p2_` fields (the dojo's observation has no Deathwhisper
    health);
  - `mechanic_spacing off map= instance= moves= reissues= members= seconds= cut= bots= per_bot_min= p2_seconds=
    p2_moves= p2_reissues= p2_cut= p2_bots= p2_per_bot_min=` when it ends. `moves` are new steps; `reissues` the same
    step sent again (about 0 by construction now that stock's moves end a step); `cut` sent steps cut short by a move
    of someone else's (step, stock move, yield, new step: the churn the yields leave); `members` the bots that
    stepped; `bots` the most healer and ranged responders alive and in combat there at once (`SpacingCountsBot`);
    `per_bot_min` steps per such bot per minute; the
    `p2_` fields the same from the regroup line on (0 without one). The run's steps are forgotten with it.
  Once a minute while there are responders,
  `mechanics_minute responders= instances= held= fenced= dropped=`. An invalid switch logs
  `mechanic_switch_invalid key= reason=switch_not_boolean` and reads as off. Ids, counts and codes only.

Limits: a spell whose place is chosen after cast start without a landing to read (Putricide's bombs, the Beasts'
slime pools, Icehowl's charge, the twins' orbs), an instant cone (Grobbulus's Slime Spray, Arctic Breath, the
25-man Impale), and the mechanics where stock moves the same bodies with forced moves (Rotface's Sticky Ooze, the
heroic Lich King's Shadow Trap) are left out by the playbooks; `soak` (the off-tanks' Hateful Strike and the like)
and the non-movement kinds (`interrupt`, `dispel`, `tank_swap_at_stacks`, `switch_adds`, `kill_order`) are later
work. A hazard that outlives its response (a Fire Bomb's 60-second patch) is left to the hazard scan and stock
`avoid aoe` in his group; in an all-bot offline raid nothing walks a bot out of it after that. Spreading bots plan
against current positions, so neighbours may step twice; a bot with no clear reachable spot within 40 yards
stays. Encounter multipliers that zero movement actions zero this one too.
**Native rebuild required, with the playerbots patch applied first.**

# The humanizer (`Leeroy.Humanizer.*`)

The bots move with machine precision: in his raids their nearest member is a median 1.2 yards away (ranged) against
his 8.1, 12-31% of their seconds share another member's exact 0.1-yard spot against his 0.05%, a bot that starts
moving is joined in the same second 2.5 times as often as chance, and standing they turn 5 degrees or more in 1.5-2.3%
of seconds against his 14.5%. The humanizer moves the cast bots a little toward how he moves, from a fit of his own
movement tap and the training ground's 1 Hz tracks (2026-12-12). World
side `Guild/HumanizerJob.*`, hooks in `HazardJob` and `MechanicJob`, pure policy `Lib/LeeroyHumanizer.*` (unit tests
`TestHumanizer.cpp`). No new playerbots patch: it acts only where mod-leeroy already chooses or holds a destination.

- **H1, personal space.** Each member draws its space once, from its own seeded stream: ranged and healers
  U(2.5, 4.0) yards, melee U(1.0, 2.0), tanks none. Where the hazard exit (`HazardExitSpots`), a follow spot moved off
  a hazard (`HazardSafeSpots`) or the mechanic responder (`MechanicSpots`) ranks its candidates, those outside every
  other member's space (where it stands, and the spot its own answer sent it to; for the filter his position too) come
  first, each group in its own order (`SpaceOrder`). A candidate more than 3 yards farther from the bot, or from its
  goal, than the first is never promoted; when every candidate is crowded, a copy of the first turned 30-90 degrees
  round the bot is tried first, but only if it still keeps the margins the job made its spots with: a turn can carry
  a spot back into the 1.5-yard margin round a mechanic's area, which the responder's own later test (`MechanicKept`)
  does not hold, so a mechanic spot's copy must pass `MechanicSpotKeeps` (every duty with `kMechanicMarginYards` to
  spare, the test `MechanicSpots` offers spots by), else the spot as offered stays first; a hazard spot's copy meets
  the filter's own `HazardClear`, which carries its margin. A bot leaving an area it stands in (every hazard exit, a
  follow spot moved off a hazard it stands in, a mechanic answer while it stands in a leave area or a known hazard,
  `MechanicStandsIn`) has a candidate promoted only when it lies no farther from the bot than the first (0.25 yards
  for float ties), and its first is never turned: a farther spot, or an exit turned by about 1/cos(turn) out of a
  cone or a line, keeps it inside longer (precision, below, gives it no moved copy either; its two draws are made all
  the same). Every candidate still passes the job's own checks (navmesh, clear of every known hazard, every mechanic
  duty kept, at most 40 yards), so a spot is never in a hazard the filter knows or off a mechanic's tolerance, and no
  candidate the job tried before is dropped (at most one more navmesh check an answer).
- **H2, reaction delays**, drawn once per answer from the member's stream, each with a member offset drawn once:
  - urgent (`kUrgent`): ex-Gaussian mu 0.35, sigma 0.06, tau 0.15 s, offset sd 0.10 s (within 2 sd), clamped to
    0.15-1.0 s: WPI's 325-350 ms player means, since his data cannot fit a reaction lag (casts are stored to the
    floored second). A bot that steps into a ground hazard that stays waits its draw before the exit moves it
    (`hazard exit`'s fourth case; stock's three cases keep stock timing); a moving npc coming onto it, or standing in
    a zone that walks, sets it out at once. A bot a mechanic binds waits its draw before its forced move, unless
    setting out then would not reach its spot (at run speed) 0.5 s before the earliest landing of what binds it (cast
    start plus cast time; an instant, landed or aura-started mechanic has already landed, so it never waits); the
    check is made again on every ask, so a spot that moves farther ends the wait. The draw is a reaction time, so it
    runs from the exposure's onset where the core shows it (`ExposureOnset`): a zone that came up under the bot since
    the exit last saw it clear from its object's age (a DynamicObject's cast stamp, the oldest timed damaging aura of a
    trigger or an add; a trap or a permanent aura has none), a mechanic from its cast start (the debuff landing for
    one its aura started, the landing for a rule that waits for it); the bot waits only what the hazard pass and its
    AI update have not spent already, and a hazard it walked into, or one of unknown age, runs from first sight. A
    waiting bot's AI acts meanwhile, and playerbots runs no action while a cast is prepared (nor in a channel that
    stops movement), so each job's world tick interrupts a cast the bot began during its wait that would outlast it
    (`InterruptForHold`, `RequestSpellInterrupt`); a cast begun before the wait, or after it ended, is left alone.
  - normal (`kNormal`): mu 0.5, sigma 0.1, tau 1.0 s, offset sd 0.15 s, clamped to 0.15-4.0 s, the herd simulation's
    class (1.49x chance). A member of his group following him that stands while its formation spot lies beyond where
    follow stops waits its draw where it stands (`SafeFollowSpot` names its own position, so follow is not useful);
    a walk under way, or a short stop with the spot still far, never waits; arriving ends the episode. Never while it
    stands in a known hazard or a zone of its own walks (the zones' legs, waits and step-asides come first).
- **H3, standing facing nudges.** Every 250 ms the world tick runs a Poisson clock at 0.14 a second over the time
  each member may turn: alive, standing still with its motion idle, no cast or channel, not seated, stunned, rooted
  or carried (vehicle, transport, flight, teleport), out of a known hazard, and never a tank in combat (or one whose
  role the pass has not read yet). When it falls due the member turns (`SetFacingTo`) by a log-normal draw (median
  29 degrees, log-sd 1.15: his standing turns' p10 6 and p90 114 sit either side), signed at random; in combat never
  more than 45 degrees off its victim or selection (a melee swing and playerbots' cast check need 60).
- **Skill profiles** (`Leeroy.Humanizer.Profiles`). Without them every member draws from the same classes, so their
  mistakes and reactions come in lockstep (his ICC log: 36% of bot cooldowns within 50 ms of another's, a median 67%
  of the bots that answer a cue moving in the same second). Each member keeps a profile (`DrawProfile`), drawn once
  from its guid on a stream of its own (the draws above are untouched), so a random bot has one too and a member
  keeps it across restarts. A latent skill g, N(0, 1), loads 0.8 on three knobs, each with noise of its own and
  clamped within 2 sd; a fourth is a trait apart:
  - **reaction**: every H2 draw (urgent and follow) times 1 + 0.2 z, clamped to 0.6-1.3. The sharp side reaches
    further than the sloppy one, so the population's mean stays at 1 (0.995). A profiled draw that falls outside its
    class's bounds is drawn again (a truncated distribution) where #597 clamps it, so no single value at a bound holds
    a share of a member's answers: #597's clamp puts 5.5% of a slow (+2 sd) member's urgent answers on exactly 1000 ms
    and 45% of the quickest member's on exactly 150 ms once scaled by 0.6; truncated, 0.2% and 0.5%;
  - **awareness**: a late answer (a lapse) in 4% + 2% z of answers (0-8%), adding U(0.2, 0.4) s to an urgent delay
    and U(0.5, 1.5) s to a follow start; one that would pass the ceiling lands uniformly in the band just under it
    (the class's range / 10), never on it;
  - **precision**: after H1's order, a copy of the spot it settles on, moved to a uniform point within 0.6 + 0.25 z
    yards (0.1-1.1) of it, is tried first unless it falls in another member's space or loses a margin the job made
    its spots with (`JitterFront`'s check): a mechanic spot's copy must still keep every duty with the 1.5-yard
    `kMechanicMarginYards` (`MechanicSpotKeeps`, the test `MechanicSpots` offers spots by; the responder's own
    `MechanicKept` has no margin), and a hazard exit's must clear the zones with `kHazardMarginYards` (the job's own
    `HazardClear` carries it). The spot as H1 left it comes next, so a copy that would eat a margin is never tried,
    every check the job runs still decides and no candidate is dropped;
  - **restlessness**: H3's rate times 1 + 0.25 z (0.5-1.5), not tied to skill.

  About 16% of members are sharp (g -1 or below), 68% average, 16% sloppy. **Bounds, the worst profile included:**
  the urgent delay a bot adds never exceeds 1 s, lapse and all, under his median cue-to-start in his ICC log (1.02 s,
  n 8: from the cue to his first key-driven start). That bounds the humanizer's addition only: a scaled or lapsed
  urgent draw is still a reaction time from the exposure's onset, so where the job knows that onset the jobs' own
  latency comes off it (`UrgentWaitFor`, a lapse the latency spent whole counting as absorbed), and only a draw run
  from first sight comes on top of the bot's own detection lag (inside Death and Decay the bots already took a median
  1.15 s). The worst member (every knob at its sloppy bound, member offset +2 sd) adds 0.83 s or less half the time
  (p90 0.96 s); a lapse never passes the deadline rule (`DelayWithin(Draw)`: the bot still sets out 0.5 s before it
  would arrive late, and a delay that does not fit is still 0); a follow start stays within 4 s; tanks are never
  moved by precision (H1 skips them) nor turned in combat; the hazard and mechanic guards' own checks are untouched,
  and precision keeps their margins (above). The population answers as fast as without profiles (the median member's
  urgent median within 20 ms; 8 ms measured); what changes is the spread between members: the between-member sd of
  the median follow start goes from 16% of the within-member sd to 31% (urgent: 65% to 87%; 400 members of 3000
  draws each, so sampling noise is negligible; `TestHumanizer.cpp` checks it).
  `ProfileSpread` (default 1) scales every knob's z: 0 puts every member at the centre (scale 1, lapses 4%, precision
  0.6 yards, rate 1x).

  **Persona tie-in.** The mind sends each cast member's persona skill (`play.skill`, the owner's godmode skill edit
  winning: star clutch, middle solid, fire sloppy) with her play-style table entry (`skill`, see "The play-style
  table"), and native hands the hints to the profiles (`HumanizerHints`): a clutch member's g is -1 + 0.6 N (about
  half sharp, the sloppy tier only beyond 3.3 sd), a sloppy one's +1 + 0.6 N (about half sloppy), and a solid one
  keeps the population's N(0, 1) but never its sloppiest tail: its g and each competence knob's z stop at +1.5 sd
  (`kSolidCapSd`), so a member the mind calls solid never plays as the very worst (about 7% are capped). A random
  bot, with no persona, keeps the whole population. When no persona is sloppy, the sloppy-tier members are solid
  ones from the population's own tail, short of its worst, unless he sets one to fire. The hints outlast the table's
  connection and are replaced by the next accepted table: play styles turned off at runtime keep the last hints until
  a worldserver restart, and before the first table after a start every member's profile comes from its guid alone.
  A member whose hint changes draws its profile again. With spread 0 the hint changes nothing.
- **Who.** The pass takes his group's cast bots with him as master, unfenced (Realm, training, pending bot job), as
  the hazard job does (its context owner: `Leeroy.HumanGuid`, or the dojo's synthetic leader in its binary). H1 and H2
  in the mechanic responder also reach a running offline raid's members, which it moves.
- **Switches.** `Leeroy.Humanizer.Enable` (default 1, `.reload config`); with 0 no knob acts and every hook takes
  today's path. `Space`, `Delay`, `Facing` and `Profiles` (default 1) switch one knob each, on only with Enable;
  `Profiles = 0` gives every member the neutral profile, which draws exactly what the knobs draw without profiles
  (the same values from the same stream). `Measure` (default 1) keeps the minute's counters whatever Enable says, so
  a run with Enable 0 is the control. A value that is not a boolean is off (`humanizer_invalid key=
  reason=switch_not_boolean`, once per load); unset is on. `ProfileSpread` is a decimal from 0 to 1 (unset 1); any
  other value turns the profiles off (`humanizer_invalid key=Leeroy.Humanizer.ProfileSpread
  reason=spread_not_0_to_1`); a new spread draws every known member's profile again. `SeedSalt` (dojo-only, default
  0, `.reload config`) salts every member's stream: 0 is the stream its guid always gave (`SaltFor(0)` is #597's
  salt, so live draws exactly as before), any other value another stream from the same guid, and a changed value
  draws every member afresh; every config load logs `humanizer_seed salt=`. The dojo's A/B stages one per pair, the
  same on both arms, so its pairs are independent samples. A profile never depends on it: `StartMember` seeds the
  stream from the guid and the salt and draws the profile from the guid, hint and spread alone. The console's Ops tab
  lists the six on/off switches.
- **Log**, once a minute while his group has members or a knob acted:
  `humanizer_minute on= space= delay= facing= profiles= members= samples= within1= exact= moving= standing=
  defined= starts= herd_milli= facing_turns= nudges= in_hazard= urgent_delays= urgent_skipped= urgent_ms=
  cast_interrupts= follow_delays= follow_ms= lapses= spaced= rotated= crowded= jittered= world_us= window_ms=
  urgent_absorbed=` (`FormatMinute`, every field in this order). One sample a second of the members (his position
  counts as another body):
  `within1` and `exact` member-seconds within 1 yard of, or on the 0.1-yard spot of, another; `standing` (a step of at
  most 0.05 yards) and `facing_turns` (of those, a turn of 5 degrees or more); `defined` (a step known with the one
  before it) and `starts` (moving after not moving), with `herd_milli` the play panel's herd sum in thousandths
  (`herd_milli / 1000 / starts` is the observed share, `starts / defined` chance); `in_hazard` member-seconds inside a
  known zone. Then what the knobs did: urgent delays held and the ms they waited (after the onset anchor),
  `urgent_skipped` the ones a deadline cut to 0, `urgent_absorbed` the draws the jobs' own latency had spent already
  (the bot set out at once; a spent draw counts here even when a deadline would also have cut it, so `urgent_skipped`
  counts only draws with some wait left; a lapse included), `cast_interrupts` the casts begun during a wait that were
  interrupted, follow delays (their ms include a lapse), `lapses` the held answers a lapse made later, and per answer
  `spaced` (reordered), `rotated` and `crowded` (no uncrowded spot), and `jittered` the spots precision moved.
  `world_us` is the humanizer's own world-thread time in the minute (its pass, the two jobs' held-cast scans, and the
  member lines and persona hints of the profiles; `HumanizerWorldTimer`, two steady clock reads each), which
  playerbots' pmon never times; the dojo's A/B amortises it over the bots' AI updates. A
  minute with nothing else to log is not logged, and its world time (a pass that found no members) goes with it.
  Counts only. For the spread between members, every 10 minutes (and at shutdown, and when a member is dropped after
  10 minutes unseen) each member with counts gets `humanizer_member guid= profiles= hint= tier= skill_milli=
  reaction_milli= lapse_milli= jitter_milli= facing_milli= urgent= urgent_ms= urgent_ms2= follow= follow_ms=
  follow_ms2= lapses= jittered= nudges= window_ms=` (`FormatMember`): its own profile (whether or not it acted; hint
  0 none, 1 sharp, 2 sloppy, 3 solid; tier 0 average, 1 sharp, 2 sloppy; knobs in thousandths), the urgent and follow
  delays it drew, each whole (delay plus lapse as sampled: an urgent draw counts in full whatever the onset anchor
  then leaves of it to wait, absorbed and skipped ones included, so the spread reads the profiles' own draws, the
  quantity the profiles A/B registered; `AnswerUrgent`), with their sums and sums of squares in ms (a member's mean
  and sd, summed over a run's lines), the lapses it drew, moved spots and facing nudges. Kept while `Measure` is on.
  The profile is the member's at the line: a line spanning a hint or spread change carries counts drawn under both.
  The dojo's profiles A/B (`realm humanizer-ab --flip profiles`) reads these lines.
- **Cost.** Per bot and AI update, one atomic load while a knob is off. On, measured locally (MSVC /O2): the follow
  hook's lock, lookup and gate 13-17 ns a call (two a follow tick), a mechanic or exit hold 15-19 ns, a draw 25 ns,
  a spacing order 0.5-0.6 us an answer (6 candidates, 80 bodies), the minute's sample 9 us a second for 41 bodies:
  about 0.05 us per bot-update for the humanizer's own work, against a 2 us budget. The profiles add a profile 0.09 us
  once a member, 1-2 ns to a draw (26 ns profiled), precision 0.2 us an answer (6 candidates, 80 bodies), a multiply
  to the facing clock, and the member lines every 10 minutes. pmon in the dojo is the receipt.

Dojo receipts (`dojo/README.md`, "Humanizer A/B"; each a keep on its pre-registered lines, no deaths on either side):
the urgent delay on `--case poison-clouds` (2026-12-15; humanized against stock: first move median 667 against 379
ms, hits 7.7 against 8.6 per member-minute) and `--case toc-slime-pools`; the follow delay on `--case poison-follow`,
where he walks his party a leg at a time away from every hazard (2026-12-16; humanized against stock: starts from
each member's own fall-behind, median 1254 against 54 ms, no hold past its draw in 203 starts, never-moved 0.9% on
both sides, the party's herd ratio 3.5 against 7.1); the skill profiles on both (2026-12-16, `--flip profiles`,
profiled against the humanizer alone: follow spread 0.31 against 0.14 over 5 pairs, urgent spread 0.46 against 0.26
over 3, no member past its line). Precision has no receipt: a member leaving a hazard gets no
precision copy, so no case moves a spot. A known effect, not judged against it: a member held for its follow draw
stands, so a caster can start a cast-time conjure in the hold and follow a few seconds late (a playerbots patch
would refuse such casts while held). The parameters are compiled in (the fit's numbers), not yet a `humanizer.toml` the
mind sends. The profiles' own receipt is a paired A/B of `Profiles` 0 against 1 with Enable 1 on both sides (`realm
humanizer-ab --flip profiles`, `dojo/README.md`, each pair on its own `Leeroy.Humanizer.SeedSalt`): keep when the
between-member sd of the members' reaction, corrected for sampling noise, is at least 25% of the within-member sd,
beyond chance (an F test, and each member against itself in the control), and deaths and hits are not worse than the
humanizer alone; kill when deaths rise or the spread does not show (the first lever is `ProfileSpread = 0.5`). On
`poison-cross` its keep covers follow and precision; `--case poison-clouds` is the case that makes the urgent delay
act, and there the urgent spread, hits within 1.2x of the humanizer alone, time inside a cloud paired by member (250
ms), each member's median reaction, poison to first movement (a kill over 1.5 s and over its own control median by
more than 250 ms), and whether every run exercised the path are judged. `--case poison-follow` (5 pairs) is the
case for the follow delay: there the follow spread is the keep, with hits within 1.2x above the shared floor and no
death beyond the control's, the mean follow draw within 1250-1750 ms, no start from fall-behind later than the 4.0 s
clamp plus two AI updates plus a tick (a bound on any draw), the enable flip's never-moved line, the population's
median start from fall-behind at most 250 ms above the control's, and each member's (a kill over 1.9 s, 1254 x 1.3 +
250 rounded up, and over its own control median by more than 250 ms). The report's scope says which. H1 does
not reach the bots' own formation slots, combat positioning or melee chase (playerbots' `MoveTo`), nor H2 their
non-urgent moves other than follow from rest; that, curvature (H4) and follow hysteresis (H5) need a playerbots patch.
Hazard hits are not counted here: the training ground's `taken_by` and `living_poison_minute` count them. **Kill** if
hazard hits per member-minute rise more than 50% over control, if any death is counted, or if pmon shows more than
about 20 us per bot per update; the first lever is a smaller urgent class (tau 0.08, mu 0.25). On `poison-clouds` the
delay is the point, so the hits line there is a 2.0x budget (the expected cost of the urgent draw against 1 s ticks is
about 1.7x) beside an absolute band on the reaction (poison to the first move out of the cloud, as his own dodge is
timed): median at most 1.25 s, p90 at most 2.0 s, no death; and the median exit within 1.25 s of the control's.
**Native rebuild required.**

# The owner's strings in game

His strings (D6 godmode, `mind/leeroy_mind/godmode/README.md`): from a member's detail in the guild console the
mind sends one `string_do {guid, kind, target_guid, emote}` (`Guild/Strings.cpp`, pure policy
`Lib/LeeroyStrings.h`). Native carries it out at once on the world thread and acks it, publishing first a done
`job` (kind `string_do`) whose `reason` says what she did (`came`, `joined`, `joined_far`, `following`,
`stopped`, `challenged`, `emoted`, `sat`); or it refuses with one code in the ack and changes nothing.

`Leeroy.Strings.Enable` (default 1, `.reload config`; `off` while 0). Every kind needs him online and alive, the
member a pinned cast member of his guild on a random-bot account run by playerbots, and her body free of every
ownership fence: a Realm lease, training, an offline raid, a pending bot command (`MutationReason`; a member of
his own group under every fence but the one that holds his group for him, as his add command treats her). Never
in a fight (`combat`: hers, his or his group's on his map), in or onto an instance (`in_instance`, hers or his), in a battleground or
arena (`in_bg`), a queue (`queued`) or while either travels (`travelling`). Then per kind:

- `come_to_me`: only while he stands in a city or rest area (a capital and its parts, a town with an inn, a
  faction rest zone, or wherever the core has him resting; else `bad_area`), never out of someone else's group
  (`grouped`). She is put beside him (the add command's teleport); one outside his group then keeps
  playerbots' `stay` for 10 minutes once she has landed, so her routine does not walk her off. For that window
  she is fenced: `NativeOwnershipReason` answers `busy:string` (`StringStayHeld`), so Realm moves (the bond's
  inn visits included), queues, offline raids and dummy trials (`busy:string:<guid>`, which the mind's planner
  retries in 15 minutes instead of leaving her out of the day) refuse her, while his own asks (his strings, his
  add command) pass it (`StringWaiver`). The fence ends with the stay: its 10 minutes, the key at 0, his
  logout, or her joining a group. If he is hovering on a flying mount she lands beside him in the air and falls,
  as the add command's teleport does.
- `join_group`: into the party he leads (made now when he has none), never a raid or a Dungeon Finder group,
  at most five (`in_group`, `lfg_group`, `not_leader`, `in_raid`, `group_full`), under the add command's own
  member fences for a party of his (`grouped`, `locked`, ...). She joins with the raid night's habits
  (`RaidHabits`: him as master, hazards) and comes to him.
- `follow`: in his party only (`not_in_group`; his raid `busy:raid_owner`). Him as her master with playerbots'
  `follow`; the same string again stops it and she waits where she is (playerbots' `stay`). Both last while that
  group does; a stop in a party that becomes a raid is lifted by the tick and her follow given back, since the
  string can no longer undo it there.
- `duel_me`: neither in a group with the other (`in_group`), nobody duelling (`busy:duel`), the same zone within
  30 yards (`too_far`), both where the core allows a duel and outside a sanctuary (`bad_area`). The core's duel
  spell is cast at him; accepting is his.
- `emote`: one of 16 friendly emotes (`bad_emote`), within 25 yards (`too_far`), aimed at him as bridge speech.
- `sit`: within 20 yards (`too_far`); #244's social seat keeps her sitting up to 5 minutes while he stays near
  and nobody in his group fights. A later come_to_me, join_group, follow or duel_me stands her up first.

None of these takes a Realm body-ledger rank (they are his own asks; come_to_me's window is a native fence
instead), and the Realm keeps refusing a body in his group as before. What a string changed is journalled per
body, AI and session (pure decisions `StringHoldFences`, `DecideStringHold`): the world tick (once a second) lifts
only the `stay` it added (after come_to_me's 10 minutes or his logout, when the follow's group ends or turns into a
raid, or when the key goes to 0) and stands a seated member up when her seat ends; a body another owner holds, or
in combat, is never touched and waits; a relog, an AI replacement or (come_to_me) a group join drops the hold
untouched. Logs: `string_done guid= kind=
outcome=`, `string_refused guid= kind= code=`, `string_stay_lifted guid=`. **Native rebuild required.**

## His invitations in game (`Leeroy.Invites.Enable`)

His invitations in game chat ("meet me at the bank", "let's go fishing in Dalaran"; the mind's
`[talk] invites`, `mind/leeroy_mind/invites/README.md`) are the same `string_do` marked `"via":
"invite"`, which answers to `Leeroy.Invites.Enable` (default 1, `.reload config`; `off` while 0)
instead of `Leeroy.Strings.Enable`. Hello's `features` lists `invites`. Every fence and shared
refusal above holds, and two kinds are added (pure policy `Lib/LeeroyStrings.h`, spots
`Lib/LeeroyInviteSpots.h`):

- `go_to {spot, slot}`: one of the compiled meeting spots (where a world NPC of that place stands,
  read from the world DB's creature spawns; a spot the places whitelist also names carries exactly
  its coordinates: `dal_fountain`, `dal_krasus`, `dal_inn`, `dal_horde_inn`, `dal_bank`, `org_inn`,
  `org_bank`, `uc_inn`, `uc_bank`, `tb_inn`, `tb_bank`, `smc_inn`, `smc_bank`, `booty_bay_docks`),
  slot 0 two yards in front of it, slot 1 two yards to its left. Never out of a group (`in_group`
  when she is in his, `grouped` in another's); `bad_spot` when the point is off its map or its zone
  (checked as the places' ValidPlace does). She is teleported there and then held as after
  come_to_me: playerbots' `stay` once she has landed at the spot, for 10 minutes, fenced as
  `busy:string`. Done job `went`.
- `fish`: playerbots' own `master fishing` (the strategy its bots take when their master fishes;
  a random bot without a pole is given one by playerbots). Needs the fishing skill (`no_fishing`),
  her within 40 yards of him or at the fishing spot a go_to of his sent her to (`too_far`), never
  in another group (`grouped`). In his group she fishes near him as his bots do; outside it
  playerbots' own water search (from where she stands, or a spot to walk to) gives the spot, her
  `stay` goes there (`no_water` when there is none) and she is fenced `busy:string` meanwhile.
  It ends after 15 minutes, once he has come within 40 yards and gone farther than 60 (or to
  another map, or offline), with the key at 0, or with any later string that moves her; only the
  `master fishing` and `stay` it added are taken back (`invite_fish_ended guid= why=`), and the
  main hand, off hand and ranged items she held when it began go back into their slots when they
  are still hers, in her bags and equippable there (playerbots' fishing puts its pole in her
  hands; a group join takes them back only while nobody else holds her and she is not fighting;
  a logout leaves the pole). Done job `fishing`.

A hold records whose string it was: an invitation's lifts with `Leeroy.Invites.Enable` at 0, a
console string's with `Leeroy.Strings.Enable`; a seat is kept while either is on. GuildFishing's
single proved cast (`bot_do` "go fishing") is not used for invitations: it refuses a member in a
group or with a master, and the stay a come_to_me or go_to leaves her fences her from its Realm
queue. **Native rebuild required.**

## His "you lead" (`Leeroy.Lead.Enable`)

His "you lead", "take the lead", "take us questing", "go grind", "lead us to the inn" in party,
raid or a whisper (the mind's `[talk] lead`, `mind/leeroy_mind/lead/README.md`) is `lead_do`
(`Guild/Lead.cpp`, pure policy `Lib/LeeroyLead.h`), answering to `Leeroy.Lead.Enable` (default 1,
`.reload config`; `off` while 0, and 0 ends the lead in force). Hello's `features` lists `lead`.
One lead at a time (a newer start ends the one in force, `replaced`).

- `{"action": "start", "guid", "activity": "quest"|"grind"|"travel", "spot"}` (`spot`: travel
  only, one of the meeting spots of `Lib/LeeroyInviteSpots.h`). Refused with one code
  (`LeadRefusal`): `off`, `human_offline`, `not_cast`, `not_online`, the first ownership fence of
  a member of his group (every one but `busy:raid_owner`, as his strings), `dead`, `combat` (hers
  or his group's fight), `in_instance` (either of them: dungeon-clear leads there), `in_bg`,
  `queued`, `travelling`, `human_dead`, `not_in_group`, `lfg_group`, `not_leader`, `too_far`
  (farther than 100 yards, or another map), `unsupported` (playerbots lacks the strategy); travel
  adds `bad_spot`, `other_map`, `here`. Carried out: she masters herself (a self-mastered bot, as
  an offline raid's driver: playerbots then keeps her as the others' master, and an arena captain's
  gather leaves them alone), playerbots' `follow` (and an older `stay`) come off her, and the
  activity's strategies go on: `new rpg` + `grind` (quest; new rpg starts idle and picks its own
  statuses), `grind` + `new rpg` (grind; wandering), `new rpg` alone (travel; `go camp` to the
  spot). The cast members of his group on her map whose playerbots master is him, free of fences,
  get her as their master, so their own follow and formation follow her. Done job `lead_do`,
  reason `leading`, `guids` the followers.
- `{"action": "end", "guid"}` (0 or absent: whoever leads): his end, whatever the switch says
  (`no_lead` when none is in force, or another member leads).

The world tick, once a second (`DecideLead`): **the wait-for-him rule**: once he is farther than 40
yards from her (or on another map, or being teleported) her activity's strategies come off and she
stops where she is; they go on again once he is within 20 yards (never in a fight: hers or his
group's). new rpg is kept to the activity (`LeadSteer`: a flight or outdoor PvP while questing is
turned into wandering, grinding keeps to idle, going to grind, wandering and resting, travel always
goes to the camp), and playerbots' stuck teleport is held off (its stuck clock is refreshed) so she
never teleports away from him; a travel that gets no 5 yards closer in 2 minutes of her own walking
ends instead. It ends (`lead_ended guid= why=`, published as the job `lead`, state `ended`, the
start's id, `guids` the followers given back), the first that holds: `gone` (another life, her
logout), `off`, `logout` (his), `dead`, `instance` (she or he on an instance map), `pvp`, `group`
(she left his group, he no longer leads it, a finder group), `taken` (her master is no longer
herself: someone else took her), `reset` (playerbots reset her strategies), `fenced`, `teleported`
(being teleported, a new map, or 250 yards in a tick: a self-mastered bot's teleport is
acknowledged by playerbots only once she is ours no more, so it ends at once), `timeout` (60
minutes), `arrived` (travel, within 15 yards), `no_path`, `left` (he stayed behind 10 minutes).
Restored from its journal, same body, AI and session only: the followers whose master is still her
follow him again (nobody if he left their group), then she loses the strategies the lead added
(and gets back her own that a wait took off), new rpg goes idle, her master is him again and her
`follow` comes back if the lead took it. A
follower whose body, group or master changed is let go untouched (`lead_follower_released`); one
that logs out is forgotten. A removed `stay` is not given back (leading means moving).

Not covered: members who join his group during the lead keep following him; addclass bots and
members of other guilds are never touched. **Native rebuild required.** Unverified in game at
release: new rpg's choices while self-mastered in his group, the followers' formation around her,
the wait and resume, and travel's walk through a city.

# Realm job receipts

The bridge's existing `realm_job` event may include `"changed": false` on a
failed body job. It proves that **the entire job** changed no body and made no
cleanup mutation, and that native released its reservation. The `reason`, `guid`
and `value` fields retain their meanings. An absent field means unknown; `true`
also provides no refusal proof. A successful job does not carry the field.

`RealmModule::Tick` combines an executor's explicit `RealmStep.unchanged` proof
with every previously completed member's proof. Before an executor has run,
the step is unchanged only if it has no pending work. Retention, declared scopes,
a continuation, any guild-join attempt, or shared cleanup mutation disqualifies
the receipt. An exception or unproved post-step identity never provides proof.

The ordinary leave executor proves an unchanged refusal only before its saved
`changed` flag or `cleanup_mutated` flag is set. Completed no-op members carry
that proof forward, so a later refusal can safely end a large leave (a refusal of
a member's own now skips that member instead, below); an earlier changed or
unproved member prevents it. Rearm's unchanged refusals (now mostly skips, below)
precede all weapon swaps; its completed no-op steps also carry explicit proof.
Other executors keep the default (unproved) unless rejected before execution.

The mind requires a positive ack, a correlated failed receipt with zero value,
a member in the reserved manifest, no PvP owner token, and an ordinary root
without children. It settles that root as `step_refused`, holding nobody. An
uncontested stored unknown with these receipts is reconsidered at startup.
Later contradictory evidence still becomes `conflict` and holds the manifest.
WG continuation, ack-only and result roots keep their existing rules.

An ordinary leave refuses at its ack, naming them, the members its step would find unable to
leave their battleground or battlefield group alone (`shared_group_leader`, `shared_group_cleanup`,
`shared_lfg_queue`, `shared_lfg_cleanup`), after the Wintergrasp and cleanup-closure refusals.
A member that becomes such a case only at its own step, before its step or an earlier member's
shared cleanup changed it, is skipped: `RealmModule::Tick` checks the body is as admitted and that
nothing declared, expected or awaits a transition for it (`AcceptsMemberSkip`), ends that member's
lease alone and goes on with the rest; the last step's readback covers only the members still held.
The terminal `realm_job` then carries `"skipped": [guid, ...]` (only when nonempty, done or failed);
a member whose own step already changed something keeps the old rule (unproved, retained).

The same skip covers every other refusal of a leave member's own (`SkipsLeaveMember`,
`MemberSkipReason`, an allow-list in `LeeroyRealmFailure.h` of the member's own fences, state and
closure; anything else, such as `busy:training_cleanup`, which an offline raid's cleanup holds on every body at once,
`realm_off`, `busy:operation_identity`, `busy:realm_owner`, `lfg_cleanup_disabled` or a reason added
later, keeps the old rule), only while its step's `changed` flag is unset, its step recorded no LFG group
receipt and no shared cleanup touched it: its original raid group (`busy:raid_owner`),
`entry_point_unavailable`, `battleground_group_changed`, `battleground_receipt_unavailable`, an LFG
proposal, Wintergrasp, an expired step that changed nothing, its own recheck (`OrdinaryCleanupFault`
names the member), and the cleanup producers' refusals before they charge or declare anything
(`LeaveNativeQueue`, `LeaveObservedLfgApplicants`, and `LeaveOnlineLfgGroup` before its receipt).
Tick's own pre-step fence (its holder and lease checks, its admission) also skips a member whose
step never ran: no pending entry at all, not declared, not touched (`DecideFence`); a
battleground that ends under a member still waiting its turn is this case. The readback a skipped
last member makes runs under a `try`: a throw finishes `operation_outcome_unknown`, retained. A step
rechecks its current member and earlier/later members the job may have changed (`RecheckedMembers`), so such
a member no longer fails an earlier member's step; each producer rechecks its whole closure in full
(`ClosureFault`) before it charges it, and the last step still reads back every member held. Kept
retained: anything after a step set `changed`, a member a shared cleanup declared or changed,
producer refusals after declaring or after an LFG group receipt, and faults in a body the job may
have changed. The failed ordinary leave releases provably untouched members as described below.

An ordinary leave records each completed member's own change in `changed_guids`, beside shared
`cleanup_changed_guids`. An in-progress changed flag, an LFG receipt, declared scopes, or a
continuation also prevents a member being called untouched; an executor exception conservatively
marks its current member changed. Final readback runs after the last step or skip, without
replaying that step. Teleport and delayed exit restoration wait up to `OperationWaitMs` (60 s).
After that window, any bad readback of a provably untouched member skips that member alone.
The log names `readback_changed guid=<guid> check=<code>`, then the skip reason
`readback_changed:<code>`. Codes are `offline`, `owner`, `teleport`, `exit`, `battleground`,
`original_group`, `lfg`, `group`, and `queue`. The final readback still rechecks its last member's
cleanup state (`MemberCleanupFault`) even when untouched; a fault there the codes do not see (a
Wintergrasp queue, a training fence) fails the job named by its reason's code (`CleanupFaultCheck`:
`offline`, `queue`, `lfg` or `owner`). A readback without one of the nine codes, or naming a
member outside the manifest, is never sent (`LeaveReadbackFault`, `MakeRealmJob`, Tick's finish),
since the mind refuses the whole event over one. Tick reads the readback fields and its
`final_readback` shortcut only for `leave_pvp`, with typed reads: another kind's payload can be
the wire message itself.

A changed member still fails the readback. A failed ordinary leave keeps only members it may
have changed (including scopes/continuations) and ends the others' leases. Its `realm_job`
contains distinct manifest members in `released`, plus `readback_guid` and `check` when known.
The existing `guid` remains the current step, which can be different. The mind holds the original
manifest minus that exact release proof and backs off skipped members for 600 s. Release proof is
not proof a body left PvP (members after the failing step are released untouched too), so the mind
never rearms or defaults on it: the released members it did not skip, when fewer than the
manifest, get a new, strictly smaller leave, and only its success leads to rearm and defaults.
Missing fields retain the old conservative behavior.
Neither a contradictory receipt nor another kind/policy can borrow this proof.

After an operator's `realm release` abandonment receipt, a supporting mind sends `realm_forget`
with a **fresh envelope `id`** and the abandoned root as `origin_id`. Reusing the root's envelope
would collide with its original ACK; this command never replays or rewrites the original action.
Native emits `realm_forgotten` with those two ids, `outcome`, and `members`. Only a retained ordinary
`leave_pvp` or `rearm`, without declared scopes, continuation or guild joins, may be released.
`released` and `not_held` settle the mind's `realm:action:forgotten:<root>` receipt; `running` and
`kind` refuse without changing anything. The mind asks again after `busy:teleport` in 5 s,
doubling to 60 s, and after `running` every 60 s; `kind` and unanswered requests wait for a new
connection. IDs/codes/counts are the only logged data.

Deploy mind and native together; Claude performs the native rebuild/release with the owner offline.
New mind with old native keeps full failed manifests when `released` is absent, records an exact
unknown-command reply as `unsupported` once, and still needs the reviewed worldserver restart plus
operator release for native fences. Old mind with new native ignores the new wire fields, retains
its larger failed hold, and never sends `realm_forget`; the same manual recovery remains available.
Rolling an old mind over a database that already contains new release/readback evidence is different:
its strict journal reader cannot read the new keys. Use the pre-deployment snapshot for rollback;
do not strip exact receipts. No migration is required. See the mind Realm README for receipt details.

A rearm skips the same way (`SkipsMembers`): every refusal of its step before a swap
(`MemberRefusal`: the `busy:` fences such as `busy:combat` and `busy:dead`,
`weapon_record_unavailable`, `recorded_weapon_unavailable`, `equipment_changed`,
`cannot_equip_recorded_weapon`, `offhand_occupied`) and Tick's pre-step fence; a refusal after a
swap stays `Unknown`. At its ack a rearm also leaves out a member admission fences for a reason of
its own (his group's, `busy:raid_owner`) instead of refusing whole (`PartitionAtAck`): it reserves the
rest, lists the fenced in the job's `skipped`, and is refused whole at a fence that is the job's own
(`busy:training_cleanup`) or when every member is fenced. A one-member job still names its member
(`guid`) by the admitted manifest (`DoneJobGuid`). When every member is skipped the job
ends done, holding nobody. `changed: false` stays whole-job proof: skipped members leave the
completed members' proof as it was.

Old native omits the field, preserving the reason-based rules. Old minds ignore
unknown wire fields and retain their existing settlement behaviour (an older mind would rearm
and default a skipped member with the rest, sending `nc -bg,-lfg` to a bot still in its
battleground). An older mind also does not know the four group ack reasons: it settles such a
refused leave `unknown` and holds its manifest, although native holds nobody (so the owner's
`addN` is unaffected); the new mind's startup recheck of ack-only unknown roots settles it.
Ship both together (`ac-release.sh --native`). That holds again for the rearm skip: the mind
live before it rejects `skipped` on a rearm's evidence (the event matches nothing, so the rearm
stays dispatched, holding its members), so native and mind ship in one `ac-release.sh --native`. Rolling the mind back past
this change is different: the new mind stores `changed` (and `skipped`, `skipped_at`) in
`realm_action` evidence, and an older mind cannot read such a row (its journal reads fail, so the Realm stops moving bodies until the
key is stripped from those rows). Take a snapshot before deploying and roll back with it. Both a
native rebuild and an updated mind are needed for the new proof to take effect.

# Calendar writes take no body fence

A calendar post, update or signup changes CalendarMgr rows and sends calendar packets. It never
touches a body (strategies, group, master, position, DC settings), so native refuses one only for
identity (`CalendarMemberAdmission`, `LeeroyRealmCalendar.h`): `realm_off`; `no_event` unless the
character is a cast member, not the owner, and its character cache row, live body (a bot between
maps counts) and roster entry all name the configured guild and one account; `not_bot` off a
random-bot account. The event's creator is checked the same way (`CalendarAuthorityReason` first),
the event must exist, and each write's own checks stay (packet hooks, time, caps, invite lock,
`calendar_authority_changed` when an identity fence moved mid-write). No body fence refuses one:
not the training cleanup (`TrainingCleanupPending()`, `OfflineTrainingCleanupPending()`), not a
training, offline-raid, Realm or raid owner, not pending bot commands, not the queue fence.

Before this, `MemberReason` reused the body-move admission (`MutationReason`). On 2026-11-10 a
twelve-hour training cleanup refused all nine raid-night posts (three nights, three creators each)
and 361 signups `busy:training_cleanup`; the mind gave each post up after three tries, so none of
that week's raid nights reached the calendar. No offline-raid post ever succeeded either: its
creators were inside the running raid (`busy:training_owner`).

`calendar_signup` is now a direct command like a post: one synchronous write on the world thread
that reserves, pins and queues nothing (`IsQueued` no longer lists it). The signer and the event's
creator are each held to their identity fence (`CreatorFence`/`ExactCreator`) across the write.
It acks as before and still publishes `realm_job` `calendar_signup` (the member as `guid`, value 0)
once the write was attempted; a refusal is the ack's alone, as for a post. A write that threw or
failed its readback after native entered it answers `calendar_write_unknown` (ack and job); the
mind settles that as unknown and never sends it again. The first write of each
kind past each body fence code is logged once per process:
`realm calendar_signup by guid=<n> went past body fence busy:training_cleanup (...)`.

Body moves, `NativeOwnershipReason` and `OfflineTrainingCleanupPending()` (still unbounded) are
unchanged. Ship with a native rebuild (`ac-release.sh --native`); the mind needs no change for it,
and its desk separately never spends a try on an older worldserver's `busy:` refusal.

# World persona roster and speech

A native rebuild adds `get_world_roster` (complete, bounded roster pages carrying
an independent `request` token) and `world_say` (Trade/General for an eligible
member of a current rival guild). Both require `Leeroy.Realm.Enable = 1` and
`Leeroy.World.Enable = 1`. World defaults to 1; `.reload config` applies the switch.
The roster excludes the owner, our guild and every character on auction-bot
accounts. Missing character/account evidence refuses the guild. A member row that breaks
the page rules (or repeats a guid) is left out of the roster instead of refusing all of it,
and Server.log names it once per member and rule: `world roster skipped guid <n> (<rule>)`.
Before this, one such row answered every roster request `world_roster_invalid`. Existing Realm
actors and their `realm_say` path retain their behavior. The mind also requires
its separate `[world]` opt-ins; world photos need `[selfies] enabled = true`.

# The posted lineup in the owner's add picker

`guild_add_roster` is a bridge command (`members`, `bench`: positive guids, none twice, at most 200
each, none in both; `until_ms`: Unix ms, at most 12 hours ahead, else `bad field: until_ms`). The
mind sends it while a raid lineup the guild posted (its `[decisions]`) is at hand, and an empty one
when that night ends. Native holds it in memory only: a worldserver start clears it and the mind
sends it again on hello. With `Leeroy.GuildAdd.FollowRoster = 1` (default 1, `.reload config`) and
the roster unexpired, the owner's `.playerbots bot addN` takes, within each role, the roster's
members first and its bench only when no other free member fits; every existing fence, the size
template and the buff and gear rules still order the members within each tier (pure policy:
`PlanGuildAdd`'s roster, `GuildAddRosterInForce`). At 0, or with the roster expired or empty, it
picks exactly as before. The `guild_group` events of a group he built carry `roster_followed`:
true once a fill of that group added at least one of the roster's members or bench
(`GuildAddRosterFollowed`), so the mind can record the lineup in effect through his add. Server.log:
`guild_add_roster held (N members, M bench)` and `add<N> from the guild follows the posted roster
(...)`, counts only. **Native rebuild required.**

# The play-style table (`playstyle_table`)

`playstyle_table {styles: [{guid, param, skill?}, ...]}` (pure policy `Lib/LeeroyPlayStyle.h`, parser
`ParsePlayStyleTable`, adapter `Guild/PlayStyle.cpp`; hello feature `playstyle_table`) is the mind's
whole persona play-style table, at most 512 members, none twice, each `param` a `bot_do playstyle`
param. An entry may carry its persona's `skill` (`clutch`, `solid` or `sloppy`). The style never reads it; the
humanizer's skill profiles do (`HumanizerHints`, "The humanizer"), for every accepted table, and keep the last hints
when the table is dropped. A value native does not know (a newer mind's word, or no word) counts as no skill, is
counted, and never refuses the table. A native that predates the field ignores it.
It replaces the last table whole and belongs to the bridge connection that sent it; a member
it repeats unchanged keeps its retry time. With `Leeroy.PlayStyle.Enable` and `Leeroy.PlayStyle.Table`
(default 1, `.reload config`) on, he online and his group no raid group, the play-style tick (once a
second) tries at most 16 due members, those waiting longest first, through the same admission and
journal as `bot_do playstyle`, and checks each tried member again 15 seconds later whatever came of it. A member whose
journal is the table's with the same request is not tried; one whose journal another writer made
(an explicit `bot_do playstyle`) is left to that writer. The tick takes back a journal the table made
once the table no longer lists its member: a smaller or empty table, the mind's disconnect (the
table is dropped, `why=mind`) or `Leeroy.Enable`, `Leeroy.PlayStyle.Enable` or `Leeroy.PlayStyle.Table`
at 0 (dropped, `why=off`, as a config load invalidates queued `bot_do` additions; the mind sends it
again at his next login or hello). The usual cleanup (PvP, instance, raid, role, another owner) still
applies, and the table then styles her again once she is free. So does a table journal whose fields no
longer hold what it wrote (`Journal::Drifted`): playerbots' `OnPlayerLogin` resets the strategies of his
group's bots at his relog without a new body or AI, so the tick restores what is still the table's and
styles her anew.

The handler refuses `disabled`, `playstyle_off` and `playstyle_table_off` (the mind then keeps one
`bot_do` a member), and `not_connected` for a table its mind queued before that connection closed (a
table is bound to the command's own connection serial, never to the one that replaced it). Server.log:
`mod-leeroy: playstyle_table held styles=N skills=M` (M: the members with a skill native knows, the hints
the profiles take), `mod-leeroy: playstyle_table skill_ignored reason=skill_unknown count=N` (when an entry's
skill was not one native knows), `mod-leeroy:
playstyle_table dropped styles=N why=mind|off`, and at most once a minute, when a style was added or
the styled count moved, `mod-leeroy: playstyle_table styles= styled= tried= applied=
refused=<code=n,...>`; counts and codes only. **Native rebuild required.**

# Arena sign-up at level 80 (`Leeroy.ArenaSignup.Enable`)

The core lets nobody below `MaxPlayerLevel` buy, offer or sign an arena charter or be invited to an arena team. With
the cap above 80 that shuts out every level-80 bot. With `Leeroy.ArenaSignup.Enable` (default 1, `.reload config`; a
value that is no boolean is off and logs `arena_signup_invalid`) the floor for those four stays at 80, and 79 and
below are refused as before. While the cap is 80 or less nothing changes.

- **How.** `LeeroyArenaSignup.cpp` takes the four packets (`CMSG_PETITION_BUY`, `CMSG_PETITION_SIGN`,
  `CMSG_OFFER_PETITION`, `CMSG_ARENA_TEAM_INVITE`) in `CanPacketReceive`, reads the cap as 80 for that one call, runs the
  core's own handler on a copy and returns false, so the core does not run it again. Names, money, signatures and
  messages stay the core's. The guard (`Lib/LeeroyArenaSignupPolicy.h`) puts the cap back on every way out, a malformed
  packet's exception included.
- **Threads.** The cap is the whole server's, so it may only be lowered while nothing else can read it. The core runs
  these four handlers on the world thread, while the map threads are idle. The hook remembers the thread of the first
  world update and leaves a packet alone on any other, so a sign-up handled there is refused by the core as before.
- **Order.** It is registered after the Realm's PvP fence and the queue fence. Either may refuse one of these packets,
  and hooks run in the order they were registered.
- **Bots.** A bot's packets skip this hook. Playerbots patch 0091 sends its charter signature through it, and only that:
  the Realm's fence would refuse a held bot's way out of a battleground. An invite needs no patch.
- **Ratings** are never written here. A new team starts at the core's start rating.
- **Tests.** `TestArenaSignup.cpp` runs the real hook; `patches/mod-playerbots/tests/BotPetitionSign.cpp` the bots' line.

# Vanilla PvP ranks by standing (`Leeroy.PvpStanding.Enable`)

The "HK: <rank>" line after an honorable kill is the victim's rank (`SMSG_PVP_CREDIT`), and no bot ever had
one, so every kill said "HK: Private". `Guild/PvpStanding.cpp` (pure parts `Lib/LeeroyPvpStandingPolicy` and
`Lib/LeeroyPvpStandingService`) gives players and bots alike vanilla's ranks: each faction is ranked on the honor
its characters earned over the last `Leeroy.PvpStanding.WindowDays` (default 7) days before the current day key, plus
the current day so far (a ranking at the reset hour still counts 7 whole days), as the core awards it
(kills after the group split and the rate, battleground bonus honor, quest honor),
with vanilla's brackets (rank 14 the top 0.3% of the faction's eligible characters, 13 the top 0.8%, 12 2%, 11
3.5%, 10 6%, 9 10%, 8 15.9%, 7 22.8%, 6 32.7%, 5 43.6%, 4 56.6%, 3 69.7%, 2 84.5%, 1 everyone else; ties share the
better rank; ten eligible characters make the best rank 9). Fewer than `Leeroy.PvpStanding.MinKills` (default 15)
honorable kills in the window, or no honor, means no rank. A character on a random-bot account counts only
`Leeroy.PvpStanding.BotHonorPercent` (default 33) of its honor (below).

- **Ledger.** Two characters-DB tables, created at startup (`CREATE TABLE IF NOT EXISTS`, only with the feature
  on): `leeroy_pvp_honor (guid, day, honor, kills)` and `leeroy_pvp_rank (guid, team, rank, highest, honor7,
  kills7, computed_at)`. A day key starts at `Leeroy.PvpStanding.ResetHour` (default 6, like the mind's
  `Guild.ResetHour`) in local server time. `OnPlayerVictimRewardAfter` (map threads) adds one kill to the
  killer's pending cell under a mutex; the kill counts only toward `MinKills`. The honor is sampled from the core's
  own `PLAYER_FIELD_TODAY_CONTRIBUTION`, right after `Player::UpdateHonorFields` (so the core's lazy UTC rollover,
  today's value into yesterday's, has happened): on the world tick every 60 s and right before a ranking for
  everyone in the world, and at each logout in its hook. What the field gained since the character's last sample
  goes on today's day key: within the same UTC day the growth (a drop is a reset, the new value counts); on the
  next UTC day what the old day still gained (now in `PLAYER_FIELD_YESTERDAY_CONTRIBUTION`) plus today's. A login
  only takes the baseline: whatever the field holds then was counted already, by the seed (the first start, when
  nobody was online) or by the session that earned it (its last sample at its logout). Turning the feature off drops
  every baseline, so honor earned while off is never recorded. Every 60 s the world thread takes the pending cells
  whole and writes them as one async transaction (`honor = honor + VALUES(honor)`, `kills = kills +
  VALUES(kills)`), one flush at a time. A failed flush is logged and not run again (a COMMIT lost on the way may
  have been written). Shutdown samples everyone (still logged in then) and queues what is pending behind it.
- **Seed.** On the first start (both tables empty) every character's own honor columns go into the ledger by the
  core's own rule (`Player::UpdateHonorFields`, UTC days): saved in the current UTC day, `todayHonorPoints` /
  `todayKills` go on today's day key and the yesterday columns on yesterday's; saved the UTC day before, the today
  columns go on yesterday's key; earlier, nothing. Zero rows are skipped. So the first ranking already counts the
  last two days. Two one-time inaccuracies of the first week, accepted:
  - The core's UTC days do not line up with the local reset-hour day keys, so a seeded day can sit up to about a
    day off at the window's edge.
  - A character back after two or more UTC days keeps its old day's `todayHonorPoints` (`Player::UpdateHonorFields`
    zeroes the kills and yesterday's honor only), and later saves write it with a current `logout_time`. A row of
    today's honor with no kills and nothing yesterday is that shape and is not seeded. Stale honor mixed with new
    kills cannot be told apart from the database, so it is seeded as it stands: a one-time overcount in the first
    week. Online, the sampling never counts it (a login only takes the baseline).
- **Ranking.** At startup and once whenever the day key moves on (the clock passed `ResetHour`): the pending cells
  are sampled and flushed first (waiting for a flush already writing), then one async read sums each character's
  window
  joined to `characters.race` for the team (Alliance 1, 3, 4, 7, 11; Horde 2, 5, 6, 8, 10), together with every
  character that already has a rank row; `AssignRanks` ranks each faction (each guid once); `leeroy_pvp_rank` is
  written (`highest` only ever grows: `GREATEST(highest, ...)`; a character with no kills in the window gets rank 0
  and keeps its highest) and ledger rows older than two windows are pruned. The in-memory standings are swapped,
  every online character is queued for the apply, and `pvp_standing_recomputed alliance_ranked= horde_ranked=
  unranked= top14= bot_honor_pct=` is logged. The read carries a guid 0 row, so an empty result is a failed read: the
  old standings stay and it is tried again 5 minutes later. Until the first ranking is in, nothing is applied and the
  HK line is the core's.
- **Random bots' honor.** Random bots play battlegrounds around the clock and held every rank above the only human;
  counted at about a third, a human with a steady daily week competes with them. So a character on a random-bot
  account (`Realm::IsOnRandomBotAccount`: the core's character cache, which
  holds every character whether online or not, and playerbots' random-bot account list) counts its window's honor
  times `Leeroy.PvpStanding.BotHonorPercent` / 100 (default 33, as if bots played 8 hours a day; clamped to 1-100)
  toward its standing; every other character, the owner's alt bots on his own account among them, counts it whole.
  Kills are never scaled (they only gate `MinKills`), and brackets, ties, `highest`, titles, quests and the HK line
  are unchanged. The scale applies at ranking time (`CountedHonor` in `Lib/LeeroyPvpStandingPolicy`, applied by
  `Recompute`): the ledger keeps the raw honor, so a changed percent rescales the whole window at the next ranking
  with nothing lost and no week to wait, and 100 ranks exactly as before. `honor7` in `leeroy_pvp_rank` is the
  counted honor, the value the character was ranked on (a bot's is already scaled; `kills7` is raw).
- **Apply.** On the world tick, for each queued character in the world (after a ranking, at login; one being
  teleported waits): the current rank's title known and every other rank title of either team removed (vanilla
  showed only the current rank; the new title is granted before the old ones go, so `ACHIEVEMENT_CRITERIA_TYPE_OWN_RANK`
  credits its achievement, and achievements are never taken away); a chosen rank title follows the rank (none when
  unranked) and any other chosen title is kept; the lifetime rank byte (`PLAYER_FIELD_BYTES` offset 3, which
  mod-individual-progression's equip check reads) and the hidden rank quests 66101 .. 66100 + highest follow the
  highest rank ever reached, never the current one, so rank gear stays usable after a drop. The quests are rewarded
  only off random-bot accounts (`Realm::IsOnRandomBotAccount`): each reward saves the whole character and today no
  `conditions` row reads them, so random bots get the titles, the byte and the HK rank only (characters on any other
  account, the owner's and his alt bots' among them, still get the quests). The quests already rewarded
  count toward that highest (the owner keeps his High Warlord's gear rights), and they are never removed; a raised
  highest is written back. At most 25 characters and 25 quest rewards a tick, the rest the next tick.
  `pvp_standing_applied players= titles= quests= highest_raised=` at most once a minute.
- **The HK line.** `OnPlayerVictimRewardBefore` sets the victim rank to the victim's current rank (client rank
  5..18; 0 when unranked), so killing a Grand Marshal says so.
- **Switches.** `Leeroy.PvpStanding.Enable` (default 1; `Leeroy.Enable = 0` stops it too): 0 records nothing,
  ranks and applies nothing and leaves the HK line to the core; on `.reload config` it stops at once and resumes
  (applying everyone online again) when it was on at start; turned on when it was off at start it logs
  `pvp_standing_needs_restart`. `MinKills` (1-1000), `WindowDays` (1-60), `ResetHour` (0-23) and `BotHonorPercent`
  (1-100) are clamped and apply from the next ranking (a value the core cannot read as a number takes the default).
- **Logs.** Also `pvp_standing_seeded characters= rows=`, `pvp_standing_unavailable reason=tables|counts` (the
  feature stays off until a restart, and no `pvp_standing_needs_restart` follows it; a table that is not there is
  never read, which would stop the core), `pvp_standing_seed_failed`, `pvp_standing_flush_failed cells=`,
  `pvp_standing_recompute_failed stage=read retry_s=` / `stage=write rows=`, `pvp_standing_rank_quest_missing
  quest=` and `pvp_standing_ipp_ranks_still_on` (below); counts and codes only. The verification ledger
  (`leeroy_mind verify status`, the console's Ops tab, feature `pvp_standing`) counts `pvp_standing_recomputed` as
  working and `pvp_standing_unavailable`, `pvp_standing_recompute_failed` and `pvp_standing_flush_failed` as failed.
- **mod-individual-progression.** Its kill-count ranks would fight this: on every map change it awards non-bot
  characters the rank titles of their lifetime kills, removes rank quests above that rank and resets the byte. Its
  local patch `patches/mod-individual-progression/0002-Add-a-switch-to-turn-the-kill-count-PvP-rank-titles-.patch`
  adds `IndividualProgression.VanillaPvpRanks.Enable` (default 1, upstream's behaviour). At 0 its
  `OnPlayerMapChanged` skips `AwardEarnedVanillaPvpTitles` and `CleanUpVanillaPvpTitles` for everyone and nothing
  else changes: its equip check keeps reading the byte this feature sets, and `.ipp` works as before. At startup,
  with this feature on, `pvp_standing_ipp_ranks_still_on` (a warning, once) means that key still reads 1 or is
  missing from its live conf. A missing patch cannot be detected this way.

**Native rebuild required.**

## Releasing vanilla PvP ranks

A native release, while the owner is offline:

1. Before the release, add `IndividualProgression.VanillaPvpRanks.Enable = 0` to the live
   `configs/modules/individualProgression.conf`. The running binary ignores the key, and the release restarts the
   servers itself.
2. The five `Leeroy.PvpStanding.*` keys need no edit: their compiled defaults (`Enable = 1`, `MinKills = 15`,
   `WindowDays = 7`, `ResetHour = 6`, `BotHonorPercent = 33`) apply while the live `mod_leeroy.conf` lacks them.
   Adding them there is optional documentation.
3. `ac-release.sh --native <merge commit>` rehearses and applies the IP patch 0002 inside its journal (0001, the
   Onyxia patch, is installed already), builds and restarts; a failed release rolls the module back with the rest.
4. Server.log then shows `pvp_standing_seeded` (the first start only) and `pvp_standing_recomputed`, and no
   `pvp_standing_ipp_ranks_still_on`.
5. Afterwards run `scripts/ac-snapshot.sh` and open a snapshot PR, so `config/` carries the IP key (and the
   `Leeroy.PvpStanding.*` keys, if added) and `patches/` the commit as exported from the live checkout. `config/` is
   never edited by hand.

Rollback: `Leeroy.PvpStanding.Enable = 0` with `.reload config` (or a restart) stops recording, ranking, applying
and the HK line at once; titles already applied stay. Setting the IP key back to 1 (with `.reload config`) returns
the ranks to its kill-count ladder at each character's next map change. The two tables stay and are never read while
the feature is off.

# Battlegrounds the mind sees (`Leeroy.Battleground.*`) and his `.bot`

The mind saw a battleground only as `bg_end` (who of the cast played, the winner). Now, while a battleground holds
the owner or a cast member, it gets the match as it happens and its final scoreboard (`LeeroyEvents.cpp`'s
`AllBattlegroundScript`; pure half `Lib/LeeroyBattleground`), every `zone` event names its map, and his `.bot` marks a
member's bot-like moment (`LeeroyOwnerFlag.cpp`). Arenas publish nothing new (`bg_end` for them is as before).

- **Who and when.** A battleground is followed from the first tracked player's `OnBattlegroundAddPlayer` until its
  `OnBattlegroundEnd`, or until its last tracked player's `OnBattlegroundRemovePlayerAtLeave` (a per-instance set
  under a mutex: `Attendance`). The core calls `OnBattlegroundUpdate` once a second for every battleground
  (`BATTLEGROUND_UPDATE_INTERVAL`, 1000 ms: `Battleground::Update` returns early in between); every battleground not
  followed returns at once, and with nobody followed anywhere it reads one atomic. The set is kept whatever the switch
  says, so `.reload config` turning it on mid-match picks the match up; only publishing follows the switch.
- **Events** (each with `v`, `type`, `ts`; ids, numbers and two team words only):
  - `bg_join {instance_id, bg_type, guid, team}` when a tracked player enters, `team` `"alliance"` or `"horde"`;
    `bg_leave {instance_id, guid}` when one leaves before the end (after `bg_end` nothing is sent).
  - `bg_start {instance_id, bg_type, map}` when the gates open (`OnBattlegroundStart`), if it holds anyone then.
  - `bg_update {instance_id, bg_type, elapsed_ms, alliance, horde, rows}` while it is in progress: its scoreboard is
    read on each of those once-a-second updates, and a line goes out when `Leeroy.Battleground.UpdateMs` (default
    5000) passed since the last one and something on it changed (a fingerprint of everything but the clock), and in
    any case once a minute (`kKeepaliveMs`), so a quiet match (a Warsong Gulch standoff) never looks over to the
    mind. Droppable, like `zone`. The mind keeps only each battleground's newest `bg_update` row (each one stored
    deletes the older ones of its `instance_id`; the two-day prune stays as a backstop), so the measured rate is
    native's: at most one line per `UpdateMs` per battleground, which `Battleground_ThrottleWaitsForPeriodAndChange`
    pins, not a count of stored rows.
  - `bg_score {instance_id, bg_type, map, duration_ms, winner, alliance, horde, rows}`, the final scoreboard, right
    before the unchanged `bg_end`.
  - A row is `{guid, team, kb, hk, deaths, honor, damage, healing, objectives}`, for tracked players only, from
    `GetPlayerScores()` and `BattlegroundScore`'s public getters; `honor` is the scoreboard's bonus honor (at the end
    it includes the win or loss bonus the core adds just before).
  - `zone {guid, zone_id, zone_name, map}`: `map` is new (the player's map id).
  - `owner_flag {guid}`: his `.bot`, `guid` the member he named or 0.
  - Example: `{"v":1,"type":"bg_score","ts":1700000000000,"instance_id":9,"bg_type":3,"map":529,
    "duration_ms":298000,"winner":"horde","alliance":0,"horde":1600,"rows":[{"guid":101,"team":"horde","kb":31,
    "hk":40,"deaths":1,"honor":260,"damage":412000,"healing":0,"objectives":[0,3]}]}`. Every shape is a row of
    `tests/fixtures/perception_protocol.jsonl`, which `tests/TestBattleground.cpp` checks against the encoders and
    `mind/tests/test_protocol_perception.py` parses.
- **Objectives, by `bg_type`, in the scoreboard's order** (the per-type score structs' public getters;
  `BattlegroundScore::GetAttr1..5` are protected). The mind's battleground card reads them in this order:
  - 1 Alterac Valley: graveyards assaulted, graveyards defended, towers assaulted, towers defended, mines captured
  - 2 Warsong Gulch: flag captures, flag returns
  - 3 Arathi Basin: bases assaulted, bases defended
  - 7 Eye of the Storm: flag captures
  - 9 Strand of the Ancients: demolishers destroyed, gates destroyed
  - 30 Isle of Conquest: bases assaulted, bases defended
  - any other type: none (`[]`)
- **The numbers.** `bg_type` is the battleground played (`GetBgTypeID(true)`): a random queue's real one, never 32
  (`bg_end` keeps `GetBgTypeID()`, which is 32 for a random queue). `elapsed_ms` and `duration_ms` are the core's
  match clock (`GetStartTime()`, from the battleground's creation, preparation included, as the client's own timer
  shows it). `alliance` and `horde` are `GetTeamScore`: resources in Arathi Basin and Eye of the Storm, captures in
  Warsong Gulch, the only types that fill it (`TeamScoresKnown`). Every other type's lines carry -1 for both
  (unknown, as the protocol's -1 means elsewhere), never 0: Alterac Valley, Isle of Conquest, Strand of the Ancients
  and Slavery Valley keep their scores where the core gives no getter, and a custom or future type is unknown until
  it is listed. The owner's
  check of a final score against his scoreboard covers Arathi Basin, Eye of the Storm and Warsong Gulch only, and the
  mind never reads -1 as a score (no "0-0", no shutout).
- **PvP kills.** No second hook: the Realm's `OnPlayerPVPKill` (`pvp_kill`, `Realm/RealmBodies.cpp`) already sends
  every killing blow on a watched player, in and out of battlegrounds. The scoreboard's `kb`, `hk` and `deaths` are
  the match's own numbers.
- **`.bot [name]`** (a `CommandScript`, `SEC_PLAYER`, not from the console). Only `Leeroy.HumanGuid` may use it.
  With no name it sends `owner_flag {guid: 0}`; with one word it looks the name up among the cast (as the core
  normalizes names, so any case) and sends that member's guid. A sent flag answers "Noted." to him alone: the game
  cannot know whether the mind finds the moment (the mind stores it in `owner_flag`, or counts it in
  `owner_flag_unmatched`, which `turing flags` shows). Refusals, to him alone and sending nothing: "No guild member
  by that name.", "Usage: .bot [name]" for more than one word, and "Not noted: mod-leeroy is off." when
  `Leeroy.Enable` is 0. Anyone else gets no reply at all: the handler sets the core's error flag and returns false,
  so the core shows neither a reply nor the syntax help it prints for a plain false (its "no such command" cannot be
  had for a command that exists). Logs `owner_flag_sent guid=`.
- **Switches.** `Leeroy.Battleground.Enable` (default 1): 0, or a value that is not a boolean (one
  `battleground_invalid reason=switch_not_boolean` line per config load), sends no `bg_*` event; `bg_end`, `zone`'s
  map and `.bot` do not depend on it. `Leeroy.Battleground.UpdateMs` (default 5000, 1000 to 60000): a value outside
  sends no `bg_update` (one `battleground_update_invalid update_ms= reason=out_of_range` line per config load); the
  other events go on. Both apply on `.reload config`.
- **An older mind.** The protocol stays version 1. A mind without these types refuses each new line as
  `bridge_line_rejected: unknown type: bg_...` and drops it (no crash, nothing stored), and ignores `zone`'s `map`;
  release the mind half with the native one. Nothing is armed per connection (unlike `owner_move`): a followed
  match sends at most one `bg_update` every `UpdateMs` besides its joins, leaves, start and score.

- **A name to mind.** Inside `namespace Leeroy`, `Battleground` now names the namespace `Leeroy::Battleground`, not
  the core's class: game code in `namespace Leeroy` that means the class writes `::Battleground` (none does today).

**Native rebuild required.** Add both keys to the live `mod_leeroy.conf`, then run `scripts/ac-snapshot.sh`.

# Levels 81-90 in the client

## The Dungeon Finder and Raid Browser above 83

Northrend's dungeons, heroics, raids and the two random Lich King entries end at level 80 or 83 in `LFGDungeons.dbc`.
`data/sql/db-world/leeroy_level90_lfg.sql` ends those 54 at 90 through `lfgdungeons_dbc`. Nothing else in them changes.

- **It acts at the next worldserver start, whatever the level cap is:** the finder compares with the character's own
  level. It only gives entries back to characters above 80.
- **The client needs the same maximum levels** in its own `LFGDungeons.dbc`, or it hides the entries. That patch is
  built from this file and stays local, because the rest of the table is Blizzard's.
- **Change it** in `tools/level90_lfg.py <LFGDungeons.dbc>`; `--check` says whether the committed files are current.
- **Undo it** with the worldserver stopped: remove the file from `data/sql/db-world/`, then run
  `data/rollback/leeroy_level90_lfg_rollback.sql` on `acore_world` by hand.

## The client's XP bar

Blizzard's UI has the level cap written in and hides the XP bar at 80. The client addon `addon/LeeroyFixes` raises that
cap to 90. (It also guards the Dungeon Finder against a `UNIT_AURA` event without a unit.)

- **Install it together with the server's `MaxPlayerLevel = 90`, not before.** With the cap still at 80, every level-80
  character would get an XP bar that never fills. Copy `LeeroyFixes.toc` and `LeeroyFixes.lua` into
  `Interface/AddOns/LeeroyFixes` with the client closed.
- **Undo it** by putting the earlier two files back.
- **Tests:** `lua5.1 modules/mod-leeroy/addon/LeeroyFixes/tests/test_fixes.lua`, with the client's globals stubbed.

# Level data for 81-90

`data/sql/db-world/leeroy_level90_data.sql` gives `acore_world` the rows a level cap of 90 needs: XP per level,
class and pet stats, creature stats for 84-93, and the spirit regen and melee crit rates. The worldserver applies it by
itself at its next start, as it does every `.sql` under a module's `data/sql/`. It does not raise the cap.

- **Change it** in `tools/level90_data.py` and run that; it needs no database. `--check` says whether the committed
  files are current. It grows every value from `tools/level90_seeds.json`, the rows up to 80 (creatures: 83).
- **Undo it** with the worldserver stopped: remove the file from `data/sql/db-world/`, then run
  `data/rollback/leeroy_level90_data_rollback.sql` on `acore_world` by hand.
- **At cap 80** the XP, class and pet rows are ignored and no spawned creature is above 83. The crit rows do act at
  once: the core looks crit and dodge per Agility up by the character's own level, so a druid, shaman, warlock, priest
  or hunter already above 80 drops to the rate its level 80 row implies.

**Items.** `leeroy_level90_items_<dungeon>.sql` holds a dungeon's items, first Blackrock Caverns' 29 normal-mode ones,
then Throne of the Tides' 21 (its three trinkets have no main stat, which the rules refuse, so they are left out),
then Temple of the Jade Serpent's 15 (item level 410 at its own required level 85; not released yet),
then The Stonecore's 19 (item level 316 at required level 81; four trinkets without a main stat and two items that
are no gear are left out; Tear of Blood has a stock healer's proc; not released yet),
then The Vortex Pinnacle's 19 (item level 316 at required level 81; a trinket without a main stat is left out; not
released yet), then Stormstout Brewery's 12 (item level 410 at its own required level 85; two quest items that are no
gear are left out; not released yet).
They keep their real ids, names and item levels, but their stats, damage and armour follow our own curve
(`tools/level90_items.py`), and each looks like a stock item. The rows alone drop nowhere: the dungeon needs loot rows.

- **Add a dungeon** as a batch file in `tools/level90_items/` (bosses and their drops, each item's role and look), then
  run the tool. It needs MoP Classic's own tables, which are not in this repo. It refuses what it has no rule for, such
  as sockets, and any id already taken.
- **The client** needs the same `item_dbc` rows in its own `Item.dbc`, or the items show as question marks.
- **Never delete an item's rows** once somebody owns one. Stop the loot instead.

**Battleground and arena brackets.** Levels 80 to 90 share one bracket on every map, so he can queue with a level-80
group. The rows are mod-individual-progression's (`pvp_brackets.sql`, `patches/mod-individual-progression/0003`). That
file no longer drops `pvpdifficulty_dbc`, only its own rows 1 to 113, so Slavery Valley's rows 114 and 115 survive when
it runs again. Those two were added to the live database by hand and are in no SQL file: a new database has no Slavery
Valley bracket. `data/sql/db-world/leeroy_level90_brackets.sql` widens row 115 where it exists. It runs once, so an SQL
file that adds the row later must give it a maximum of 90 itself. `scripts/tests/test_pvp_brackets.py` runs all of it.

# Cataclysm dungeon scripts (`src/Dungeons`)

Scripts for Cataclysm's 5-mans, ported from the Cataclysm Preservation Project (GPL-2.0-or-later, based on TrinityCore).
The maps, creatures and spells they need are local data and not in this repo, so without them the scripts do nothing:
they are bound by name to rows of `acore_world`. **Until those rows are installed, every worldserver start logs one
`Script named '...' is not assigned in the database` error per script.** That is expected.

- **`CppCompat.h`** holds what CPP's core has and ours does not. Use it for the next dungeon. Its `Appearing` runs
  CPP's `JustAppeared()` once in each life (`src/Lib/LeeroyCppAppear.h`): our core calls both `InitializeAI()` and
  `JustRespawned()` for a creature that enters the world.
- **Decisions that need no game objects** live in `src/Lib/LeeroyBrcPolicy`, `src/Lib/LeeroyTottPolicy` and
  `src/Lib/LeeroyStonecorePolicy` and are unit-tested.

**Blackrock Caverns** (map 645, `src/Dungeons/BlackrockCaverns`), normal mode. Where it differs from CPP on purpose:

- The Torturer, Sadist, Mad Prisoner and Crazed Mage cast their spells at an enemy. CPP casts them at the creature itself,
  which an enemy-only spell refuses, and never handles the Sadist's own events. Their two thrown spells look for somebody
  5 to 15 (10) yards away. The Crazed Mage keeps the Mad Prisoner's spells: no source names its own.
- Trash stops channelling when it is pulled. The 4.3.4 interrupt flag that did this does not exist in 3.3.5a.
- The instance decides when Raz the Crazed appears. Our core resets a boss on every wipe, and CPP's Rom'ogg would call
  another Raz each time.
- The quest triggers and the shortcut portals are left out.
- A boss calls its helpers (Corla's zealots, Beauty's puppies, Obsidius's shadows) once when it appears, not at each
  reset: our core also resets a boss as it leaves after a wipe.
- Corla's beam hits the player nearest to her source in it (1.5 yards either side of the line to the zealot), else the
  zealot. Our core has no 4.3.4 cone for it.
- Obsidius can be fought once the seven wardens around him are dead, or once Raz has reached him. CPP counts the deaths
  and forgets them at each reset, so one wipe or a restart locked him for good. He looks a second after he appears,
  and again at each warden's death.
- Karsh throws Burning Metal at whoever he fights when his armour cools, instead of the lava spouts 3.3.5a cannot show.
  It cools only in the fight, not at his death or as he leaves.
- Beauty's puppies never call her in on normal, also after a wipe (CPP sets that once; our core clears it after every
  fight). A Magma Spit taken off when the fight ends does not splash.
- A boss that wins or dies takes its lasting auras off the players (`Leeroy::Brc::PlayerAuras`).
- Left out: the heroic achievements with Crepuscular Veil, and the sounds and spell visuals 3.3.5a does not have. The
  heroic branches are ported but nothing reaches them.

**The encounter record.** Each pull, wipe and kill logs one line, with players alive and player deaths since the pull:
`brc_encounter boss=romogg|corla|karsh|beauty|obsidius event=engage|wipe|done ms= alive= deaths=`. A boss finished by a
command has `ms=0`.

**Throne of the Tides** (map 643, `src/Dungeons/ThroneOfTheTides`), normal mode. Where it differs from CPP on purpose:

- The instance saves how far the opening events have gone and how many Tainted Sentries are dead. After a restart the
  corridor, the broken coral, door 4 and a living Commander Ulthok come back as they were.
- The instance kills each Unstable Corruption itself (CPP's Quiet Suicide has no 3.3.5a spell): 1 to 60 seconds after
  its first spawn, then 60 seconds into each life. The fourth sentry's death opens door 4 and ends the group's respawns.
  The corruptions still alive stay, as in CPP.
- The scripts ask the instance to move the opening events on, and the instance alone decides whether they may.
- Ulthok, a summon, comes back at home 30 seconds after a wipe through the core's own evade, so the instance does not
  summon a second. His phases are 1 and 2: CPP's phase 0 matched every phase.
- Naz'jar holds still at the centre while her shield is up (3.3.5a's Waterspout does not root), and counts her two
  shields again after a wipe.
- Squeeze and Enslave take an engaged member who is not the tank, alive and not charmed. Enslave also needs another
  member to stay free, and lets go after 20 seconds or at half health. Nobody takes the charm or its strength into or
  out of the instance, nor through a logout: a login outside it takes them off.
- Erunak Stonespeaker and Mindbender Ghur'sha are ours: CPP has no script for them. Ghur'sha waits hidden on Erunak
  until Erunak is down to half his health, then lets him go and fights. A wipe on Ghur'sha brings both back and starts
  over; once Ghur'sha is dead, Erunak stays friendly, also after a restart.
- TDB keeps Ghur'sha, Neptulon, Ozumat and the Faceless Sappers out of combat
  (`CREATURE_FLAG_EXTRA_CANNOT_ENTER_COMBAT`). Ghur'sha's release and Neptulon's reset lift it, so Ghur'sha fights and
  Ozumat's adds go for Neptulon. Ozumat and the sappers keep it, as in CPP: they are never in combat, which their spells
  and the players' damage do not need.
- Agony is no channel in 3.3.5a: Ghur'sha holds it for six seconds, and any spell that interrupts ends it. Absorb Magic
  heals him by the magic damage it takes. Mind Fog sits under a random member for a minute.
- Ozumat holds still where CPP's vehicle held him, within reach of the floor, and cannot be targeted until the waters
  are cleansed. The blow that would kill him ends the encounter instead, as in CPP: the cache, the encounter credit, and
  no kill XP (the dungeon's XP is tuned on the three bosses who die). Neptulon then leaves for good.
- Neptulon's gossip is in the script. If he dies, or every player does, everything goes and he is back 30 seconds later.
- The Behemoth's Shadow Blast is a jump.
- A boss that wins or dies takes its lasting auras off the players (`Leeroy::Tott::PlayerAuras`); Ozumat's go with the
  blow that beats him.
- Left out: the vehicles (Ozumat's, Squeeze's, Neptulon's grab), the camera, the teleporters, the falling rocks, the
  heroic waterspouts and achievements, Ulthok's whispers and voice spells, and the paths of the floor adds.

**The encounter record.** As Blackrock Caverns': `tott_encounter boss=nazjar|ulthok|ghursha|ozumat
event=engage|wipe|done ms= alive= deaths=`. Also `tott_progress from= to=` (the opening events), `tott_sentry dead=`,
`tott_enslave player=`, `tott_enslave_end player= ms=` and `tott_agony_interrupted spell=`, with ids and counts only.

**The Stonecore** (map 725, `src/Dungeons/Stonecore`), normal mode. Where it differs from CPP on purpose:

- Slabhide's intro waits for Corborus's: CPP lets a player who reaches its trigger first start it, which strands
  Corborus behind his door. The instance saves how far the event has gone through `Lib/LeeroyStonecorePolicy`.
- Corborus and Slabhide are the instance's summons: a boss that wins goes for good and the instance summons it again
  30 seconds later, at the spot the event has reached, and only while none is in the world. After a restart it summons
  the ones that are not dead. Ozruk and Azil stand in the rows and come back 30 seconds after a win, as in CPP.
- Millhouse and his two formations are found by entry, formation and spawn id, not by stored guids. At Corborus's
  intro they go for a week, and any that the map creates again after it go at once, also after a restart.
- The two teleporters are area triggers (30002 at the entrance, 30003 in Slabhide's room) that answer once Slabhide is
  dead. CPP's teleporter creatures and their spell clicks are not in the rows.
- No vehicles (3.3.5a has none of these). Ozruk's eight Bouncer Spikes stand 3 yd round him and follow him, and go
  before Shatter. Force Grip stuns its victim where they stand for as long as Azil channels it and hurts them every
  1.2 s; she is interruptible only then, and her other abilities wait for the channel. The three Seismic Shards rise
  25 yd where they are summoned and hover; each launch sends the next one at its target's spot, and it goes a few
  seconds later. Earth Fury lands Azil on the floor beside her dais, where melee can reach her and her chase has a
  path, rather than on top of it.
- Slabhide can be brought to 1 health in the air but dies only on the ground (CPP's rule, kept in the policy).
- A boss that wins or dies takes its lasting auras off the players (`Leeroy::Stonecore::PlayerAuras`).
- Left out: the heroic Crystal Shards, Crystal Storm, Paralyze and Rupture, Twilight Documents, Anchor Here (Millhouse
  sets his home himself), the Winter Veil hat, Millhouse's knockdown emote, and the scripts for the Crystal Barrage
  aura and the vehicle shard launch.

**The encounter record.** As Blackrock Caverns': `sc_encounter boss=corborus|slabhide|ozruk|azil
event=engage|wipe|done ms= alive= deaths=`, with ids and counts only.
