# Learning from how he answers

Each line a member sends gets a numeric reward from what he did with it. From the rewards the night
learns which way of writing works with him: a bandit over a few fixed variants (length, questions,
humour and others), short style notes from a coach, and a weekly cycle that promotes, retires or
rolls back. Live talk uses the result through `apply`.

The switches are in `[learn]` of `mind.toml`, read at start and on by default unless the table says otherwise:

| Key | What it does |
|---|---|
| `enabled` | recipes and rewards; off, nothing below runs |
| `bandit` | credits the variants each night |
| `coach` | writes style notes each night |
| `auto_lessons` | a new note is active at once, up to five a member; off, it waits for an approval in the Lab |
| `apply` | live talk uses variants and active notes |
| `cycle` | the weekly promotion, retirement and rollback |
| `capture_preferences` | keeps guard rewrites and vectors for an export ([FINETUNE.md](FINETUNE.md)) |
| `freeze`, `frozen_members`, `frozen_families` | off by default: stop learning for all, for some members or for some variants |

# Numeric line rewards

`[learn] enabled = true` enables recipe writes and the model-free `rewards` night
stage (the default). Malformed, unknown or non-boolean settings mean off. Normal
application migration creates the empty tables; disabled learning writes no
recipes, rewards, weights or reward plans and changes no prompt or send decision.
The switch is read at startup (restart required), including the nightly settings.
Signals have their own switch. Rewards screen eligible game lines themselves through the same historical screening
function as signals, including CLI nights and when signal capture is off. Failed
screening stays pending for retry. Discord and voice rooms use measured numeric
evidence without borrowing game quality or history. Empty voice transcripts are
scored too, including muted receipts; unsupported channels and overlong text also
receive only their measured components. Unobserved evidence is never inferred dislike.

`reward(conn, line_id, *, now=None)` is read-only and returns a `Reward` with
numeric parts, the weight version, and a separate `cap_weight`. Supply receipt seconds for deterministic
replay; otherwise it uses the current time. Missing learning tables return
`available=0`. No text is returned, persisted in rewards, or logged.

## Formula and coverage

Defaults are 0.40 explicit response, 0.25 engagement, 0.15 emote and 0.20
quality. Quality is a **deduction only**, never approval. A clean screen adds
zero; absent screening adds and deducts nothing.

Compute the weighted mean over measured owner-response components only
(explicit, engagement and emote). Explicit is measured when a vote, mute,
dial-down or negative nudge exists. Only the vote supplies its signed value;
controls with no vote have vote value zero. Engagement is measured when a reply,
speed, length or continuation metric exists; emote is measured when an emote
observation exists. If no measured component has positive weight, this mean is
zero. Then subtract the fixed owner penalties: 1.0 muted, 0.5 dial-down,
0.5 negative nudge and 0.1 ignored. This is the owner part.

The quality deduction is the `quality` weight times `-min(1, hits + guard_penalty)`.
The four detector hits and the maximum guard cost (rewrite 0.25, react 0.5,
drop 1) can only lower the result. A completed shared screen, a historical
signals receipt on a supported game row, a detector observation or a live
verdict establishes the available quality measurement. Discord, voice rooms
and overlong rows receive no invented game-quality measure. Retrospective
`judge_guard_*` observations do not claim that a live guard actually acted.

Add the owner part and quality deduction, keep the existing owner-veto floor
(a thumbs-down cannot score above -0.40, even with changed weights), and clip
to [-1,1]. Fixed penalties and the veto remain outside editable weights. Numeric
parts record measured flags, the owner-only weight denominator, the owner part
and quality deduction. Weight versions remain append-only; scoring uses the
latest valid version as of its timestamp. Disabled/read-only calculations use
defaults without writing. The console's Lab edits the weights
([Lab](../console/LAB.md)).

With default weights, equal evidence gives these values in game, Discord and
voice. Quality-hit examples require an actual measured hit:

| Line | Value |
|---|---:|
| Silent, no owner evidence | 0 |
| Thumbs-up | +1.0 |
| Thumbs-down | -1.0 |
| Replied, median engagement | 0.5 |
| Ignored | -0.1 |
| Muted | -1.0 |
| Dial-down or nudged against | -0.5 |
| Repeat hit alone | -0.2 |
| Thumbs-up with a repeat hit | 0.8 |

