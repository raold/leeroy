# GPU runs: plans, goes and receipts

The GPU is used only when the owner says go. A run is a prepared plan shown to him; his Go (console
button or his "go" to Claude) is recorded against the plan's digest. Nothing here starts a process,
loads a model or schedules anything: this package is the data layer (stdlib only, GPL-2.0-only).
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

## States (the runner, a later task, writes them to `gputrain/active.json`)

`ledger.write_active` / `read_active` / `clear_active` keep that file (temp file then replace).
`gputrain/stop.request` asks the runner to stop; `gputrain/restore_failed.json` marks a run whose
restore did not finish.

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
`RamWatch` stays suspended and tries the resume again on its next tick.

`Ollama(url)` is the lifecycle a phase needs: `stop()` (taskkill of the tray app, then the server),
`start()` (the tray app detached with the registry's `OLLAMA_*` values), `running()`, `listed()`,
`loaded()` (name, size, size_vram) and `pids()`. Tests give it fake `run`/`spawn` and a local port;
nothing here is called against the live Ollama by a test.

`python -m leeroy_mind.gputrain.fake_trainer --steps N --every-ms M [--checkpoint-every K] [--fail CODE]
[--nan-at K] [--hang] [--child] [--exit-early]` is the stdlib stand-in for tests and the rehearsal.
