# The Living Poison hall

Living Poison (npc 16027) walks south in three lanes through the hall between Patchwerk and Grobbulus in Naxxramas and
blows up on whoever it meets. These cases play a raid's way through it with the habits that mod-leeroy gives a filled
raid, and say whether anybody is hit, left behind or raised in a slime's way.

| Command | What it does |
|---|---|
| `realm --layout <layout> poison-acceptance --case <case>` | one case, 3 runs by default (`--runs N`) |
| `... gate-campaign --gate poison-<case>` | consecutive passes on one immutable candidate; not for `clouds` and `follow` |

**How to read a result.** The case passes only if every run passes; fewer than 3 runs is a sample, never a pass. Every
case but `clouds` and `follow` also needs a slime seen near the party, mod-leeroy's own `living_poison_minute` windows
for the measured instance with hazard samples from aware bots, at least 20 samples and a continuous world tick; anything
missing is a plumbing failure, not a pass. One crossing can pass by luck: judge a candidate over several runs of each
case. The whole Naxxramas clear is not claimed, and the cases are mechanic checks of the hall, not DPS or healing
parity.

## The cases

The synthetic owner (`Dojomaster`, the guild's online human) leads a raid group of nine geared bots in Naxxramas
(10-player normal) with the raid habits mod-leeroy gives a filled raid, mod-leeroy is enabled for the synthetic guild
with its hazard job and group rez, Smart Rest is on (as the live install runs it) in the `rest` case only, and the
elected tank leads with `dc on`, sent to every member as party chat sends it. The core's own lane table sends Living
Poison (npc 16027) south from three points on the hall's north wall, one wave every 5 s in each lane, across the strip a
clear walks, rests and rezzes in on its way from Patchwerk to Grobbulus. Everything up to Patchwerk is set DONE and
Patchwerk killed as setup, never earned, so the clear's next boss is Grobbulus and its route is the lanes.

| Case | Stimulus, once `dc on` leads | Pass |
|---|---|---|
| `cross` | none: the party starts between the first two lane heads, the corridor's trash already dead, and the clear walks the lanes | no hit event, no death of any kind, every member reached the lanes' ends (y <= -3162) alive within 45 s of the leader (a 20 s food-cheat drink, the walk and a margin), judged from the fixture's per-member snapshot kept through cleanup |
| `rest` | four members hurt to 30% and every caster drained to 5% mana, so Smart Rest latches the whole party halfway down a lane (120 s) | Smart Rest latched and its first rest held at least 10 s (two waves of every lane pass any point in 10 s; the stimulus' food-cheat recovery holds a real rest about 20 s); no hit, no death of any kind, and while that first rest holds at least 90% of member samples within 12 yd of where each member stood when it latched |
| `rez` | one member killed where the party stands in the lane, then `dc off` | dungeon-clear was off once the body lay, no hit, no death beyond the staged one, the body is raised, and every rez group rez STARTED (prepare succeeded) had its caster outside each slime's 5 yd blast along its walk for the spell's own cast time; refused prepares and playerbots' own rez casts are counted and reported (refusals by reason). The set passes only if group rez started a cast in at least two thirds of its runs (2 of 3, 4 of 6) |
| `rez-dc` | as `rez`, with dungeon-clear leading throughout | outcome only: no hit, no death beyond the staged one, the body is raised, whoever cast; every start is counted (dungeon-clear's own rez casts with its caster in a lane), none is judged |
| `rez-solo` | the party waits on the clear's way out of the hall, about 66 yd from the rez case's body spot in the middle lane; that member is moved there and killed, then `dc off` | the `rez` rules, plus: group rez started at least one cast (`group_rez_exercised`), the body was up within 35 s of falling, and the raise is group rez's: a paired group rez start on the body whose cast completed at most 0.5 s after and at most 3 s before the raise |
| `clouds` | the humanizer's urgent case, away from the lanes (see below): no clear; the party fights a summoned training dummy (31146) on the clear's way out of the hall, and Grobbulus's real poison cloud (16363) is set under every living member every 10 s, 8 times | no death, every exposure answered (each member left each cloud while its poison was on), 8 rounds placed with no summon refused, the cloud's poison seen and the fight kept up; no slime or `living_poison_minute` is needed |
| `follow` | the humanizer's follow case, farther from the lanes (see below): no clear; the members take the owner's addN habits (stock follow under him, the arrow formation), and in Patchwerk's room he walks a leg of about 15 yd, stands 8 s and walks the next, 8 legs out and back | no death, members followed his legs (at most 2% of the starts from rest never moved before the next leg), all 8 legs walked, no fight and no slime within 70 yd of any member; no `living_poison_minute` is needed |
| `lead-cross` | the owner's own lead (see below): no clear; the members take his addN habits and stand where the core's clamp toward him stops them against the trench's ledge, lane 1's slimes within 20 yd; he stands across the trench 10 s, then walks to (3050, -3136), unattackable | no hit, no death, at least 5 members against the ledge when the lead began, no member held still while stock follow wanted it to move more than 3 s in a row (nor by mod-leeroy's own `hold_max_ms`), every member within 10 yd of him within 15 s of his stop |

## The setup

The setup kills the corridor's trash only (a pure bounds rule, `DojoPoisonGeometry.h`, with its own native tests: no
boss, Grobbulus and Gluth included, is ever killed, and the verdict requires exactly the intended encounters DONE
afterwards). It sets the encounters before Patchwerk's wing DONE as `DojoNaxxPass` does (script indices 3-8 and 10) plus
Gothik (11), so dc does not detour to him, and kills Patchwerk (0) as setup, with the completed-encounter mask 0x2ff
(bits 0-7 and Patchwerk's 9); Thaddius (9) is not touched. With Patchwerk alive dungeon-clear's target would be him, and
the crossing would not match live. The fixture reads back that his spawn is loaded and no living Patchwerk is left
(`patchwerk_dead`); a run without it is a plumbing failure. A rez's cast time is read from the spell's own
`CalcCastTime`, since the prepare hook runs before the spell computes it.

The report keeps the native counts (poison hit events and damage by slot, deaths with the killer entry, raised bodies,
rez casts with their slime distance, exposure samples, spread, park fraction) and the log counts side by side. A build
without the fix is expected to fail: its numbers are the baseline.

## The rez cases

`rez` sends `dc off` once the body lies, as `rez-solo` does, since dungeon-clear's own rez would reach the body first in
nearly every run; `rez-dc` keeps it leading. `rez` keeps the party at the body, so playerbots' own rez (within 57 yd and
in sight) can still win it: a run where group rez started no cast passes unexercised, and the set (gate and campaign)
needs at least two thirds of its runs exercised. Each run reports `group_rez_starts`, `dc_rez_starts` and
`group_rez_exercised`, and the gate and campaign lines say how many runs exercised group rez's start check, and how many
`rez` needed. A start is group rez's when its `dojo_poison_rez_start` line is the latest earlier one with the caster
guid, body guid and spell of group rez's own `group_rez_cast` line; a cast line without such a start, or a start that
the log and the observation do not both carry, is a plumbing failure. Each start line also carries `slimes=` and
`walking=`: the distinct live slimes the fixture judged it by, and how many of them were walking, to set beside
mod-leeroy's `group_rez_scan` line for the same cast.

`rez-solo` makes group rez the only rezzer, so its start check, lane bands and walk to a cast spot run in a world. The
fixture sends `dc off` the moment the body lies. Playerbots' own rez needs no switch: it only looks for a dead member
within twice its `SpellDistance` (57 yd) and in sight, while group rez walks a rezzer in from up to 100 yd and holds its
AI while it walks. So the party waits about 66 yd away, on the clear's own route out of the hall (the cross runs walked
through it), and the owner stays within playerbots' 100 yd auto-release distance. The lanes, Patchwerk's death and the
corridor are as in the other cases; the rezzer walks into the lanes to the body.

The fixture reports `solo` (dc off, the nearest other rezzer's distance to the body when it fell, as playerbots measures
its reach, and that reach), `raised_ms`, and for each start how far its caster walked from where it stood when the body
fell and its distance to the body. The log counts carry each `group_rez_spot` line's yards. A run that did not isolate
group rez is a plumbing failure, never a verdict on it: dc still on, a rezzer within the reach when the body fell, or
any start that is not group rez's (a walker group rez released for a passing slime could still start its own rez).

The 35 s bound is the slowest raise of a hall replay with dungeon-clear off (12 s, rezzers beside the body), plus the
walk-in at the 7 yd/s run speed taken whole (66 yd, 10 s, since a cast spot can lie past the body), plus two lane waves
(10 s) for a start refused for a passing slime, plus 3 s for group rez's 1 s pass, the walk-in hold and the accept. The
raise is tied to the cast so that a body that came up another way (a corpse run, a self-rez) after an interrupted or
refused group rez cast never passes: the fixture's clock moves once a world tick and a cast never ends before its
prepared cast time out of combat (0.5 s early), and the dead bot accepts on its next AI tick (the receipts show 92-112
ms; 3 s covers a slow or held tick). The report carries `group_raise_lag_ms`. The core refuses a rez accept during the
corpse-reclaim delay, and playerbots holds the accept until it ends, so at the stock `Death.CorpseReclaimDelay.PvE = 1`
every body comes up long after the cast. The window stays as it is, because it is what ties the raise to the cast; the
training rules set live's `PvE = 0` instead (no delay, so the accept follows the cast as on the old core), and a raise
with no cast before it still fails.

## The clouds case

It shows the humanizer's urgent delay on hazard exits in a world, with competing stock strategies on, which no other
case makes act: Living Poison walks (its exit goes at once), and a mechanic the responder answers once it has landed
never waits. A static ground zone with no landing deadline is where mod-leeroy's hazard exit waits the urgent delay
(`HazardJob`'s `ExitWaits`). Grobbulus's poison cloud is such a zone, and the real one: npc 16363 with its own script,
aura 28158 a second after it appears and Poison 28241 on everything within a reach that grows from 2 yards (0.25 a
second); stock's avoid aoe skips it (its radius is past `Playerbots.MaxAoeAvoidRadius`), so mod-leeroy's `LargeHazard`
rule is what sees it. The setup is the other cases' (Patchwerk dead, the corridor clear); then the party stands on the
clear's way out of the hall (the `rez-solo` spot, about 50 yards from the lanes' ends, where no slime comes), with no
clear, attacks a summoned training dummy with playerbots' own attack (as mod-leeroy's dummy trials do) under
mod-leeroy's raid habits, so stock combat strategies compete wherever a member fights. The hazard exit itself needs no
fight (mod-leeroy adds the non-combat avoid aoe to every aware member, and healers in Naxxramas stay out of a fight with
a dummy that hits nobody), so the case starts once every member is present, alive and within 20 yards of the spot (after
3 s); the shares of member ticks in combat and fighting the dummy are covariates in the receipt, never a gate. From 3 s
and every 10 s, a cloud is set under every living member, 8 rounds; each goes after 8 s. The run loads no mechanic
table: the responder would answer a landed cloud at once and never wait, and the case is about the hazard exit's own
urgent path. Each exposure (one cloud under one member) times two things from the cloud's poison, sampled every world
tick: the member's reaction, to its first move out of the cloud (a movement spline begun since the poison began whose
destination lies outside the cloud's current reach, or a displacement that leaves it more than 0.5 yards farther from
the cloud's centre: cue to first movement, as his own dodge is timed; a melee chasing the dummy or a caster's step that
stays inside or closes in is not one, since the urgent delay holds only the move out), and its exit, to its first step
out by the cloud's own hit test (`IsWithinDist3d` with no extra distance, as its spell script's target filter). The exit
includes the walk to the edge; the fixture also keeps, for each exit, the exit less that walk at the member's run speed,
an estimate of the reaction for runs whose world tick is too coarse. A member already moving out when the poison began
has no reaction to time (`moving_at_start`, reported apart). Pure accounting in `DojoPoisonGeometry.h` (`CloudSample`,
`CloudEnd`, `MovesOut`, `MovingOut`, `CloudMoveOf`, `CloudJudged`) with native tests. An exposure begun with the member
inside ends answered (it stepped out), stayed (it never did and the cloud expired), lost (the cloud went early: raid AoE
can kill it, no verdict) or died; one the member was already out of when the poison began is clear (no answer, so no 0
ms in the quantiles), and one whose poison never began is unstarted. Only the exposures begun inside and not lost count
toward time inside, walks back in and reactions, so every ratio covers the same exposures. The observation's `clouds`
block gives each member's exposures by outcome, how many began with it inside, its exits (each one, and their sum and
sum of squares), its moves out (moved, still, moving out at the start, and each one), its exit estimates, its walks back
in, its time inside and the poison's hits on it. The case fails when members stay in over 2% of the exposures (a channel
such as Divine Hymn holds a member where it stands, and a hazard exit never interrupts a cast for a zone that stays);
more than 2 clouds that never started their poison, a round short or a refused summon is plumbing.