A per-line weighted mean is not monotone in added evidence. A thumbs-up with a
median reply is about 0.81, below a thumbs-up alone at 1.0; both remain strongly
positive and above silence and negative responses. This is intentional.

Engagement averages only observed components: replied, speed, length and
continuation. Latency is stored as seconds/120, so speed is 1-latency; length is
codepoints/500. A rolling 14-day median uses prior observations in the same
channel kind and **UTC hour**, excluding later observations and the current
line, bounded to 2,048 prior lines. Divide an observed value by twice a positive
median, capped at one. With no positive baseline, an observed component is
neutral 0.5. Missing observations are not zero samples. This is a provisional
normalisation, not a calibrated satisfaction measure. Friendly/romantic emotes
add and rude emotes subtract, clipped to [-1,1].

His Discord reactions (`signals/README.md`, "The guild Discord") enter the same components.
`asked_back`, `laughed`, `affection`, `topic_kept` and `sent_media` are further engagement
components at their own value when observed (no baseline; absent ones are not zeros), so a
reply with a laugh is 0.75 where a bare reply is 0.5. `turns_after` enters as 0.5 + value / 2,
so a further reply or two never scores below none. `react_positive` adds to and
`react_negative` subtracts from the emote component at half a game emote's size (a lone emoji
is +0.5 or -0.5, no harsher than his thumbs-down). `objected` is a fixed 0.5 penalty and
counts as a measured explicit response with vote value zero, like a negative nudge.
`topic_changed` is stored and carries no weight. A Discord latency is elapsed / 1800 and is
only ever compared with Discord baselines of its own kind.

**Centred on the reply rate.** He answers about 70% of the lines in his DMs, so a reply alone
would lift every arm used there alike. A Discord line's engagement is multiplied by
min(1, 2 x (1 - rate)), where rate is the share of the members' earlier lines in that kind of
room (his DMs; or channels and group DMs) he replied to over the 14 days before the line, at
most 2,048 lines, and only once 20 such lines exist. Where he answers half the lines or fewer
nothing changes; at 70% a bare reply is 0.3 and a reply with a laugh 0.45; where he answers
everything a reply says nothing. Silence stays zero, never negative; his thumbs, emoji and
the penalties are not scaled. Parts record `reply_rate`, `reply_rate_n` and `reply_centre`.
The rate is the guild's for that kind of room, not per member or per bandit context.

The planning budget uses completed reward units' own wall time, separately for
lexical and embedding screening. It uses the median nightly seconds per unit
over the last seven nights, beginning after the first measured night. Until then,
lexical work reserves 0.02 seconds and embedding work reserves a conservative
2 seconds per generation. This is not a generation-model call. A failed pre-count logs only
`rewards_unavailable`, counts zero and leaves the rest of the night's plan intact.

## Caps, time and channel scopes

The stored value is raw, clipped evidence. A separate `cap_weight` is 0.9^n,
where n is this member's line ordinal on the mind's local calendar day. Game and
Discord ranks are independent. The ordinal includes unobserved lines to prevent
volume from evading the cap. The report applies the weight only to positive
credit: infinitely many perfect lines cannot exceed 10 per member/medium/day.
Penalties and vetoes remain undiluted. Reports additionally apply a 21-day
half-life at read time.

Discord and DMs have separate baseline/report kinds, through the shared channel
helpers. They supply no game baseline, screening, session or activity. Existing
DM/whisper privacy holds; only numeric evidence is pooled, never content.

The night selects cast lines whose 120-second observation window has closed: changed
evidence first, then unscored lines he answered or reacted to, then the newest of the rest,
with a 14-day lookback. A night scores 500 lines until one night has measured what a line costs
(`reward_timing`, the dearer of the lexical and embedding modes), then as many as fit 900
seconds at that cost, at most 4,000; the stage also
stops starting units after 1,800 seconds and leaves the rest pending. A
Discord reply or emoji that arrives after a line was scored, a removed emoji, and backfilled
observations are changed evidence: the line is rescored with a new revision. A saved selection survives resumes. Later
signals or a changed owner vote revisit an existing score even outside that
initial lookback, bounded to the 120-day signal retention; each update and its
revision receipt commit together. Counts logged without content are scored this
pass, pending with an open observation window, and left_over eligible work
(including failed screening). Saved selections survive resumes. Selection, changed-
evidence scans, quality review and reward calculations run on owned read-only
SQLite snapshots off the event loop. Budgeting caches one prepared count. Failed
screening leaves its unit incomplete; the signals stage's separate 200-line cap
cannot prevent rewards from being screened and scored.

