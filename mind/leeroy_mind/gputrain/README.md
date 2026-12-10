# GPU runs: plans, goes and receipts

The GPU is used only when the owner says go. A run is a prepared plan shown to him; his Go (console
button or his "go" to Claude) is recorded against the plan's digest. Nothing here starts a process,
loads a model or schedules anything: this package is the data layer (stdlib only, GPL-2.0-or-later).
Everything lives under the data dir (`gputrain/...`); logs and receipts carry ids, counts, digests,
codes and timings only, never text.

## Plan file: `gputrain/plans/<id>.toml`

Written by a track's `prepare` command, or by an outside writer that matches this shape. `plan.dump`
is deterministic (fixed key order, floats always written with a point, strings JSON-quoted), so the
same plan always yields the same bytes and the same digest.

```toml
id = "picker-1"                  # ^[a-z][a-z0-9-]{1,40}$
track = "picker"                 # rehearsal | photo | mechsim | picker | pref
purpose = "one sentence"
prepared = 1800000000.0          # unix seconds
disk_gib = 10.0                  # needed free disk
ram_gib = 16.0                   # needed free RAM
checks = ["success check", ...]  # at least one

[[inputs]]                       # zero or more manifests
path = "picker-data/pairs.jsonl"
sha256 = "<64 hex>"

[[phases]]                       # 1-12, run in order
name = "bench"
gpu = "ollama:<live>"            # none | free | exclusive | ollama:<model>[,<model>...]
est_min = 10.0                   # > 0
vram_gib = 19.0                  # >= 0
cmd = ["F:/.../python.exe", "-m", "module", "arg"]   # cmd[0] absolute
cwd = "F:/..."                   # optional
checkpoint_every_min = 0.0       # optional
threads = 8                      # optional, CPU threads
ram_watch = false                # optional
```

The model name `<live>` means the live chat model, resolved when the run starts.

## GPU modes

- `none`: CPU only. The guild talks, the mind is not paused, no quiet time.
- `ollama:<model>`: generation or evaluation through Ollama; the mind is paused (Free GPU).
- `free`: Free GPU only; Ollama stays up with nothing loaded; any model load counts as foreign.
  Under 12 GiB (`EXCLUSIVE_GIB`); a `free` phase at 12 GiB or more is refused (`needs_exclusive`).
- `exclusive`: Free GPU plus Ollama quit, for jobs of 12 GiB or more.

A `none` phase may lead or trail the GPU phases, never sit between two of them (`cpu_between_gpu`).
Quiet minutes are the sum of the GPU phases' `est_min` plus a restore allowance for the last GPU
phase's mode (`free` and `ollama` 0.5, `exclusive` 1.0).

## Refusals

`PlanError.code`: `bad_plan` (unreadable or malformed file), `bad_id`, `bad_track`, `no_phases`,
`bad_gpu`, `needs_exclusive`, `cpu_between_gpu`, `bad_cmd`, `bad_number`, `no_checks`.

## Go and digest

`ledger.record_go` appends a `go` line (plan id, sha256 of the plan file, `console` or `cli`, time).
`go_digest` returns the newest go's digest. A runner starts only when it equals the file's current
digest, so a changed plan needs a new go.

## States (`runner.py` writes them to `gputrain/active.json`)

`ledger.write_active` / `read_active` / `clear_active` keep that file (temp file then replace). It
names the process that runs the run: `owner_pid` with `owner_created`, that process's creation time
(`procs.process_created`), so a pid reused by another process is not taken for it.
`gputrain/stop.request` is a starting mind asking a CLI-mode run to give the GPU back;
`gputrain/abort.request` is his abort of a CLI-mode run from another terminal or the console (a CLI go notes
how both stand when it takes the CLI lock, and once its run is claimed removes only those still exactly as noted:
an earlier run's request never stops it, one written or replaced after the note always does, and a go refused
at its lock or claim removes nothing; the run removes both when it ends); `gputrain/restore_failed.json` marks a run whose
restore did not finish; `gputrain/detector_blind.json` marks a foreign hold the detector could not see
through, `gputrain/ollama_blind.json` one `/api/ps` could not, and `gputrain/unload_unconfirmed.json` a
hand-back whose own-model unload was not confirmed (all stay until cleared: health FAIL).

