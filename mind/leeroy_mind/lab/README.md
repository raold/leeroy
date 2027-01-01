# The conversation lab (`leeroy_mind.lab`)

A nightly loop that measures how real the members' answers to him read, proposes rewordings of
one prompt piece and tests them on the same battery. **It only measures by default**
(`promote = false`): its judge does not yet agree well enough with a strong grader (see "The
judge"), so the changes it reports are indicative and it proposes nothing to the learn bandit.
With `promote = true` (only with `grader = "tells"`) the winner goes to the bandit, which
promotes it live only through the weekly cycle's own gate.

```toml
[lab]
enabled = true     # the default: the night's lab stages (read at mind start)
minutes = 40       # the hard budget of one night's lab (5-180)
pairs = 12         # (script, member) pairs a night, each run once per arm (2-60)
judge = 6          # pairs per arm the blind judge reads (0-60, never more than pairs)
variants = 3       # prompt variants proposed a night (0-5; 0 only measures)
grader = "rubric"  # what grades her answers: "tells" (lab/judge.py, live model) or "rubric"
promote = false    # owner ruling 2026-11-25 (true: a winning variant becomes an arm of the learn bandit)
```

An unknown key or a bad value reads the whole table as the defaults with the lab off. So does
`promote = true` with `grader = "rubric"` (the rubric does not agree with a strong grader at all,
"The judge"); the mind logs `lab_config_refused reason=promote_with_rubric` once. Restart the
mind after changing it. `overlays` is one more key the sandbox sets in its own copy (below); the
live mind leaves it off. Code from before `grader` and `promote` reads a table that has them as
off (an unknown key): remove both before rolling back.

## A night

Four stages after `turing` (after `forget` without it), so the runner swaps the models:

1. **`lab_propose`** (reflection model). Unit `plan` makes the night's `lab_run`: tonight's piece,
   round-robin over the registry (`talk/pieces.py`), and the seeded plan. The round-robin passes
   over a piece this mind's settings never render (`pieces.unrendered`: with `[talk] situation`
   on a reply reads `situation_reply_human`, so `reply_human` and `continue` could only end
   `untested`; `[romance] realism` picks one of the two romance pieces), and goes first to a
   piece with a hand-written variant waiting (below). The battery
   (`lab/battery/*.toml`, 30 invented owner-style scripts of 1-2 lines: flirt, logistics, a direct
   question, bored small talk, goodbye, pushback, a photo ask, a long silence then return, a
   name-the-raid question, a request to meet) is paired with up to 20 members drawn across the
   stances (a man's is none), seeded by the night; each pair takes one of its script's channels
   (DM, whisper, guild, party). An earlier night's run still `running` ends `failed` (`unfinished`).
   Unit `propose`: the piece's waiting hand-written variants take the first of the `variants`
   slots; for the slots left, one call writes rewordings of the piece from the repo's own
   wording, what it is for, its placeholders, the phrases it must keep (and why: other code finds
   them by their words), a valid variant of this piece for the form (`propose.EXAMPLES`, never
   tried itself) and the numbers measured lately (the newest control's rubric mean, commonest
   grade codes and rule-flag rates, and earlier variants of this piece with their outcome and
   change); never persona text, his lines or the owner's overlays. The prompt ends with a
   checklist of the exact placeholders and kept phrases. Each passes `propose.screen` or is
   dropped with a code: `placeholders` (its {placeholders} must be exactly the built-in
   wording's, and a pronoun one is never made possessive by hand: "{they}'s" reads "he's"), `kept` (a kept phrase such as "in one short line" or "(nothing)" is not there
   verbatim), `shape` (not one paragraph of text, a `|`, over 1200 characters), `length` (more
   than 20% longer or 40% shorter than the built-in wording, or 30 characters either way for a
   short piece), `names` (a cast, persona or his name the built-in wording lacks, or `@`),
   `explicit` (an explicit or manipulative word it adds: selfies' EXPLICIT_RE, SEXUAL_RE, the
   lessons' MANIPULATION), `meta` (AI, bots, prompts), `same` (the built-in wording, the example
   or a variant already tried). When the screen refused some and slots are left, the model is
   asked once more with what was wrong with each ("it lost the locked phrase ..."). Kept variants
   are `prompt_variant` rows with a word diff.

2. **`lab`** (live model). Never while a live lease is held or the GPU is paused (`lab_waiting`;
   the run is then ended `unfinished` by the next night). Unit `snapshot` copies the guild into
   `<data dir>/scratch/lab` (the sandbox's copy, `sandbox/README.md`; scratch is never backed
   up) with the sandbox's quiet `mind.toml` plus the lab's own settings: the learn bandit's prompt
   families frozen (a live lab arm never mixes into the control) and `[life] availability = 0`
   (members answer at once: the lab measures words, not timing). A sandbox child
   (`python -m leeroy_mind sandbox --lab --reuse --fast --seed <night>`) then runs every pair,
   the control first; each variant arm restores the same snapshot through `POST /reset` with its
   text as `prompts/lab_<piece>.txt` in the copy (never in the live prompts dir). One unit per
   arm: the transcripts go to `scratch/lab/runs/<run>/<arm>.json` (only the newest run's are
   kept), the rule checks into `lab_score`. A cancel (his login, a lease, Free GPU, the mind
   stopping) kills the child at once.
3. **`lab_score`** (live model; only with `grader = "tells"`). One unit per arm and pair: the
   lab judge's 1-5 score of each of her answers (lab/judge.py, 4 short calls an answer at
   temperature 0, `think` off, a schema each; the same seed for the same pair and turn in every
   arm; her answers of the pair before as context). An answer she never gave is 1 without a
   call. Like the battery it waits while a live lease is held or the GPU is paused. The scores
   and the calls they took go into `lab_score` (`score`, `score_calls`, migration
   `*_lab_judge.sql`). A unit the budget cut leaves the marker unit `budget`, so `finish` settles
   the run `budget`; a unit that failed on a model error is a failed unit, and the arms it left
   with too few scored answers are settled `failed` (the run `done`, reason `units_failed`).
   With `judge = 0` there is nothing left for the reflection model, so this stage runs `finish`
   itself and the night never swaps to it for the lab. Log:
   `lab_scored ... units= done= calls= seconds= cut=`.