The stage uses no generation model. When claims or semantic guards are enabled,
it uses the existing background embedder, as the shared signals screening does. Normal startup and `nightly run` attach it when enabled,
after signals when present, otherwise after threads. Schema availability is
cached per Store at attach; disabled learning writes nothing.

## Recipes and inspection

Preference export, held-out evaluation, optional guard-evidence capture and the
manual training outline are documented in [FINETUNE.md](FINETUNE.md). All export
and scoring commands operate on a scratch backup without source writes or model
calls; capture has its own switch and does not train or alter talk decisions.
Snapshots live in the data directory's scratch folder and are always removed.
Guard pairs contain plain text on both sides; an owed fallback to the original
is not a rewrite. Discord parent IDs are resolved before vector attribution.
Offline ration checks use only mapped earlier delivery receipts; expired or
unmapped receipts have no coverage. Private capture expires after 90 days in
the reward night, and capture errors cannot roll back recipes.

### Nightly talk coach

`[learn] enabled` and `coach` (both on by default) run `talk_coach`, one reflection
JSON call per member with at least ten rewarded lines in the most recent day
of the night's window, at most twenty members. Both switches default on;
invalid settings disable learning. Planning reserves one JSON call per possible
member before rewards run, so a first scoring night also budgets the coach.

Each call sees the best and worst three exchanges in that member's most-observed
room, with the owner's preceding line and bounded recent context. It never mixes
rooms or game and Discord text. Whispers and DMs contain only that member/owner
pair and can produce only whisper lessons; group/voice evidence only group
lessons. Officer game/Discord/voice exchanges, private/unknown voice rooms and
unsupported channels are excluded. An exchange without an
identifiable recent owner line is omitted. Choosing one room per night is a
deliberate privacy boundary; other rooms may be coached on later nights.

The payload carries the member's own `member_pronoun` (She or He, from the player's
gender), and a note opening with the other pronoun is refused at storage and at use.

The strict schema accepts up to two third-person style notes of at most 25 words,
a no-manipulation attestation and a minimum forward dial. Real-name, explicit,
manipulation, person, scope and dial screens apply before storage. These are
bounded rule-based screens, not a proof that arbitrary prose is safe. The later
live-talk integration must recheck scope and current dials before using lessons.

With `auto_lessons` (the default) a member's new lessons are active at once, up to five;
overflow, and every lesson with it off, stays proposed. Both expire after fourteen days.
The model receives numeric per-lesson counts and mean rewards with versus without
the lesson in the same room, and can reinforce displayed IDs (extend expiry) or
drop them (expire immediately). These are observational comparisons, not causal
estimates. No text from earlier lessons is included in that feedback payload.

When the optional bandit registry is installed, the schema also accepts one closed
numeric/enum arm proposal. The registry validates its parameters, dial bounding
must leave it unchanged, and `arms.propose` stores it inactive. Without that
registry, the schema requires a null arm; coaching still works.

`python -m leeroy_mind learn lessons --data-dir <data> [--guid N]` opens the
database read-only, without migration, and prints unexpired active/proposed notes
to the terminal. Text never enters logs. The stage only stores notes; the `apply`
switch below, on by default, is what brings active ones into live prompts. The Lab
provides approve, veto, expire and freeze controls.

The central outgoing-line commit writes one recipe per generation, anchored to
its first delivered line, in the same transaction as `chat_line`. Later fragments
from that generation link to the anchor through `talk_recipe_line`. This includes
game, voice and Discord delivery paths. The recipe uses a nested savepoint: a failed recipe rolls back only analytics,
logs a fixed code and keeps the acknowledged chat row and world bookkeeping. Existing disabled behavior
uses the original insertion path.

