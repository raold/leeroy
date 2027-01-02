# Talk

How a member's line comes about: who speaks, what she is shown, how long the line gets, how it is typed, and
what happens to an answer he is owed. The sections follow that order.

One rule stands above the rest: **every message of his gets a reply that adds something**
([below](#every-message-of-his-is-answered)). No switch here turns that off.

## Switches

`[talk]` in `mind.toml`, read at mind start and at each of his logins; `think_private` and `think_budget` at
mind start only. Boolean keys are on by default unless the row says otherwise; a value that is no boolean turns that
key off, logged once. Ops shows them.

| Key | What it does |
| --- | --- |
| `chattiness` | 0 to 10: social chat outside raids |
| `raid_rule` | who speaks in a raid; the one value is `leaders_and_urgent` |
| `openers_per_hour`, `openers_to_him` | how often someone starts talking unasked, and the share of it aimed at him ([here](#a-guild-that-talks-among-itself)) |
| `whispers_per_hour`, `close_circle` | members who whisper or DM him first: how often, and from how many of those he talks to most in private (0: anyone) |
| `aware` | the card of what she could have seen ([awareness](../awareness/README.md)) |
| `episodes` | "What just happened": his kills, deaths, battlegrounds and pastes, as she saw them |
| `intent`, `situation` | what she wants from a turn, and the prompt as her situation |
| `think_private`, `think_budget` | a short structured beat before her whisper and DM answers |
| `recall_diversity` | no stale plans, repeats or tired subjects among her memories |
| `shape`, `dm_mirror` | what kind of message it is, and how far a DM's length follows his |
| `discord_words`, `dm_words` | the longest message in a channel and in a DM |
| `coherence` | she stays with what she said, answers all his lines and knows who is who |
| `coherence_length` | off by default: a game answer that is too long is kept or shortened, never written anew |
| `wow_grounding`, `wow_topic` | facts for WoW channels, and staying on their subject |
| `wow_exemplars_before` | her example lines come from before this time |
| `combat_quiet`, `fight_silence` | no small talk in combat, silence in his boss fights |
| `realism`, `texture` | the time typing takes, and how each member types |
| `restraint` | a line loses a record nobody saw and a false "just saw this" |
| `dm_own_time` | off by default: DMs are answered when her day lets her ([life](../life/README.md)) |
| `invites`, `lead` | his invitations and his "you lead" are carried out ([invites](../invites/README.md), [lead](../lead/README.md)) |
| `selfies` | how often members send him photos unasked ([photos](../photos/README.md)) |

Two more live in other tables: `[romance] realism` and the voice sheet on the persona.

**Going back.** Switch the key off and restart the mind, or wait for his next login. Older code ignores a `[talk]` key it
doesn't know, with a warning. Only voice sheets need a step first ([rollback](#voice-sheets)).

The prompts with and without these switches are pinned in `tests/tuning/golden_*.json`.

## A guild that talks among itself

- **Openers.** The openers' clock (`budget.BurstBudget.to_him`) runs at `[talk] openers_per_hour` (default 2), scaled
  by chattiness and the talkative dials. Each due opener goes to him only `[talk] openers_to_him` of the time (0 to 1,
  default 0.35); the rest start a conversation among the members in guild chat about the guild's own business
  (`engine._open_to_guild`, `guild_topics.py`): a kind of subject first (raid, the member's own game, loot, a life
  beat, the calendar, a rival guild), then a topic, from the seeds the Discord server reads
  (`server.seeds.public_seeds`, never an officers' one, never his loot) and the member's wants and pastimes. A life
  beat is raised only by its member, a loot or birthday topic never by the member it is about, a topic once a night;
  others answer it as a social burst, which holds the social bursts' own clock while it runs and rests it a gap after
  (`BurstBudget.begin`), and it gives way to a social burst already running. With every candidate just having spoken
  nobody opens. Utterance `why` is `burst:guild:<subject>`. An opener to him never asks how his day went or what he is
  up to (`engine.TO_HIM_TOPICS`).
- **Greetings** (`greetings.py`): nobody greets about 30% of his logins, else one or two; the login
  quiet starts either way (`greet_skipped: reason=nobody_noticed`). A later greeter who is a man or
  a woman with no romance toward him types a plain hello half the time (`greet_plain:<how>`). A
  stock greeting ("there he is", "welcome back"...) said in any greeting within 3 days, this
  login's included, and the opening three words of an earlier login's greeting within a day,
  rest: each greeter's instruction names them as it is composed (an instruction hook, so a later
  greeter knows what an earlier one just said), and a line that still says one is asked again
  once with a hint naming exactly that phrase, then dropped (`phrase: resting`).
- **The flirt rule** (`prompt.FLIRT_RULE`) reaches a woman only on a turn that is his (addressed to
  him, a whisper or DM to him, a FLIRT), and a man's "the women only have eyes for him" only on a
  turn that is his or where he is in the last three lines; every other turn reads
  `FLIRT_RULE_AWAY`, which still keeps flirting off every guildmate (and `filters.member_flirt`
  still screens every line).
- **Who opens in private** (`close_circle`, default 8): only the members he talks to most in private, counted over his
  last 14 days of private lines and read again every ten minutes (`circle.py`).

## Every message of his is answered

Code: `owed.py`; its docstring is the full rule. There is no switch.

- **Planning.** A remark of his gets one or two answers, never none (`select.REPLY_COUNT_REMARK`);
  every whisper is answered by its member (`WHISPER_REPLY_P` 1.0); when everyone who could answer
  spoke in the last minute (weight 0), one of them answers anyway; his hello in the login quiet
  keeps one answer; a Discord channel post with nobody online or idle draws from the rest of its
  audience (`discord_draw_widened`).
- **The owed answer** (`TurnMeta.owed_answer`: the first answer to each line or post) passes
  the guild's pace, keeps a reviewed draft instead of being dropped, and has a 90 s (game) or
  300 s (Discord) deadline. If its member cannot speak, the next answer to that line in the job
  takes the debt. What is owed has one definition, the guards' `LiveReview.owed`: that first
  answer, an answer to his whisper or DM, a member he named, his pushback's target, the first
  answer to his question, her line after his emote.
- **In the turn.** `Pipeline.owed_fallback` is the one fallback. A draft whose tells are all soft is kept, and sent
  when the retry is worse or silent (`say_owed_kept`). A first silence is asked again. When nothing usable is left,
  one more short generation runs on the same prompt, told only to answer what he just said in one or two short
  sentences (`say_owed_fallback`). Its hard screens (`OWED_HARD_TELLS`) refuse AI or prompt talk, a flirt at a member,
  his words said back, asking him over, other people's lines, a list, an *action* and a copied sample line; then a
  refused or silent fallback is asked once more with what was wrong in words (`OWED_RETRY_HINT`). A turn whose model
  request failed or ran late (`llm_error`, `expired`) sends its late draft when it passes the hard screens
  (`owed_late_draft_sent`), else asks `owed_fallback` under the owed deadline (`owed.rescue_text`, log
  `owed_rescue_line`). An owed turn that still ends with nothing is the watchdog's. An owed Discord answer over its
  length is cut back to a sentence end instead of being asked again. **There is no canned line**: the only words ever
  sent are a draft of the member's that passed the hard screens.
- **The watchdog** (ticked by the app): a message still unanswered 45 s (whisper, voice), 60 s
  (game channels) or 150 s (Discord) after it, with nothing in flight, gets a rescue turn
  (`owed_rescue reason=not_planned|dropped:<reason>|no_answer`): a real generation (its member
  weighed with recent speech ignored, so the dials still apply; `no_speaker` holds when nobody
  present speaks at all). A rescue that finds no clean draft holds the message
  (`owed_held reason=no_clean_draft`) and tries again on a backoff (90 s, doubling to 15 min),
  and at once when the live model is back; a rescue the model itself failed (`llm_error`,
  `expired`) takes no backoff, and every backoff resets on the next line the guild sends. A
  held message is never given up for its age; what ends one: `nobody_present`,
  `target_offline` (she logged out), his goodbye after he logged out (`goodbye`), a line in a
  game channel once he logs out (`logout`: his chat frame is fresh at the next login; a whisper
  is kept and answered then, its age in the prompt), and a Discord channel post 6 h on
  (`too_old`; DMs and group DMs are kept whatever their age). A DM to a member her arc has
  away holds as `away`.
- **Held, then answered just after** (`owed_held reason=`): his raid's boss fight and wipe silence
  (`raid`, Discord answers too; `dead` for a /say nobody alive can answer yet), a Free GPU pause
  (`gpu_paused`), the live model away (`model_away`: the app refuses every line then), the
  whispered member AFK (`afk`), him offline for a game line (`human_offline`), a DM she answers on
  her own time (`own_time`), a group DM's pacing (`group_pacing`), a selfie request still being
  made (`photo_request`), his voice note still being transcribed (`voice_note`).
- **Never owed:** his bot commands and raid orders, emotes, addon pastes (one answer per paste burst, a second 35% of
  the time or always when his own share is 95% or more: `pastes.parse_burst`, `pastes.meaning` gives each answerer her
  own rank and share; his rows show as one `pastes.summary` line) and DBM/BigWigs/AFK auto-whispers; a line nobody
  with a persona can hear (an empty voice room, a whisper to someone offline or outside the cast: `owed_given_up
  reason=nobody_present|target_offline`); game lines from before a mind restart.
- **His talk first.** A whisper or opener that starts a conversation with him
  (`TurnMeta.initiates`) waits once, up to 2 min, while answers to him are on their way, and is
  dropped `his_talk` only when he spoke after it was planned (`TurnMeta.planned_at`) and an
  answer to him is still in flight. After-kill and evening whispers (`KEEP_WHISPERS`) are never
  dropped for this.
- **Several answers to him at once** (`owed.answers_in_flight`). An owed answer's deadline is its base (90 s
  game, 300 s Discord) times the answers to him in flight (the turn
  each job is on and those queued behind it, `REPLY_KINDS` addressed or whispered to him), up to
  a hard ceiling of 600 s (game) / 900 s (Discord) so a stuck Ollama never wedges the mind; log
  `owed_deadline_extended in_flight= seconds=` from two in flight. The deadline bounds the model
  queue wait, the generation and the first line's typing alike (`_first_typing`), so none of
  those cuts an owed answer short; the per-request client timeout (60 s) stays. The `[ollama]
  max_inflight` slots (3) are unchanged: the extra answers wait their turn with the longer
  deadline. The Discord lease is kept while answers to him on Discord are in flight
  (`discord_lease_kept`, checked every 30 s past its 10-min idle end, 15 min at most), so the
  live model stays pinned; his login lease pins it already. The night and the offline raid leases are untouched.
- **Health:** `owner-replies` counts his messages of the last 24 h with no member answer within
  5 minutes, by medium (a note from one, a FAIL from 10); counts only, never text. With `[life]
  availability` above 0 the bounds are her day's (life/README.md, "Health").

## The prompt

Every prompt is built from parts (`prompt.PromptParts`) and trimmed to a budget. What follows says what the parts are and
who decides them.

### The prompt as a situation

With `[talk] situation` a prompt describes where she is instead of listing rules to follow.

- **The hard rules** (`prompt.SITUATION_RULES`, `situation_rules`): a real person in 2009 in her WoW guild who never
  says the year, not an assistant, only her own words (no name in front, no quotes, no one else's lines, no narrated
  actions), shared history only from her memories, never guilt-tripping him, and "(nothing)" when she wouldn't say
  anything. Same signature, prefix ("In your guild: ...") and suffix (flirt rule, tuning lines, nudges) as
  `comms_rules`, without `length_rule`, so the system message stays the same on every turn for a speaker (Ollama's
  prompt cache). Noted as `talk.situation_rules`.
- **The situation templates** (`prompt.SITUATION_INSTRUCTIONS` for reply_human, continue, open,
  whisper and flirt, `OPEN_TO_HIM_SITUATION`): no length of their own and no "respond to what they
  actually said". `render_instruction(..., situation=True)` uses them (a kind without one keeps
  its game template), noted as `talk.situation_instruction.<kind>`.
- **The length is the caller's.** `render_instruction(..., length_text=...)` puts the reply's
  drawn length where the template's own was (`DISCORD_DROPS`, then before `{extra}`), never cut,
  winning over the Discord length and `long`; on any template, so a game template can take a
  drawn shape too. A situation template with neither `length_text` nor a Discord length (a game
  channel, a voice room, Discord at 0 words) takes her usual line, `length_rule(typing)` (the
  `typing` keyword; `SHORT_LINE` without it), never an error, so no turn is dropped `bad_turn`
  for it. `long` does not apply to a situation template.
- **Right now, last.** `PromptParts.situation` renders "Right now:" after the awareness card,
  just before the instruction (the want and "It lands" stay in the beat's block after the
  instruction). The trim never cuts it. `mood_line(..., where=, state_words=)`:
  where she is in her day right after the time of day, and her feeling in place of the mood words.

### Her state, want and situation

`[talk] intent`, `[talk] situation` and `[life] state` (with `[life] availability` above 0 for where she is).

- **Her situation** (`Pipeline._draw_situation`, called once a composition, after the turn's
  checks and instruction hooks, before its prompt is built; a failure logs
  `talk_situation_failed: guid= reason=<class>` and leaves the turn as it would be without it):
  - `meta.life_presence` (availability above 0): her Discord presence now on a Discord turn (a
    whisper answer carried to her DM included), her game presence on a game turn
    the engine did not plan (a planned one keeps the presence it was planned with).
  - `meta.state` (`[life] state`): her feeling, from `LifeService.state_of` (the 30 s snapshot);
    None while the switch is off (`LifeService.state is None`).
  - On an **eligible turn** (`_want_eligible`: `intent.INTENT_KINDS`, the model's own line, and
    none of a template, his pushback's answer, a photo, a selfie request, an outreach item, the
    owner's string, his lore or game question with facts, the watchdog's rescue, a room he is not
    in, a hot mic or the 24/7 server's turn) that answers a line of his (`_his_line`: its trigger
    line when his, his Discord post, or his whisper a carried DM answers): `meta.lands` =
    `life.state.lands(state, tone(his line), agreeableness=, forms=his)`. Never why she is sore,
    and a feeling only, never how much she says; the reply's length is the shape's.
  - `meta.intent` (`[talk] intent`, an eligible turn): one `draw_intent` over her
    `IntentContext` (her persona and forward dial, her presence's block, event, attention and
    kids, her state, owed by `owes_him`, his explicit overlay as `tail`, her last want in this
    conversation), seeded by `life.seed.seeded("intent", night, her, minute, his line or post)`,
    never `engine.rng`. His explicit overlay is the whisper
    overlay in a whisper to him (`whisper_tail` applies) or, in his DM, her explicit band with
    the owner's `romance_explicit` overlay (`romance.dm_explicit`), whether or not her romance
    text is rolled in this turn; never in guild chat. On a turn only he reads (his whisper and
    DM answers and her own whisper starts) a woman `romance.flirt_chance` keeps from flirting
    with him (a fond one, her forward dial at 0) draws no flirt.
    `want_source` "draw"; log `talk_want: guid= kind= want= source=draw owed=0|1`.
- **One block after the instruction** (`beat.render`):
  - His private turns with the beat on: the beat still runs. With intent on its wants are
    `intent.allowed(ctx)` (within `beat.wants_for`, so the overlay tail, the owed rule and the
    flirt rules gate the model too) and its ask names the drawn want as a lean ("You lean toward
    tease (tease Zan)."); the beat's want, when it parses, is the turn's (`want_source` "beat";
    `think_beat: ... lean=<code>`), else the drawn one. With state on it is asked without
    `lands` (`ask_lands=False`) and "It lands" is `meta.lands`. Its block then carries the
    want's topic. With intent and state off the beat works on its own, except that under his explicit
    overlay in his DM (her romance text at the explicit band with the `romance_explicit`
    overlay) the beat, like under the whisper overlay, offers none of `intent.TAIL_OFF`
    (`Composed.tail`), whatever `[talk] intent` says.
  - Every other eligible turn (any channel; his private turn with the beat off or skipped):
    `render(lands=meta.lands, want=meta.intent, who=<his called name, the member's name, or
    "everyone" on an opener>, topic=topic_for(...))`; nothing when neither switch gives a line.
  - With a want drawn, a learned "tease" arm yields to it (`learn.apply.yield_families`: its
    style line goes and the recipe credits tease's control).
- **The budget counts the block** while intent,
  situation or state is on: the prompt is trimmed to its budget less the block's room (the
  beat's block at its caps before the beat is asked, `beat.block_room`; its own lines after;
  else the code's block), so a DM answer's prompt with the block is within `DM_BUDGET` and,
  with the answer's `num_predict`, inside `num_ctx`. It applies to his whisper answers too
  (about 118-130 of `LIVE_BUDGET`'s 1800 before the beat) and with `situation` alone.
- **Her last want** (`last`) is kept per conversation when a line is said, typed or spoken in a
  voice room.
- **Right now** (`mood_line`): her own clock (`day_line` of `discord.presence.her_local`) with availability above 0
  or, with `[geography]` on, wherever the sheet knows where she lives (geography/README.md; her "where you live, right
  now" line sits just before it on her private and Discord turns), and where she is (`life.presence.WHERE_TEXT` by
  block, medium and kids: "You're at work, the game open on your PC.", "Your phone woke you up.", ...; "You're at your
  PC, playing." while she is in his group in game as he plays; never in a raid call, CALLOUT or URGENT, nor in a voice
  room he is in: `Pipeline._where_line`); with state on her feeling (`life.state.words`, how she feels about him only
  on a turn of his, `_aimed_at_him`) in place of the mood words. While the where line shows, the awareness card's self
  line leaves out her Discord status, and a member free or gaming by her day has none anyway
  (`discord.presence.status_text`; at availability 0 a member playing WoW takes none of the clock's evening phrases
  either).
- **The situation mode** (`[talk] situation`): `situation_rules` for the system message,
  `PromptParts.situation` ("Right now:" just before the instruction), and every situation
  template's length from `prompt.situation_length`: an explicit
  whisper's two lines ("In a line or two."), else the Discord length where one applies (without
  its "more than your usual one line", `prompt.USUAL_LINE`: a situation prompt states no usual
  line; noted as `talk.situation_discord_length`), else her usual line (`length_rule`). Other kinds keep their game
  templates and lengths. The learn recipe versions on the situation rules and template
  (`talk.situation_instruction.<kind>`).

### Wants

What she wants from a turn. There is one want enum and one block
for every channel, never a second.

- **One enum**: `intent.Intent`, thirteen codes (vent, share,
  ask, tease, flirt, reassure_seek, gossip, deflect, small_talk, react, boundary, logistics, disagree),
  with the words "You want to:" reads (`WANT_WORDS`; `{who}`
  is the addressee: his called name on his turns, the member's name on a member's, "everyone" on
  an opener). `beat.WANTS` is built from it (keyed by code, `{human}`), without `disagree`, and `beat.wants_for` lists
  its codes.
- **One block**: `beat.render(read=, lands=, want=, who=, topic=, use=)`, a line for each field
  given, in this order: "You read it as", "It lands", "You want to" (`want_words`: the words,
  then the topic in brackets), "Bring in"; "" for none. `beat.lines` is `render` from the beat.
- **Who chooses**: on his whisper and DM answers the beat (the model) chooses; everywhere else
  code draws (`draw_intent`). Whenever his explicit whisper overlay is in the line's prompt
  (`romance.whisper_tail`, `Composed.tail`), the beat is not offered the wants it rules out
  (`beat.wants_for(..., tail=True)` drops `intent.TAIL_OFF`), whatever `[talk] intent` says.
  With `[talk] intent` the beat chooses among the
  wants `allowed` permits, leaning to the drawn one, and every other eligible turn's want is
  drawn.
- **The draw** (`weights(ctx)`, `IntentContext`): a base row, then multipliers in order. Turn
  kinds outside `INTENT_KINDS` (reply_human, continue, open, whisper, flirt) want nothing. Rows
  (vent, share, ask, tease, flirt, reassure_seek, gossip, deflect, small_talk, react, boundary,
  logistics); his line's row by `select.classify_human_line` (a goodbye reads as a greeting), a
  flirt (`filters.flirty`) overriding it:

  | Situation | weights |
  |---|---|
  | his question | .7 3 1 1.5 1 .3 .3 .7 .5 1 .3 .5 |
  | his greeting | 1 2 .5 1 1 .3 .3 .2 3 2 0 .5 |
  | his remark | 1 2 1 2 1 .3 .5 .5 1 3 .3 .5 |
  | his flirt | .3 1 .5 2 4 1 0 1 .5 1 .5 0 |
  | continue | 1 1.5 1 2 0 0 1 .5 1 3 .3 .5, disagree 1.2 |
  | open | 1.5 3 1.5 0 0 0 1 0 1 0 0 0 |
  | whisper, flirt (hers to him) | 1 2 1 1.5 4 1 0 0 1 0 0 0 |

  `disagree` (she pushes back) is 0 in every other row: it is for members among themselves. It takes
  x(1 + max(0, 6 - agreeableness) / 5), and is 0 toward him, on his bad news, in a group DM and under his
  whisper overlay.

  Multipliers: flirt only from a woman, to him, with an attitude (fond 0.3, drawn 0.7, lust 1), times her forward dial
  (`IntentContext.forward`, from `romance.forward`: 0-2, 1 when unset; at 0 she draws no flirt), never toward a
  member; reassure_seek only then too, x2 when anxious; neither in a group DM. Under his explicit whisper overlay
  (`tail`) vent, gossip, deflect, boundary, logistics and small_talk are 0 (the overlay wins, for the draw and the
  beat). An owed answer never just reacts (react 0); owed and his question: deflect and boundary x0.3, vent x0.5. Vent
  x(1 + 2 max(0, stress)), x2 on a bad day or a sick kid, x1.5 at work; share x(1 + max(0, valence)), x1.5 on a night
  out; tease x1.5 for teasing humour or agreeableness 4 or less; boundary x(1 + max(0, stress)); deflect x1.5 when shy
  or guarded; small_talk and react x2 when tired (energy -0.3 or less); unsociable (social -0.3 or less): react and
  boundary x1.5, share and ask x0.6. Her feeling about him moves only her turns to him, never how she treats the
  others: tease 0 when she is sore with him (toward_him -0.3 or less), boundary x1.5 when toward_him is below 0,
  deflect x(1 + max(0, -toward_him)). Logistics x3 when his line has a plan (`questions.is_plan`) or a real time of
  day ("8pm", "8:30 p.m.", "20:30", "server time"; never "lvl 80 pm me"); gossip 0 in a whisper or DM not to him; her
  last want x0.5. Without a state every state multiplier is 1.
- `allowed(ctx)`: the wants above 0, enum order. `draw_intent(ctx, rng)`: one weighted draw (one
  `rng.random()`), None when every weight is 0; `rng` is the caller's seeded draw, never
  `engine.rng`.
- **Topics** (`topic_for`, code-built, never invented; "" for the rest and on an opener, whose
  own topic is its subject): vent "about a rough day" (bad day), "about your kid being ill",
  "about being stuck late at work", "about work" (at work or commuting), "about the kids" (kids),
  else "about your day"; share "your night out" or "something from your day"; gossip "only from
  what you remember"; logistics "raid times, gear or who's coming".
- **Her day and feeling**: `block`, `event`, `kids` and `attention` come from her presence
  (`life.presence.presence_at`, her day plan); `state` from her feeling right now (`life.state`). An
  event or block compares by its code (`DayEvent` and `Block` are
  StrEnums); a state's five floats are read by name (a missing one 0), so `intent.py` needs no
  `life.state` at run time.
- `python -m leeroy_mind life intents --data-dir "$D" --guid N [--kind reply_human] [--family
  whisper] [--line TEXT] [--owed|--no-owed] [--tail] [--event CODE] [--at YYYY-MM-DDTHH:MM]
  [--samples 500]`: each want's share in percent from her stored persona and her presence at
  `--at` (this PC's clock, default now; Discord families read her Discord attention, the others
  her game attention), `--event` in place of her plan's event; a header with the kind, family,
  owed, block, attention and event, then a line per want (a `none` line when a draw has none).
  Read-only on mind.db `mode=ro`, codes and numbers only, never persona text, names or the line.
  It does not read her feeling (state none) or tuning dials beyond the stored persona's.

### The beat before his whisper and DM answers

With `[talk] think_private` an answer to his whisper or DM gets a short structured beat first (`beat.py`,
`Pipeline._with_beat`): what he is saying, what she wants, and what she could bring in. The model's own thinking stays off:
it took five seconds and more a line, mostly to repeat the prompt.

- **Which turns** (`Pipeline._beat_on`): an answer to his whisper (`_answers_his_whisper`, or a
  `whisper_reply` turn in a whisper to him) or to his Discord DM (`_answers_his_dm`, `dm:<guid>`).
  Never game channels, Discord channels, group DMs (`gdm:`), voice rooms, templates or the night.
- **The beat**: one request on the turn's own composed prompt with `beat.instruction` after it,
  `think: false` (never left out: some models think by default), Ollama `format` = `beat.schema` and
  `BEAT` options (LIVE's sampling and `num_ctx` 4096, `num_predict` = `[talk] think_budget`,
  no stop), 10 s at most including the queue. Fields: `read` (what he is actually saying, "one
  short sentence", kept to 200 characters), `lands` (how it lands on her right now, "a few
  words, not a sentence", kept to 60), `want` (vent, share, ask, tease, flirt, reassure_seek,
  gossip, deflect, small_talk, react, boundary, logistics, each with a one-line meaning in the
  ask and in the schema's description, `beat.MEANING`; "ask" is wanting something from him,
  not asking a question; `flirt` only for a member `romance.flirt_chance` lets flirt with him)
  and `use` (the number of one offered item, only if it bears directly on his last line, else
  null; `type: null` in the schema when nothing is offered). Offered: the memories the prompt
  showed, then the others' earlier chat lines in it, newest first (never hers, never the line
  she answers), as plain text (no age, speaker or bullet), at most 6, each cut to 120 characters
  (`beat.keyed_items`, each keyed `m<id>`/`c<id>`); the last give way when the request would not
  fit `num_ctx` (`beat.fitting`). `use` 0 counts as null.
- **Bring-in rules**, so she doesn't raise the same subjects reply after reply: the items that fit are shuffled by the
  turn's own seeded draw (`beat.shuffled`, `life.seed.seeded("beat_items", night, guid, minute, turn)`), so position
  carries no bias; an item brought in during the conversation (her last 10 turns there within 24 h) is not offered
  again; at most one Bring in per 3 of her turns there (nothing is offered for the 2 turns after one)
  (`beat.offerable`). The conversation's ledger is meta `beat:used:<guid>:<conversation>` (`beat.conversation`:
  `whisper:<to_guid>`, `dm:<guid>`, the channel; JSON `[{"at": ts, "use": "m<id>"|"c<id>"|null}]`, ids only), written
  when her turn is said (`Pipeline._spend` -> `_record_beat`), her ledgers older than 24 h deleted then.
- **His questions** (`talk/asking.py`): when the line she answers is his and asks her something
  (a question: ends with `?`, or opens with a question word or an auxiliary and its subject; a
  request: please, or a verb such as tell, send, show, pick), the wants that answer him lead the
  list (`intent.ASKING_FIRST`: react, logistics, boundary, tease, share, each only where allowed;
  `beat.wants_for(..., asking=True)`, `intent.allowed`) and flirt reads "for when he is flirting
  with you, not for answering a question" (`beat.ASKED_MEANING`).
- **The line** is asked for exactly as before, with these after its instruction:
  ```
  You read it as: <read>
  It lands: <lands>
  You want to: <the want in words, e.g. "get something off your chest", "get something from Zan">
  Bring in: <the offered item>          (only when use is set)
  ```
  The beat is asked once a turn (`TurnMeta.beat`): the drafts, a guard's rewrite (which
  composes again), the fresh answer and the owed fallback all carry the same lines; retry hints
  and the owed fallback's own line come after them.