## The follow case

The humanizer's follow delay (`HumanizerFollowHolds`) never acts in `cross`: it has one door, mod-leeroy's hazard filter
answering playerbots' own follow (`SafeFollowSpot`, from `FollowAction`'s formation spot, patch 0011), and the crossing
never opens it: the fixture gives the members a filled raid's habits, which take stock `follow` away, and dungeon-clear
walks them behind its tank with its own follow; the owner is set down beside the leader, never walks; and the delay
stands down whenever a walking hazard is in the member's snapshot (`FollowWaits`), which every slime in the hall is.
`follow` opens it. The members take his addN habits (mod-leeroy's own `RaidHabits`: him as master, stock follow, the
arrow formation), there is no clear, and once the setup has killed Patchwerk the party is set down at the start of a
walk through his room on the clear's own way (the cross runs walked it), every point of it at least 85 yards from each
lane (`DojoPoisonGeometry.h`'s `WalkPoints`, with a native test: the hazard job's 70-yard scan plus the formation behind
him). The owner, the fixture's player, is moved by the server as his client would move him (a run to each point): from 5
s he walks a leg of about 15 yards, stands 8 s once he is there and walks the next, 8 legs out and back. The run loads
no mechanic table. Each leg times every member that stood at rest when he set out to the tick that first sees the member
move (a new movement spline that ends more than half a yard from where it stood, or a displacement of more than half a
yard; a facing turn, the humanizer's own nudge among them, is neither), twice: from the world tick of his first step
(`setout_ms`), and from the member's own fall-behind (`fall_ms`), the last tick before that move on which stock follow's
own test turned true (its formation spot, unfiltered, farther than the formation's stop: `GetDistance(spot) >
GetMaxDistance()`, the test the humanizer's gate arms on). On the turnaround leg his reversed arrow sweeps a healer's
spot back through it, so its gate re-arms; the start is timed from the last fall-behind. A member still walking in from
the last leg is not timed (`moving`); one that never moved with its spot still beyond the stop at the leg's close is
`still`; one whose spot came back inside the stop and stayed (or never left) is `arrived`, neither still nor timed; one
that died is `lost`. A spot that comes back inside the stop resets the humanizer's gate, so no fall-behind stands until
the next one: a move seen in between is no follow start (`fall_ms` -1, untimed, its outcome still counted). A member at
rest but still beyond the stop when he sets out never reached its spot in the last leg, so its gate armed there: that
start is `carried` (its fall-behind is the set-out; its spot coming back inside ends the carry). The tick that sees the
move reads the world after it, so it never ends a hold or a carry. Each closed start also records what kept the member
busy (bits for seated 1, drinking 2 (a drink's aura, which a stand removes), casting 4, channelling 8): at its
fall-behind (`busy_fall`) and over its hold (`busy_hold`, every kind seen on the ticks from its fall-behind up to, not
including, the tick that sees its first move, or to the leg's close if it never moved; `busy_last_ms` the last such
tick, -1 none). The move's own tick always reads free (moving clears a seat, and no cast-time spell is cast while
moving), so it is never read. It also records the casts and channels begun in that hold (`casts`: spell and ms, the
first 4; `cast_count`). Pure accounting in `DojoPoisonGeometry.h` (`FollowBegin`, `FollowSample`, `FollowEnd`,
`FollowOwnMs`, `FollowBusy`, `FollowAtRest`, `FollowMoves`) with native tests. The observation's `follow` block gives
the legs walked and each leg's walk, each member's starts by how they ended, its first moves from his set-out and a
record of each start, and the member ticks in combat; each body's `last_action` is the tail of playerbots' action buffer
(its newest entries). A walk short of 8 legs, a fight, a slime within 70 yards of a member, or no start from rest at all
is plumbing; members that never followed over 2% of the timed starts (arrived legs out) fail the case. A block from a
build before the fall-behind fix (no records) is still read, from his set-out only.

## The lead-cross case

It looks for a party that stands at the hall's ledge while the slimes walk, as the owner's did on 2026-12-19.
Mod-leeroy's hazard filter had answered playerbots' own follow with the bot's own spot because the navmesh cut every
straight leg toward him: from a spot against a ledge, the core's raycast comes back `INCOMPLETE` on that whole ray. No
other case can show this: dungeon-clear leads `cross`, `rest` and `rez-dc`, so follow never asks for the spot, and
`follow` keeps 85 yards from every lane. In `lead-cross` the members take his addN habits (as in `follow`), with no
clear. Once the setup has killed Patchwerk:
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
  refusal to the lead;
- mod-leeroy's own lines show no navmesh refusal: no path cut short (`path_rejected` with `PATHFIND_INCOMPLETE`, 4,
  in `rejected_types`). The fixture's probe takes only the filter's first candidate, while the filter tries six, so the
  filter's own lines must show the refusal too;
- on a build that logs `yielded`, its moving leg gave no walk back (`yielded` 0): the run never showed the fix's own
  effect (the PM's bar, 2026-12-20: both the cut and a yield, where a build can log one). A build from before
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
- and, since the fix changes how the exit judges every walk under way (the rest of its path), `cross`, `rest` and
  `rez-solo` at 3/3 each and `rez` with at least two thirds exercised, 0 hits, on the same candidate.

fc56544b's own `mod-dojo` has no lead-cross fixture, so the baseline build is this case's `mod-dojo` and `dojo/`
with `modules/mod-leeroy` exactly as at fc56544b, committed as one local commit (record its hash with the receipt).
It compiles, since `RaidHabits` is there already. Its playerbots is the candidate's: the production series, then
the dojo's own.

**It has not reproduced live's hold yet.** Its four runs of 2026-12-20 were all plumbing: mod-leeroy logged no
`living_poison_routes`, so its moving leg never engaged. The filter's snapshot did not see lane 1's slimes from the
clamps, where live's did on 2026-12-19, and why is still open. Until it is found, the fix is judged on `cross`, `rest`,
`rez` and `rez-solo`, and on mod-leeroy's own hold counters live.