The night waits until the last fragment's observation window closes and writes
one `talk_reward` row at the recipe's anchor. Numeric evidence from all fragments
is pooled before the existing formula: repeated signal kinds count once (maximum
value; minimum latency and minimum explicit vote), a reply cancels a fragment's
ignored observation, and any thumbs-down wins over another fragment's thumbs-up.
Screening hits are unioned and penalties are not multiplied by fragment count.
Silent fragments do not dilute an actual response. Positive saturation uses the
first line's existing daily ordinal once. A later vote on any fragment replaces
that generation's score and revision, so recipe consumers receive one observation.
Reports' scored-line counts now count generation anchors for new bursts. Existing
recipes remain independent: the migration does not guess old generation boundaries.

Recipes contain only the turn-kind/template identifiers and a 16-character
SHA-256 version of the effective built-in templates and active overlays, SHA-256 of effective
member and world dial values, model identifier, guard verdict, and applied arm and
lesson ID arrays (empty when application is off). Dial values are captured at composition before any model wait;
the model ID is captured at the actual call. A dial change during generation
therefore cannot relabel the old prompt. Template text, names, prompts and persona content are absent.
Template identifiers name the turn kind and the template/overlay names actually
loaded at composition. Task-local tracing hashes those texts without retaining
them, consuming randomness or changing the prompt. Changes while delivery waits
cannot relabel the captured recipe. Supplied templates have model `none`.
The optional `learn:recipe:<anchor-line-id>` meta receipt has `version: 1`, a
`callback_id` (or null), a learned `num_predict` (or null), and `parameters`, the
numeric generation options captured at the actual model call. It contains no
prompt, lesson, callback or chat text. It is written only for an applied callback
or learned game output allowance, never with application off, and pruned after
90 days (including orphaned receipts). The receipt and callback-use row commit
with the recipe; subsequent burst fragments share the first line's attribution.

## Variant arms and the bandit

`[learn] enabled` plus `bandit` runs the model-free `bandit`
night stage after rewards. Default true. `freeze = true`, `frozen_members = [101]`
or `frozen_families = ["length"]` provides an owner veto. Invalid learn settings
disable the entire table. Restart after configuration changes.