## The runner (`runner.py`)

`Runner(host, detector=, ollama=, clock=)` takes one plan at a time through
PREFLIGHT, leading CPU phases, PAUSING, per GPU phase PREPARE_GPU and RUNNING, RESTORING, trailing CPU
phases, DONE. The abort states are LOGIN_ABORT, FOREIGN_ABORT, OWNER_ABORT, FAILED and INTERRUPTED.
`active.json` follows every state change (and the `paused` / `ollama_stopped` flags as they flip) and is
cleared only once the receipt is written. Every end writes a receipt (a failed kill is its
`kill_failed` field, the stop's outcome stays); a refusal (`RunRefused`, or `preflight()`'s answer)
writes none and changes nothing. A stop during the run's own preflight is a refusal. Host calls are
bounded (`HOST_WAIT_S`); the detector is used one sample at a time, under a lock.

- A run's claim creates `active.json` exclusively and whole (`ledger.claim_active`: the JSON is written and
  fsynced to a temporary beside it, then hard-linked as `active.json`, which fails when one exists), so of two
  runners on one data dir, in one process or two, one claims and the other is refused `run_active`, and a crash
  at any step leaves no `active.json` or a whole one, never an empty one; a task cancelled before it first ran
  removes its claim's file. A go's ledger line is written only once its run is claimed, so a go refused at the
  claim (another run, in this mode or the other) leaves none.