- **Skipped**: an error, 10 s, a paused GPU, an expired turn, an empty reply (no `read` or
  `lands`) or one that is not the schema (a want off the list, `use` out of range): the line goes
  exactly as it would without the beat, never empty (`think_beat_skipped: guid= reason= ms=`;
  reasons `empty`, `schema` (a cut-off JSON object too), `timeout`, `llm_error`, `gpu_paused`,
  `expired`, `scope_changed`, `room`, `error`).
- **Privacy**: the beat's words never reach a log, a store or a receipt; `think_beat: guid=
  want= use=0|1 ms=` only. Its time counts in the turn's `llm_s`.
- **Room.** The beat's ask and its lines are fitted to `num_ctx` (4096) with room for a token count 25% over the estimate;
  offered items give way first (`beat.fitting`). `think_budget` (120 to 320, default 240) is its `num_predict`: lower
  cut beats off in the middle.
- **Learning**: a line asked for after a beat has recipe `model_id` `<model>+beat` and `beat`
  in its parameters (`learn/recipe.py` `called_model`; only then, so with the switch off a
  receipt is as before): `learn report` separates its rewards. The bandit's context key is
  unchanged, so its arms do pool with lines without a beat (a whisper opener to him shares the
  `whisper` context).

### His questions answered first, and the Lately line

On every channel, for every member:

- **Topics** (`moves.topic_word`): the Lately line names a topic only when it is a content word:
  never a chat word (`talk.words.COMMON_WORDS`, `everyday.CHAT_WORDS`), a pronoun, a number, a
  stance adverb ("actually", "honestly", an "-ly" of an everyday word) or a word under four
  letters. The full everyday dictionary is not used: it holds every ordinary noun, so no topic
  would be left. The line filters when it reads; stored rows keep their topics.
- **Question first** (`asking.is_question`, `moves.question_first`): an answer to his line
  (whisper, DM, guild, party, raid, voice, Discord channel or group DM) that asks her something
  reads "Answer his question first, plainly, then whatever else." at the instruction's end; with
  a Lately line it reads "Answer his question first, plainly, then whatever else; tonight you've
  already ..." without "do something else". Not when another member already answered his line
  (the turn then says to add what they didn't), nor on an answer to his pushback (its own
  instruction says to answer him plainly). `his` follows his pronouns.

## Length

What kind of message it is gets drawn first (`shape`), and the length follows from it. On Discord the settings below cap it.
On game channels `wow_topic` keeps it short, or `coherence_length` where that is on.

### Reply shape

`talk/shape.py` draws what kind of message a member's reply
is before it is generated: an emoji reaction, a word or two, a short line, a two- or
three-message burst, a paragraph, a short line asking something back, a late reply that says
so, or nothing (left on read). It is pure (no clock, I/O or logging) and draws only from the
caller's seeded `rng`; the pipeline draws it with `[talk] shape` on (below, "In the pipeline").

- **Odds** (`ROWS`, then renormalized): an answer he is owed is a short line, a burst or a
  question (game and whispers .65/.15/.20; Discord channels and group DMs .55/.10/.15 and .20 a
  paragraph; DMs .55/.20/.25), **never** left on read, a reaction or a word or two. A turn he is
  not owed: in game (a second answer, CONTINUE) .25 left, .25 a word or two, .35 short, .07
  burst, .08 question; in a Discord channel or group DM .20 left, .15 reaction, .12 a word or
  two, .30 short, .08 burst, .05 question, .10 paragraph. A whisper or DM is never left on read
  (channels only): its unowed turns take its owed row. An opener (OPEN) is .60 short, .15 burst,
  .25 question (and .15 paragraph on Discord); her own whisper or flirt .60/.25/.15. Other kinds
  (greetings, gz, raid calls, bits, asides) stay one short line.
- **Multipliers**: her intent (react x3 a word or two and reaction; ask x4 question; vent x2
  burst, x1.5 paragraph; boundary x2 short; logistics x1.5 question), her state (energy <= -0.3:
  a word or two and reactions x1.5, bursts and paragraphs x0.5; social <= -0.3: leaves x1.5;
  social >= 0.3: bursts x1.5 and leaves x0.5), her attention (glancing: paragraph x0.3, burst
  x0.5, short x1.5; half: paragraph x0.6), her typing (bursts x(0.5 + split_rate); a longest
  line of 6 words or fewer makes a word or two x1.5). A Discord burst needs `[talk] realism`; a
  reaction in game is a word or two; a paragraph needs Discord length (its setting above 0).
- **Forced**: a game or whisper answer 10 minutes or more after his line (`LATE_SHAPE_S`), or a DM answer
  that waited for her own time (`owntime.LATE_OWN_S` or more), is LATE ("You're only now seeing this (you were at work): ..."), unless she wrote in that
  conversation in the last 30 minutes (`PRESENT_S`). An answer that waited until she was back from a step-away
  is always LATE. A DM with `dm_mirror` 0 is
  a paragraph of up to `dm_words` in `DISCORD_DM`'s words. The explicit whisper band
  (`two_lines`) keeps at least two lines: its short line, question and late reply are sized as a
  burst (twice her line's words over 2 lines), late or not.
- **Words and room** (`ShapeDraw`): a word or two is 1-3 words with `num_predict` 24; in game a
  short line, question or late reply takes her own line's words (`typing.words_per_line`) and a
  burst twice that over 2 lines, with the preset's room; on Discord a short line is 20 words
  (never over `discord_words`), a burst a couple of sentences over 2-3 messages, a paragraph
  `discord_words`, each with `discord_length.num_predict`. Discord at a setting of 0 is sized as
  the game. Left on read and a reaction write nothing.
- **DM mirroring** (`dm_words_for`, `[talk] dm_mirror` 0-10, default 5; also the world dial "DM length follows yours"). With
  `m = dm_mirror / 10`:
  - `his` = his words x lognormal(-0.1, 0.4), so on the median a little under his; a line that asks her
    something counts as 12 words at least;
  - `hers` = a draw within her line length (her voice sheet's, else her typing's) x 1.5;
  - `words = his^e * hers^(1 - e)` with `e = 0.6 m`: even at 10 her habit keeps a share of 0.4;
  - when he wrote 40 words or more, one time in ten half to all of his length instead;
  - his short lines cap her: about 12 words for up to 5 of his (25 when it asks something), about 25 for 6-12;
  - always 3 to `dm_words`.

  For a member whose lines run 3 to 8 words, 3, 28 and 120 words of his get about 6, 11 and 18 back at 5, and
  4, 16 and 39 at 10 (medians, nothing asked). With `dm_mirror` 0 (or
  `dm_words` 0) there is no draw: a DM is as long as `dm_words` allows.
- **Shape lines** (`shape_line`, `shape_template` its unfilled words): the one length line the shape puts in the
  prompt ("" for left on read and a reaction). A Discord shape says its medium first ("This is Discord chat, not the
  game." / "This is your private Discord DM, not the game."; without it a short line reads as game chat), and its
  burst and question their words ("Say it as two or three quick messages, the way you'd double-text: short sentences,
  about 45 words in all, no line breaks."). Discord paragraphs keep `DISCORD_LENGTH` / `DISCORD_DM`. `usual` (the
  system message states her one line: `[talk] situation` off) makes a shape of more lines say it is more than that
  ("Say it as two quick lines, more than your usual one line, ..."); with situation on no "usual one line" is left to
  point at nothing. A late reply says where she was ("(you were asleep)"), in the present while she is still there as
  "Right now" says ("(you're at work)"), and "these" when he wrote more than once. An answer to him that waited out a
  time she stepped away mid-conversation (`life/interrupt.py`) is LATE in game or her DM and says only "(you were
  away)"; a DM's LATE keeps its DM wording and length first, and its own-time late note is left out (life/README.md,
  "Interruptions").
- **Inspect**: `python -m leeroy_mind life --data-dir "$D" shapes --guid N --family dm
  --his-words 28 [--owed] [--kind continue] [--dm-mirror 5] [--samples 1000]` reads her stored
  typing profile (mind.db opened read-only) and `[talk]` from mind.toml, and prints the shapes'
  shares and the words' p10/p50/p90 as JSON: numbers and codes only.

### The shape in the pipeline

- **Which turns** (`Pipeline._draw_shape`, right after `_draw_situation`, before the prompt): an
  eligible turn (`_want_eligible`: the five kinds the shape table names; every other kind keeps
  its template's length) that is typed, not voiced, and not a line of a conversation that owns its
  line count (`meta.single_line`: banter, the 24/7 server's). A DM with `dm_mirror` 0 draws none. The draw is
  `life.seed.seeded("shape", night, her, minute, his line or post)`, a stream of its own (never
  `engine.rng`, never the want's). Its context: owed by `owes_him`, her drawn want, her presence's
  attention and her state from `_draw_situation`, `late_by` = now - `meta.heard_at` (game and
  whisper, his first line's time), his words (`TurnMeta.his_words`, set by the engine and
  `discord.talk`; else read from the line it answers, a carried DM's from his whisper),
  the explicit whisper band as `two_lines`, realism's eligibility for Discord bursts. Log
  `talk_shape: guid= kind= shape= words= owed=0|1` (codes only); a failure, in the draw or in
  building its line, logs `talk_shape_failed: guid= reason=<class>` and leaves the turn on
  its template's length. What a draw changed (`turn.max_lines`, `meta.burst`) is put back before the
  next draw when the same turn is spoken again (`meta.shape_saved`: a held answer, the answer
  without its photo).
- **Left on read**: dropped `left_on_read` before any prompt or model call. Never an answer he
  is owed (the shape's rows; should a draw ever give him one of the small shapes, the turn keeps
  its template's length instead).
- **Reaction** (a Discord or group channel turn replying to a message): her emoji on it with no
  model call, as the 24/7 server's reactor picks one (`server.reacting.pick_emoji` by its words
  and her tie to its author, seeded `("react", ...)`, from its whole palette: `_guard_react`
  takes it as given, so a complaint gets 😬/🫂/😢, never a forced 👍). As that reactor, a feud
  never reacts and a rival only 🙄 at her drama dial 7 or more: else the message is left on read.
  Posted: `guard_verdict` "react", the turn dropped `reacted`; not posted (blocked, refused):
  dropped `react_skipped`. With nothing to react to it is a word or two.
- **Lengths**: the shape's line is the instruction's `length_text` (it wins over the Discord
  length and `long`), noted as `talk.shape.<shape>` for the learn recipe. A Discord shape's words
  are `_discord_words` (so its wording, `preset_for` room, the "long" tell, the owed answer's
  `fit_words` and the typing cap follow it; a word or two holds the few-words band). A game
  shape's `num_predict` caps the preset's (a word or two: 24); its "long" tell keeps her own
  line's cap on each of its lines, and a word or two holds 3 words, told "Shorter: just a word
  or two." once. The beat keeps its own
  `think_budget`. Where a word or two is never her shape (an answer he is owed, a whisper or
  DM, her own start) a short line, question or late reply holds at least 3 words
  (`MIN_LINE_WORDS`); elsewhere a short draw under 3 reads "Just a word or two this time.",
  never "about 1 words". A DM of more than 50 words (`FEW_WORDS`) reads in
  the DM wording, `DISCORD_DM` through the lab's `discord_dm` piece (its question adds "Ask
  him something back.", its burst "Keep the sentences short, the way you'd double-text."); at
  or under 50, "a sentence or two (at most about N words)".
- **Bursts**: a game shape of two lines (a burst, the explicit band's) sets `meta.two_lines`
  (her typing styles it as two lines) and `turn.max_lines` at least 2; a Discord burst sets
  `meta.burst`, which realism splits at its sentence ends (`[talk] realism`).
- **Yields**: a drawn shape takes over the learned `length`, `questions` and `followup` arms
  (`learn.apply.yield_families`: their lines leave the style, `length`'s `num_predict` goes, the
  recipe credits their controls), and her state line leaves out how chatty she
  feels ("chatty", "not feeling chatty": the shape says how much she says) and,
  beside a burst or a paragraph, "a bit short".

### Discord message length

`[talk] discord_words` (0 to 200, default 90) is
about the most words a member's message on the guild's Discord runs to: a DM (`dm:<guid>`) or a
channel (`discord:<id>`), whether it answers his post, opens or continues a server conversation,
opens a DM, riffs on General or answers late on her own time. An invalid
value is the default, logged once. Code: `discord_length.py`.

- **His DMs** take `[talk] dm_words` (0 to 200, default 200) and their own wording (`prompt.DISCORD_DM`): as much or
  as little as the moment needs, a quick line when he asked something quick, more when she has something to say.
  `{they}` is his pronoun. A config without `dm_words` falls back to `discord_words`.
- **Channels and group DMs** (`gdm:<id>`, a chat, not a pair) draw a length band once per turn
  (`Turn.discord_draw`, from the pipeline's own `_length_rng`, so compose never draws from
  `self.rng`): 55% a quick message of a few words or one sentence (at most 20 words,
  `prompt.DISCORD_QUICK`), 30% a couple of sentences (45, `DISCORD_FEW`), 15% the paragraph of
  `discord_words` (`DISCORD_LENGTH`), never over the setting (`discord_length.band`). The band
  sets the wording, the room, the typing, the "long" tell and the trim alike, and a silent answer
  is asked again for "a sentence", "a couple of sentences" or "a few sentences" by its band.
- The instruction (`prompt.DISCORD_LENGTH`) takes the place of the template's "one short line"
  (or "in a few words", or an explicit whisper's "a line or two"): write it the way you would
  in a Discord DM thread (Discord chat, in a channel), usually a few sentences, a short
  paragraph when there is something to say (at most about that many words), a single quick
  sentence when that is all it needs, one paragraph. It ends the template's own text, before
  its extra (his post, a server seed), so what she answers stays last, with the Lately line and
  her tail after it as before. The system message keeps her game line, so Ollama's cached
  prefix is the same in both media; the instruction says Discord is the exception.
  Banter on Discord drops its own "One short line." for it.
- Room: the request's `num_predict` is `max(80, ceil(words * 1.6) + 24)` (168 at 90), for that
  request only (`preset_for`); `num_ctx` (4096) and the blank-line stop never change, and
  `LIVE_BUDGET` stays 1800 input tokens.
- A reply Ollama cut at num_predict (`done_reason` "length") goes back to its last sentence end
  (".", "!", "?", "…" or an emoji); with none it is kept as it is. Each trim logs
  `discord_line_trimmed` with word counts, never the words.
- After the model: the "long" tell allows 1.25 times the words (its retry asks for "at most about"
  that many), the typing lays the message out as one paragraph of up to that many words (never
  her game line's cap) and at most the store's 2000 characters, and "is typing" lasts at most
  25 seconds, realism's cadence and a correction included. The filters, the guards, memory
  extraction and the console take the longer line as it is.
- 0 means one short line on Discord too. A game turn never changes, at any value.

With `shape` on, the drawn shape sets these words for an eligible turn; the bands hold for the others.

### A game line that is only too long

`[talk] coherence_length` is off by default. In a blind test its whisper lines grew from 8 words to 13 and invented
more about the game. With it off, a game line that is too long is asked for again at her length. With it on
(`talk/length.py`):

- **An answer to a line of his that asks anything is never cut in code** (`length.asks`). No count of words can tell
  where in a line the answer is.
  - It goes out as written when its whole clauses fit the game lines of her turn.
  - Otherwise the model is asked once more, with her own draft: the same thing, shorter, with the answer in it.
  - Still too long and owed to him: its clauses go out on up to three lines (`OWED_LINES`). What doesn't fit there is
    left off from the beginning: her last sentences stay (`length.tail_lines`).
  - In a whisper to him, a kept answer more than twice her turn's words is asked for once more at her usual length. If that
    retry fails, the first draft goes out whole.
- **A line that asks nothing** keeps her leading whole clauses, as many as fit: never under 3 words, never ending on a
  dangling word or inside a quotation. A turn with its own subject is cut only after the last clause that names it.
- **His question about a fact** gives a short game line room for at least 12 words (`shape.CONTENT_WORDS`), but never
  more than the longest line her voice sheet names. A line inside her sheet's range is never too long.
- Discord is not touched. Log: `say_length: guid= kind= attempt= action=cut|kept|retry|usual words= limit=`.

It works without `coherence`, and `coherence` without it.

## Memories and private talk

What her prompt holds of the past, and how that changes when only he reads it.

### DM prompts and game names

- **The DM's history is the Chat section** (`DiscordTalk.dm_chat`, `TurnMeta.discord_chat`): his last ten messages
  with hers in between ([sizes](#private-conversations-with-him)). In her other prompts her own long lines are
  replayed as their first 30 words (`prompt.replay`); the repeat check still reads them whole. The copy check reads
  his earlier messages there, so she never sends one of them back as her own.
- **His message she answers ends the Chat** (`Pipeline._his_dm_row`), for every member and with no switch. `dm_chat`
  leaves it out because the instruction quotes it; without this line she would answer his previous message. It stays
  out of the copy check's window, the claim support and the beat's items.
- **A DM has its own budget**, `prompt.DM_BUDGET` = 2600 estimated tokens: num_ctx 4096 less a
  full `dm_words` reply (344) leaves room even if the real count runs 25% over the estimate.
  Every other turn keeps `LIVE_BUDGET` (1800).
- **The trim keeps evidence over her own words.** The awareness card is first fitted without
  its claims part ("Your claims", kept whole); the last resort then empties her own last lines
  first, lets the claims go, keeps two memories (`PROTECTED_MEMORIES`) past the relationship
  cards, and only drops them and the rest of the card at the very end. `PromptParts.untrimmed`
  holds whole sections the trim never touches (for the persona's own "About you" block),
  rendered first in the user message.
- **Game names** (`talk/gamenames.py`, the soft tell "game name", dropped on retry): a
  battleground put in or named after a library zone that has none ("a battleground in Tanaris"),
  or a word in a boss context ("parse X", "wipe on X", "get X down") that the library's text
  never uses (`Library.known_words`, its full-text vocabulary) and that is no everyday word
  (or everyday ending: "homework"), boss nickname (`SHORTHAND`: festy, rotty, valy, maexx,
  levi...), known boss or place with its punctuation taken out ("lanathel") or member. A
  battleground "near" a place, in a capital city or in a zone with a battleground's entrance
  (`QUEUE_PLACES`), or named by its own longer name ("dalaran sewers"), is fine. Without a
  library nothing is flagged. "Tonight so far" names the battleground she played
  (`wow.bg_played`) and lists her evening in order ("you were in Tanaris; then you played a game
  of Warsong Gulch").
- **His addons' whispers** (a known addon's own tag, `pastes.ADDON_TAGS`: "<DBM> ... has wiped
  on ...", "<Deadly Boss Mods>", "<BigWigs>", "<RCLootCouncil>", "<Details!>", "[AutoReply]",
  "Auto-reply:") are not his words: never stored, never answered, no handler sees them
  (`pastes.is_addon_whisper`, `app._on_chat`; log `his_addon_whisper_skipped`). "<3", a tag he
  types himself ("<AFK> back in 5", "<Sigh> fine") and his pasted "<Flask>" checks are his.

### Recall diversity

`[talk] recall_diversity` (`memory/diversity.py`) applies three rules after the scope and audience rules. So they can only
drop or lower a memory those rules already let into the turn, never add one.

- **Past intentions.** A plan, or a first-person "I need to / I'll / I want to / we're going
  to / let's", bound to a time ("tonight", "today", "tomorrow", "in the morning", "this
  weekend", a weekday, "next raid", "next week") reads as past once that time has gone by
  nights (`clock.night_of`): "- five days ago: (I was going to, but that time has passed) ..."
  (a week or more: "I meant to"). The stored text is never rewritten. Older than 48 h it also
  loses 1.5 from its score (a score is recency, importance and relevance, 0..1 each, plus 1 for
  the addressee). The owner's words, game events and stories are never marked.
- **No repeats in a conversation.** A memory her prompt showed for a line she sent in this conversation within 3 h
  (the utterance log's memory ids: her pair with him in either medium, a whisper's pair, else the channel) is left
  out, unless his line this turn is about it (embedding cosine 0.6 or more; spurious matches begin at 0.55). One
  memory per subject: content-word Jaccard 0.5 or more keeps the best-scored one.
- **Tired subjects.** Talking with him privately, a memory sharing two or more content words
  with three or more of her own lines to him in the last 7 days loses 1.5, unless he raised it
  (his line this turn or his lines to her in the last 3 h share a word with it).

The beat's "Bring in" items are the memories as shown, so they carry the past mark too. A live
line's recipe names the rules (`template_id` gains `recall.diversity-1`, `learn.recipe.recall_used`)
so `learn report` separates its rewards. The same switch varies the server's seeds
(`server/README.md`). With `[romance] realism`
on too, a plan older than 48 h is no candidate at all (`stale_plans`) and other old memories say
their time words as past as well as carrying this mark.

### Romance realism

With `[romance] realism` (on by default, read at mind start and at each login) a member who is drawn to him is first of all
a person in a conversation: she answers what he said, and flirts where his lines lead.

- **Her romance text** (`romance.romance_instruction`'s `realism`): her heat line and the stage's
  passage only when his line turns it up (`romance.his_heat`: a flirt, a declaration, compliment or
  pet name of his, or desire and sex in his own words); never the "Between you two lately" scene
  notes or the rival line (the scene's notes are still written; the Lately line still counts her
  moves); the distance frame without "Bring want, longing, a tease" (`DISTANCE_REAL`,
  `DISTANCE_PLAN_REAL`; the whisper tail takes it too); and `REALISM_LEAD` last in place of the game
  hook (`SPECIFIC`): she is herself, answers what he said first, talks about her day and life as
  much as about him, flirts back to his flirting and goes further only where his lines lead. Her
  attitude, her way, her arc's lines, cooling, the band's wording (the owner's overlays, as
  before), `INVARIANTS`, the audience and the hour stay. Every turn that carries her romance text
  reads it this way, public ones included; nothing changes for men or women with no attitude.
- **His card** (`prompt.relationship_card`'s `realism`, his card only): her note toward him is one
  sentence (`prompt.realism_note`): the first without a time word (tonight, tomorrow, today, right
  now, this morning/week/weekend, next week) and without a "picked up" word list; none when no
  sentence is left.
- **Old memories** (`memory.recall`): a plan (kind `plan`, the night's intentions) older than
  `STALE_S` (48 h) is no recall candidate (`Recall.recall`'s `stale_plans`); any other memory that
  old says its time words as past in the prompt (`format_memory`'s `past`, `past_tense`: "tonight"
  -> "that night", "tomorrow" -> "the next day", "right now" -> "back then"). Stored memories are
  never changed. This applies to every turn's recall while the switch is on, not only romance
  turns. Game memories keep their own rule.

### Far-apart members stay far apart, and 2009 stays 2009

No switch. Who is far is decided by `nightly.life.met_him` (romance stage `weekend` or `after` toward him, or an
`arc_meetup` row), read through the owner's lens (`Pipeline._met_him`).

- **"in person"** (`filters.find_tells(far=True)`, `moves.in_person`): on her line to him while her arc has not met
  him and no talked plan stands (`summons_ok` False), seeing him in person ("in person", "come on over", "take you
  out", "you're showing up", "sit next to me", "i need you there", "come to the <event>", "face to face"; never a game
  clause, never denied) is a tell of its own, hinted `IN_PERSON_HINT`. A retry that still has it is not kept, and it
  is one of the hard screens for an owed answer.
- **Her note and intentions** (`prompt.far_note`, `pipeline._far_memories`): until her arc has met
  him, his card's note loses its sentences that see him in person, and her intentions (a plan,
  or "I'll / I'm going to / I need to ...", `memory.diversity.intends`) that see him in person
  are left out of her prompt. Prompt-build only; nothing stored changes.
- **"era"** (`library.wikitext.names_later`): a later expansion's name or a Cataclysm-and-later
  place, person or faction, as written and capitalised ("Molten Front", "Three Hammers"), is a
  soft tell hinted `ERA_HINT`. The wiki era filter's names only, never its prose rules ("retail",
  years, "mastery").

## Private conversations with him

- **So far between you two** (`sofar.py`, `PromptParts.so_far`): in her whisper and Discord DM turns with him the
  prompt carries a few code-built lines after the Chat: the never-met rule (until her arc has met him), where and how
  she said she is, what he asked and is still owed, his news (first-person statements about his health, a person, his
  work or a place, never a flirt or a bare plan; at most 6, the least important going first) and plans. What she said
  of herself comes from `talk.position.claims_so_far` when that module is there. No model call; the conversation's
  lines hold at most 120 estimated tokens; a conversation ends after 3 idle hours; kept in memory and rebuilt from the
  stored lines after a restart. `SoFar.her_said` gives her own stated place and state.
- **The DM's Chat** (`discord/talk.py dm_chat`) is sized by his turns: his last 10 messages
  before the one she answers with hers in between, her older messages shorter, each of hers
  shown by its closing words, the whole under `DM_CHAT_TOKENS`. Her lines the Chat shows are not
  repeated under "Your last lines".
- **One answer covers every unanswered post** (`DiscordTalk.unanswered`, `_coalesce`,
  `discord/covered.py`): each answer records the posts its instruction listed (meta
  `discord:built:<her message>`), and a post is answered only when a stored answer covers it,
  never by id order. The DM instruction lists the uncovered posts oldest first; a post that
  arrives before she composes joins that reply and its own turn is withdrawn
  (`discord_superseded`). The owed watch and health read the same receipts. His game
  logout never cancels a Discord answer (`Pipeline.discord_answer_jobs`).
- **Never met** (`moves.have_met`, `without_meeting`, `meets_in_memory`): the prompt line is
  the main defence; the "in person" tell is a narrow backstop (a physical act together, him at
  her place, his clothes at hers; never the game) and is hard for owed answers (rewrite, then
  the claim's sentences are cut, `say_owed_cut`); memories about him that put him in person
  stay out of the prompt.
- **Her own message again** (`guards/owncopy.py`): guard code `own_copy` (hard) and the tell
  "own copy". A draft flagged `claim_conflict` on every review is cut or replaced by a fresh
  short answer (`guard_claim_conflict_cut|fresh|kept`).
- **His line** (`hisline.py`): his goodbye is answered with one (no `later` repeat tell) and a
  question back is never forced on his goodbye or bad news. Fake attachments in brackets are a
  fatal tell ("attachment"); Discord messages get no game item links.
- **Length** (`shape.dm_words_for`): his line of 5 words or fewer caps her at about 12 words,
  6-12 at about 25; the owed rescue draws a shape.
- **Memories** (`memory/thirdparty.py`): in a private turn with him a memory whose "he" is
  somebody else, on positive evidence (a role in the text, another member, the man of her
  household for a memory of her own day), names them. None is left out.
- **Budget**: an over-budget DM prompt lets chat older than his sixth-last turn go first
  (`PromptParts.old_chat`), before style notes, awareness and memories.

## Voice sheets

A voice sheet says how one member talks, so that the cast doesn't sound alike. It is an optional persona field
(`personas/schema.py` `Speech`): `register`, `shape` (her sentence shape), `says` (4-8 words or phrases), `never` (up
to 4), `brings_up` (1-4 things from her own life), `with_him`, `stance`, and `samples` (one line each for `answer`,
`tease`, `tired`, `flirt` or `warm`, `annoyed`). No model writes it; no switch. **A member without a sheet is stored,
hashed and prompted byte for byte as before** (the four goldens in `tests/tuning`); `tests/tuning/golden_voice.json`
holds the scenario with two invented sheets.

For a member with a sheet (`personas/speech.py`, `Pipeline._voice`):

- The block is the last section before her instruction in both prompt modes (after "Right now:"
  in the situation mode) and is never cut by the trim, which counts it:

  ```
  Your voice: <register>; <shape>.
  You say, only now and then: <says>. Never: <never>.
  Unasked, you bring up: <brings_up>.
  With <him>: <with_him>. <stance>.
  How you sound, not lines to reuse (never copy one; say new things this way):
  - <sample>
  - <sample>
  ```

- It is **in place of**, not on top of: her card loses the two trait sentences and the attachment and humour lines
  (`render_prompt_card(..., voice=True)`; the card's other sections are chosen as they would be with them, so nothing
  else comes back into the room), and her system message loses "How you type" and its five generator samples. Net it
  costs about 50 tokens on a channel and 80 in his DM; a prompt over its budget then gives up some memories or chat,
  never a mandatory section.
- `with_him` shows only on a turn that is his; `stance` only where only he reads (a whisper to
  him, his DM). A guild, party, raid, officer, voice-room, channel or group-DM turn has
  neither, and a whisper between two members has neither.
- Her stance is written for a household. Every saved sheet is stamped with the household her
  persona has then (`Speech.household`), and the stance is shown only while her card's household
  still reads the same (`speech.stance_current`). When the night's arc ends a marriage or the
  owner edits her household (a godmode edit included: the turn's effective persona is what is
  compared), the stance leaves her prompts at once and stays out until a sheet is imported
  again, so it can never contradict the identity card. The console marks it "not shown", and an
  import that would only re-set the stamp says so, so the stance is read first.
- The block without its samples never passes 120 estimated tokens (`BLOCK_TOKENS`). A sheet too
  long for a turn loses, in order (`TRIMS`): its fourth topic, its seventh and eighth words, its
  never-words beyond two, its third topic, the rest of its never-words, then words and a topic
  down to four and one. Her register, shape, `with_him` and `stance` are never trimmed (a sheet
  whose four leave no room is refused at import).
- One or two samples a turn: the first by the turn's want (`WANT_SAMPLE`: vent, deflect ->
  tired; tease, gossip -> tease; flirt, reassure_seek -> flirt, or warm for a sheet without it;
  boundary -> annoyed; everything else, and a turn with no want -> answer), the second a draw
  among the rest from a seeded stream of its own (`seeded("voice", night, guid, minute,
  trigger)`, never the engine's rng). On an answer that gets a beat the want is the draw's lean
  (the beat chooses after the prompt is composed). A flirt sample is shown only on his turns; a
  sample she already sent word for word is never shown again.
- Her sentence shape may name a line length ("clipped, three to seven words": `word_range`). It
  moves only the word draw of her own line and her habit in a DM's mirror (`ShapeContext.
  voice_words`): never a shape's odds, `MIN_LINE_WORDS`, the DM cap or the number of draws.
- A live line whose prompt carried a sheet has `voice.sheet-1` in its recipe's template id
  (`learn.recipe.voice_used`), so `learn report` and the Turing report can split with and
  without.
- The guards ration her own words and hold her to her never list and samples
  (`guards/README.md` "Her voice sheet"). The samples a turn shows are also the pipeline's
  `Composed.samples`: a draft that copies one word for word (3 words or more) is the existing
  fatal `sample` tell in generation (one of `OWED_HARD_TELLS`), exactly as it was for the
  generator's five samples, and is regenerated; one or two lines are exposed to it now, not
  five. Only the guards' `voice_sample_copy` is soft.
- **The night reads the sheet too** (`card.render_night_card`): the critic, the weekly
  evaluation's consistency score and everything the night writes from `NightContext.card`
  (scenes, life beats, reflections, the chronicle, the Realm's letters, posts and Trade beats)
  get the card live talk shows followed by the sheet's public part (`speech.public_block`:
  register, shape, words, never-words, topics), **never `with_him`, `stance` or a sample**. The
  looks and photo passes (`base_card`) and the core judge are unchanged.
- **A voice change is a new baseline for drift** (`voices.changed_at`: the newest `voice`
  ledger row of hers or undo of one). The critic never flags a line she said before it and
  never counts a drift flag from before it toward the three that take back a week of
  self-notes. The weekly `drift_check` does not check her at all in the week it changed, and
  the week after has no "fell by 0.15" baseline (only the 0.6 floor).

Importing (`personas/voices.py`), mind stopped for `--go`, which snapshots first
(`mind-pre-voices-*.db`):

```bash
python -m leeroy_mind personas --data-dir "$D" voices --dir DIR [--guid N,...]        # dry run
python -m leeroy_mind personas --data-dir "$D" voices --dir DIR [--guid N,...] --go
python -m leeroy_mind personas --data-dir "$D" undo <ledger id>                       # one back
python -m leeroy_mind personas --data-dir "$D" voices --clear [--guid N,...] [--go]   # take off
```

`DIR` holds one `<guid>.json` per member, in the sheet lab's shape (`voice.register`,
`sentence_shape`, `says`, `never_says`, `unprompted`, `with_him`, `relationship_stance`, and
top-level `samples`; its other keys are not read) or the schema's (`{"guid", "speech": {...}}`).
Files whose name is no number are passed over. Each member is `imported`, `unchanged`,
`skipped` or `refused` with codes. Refusals (`voices.REFUSALS`): `unreadable`, `not_json`,
`bad_shape`, `guid_mismatch`, `name_mismatch`, `no_persona`, `invalid`, `real_name`,
`member_romance`, `assistant_text`, `later_era`, `member_name`, `never_in_sample`, `says_slop`
(one of her words holds or sits inside a slop entry of the stock list, by the guards' own test),
`never_in_typing` (her own abbreviations or typing texture produce an entry of her never list,
or one word of an entry of several words,
after the guards have read the line) and `shape_over_typing` (her shape names more words than
her typing's longest line). Skips (`voices.SKIPS`): `not_cast`, a sheet for a stored persona
outside the cast (a world persona); sheets are for the cast only (`--only-cast`, the default
and the only mode). One refused sheet does not stop the others; the exit code is 1 only when a
sheet was refused or a `--guid` has no file, never for a skip; the last lines give the counts
by code. The output has outcomes, the block's
estimated tokens, sample counts, codes and the schema's own messages (paths and limits), never
a sheet's text. Each import is an owner persona version with a `voice` row in the persona ledger
(migration `voice_ledger`) and a private receipt (meta `personas:voice-undo:<ledger>`), so
`personas undo` and the console's Undo (Personas, member detail, Ledger) take it back while it
is still what the step left; `--clear` gives a member back the source she had before her first
sheet. The console's member detail lists the sheet read-only under "Voice".

**Rollback hazard:** older code refuses a persona with an unknown `speech` field (the member
goes silent as `persona_unreadable`). Run `personas voices --clear --go` before rolling the code
back, as with `home` and `bust`. `personas import` also carries a sheet in an exported file, but
writes no ledger row: use `voices` for sheets.

## Conversations that hold together

With `[talk] coherence` she holds on to what she said, answers every line of his and knows who is who. The rules that
change a prompt also need a core switch on (`intent`, `situation`, or `[life] availability` or `state`).

**Her position holds** (`talk/position.py`, `talk/intent.py`, `personas/card.py`). On his direct question or his
pushback (`position.disagrees`) her want is never `reassure_seek`, `vent`, `gossip` or `ask` (`intent.ANSWER_OFF`); on
his bad news never `tease` or `flirt` (`talk/hisline.py`'s `bad_news`, the one reader); under his explicit overlay
never `reassure_seek`, and the beat brings nothing in. While his question or disagreement is open her want is the one
she had (`position.Hold`, kept per conversation in the pipeline); it lets go after 10 quiet minutes, a new subject,
his "fair enough", 6 of her answers or 15 minutes from when it was first set, and its words are the first exchange's
(they do not grow). The draw then draws nothing and the beat is offered only that want. **What she has said so far has
one presentation**: the "So far between you two" block of her whispers and DMs with him (`talk/sofar.py`). While
`[talk] coherence` and a core switch are on her claims (`position.claims_so_far`: her own sentences with a number
beside a word, or a statement of herself) follow them as "- You said: ..." lines, without a claim that repeats a line
the block shows (`sofar.repeats`: one holding the first `LEAD_WORDS` (3) words of her place or state line, the whole
of a plan of hers, or whose words such a line holds), the oldest dropped until they are within `sofar.CLAIM_TOKENS`
(50); when the block is over its 120 tokens the claims are the first lines to go. The line's prompt and the beat both
see that one block. When his line touches an opinion on her card that reads as a rule ("never", "not optional", "the
law"), the line's block and the beat get `You hold this as a rule: "..." You don't argue against it; if <his name>, as
guild leader, overrules it outright you can give way, and you say that you do.` The opinion his line touches leads the
two her card shows and is the last card section dropped for the budget.

**One "right now"** (`life/presence.py`, `Pipeline._where_line`; `life/README.md` has the job shapes). Where she said
she is in the last 30 minutes of the conversation (`stated_where`: at work, in bed, out, home; only a sentence of hers
that opens with the place, about herself, now: never someone else's place, a negation, a question, the past or the
future; the one reader is `talk/sofar.py`'s `her_place` and `her_state`, and `stated_where` filters the sentences it
hands them and names the kind of what they read) holds: the situation line says she is still there, and in his group
it says she has just logged on from there, then that she is at her PC in his group or raid with him and in which
instance. Her brb's reason stays in "Right now" for 30 minutes after she is back (`presence.away_note`).

**His question without a question mark** (`talk/asking.py` `buried_question`). Every place the pipeline decides
whether his line asks something also finds a question clause buried in it with no "?": "...i have not eaten yet so did
you eat yet", "you ever been out west", "im good, you", "wanna raid later". His line is split at punctuation, at its
line breaks (a Discord post's "long day at work" then "did you eat yet" on the next line: every reader takes his text
as it came, never with its breaks folded to spaces) and at joining words; a clause after the first asks by stricter
rules than the line's start, so "and when i got home", "and did the dishes" and "so do you" stay statements. Those
places: answer his question first (`question_first`), the beat's answering wants (`Composed.asking`, `intent.allowed`,
the answer-first weights), the position hold, the shape's `his_asks`, his first question among several waiting lines
and their instruction, the "So far" block's open questions and a DM's `covers_ask`. `length.asks` (the length rule's)
always reads them, whatever the switch.

**Every waiting whisper is answered** (`talk/engine.py` `_life_waiting`, `Pipeline._his_waiting`,
`prompt.unanswered_text`). A whisper that joins her waiting answer is added to `TurnMeta.coalesced`; the answer's
prompt quotes each unanswered line and says to answer every one, his question first, and the turn is weighed (want,
shape, length, "answer his question first") as an answer to that question. **His DM's posts are `discord/talk.py`'s to
list**: nothing is listed from here; `Pipeline._dm_waiting` only reads `DiscordTalk.unanswered` (his posts no stored
answer covers, by `discord/covered.py`'s receipts) to weigh a DM turn against his question. His leaving words
(`select.is_leaving`: "ok im out", "gotta run") hurry an answer still waiting, also behind her brb, as a goodbye does;
they plan no goodnights.

**Who is who, and what she can know** (`Pipeline._pronoun_tags`, `_named_cards`,
`guards/pronouns.py`, `talk/gearfit.py`). Every member's chat line carries their pronoun, and a
member his line names gets a roster line under "People here" (`Name (she): plays Holy Paladin
(healer, officer)`). A second `member_misgender` on a rewrite is swapped in code
(`pronouns.fix`; log `guard_pronoun_fixed`), and the draft an owed answer falls back to is
mended the same way and loses an echo opener before it goes (`_fixed_in_code`; log
`guard_fixed_in_code`). His short line said back as a question ("brb? ...") is cut from her
opening (`opener.without_question_echo`). The library's item facts are kept to what the
speaker's class can use and to item level 200 and up at the level cap (a loot table's entry is
its whole name, commas included); with none left she is told to say she is not sure rather than
make up an item, a proc or a number.

**Smaller.** Her attendance counts ("5 benched") show on her awareness card only where the last
lines are about raids, rosters or the bench. With `coherence_length` on, a game burst the model wrote as two lines keeps its
own line break (`_style`: each line laid out on its own, where one repacked text ran its clauses
together and dropped the rest). Her brb and back lines take no typing slips, no typos and no
emoticon; every other template line is typed as before. An answer sent within 60 s of his line
makes no late excuse, whatever her brb had planned (`_waited_away`, `SHORT_WAIT_S`). Her brb's
reason follows where she said she is in the conversation (`LifeService._where_she_said`: at home
or in bed never "brb boss"), and `interrupt.own_boss` reads a trade with private clients (a
mobile hairdresser, a personal trainer, "works for herself") as her own boss.

## WoW channels

Guild and raid talk needs facts the model doesn't have, and it drifts into private life when nothing holds it. Two switches
cover that. They apply to the same channels and never to a whisper, a DM, a group DM or `#general`.

