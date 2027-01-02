# The training ground

It records every boss pull of his raids and the guild's offline raids in `mind.db` (the `tg_` tables),
checks what each member did, and says what killed the raid. On top of that evidence it tries tactics in
offline raids, runs a nightly rotation lab on target dummies and plans who takes over what worked. Members' bodies are
changed only through journaled commands that are taken back.

The switches are in `[training]` of `mind.toml`, read at start and on by default:

| Key | What it does |
|---|---|
| `enabled` | the whole training ground |
| `telemetry` | native records pulls, as the overhead gate allows |
| `act` | the evidence may change a member's tactics, at the earliest 28 days after the first pull |
| `experiments` | tactic trials in offline raids; needs `act` |
| `lab` | the nightly rotation lab on dummies |
| `spread` | on Sundays: plans which members should take over a setup that proved better (healing only so far); needs `act` |
| `benchmark` | weekly raids by a rival guild, to compare with |
| `lead_voice` | urgent callouts by the raid lead |
| `playbooks` | scores the [raid playbooks'](../raidplay/README.md) checks; the responder needs it |

Windows, counts and thresholds (`observe_days`, `lab_*`, `benchmark_*`, `gate_*`) are in `config.py`,
class `TrainingConfig`. Native has switches of its own, `Leeroy.Telemetry.Enable` and
`Leeroy.Training.Enable`. Turning a switch off is no proof that every body is restored: keep journals and
pending receipts until the cleanup is confirmed.

Commands, all `python -m leeroy_mind training <command> --data-dir <mind-data>`:

- reading, also while the mind runs: `status`, `gate`, `report`, `trials`, `cards`, `lessons`, `lab`,
  `hurt`, `fixes`, `debrief`, `voicecheck`, `spells check`;
- writing, only with the mind stopped: `rescore`, `rollback`, `stock`, `lab-clear`, `gate --reset`.

## The pull ledger

The training service (`service.py`) attaches
the ledger to the mind. The ledger accepts parsed training events through
`Ledger.on_event`; the service calls `Ledger.on_connection` at connection changes
and `Ledger.expire` periodically. No command, model, game connection, or live database is opened by this module.

The `pull` header is the final marker. Counts must match distinct, valid member,
death, and track parts. Duplicates, overlaps, inconsistent owners, missing
parts, malformed arrays, and out-of-range samples prevent completeness. A
header seals the record even when incomplete; late parts cannot repair or
replace it. The database preserves the first committed pull ID across restart
and replay, including an incomplete receipt and already-pruned tracks.

Sparse tracks retain actual sample seconds in `at_s`, aligned with every
nonempty data array. Array position alone is not elapsed time. Missing seconds
are never fabricated as zero positions or continuous living intervals. A
cast-only boss track has no positional samples. Downstream checks must join
tracks by `at_s` and require consecutive observed seconds for duration rules.

Assembly allows eight pending pulls, forty members, eighty detailed deaths,
1,200 samples per entity, and 600 points per wire chunk. Sparse chunks may
number up to 24,600 per pull; the aggregate pending points and chunks are
capped at twice one maximum pull. A bounded tombstone set rejects recent late
parts. Orphans expire 600 seconds after their first local receipt, irrespective
of old wire timestamps. Connection changes discard partial assembly so two
socket epochs cannot manufacture a complete record. A fresh complete backlog
can still be ingested on the new connection.

The ledger retains up to eight sealed records for exact-header retry after
context or database failure. A process crash before persistence may lose that
buffer; a later complete retransmission can be ingested normally. After the
atomic write, callback failures are isolated. Callbacks are best effort after
commit: replay does not run them again, and a crash between commit and callback
delivery is not a durable work queue.

Run attribution uses the pull's start time, map, size, difficulty, and a known
instance binding. Historical raid rows provide backlog context. In-play
changes are timestamped and scoped to a raid; an old pull cannot take a newer
run's changes or unscoreable marker. The marker applies to the first successfully
committed matching pull; a failed pull's stale token cannot veto another retry
after a later pull consumed it, or delete a replacement marker. Receipt-time
persona roles and drunk/flask state are used only for a still-open matching run
with an encoder timestamp within 60 seconds of receipt, and labelled as such.
Historical roles use recorded tank/spec evidence; historical drunk/flask state
is `unknown`. The first-observation timestamp and exact run/context veto
consumption commit with the pull. An old backlog timestamp therefore cannot
bypass the observation period.

Completeness is separate from measurement provenance. Damage quantities are
requested before final core adjustments; spell attribution is best effort;
interrupt counters describe completed interrupt-spell casts. Those labels are
preserved unchanged. Independent deaths, casts, elapsed time, and observed
positions remain available; incomplete or aborted pulls and non-fight steps
never become scoreable. Future metric producers must apply the per-metric
restrictions documented in `store.py` and the C++ training README.

## The overhead gate

Recording costs the worldserver time, so the gate compares recorded and unrecorded fights before
anything may act on the evidence. While it is in `ab` it measures his raids (raid nights and the add-command
groups the raid night adopts) as well as offline raids. Each kind keeps its own
per-family parity counter (`tg_gate:family:<map>:<difficulty bits>` for offline
raids, `tg_gate:family:his:<map>:<difficulty bits>` for his) and its own
`tg_perf` rows; the verdict pairs an armed and an unarmed fight only within one
kind and one boss context, so his presence can neither stand in for telemetry
cost nor hide it. The fail-closed verdict is unchanged: the mean of at least
`gate_pulls` differences (each one boss context within one kind, so a boss
measured in both kinds counts twice), `passed` at most `gate_max_ms`, `failed`
final, after which nothing is armed. The pass time is saved (`tg_gate`
`passed_at`). Every reader of the verdict (the applier through the gate's phase,
trials, spread and the report's overhead milestone) uses the gate's one rule,
`gate.verdict_passes`: a finite mean at most `gate_max_ms`. The sign is not part
of it, so a passed gate with a negative mean (noise around zero) opens trials and
spread exactly as a positive one does.

`training_gate_waiting` reports raid count, paired and unmatched boss contexts,
the required context count and rejected fight receipts whenever those counts
change. A growing raid count alone is not progress toward a verdict: short
fights without two samples, incomplete routes, or visits to different raid
sizes/difficulties may add no pairs. When a boss terminal arrives late, the
writer discards stats whose native timestamp is after the fight ended; at
least two in-fight samples must remain. Existing receipt validation stays
strict, and invalid receipts are not repaired.

To finish a stalled gate, collect the missing opposite-arm measurements on
repeat visits to the same raid kind, map and difficulty, with comparable
machine load and enough fight duration for two 30-second samples. Inspect the
paired-context count after each visit. Do not substitute a raid-count cutoff,
mix his and offline runs, lower `gate_pulls`/`gate_max_ms`, or force `passed`.
The native rolling 500-world-update mean is a coarse load screen; differences
between unrelated nights do not isolate telemetry cost. A fresh controlled
comparison needs an explicit evidence cohort rather than silently deleting
old measurements or rerunning until a favorable mean appears.

A raid led by a bot sends dungeon-clear's muster naming the next boss, and
alternates by boss index as offline raids do. A raid he leads sends no muster,
so the gate musters itself at the run's start and after every finished pull. Its
parity slot is the kills so far plus the wipes since the last kill: a wipe's
retry falls on the other side, and each boss's first pull keeps its kill
position, so a repeated route puts every boss on the other side on the next
visit whatever the wipes. The same self-muster arms every pull of his lead once
the gate has `passed` (before, a raid he led was never armed).

A disarm never follows an armed pull's terminal at once: native drops a pull
whose epoch moves before it is confirmed and encoded. `record=false` waits until
that pull's header is stored or 10 s pass, and the sampler's ticker sends it;
arming is never held back.

While the gate measures, an armed pull of his raid is evidence only: cast-timed
callouts (`voice_lead`) and the combat-log facts in the lead's kill and wipe
calls (`facts.TalkHook`) wait for `passed`, and tactics still need the applier's
`passed` gate and observation month. Health notes a gate in `ab` with no new A/B
fight for 7 days (`training-gate`).

Before the gate passes, stored his and offline pulls are its sample, not every
pull. Bests and records are therefore claimed only from pulls that started
after `passed_at` (`store.full_since_ms`): the Realm's "faster than us"
(`realm/race.py` `_guild_best`) and the lead's "fastest kill yet"
(`facts.TalkHook`). Medians and descriptive counts may still use the sample.

## Untanked seconds

The generic `behind` (melee in the boss's front half for more than 30% of the
time) and `aggro` (a non-tank held by the boss for 2 s or more) checks leave out
every second nobody can tank the boss (`checks.untanked_seconds`): each observed
second the boss track names no player victim (not attackable, in the air, in the
other realm, holding no one), and with `[training] playbooks` each second of a
playbook phase marked `no_tank` ([playbooks](../raidplay/README.md)).
The `behind` share is of the remaining seconds. Pulls store checks version 3, or
4 with the playbooks; every stored pull below it is rechecked
once, by `rescore_stored` in the training ground's load step at the next mind
start (after the spell book loads, with him offline and no raid running) or by
`training rescore` with the mind stopped. A recheck zeroes the pull's old
`tg_failure` counts and writes the new ones. Each pull is its own unit and takes
the write lock before it reads (`score._write_first`, as `Store.write_first`): a
read-then-write unit on an older WAL snapshot fails at once with `database is
locked` when another connection commits in between. A pull whose lock another
connection keeps past `busy_timeout` is left as it was, logged
`training_rescore_deferred pull=`, and rechecked on the next pass. Tracks older than 30 days are
pruned at 04:30, so a pull rechecked after that has no positions: its `behind`,
`aggro` and `spread` failures become `*:tracks` coverage gaps, not passes.

## What hurt them

`python -m leeroy_mind training hurt [--context MAP:BOSS:DIFFICULTY|MAP:*:DIFFICULTY]
[--last N] [--kind his|offline|benchmark]` reads stored pulls (read-only, never
migrates): per boss context, newest first, deaths by the killing blow's spell,
the spells that hit cast members hardest (requested damage, ranked by share),
the failed mechanics the checks proved (`tg_failure`) and, for the boss's
avoidable effects in `mechanics.py`, which members the records show hit and how
often past the mechanic's allowance. The owner is left out of every section. Kinds default to his and offline raids;
`--last` keeps each context's newest N pulls. Only complete killed or wiped
pulls are read. Spell names come from the client's Spell.dbc (local files, no
database login); without it, from meta `tg:spell_names`, which the training
ground fills with the names of the spells its stored pulls name and of every
avoidable effect's spells. Its pass at each book load reads only pulls stored
since the last one (meta `tg:spell_names:rowid`). The console's Training tab
shows the same report for the 12 most recently fought bosses. Each context also
counts its trivial pulls (`trivial_pulls`, `trivial` by reason), see below.

## Trivial pulls

A pull is trivial when it is a kill with no recorded death (his included) and
either lasted under 10 s or he did at least 99% of the recorded boss damage
(`score.trivial_reason`; damage is requested, so this is a share, and his guid
is meta `human_guid`). A wipe, or any pull with a death, is never trivial, so a
wipe he carried keeps its score. A trivial pull carries no signal about the cast:
its checks are stored as usual, but it gets no score (`score` NULL,
`score_basis = "trivial"`), so it stays out of every score, the weekly report's
contexts, the coach and every farm status (listener, experiments, report, new
benchmark baselines, and spread, whose farm history and healer HPS skip it in
`spread._guild_pulls`). `hurt` and `fixes` still
read trivial pulls and label them.

## What to fix first

`python -m leeroy_mind training fixes [--since DAYS] [--no-logs]
[--native-log-dir PATH]` (read-only, never migrates) joins what hurt the cast
in his raids and offline raids (`tg_death`, recorded hits by avoidable
mechanics, `tg_failure`, and the native responder's `mechanic_response`
activations from the retained native logs) against the raid playbooks and
prints the top 10 (`training/fixes.py`). Each item names its class: `unnamed`
(no mechanic of the boss names the spell), `stock_claims` (the playbook says
stock playerbots handles it, yet it kills), `rule_fires` (the responder answers
it, yet hits continue; with its activations), `unhandled` (named, nothing
handles it), `threat_tank` (the boss's own melee killing blows, tank swaps,
`behind`, `aggro`, `tank_range`) or `throughput` (enrage, raid-wide spikes, `healer_oom`); its
deaths, hits, failures, pull count, wipes, trivial pulls and contexts. Items rank
by deaths times the pulls they showed in. A melee killing blow goes by its
killer (`tg_death.source`, a creature entry): the boss's creatures to
`threat_tank`, a mechanic's adds (its `adds`, or an adds check's `entries`) to
that mechanic, any other creature to its own `unnamed` item ("Melee by creature
N"). A proved check failure goes to the mechanic it belongs to: when several
mechanics share the check, the ones the check exempts drop out, then the one named
like the failure's key wins, then (for `spread`) a spread mechanic; never playbook
order. A failure still shared after that stays on its check (`candidates` lists
the mechanics; class `shared` unless they agree on one). A spell id the playbook lacks but
whose name a mechanic shares is its own `unnamed` item with `like` set, never
merged; `data_gaps` lists those and the stock mechanics with deaths. When one
spell id belongs to several mechanics of a boss, the one it lands as at that
difficulty wins, then the one the responder answers. Logs: newest first, at most
4 GiB and 120 s; an activation counts only when its whole logged second lies in
exactly one stored pull of that instance and the mechanic is in that boss's
playbook (the debrief's rule), and the counts are lower bounds. The console's
Training tab shows the same list ("What to fix first") from mind.db only,
without the logs' activations.

## The rotation lab

The lab (`[training] lab`) starts a night only after this process has seen a hello whose
`features` list `dummy_party_on_arrival` (`lab_runner.DUMMY_FEATURE`): the core disbands a one-member
group when its bot lands on another map, so a native that forms the party before the teleport fails every
trial. Against such a native the lab claims nothing, sends nothing and logs
`training_lab_native_unsupported` once; its reason reads `native_dummy_unsupported`.

A lab blocked on its current trial clears itself once native has said that trial let go of its bodies:
the trial's `dummy_cleanup` receipt (`released` or `restored`), or a hello from a worldserver that started
after the trial (`lab_recovery.recover_blocked_lab`, on the lab's next tick; `training_lab_recovered id=
trial= evidence= members=`). It ends the night exactly as the operator's `training lab-clear` does (no
result, every receipt kept, a summary with the halt as its reason, `recovered.by = "native"`) and releases
the lab's body claims. A member with a standing setup or a record that would not validate keeps the block
(`training_lab_recovery_refused reason=`, once per reason); any other block (no trial in flight, a mind-side
restoration) stays the operator's.

The lab reads its members' bodies in one snapshot (`TrainingPorts.holders_of`, `BodyLedger.holders_of`):
its eligibility pass over the cast, its "still ours" check and its preemption check. Never ask `holder()`
once per member there: each call reads every body source again, the whole Realm journal included, and that
can hold the mind's event loop for many minutes.
Discovery speakers and the weekly spread score pass also use one snapshot per eligible
cohort. Spread refreshes the selected recipients and sources together again immediately
before committing plans. Missing entries remain held; a batch never extends an old proof.

## Raid debrief

`python -m leeroy_mind training debrief --data-dir <mind-data>` prints a JSON
report for the latest completed `guild_raid` (the current raid if none has
completed). `--raid ID` selects an exact saved raid, including an open one;
an unknown ID never falls back to another run. The console's **Ops → Raid
debrief** uses the same report, cached for a minute. Boss sections expand with
the keyboard or mouse; older runs remain available through the command.

The command opens `mind.db` with `mode=ro` and `query_only`. It can run while
the mind holds its lock. It does not migrate, rescore, collect new telemetry,
change feature switches or connect to a service. Native logs default to the
data directory's sibling `build/bin/RelWithDebInfo`; `--native-log-dir PATH`
selects another retained log directory. Native timestamps use the server
host's local zone. Use `--log-timezone America/New_York` when reading copied
logs on a different host. Ambiguous DST seconds are rejected and reported.
Mind JSON timestamps must include an offset.

Evidence is deliberately separated:

- Exact `tg_pull.raid_id` records supply boss attempts, incomplete/aborted
  recordings, per-member spell hits, deaths, checker failures and missing
  check coverage. Damage is the training hurt report's **requested damage**,
  not actual health lost. Hits alone cannot prove someone stood in a hazard.
- `mechanic_response` supplies completed responder activations and bots issued
  movement. The report requires a matching map, instance, playbook mechanic
  and a unique pull containing the entire logged second. Boundary/overlap
  ambiguity remains unassigned. Repeated activations count move
  **participations**, not distinct members or successful arrivals. Periodic
  empty activations can be suppressed by native logging.
- Every retained `group_rez_blocked` reason/fence combination is counted,
  including comma-separated fences. These logs are rate-limited and lack
  boss/group identity. They and hazard observations stay in an **unassigned**
  section for the raid's time window; other groups may be represented there.
  Hazard maxima are reported samples, not distinct bots or actual damage.
- Offline `short`, `full_wipe`, stopping and terminal records require an
  explicit raid-to-native-command binding from the owned receipt or the
  locally produced `guild_offline_raid` result event. Discord events cannot
  bind a job. Mind stop/outcome records use their explicit raid ID. Bound
  result events and terminal logs may arrive up to an hour after the saved
  session close; that grace never extends the unassigned hazard/rez window.

RS, Ulduar, EoE and Big Bang use the playbook responder IDs. Twin essence
clicks, Valithria healing/portal actions and successful group resurrection do
not currently emit direct success telemetry: the report says **unverified**,
even if a boss died. Unpulled bosses are also shown as unverified. No empty
log section or incomplete recording is a pass.

Reads are bounded: 256 pulls, 10,000 rows per evidence table, 20,000 member
spell entries, 64 log files, 32 MiB and 12,000 log events; long/partial lines
are skipped. Offline timelines and unassigned responder rows show at most
256 records. Every reached cap is labelled. Paths cannot traverse links or
junctions, active logs open with rename/delete sharing, and file identity is
checked after opening. Output contains selected IDs, codes, counts and static
playbook labels, never raw logs/chat/payloads. The CLI has an eight-second
query/read budget and Ops four seconds with one worker at a time. Retention
gaps and suppressed records cannot be disproved, so log counts are always
lower bounds.

### Debrief proposals (`--propose`)

`training debrief --propose [--raid ID] [--combat-log PATH] [--proposals-dir DIR] [--min-episodes N] [--min-members N]
[--min-casts N] [--dbc-dir DIR]` turns one raid's evidence into a reviewable change to the playbook TOML and **never
applies it**. It reads `mind.db` read-only. The stored evidence (the debrief's per-boss spell hits, deaths by killing
blow and failed checks, mapped to mechanics by spell id) is always used; a combat log (the raid day's file in
`telemetry/combatlogs/`, or `--combat-log`) adds time inside hazards, casts, killing blows and a cross-check, and the
spell book (`--dbc-dir`, else from `mind.toml`) gives each spell's effect radius. It writes
`<data>/raidplay/proposals/<date>-raid-<id>.md` (the rationale: ids and counts only, with the evidence still needed)
and, only when a change stands, `.diff` (a unified diff against `raidplay/data/*.toml`; a stale diff of an earlier
run is removed), and prints a JSON summary. Local data, never committed.

- **Episodes** are one member inside a hazard: an area aura (a persistent or area-aura spell effect) applied to
  removed, else first to last damage tick. A debuff aura never counts as time inside.
- **Levers** (deterministic, no model), only keys native reads:
  - `radius` of an `avoid_ground` responder mechanic whose area is dest, caster, nearest, line or ring (not
    `cast_radius`, not a cone). It is widened by 1 yard at most, never past the spell's effect radius, and only when
    the stored radius is below that effect radius. A radius that already covers the spell leaves the time inside to the
    responder's latency and the walk: the cluster is classed `exit_latency` (native timing or the humanizer, not a
    playbook key) and lists the evidence that would be needed.
  - `respond_roles` of a `partial` mechanic: a role it leaves out is added when that role alone has 4 or more episodes
    by 5 or more members and its own median of at least 1.0 s inside.
  - Both need at least 10 episodes by 5 members from at least 3 casts across 2 or more pulls (`--min-*`).
- **Reader and flags.** The combat log is opened like the debrief's logs: no link or junction on its path (also checked
  for `--combat-log`, which must be a plain file), shared handles, an identity check after opening, a 128 MiB and
  2,000,000-event cap, an 8 KiB line cap and the command's deadline; a stop is noted under `coverage.log_issues`
  (counts are then lower bounds). `--min-*` must be 1 or more, and the propose-only flags without `--propose` are
  refused. A rerun overwrites the earlier files of that raid and says so in `overwrote` (no `--force`).
- A debuff's periodic ticks never make an episode (only an area aura's do); casts of one mechanic by one source within
  1 s are one cast; run-outs are measured only for casts with no player target (centred on the caster), worded by
  `handled_by`.
- Anything else is **not a playbook lever**, with its reason: stock playerbots handles it (`handled_by = "playerbots"`),
  the responder does not act on it, left in time, too little evidence, or the raid brain's interrupts.
- No post-raid hook: it is a CLI the PM runs after a raid, because a proposal needs a human to read it.