- An `active.json` that exists but cannot be read (older code's torn write, a torn disk, a hand edit) blocks
  every go, and health FAILs on it. A mind start, a mind go and a CLI go move it aside to
  `active.json.unreadable-<ms>` (`ledger.set_aside_active`; leftover claim temporaries are swept too) and write
  `active_unreadable.json` (health FAIL: a run's receipt may be missing; the console's clear ends it), then gos
  are accepted. The mind does so only while no CLI-mode go holds `gputrain/cli.lock` (it probes the lock: a live
  CLI run may be writing the file) and no run of its own is under way; a CLI go does so holding the lock.
- Preflight refuses in this order, with fixed words (`REFUSALS`): `run_active`, `no_go`,
  `plan_changed` (the go's digest is not the file's, or the plan differs from its file),
  `input_missing`, `input_changed` (inputs are relative to the host's root), `release_lock`,
  `build_lock`, then for plans with a GPU phase only `in_game`, `presence_unknown`, `owner_active`
  (his Discord post's lease holds: the guild is answering him), `offline_raid`
  (any other lease: `gpu_held` with GpuControl's words), `voice_gpu`; then `disk` (+50 GB), `ram`
  (+6 GB commit headroom), and for GPU plans `foreign` (the detector's 30 s preflight; a failed or
  partial sample, in any of its samples, refuses too).
- Leading CPU phases run with the guild talking; presence and the detector are checked again before
  the first GPU phase. His login, unknown presence or a post of his on Discord (`owner_active`) ends
  the run `login_abort` with that code and nothing paused; a Finding ends it `foreign_abort`. A refused pause is `gpu_held`
  (a refusal when no phase ran yet). From the pause request on the run counts the mind as maybe
  paused, so a cancel while the host pauses still resumes it; only an explicit refusal clears that.
- PREPARE_GPU: while the detector is still blind from the phase before, a good sample first (the
  five minutes run on). `exclusive` stops Ollama, then needs free VRAM of `vram_gib + 1.5` GiB (else
  `foreign_abort` when the detector finds a program, `failed`/`vram_short` when not); `free` empties
  Ollama; `ollama:<m>` unloads every model but `m` (`<live>` is the host's live model). A model list
  `/api/ps` does not give after three reads starts no GPU work (`foreign_abort`/`ps_failed`). A
  phase's models become the run's once it is prepared; an earlier phase's stay the run's until
  Ollama no longer lists them, so every end unloads them too. Only a model Ollama lists is ever
  unloaded: an unload request for one it does not hold could load it.
- RUNNING, every 5 s: the detector (a Finding: `foreign_abort`; a failed or partial sample suspends
  that phase's tree until a good one; a suspend that froze nothing is tried again at the next failed
  sample, a resume that thawed nothing at the next good one, and a tree still frozen five minutes
  after a resume failed ends the phase `failed`/`thaw_failed` with the full restore; five minutes of
  failed samples end it as `foreign_abort`/`sample_failed`),
  `/api/ps` against the mode's models (any other load, mod-ollama-chat's included:
  `foreign_abort`/`foreign_model`; no answer is a failed sample, except from an Ollama the run
  stopped), the VRAM peak, the trainer's events (`error`
  code, NaN `nan_loss`, a non-zero exit `exit_<n>`, no `done`: `failed`). A phase past
  max(3 x est_min, est_min + 30) minutes is killed (`failed`/`phase_deadline`, full restore).
- RESTORING: the run's own models unloaded, the detector first (a Finding holds), Ollama started if
  the run stopped it, the live model listed (`models_dir`), the host's resume, `ensure_live` with
  one retry (then `restore_failed.json`, `failed`/`restore_failed`, `live_gpu` false), health. A host
  whose `ensure_live` answers None owes no live model (his own Free GPU from before the go stands, or
  the night took the GPU after the resume): `live_gpu` stays None and nothing is marked.
  Only the mind stopping cuts a restore step short: his Abort lets it finish and ends the run as
  `owner_abort`; his login, post or Free GPU before the resume hands the GPU to the mind's own path,
  and his Free GPU while `ensure_live` runs ends it `stopped_by_owner` with no marker. A health check
  that fails after a confirmed live model is only a receipt metric (`restore/health_timeout` or
  `restore/health_error`).
  Anything but a clean restore skips the trailing CPU phases. The runner's last resort (an exception
  or a cancelled task, protected from a second cancel) kills the tree, starts Ollama, resumes the mind
  it paused and writes the marker unless the live model was confirmed.
- At a hand-back (his login, post or Free GPU) and in the last resort, the run's own listed models are
  unloaded within 10 s (`UNLOAD_WAIT_S`), so his hand-over is never held up; while his Free GPU
  stands they are tried again within 30 s. No unload is sent past that bound. When it is not
  confirmed (the list unknown, an unload failed or timed out; also after any hold the restore goes on
  from, his Abort or a blind one, where the unload is checked once more) the receipt gets the metric
  `restore/unload_unconfirmed` and
  `gputrain/unload_unconfirmed.json` names those models (health FAIL). A known `/api/ps` that lists
  none of them ends it (a run reads the list before its pause while the marker stands); the
  console's clear ends it too. One unload request per model is in flight at a time: a stop that
  cancels its caller leaves the request running, and the next caller awaits it instead of sending
  another.
- A foreign abort kills the tree, starts Ollama and keeps the mind paused until five minutes pass
  with no Finding, failed sample (an unanswered `/api/ps` counts) or foreign model in Ollama (the
  host's `bot_chat_model`, mod-ollama-chat's own, does not count here or in the restore's check).
  Each pass of that hold first unloads the run's own listed models, so a failed unload is tried
  again. 15 minutes (`BLIND_HOLD_S`) with no real Finding while failed samples keep the clear clock
  from running out end the hold with the restore and a marker for what was blind:
  `detector_blind.json` (the detector; metric `restore/detector_blind`) and/or `ollama_blind.json`
  (`/api/ps`; metric `restore/ollama_blind`). The run's own code stays. A tree that outlives a
  failed kill (the same pid with the same creation time) keeps Ollama down until it is gone; his
  login, post or Free GPU hands the GPU back at once (Ollama started), his Abort goes straight to the
  restore (no hold after it), the mind stopping starts Ollama and writes the marker.
  A cancel absorbed by the end's cleanup counts as the mind stopping.
- `stop(reason, code=)`: `login`/`discord` (LOGIN_ABORT; the mind's own resume and hand-over bring
  the live model; ignored once the GPU part is over), `owner` (his Abort: OWNER_ABORT, outcome
  `owner_abort`, full restore; with `code="free_gpu"`, his Free GPU press: outcome
  `stopped_by_owner`, the run's models unloaded, the mind stays paused), `shutdown` (INTERRUPTED:
  kill, Ollama started, receipt). During a foreign hold his login, post, Resume or Free GPU ends the
  hold through the mind's path; his Abort or Resume ends it with the restore. `until_back(timeout)`
  returns once the GPU is handed to the mind's path or the restore has its verdict on the live model;
  from the pause on the GPU is the run's, so a pause still under way is waited for. A `start()` task
  cancelled before it first runs frees the runner.
- Logs: `gpu_run_go`, `gpu_run_refused`, `gpu_run_phase`, `gpu_run_foreign`, `gpu_run_restored`,
  `gpu_run_end` (ids, codes, counts, timings only).

## In the mind (`control.py`, `host.py`)

`control.attach(app)` runs last in `MindApp.__init__`, after every `arbiter.set_preempt` caller. It
recovers first, then wires `GpuRuns` into the mind:
- the arbiter's preempt (chained over the previous one);
- GpuControl's `resume_hooks`, `free_gpu_hooks` and `active_run`;
- a shutdown drain.

`MindHost` is the runner's Host over the app. Its rules:
- The detector is built on `runner.own_pids`.
- `pause()` first refuses, with nothing paused, what GpuControl lets through: his Discord post being
  answered (`owner_active`) and the voice service on the GPU (`voice_gpu`). Then it is GpuControl's
  pause with the run's id, True once the pause took effect and its cleanup is over, even with its
  unload unfinished. The cleanup ends by unloading every model Ollama lists, so a cleanup (or the op)
  still under way past the bound raises TimeoutError: maybe paused, `pause_timeout`, the full restore,
  and no GPU work. An op that never closed the gate by then (it waits for GpuControl's lock or a
  worldserver answer) is cancelled there and refuses (`gpu_busy`), and GpuControl refuses a run's
  pause once that run is no longer under way (`gpu_run_ended`), so a late op never pauses for an
  ended run. A pause his login, post or Resume ended (before its answer or during its cleanup)
  counts as taken, so the hand-off is still checked, and answers False.
- `resume()` is `resume_now("gpu_run")`, only for the pause the run owns. It never ends a Free GPU he
  pressed before his go, and calling it again does nothing.
- `ensure_live()` answers None while his own pause stands (no live model is owed). The runner then
  leaves `live_gpu` None and writes no marker.
- `refusal()` answers once in the refused pause's own words (D1).
- `bot_chat_model` comes from the live `mod_ollama_chat.conf` only when its `OllamaChat.Url` is this
  machine. Today it names another machine, so it is None.
- `waits()` reads the night scheduler and `OfflineRaids.due_within`, which is `_due`'s own decision.
- `health()` counts the `health --json` FAILs that are new since the go.

The `gpu_run` control op takes these actions:

| Action | Effect |
|---|---|
| `plans` | lists the plans; each digest logs `gpu_run_planned` once |
| `show {id}` | gives the preview text |
| `go {id, digest}` | a stale digest is `plan_changed`, and while a late CLI-mode run's hold stands (until `after_cli` is done) it is `run_stopping`; otherwise it records the go (by the request's `by`: `console` unless the CLI sends `cli`) and starts the run's task at once (under way through its one preflight, so his stops reach it); answered `started` once the preflight passes, or with the refusal's code and words |
| `status` | the runner's status, both markers, the last refusal, and the foreign names (console only) |
| `abort` | his Abort |
| `clear {marker}` | his acknowledgement of a marker; refused (`receipt_pending`, with what to do) for `receipt_unreadable` with code `replay_failed` while `active.json` stays: the receipt is still owed, and only a start that saves it ends both |
| `veto` | reserved for the identity track |

A `go` is answered only after the run's own preflight: its inputs hashed, then the detector's 30 s
sample (25-30 s in all, more for large inputs). A caller of the op waits that long: the CLI waits up to
`GO_S` (180 s), and so does the console's `POST /api/gpurun` go (`console/gpurunview.py`; a preview
waits 10 s, its other actions mindlink's `STATUS_S`). A `gpu_run` request may carry the endpoint's optional top-level key `by`
(`console` or `cli`, nowhere else) naming who said go; the args stay the console's exact shapes.

How each stop reaches the runner:

| Event | Path | Stop |
|---|---|---|
| His login | resume hook, or the preempt while "human" holds the lease | `login` |
| His Discord post | resume hook | `discord` |
| His Resume or Abort | resume hook (with nothing paused, `console_idle`: only before or during the GPU part) or op | `owner` |
| His Free GPU | free-GPU hook (the pause becomes his, nothing new is unloaded) | `owner`, code `free_gpu` |
| The mind stopping | drain | `shutdown` |

The run's own pause passes the preempt straight through, so it never stops the run. The cleanup of
the run's own pause never waits on the run in the preempt either (the run waits for that pause before
acting on a stop); his own Free GPU's cleanup does wait for the run's hand-back, except while the run's
pause op has not yet closed the gate under his pause (that op joins his pause and the run then acts on
his stop, so the wait would be circular). The pause op ends its wait once his login, post or Resume
ends the pause, so a hand-over waiting on the run is not held up by it.

After a hand-off (`live_gpu` None after a pause), the mind's own path is checked within MindHost's
bound:
- the live model on the GPU;
- or, while his Free GPU stands, Ollama answering.

A failed check writes `restore_failed.json` with code `handover` or `ollama_down`.

At the next start:
- An `active.json` of a mind run, or of a CLI run whose owner is gone, gets an `interrupted` receipt
  (code `crashed`). When that attempt's receipt.json exists it is replayed instead (writing the
  identical receipt again completes a missing ledger line or `gpu_run` row). `active.json` is cleared only once the
  receipt is persisted in full: a write or replay that fails keeps it for the next start and writes
  `receipt_unreadable.json` with code `replay_failed` (health FAIL: every go and release waits; a
  later save that succeeds ends it), and a receipt.json that cannot be read as that attempt's keeps it
  and writes that marker with code `receipt_unreadable` (the console's clear ends it). A receipt.json
  that reads back as the same receipt (written before a defaulted field existed) is completed as it
  is, never rewritten. A CLI owner is gone when
  its pid is dead, or alive with a creation time other than the `owner_created` active.json recorded
  (a reused pid: no `stop.request`, no wait). One whose creation time cannot be read now, or an
  active.json from older code without `owner_created`, is trusted by its pid alone.
- Ollama is then started if it is not running. If it will not start, `restore_failed.json` is
  written with code `ollama_start`.
- A live CLI run gets `stop.request` and is waited for, `CLI_STOP_WAIT_S` at most: `clihost.CLI_STOP_S`,
  the CLI run's own worst case from the bounds that apply (146 s; typically a few seconds, the wait ends
  as soon as its active.json goes). One still stopping after that keeps the GPU: the mind starts paused
  for it (`GpuControl.hold_for_run`: a stored pause naming the run and its attempt; his own Free GPU, which
  names no run, stays his; at a restart while it still stops, a restored pause naming this run and attempt
  is adopted as its hold and one naming any other run is replaced by it, so `after_cli` ends it), writes
  `restore_failed.json` code `cli_stop_late` (health FAIL), and touches Ollama only once the run's
  active.json is gone (`after_cli`, looking every second). The run's active.json is the file with its
  mode (`cli`), owner pid, owner creation time, run id and attempt exactly as the start found them; any
  other file counts as the run gone and is left alone (no receipt, never removed; log
  `gpu_run_cli_active_other code=stale`). Until `after_cli` is done (the live model confirmed), a `go`
  is refused `run_stopping` with the Resume's words, so no mind run can join the CLI run's hold or be
  taken for it. Once the run is gone, the pause held for it ends, Ollama is
  made sure of and the live model confirmed (which removes the marker), or, while his own Free GPU
  stands, the marker is dropped. A CLI run that dies without clearing active.json gets its
  `interrupted` receipt then. A run id that cannot be read still holds: a stored pause naming no run
  (a later start keeps that one as his own, the fail-safe side; `after_cli` ends it by its time). His
  Resume, a post or his login ends the pause as it ends any, but not the run's block: the model gate
  stays closed beside the pause (`PauseGate.hold`, owner ruling 2026-12-08), so no live reply,
  embedding or preload of the mind reaches Ollama while the CLI run holds the GPU; his messages are
  held as during his Free GPU (`owed_held reason=gpu_paused`) and answered once `after_cli` lifts it
  (a wait bounded by the CLI run's own stop, and visible as the `cli_stop_late` health FAIL). The
  arbiter's `run_hold` (`gpu_run_cli`) stays until the run is gone too, so no reflection
  is allowed and `ensure_model`, `make_room` and every borrow refuse (`GpuRunHeld`, an interruption
  for the night and the booth), and the let-go and `night_over` do nothing. His Resume answers "GPU
  use resumes once the stopping GPU run has given the GPU back." A hand-over waits for the run before
  it takes the arbiter's lock (`before_hand_over`, `CLI_HANDOVER_WAIT_S`, 20 s, inside the arbiter's
  30 s `PREEMPT_TIMEOUT`), until its active.json is gone or its process provably ended; under the
  lock the preempt only checks again. Past that the hand-over ends (`CliStillStopping`, a `GpuPaused`,
  so an offline raid's, Discord's or voice's hand-over is interrupted as by his pause; log
  `gpu_run_cli_handover_held code=cli_still_stopping`) before it unloads or loads anything. The guild's
  `gpu_paused()` is true while the block stands, so a raid due meanwhile waits (`offline_raid_waiting`)
  without trying or spending an attempt. After his
  Resume or a post the run's pause is taken back, while his login only waits; the gate is held either
  way. His Free GPU meanwhile joins the
  block: it pauses at once and preempts or unloads nothing beside the run. The marker stays, and
  `after_cli` confirms the live model once the run is gone. The CLI removes `stop.request` when its
  run ends.