### Facts and her own lines

`[talk] wow_grounding` gives a raid or guild turn facts and her own earlier lines (`grounding.py`). It is read each time a
line is composed.

**Which turns.** Game guild, officer, party, raid and raid warning chat; the guild Discord's
raiding and WoW categories (the class channels among them), `raid-schedule`, `announcements` and
`officer-chat`; the raid, raid 2, tank, healer, caster, melee, loot, lore, officers' and class
voice rooms (`grounding.wow_turn`). Never a whisper, a DM, a group DM, say or yell, or any other
channel: those prompts are byte-identical with it on (`tests/tuning/test_wow_golden.py`).

**What the prompt gains**, after the awareness card and before "Right now" / her voice block / the
instruction, in this order of priority:

- *The card* (`Raid and guild (facts; ...)`, at most 120 estimated tokens with its heading): her
  class, spec (the talent tab native reports) and role; with a guild raid running or ended in the
  last 24 hours, its instance and difficulty with kills, wipes and her seat (raided or benched),
  the boss being fought or the last one, up to two raidplay `explain` lines for her playbook role
  (the raid lead's brief's pick order, whole), the last wipe's top killing spells and failed
  mechanic (the `tg_` tables and `tg:spell_names`, his own deaths left out), her loot (an item
  she won, or one she wanted that went to someone) and her DKP and rank; otherwise the guild's
  next posted raid night (with her signup) and its last kills, and her DKP. Lines are taken by
  priority and left out whole, never cut. With the card on a turn, the awareness card leaves out
  its own raid part, DKP line and raid calendar rows (`CardContext.grounded`).