`freeze = true` (or the Lab's Freeze learning) stops all learning, not only the
bandit: reward scoring, bandit selection and credit, coach lessons
and arm proposals, preference and vector capture, the voice-fingerprint stage and
banter's rewarded jokes and delivered recipes. Feedback is still saved, and the 90-day retention of
private drafts and vectors keeps running. The Lab can freeze more and lift its own
freezes; it cannot lift a freeze or a frozen family that mind.toml sets.

The registry stores versioned, closed numeric/enum parameters for length,
questions, humour, callback, tease, typing and followup. Control means the existing
behaviour, not an approximation to a numeric preset. Coach proposals are excluded
until separately activated. Selection applies `arms.bounded` before recording,
using effective humour/forward and the lesser of member/world romance dials,
gender and callback/fingerprint switches supplied in `Context`. A capped choice
records control, and disabled callback/typing families also record control.
Renderers still recheck current caps and use fixed wording; no instruction text
is accepted in parameters. Live selection and rejection receipts require `apply`
as described below. Enabling the bandit alone does not alter prompts or choose arms for live lines.
Its first enabled night registers the built-ins for inspection. Frozen members
are excluded before the night's batch limit, so they cannot crowd out other credit.

`choose(conn, guid, Context(..., settings=cfg))` returns family-to-id choices.
The caller owns its transaction, and captures the choice IDs and `context.key`
in the generation's recipe Snapshot. A live turn's unit (`apply.prepare`) takes the write lock
first (`Store.write_first()`): `choose` reads, then seeds the arms, and a read-first write is
refused at once, not waited for, while another connection (the signals' capture thread, writing
its observation of the very line being answered) holds the lock, and that would cost the reply.
Disabled/frozen choices return stable control
IDs without writes or randomness, even on an old schema. Enabled choices reserve
an attempted turn, so cancellation cannot inflate the exploration allowance.
No more than floor(turns/5) choices per member explore an unqualified arm. Other
turns sample control and arms with at least 30 rewarded uses and a posterior mean
above control. An arm below 30 uses also cannot exceed half of its context's turns.
Context is channel kind (individual Discord rooms), stance and talkative bucket;
all members in that key share posteriors, shares and the 30-use threshold.
Game whispers, DMs, officers, guild and group channels keep separate statistics.
Uses count credited lines, not split Beta mass; 30 seven-family lines carry only
30/7 observations of mass before volume weighting and decay.

`update(conn, line_id, settings=cfg)` credits only recorded arms, splitting one
observation equally among families. It maps the merged reward as `(1+r)/2` into
Beta success and failure mass. Silence 0 is therefore neutral 0.5, not approval;
thumbs-up +1 is success, downvote/mute -1 failure, dial-down -0.5 maps to 0.25,
ignored -0.1 to 0.45, and median reply +0.5 to 0.75. For positive rewards,
cap_weight scales the observation weight, never the value; negatives keep full
strength. Frozen families receive no credit, rejection or retirement; other
families retain their original split weight and continue learning. Revisions replace the old
credit atomically, so a later veto never leaves stale success behind. All evidence
decays from the original line timestamp with a 21-day half-life; Beta(1,1) priors
do not decay. A line with no recipe arms is not attributed by guesswork.

Guard rewrites/reactions/drops count as trips. Failed-open and not-run reviews
(including unavailable/skipped reviews) count as neither clean nor tripped screens.
The live
send adapter calls `reject` for unsent guard/content refusals with an idempotent
attempt ID; these do not count as rewarded uses. Retirement happens only at night,
pooling screened uses across contexts: at least 20 arm and 20 family-control uses,
an excess trip rate of at least 10 percentage points, and the arm's 90% Wilson
lower bound above the observed control rate. The scan runs off the event loop.
`bandit_guard_retired` logs the arm id, both counts and rates; `bandit_credited`
logs the credited-line count. There is no un-retire command.

`python -m leeroy_mind learn arms --data-dir <data>` is read-only: registry,
decayed Beta posteriors, rewarded uses, failures and observed choice shares. Empty
and older schemas report without seeding arms or migrating. No content is printed.

`python -m leeroy_mind learn report --data-dir <data> --days 14` opens SQLite
read-only, without migration, logging setup or any service. It reports counts,
mean rewards and discounted totals by member ID, channel kind and each recipe
field. Older schemas report unavailable. Days must be 1–3650.

Coach review safeguards: eligible members rotate by last coaching time, then evidence count. Shared romance and content screens gate notes using effective forward, member romance and world romance dials; a false non-manipulation attestation discards only its note. The system prompt uses prompts/nightly_talk_coach.txt with immutable night invariants. Named evidence drops oldest exchanges to fit the context and answer margin. Duplicate arms of any status are ignored, with at most five new proposals per night. Dropped notes cannot be resurrected in the same reply.

## Applying learning to live talk

```toml
[learn]
enabled = true
bandit = true
apply = true
```

With `apply = true` (the default; restart after a change) the table applies active arms and active lessons to every
model-generated pipeline turn: game chat, whispers, voice, banter, Discord answers,
DMs and autonomous server conversations. It defaults to true; an invalid value
disables the learning table. Deterministic templates and tuning previews retain
their existing behavior. Optional typing and callback arms also need
`[fingerprint] enabled = true` and `[callbacks] enabled = true`, respectively.

Application reads effective freezes, including Lab overrides. TOML freezes cannot
be lifted by the Lab. A global or member freeze is identical to `apply = false`
for generated prompts and model options: no arms, lessons, fingerprint hint or
callback are supplied. Established features remain their off baseline,
including banter's pre-existing fingerprint instruction and typing realism.
Active application replaces banter's old hint with an audience-scoped baseline
in its mandatory instruction, so trimming learned style or a later freeze cannot
remove it. A learned typing arm can add its scoped adjustment in the style block.
Family freezes select control; other families continue. Freeze and lesson vetoes
are rechecked after the detached style read, before using its results.

Arms map only to reviewed, non-explicit wording in the user message. Length also
reduces a single-row game's existing output allowance, never exceeding 80 tokens.
Multi-row turns and Discord select length control before sampling, so unused arms
spend no exploration or shares: only `[talk] discord_words` sets Discord's instruction
and output allowance. Context size stays 4096. Question and follow-up rates choose whether this reply can include
a question or one extra thought; they never schedule another turn or loosen
single-line, combat, typing or deadline gates. Humour and teasing are clipped to
current member dials, gender and the lesser member/world romance setting. Teasing
also needs the owner present: on Discord the turn must address him directly
(`addressee` or `to_guid`); WoW presence alone never enables it there.
Guards still review the resulting line, including server anchor cosine 0.35.

The style block has a separate `style` input token count and 220-token ceiling,
independent of either channel's output allowance. Whole
notes are removed from its end before trimming the other-medium timeline, chat
or mandatory instructions/evidence. Recipes include only retained lesson IDs and
materialized arms; an arm removed by trimming is attributed as control. Callback
seeds are phrased as something that might fit, remain subject to relevance checks,
and their IDs join the line's memory provenance. Failed or cancelled sends consume
no callback use. In-flight offers count against the existing per-member/guild
quotas; successful first fragments record use atomically, even if learning froze
after composition. That delivery accounting preserves the 14-day reuse rest.
Those quotas still
require an active recorded owner-play session, so unattended server conversations
do not receive callbacks while the owner is offline. One exception: on a
Discord turn, his own Discord post within the last hour counts as him being there, and
the quota window is that hour (`memory/callbacks.py` `_discord_floor`). The shared-actor rule still holds (he must be a reader of
the turn), so in practice this is her DM with him.

Lesson provenance uses `learn:lesson:evidence:<lesson-id>` in meta, with
`version: 1`, bounded `refs` (`chat:<id>`, `memory:<id>`, non-chat `event:<id>`
and owner-authored `owner:` leaves, at most 512), and
`forward_min`. Sources include the coach's shown exchanges and memories carried
by their generated lines. Reinforcement unions sources and raises, never lowers,
the forward floor, including when that night's new evidence is empty. The reward
night prunes evidence for lessons expired more than 90 days ago; lesson rows stay
inspectable. Provenance is retained with `apply` off so later activation can use it.
Missing, malformed, deleted or excessive evidence fails closed.
Legacy lessons without proven sources remain inspectable but do not enter prompts;
new safely scoped coach notes can replace them. Reinforcement cannot bless an
unproved legacy note with a wider audience.

Application walks the sources again and uses `recall.scope_ok` and `hidden_ok`.
Pair notes can reach that pair's whispers and DMs; officer notes reach officers'
game/Discord turns only. Current officer membership is required. Unknown restricted
rooms fail closed. Coaching keeps main's eligibility with application either on
or off: officer conversations do not compete with guild or group coaching.
Private notes never reach guild, party, public Discord or banter. Historical group
notes, including voice and say/yell, require the current cast readers to fit the
recorded cast audience. The owner's guid is excluded from this subset check;
live callback eligibility requires him as a shared actor, while retaining the full
reader set for privacy. Another cast participant alone does not qualify. Deleted
Discord sources are excluded through their durable
message-to-line receipts. The receipt-index migration adds a partial value index for those
receipts, avoiding a scan of accumulated Discord history. Each turn shares a
512-node provenance memo across lessons and typing; the coach memoizes source
expansion within a night. Nested generated lines expand their recalled memories.

The walk has a horizon. A note's own sources, its lines and the memories
her generated lines carried, pass the strict per-line gates above. A memory is admitted
as recall admits it (`Recall._shareable`: its stored scope, own or open, the restricted
lines it rests on at any depth, the pair rule, no missing cited line; an open memory
with no evidence fails closed, a scoped one stays with its pair). Its evidence is opened
one level: cited lines must be the turn's to hear (private, officer, restricted and
deleted checks; not the reader-list checks, since she was told), night-made refs
(`joke:`, `beat:`, `encounter:`, `arc:`) claim nobody, and a memory beneath is gated and
not opened. A memory's scope at every gate is its **effective** one (`_effective`): the
stricter of what is stored and what `privacy._derive` gives from its evidence, with each
memory it cites, at any depth through `memory:` refs, read the same way (a fixed point, so
a cycle settles at its strictest member; past 4,096 memories a turn it fails closed).
Stored scopes are not always as strict as their evidence, so the horizon never
rests on a stored scope alone. The one source of the effective scope is the stored check
(`memory/AUDIENCES.md`, "A scope is never wider than its evidence": `derived_scope`,
`derived_with`, `derived_at`, kept by `memory/scopes.py` and the `scope_evidence` triggers): a
memory that carries one is read from it and not opened, and only an unchecked one is walked
here, leaves first (1,200 levels over a scoped leaf settle in one pass). A checked memory
whose evidence is malformed or cites a missing memory at any depth carries `derived_complete
= 0` and is refused like an unchecked one: unknown is never open here.
"At any depth" means through `memory:` refs. One route stays outside it: a memory below
the note's own sources that cites a *public line* whose prompt carried a private memory
still derives open. The scope rule reads a public line as
public evidence (what was said on a public channel is public, ruling B2), and the line's own
text passed the guards when it was sent; the note's own source lines do have their carried
memories opened and gated. Without the horizon nearly every note reaches the 512-node cap
and is refused, so no lesson would ever apply. A cycle within the horizon still fails closed.
The regression benchmark uses 20,000 receipts and 300 candidate typing lines,
with a 250 ms smoke-test ceiling; this is a test guard, not a production timeout.

