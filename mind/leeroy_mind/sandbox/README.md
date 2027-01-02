# The sandbox mind (`leeroy_mind.sandbox`)

Talk to the cast as the owner without the game, on a private copy of the guild, and see exactly
what each answer was made from. A real `MindApp` (the same talk pipeline, guards, beat, learned
arms and lessons, memories and prompts as the live mind) runs on a copy of the live data, with
the test suite's fake bridge instead of mod-leeroy and the real Ollama's live model. A small
HTTP API on 127.0.0.1 says his lines, flips his presence and returns every answer with its
latency, model calls, guard verdict and codes, the beat's want and use, and the exact prompt
messages that produced it. Reset puts the copy back, so a scripted conversation can be replayed
after a prompt change.

## Run it

From `mind/`, with the live mind running or not:

```bash
D=F:/azerothcore/mind-data
OUT=F:/<somewhere>/leeroy-sandbox      # outside the data dir and outside any git checkout
.venv/Scripts/python -m leeroy_mind sandbox --data-dir "$D" --out "$OUT" [--port N] [--online]
    [--fast] [--seed S] [--reuse] [--fresh-library] [--fake-llm]
```

It prints `sandbox: http://127.0.0.1:N` once the mind is up and has been greeted by its bridge.
Ctrl+C or `POST /stop` stops it. `--online` starts with him in game (else he is out of the game
and only DMs are possible until `POST /login`). `--reuse` runs on the snapshot already in `OUT`
instead of copying the live data again: the way to replay a conversation on the same state with
different code. library.db (the game library, large) is copied once per `OUT`; `--fresh-library` copies it
again.

`--fast` waits out no reading delay and no typing time: each line goes out as soon as the model
has made it (the talk pipeline's `wait_scale`, 1 everywhere else, is 0 in the sandbox), so a
scripted turn takes model time (a few seconds) instead of her typing time (half a minute for a
long DM), and `/say` settles 1 second after the last line instead of 4. Everything else is as
without it: the same prompts, beat, guards and lines. Leave it off to see the timing itself
(`latency_s`), or how realism's bursts and corrections behave over time.

`--fake-llm` puts the test suite's `FakeLLM` in place of Ollama: every chat answers "ok" and
embeddings come from its own fake, so nothing is loaded on the GPU and the live Ollama is never
asked; the copy's `[ollama] url` is also set to `http://127.0.0.1:9`, where nothing listens, so
nothing in the copy could reach the live Ollama even by building its own client. The prompts are
built exactly as with the real model; only the answers (and the beat, the guards' model reviews
and memory recall by vector) are not real. It is the way to replay an episode against new code
and read what the prompt carried (below).

A scripted conversation, one of his lines per line of the script (blank lines and lines
starting with `#` are skipped):

```bash
.venv/Scripts/python -m leeroy_mind sandbox-talk --url http://127.0.0.1:N --guid G \
    --channel dm --script talk.txt [--json out.json] [--wait 120] [--reset] [--prompts]
```

It prints a transcript: each answer with its latency, model calls (and which was sent), prompt
size (messages and estimated tokens), guard verdict and codes, and the beat's want; members'
other lines, drops with their reasons and codes, and reactions. `--prompts` prints each answer's
prompt, `--json` saves every result whole, `--reset` resets the sandbox first. For `whisper`,
`guild`, `officer` and `party` it logs him in first (`party` needs `POST /group` before).

### The API

| Request | What it does |
|---|---|
| `GET /status` | him (guid, name, in game), the live model and whether it answers, the background tasks switched off, bridge commands refused, models refused, Free GPU state, and `now`: the sandbox mind's clock (seconds), which `/event`'s and `/group`'s `ts` are on |
| `GET /members[?online=1]` | the cast: guid, name, online, stance, a summary (age, gender, region, stance, job) |
| `GET /log[?since=N&limit=M]` | the sandbox's `mind.log` lines as JSON; `next` is the cursor for the next read |
| `POST /say {"channel", "to", "text"[, "wait", "map", "zone"]}` | his line; `channel` is `dm`, `whisper`, `guild`, `officer`, `party` or `raid` (a raid needs a group of more than four); `to` the member for `dm` and `whisper`; `map` and `zone`, where he stands as he says a game line (by default where the copy has him); waits up to `wait` (default 120, at most 600) seconds; `wait` 0 returns once his line is stored (the next row of a paste follows at once) |
| `POST /login {["wait"]}` / `POST /logout` | his presence in game, as the bridge's login and logout; `wait` collects the greetings |
| `POST /group {"members": [...][, "raid", "ts"]}` | his group with those members (empty: no group); `raid` its flag, by default a raid with more than four members (a recorded raid may be smaller); `ts` the group event's server time (ms on the sandbox's clock: a recorded group, whose row is stored then; by default now); returns once the mind holds it and has stored its row |
| `POST /event {"events": [...]}` | recorded bridge events, at most 200: each an event object as mod-leeroy sends it, without `"v"`, parsed as the bridge parses a line; pushed in order, and answered `{"ok": true, "pushed": n}` once the mind has stored those it keeps (15 s at most; his `owner_flag` is kept in `owner_flag`, not `game_event`, so it is not waited for). Each `ts` is the server's ms on the sandbox's clock (`GET /status` `now`): the mind takes the event as live, and stores its row at that time, never later than now, as the live mind stores an event whose time it knows. Refused (400), all before any is pushed: the sandbox's own types (`hello`, `cast`, `ack`, `pong`, `error`), `chat` (his line is `/say`'s; a chat lands in `chat_line`, never `game_event`) and an unknown type |
| `POST /reset {["overlays"]}` | stop the mind, restore the copy from the snapshot taken at the start, start a new mind on it, him as at the start; `overlays` (piece name to text, `talk/pieces.py`) are written into the copy's `prompts/` as `lab_<piece>.txt` (the conversation lab's variants, refused unless each keeps its piece's placeholders and kept phrases) |
| `POST /stop` | stop the sandbox |