- *Her example lines* (`How you talk in raid/guild (your own past lines):`, at most 60 tokens):
  two or three of her own lines from before `[talk] wow_exemplars_before` (default
  `2026-11-19T14:22:45-05:00`: the lines of the model that wrote WoW talk best) and
  at least 6 hours old, typed on guild, raid or party chat or a public WoW Discord channel
  (officer chat and `officer-chat` too, only on an officers' turn of an officer); never a whisper,
  DM, group DM, voice line, a template line (`talk_recipe.model_id = 'none'`), a line with a
  thumbs-down or negative reward, or a line a memory of narrower effective scope cites.
  Screened: no member's or his name, no link or URL, no stock or slop phrase
  (`guards/stock_phrases.txt`), no model talk, no later era, 4-18 words. Ranked by his thumbs,
  then learn rewards, then his replies, then the newest; those of the turn's medium first; the
  best nine rotate by day, and no two shown are alike. The lines shown go to the filters' samples
  (an exact repeat is fatal) and to the guards as `Draft.exemplars`: the phrase cooldown flags a
  draft that copies one (`phrase_exemplar`: 4+ words of it, or 3 with two content words, however
  old the line), and its retry is told the words.
- *The glossary* (one line, at most 40 tokens): fixed raid words, then the guild's own active
  slang from the lexicon, most used first, screened as the lexicon is (its era screen, never an
  everyday word or a name of the game, never a term whose origin rests on a private or restricted
  line).

**Library facts.** When his line or the turn's topic names a boss, a raid, a place, an event, a
faction or a bracketed item, and his game question brought no facts (that path still owns
questions), the first answer gets the best one or two facts (at most 100 tokens) under the usual
"Facts you know" heading, from the library's pages titled with those names only
(`LibraryFacts.named`: `Library.titled` and the question path's gate and format, a boss's raid
tactics page first; no search, no embedding, no model). The library has no class ability pages,
so abilities bring no facts.

**Budget.** The sections are dropped from the end (glossary, examples, card) right after the
awareness card's own trim, before the other medium's lines, memories and chat give way; the card
facts the trim kept may back what she says (the history tell's support).

### Staying on the subject

`[talk] wow_topic` keeps those turns on the game (`wowtopic.py`, `guards/register.py`, `entities.py`). It is read each
time a line is composed.

**Which turns.** A WoW turn: `grounding.wow_turn`'s channels (game guild, officer, party, raid
and raid warning; the WoW Discord channels; the raid, role, class, loot, lore and officers' voice
rooms), plus say and yell while he is in his raid (`Pipeline._wow_topic_on`). Never a whisper, a
DM, a group DM, #general or any other channel: those prompts and lines are byte for byte what they
were (`tests/test_wow_topic_pipeline.py`, the tuning goldens).

**The topic hold.** A WoW turn whose instruction is the channel's business is held: an answer to
his line or a member's, a follow-on, an aside, a raid call or reaction and a gz
(`wowtopic.HELD_KINDS`). Not an opener (its topic is its instruction), a bit, a flirt, a greeting,
a goodbye or an emote's answer, and never a reply to a line that asks about her life ("how was
work", "kids asleep?": `asks_life`, which leaves out what the game says too: "good job", "the
boss", "cat form", "my pet"). A held turn's voice block leaves out the topics she brings up
unasked, her Discord "where you live" line is left out, and its instruction ends with one line:
`Stay on what this channel is about (the raid): bring up your job, home or day only if someone
asks.` (what each channel is about: `wowtopic.about`). Her card's "About you" head (household,
job, rhythm) stays: the identity audit's rule is that what is off the card gets invented.
On the raid's or the party's channel while he raids, an opener the engine draws brings up a game
topic of hers (what she wants in game, else the raid tonight; `TurnMeta.game_topic`) instead of
her life, and is held with no "On your mind lately" or "Tonight so far".

