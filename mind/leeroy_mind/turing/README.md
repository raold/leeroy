# The Turing judge (`leeroy_mind.turing`)

How distinguishable the guild's members are from a human, with the owner's own lines as the
human baseline. It comes first so the later realism work (presence, intent, emotion, reply
shape) can be measured against a "before". Two parts, one night stage, one CLI, one Lab panel.

## Switch

```toml
[turing]
enabled = true   # the default; false: no stage, no writes
pairs = 40       # forced-choice test pairs a night, 0-120 (0: stylometry only, no judge calls)
days = 14        # the stylometric window, 1-90 days back from the night's end
```

Read once at the mind's start (and by `nightly run`). A missing, invalid or unknown key means
off with the defaults. Restart the mind after changing it. Migration `*_turing.sql` adds
`turing_night` and `turing_judgement`; run `db migrate` with the mind stopped first.

`pairs` fails on its own: an invalid value (not a whole number 0-120) turns only the judge off
(no judge calls, the stylometry still runs) and is logged once as `turing_config_invalid
key=pairs`; the console's Ops tab knows the key and shows the whole `[turing]` row invalid for
such a value. Each test pair comes with the night's 12 control pairs, and each pair is two judge
calls, so the default is about 104 calls a night (the budget may lower `pairs`, never under 20),
plus up to 80 once for the baseline (the budget may lower its 40 pairs too, never under 20). Migration `*_turing_pair.sql` adds `turing_pair`. An older
`[turing]` loader reads `pairs` as an unknown key and turns all of `[turing]` off: leave it out
of mind.toml (the default applies) and remove it before rolling back to older code.