- A stored pause that names a run is cleared once no `active.json` remains, and the live model is
  then confirmed (`ensure_live`), else `restore_failed.json` code `recovery`.
- If recovery itself breaks, a stored pause that names a run still ends (his own stays), and
  `restore_failed.json` gets code `recover_failed`. If GPU runs cannot be built at all, the same pause
  ends and `attach_failed.json` says GPU runs could not start (health FAIL); the next start that
  attaches them removes it, since the `gpu_run` op is off meanwhile.
- GpuControl's worldserver check (`WorldWatch`) dials in a worker thread; an answer older than 10 s
  counts as unknown, so an old "down" never makes his presence offline. A refresher dials every 5 s
  while his presence is unknown, and each decision (his Free GPU, a run's pause, a go, a preview) first
  awaits a fresh answer for at most 1 s (`gpu_world_check_slow` past that: unknown).

A clean go preflight clears `detector_blind.json`. Health's `gpu-run` line FAILs on either marker,
each named by its code, and is a note while a run is active. `ac-release.sh` refuses while
`active.json` exists.

## The CLI (`__main__.py`) and CLI mode (`clihost.py`)

```sh
python -m leeroy_mind.gputrain --data-dir "$D" plans [--json]
python -m leeroy_mind.gputrain --data-dir "$D" show ID
python -m leeroy_mind.gputrain --data-dir "$D" go ID --digest HEX12     # only on his go
python -m leeroy_mind.gputrain --data-dir "$D" abort
python -m leeroy_mind.gputrain --data-dir "$D" status [--json]
python -m leeroy_mind.gputrain --data-dir "$D" ledger [--last N]
python -m leeroy_mind.gputrain --data-dir "$D" rehearsal [--hold-min 15]
```

Exit codes (also in `--help`):

| Code | Meaning |
|---|---|
| 0 | ok. For a go: the run ended as the protocol intends with the GPU given back (`done`, `owner_abort`, `stopped_by_owner`, `login_abort`, `foreign_abort`); with the mind running, the mind's preflight passed |
| 1 | refused (a go that did not start, a plan that changed, no run to abort), or the command failed |
| 2 | usage |
| 3 | the run failed (outcome `failed`) |
| 4 | the live model is not known to be back (`restore_failed.json`, `live_gpu` false), whatever the outcome |
| 5 | interrupted (the mind started, or the run task was cancelled) |
| 130 | a second Ctrl+C cut the run short |

- `plans` lists every plan file: `<id>  <track>  <est> min  quiet <n> min  <vram> GB  digest <12 hex>
  go given|no go`, or `<file stem>  invalid: <code>`.
- `show` prints the preview he is given with the checks taken now (a 30 s sample of the GPU) and
  `Digest: <12 hex>`. With the mind running it is the mind's own preview (its waits, leases and
  presence) with this process's GPU sample added; with it stopped, CliHost's checks (WoW, Discord,
  the GPU, locks, disk, memory).