A DM goes through the control endpoint's `discord` op, the path the console's
`POST /api/discord` takes (the desk stores it, the members' answers are planned as for his real
DM). A whisper or guild, officer or party line is the bridge's chat event for his line, as
mod-leeroy delivers it.

`/say` answers once at least one answer has come and nothing has been planned or typed for 4
seconds, or at the deadline (`settled: false` when turns were still in flight). Its JSON:
`answers` (the lines that answer him where he spoke: `guid`, `name`, `text`, `latency_s`,
`kind`, `why`, `turn_id`, `llm_s`, `attempts` (the generation's model calls) and `sent_attempt`
(which of them was sent; 0 is the first draft), `guard` (`verdict`, `rewritten`, `codes` and each
review), `beat` (`asked`, `want`, `use`, `ms`, or `skipped`), `prompt` (`messages`, `tokens`,
`options`, `model`, `think`, the model's raw `reply`) and `first_prompt` when a later call was
sent), `others` (members' lines elsewhere meanwhile; never a whisper between two members),
`dropped` (turns that said nothing: `reason`, guard `codes`, any stored draft), `reactions`
(emoji on his DM) and `events` (the mind's own log events for the turn: ids and codes only).

The prompts come from the sandbox's own `[bakeoff] capture` (`bakeoff/README.md`): each is the
request whose reply became the line, **without the beat's lines** (capture takes them out, and
keeps only that there was one and its want). A line written by code (an announcement, a
fallback with no model words) has no prompt.

The API answers only a program on this machine that asks directly: the Host must be its own
address, a request with an `Origin` (any browser page) is refused, and every POST must carry
`Content-Type: application/json`. There is no key: any local program can drive it while it runs.

## What is switched off

The sandbox's `mind.toml` is the live one with these changes (`prepare.QUIET`):

- members never start a conversation with him (`[talk] whispers_per_hour` and
  `openers_per_hour` 0) and the server engine starts none (`[server] conversations_per_hour` and
  `dms_per_day` 0; the server's presence, cards and guards stay);
- off: voice and voice notes, training, the Realm and world personas, selfies (the night's image
  stages and the booth), members' photos and photo requests, banter, outreach, play styles, the
  mechanic feed, culture's calendar, loot talk, server bots and memes, new personas at night,
  offline raids and the regear, and the Ops actions;
- `[ollama] max_inflight` 2 (of Ollama's 4 slots, beside the live mind's own);
- `[bakeoff] capture = true`, so every turn's prompt is kept in the sandbox's mind.db.
- `[lab] enabled = false, overlays = true`: the lab's night never runs here, and a piece's
  `prompts/lab_<piece>.txt` in the copy is read by name at render time (`lab/README.md`).

At run time, on top of that:

- only the control endpoint, the server's presence tick and GPU lease and the signals capture
  run in the background; every other background task (the night, guild life, the Realm, the
  server's engine and DMs, godmode intents, decisions, banter, the booth...) is left out, and
  the night is never due;
- the model client may chat only with the live model and embed only with the embedding model:
  any other model (the night's reflection model, a persona generator) is refused before it
  reaches Ollama. The client is not the mind's own Ollama client, so the mind treats it as
  injected: its GPU arbiter never loads, unloads or pins a model (`NullAdmin`), and guild life
  never reads the game database;
- the bridge is the test suite's `FakeBridge` on a free port: it greets the mind with the copy's
  cast (the whole cast online, as the pinned cast is in the game) and acks only speech (`say`,
  `emote`, `ping`, `get_cast`, `afk`); every other command is refused `sandbox` and counted in
  `/status`. Nothing reaches WoW.

What stays as it is: the talk pipeline, guards, claims, awareness cards, the beat, typing
(realism and texture), learned arms and lessons, signals, memories (closed threads are extracted
on the live model, as in the live mind), the owner's dials and godmode edits.

## The conversation lab's sandbox

`--lab` (in place of `--out`) puts the sandbox in `<data dir>/scratch/lab`, the one place inside
the data dir it may be (scratch is never backed up). The lab's night stage takes the snapshot
there itself (with its own settings over QUIET) and starts `sandbox --lab --reuse --fast`; see
`lab/README.md`.

## The GPU

The sandbox uses the GPU through the shared Ollama: the live model that the live mind
keeps loaded, with the same requests and context size, so nothing is reloaded or unloaded, and
the embedding model, which the live mind pins too. Its requests queue beside the live mind's in
Ollama's four slots, so a busy sandbox can slow the live guild's answers a little. If the copy
says the GPU is paused (the console's Free GPU when it was taken), the sandbox says so at start
and its members stay silent: resume in the console, then start the sandbox again without
`--reuse`.

## The copy is private

`OUT` holds a complete copy of the guild: `mind.db` (every member's memories, his whispers and
DMs, explicit ones included), personas, prompt overlays, mind.toml (his real name), library.db,
and the prompts captured in the sandbox. It lives only under `OUT`: nothing is written anywhere
else, and the live data dir is only read (mind.db and library.db through SQLite's online backup,
on read-only connections that never block the live mind and write nothing but a reader's marks in
SQLite's shared-memory `-shm` file, as every reader does; the folders by copying). Keep `OUT`
outside anything that is synced or shared, and delete it when done (no command prunes it).
`OUT` is refused inside the data dir, around it, inside any git checkout, through a link or
junction, and when it is a folder with other things in it.

Layout: `OUT/snapshot/` (the copy as taken: `mind.db` migrated to this code's schema,
`mind.toml`, `personas/`, `prompts/`, `realm/`), `OUT/mind-data/` (the sandbox mind's data dir,
rebuilt from the snapshot at each start and reset; its `logs/mind.log`, `control.json` and
`library.db` stay), `OUT/sandbox.json` (its URL and pid while it runs).

## Testing a change before release

The sandbox runs whatever code Python imports. To try a worktree's prompt change on the same
state as the live code:

```bash
cd F:/azerothcore/mind
.venv/Scripts/python -m leeroy_mind sandbox --data-dir "$D" --out "$OUT"     # live code
.venv/Scripts/python -m leeroy_mind sandbox-talk --url ... --guid G --script talk.txt --json before.json
# stop it, then the worktree's code on the same snapshot:
PYTHONPATH=F:/azerothcore/worktrees/<name>/mind .venv/Scripts/python -m leeroy_mind sandbox \
    --data-dir "$D" --out "$OUT" --reuse
.venv/Scripts/python -m leeroy_mind sandbox-talk --url ... --guid G --script talk.txt --json after.json
```

Check which code runs: the sandbox's `mind.log` has `mind_started` with `code=` (the
`leeroy_mind` folder it imported). A worktree whose migrations are newer than the snapshot's
migrates the restored copy at each start; the snapshot itself stays as taken. The model's
sampling is not seeded, so compare several runs rather than one.

## Replaying a recorded episode

Every reply prompt the live mind sends is kept in `bakeoff_turn` for 90 days. `sandbox replay`
takes one (`--turn`, its id; or `--line`, a member's chat line: the captured turn whose lines
hold it), rebuilds the episode around it from the live mind.db (read only) and plays it into a
running sandbox, normally one started with `--fake-llm --online --fast`:

```bash
.venv/Scripts/python -m leeroy_mind sandbox replay --url http://127.0.0.1:N --data-dir "$D" \
    (--turn ID | --line ID | --from CASE.json) [--save CASE.json] [--json]
```

The episode (`sandbox/replay.py`) ends where perception's own measure of the recorded prompt
does (`observed.cutoff`, kept as the case's `cutoff`): when the prompt was composed, or, on a row
from before compositions were stamped, its line less perception's 90 s guard but never before
his line it answered (a reply is composed after the line it answers). It holds his group then
(the last group event, with its raid flag and its time; members outside the copy's cast are left
out), the game events stored in the 5 minutes before it whose server time is not after it (never
his own login or logout, by his guid or the `human` flag, which the replay sets, and never the
mind's own rows), with the engage of every boss kill or wipe among them however long before the
window it began (within the hour perception looks back), so the fight's length survives; the line
of his it answered (perception's rule, `observed.answered_line`: the trigger of the speaker's
utterance), the speaker, and, when that line is a row of an addon paste, the rows of the paste
the prompt could have read (`burst`: as the talk engine gathers one, his rows of one paste kind
on one channel within 60 s of the first, up to the cutoff, always through his own line, and, on
a row without a composition time, any later row the recorded prompt shows, as the prompt renders
a line, up to its line: the recorded prompt is the record of what it read). For each death of
his among the events it also keeps `context`: the newest zone event of him and of the speaker
before it, when the window does not hold it (perception reads a member's zone up to 7 days back
to tell whether she could see him die). Context is measured only: it is never sent to the mind
and is no observation of its own.

The replay asks the URL's `GET /status` first and goes on only if it is a sandbox (a loopback
`http://` URL whose status names a data dir with the sandbox's marker beside it): nothing else
ever gets a reset or a line of his. It then resets the sandbox, logs him in, rebases the episode
onto the sandbox's clock (below), posts `/group` with its time, the events in order through
`/event` (but group events: `/group` sets his group, from the cast) and his line through `/say`
(on its channel, where he stood; a paste's rows one after another with `wait` 0 but the last, so
the mind answers the paste once, from all of it, as live). It measures
a reply to his line only (kind `reply_human`: never a kill call, a cheer or another turn that
happens to land on his channel), comparing its prompt with the recorded one: per category of
what he saw that the speaker saw too (`perception/`), read only from what the replay brought
into the sandbox and the episode's context (never the copy's own rows: a recent match in the
copy is no part of an old episode) up to when the sandbox composed the reply (its capture stamps
the time), it prints
`category (before, after)`, whether each prompt carried it. If the speaker does not reply in
the sandbox (in a raid the mind draws who answers), the first member who did stands in and the
output says so: only what both of them saw alike (the same category with the same values, as a
boss, a kill time or his death in a fight they shared) is compared, never a fact of hers alone
such as her meter rank. When nobody replies (a turn may be left on read), the recorded prompt is
still measured and the after is `None`.

Exit codes: 0, compared; 1, the sandbox refused or failed, the URL is not a sandbox, or nobody
replied (the before is still printed); 2, refused before anything was sent: the URL is not a
loopback `http://` one with a port, a case path lies outside `<data dir>/turing/cases/`, a case
is malformed, or the turn is not in mind.db.

What the episode cannot carry: members' lines (a chat goes through `/say`, his only), so a fact
that needs one in the sandbox, such as an achievement the guild's "gz" points at, depends on the
sandbox's own members saying it before the answer is composed.

Event times: the replay reads the sandbox's clock (`GET /status` `now`) and moves every server
time in the episode by one offset (`replay.rebase`): each event's `ts`, every `*_ts` or `*_ms`
field holding a time (a realm kill's own), the group event's and the context's, so the cutoff
falls on that now. Every event keeps its age at the cutoff, and its row is stored at that age
(`/event`); every duration survives. The sandbox composes its answer a few seconds later, after
his line, so there each event is older by those seconds than it was at the recorded composition,
never younger: a death 240 s before the recorded composition is past perception's 180 s in the
replay too. What reads an event's own time (the raid's kill phase and wipe count, perception,
the awareness card's "ago") sees it as it was. Two things stay at the sandbox's now: his lines,
said at the cutoff's place (on a row with a composition time, his line came before it), and what
the talk engine notes of an event as it arrives (who is dead, tonight's notes on a member,
realism's clock). A case saved before the cutoff was kept rebases on his line's time and leaves
out any event after it, and one saved before the group's time was kept posts the group at now
(after the events it should precede): save such a case again while its row is still in mind.db.

`--save CASE.json` writes the case (the episode and the recorded prompt) before the replay, and
`--from CASE.json` replays it after its `bakeoff_turn` row is gone. A case holds his line, the
speaker's whole prompt and the events around it, so both are refused anywhere but under
`<data dir>/turing/cases/` (the `--data-dir` given, else the default), and through any link or
junction: a case is private and local, never committed.

## Not covered

- Voice rooms: with voice off, game lines are always typed, as when he is in no voice room.
- His raid: the bridge sends no boss, death or loot events of its own (`POST /event` replays
  recorded ones), guild life does not run, and raid orders are refused at the bridge.
- Members' photos, voice notes, group DMs started by the night and anything else the night
  makes: the night never runs in the sandbox, so what it would have written is not there.
- Photo files are not copied: each start logs `selfie_sync_failed` once for every member with a
  profile photo (the start's photo repair finds no files; nothing else follows from it).
