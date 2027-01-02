# The gate of the Temple of the Jade Serpent

Its judge, its observer and its stimuli.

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