- `go` needs those 12 hex (else `plan_changed`) and sends the full 64-hex digest it computed. With the
  mind running (its instance lock held) it goes through the control endpoint as the console does
  (`console.mindlink`, `by` cli, answered after the preflight); with the mind stopped it takes the CLI
  lock (`gputrain/cli.lock`, an exclusive OS lock held for the whole run and released by the OS if the
  process dies: a second CLI go is refused `run_active` before it records, removes or writes anything),
  claims the run, records the go (`by` cli), removes the request files still as they were when it took the
  lock (an earlier run's) and runs the plan in the foreground in CLI mode, printing each
  state and then the
  receipt line, and exits by how the run ended (the table). Ctrl+C is his Abort (the full restore); a
  second Ctrl+C cancels (the runner's last resort).
- `abort` and `status` go through the endpoint while the mind runs (status never prints a foreign
  program's name). With the mind stopped, `abort` writes `abort.request` for a live CLI-mode run, and
  `status` reads active.json and the markers (`restore_failed`, `detector_blind`, `ollama_blind`,
  `unload_unconfirmed`, `receipt_unreadable`, `attach_failed`).
- `ledger` prints the last receipts: `<id> #<attempt> <outcome> code= by= kill_ms= restore_ms=
  live_gpu= quiet_s= ended=`.
- `rehearsal` writes `plans/rehearsal-1.toml`: one `hold` phase, `exclusive`, `est_min` the hold
  (15), `vram_gib` 0, the mind venv's python with `-m leeroy_mind.gputrain.fake_trainer --steps <60 x
  hold> --every-ms 1000`, checks `kill within 5 s on login` and `first reply within 30 s`.

**CLI mode** runs the same Runner through `CliHost` (mode `cli`), with the r004 guards in place of the
mind's pause and hooks:
- Presence from `scripts/ac-soap.py server info`: `Connected players: 0` is offline, more is in game.
  Any other answer (no answer, not set up, no players line) is offline while the worldserver's port is
  closed (WorldWatch's rule, the 11-30 fix), and unknown while it is open or when the dial fails.
  Unknown is refused.
- His newest Discord post (`discord_message`, his rows, mind.db read-only) must be at least
  `DISCORD_QUIET_S` (900 s) old, else `owner_active` (MindHost's code for his Discord conversation;
  the CLI prints "You posted on Discord in the last 15 minutes."). A post that cannot be read is
  unknown.
- `pause`/`resume` change nothing; `ensure_live` is Ollama answering with the live model listed;
  `waits` is empty; `holders` is empty (the voice service's engines are a foreign program to the
  detector); `health` counts FAILs new since the go.
- Every `STOP_POLL_S` (1 s) the request files are looked for: `stop.request` (the mind starting:
  `shutdown`, code `mind_started`) and `abort.request` (`owner`). Every `CLI_POLL_S` (10 s) a poll
  takes a reading and stops the run when it changes: his login (`login`), unknown presence (`login`,
  code `presence_unknown`), a new post (`discord`, code `owner_active`), and the mind's instance lock
  held (`shutdown`, `mind_started`). The lock probe takes the lock for an instant, as the console's
  does; a probe that fails counts as the mind starting (fail closed, logged `gpu_run_cli_lock_unread
  code=lock_unreadable`). Once the mind is stopping, a kill's survivors are never waited out: Ollama is
  started and the live model marked not restored.
- The Discord guard in CLI mode is the 15-minute quiet tail from before the go. His Discord desk (the
  console's Discord tab) posts through the mind, which is stopped, so no new post of his can appear
  while a CLI-mode run is under way, and the mid-run post check never fires in practice. His WoW login
  (SOAP) and the request files are the stops that can.
- In CLI mode `live_gpu` true means only that Ollama answers and lists the live model: nothing loads it
  with the mind stopped. RP3 (the live model 100% on the GPU, the first reply time) is therefore not
  measurable on a CLI-mode receipt; the rehearsals run through the mind.
- Logs go to `<data>/logs/gputrain-cli.log` (codes only); the receipt's `gpu_run` row goes to mind.db
  when it exists.

## Outcomes

`done`, `login_abort` (he logged in or posted), `foreign_abort` (another program took the GPU),
`owner_abort`, `stopped_by_owner` (Free GPU pressed during the run), `failed`, `interrupted`.

## Receipts

`ledger.write_receipt` writes `gputrain/runs/<id>/<attempt>/receipt.json` (never overwritten), one
line to the append-only `gputrain/ledger.jsonl`, and a `gpu_run` row when the connection has the
table. It refuses an unknown outcome, a metric that is not a finite number, and an output that is
not a 64-hex digest. A different receipt for an attempt already written raises `FileExistsError`;
the identical receipt again (a retry after a locked database or a failed ledger write) completes
the missing ledger line and row without rewriting the file or repeating the line. Its write starts
as `Store.transaction`'s does, with a commit that ends a read snapshot left open on the mind's shared
connection (an INSERT in a snapshot another connection has committed past fails at once); its callers
never hold a write unit open across it. On a database error it rolls its own write back. `next_attempt`
gives the next attempt number for a plan id.

## Phase processes and Ollama control (`procs.py`)

`PhaseProc.start(phase, run_dir=, base_env=)` runs a phase's `cmd` as a child in its own process tree
(`selfies.job.ProcessTree`: a kill-on-close job on Windows, a process group elsewhere) with `phase_env`
(offline Hugging Face, no telemetry, thread caps). Its stderr is never kept, since a warning or traceback can
carry a prompt, a persona line or a training example: it is read through a pipe and only counted, and
`run_dir/<phase>.stderr.json` holds `bytes`, `lines`, `sha256` and `returncode` once it ends
(`PhaseProc.stderr_summary()` returns the same). The child
talks on stdout, one JSON line per event: `loaded`, `step`, `eval` (numbers only), `checkpoint`
(`step`, `path`), `done` (`outputs` {name: sha256}, `metrics` {name: number}) and `error` (`code`).
`parse_event` refuses anything else; `PhaseProc.events()` turns a refused line into one
`{"type": "error", "code": "bad_event"}` and ends. Nothing a trainer prints is logged.
`kill()` ends the tree and returns the ms it took (at most 5 s of waiting); `left()` counts the tree's
processes that have not exited (0 after a finished kill). `suspend()` / `resume()` freeze and thaw it
(`NtSuspendProcess` on each process of the job; elsewhere SIGSTOP / SIGCONT to its process group, the group its
kill signals, so the workers a launcher started stop with it), driven by `RamWatch` (suspend below 6 GiB
available, resume above 10). A suspend that froze nothing, or a resume that thawed nothing, changes nothing:
`RamWatch` stays suspended and tries the resume again on its next tick. After a kill that failed, the runner
calls `release()`, which closes the child's asyncio transport and pipes at once (nobody waits for that child),
so the garbage collector never finalizes it with a ResourceWarning.

`Ollama(url)` is the lifecycle a phase needs: `stop()` (taskkill of the tray app, then the server),
`start()` (the tray app detached with the registry's `OLLAMA_*` values), `running()`, `listed()`,
`loaded()` (name, size, size_vram) and `pids()`. Tests give it fake `run`/`spawn` and a local port;
nothing here is called against the live Ollama by a test.

`python -m leeroy_mind.gputrain.fake_trainer --steps N --every-ms M [--checkpoint-every K] [--fail CODE]
[--nan-at K] [--hang] [--child] [--exit-early]` is the stdlib stand-in for tests and the rehearsal.