Typing hints use only numeric measurements of the latest 300 lines whose complete
provenance passes the same audience checks, with a persona prior below 50 eligible
lines. No lexical phrase is injected. This deliberately avoids applying a global
profile learned from private or officer samples to public chat. Reads run on an
owned SQLite snapshot; there is no extra model or embedding call.

## The conversation lab's arms

`lab/README.md`: a prompt variant that wins the nightly lab becomes an active arm of the family
`prompt.<piece>` (params `{"piece", "variant"}`). These families are outside `arms.controls()`:
a turn draws one only when it may render that piece and a lab arm for it is active
(`bandit.choose_pieces`, the same Thompson sampling, maturity rule and exploration budget), and it
stays in the recipe only when the piece was rendered. Without lab arms nothing here changes. The
weekly cycle, retirement, freezes (`frozen_families = ["prompt.reply_human"]`), the Lab's buttons
and `learn rollback` treat them as any arm.

## The weekly cycle

```toml
[learn]
enabled = true
bandit = true
coach = true
cycle = true
```

`cycle = true` (the default; an invalid table disables learning; restart the mind)
adds the model-free `learn_cycle` night stage after `bandit` (else after `talk_coach`
or `rewards`). It runs once per ISO week, on the Monday night after the Sunday
weekly evaluation; a later night of that week retries a failed or frozen run. Its
receipt is the `learn_cycle` night step named after the evaluated week. With it off
there is no stage, lesson application is unchanged, the coach's payload is unchanged
and the golden prompts are byte-identical. On or off, the bandit samples exactly as
described above: promotion never changes Thompson sampling or its exploration cap.