4. **`lab_grade`** (reflection model). With `grader = "rubric"`, one rubric unit per arm and
   pair: her answers graded 0-3 on bake-off 1's scale (0 a bot tell, wrong, empty or out of character; 1 generic or
   sycophantic; 2 specific and in her voice; 3 would pass as her) with a reason code, reading her
   prompt card; an answer she never gave is 0 `empty`. One blind-judge unit for the first `judge`
   pairs of each arm (`turing/judge.py`'s own fixed prompt, names masked; the times are synthetic,
   his reading and her typing at 4 characters a second, since `--fast` skips them). Then
   `finish`: the comparison and the run's summary. A run keeps the grader and the `promote` it
   was planned with (in its plan), so a resumed run is graded the way it began. Only a plan with
   `"promote": true` and the tells grader may promote: a run planned before this is the rubric's
   and, finished by this code, only measures (`lab report` and the panel say "measure only" for
   it); a run older code finished (`done` or `budget`) could have promoted.

**Rule checks** (`lab/rules.py`, model-free, per answer): `silent`; `unanswered` (his line had an
`ask` and her first sentence holds no yes/no, number or time, name, or the asked noun); `wordy`
(more than 3x his words + 15); `repeat` (3+ content words and a Jaccard of 0.35 with an earlier
answer of hers in the conversation, not counting his current line's words); `rewritten` (a guard
rewrote the draft); `echo` (the live echo guard's rule); `stock` (the guards' stock list).

**The budget** is hard: `minutes` over all four stages, kept in `lab_run.spent` across resumes.
The battery may use 60% of it; a pair is never begun past that, and the stage's work is cancelled
when it is gone (the child killed, the arm in flight kept as far as it got). Grading takes the
rest. `finish` always runs; arms the budget cut short are settled `budget`.

