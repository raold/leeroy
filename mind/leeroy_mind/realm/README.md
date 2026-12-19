# Recall holds and operator release

## Optional custom text exclusions

`mind-data/realm/blocklist.txt` contains custom words or phrases excluded from Realm speech.
A readable empty or comment-only file means no custom exclusions. The built-in real-name,
guild-name, group-insult, departure, flirting, output-quality and length checks still apply.
Missing or unreadable files and a missing cached guild name still hold Realm speech and fail
the `realm-screen` health check. Entries match whole words or phrases, ignoring case; lines
starting with `#` are comments. Changes to the file reload automatically.

This change needs a mind release and restart, with no migration or native rebuild. Health
reports an empty list as ready with built-in checks active. Rolling back to an older mind
holds Realm speech again while the file is empty. Existing entries and files are not changed.

## Skipped weapon rearms

A completed, successful rearm that names skipped members keeps a retry wish for each of
those members. Recall checks due wishes every second, queues at most sixteen per check,
and waits fifteen seconds between attempts for the same member. Normal online, ownership,
connection and queue admission checks still apply. A successful later rearm removes the wish.
The cache holds at most 512 members and clears when the connection identity is invalidated;
the ordinary periodic defaults pass remains the fallback after a restart or cache overflow.

If a later PvP leave skips or refuses a member, it cancels that member's earlier rearm
retry; a released leave reservation is not proof that the member left PvP or LFG.
Each retry uses a fresh command ID after a proved terminal result. Unknown outcomes keep
their existing holds and reconciliation, and PvP leave skips retain their existing backoff.
No native release or migration is needed.

## Lost ACKs and native restarts

A correlated terminal job takes precedence over a lost ACK. Once its transport
settles, a complete `bot_do` receipt or a done `realm_job` completes the action
even if the ACK timed out. Arrival order does not change the result. Failed jobs
retain their existing rules: proved no-change refusals free the manifest;
unproved failures stay `job_failed`, holding whatever native has not released.
Skipped PvP leave members retain their existing 600-second backoff. Mind startup also
rechecks older unknown rows carrying terminal evidence.

The timeout's `transport_unknown` callback is a non-final notice: Recall waits
for the job's real result, including across its periodic ticks. A terminal result
then advances the same rearm, leave or defaults chain in either arrival order.
A native terminal failure is delivered once even when ownership stays unknown:
a failed leave can retry its released members while retaining the others, and a
failed defaults receipt ends its chain without releasing unproved holds.
A done WG cleanup job also completes its WG root after the cleanup transport
settles, even when its ACK was lost, in either arrival order.

Every new dispatch records the adopted world's `started_ms` in its evidence.
A hello with a different, later process start proves that the old process's
in-memory reservations are gone, even if the wall clock stepped backward after
that process started. Settled unknown roots and positively acked dispatched roots
without terminal evidence qualify for ordinary rearm, ordinary leave, or
Recall's exact defaults command.
There must be no children, continuation, declared scope or conflicting evidence;
WG, ACK/result commands, guild growth and other kinds remain excluded. The hello
must match the current guild and owner. A hello from the same native process
does nothing. If the new hello arrives while a transport is still in flight,
its proof is rechecked when the transport actually settles.
If the release transaction fails, the queue keeps the hold and retries after five
seconds while the same adopted connection and process proof remain current. A
successful transaction ends retries; idle ticks do not rescan the journal. An
unrelated or malformed hello never supplies restart proof.

Recall's admissible `bot_do` is exactly `nc -bg,-lfg`, without a target, training
run or day permit. Native `Guild/BotCommands.cpp` owns that pending queue only in
memory; its `ChangeStrategies` route changes the current AI after restoring its
process-local play-style journal. This proof releases ownership, not the result
of the interrupted command. It does not authorize other `bot_do` shapes: training
mutations and their restoration bookkeeping, day fishing, and any persistent
operation's hold must retain their own completion evidence.

Such a root becomes `completed` with result `restart_released`, **not** successful.
Its permanent `realm:action:restart_released:<id>` receipt stores the hello start,
release time and complete prior row. Neither this row nor its receipt is pruned.
Health and Ops no longer count it as a hold, and `realm release` explains that it
is no longer unknown. No command is resent by this recovery: Recall decides its
next fresh command under its normal gates. A half-done rearm/defaults batch is
safe to reapply; a half-done leave must leave again under the existing recall
rules. This is the same process-start proof used by training's lab-clear.
The old unknown's generic backoff does not survive this proof; specific native
skip backoffs still do. A later contradictory receipt remains a conflict hold.