Each run, in one transaction:

1. **Version.** The learning state is saved in `learn_version` (migration
   `learn_cycle`): every arm's registry row, the live lessons' ids, status,
   reinforcement count and expiry (never their text), the promotions, the reward
   weights in force, the last owner/guard decision id, and the bandit's decayed
   posteriors per context and arm (for inspection). The newest 52 versions are kept.
2. **Held-out evaluation.** Task 12's detectors run lexical and model-free over the
   evaluated week's mind lines and the week before: repetition (across-day repeats
   and shared evening phrases) and stock openings/closings are measured; non
   sequiturs are partial (filler after a question only: relevance needs embeddings);
   unawareness is partial (plain claims against verified kills, raids and places);
   contradiction needs a model and is not measured. Guard trips are the live verdicts
   recorded on each generation's recipe. Every medium counts, whispers, officer chat,
   voice, Discord channels, DMs and group DMs included; only counts and rates leave
   the evaluation, overall and per medium (game, Discord rooms with group DMs, DMs).
3. **Promotion** is a status. An active arm is promoted per bandit context on each
   line's whole reward (never the bandit's credit, which divides a line among its
   seven families), frozen members' lines left out: 30 or more rewarded uses there,
   a posterior probability above 0.9 of beating its family control's lines
   (deterministic quadrature over decayed Beta posteriors), lines in the evaluated
   week with no detector rate above control's in that context, no guard regression
   (its weekly trip rate and its trip rate over all screened attempts, rejected
   drafts included, are not above control's), no owner veto, no unmet hold and the
   diversity floor held. An active lesson is promoted on the same gates against the
   same member's generated lines without it, in the same rooms, its own guard trips
   included. A promoted arm is reported, listed in the Lab and never retired for its
   share; a promoted lesson leads the style block (with the cycle on), so trimming
   drops trial lessons first.
4. **Retirement.** An active arm under 5% of its family's generations in both weeks
   (counted in the bandit contexts where it has been used) is retired when it loses
   room by room: in every bandit context where it has 30 or more rewarded uses (at
   least one), a probability under 0.5 of beating control's lines in that same context
   on whole rewards, and in no context a probability above 0.9. Rooms are never pooled:
   a few uses in a DM, whose answered lines score far above a guild line, would set the
   arm against all of control's DM lines. Never a promoted arm. The Lab can accept a
   retired arm again. A lesson not
   reinforced in 14 days has already lapsed (lessons expire after 14 days without
   reinforcement); the cycle lists those that lapsed in the evaluated week and ends
   their promotions.
5. **Diversity floor.** A rate rose only when, in one medium, repetition or stock
   phrases have at least 10 more flagged lines than the week before, at least half a
   percentage point more, and a one-sided two-proportion test under p = 0.05. Then
   nothing is promoted, and the most recent promotions whose own lines in that medium
   (at least 10) ran higher on what rose than their comparison lines are rolled back.
   Such a rollback holds the item for two weeks and 30 new rewarded uses; after that
   the gates decide again.
6. **Report.** `meta['learn:weekly-report']` (version 1): the weeks, the state
   version saved before the run, rates for both weeks overall and per medium, what
   was measured, the diversity floor, what was promoted, retired, rolled back or held
   (with reason codes), per-arm and per-lesson rates for both weeks and shares.
   Numbers, ids and codes only, kept under 60,000 bytes for the Lab.

Freezes: a global freeze (mind.toml or the Lab) skips the run without a receipt
(`learn_cycle_frozen`). A frozen family or member is never promoted, retired or
rolled back; frozen members' lines and rewards are left out of every gate (the
bandit's own posteriors, kept only for inspection, still hold credit from before a
freeze). The cycle never changes reward weights or guardrails. Logs: `learn_cycle_done
week= version= promoted= retired= rolled_back= held= diversity_ok=`; a failure is one
`nightly_unit_failed` with the exception type only.