**Register and tics.** On a WoW draft the guards add the soft `chat_register` (guards/README.md:
formal prose, "It is ...", pet names, written stage notes) and ration her own words tighter (once
in the conversation, twice a day); the prompt leaves a word of hers she used in one of her last
8 lines (`SAYS_RECENT`) out of the voice block's "You say, only now and then". The stock list
gained generic talk ("rng gods", "fingers crossed": common), theatre metaphors and two scripted
openers (slop) for every turn.

**Length, game channels only** (guild, officer, party, raid, raid warning; never a whisper,
Discord or a voice room). A tighter num_predict (`wowtopic.predict`: 1.6 tokens a word of her
turn plus 16, between 24 and the preset's 80; a line cut off by it goes back to its last full
sentence, `wow_line_cutoff`), and a draft past her usual words (`_word_budget`) is cut back to
its first line, else its first sentence, else its leading whole clauses, never under 3 words or
her sheet's low end (`wow_length_trim: ... words= kept= limit=`). Her flirt mid-raid follows the
same cap. Never an answer to a line that asks something (the owner's rule: a cut never takes his
answer; main's "long" tell asks again as before), and never with `[talk] coherence_length` on:
the length rule owns game lines then, so this rule is off and the two never fight.

**Loot.** A turn in a loot channel (`#loot-and-dkp`, the Loot & DKP room) or whose line, topic or
instruction talks loot (bids, DKP, ms/os, rolls, tokens, a bracketed item) is told `Loot here goes
by DKP: bids are DKP, never gold, and bind-on-pickup drops aren't traded.`

**The mind's own instruction text** (every turn, no switch: `Pipeline._known_only`,
`talk/entities.py`): a turn's instruction and an opener's topic lose each sentence that names a
boss or a battleground the library does not know (the "game name" tell's reading) or a bracketed
item the item table has no entry for (`instruction_entity_dropped: guid= kind= n=`, the count
only). Members' chat is never filtered: it is what Chat shows. Without the library nothing moves.

**What counts as hers and as done** (no switch). Culture's loot wishes and the raid's bids judge an
item by its stats against her role and family (`guild/upgrades.py suits`): a stat of another
family's and none of hers is no item of hers, a tank's stats are a tank's alone, a healer wears no
hit, expertise or armour penetration, and a trinket must show a stat of hers (its worth is its
proc, which the armory does not read): a trinket of crit rating alone is nobody's wish. A raid's
kills are never more than its map's fights (`wow.raid_fights`, `guild.raids.shown_kills`): the
session counts no kill for an instance script's step (Halion's intro, a gauntlet:
`wow.NON_FIGHT_STEPS`), an offline raid's native count is capped, and the cards, seeds and
wrap-up show the capped number.
The calendar desk's raid night starts at the evening's first login, never at a relog after
midnight (`realm/calendar.py raid_nights`), and
the time is said in words with the server's zone (`realm.calendar_time.when_words`: "Raid night
tonight at 9pm server time", "late tonight, at 1am server time"), never a bare "03:00".