This recovery change needs only a mind release and restart, no migration or
native rebuild. Older native without `started_ms` retains conservative holds.
Unresolved rows written before dispatch process identity was recorded also stay
held: a dispatch wall-clock time alone cannot identify their native process.
An unknown legacy row can still be reviewed and released by the operator;
`realm release` continues to refuse dispatched rows. Health names a worldserver
restart for an eligible acked dispatched root and the release command for an
unknown root. Previously recorded restart releases remain readable.
Rollback to a mind version without these new evidence keys requires restoring
the pre-release database snapshot, as for the newer leave evidence below.

An ordinary `leave_pvp` can finish unknown while holding only part of its original manifest.
Native's failed `realm_job.released` is release proof for distinct members of that exact root.
The journal keeps the full original manifest and payload; its holder projection subtracts only
validated released members. Other policies/kinds, out-of-manifest values, duplicates, negative
ACKs and conflicting evidence cannot free bodies through this field. No stored root is replayed.

Native final readback waits up to 60 seconds for teleport or pending exit restoration. It then
skips a member only when the job provably never changed that body. Its own completed or pending
step, shared cleanup, scopes and continuations all count as possible changes. Changed members
remain held on failure. `realm_action_unknown` and `realm-holds` name `readback_guid` and a fixed
`check` code when supplied. A cleanup recheck fault the readback codes do not see (a Wintergrasp
queue, a training fence, an LFG proposal) is named by its own reason's code (`queue`, `owner`,
`lfg`, `offline`); native never sends a readback without one of the nine codes. The existing job
`guid` still names the step, not necessarily the member that failed readback. Logs contain ids,
codes and counts, never character names or text.

Release proof shows only that native no longer holds a body, not that it left PvP: native also
releases the members after the failing step, whose steps never ran. So a failed leave never leads
to rearm or defaults. Its released members that it did not skip, when they are fewer than its
manifest, get a new leave as a new command, as a named ack refusal's rest does (each retry strictly
smaller; a no-op for those already out), and only that leave's success rearms them and restores
their defaults. A whole-job refusal, or a failure that released everyone, ends the chain. The end
of that leave's hold hands none of its members back to defaults either (the recall's release
callback keeps them out for 60 s), nor a member a done leave skipped or an ack refusal named. The
failed root's 600 s backoff covers its held and skipped members, not those released ones. Skipped
members back off for 600 seconds even when the leave ends unknown. A failed leave without new
release evidence retains the full manifest, as before.

The Ops Realm panel and the awareness card count released members as free, as the mind's holds
do. `realm-holds` treats an unknown leave whose release proof covers every member as a note (it
holds nobody), naming its root and release command; anything else it found still fails.

## Operator procedure

Inspect the native situation before releasing a stale hold. With the mind stopped, use:

```text
python -m leeroy_mind realm release <root-id> --reason reviewed_stale_hold
```

The CLI displays the root and requires its exact id again. The Ops console's Realm release (with
`[control] ops_actions = true`) never releases while the mind runs: it stops the mind cleanly,
runs this checkout's `realm release --yes`, then starts the mind again, which then sends
`realm_forget`. Existing admission rules still refuse
WG, ACK/result roots, children, unsettled transport, and conflicts. A later contradictory original
receipt restores a conflict hold; abandonment cannot erase native evidence.

The abandonment meta receipt is `realm:action:abandoned:<root-id>`. On its next tick (or after
restart), the mind asks native to forget an eligible retained ordinary leave/rearm. This cleanup
works even with Realm behavior disabled. It uses a new `realm_forget` envelope id and a separate
`origin_id` target, so a late original ACK/job cannot settle the forget command or vice versa.
The receiver checks the current connection, guild/human identity, exact abandonment receipt and
still-abandoned root before sending or accepting success. It never enrolls forget in ActionQueue.

Native answers with a correlated `realm_forgotten` event and ACK:

| Outcome | Effect |
| --- | --- |
| `released` | Native ends every eligible lease/holder; includes member count. |
| `not_held` | Native has no reservation, including after a worldserver restart. |
| `running` | No mutation; the job is still in flight. Asked again every 60 s. |
| `kind` | No mutation; kind/policy, scopes, continuation or guild joins require native recovery. |
| `busy:teleport` | No mutation; asked again after 5 s, doubling to 60 s. |

`released` and `not_held` write `realm:action:forgotten:<root-id>` with outcome, member count and
time. Success requires both the matching positive ACK and result. Otherwise at most one request
per root per connection is sent, except those timed retries; `kind` and unanswered requests wait
for a new connection. Roots already attempted on a connection are left out of the bounded
discovery query, so old refusals never hide a newer root. An exact unknown-command reply for this
fresh envelope records `unsupported` once. Both sides log
`realm_forget id=<root-id> outcome=<code> members=<count>`. A failure reading the journal or meta
logs `realm_forget_failed: <exception class>` and sends nothing; the Realm loop goes on.