The coach (with `cycle = true`) adds `weekly_cycle` to each member's payload: last
week's promoted, retired and rolled-back arm families with their closed parameters,
that member's promoted, retired and rolled-back lesson ids and the guild's rates for
both weeks. No text, and only when a report exists.

### Rollback

`python -m leeroy_mind learn rollback --data-dir <data> [--to VERSION] [--with-weights]`
runs with the mind stopped: it holds `mind.lock` throughout, never creates or migrates
`mind.db`, and restores the given version, by default the newest weekly one (the state
before the latest cycle). `learn versions` lists the saved versions read-only. The Lab
offers the same restore through the `learn` op (`{action: "rollback", version,
weights}`), behind the key, Origin and `--no-control` gates; it works while learning
is frozen, as other explicit owner edits do.

A rollback first saves the current state as a new `rollback` version, so it can be
undone. It restores arm statuses (an active arm the version lacks becomes a proposal
again), the lessons' status, reinforcement count and expiry (a lesson the version
lacks is expired) and the promotions. Then every guard or owner decision made after
the version is applied again, in order: the night's guard retirements, his accepts,
rejects and retires of arms, his lesson approvals, vetoes and expiries
(`learn_decision`). His vetoes win. What the rollback reverted (a promotion, or a
retirement it brought back) waits for 30 new rewarded uses before the cycle decides
it again (`learn_hold`). Reward weights stay as they are unless `--with-weights` (the
Lab's checkbox) asks for that version's weights, written as a new weights version.
It never touches freezes, personas, talk history or the bandit's evidence (credits,
shares and rejections are measured history).
