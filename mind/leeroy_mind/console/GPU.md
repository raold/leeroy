# Free GPU

The top-bar **Free GPU** button pauses the mind's model work and unloads every
model Ollama reports, including embeddings and models the mind did not load.
It reports the sum of their reported VRAM sizes. This is model residency freed,
not a measurement of all applications' GPU memory.

The pause is stored in `mind.db` as `gpu:paused` and survives a mind restart.
It ends only with **Resume**, your WoW login, or your own Discord post or DM.
Reactions, edits, timers, voice connection changes and the quiet window do not
resume it. A cold Discord answer waits for the live model to load.

While paused, autonomous conversations, DM openers, banter and model requests
stop. Queued extraction waits, including work interrupted during a request and work
that was waiting for a photo to hand the GPU back when the pause came: a pause never
ends the extraction loop (which would stop the mind), and no thread is lost. After
Resume each waiting thread asks for the live model again before its next try. When
the live model fails to reload with no pause in force, extraction logs
`extraction_admission_failed` once and asks again every 5 seconds.
The pause first asks a running night, photo booth pass and Render selfies run
([RENDER.md](RENDER.md)) to stop, as your login does, and only then closes the model gate. The night resumes later as an
interrupted run without spending another attempt, and the booth records a
preemption with no failure cooldown. A model step that still meets the closed
gate counts as the same interruption, never as a failure. Photo workers and their
child processes finish cleanup before the unload. Bridge events, Realm
bookkeeping, the console and voice connections continue. Existing voice GPU
ownership remains recorded so an active voice worker cannot accidentally admit
reflection after Resume. Voice GPU use first reported during the pause is not
recorded; the next voice status after Resume records it (voice holds VRAM only in
your WoW session, which a pause excludes).

The control waits up to 60 seconds for that cleanup. When the night is still
stopping then, it answers "GPU use is paused and will finish once the night has
stopped." Model use is already paused at that point; the unload follows in the
background once the night has stopped, and the button offers **Retry Free GPU**
until it has.

An offline raid that falls due during a pause waits: it neither ends the pause
nor fails. The day is not blocked and no attempt is spent; mind.log says
`offline_raid_waiting reason=gpu_paused` once, and after Resume the raid starts
by its usual rules.