## Deployment and rollback

This needs a native rebuild. Claude releases native and mind together with the owner offline.
There is no schema migration; migration 0040 is untouched.

* **New mind / old worldserver:** absent release/readback fields preserve conservative full holds.
  Unknown `realm_forget` settles `unsupported`, avoiding repeated requests. Reviewed operator
  release frees the mind journal only; native fences still need native recovery or restart.
* **Old mind / new worldserver:** old mind ignores the new wire fields and may retain the whole
  failed manifest; it cannot request native forget. Reviewed restart plus operator release remains
  available. Do not expect the new narrower mind holds until both components are updated.
* **Mind rollback after new evidence was stored:** an old strict journal reader does not understand
  `released`, `readback_guid` or `check`. Restore the pre-deployment snapshot with the rollback;
  do not edit or strip exact receipts to make them readable.

The 109-member rehearsal uses invented identities and an actual FakeBridge/MindApp connection:
the last step waits for untouched member 101's teleport, skips it after 60 s, then finds changed
member 102 owned elsewhere. The unknown root holds only 102; 108 members are released, 101 backs
off, and the other 107 get a new, smaller leave (never the original replayed), then rearm and
defaults once it succeeds. Native pure tests
separately exercise every check code, wait expiration, partial current-step failures, scoped and
continuation protection, and mutation-free forget refusals.

## Reading the journal

`ActionStore.records()` and `holds()` (the body ledger's `realm_actions` source) decode and validate
the whole `realm_action` journal only when one of its stored rows changed. Every read fetches all
rows again (about 0.6 ms for the 270 rows the journal held on 2026-11-22) and compares them with the
rows the cached decode came from, so whatever wrote them (this store or another, raw SQL, another
connection, a rollback or a savepoint rollback after a read inside the transaction) a changed row
is decoded again. Day release proofs read `day_step`, `day_permit` and `day_plan`, so they are
proved again on every read. Only a decode made inside one transaction is kept. A bad row or proof
still raises `ActionUnavailable`. A full decode of that journal takes 25-50 ms; before this cache,
every `holder()` call paid it, and the lab's 150-member eligibility pass held the event loop for
about 7 s a tick (2026-11-22, 05:39-06:20: control endpoint, bridge pings and Ollama calls all timed
out). The body ledger logs `bodies_refresh_slow ms= rows= source= source_ms= refreshes= slow=` (at
most once a minute) for a refresh over 50 ms: counts and the slowest source's name only.

## Writing the journal: the lock first, and receipts kept

On 2026-12-02 (08:49:48, after a release restart) a rearm's done `realm_job` (145 members, 102
skipped) never reached the journal: `_save`'s `UPDATE` raised "database is locked" in the same
millisecond as the line it logged after its own reads, so no lock was waited for (busy_timeout is
5 s). The canonical connection has `autocommit=False`; a unit that reads before it writes asks
SQLite to upgrade its WAL snapshot, and SQLite refuses an upgrade at once whenever another
connection holds the write lock (`SQLITE_BUSY`) or has committed since the snapshot began
(`SQLITE_BUSY_SNAPSHOT`). The signals' capture thread is such a connection: it took the lock for
each of 13 `group` events in the 0.65 s before. The root stayed dispatched, holding its members,
until a later worldserver start (the restart release below).