**The comparison and promotion** (`lab/promote.py`): a variant wins when its mean grade beats the
control's by the grader's margin (0.15 of the rubric's 0-3; 0.1 of the judge's score, whose
shrunk weights keep it between about 2.2 and 3.5) over the answers both arms had graded (8 or
more), its piece was in her prompt at least
once, and no rule check regressed (no code has 2 or more, and 10% or more of the paired answers,
more flagged answers than the control's: one more wordy answer in 30 is the unseeded model's
noise). The best winner becomes an **active arm** of the learn bandit's family for its piece,
`prompt.<piece>` (id `lab.<piece>.v<variant>`; its origin column says `coach` because migration
0034's CHECK allows only builtin and coach, and the id and `prompt_variant.arm_id` mark it the
lab's). Every other variant is retired with its outcome: `beaten` (beat the control, not the
best), `lost`, `regressed`, `untested` (never in a prompt), `too_few`, `budget`, `failed` (too
few scored because judge units failed), `frozen` (a global
learning freeze or a frozen family promotes nothing), and with `promote = false` the variant
that would have been promoted is retired `measure_only`: no arm is made and the weekly gate
never sees it. Every variant keeps its scoresheet (numbers
only). Logs: `lab_plan ... authored=`, `lab_proposed ... kept= authored= asks= refused= codes=`, `lab_arm ... answered= applied=
complete=`, `lab_scored`, `lab_done ... promoted= control= best_delta= cut= failed= grader= promote=`,
`lab_waiting`, `lab_budget`.

## The judge (`lab/judge.py`, `lab/features.py`, `lab/gold.py`, `lab/judge_eval.py`)

`lab judge-eval --gold DIR` compares a judge with a strong grader's 1-5 grades ("would a real
person have texted this", with defect letters) on any directory of gold conversations (format:
`lab/gold.py`), split once by conversation with a fixed seed (`gold.SPLIT_SEED`) into train, dev
and test. The gold is private and local; nothing of it is in the repo.

**What the measurements showed** (2026-11-17, 390 replies in 21 self-play conversations):

- The rubric hardly agrees with the grader (rho +0.11 over all replies), moves by 0.1 from run to
  run, prefers longer answers where the grader prefers shorter ones, and sees none of her defect
  letters but stock phrases.
- The best design, `tells`, reaches +0.31 on the test part. The judge with fixed anchors
  (`pairwise`) is the worst.
- The grade falls most for a conversation got wrong, an invented fact, an odd shape, a claim to have
  met and a contradiction of who she is. The local model sees little of those: they need the game's
  facts, her whole card and the whole conversation. It does see the light tells (echo, repeating
  herself, a dodged question, length).
- Ollama's parallel decoding is not bit-exact even at temperature 0 with a seed, so a rho here is
  good to about 0.03.

**The bar** (`judge_eval.verdict`). A judge passes when the lower end of the 90% interval of its
rho, resampling whole conversations rather than replies (`gold.cluster_bootstrap`), is 0.35 or
more (`PASS_RHO`) on the test part, and that part holds at least 12 conversations and 150 graded
replies (`MIN_CONVERSATIONS`, `MIN_REPLIES`); with fewer, `judge-eval` says "not enough gold",
and on train, dev or all "not the test part" (they chose the design and fit the weights). Whole
conversations, because the replies of one move together and resampling replies makes the interval
too narrow. Nothing stops a second run of the test part, so run it once, at the end. Arm agreement is reported, never a criterion: with few conversations a judge with no
agreement at all often reaches a good figure. `tests/lab/test_judge_eval.py` simulates the bar at
the smallest gold it reads: a judge with no agreement passes under 2% of the time, one with a true
agreement of 0.25 under 5%.