The control refuses while you are in WoW or an offline raid or other protected
GPU job holds a lease. Its explanation names the relevant Raid or Training tab.
No training job takes a GPU lease today (lab trials and benchmarks are native
body jobs), so the Training refusal is only a defence. It also refuses while your
WoW presence is unknown: before the first hello after a mind start, while the
bridge is down, or when the session cannot be read ("Can't tell whether you're in
WoW yet; try again in a moment."), but only while the worldserver's own port
(`WorldServerPort` in worldserver.conf, 8085 when it names none) answers on this
machine. With the worldserver down you cannot be in WoW, so the pause goes ahead.
While your presence is unknown the mind checks that port every 5 seconds, and
each pause checks it again first (one second at most); an answer that cannot be
had in time counts as unknown, never as offline.
An unload failure leaves model use paused and offers **Retry Free GPU**; it does
not claim that the GPU is free. The normal status feed refreshes residency in the
background with a short timeout, so a slow Ollama cannot block the status strip.
The pause itself reads residency with the admin's normal timeout.

With the mind stopped, the button only unloads Ollama directly. It preserves any
stored pause marker and does not create or write `mind.db`. The console reserves
its process-control lock and the mind's OS lock during the unload, so a concurrent
Start cannot race it. The fallback accepts only loopback URLs and refuses HTTP
redirects. `--no-control` prevents both pause and resume.

A clean stop of the mind (its own shutdown: this console's Stop, `ac-server.sh stop`,
`ac-mind.py stop`, a release, or Ctrl+C) unloads the live chat model as its last step, and
no other model but an earlier live one that a settings reload left loaded. It keeps it
when voice, a Discord exchange, your WoW session, an offline raid or a requested photo
held the GPU as the stop began; Ollama then drops it by itself ten minutes later. A stop
while the model is still loading waits for that load first, and then unloads the model or
starts those ten minutes. mind.log has one line for each such model, `mind_model_unloaded`
or `mind_model_kept` with the reason, under the name Ollama lists. Where Ollama lists none
(`not_loaded`) or does not answer, it is the model the mind loaded last. A load that is
still under way 45 seconds after the stop began gets the line `mind_model_kept` with
`still_loading` first, and a second one once it has ended. A last line such as
`voice_gpu,ollama_failed` names a holder and a failure: the model was kept for it, but may
stay longer than ten minutes. When the mind's control endpoint is off or does not answer,
or the shutdown takes over 60 seconds, the process is ended by force: a model that is
loaded then stays until something unloads it, and Ollama drops a load still under way when
its connection closes.

The ten minutes after your last lease go to an earlier live model too, if it is still loaded.
If that model is now the night's model, a short login during the night costs the night two
reloads: the request asks for the live chat's context size (4096), the night uses 8192, and
Ollama reloads a model for that.

Ops Switches and Tonight show the pause time. Health reports a note while paused
and, after 24 hours, when the last night finished; a deliberate pause is never a
failure.

## GPU runs

A GPU run (`leeroy_mind.gputrain`) starts only from your Go on a prepared plan
(the `gpu_run` control op), and uses this same pause: the stored pause then names
the run (`gpu:paused` = `{"at", "run"}`), and the run's restore ends it with the
reason `gpu_run`. Your login or Discord post stops the run and the guild comes back
as usual; **Resume** stops it too, as an Abort: with the full restore once it has
paused the guild, and with nothing paused during its checks or CPU work before that
(once its restore has resumed the guild, Resume changes nothing). While the guild
is answering a Discord post of yours (its lease holds), a run does not take the GPU:
a Go is refused, and a run whose CPU work came first ends before its GPU part, with
nothing paused (`owner_active`). **Free GPU**
pressed while a run holds the pause unloads nothing new: the pause becomes yours,
the run ends `stopped_by_owner` and takes its own model away, and the GPU stays
free until you resume. A run never ends a Free GPU you pressed before its Go. If
the mind stops mid-run, the run ends `interrupted` and its pause stays stored; the
next start clears a stored pause that names a run (yours names none and stays)
and starts Ollama if the run left it stopped. While a run is active
(`mind-data/gputrain/active.json`) `ac-release.sh` refuses. Health FAILs on
`gputrain/restore_failed.json` (the live model was not confirmed back, also after
your login or post handed the GPU to the mind) and on
`gputrain/detector_blind.json` (a run held the GPU while the foreign-GPU detector
could not see; the next clean run preflight, or `gpu_run` `clear`, removes it), on
`gputrain/ollama_blind.json` (a run held the GPU while Ollama's model list, `/api/ps`,
did not answer; `gpu_run` `clear` removes it) and on
`gputrain/unload_unconfirmed.json` (a run handed the GPU back, or restored, without
confirming its own models were unloaded; it names them. The next run that reads
Ollama's model list and finds none of them removes it, and so does `gpu_run`
`clear` once `ollama ps` shows them gone).

The top-bar **GPU runs** button (`gpurunview.py`, counting the plans ready) opens
the panel: each prepared plan's preview as the mind gives it, with the checks it
took, **Go** and **Not now**; the run under way with **Abort run**; every marker as
a banner with **Clear** (the mind's answer is shown in its words); and the last five
receipts. A Go waits for the run's own preflight, up to 180 seconds, as the CLI's
does. Under the strip, a line says when the live model was not restored, or names
the program that holds the GPU while a run keeps it for that program. A plan
whose preview has not come yet shows "Preview not ready" and offers no Go. With the
mind stopped the panel reads the plan and ledger files only and offers no Go (ask
Claude to run it from the command line), and **Abort run** stops a run started
from the command line through `gputrain/abort.request`. **Free GPU** with the mind stopped does the same
while such a run holds the GPU, instead of unloading Ollama beside it: the run's own
stop unloads its models, and nothing reloads the live model while the mind is
stopped. While that run's go is still starting, or when its lock cannot be read, Free GPU
is refused in words and nothing is unloaded.

## Operator notes

Native `mod-ollama-chat` is outside the mind's pause. When it uses this machine's Ollama, a
native bot event can still load a model. When residency is observed while paused, **Retry Free GPU** unloads
it again. Other external GPU applications and the voice service's own models are
also outside this Ollama control. The stored pause ends on Resume, login or an
owner Discord post; starting the mind alone does not clear it.

The operator commands open their own Ollama client and do not read the stored
pause: `realm plan rivals` (beside a running mind) and, with the mind stopped,
`nightly run`, `selfies try`, `personas generate` and the library build each load
a model while `gpu:paused` is set. Run them after Resume, or choose Free GPU again
afterwards.

`gpu` is an existing-key control operation with exactly one argument:
`{"action":"status"}`, `{"action":"pause"}` or `{"action":"resume"}`.
The console exposes GET and POST `/api/gpu` behind its usual key, Host, Origin and
fetch-site gates. Status rides the existing status/SSE loop; no new polling loop
is added. Logs record counts, VRAM MB and the fixed resume reason, never chat text.