`windows` (the retired window judge's windows a night) is still accepted with any value and
ignored, here and in the console, so an older mind.toml keeps working.

## Channel families

| Family | Lines |
|---|---|
| `game` | guild, officer, party, raid, say and yell chat (`chat_line`); a conversation is a channel within one of his sessions, and for say and yell one place too. Party and raid lines count only as the console's feed shows them: in a session, his own or from a member in the line's audience (his group) |
| `private` | his whispers with a member (`chat_line`) and his Discord DMs (`discord_message`) |
| `discord` | the Discord server's channels and group DMs (`discord_message`) |

His lines are origin `human` from his guid; members' are origin `mind`. Left out: spoken lines
(voice-room lines, whispers the voice service voiced (`voice_line`), his push-to-talk transcribed
into a whisper (`voice_heard`) and Discord voice notes), addon pastes (Recount, RBS, flask checks),
deleted and bot messages, whispers between two members (never his to see) and `chat_line`'s
mirror of Discord rows (the Discord store is the source for those).

**Group DMs** (`gdm:<id>`) count in the `discord` family. He reads every group DM, and nothing
from this package reaches a member: the stylometry keeps numbers and fixed labels only, and the
blind judge keeps no phrase from a group DM (below).

## A. Stylometric distinguishability (no model, deterministic)

Per line (`features.py`): words, apostrophes in contractions (`i'm`, `don't`) and contractions
without one (`im`, `dont`), all-lowercase, a leading capital, end punctuation (full stop,
question mark, `!`, ellipsis), full stops inside the line (fragment chains), commas, chat
shorthand (`u`, `idk`, `rn`), laughter, emoji, emoticons, questions, lines about "you", lines
naming someone, seconds since the line before in the conversation, hour of day (as sine and
cosine), and burst position (follows the speaker's own line; part of a burst of two or more).

Per family (`stylo.py`): his lines against an equal, seeded sample of the members' (at most
1,500 each; at least 30 of each or the family reads `too_few`). No member is more than 5% of the
members' sample, or more than an equal share when fewer than 20 members spoke, so one chatty
member cannot set the tells; when the capped lines fall short, both sides shrink to fit. Then an
L2 logistic regression in
plain Python (`classify.py`: the mind's venv has no numpy), grouped 5-fold cross-validation
repeated over 3 fold draws (a conversation stretch, cut at 30 minutes of silence, never sits in
two folds; folds keep both classes evenly spread), the folds' held-out AUCs averaged, and an
approximate interval from a cluster bootstrap over those stretches (see Limits). AUC 0.5 means the members read like him; 1.0
means they are always told apart. The folds' AUCs are averaged rather than their scores pooled:
pooling carries each fold's intercept, which leans against that fold's own class balance and
drags a no-signal AUC under 0.5. The top features are the ones
whose single-feature AUC is furthest from 0.5, shown in words with his value and the members',
such as how often each side writes contractions with an apostrophe (i'm, don't).

## B. The forced-choice judge (night, reflection model)

`pairs.py`. The old window judge (below) called about 90% of members human and scored at or below
chance; this one asks a narrower question and checks itself every night.

**A pair** is two excerpts of private chat (his whispers with a member, or a Discord DM; a
conversation stretch ends at 30 minutes of silence), each up to 6 masked lines and then one
marked line, with times as `[m:ss]` from the excerpt's first line, so the marked line's delay
shows on both sides. The reflection model reads the fixed prompt (`SYSTEM_PAIRS`: no overlay, no
persona, none of the night's generating invariants) and answers `{"why": <at most 200
characters>, "human": "1" | "2"}`: which marked line a person typed. In each excerpt the marked
line's writer is X and the person X talks to Y; every other known name is `[name]`, at any length
and with its ending as typed. Each pair is asked twice, his excerpt first and then second. The
score is about the pair's designated `other` line: 1.0 when it is picked in both orders, 0.0 when
his is, 0.5 when the orders disagree, none when an answer is unusable. The reason is never stored
or logged; only the side picked is kept.

| Kind | His excerpt ends with | The designated excerpt ends with | Reads |
|---|---|---|---|
| `test` | his line answering her | her line answering him, the same stretch | the night's measure: her share picked as human, 50% = reads like him |
| `negative` | his line answering her from before her line (in her stretch, else an earlier stretch of the conversation; never a later one, else the draft is skipped), so it never shows the line the draft stands in for or anything after it | her raw first draft in place of her line (`bakeoff_turn`: `first_reply` when a later call was sent, else `reply`; before guards, texture and timing), shown at her real line's time | the gate: the draft caught at least 70% of the time (`NEG_FLOOR`) |
| `positive` | his line answering a member | another of his lines answering a member, another conversation, the same medium | a reading only, never a gate: the designated side is a coin toss, so it is 50% in expectation whatever the judge does; its tie rate shows how often the orders disagree |
| `baseline` | as `test` | as `test`, from 2026-11-01 to before 2026-11-15 (before the typing texture) | the "before" every later night is read against; scored again on the next night until one counts |

A night plans `pairs` test pairs and 12 controls (`CONTROL_PAIRS`): 6 negative and 6 positive.
Fewer than 6 of her slots with a captured draft (`MIN_DRAFTS`) means no negative pairs, and the
night reads `too_few`. Controls are chosen first, so a thin night keeps them. No line is marked
twice a night, a slot whose draft is a negative tonight is not a test too, a member line or draft
judged on an earlier night is never judged again (his lines may be), and each conversation gives
one pair before any gives two, newest first. A drafted turn
whose first draft was silence ("(nothing)") is never shown.

**Examples.** Before the excerpts, up to 4 labelled lines (`EXAMPLES`): two of his private lines
("a person") and two an AI's: the member lines he flagged as bot moments (`signals.flags`, newest
first), else raw drafts. None comes from the night's pairs, nor is a draft of a line shown
there, nor the real line behind a negative's draft. No baseline pair shows an example line: such
a stretch is skipped, never spliced.

**Validity.** A night counts only when the judge proves itself that night (`night_check`, which
gives the status and its reason):
- **position**: over every answered call of the night (every kind, the baseline's units that
  night included), the share of "1" lies in 40-60% (`POS_BAND`). A judge that reads the lines
  answers "1" in about half its calls, since every pair is asked both ways; one that follows the
  position does not (reason `position_bias`, checked first: such a judge ties every pair and so
  misses the drafts too).
- **drafts**: the raw drafts are caught at least 70% of the time (`drafts_missed`).
- **enough of both**: at least 5 scored negative pairs (`MIN_SCORED`; 6 are planned, so one may
  go unanswered) and at least 10 answered calls, else `too_few` (`drafts_too_few`,
  `calls_too_few`).

`ok` nights only: `turing report` gives a night's member rate (with a 95% interval from a cluster
bootstrap over conversations, `pair_rate`; one conversation gives no interval) only when the
night is `ok`, and `n/a` with the reason otherwise; it pools the test pairs of the `ok` nights.
A baseline counts when it is complete (every planned pair written but at most 2, failed units)
and the night that scored it is `ok`; its rate is over the pairs actually written. The report
reads the newest that counts; with none, the newest complete one (else the newest), flagged with
the reason and no change from it shown.

**The old window judge (retired, uncalibrated).** `judge.py`: windows of 8-12 consecutive lines
(speakers as A, B, C), per speaker human or AI with up to three tell codes, scored as balanced
accuracy. The night no longer runs it; its stored nights stay in `turing_judgement` and the report
shows them labelled "retired (uncalibrated)". A tell phrase was kept only from a window wholly on
public channels. The bake-off still uses its windows and scoring (`bakeoff/README.md`).

## The night stage

`turing`, reflection model, after `forget` (the last base reflection stage, so no model swap).
Units, each one transaction: `stylo` (part A, read on a read-only connection in a worker
thread); `plan` (the night's pairs and examples, saved in meta `turing:pairs:<night>` so a
resumed run judges the same ones); `baseline` (only while no baseline that counts is stored, so
a partly written one or one from a night that did not count is planned afresh the next night, at
most one a night; up to 40 test pairs from the baseline fortnight, saved in meta
`turing:baseline:<night>`); then
`p1`..`pN` and `b1`..`bN`, one pair each (two JSON calls), each writing its `turing_pair` row.
`pairs = 0` plans nothing and makes no call. The night's budget counts two JSON calls per pair
unit left and may lower `pairs` and then the baseline's size (degrade step `turing`, after
`snaps`, neither under 20). A row written again replaces itself (`ON CONFLICT`). A failed
judge call is that unit's failure and is tried again on a resumed run; a pair whose lines are
gone is written with no answer; the owner's GPU pause stops the night like any stage. Logs:
`turing_attached` (pairs, days), `turing_stylo` (family, status, AUC, counts),
`turing_pairs_plan` (test, negative, positive and example counts), `turing_baseline_plan`
(pairs), `turing_pair` (unit, kind, status, the side each order picked, score),
`turing_pairs_night` (the night's status and reason, test pairs, drafts and their share, the "1"
share and answered calls); never text.

## The panel (no model)

`turing_panel` (`panel.py`): a model-free stage after `threads`, attached with `turing` while
`[turing] enabled`. One unit per source, each computed on a read-only connection over the
night's window (since the last night) and written in its own transaction to `turing_panel`
(migration `*_turing_panel.sql`: night, metric, family, value, n, where n is the sample the
value was measured on): `perception`, `speech` and `play`. `play.emote_rate_bots_native` counts only emotes the game produced:
the mind's own (via_bridge echoes, never stored; a send leaves no durable row) are not in it. A failed unit writes
nothing and runs again on a resumed night. Log: `turing_panel` (night, unit, metric count).
Every unit is called as `compute(conn, *, human, start, end, names)` (his names); a unit with
other keywords gets an adapter in `panel.py`. `panel.TARGETS` holds each metric's id, baseline
and target from the round's measurement map, and whether a gate may use it.

**`perception.*`** (`leeroy_mind.perception`): what a reply prompt to him carried of what he had
just seen. A reply prompt is a captured `bakeoff_turn` on a game channel, of kind
`reply_human`; the prompt is its composed user message. What he saw is read from the stored
events and his lines, never from the prompt's own blocks, and the package never imports the
code that builds them. Only what happened before the prompt was composed counts: the row's
composition time (`composed` in its shape, bakeoff/README.md), else, on a row captured before
it was kept, the line's time less 90 s (the deadline of a game answer to him, which bounds the
model queue, the generation and the first line's typing) or, when later, the time of his line it
answers (a reply is composed after it; found as the sandbox replay finds it), with each window
reaching back from the line instead. The windows below count back from that. Each rate is
covered / eligible:

| Metric | Eligible (she saw it too) | Covered when the prompt has |
|---|---|---|
| `bg_result` | a `bg_end` (or a later `bg_score`) of a named battleground within 5 min, with her in it | its name with won, lost, win, loss or a score, in one block |
| `boss_name_block` | a boss killed or wiped within 5 min, with her listed | its name under `Recent events:` or `What just happened` |
| `kill_time` | that fight, when its engage is stored | its length by the server's clock, within 1 s, as `N s`, `N sec`, `N seconds` or `m:ss`, anywhere: his Details! head and the kill lead's line in Chat count |
| `meter_rank` | his meter paste row (party or raid) within 3 min naming her at rank R | R as `2nd`, `#2` or `second`, within 60 characters after "you" |
| `his_death` | his death within 3 min, while she was in his last group or his zone | one of his names within 40 characters of died, dead or death |
| `achievement` | an achievement within 2 min, and a guild gz after it | its name |

`stale_anchor` (over the replies): the grounding card holds up as "facts; keep to them" a raid
that ended before the newest thing she saw. The card's hygiene and the prompt's size are
measured over every captured game prompt, whatever its kind, since every kind carries the same
card:
- `location_contradiction` (over the prompts with an awareness card): the card's "Location:
  zone, map" names a map the zone is not on. A zone's map is the majority of the bridge's own
  (map, zone) pairs on chat lines; the mind's own lines carry the talk world's lagging map and do
  not vote. An instance's zone shown with the continent it lies on is stale, not contradictory.
- `combat_unknown` (over the same prompts).
- `tokens_<channel>`: the median estimated tokens (characters / 4) of the system message plus
  the prompt.

**Speech** (`speech_panel.py`, the definitions table in its docstring): S1-S24 and F1, the
before and after numbers of the speech-restraint work, on the corpus's typed lines (machine
text, spoken and deleted lines left out). A reply to him is a member line whose previous line in
its whisper pair or DM is his; an episode a member opens is her line after 2 h of silence there;
play hours are his sessions'. Among them: his paste bursts' replies (`game.replies_per_paste`,
gathered as the engine gathers a burst, counted by the lines' recorded trigger) and the replies
planned on his machine rows (`game.machine_rows_answered`); DM length against his
(`dm.ratio_median`, `dm.shorter_share`, `dm.p90_words`); false absence (`private.absence_*`);
who opens private talk (`private.openers_per_play_hour`, `private.opener_members_7d`, and
`private.opener_circle_share` over his close circle, `talk/circle.py close_circle` with
`CIRCLE_N = 8` at the window's end); private typography; stage directions, his names, epithets,
hedges and "honestly" (the detectors in `talk/restraint.py`); costume density; disagreement per
agreement between members in guild chat and on Discord; and the KEEP FAST guard,
`dm.latency_p50` and `whisper.latency_p50`. `dm.hedged` (S19) and `flags.per100` (F1) are
reported only, never a target or a gate. The `_7d` metrics read the 7 days before the window's
end and `cast.costume_density` the 14 days before it, whatever the window, so a nightly row
compares with the baseline.

**Picker** (`pickerpanel.py`): the installed reply picker as a second judge, on the CPU. It writes
nothing while none is installed. On the pairs the night judge judged in the window (the night before's),
both lines said after the picker's training cut: `picker.pair_auc` (his line above hers),
`picker.neg_caught` (his line above a raw draft) and `picker.pos_rate` (the designated one of two of
his, 50% in expectation); `picker.blind_auc` on the latest blind set, when there is one (a malformed
set is skipped: log `turing_picker_blind_skipped`); and `picker.sent_score_median` over the members'
lines, a seeded sample of 400 at most, a diagnostic only: best-of-n selects on the picker, so it never
measures progress. It scores through `talk/pickclient.py`: the baseline in this process, an ONNX picker
in the picker process (`<repo>/picker/.venv`, CPU only). When that is missing or fails, nothing is
written (log `turing_picker_no_client`), nor when the unit takes over 3 minutes or its stage is
cancelled, as by his login (log `turing_picker_stopped`); its process ends with it.

## Reading it

- `python -m leeroy_mind turing report [--days 14] [--json] --data-dir D`: the forced-choice
  judge first (each night's status and reason, its member rate with its interval only when it
  counts, the drafts caught, the first excerpt's share of the answers, his line against his own
  as a reading; the valid nights pooled; the baseline and the change from it; under `pairs` in
  `--json`, present once any pair is stored), then the stored nights per
  family (AUC with its approximate interval, the old judge's balanced accuracy, labelled retired
  (uncalibrated)), the latest style tells in words, and the old judge's top caught tells with up
  to three phrases each. Read only; an older database reads "Not set up yet".
- `python -m leeroy_mind turing run [--days 14] [--json] --data-dir D`: part A now, on mind.db
  opened read-only. No model, nothing written. Safe while the mind runs.
- `python -m leeroy_mind turing texture [--until YYYY-MM-DD] [--days 90] [--json] --data-dir D`
  (`texture.py`): the typing texture (`talk/style.py`, `[talk] texture`) replayed on the stored
  game and private lines. Members' lines are typed again with the current `style.Calibration`
  (their own abbreviations put back into words first); his are left alone. Per family it prints
  the AUC over the words alone and each mechanical feature's rate (apostrophes, commas, fragment
  chains, last full stops, shorthand), his beside the members' as stored and as typed again, on
  all days and on two halves split by day (fit on one, confirm on the other), and how the habits
  spread over the members. `--until` is the day the texture went on (2026-11-15 on the live
  install): a line already typed with it would get it twice. It cannot replay case, or how the
  model's drafts change once textured lines are its chat history. Read only, numbers only.
- `python -m leeroy_mind turing perception [--days 14] [--json] [--turn ID] --data-dir D`: the
  perception report now (`--turn`: one captured prompt's categories as 0/1 counts), and
  `turing panel [--days 14] [--json]`: every panel metric now, unit by unit, each with its id,
  baseline and target from the measurement map (or "report only"). Both compute from the source
  tables on mind.db opened read-only and never need `turing_panel`, so they run on a database
  that has not migrated yet. Counts and rates only, never text.
- `python -m leeroy_mind turing picker export --out <repo>/picker-data/datasets/<YYYYMMDD> --cut
  YYYY-MM-DD --bank-version V [--seed S] --data-dir D` (`pickerdata.py`): the reply picker's masked
  training pairs and holdouts, with a manifest of counts. The drafts from after the cut are marked
  `gate_only`: no training step may read them, and the baseline's stops with an error at one. It
  prints counts only, and warns when `turing/blind.toml` lists no `places` (no town is masked) or no
  `owner_life` (which screens blind sets, never this export). The files hold private text: they stay
  in the ignored `picker-data/`. **The manifest stays with the data and never goes to an outside
  judge**: it holds the seed, and with it the opaque speaker and conversation ids can be worked back
  to the members' guids.
- `turing picker baseline --dataset DIR --out FILE [--score HOLDOUTS] [--score-out FILE]`
  (`pickerbase.py`) trains the standard-library baseline on the dataset's `train` pairs and scores
  the held-out ones, the public pairs of HOLDOUTS, and from mind.db the night judge's pairs and the
  latest blind set, lines said after the cut only. `turing picker gate --dataset DIR [--scores FILE]
  --baseline-scores FILE --out FILE` (`pickergate.py`, whose docstring gives the scores file's format)
  prints gate P0's checks and decides `onnx`, `baseline` or `none`: a check without enough data is not
  passed, and scores of a model trained on another dataset (an ONNX picker says so in its folder's
  `version.json`), or two pickers not scored on the same public and judged pairs, are refused. It is
  `onnx` when that picker passes every check, the margin over the baseline among them, else `baseline`
  when that passes its own. `turing picker install --gate FILE --data-dir D` runs that gate again over
  the files it names and, when nothing has changed, points `picker-data/current.json` beside the data
  dir at the model; `turing picker status` shows it. Models and scores go to `picker-data/` too, each
  in a new file.
- `turing picker prepare --dataset DIR --run picker-1 [--train-root F:/leeroy-train] --data-dir D`
  (`pickerrun.py`) writes the plan of the GPU run that trains the ONNX picker, `gputrain/plans/<run>.toml`,
  and starts nothing: the run waits for his go like any other. Its phases are `bench` and `public-replies` on the
  live model, `train` on the free GPU, then on the CPU `export` (ONNX, and the scores of what was held out)
  and `gate`; all but the last run in `<repo>/picker/.venv`. When the live model's replies to the public
  contexts are there already (the folder is named by its digest, which `/api/tags` gives), `public-replies`
  is left out; a reply counts only for the lines it answered (`context_hash`, a rule both packages keep to by their
  golden file). It writes the judges' masked lines to `judged.jsonl` in the run's folder,
  `picker-data/models/<run>/`, where everything the run makes goes: both pickers are scored on those,
  so the judged pairs of later nights do not count. The contexts and the replies that were there are copied into that
  folder too, and the plan's inputs are the copies: another run's go adds to `replies.jsonl` in the train root. It
  refuses when the dataset, the contexts or the base model is missing, when a package of picker/'s `train` extra is
  missing in its venv or not the pinned one, when the export was made with another live model or has fewer than the
  100 prompts `bench` takes, when replies are there, few or all, that were asked for with another card or preset
  (`leeroy_picker public check`), and when `train` would refuse what is there: fewer than 200 contexts of people
  held out or, with the replies there, whatever `leeroy_picker pairs check` ends with. It warns when the night judge has fewer pairs from after the cut than the
  gate takes. A run that was stopped goes on with the
  same plan and another go; once `train.jsonl` is there, `prepare` refuses that id. When the live
  model's tag has other weights by then, the go ends with `live_model_changed`, and the picker of the new weights
  takes a new id.
- `turing picker gate --dataset DIR --run RUN_DIR` is that run's last phase: it trains and scores the baseline
  on the run's `holdouts.jsonl` and `judged.jsonl`, runs gate P0 into `gate.json` and prints the run's JSON events
  only (`decision_onnx`, `decision_baseline`, each check's value). With `gate.json` there it runs the gate over the
  files again and ends as the first time, or with `gate_refused` when they give another one. What it lets through is
  installed by hand.
- The console's Lab tab, panel **Turing**: first the forced-choice judge, once a pair is stored
  (`labmodel.pairsView`): the valid nights pooled, the baseline and the change from it (or why it
  does not count), and by night its status and reason, the member rate only when the night
  counts (else n/a), the drafts caught, the first excerpt's share of the answers and his line
  against his own. Status and reason arrive as codes and show as fixed words: counts, rates and
  dates only. Then per family a trend chart (solid: style AUC; dotted: the retired judge's
  balanced accuracy, uncalibrated; dashed: 0.50, chance for both), the latest headline, the
  style tells, what the retired judge caught and the nights.

## Limits

- His lines are few in some families (Discord channels: a handful), which reads `too_few` until
  he writes there. The game family depends on how much he played inside the window.
- Lines inside a conversation are not independent; the bootstrap resamples whole conversation
  stretches. It resamples the held-out lines over the fitted folds and does not refit, so the
  printed interval is approximate and too narrow: near 0.5 it covers about 85%, not 95%. On
  invented data with no signal and 120-170 lines a side, one measurement's AUC spreads about 0.03
  to 0.05 (one standard deviation) around 0.50, and the difference between two measurements of
  separate windows spreads more. **A change under about 0.10 between two nights or windows is
  within noise.**
- The window is `days` long (14), so a change to how members type shows only as fast as new
  lines replace old ones in a family: after the typing texture went on (2026-11-15) the next
  night's game and private windows held about 1% textured member lines, because he had not
  played since. Compare windows that lie wholly after a change, or replay it (`turing texture`).
- Latency and bursts are partly properties of the talk pipeline's timing, not the model's
  writing; they are real tells all the same, since a human reader sees them.
- The judge is the same reflection model every night and sees a small sample; read its rate as
  a trend over a week or more of valid nights, not night to night. Six pairs per control make a
  coarse gate: one control pair moves its share by about 8 to 17 points.
- The negative control's drafts come from `bakeoff_turn`, which holds nothing from the baseline's
  fortnight (the capture came later), so the baseline has no controls of its own: it is read on the
  same judge, not on a validated night.
- An optional reply scorer exists and is not part of a night: `lab.judge.score_lines(reasoner,
  lines)` scores the replies of a window of `corpus.Line` 1-5 on the live model (lab/README.md,
  "The judge"). It is below the lab's bar for agreement with a strong grader, so nothing here
  reads it yet.

## The external blind set (`turing blind`)

The in-house judge is no evidence of progress, so the experiment of 2026-12-05 is re-runnable:
fresh judges with no context see masked lines and say which are his. `turing blind build --out
<data dir>/turing/blind/<name> [--since YYYY-MM-DD] [--seed S] [--skip <earlier name>]` writes
`blind-lines.md` (60 single whispers and DMs: 15 his and 15 members' in each medium, one line per
member a side, none inside an excerpt), `blind-convos.md` (10 excerpts of 4-8 lines, 8 DM and 2
whisper, the human's letter drawn, real `(m:ss)` times), `blind-key.md` (the truth, never shown),
`manifest.json` (counts, and lines left out per rule and side) and `JUDGE.md` (the answer format
`L<n> | H|A | confidence | tell`, `C<n> | human=A|B | confidence | tell`). The same seed and data
give byte-identical files. Give the judges the first three of those files (JUDGE.md, lines,
convos), save each one's answers as `judge-<name>.md` beside the key and run `turing blind score
--out <that dir>`: per judge lines correct, balanced accuracy, AUC, excerpts, by medium, and the
items every judge got right or wrong. Re-run it after each phase; the baseline is 93% for the
strongest judge.

Left out of both sides by the same rules, in order: `admin` (the bot setup: "the mind", "the
server", "the bot(s)", chatbot, ollama, "the model", /cmd, !cmd and .dotcommands; not "..."),
`owner_life`, `meetup`, `explicit`, `gendered` (words that give a sex away: babe, baby, girl(s),
ma'am, miss and man as address, sir, bro, dude, handsome, beautiful, gorgeous, my or your
gf/bf/wife/husband/hubby, and self statements such as "i'm a woman"; curly apostrophes count;
extra terms in `gendered` of blind.toml), `photo`, `one_word`. The word
lists for `owner_life`, `explicit`, `places` and `guild_names` come from the local
`mind-data/turing/blind.toml` (top-level lists `owner_life`, `explicit`, `places`, `guild_names`,
`gendered`; never committed). Without the file `build` refuses (exit 2), since a set without those
lists could carry unscreened lines to an outside judge; `--allow-empty-lists` overrides. `explicit` only keeps such lines out of a set shown to outside judges; it never touches
what the guild says. Names (cast, real names, his, persona relationships) become `[NAME]`, home
states and `places` `[PLACE]`, guilds `[GUILD]`, however they are typed: any case, with or without
their accents and apostrophes, their words apart, hyphenated or joined ("new-ashford",
"nightsfall"), between underscores, possessive. A name inside a longer word stays
("belrabot", "Zul'Gurub"). **Pet and family names are NOT masked**
(persona facts hold them only as free text), and no regex catches every leak.

**A person must read every set (lines and excerpts) before it goes to outside judges**, and
remove or replace what leaks a name, a pet, a family member, a place or a private detail
(rebuild with a new `--seed` or add the word to `blind.toml`).

`build` also refuses a set directory that already has a key unless `--replace`; `--lines` must be
a multiple of 4; the manifest records the seed and the `--since`/`--until` window (defaults
resolved at run time: 30 days back, now), so the same seed, window and database give the same
set; `--skip <name>` leaves an earlier set's lines out and no excerpt reaches across them. `score`
reports an unreadable judge file by name and goes on, counts unparsed rows, unknown ids and
duplicate answers (kept out of the denominators), clamps confidence into [0, 1], and exits 1 when
there are no judge files.

A set holds masked chat lines, so `--out` must lie below `<data dir>/turing/blind/` and be
reached through no link or junction (anything else, a git checkout included, exits 2); output
carries counts only. Read only on mind.db. Mind-only, no switch.