* Every `ActionStore` unit is a `write_unit()`: it ends any snapshot an earlier read left open, then
  takes the lock with a write that changes nothing, before it reads, so it waits its turn instead.
  The other realm ledgers do the same: `realm.store.write_unit()` for the receipt, kick and place
  writes and the approved steps' `realm_step` rows, and `Store.write_first()` first in the direct
  ledger's, the announcer's and the kick guard's barrier, ack, send-error and abandon units (and
  the guard's recorded question). A realm or bot job, ack or pvp status nobody in the journal owns
  takes no journal lock; neither does the queue's prune when it has nothing to delete, nor an
  abandon with nothing prepared to close (the guard's runs after every readmission send).
* A receipt the Realm routes (`Realm.on_ack`, `on_send_error`, `on_job`, `on_bot_job`,
  `on_realm_pvp`, and the guard's recorded question) whose ledger unit still meets the lock past
  busy_timeout (`storage.db.TRANSIENT_CODES`) rolls back whole and is kept by the Realm's one
  receipt hold (`receipts.ReceiptHold`), in arrival order; one FIFO covers the action journal, the
  direct ledger, announcements and the guard. A later receipt of the same command waits behind it;
  any other is applied at once when the lock is free (kept behind an unrelated one, a delivered kick
  question would be settled unknown by its ask before it landed). Kept receipts are routed again, at
  their arrival time, from the Realm's tick and before each new receipt: a try first takes and
  releases the lock waiting at most 50 ms (the event loop is never held long; a probe fault is
  logged `realm_receipt_probe_failed`), and a turn does at most 100 ms of work: each receipt's own
  writes wait for the lock at most what is left of it (`ActionStore.lock_wait`, restored after, also
  on a fault), so another writer taking the lock right after the probe only keeps the receipt for
  the next try; what its owner does next (the queue's delivery to Recall) keeps the configured
  wait. While its recorded
  receipt waits, the kick question's ask does not settle it, and a readmission reads its outcome
  (for the fallback whisper) only once its ack has landed; the queue skips the ACK a send returns
  while the Realm keeps that ACK, or once the callback settled it. A ledger that does not own a
  receipt writes nothing and the owning one takes the same evidence twice without change, so
  routing again is safe. The diagnostic
  `realm_receipt` row is written with it, or skipped on a busy lock (`realm_receipt_row_skipped`),
  never holding the receipt. Logs: `realm_receipt_held id= kind= code= held=`, then
  `realm_receipt_applied id= kind= tries= held_s=`; a fault that is not a lock is
  `realm_receipt_failed` and dropped, as it was before. At most 512 wait (`realm_receipt_lost
  code=full`). The Realm's close tries once more with the full busy_timeout; what still waits is
  logged `realm_receipt_lost code=closing` (a body move then holds until a later native start, a
  direct or announcement row settles unknown at the next start, never sent again).
* Native has no query for an ordinary job's result by command id (`get_realm_pvp` answers only
  Wintergrasp owners, `realm_forget` releases a retained reservation rather than reading it), so a
  dispatched, acked root whose terminal was lost anyway is never called done: it holds until a
  later native start releases it as `restart_released`.

Mind-only, no migration.

# The calendar desk and body fences

A calendar post, update or signup moves no body, so native refuses one only for identity (the
character is a cast member on a random-bot account, not the owner, and its cache row, body and
roster entry agree on the guild and account) and for its own operation (the event, its time, caps,
the invite lock). `calendar_signup` is a direct command like a post: no queue lease, no pin. See
`modules/mod-leeroy/README.md`, "Calendar writes take no body fence".

The desk (`calendar.py`) no longer spends a try on a fence, which an older worldserver still gives:

- A `busy_*` refusal (native's `busy:<owner>` as the ledger stores it) never counts toward
  `MAX_TRIES` (3). The ref waits `RETRY_S` (600 s), doubling with each busy refusal in a row up to
  `BUSY_MAX_S` (1 h), and is tried again until its event is within `POST_AHEAD_S` (an offline
  raid's post, while the raid runs), at most `ROWS_MAX` (24) attempts in all. Any other refusal
  still counts and still waits `RETRY_S`.
- Posts read each failed attempt's reason from its `realm_direct` row (joined on `command_id`).
  The ledger's prune keeps a `calendar_post` refusal 30 days (`RETAIN_POST_REFUSALS_S`) whatever the
  refusal count, so the desk can still read it; other refusals keep the newest-512 rule.
- Signups and updates keep their tries in memory: a try whose outcome was a busy refusal is handed
  back once it is read. Their busy refusals (count, run, last send) are also kept in meta
  (`realm:calendar:busy:<ref>`), so a restart neither resets `ROWS_MAX` nor cuts a pause short; the
  key goes when the signup is taken, or 30 days after its last send. Other tries restart at zero
  with the process, as before.
- A post's creator is passed over next time after a refusal, except `busy_training_cleanup`, which
  held every creator at once.
- An offline raid's post leaves the raid's roster out of its creators (its plans' members and
  leads, the members native accepted and the job's `guids`): the raid-lead rotation first, else
  the social chain (events, social, historian), else no post (`realm_calendar_no_creator`).

Exactly-once is unchanged: an unknown or acked ref is never sent again, busy refusals or not. A
write native entered and cannot prove (`calendar_write_unknown`, by ack or by job) settles
**unknown** in the direct ledger (`NATIVE_UNKNOWN`), never refused: a post reads `posted` with no
event id and a signup counts as taken, so neither is sent again. Before, such a refusal freed the
ref, and a post could have been made twice.
No migration. After release, a ref an older worldserver gave up for busy refusals alone is tried
again while its event is still ahead and its refusals' ledger rows survive (until now the prune
kept only the newest 512 refusals): as of 2026-11-14, the raid nights of 11-15 and 11-16 (refused
`busy_training_cleanup` on 11-10) and a birthday on 11-20 (`busy_realm_owner`). An offline raid's
post is tried again only while that raid runs.