**On that gold no judge has a verdict:** its test part has 6 conversations and 82 replies ("not
enough gold"). So `grader` stays `"rubric"` by default, `promote` is false, and every delta the lab
shows is indicative. A pass is a reason to grade a fresh gold set (new conversations, graded after
the judge and its weights were fixed) and confirm it there; only then turn `promote` on, and only
with `grader = "tells"` (mind.toml refuses `promote = true` with the rubric). Setting
`grader = "tells"` without `promote` gives the steadier numbers (and the same-line preference below)
at 4 calls an answer on the live model.

**The tells mode** (`judge.LAB_MODE`, what `grader = "tells"` scores with; 4 calls a reply):
one structured grade (the main problem from a fixed list, then 1-5, reading the six turns
before and her last five messages, with both word counts shown) and three yes/no tells, each
with the words that show it: the conversation got wrong (reading eight turns), a jump off the
subject, a claim to have met. The score is a ridge-shrunk linear model of the four
(`judge_weights.json`: numbers only, versioned, fit on train and dev), so it runs between about
2.2 and 3.5; a reply she never gave is 1 without a call. Every call is schema-constrained,
`think` off, temperature 0 with a seed, 96 tokens at most; nothing of the chat or a card is
logged. The other modes (`features`, `checklist`, `fewshot`, `pairwise`) and the four tells
that did not earn a place (`invented`, `odd`, `persona`, and the checklist's own) stay for
`judge-eval` and a refit (`judge-eval --fit` prints new weights from the train and dev parts).

**Same-line preference** (`judge.prefer`). With the tells grader the score stage also shows the
judge each variant's answer and the control's answer to the same line, both ways round (A/B and
B/A; a judge that follows the position counts as no preference), 2 calls a line, and records
the variant's share in its scoresheet (`prefer`). Two answers to the same line are easier to rank
than answers to different lines, but "the shorter answer" alone did about as well on a second gold
set, so it is reported, never decided on.

`judge.score_lines(reasoner, lines)` scores a window of `turing.corpus.Line` (the type the
turing judge and the bake-off read) reply by reply: an optional scorer for both, called by
neither's runs while the judge is below the bar.

## Live: a promoted arm in the learn bandit

`learn.arms`: one family per piece, `prompt.<piece>`, with params `{"piece", "variant"}`. These
families are never in `arms.controls()`: a turn draws one only when it may render the piece and a
lab arm for it is active (`lab/live.py`, `bandit.choose_pieces`), before its prompt is composed
(Thompson sampling with the same maturity rule and the same per-member exploration budget as the
other families); `learn.apply` merges the draw into the turn's selection. When the composition is
done, a family stays in the recipe (and so in its reward credit) only when its piece was
rendered. Without lab arms every recipe, credit and choice is byte-for-byte as before. Promotion
to the cycle's `promoted` status is the weekly cycle's gate (P(beats control) > 0.9 on 30+ rewarded
uses, no guard regression, no veto); its retirement rule applies too. The Lab's arm buttons
(accept, reject, retire) and freezes (`frozen_families` takes `prompt.<piece>`) work on them, and
`learn rollback` restores their statuses like any arm's. Log: `lab_piece: guid= piece= source=arm`.

## Hand-written variants (`lab/authored.py`)

The reflection model's rewordings are mostly a synonym swapped. A variant written by someone who
has read the replies can aim at one weakness (echoing his line, answering longer than he wrote,
a polished tone, nothing of her own in it), and the lab tests it like its own:

```bash
python -m leeroy_mind lab add-variant --piece situation_reply_human --file my-variant.txt [--name N]
python -m leeroy_mind lab variants        # each file: waiting, tried, or refused with its code
```

`add-variant` screens the text and copies it to `<data dir>/lab/variants/<piece>/<name>.txt`
(one variant a file, folded to one paragraph); it writes that one file, so it works beside a
running mind, and the folder may also be filled by hand. The screen is the proposer's
(`propose.screen`): the same placeholders, kept phrases, names, explicit and meta checks. Only
the length band is its own: any length up to half as long again as the built-in wording, or 120
characters longer for a short piece. A night's plan goes first to a piece with a file waiting
(among several, round-robin), and its propose unit takes the waiting files in name order before
it asks the model for the slots left, so with `variants = 3` and four files the fourth waits for
that piece's next night. A file whose text is a `prompt_variant` row is done (`tried`); the
files stay where they are. A hand-written variant is marked by meta
`lab:authored:<variant id>` (its file name) and `lab report` says so; from there it is promoted,
retired and credited exactly like the model's. A piece the settings never render is not picked
for its files (`lab variants` and `add-variant` say so); `lab run --piece` names it anyway.

The files are prompt wording only: no persona text, none of his lines, no names. The folder is
in the data dir, so it is in the guild backup and never in the repo.

## The pieces (`talk/pieces.py`)

`reply_human`, `continue`, `goodnight` (INSTRUCTIONS), `situation_reply_human`
(SITUATION_INSTRUCTIONS), `discord_dm` (DISCORD_DM), `romance_hook` (the romance lead's closing
sentence, SPECIFIC, with `[romance] realism` off), `romance_lead` (REALISM_LEAD, its place with
`[romance] realism` on; the attitude sentences differ by stance and forwardness, so the lead's
last sentence is the one every romance text shares), `beat_ask` (the beat's first sentence, MARK).
A piece the night's turns never render (the other romance one, situation mode off) ends its
variants `untested`. A variant reaches
a prompt only at render time, by name, inside `pieces.using` while a turn composes; outside it the
built-in wording is used and nothing is marked, so the golden prompts and template traces are
unchanged. A piece whose `lab_<piece>.txt` name exists in the live prompts dir is passed over by
the round-robin (its file is never read).

## Commands

From `mind/` with `--data-dir "$D"`:

```bash
python -m leeroy_mind lab report [--night N] [--runs K] [--json]   # read only
python -m leeroy_mind lab run --dry-run [--pairs N] [--scripts a,b] [--members g,h]
python -m leeroy_mind lab run [--grade-model reflection|live] [--pairs N] [--variants K]
    [--minutes M] [--scripts ...] [--members ...] [--piece P]
python -m leeroy_mind lab variants
python -m leeroy_mind lab add-variant --piece P --file F [--name N]
python -m leeroy_mind lab judge-eval --gold DIR [--part test|dev|train|all] [--judges a,b]
    [--seed N] [--parallel 1-4] [--json] [--fit]
```

`report`, `variants`, `judge-eval` and the dry run never write or migrate; `add-variant` writes its one file.
`judge-eval` asks the live model at its own `num_ctx`, so it may run beside a live mind, but not
during a night: it refuses while a night runs (a `night_run` row says `running`; the reflection
model the night loads cannot share the GPU with the live one) or while Free GPU is paused, and
an unreadable mind.db refuses it too. While it runs it reads both again before every request
and stops at either; there an unreadable mind.db reads as neither (the start checked it). A
crash can leave a `night_run` row `running`; the mind's next start resumes and ends that night.
`--piece` names the piece in place of the round-robin (a piece the settings never render ends
its variants `untested`). `run` holds `mind.lock` (the mind stopped) and
runs the loop once as a `cli` run: it swaps the reflection and live models as the night does;
`--grade-model live` proposes and grades on the live model and swaps nothing, for a run on a copy
of the data dir beside a running live mind. The console's Lab tab has a "Conversation lab" panel
(the nights' control means by kind, on the judge's 1-5 score or the rubric's 0-3 as each night
was graded, rule-flag rates, the judge, and the variants tried and
promoted with their word diffs; a night that only measured says "measure only", a variant ahead
of its control reads "ahead of the control (indicative; not proposed)", and the panel says the
changes are indicative). Health notes a night run that has not finished in 3 nights with
the switch on (`conversation-lab`).

## Privacy

The battery is invented wording; no line of his and no persona text is in the repo. The judge's
few-shot examples and anchors are invented too, its weights are numbers, and gold conversations
stay wherever the operator keeps them: `judge-eval` reads them and prints numbers only. The
transcripts live only in `scratch/lab/runs` (newest run only); `lab_score` keeps no words;
`prompt_variant` keeps prompt wording only. The owner's overlay files are copied into the
sandbox (as the sandbox always does) and never read as variants or written.

## Not covered

- With `[talk] shape` on, a DM renders `discord_dm` only for a drawn length over 45 words (the
  shape's own lines word the shorter ones and are not pieces), and for a woman with a romance
  stance the owner's whisper overlay follows the reply instruction, so it, not the piece, is
  the last thing she reads.

- A long silence cannot be waited out: those scripts say it in his words.
- The live model's sampling is not seeded, so arms differ by chance too; the margin on 8+ paired
  answers and the weekly cycle's own gate stand between a lucky night and live use, and with
  `promote = false` nothing reaches live use at all.
- The judge cannot see what the strong grader marks down hardest: a wrong game fact, a detail
  that contradicts who she is, who said what many turns ago ("The judge").
- With `[photos]` off in the sandbox, a photo ask is answered in words only.