### Flirts, DKP and what everyone can read

With `[talk] wow_topic`:

- **While he raids** (`WorldView.human_raiding`: in a raid group, or his map or zone is a raid
  instance's) a flirt is never typed on a public channel: her flirt chance, when it lands, asks
  the whisper planner for a whisper of hers (`WhisperPlanner.take`: her 40 minutes, the hour's 2,
  2 minutes apart, never at `whispers_per_hour` 0; `_may_whisper`'s holds; not while she is in a
  whisper with him) and queues
  `whisper:raid_flirt` ("You're in his raid and you'd rather say this where only he can read
  it."), else nothing; the social turn stays what it was. A public flirt planned before he began
  raiding is dropped before it is composed or sent (`raid_flirt`). No romance text on a public game
  channel while he raids (an answer to him, a loot cheer: plain), and no rival cuts in. Logs
  `raid_flirt: guid= sent=whisper|none reason=held|in_whisper|ceiling|spacing|her_gap`.
- **Elsewhere** a social turn becomes a public flirt at `PUBLIC_FLIRT_SHARE` (0.25) of her chance,
  at most one every `PUBLIC_FLIRT_GAP_S` (15 minutes) guild-wide, as one line told
  `Everyone in the guild reads this: one light line, 10 words at most, and save anything more
  for a whisper.` It is generated short, never cut: one line, its shape one line of
  `PUBLIC_FLIRT_WORDS` (10) or fewer, num_predict for that, its "long" bound at 10 words; a
  draft past it or cut off by the num_predict is asked again shorter and dropped when the retry
  is too (`_public_flirt`). A rival's flirt there is one such line too.
- On every public game channel her romance wording goes no further than the flirty band
  (`romance.PUBLIC_BAND`; the whisper, the DM and every private turn keep theirs).

**No sexual wording in public game channels** (no switch; `talk/publicscreen.py`). Every model
line on guild, officer, party, raid, raid warning, say or yell is screened (the `[heat]` voice
rule's words, the public guard's, the owner's `prompts/heat/public_block.txt` and a few phrases
more): a hit is the fatal tell `public sexual`, asked again once with `Other people read this
channel: nothing sexual...`; an owed answer's fallback is screened too, and an owed answer to him
whose every draft hits it (and nothing else) goes to him by whisper instead
(`public_sexual_whispered`); the last check before the bridge drops anything that still hits it
(`public_sexual_refused`).

**DKP is hers.** The DKP line adds `DKP is each raider's own: it can't be given, lent or pooled.`, and a WoW line that
treats DKP as something to give, lend, hand over or pool (`wowtopic.dkp_transfer`; a clause that refuses it, "can't
give you my DKP", is the rule, not the slip) is the soft tell `dkp transfer`, asked again with its hint and dropped
when the retry still has it.

**"Right now" on a held turn** (the topic hold, a Discord channel's purpose): her availability
only (`life.presence.availability_text`: "You only glance at the game now and then."), in his
group the line of playing with him; never where she is in her day, what she said of it or why she
stepped away, and no "On your mind lately" or "Tonight so far" (the state's own thread
included).

The screen for sexual wording has no switch. With `wow_topic` off, a Discord channel's purpose keeps its own "Right now".

## During a fight

`combat_quiet` and `fight_silence` decide what is said while people fight. Neither changes Discord or what playerbots says
by itself.

### Quiet game chat during combat

`[talk] combat_quiet` drops ambient game lines when he or the speaking member is in combat at the moment native sends them.
That covers any combat, not only a boss fight, and every part of a typed burst. Banter, unsolicited whispers and greetings
wait for a later opportunity. A refused line is dropped, never queued, so nothing floods the chat when combat ends. Direct
answers to him, raid callouts and urgent turns keep their own rules.

It needs `combat_quiet` in native's `hello`. With an older native, ambient game lines are refused as
`combat_quiet_unavailable`, while answers and callouts still work. A refusal in combat is `combat_quiet`, with no chat
receipt and no retry. The mind can still compose a line that is refused afterwards. Before rolling native back, turn
it off.

### Quiet fights

`[talk] fight_silence`: the bots know what to do and say nothing in a fight. While his group is in a boss fight, nothing the
mind sends goes to party, raid or raid warning, typed or moved into a voice room, and nothing is spoken in the raid voice
rooms: callouts, orders, acks and refusals, marks and other calls, banter, openers and reactions. **The actions behind the
calls still happen.** Code: `fight.py`.

- **The fight** is `RaidState.fighting`: his raid in COMBAT, or a boss of any instance (a
  dungeon's too, which the raid rules never see) engaged and not yet killed or wiped with someone of
  his group inside. It comes from native's `boss` events as they arrive (SetBossState: IN_PROGRESS
  engaged, DONE killed, IN_PROGRESS to NOT_STARTED or FAIL wiped), so it is as fresh as the
  bridge; a fight whose end was lost counts 20 minutes at most.
- **Where it is checked**: `Pipeline._blocked`, before a line is composed and again before each
  fragment is sent, so a pull mid-line ends the rest. The drop reason is `fight_silence`, after
  the raid rules' own `raid`.
- **His answer waits, never ends**: an answer he is owed (`owes_him`) is held
  (`Pipeline._fight_waits`, `_fight_hold`) before it is composed, before a fragment typed before
  the pull, and at the send lock when the pull lands while it waits for it; it is said once the
  fight is over and the raid rules let it (the wipe silence, and the debrief, which belongs to the
  lead and officers), its deadline moved on by the wait (25 minutes in all at most). The pull's
  own cancel (`Reactions._on_boss` -> `Pipeline._cancel_refused`, which ends the turns the raid
  rules refuse in a fight, such as a member's reply) spares it: an answer already composing or
  typing when the boss engages waits like the rest. The raid
  lead's answers to his questions are owed too: a line it claims never reaches talk or the owed
  watch, so `RaidLeadService` marks its answer (the plan, a brief's answer around its lines, asking
  him to say an order again) through `GuildTurnSource.add(owed=True)`. His raid orders and addon
  pastes are not owed, so their acks end like any other line; the order is still carried out.
  While a raid lead answer waits, guild life's one speech lane (`GuildLife.speech_tick`) waits
  with it. Another answer he is owed queued behind it keeps the time it waited in the queue (25
  minutes at most) and is said after it, in order. Other turns behind it keep their own 20-30 s
  deadline: most are party or raid lines the fight ends anyway, but a guild-chat proposal that
  falls in the window (a lab result, a raid call) is lost too. Every turn that ends in the lane
  unsaid logs `guild_speech_expired guid= kind= owed= where=queue|lane|owner`.
- **Trash**: the mind sees no combat outside boss fights. With native's `combat_quiet` feature,
  group callouts and urgent turns also carry `quiet_in_combat`, so native refuses them while the
  speaker or he is in combat; `[talk] combat_quiet` already marks the ambient kinds. Not the loot
  master's or DKP officer's lines (their auction runs across trash pulls), not post-fight lines,
  not pre-pull lines and never his answers. Without the native feature only boss fights are
  silent.
- **Pre-pull lines are marked** (`TurnMeta.pre_pull`, `say(..., pre_pull=True)`,
  `GuildTurnSource.add(pre_pull=True)`): the raid lead's ready check, countdown and go and its
  brief's lines; guild life's marks, soulstone, countdown and go, pre-pull call and brief; raid
  night's ready check. A bot's combat flag sticks in dungeons, and guild calls spend their
  once-only receipt before the say, so a fenced refusal there would lose them for good. Every
  other group callout and urgent turn keeps the fence.
- **Stays**: pre-pull lines and post-fight lines (kill cheer, gz, wipe debrief), which are said
  outside the fight. Whispers, say/yell and Discord are untouched.
- **Logs**: `say_held_fight guid= kind= channel= source= waited_s=` once per held answer;
  `say_spared_pull guid= kind= channel=` once per answer the pull's cancel spared;
  `say_dropped_fight guid= kind= channel= source= layer=encounter|combat` once per line ended
  (beside `say_dropped reason=fight_silence|combat_quiet`). Codes only, never a text.

## Typing

`realism` decides how long a line takes to type and whether it is split or corrected, `texture` how it is spelled.

### Cadence

`[talk] realism` gives generated, typed lines a bounded cadence. It changes neither prompts nor voice.

Templates, signed text, raid callouts, urgent turns, kill/wipe reactions, hotmic and external transports
keep their own timing.

The speed prior uses the persona's typing habit, authored age and a stable guid seed.
A measured numeric voice fingerprint can adjust it slightly; a seeded fingerprint
does not count as measured speed. Speed stays within 25–100 WPM.
Length, jitter, long-reply thinking time and small inter-line gaps determine the wait.
Altered-state delay multipliers remain in effect. Waits and correction expiry use
monotonic elapsed time, so a wall-clock adjustment cannot extend them. The existing
typing dots refresh at least every ten seconds throughout the wait.

An optional natural-clause burst has at most three lines and a ninety-second
per-member cooldown. Combat and wipe silence/debrief suppress it. A server
conversation's reply can be drawn as a burst (`TurnMeta.burst`): it splits at any
clause break once it has four words, without the line-length rule or a second draw.
On Discord only a turn's first message is a formal reply; its follow-ups and a
correction are plain messages. Rare corrections
use six reviewed adjacent-key nonwords, protect character/owner names and skip
links and mentions. Authored and altered-state styler typos remain intact; a line
already changed by styling gets no additional planned correction. A
member earns at most one correction per fifty confirmed normal lines; a two-percent
random chance and the allowance both have to pass. A correction reserves its
allowance before waiting and cannot earn allowance itself. Restart/eviction resets
allowance to zero. No content is stored for this accounting.

The `*word` correction follows the acknowledged typo by 5–10 seconds, through the
ordinary transport and rate checks. If the member becomes AFK, offline, invalid or
in combat, or the turn is cancelled, the correction is abandoned. It is never
queued for later. Every confirmed line advances a per-member sequence across both
media: a waiting follow-up or correction is dropped if a newer line has landed.
Skipped burst lines leave dropped utterance receipts. The original correctly spelled
words remain the repeat/history input, immediately after each normal line. Corrections
remain visible in delivery logs and the Discord feed, but are excluded from own-line
history (including restart) and the next game/Discord prompt. A burst and a correction
together never exceed three lines.

All new waits, including thinking, gaps and a possible correction, share a budget:
at most twelve extra seconds for a whisper/DM, thirty for other typed channels,
relative to the original typing formula for the styled turn. The ordinary first-line
deadline can shorten this further. Existing send-lock contention and bridge ACK
latency are outside this typing budget and are unchanged.

Game-busy evidence uses only native reports: boss participants, current dungeon/
raid map and a zone transition within twenty seconds. There is no new probe and no
claim to observe generic combat, movement or taxi state. Fight evidence is cleared
on session end/start so an offline boss-end event cannot leave stale combat at relog. A busy game whisper gets a
small pause and only its first complete styled line. Discord never inherits game
busy/AFK delays or advances game activity. Its enabled cadence may turn a long
message into separate short posts, still in the same channel/thread or DM pair.

With `[talk] texture` on, a slip the styler made in a word that matters (below) is corrected at
the member's own share instead: about 12% of such slips for a lower-case typer with no end
punctuation, up to 32% for a proper-case typer with full stops. That correction comes 2-6
seconds after the line, spends none of the allowance above, and needs the same safe, unhurried,
multi-line-capable turn as any correction. The six-word list and its allowance stay for lines
with no slip of their own.

### Texture

`[talk] texture` types each member's lines the way people type in
chat, around her declared typing (`persona_core.json` `typing`), with nothing new in the
persona. `talk/style.py` `texture_of` fixes her habits from her character name and her declared
case and end punctuation (a lower-case, no-full-stop typer is the most casual, a proper-case,
full-stop typer the most careful):

- **Apostrophes.** Contractions lose theirs ("dont", "im", "thats") at her rate: nearly every use
  for the most casual, about 85% for a lower-case typer with some full stops, 70% and 55% for
  the two middle styles and about 12% for the most careful (proper case and full stops); one
  member in eight keeps most of hers whatever her case. "we're", "we'll", "he'll", "she'll",
  "we'd" and "she'd" always keep theirs: without it each is another word.
- **Run-ons.** Her full stops between fragments run on at her rate ("x, y", "x y", now and then
  "x and y" between two clauses), short fragments most readily; "?", "!" and "..." stay, and one
  member in eight keeps her full stops. A fragment of one or two words always takes a comma
  ("stop, pull the boss", never "stop pull the boss"). A run-on is punctuation, so the line's
  stored words show it too; an ordinary word after it loses its capital, "I", names and acronyms
  keep theirs.
- **The last full stop.** A line's last full stop is a habit, not her declared rule: of the
  members who declare full stops about a third type nearly all of them (70-100%), the others
  few (7-22%); a member who declares "some" types about one in ten (a period typer among them
  half). Left off, the line also loses a final "!" as a no-full-stop typer's does. It is
  punctuation, so the stored words show it too.
- **Shorthand.** Her own list applies use by use, and a one-word entry ("u", "rly", "plz") is a
  habit of few: about one member in seven types hers at 55-95% of uses, the others at under a
  tenth of that. A phrase everyone shortens ("brb", "dps", "omg") stays shorthand nearly every
  time for all; an entry no one types ("tht", "wt", "nt", "2") gets about a third of her rate.
  A casual typer (at least mixed case with some end punctuation) also has two to four real
  shorthands of her own from u, ur, rn, idk, tbh, ngl, imo, ofc, prob, def, w/e, bc, tho,
  gonna (only before a verb) and wanna, used some of the time by those few and rarely by the
  rest. "you're" never becomes "u're".
- **Spelling habits.** Two or three per member ("definately", "alot", "wierd"; casual typers can
  also have "your" for "you're", "then" for "than", or a finger habit such as "teh" or
  "jsut"), each used some of the time. None for a persona with `typo_rate` 0.
- **Slips.** At most one per line, in some lines: about 5 x `typo_rate` of the lines of six words or more (x the drink
  multiplier, at most 60%), fewer in shorter ones, 0.8 x that on Discord. At a keyboard: a neighbouring key, a letter
  dropped (often the last), doubled or swapped ("teh", "ponit"), a space left out ("inthe") or hit early ("abou
  tthe"); short words and the first letter now and then; never another common word. On Discord (a phone) a third are
  autocorrect's wrong real words ("form", "wife"). Names, item links, marks and shorthand never slip, and no slip ever
  types a swear, sexual word or slur she did not write (`NEVER_TYPED`: "sec" never becomes "sex", nor "count" a worse
  word, also with the switch off). A slip in a word of four letters or more that is not a little word, or an
  autocorrect one, may be followed by "*word" (with `[talk] realism` on, above).
- **Kept as written.** A quoted phrase (straight or curly quotes) and a web address get no
  shorthand, spelling habit, apostrophe drop, run-on, slip or autocorrect, just like item links.

**Calibration.** The habits' numbers are `style.Calibration` (`style.CAL`), fitted to his own typed lines with the
Turing stage's features (`python -m leeroy_mind turing texture`, [turing](../turing/README.md)). The cast's average
sits near his rates while members differ: about a fifth keep most apostrophes, a few are texters, and a third of those
who declare full stops type them. Case, questions, line length and subject come from the model and the persona, not
from here.
