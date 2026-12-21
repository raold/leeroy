# Quiet game chat during combat

`[talk] combat_quiet = true` drops ambient game lines if the owner or the speaking
member is in combat when native executes the send. This covers ordinary combat,
not just a reported boss encounter, and applies to every fragment of a typed
burst. Banter, unsolicited whispers and greetings wait for a later opportunity;
refused lines are dropped, never queued to flood chat when combat ends. Direct
answers to him, raid callouts and urgent turns retain their existing rules.
Discord and voice are unchanged.

The default is true, and a malformed value leaves it off. It is available in
Ops as **Quiet ambient game chat during combat**. Read at mind start and each
login. It requires a native rebuild advertising `combat_quiet` in `hello`.
If enabled with an older native, ambient game lines are refused with
`combat_quiet_unavailable`; direct answers/callouts still work. A native combat
refusal is `combat_quiet`, with no successful chat receipt or echo retry. These
checks affect delivery; the mind can still compose a line that is later refused.

Release the native and mind changes before enabling it. Disable it before
rolling native back. No migration is needed. With it off, the optional wire
field is omitted and delivery is unchanged. This does not control playerbots'
own canned messages: the separate playerbots patch `0017` fixes the repeated
Gunship rocket-pack equip whisper at its source.

Run `python -m pytest -q tests/test_combat_quiet.py` for the fake-only checks.

# Quiet fights

`[talk] fight_silence = true` (default true; anything but true is off; read at mind start and each
login; Ops: **No party or raid chat during his fights**) follows the owner's ruling of 2026-12-19:
the bots know what to do and say nothing in a fight. While his group is in a boss fight, nothing
the mind sends goes to party, raid or raid warning, typed or moved into a voice room, and nothing
is spoken in the raid voice rooms: the raid lead's callouts, orders, acks and refusals, guild
life's calls (marks, soulstone, lust, brez), the training voice lead's urgent callouts, banter,
openers and reactions. The actions behind the calls still happen. Code: `talk/fight.py`.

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
- **Rollback**: `fight_silence = false` restores the raid rules as they were; no migration, no
  native change. Older code ignores the key with an unknown-key warning.

Run `python -m pytest -q tests/test_fight_silence.py` for the fake-only checks.

# Optional typing cadence

`[talk] realism = true` enables bounded cadence for generated typed member turns.
The default is true; a malformed realism value leaves this feature off. Other
keys in the shared talk table do not disable it. Read at mind start and each login;
no migration or native rebuild is needed.
Templates, signed text, raid callouts, urgent turns, kill/wipe reactions, hotmic and external transports
keep their existing timing. This does not change prompts or voice delivery.

The speed prior uses the persona's typing habit, authored age and a stable guid seed.
A measured numeric voice fingerprint can adjust it slightly; a seeded fingerprint
does not count as measured speed. These are authored cadence choices, not measured
keystrokes or claims about real demographic groups. Speed stays within 25–100 WPM.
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

Run `python -m pytest -q tests/test_timing_realism.py` for the fake-clock checks.

With `[talk] texture` on, a slip the styler made in a word that matters (below) is corrected at
the member's own share instead: about 12% of such slips for a lower-case typer with no end
punctuation, up to 32% for a proper-case typer with full stops. That correction comes 2-6
seconds after the line, spends none of the allowance above, and needs the same safe, unhurried,
multi-line-capable turn as any correction. The six-word list and its allowance stay for lines
with no slip of their own.

# Typing texture

`[talk] texture = true` (default true; anything but a boolean is off; read at mind start and
each login; no migration or native rebuild) types each member's lines the way people type in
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
  rest. "you're" never becomes "u're" (with the switch off too).
- **Spelling habits.** Two or three per member ("definately", "alot", "wierd"; casual typers can
  also have "your" for "you're", "then" for "than", or a finger habit such as "teh" or
  "jsut"), each used some of the time. None for a persona with `typo_rate` 0.
- **Slips.** At most one per line, in some lines: about 5 x `typo_rate` of the lines of six words
  or more (x the drink multiplier, at most 60%), fewer in shorter ones, 0.8 x that on Discord.
  At a keyboard: a neighbouring key, a letter dropped (often the last), doubled or swapped
  ("teh", "ponit"), a space left out ("inthe") or hit early ("abou tthe"); short words and the
  first letter now and then; never another common word. On Discord (a phone) a third are
  autocorrect's wrong real words ("form", "wife"). Names, item links, marks and shorthand never
  slip, and no slip ever types a swear, sexual word or slur she did not write (`NEVER_TYPED`:
  "sec" never becomes "sex", nor "count" a worse word; the switch-off typo path keeps this rule
  too). A slip in a word of four letters or more that is not a little word, or an autocorrect
  one, may be followed by "*word" (with `[talk] realism` on, above).
- **Kept as written.** A quoted phrase (straight or curly quotes) and a web address get no
  shorthand, spelling habit, apostrophe drop, run-on, slip or autocorrect, just like item links.

Measured on the live corpus (2026-11-15, read-only; members' stored lines rebuilt as drafts and
typed again), against his own lines:

| | him, game | members before | members after | him, Discord | members before | members after |
|---|---:|---:|---:|---:|---:|---:|
| lines with a contraction's apostrophe | 4.8% | 36.5% | 14.6% | 8.9% | 67.1% | 37.5% |
| lines with one dropped | 22.5% | 2.7% | 24.1% | 43.9% | 4.4% | 44.7% |
| lines with an inner ". " | 20.9% | 40.7% | 15.7% | 50.4% | 79.6% | 53.5% |
| lines with a comma | 25.9% | 9.0% | 28.8% | 43.1% | 20.4% | 47.9% |
| "u're" per 100 lines | 0 | 3.2 | 0 | 0 | 6.5 | 0 |
| lines with a typo | 18.0% | 15.3% | 18.4% | 18.7% | 33.8% | 18.8% |
| lines with two or more | 3.3% | 1.2% | 0.8% | 8.9% | 10.7% | 1.9% |

About 9.5% of game lines then carry a slip worth correcting, and about 1.4% of lines would be
followed by a "*word".

**Calibration (2026-11-17).** The habits' numbers are `style.Calibration` (`style.CAL`), fitted to
his own typed lines with the Turing stage's features (`python -m leeroy_mind turing texture`,
`turing/README.md`): he leaves out about 86% of his apostrophes, ends about 1 line in 100 with a
full stop and types "u" for "you" about once in 400. The table above is the first release's;
its apostrophes (about 63% left out across the cast), last full stops (the declared rule) and
"u" (every member who lists it, most uses) were what still told the members from him. The
cast's average now sits near his rates (about 77% of apostrophes left out, "u" in about 6% of
"you"s) while members differ: about a fifth keep most apostrophes, a few are texters, a third
of those who declare full stops type them. Case, questions, line length and what a line is
about are the model's and the persona's, not the texture's.

Run `python -m pytest -q tests/test_typing_texture.py tests/test_timing_realism.py`.

# Discord message length

`[talk] discord_words` (an integer 0-200, default 90; owner 2026-11-13, "Long and chatty") is
about the most words a member's message on the guild's Discord runs to: a DM (`dm:<guid>`) or a
channel (`discord:<id>`), whether it answers his post, opens or continues a server conversation,
opens a DM, riffs on General or answers late on her own time. It is read with the rest of
`[talk]`, at mind start and at each login; an invalid value is the default, logged once
(`talk_discord_words_invalid`). No migration or native rebuild. Code: `discord_length.py`.

Since the second round (owner, 2026-11-13: channels a mix, "DMs max expressive"):

- **His DMs** take `[talk] dm_words` (0-200, default **200**; invalid is the default, logged once,
  `talk_dm_words_invalid`) and their own wording (`prompt.DISCORD_DM`): as much or as little as
  the moment needs, a quick line when he asked something quick, more when she has something to
  say (since 2026-11-16; "write as fully as you feel" made every answer a paragraph, his quick
  questions included). `{they}` is his pronoun. A config without `dm_words` falls back to
  `discord_words`.
- **Channels and group DMs** (`gdm:<id>`, a chat, not a pair) draw a length band once per turn
  (`Turn.discord_draw`, from the pipeline's own `_length_rng`, so compose never draws from
  `self.rng`): 55% a quick message of a few words or one sentence (at most 20 words,
  `prompt.DISCORD_QUICK`), 30% a couple of sentences (45, `DISCORD_FEW`), 15% the paragraph of
  `discord_words` (`DISCORD_LENGTH`), never over the setting (`discord_length.band`). The band
  sets the wording, the room, the typing, the "long" tell and the trim alike, and a silent answer
  is asked again for "a sentence", "a couple of sentences" or "a few sentences" by its band.
  Measured on the live install the first afternoon: channel messages ran a median 40 words
  (9% at 15 or fewer), against 9 before #271.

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
- 0 is the rollback: one short line on Discord, with the prompts, room, typing and retries as
  before. A game turn never changes, at any value.

# A guild that talks among itself

Owner's "pass the Turing test" push (2026-11-15): 82% of the members' typed game lines were aimed
at him, every login drew 2-5 greeters, 23 of 147 greetings opened "there he is", and a quarter of
the openers to him asked how his day was or what he was up to.

- **Openers.** The openers' clock (`budget.BurstBudget.to_him`) runs at `[talk] openers_per_hour`,
  now 2 by default (was 6), still scaled by chattiness and the talkative dials. Each due opener goes
  to him only `[talk] openers_to_him` of the time (a number 0-1, default 0.35; 1 is the old
  behaviour, 0 none); the rest start a conversation among the members in guild chat about the
  guild's own business (`engine._open_to_guild`, `guild_topics.py`): a kind of subject first
  (raid, the member's own game, loot, a life beat, the calendar, a rival guild), then a topic, from
  the seeds the Discord server reads (`server.seeds.public_seeds`, never an officers' one, never
  his loot) and the member's wants and pastimes. A life beat is raised only by its member, a loot
  or birthday topic never by the member it is about, a topic once a night; others answer it as a
  social burst, which holds the social bursts' own clock while it runs and rests it a gap after
  (`BurstBudget.begin`), and it gives way to a social burst already running. With every candidate
  just having spoken nobody opens. Utterance `why` is `burst:guild:<subject>`. An opener to him
  never asks how his day went or what he is up to (`engine.TO_HIM_TOPICS`).
- **Greetings** (`greetings.py`): nobody greets about 30% of his logins, else one or two; the login
  quiet starts either way (`greet_skipped: reason=nobody_noticed`). A later greeter who is a man or
  a woman with no romance toward him types a plain hello half the time (`greet_plain:<how>`). A
  stock greeting ("there he is", "welcome back"...) said in any greeting within 3 days, this
  login's included, and the opening three words of an earlier login's greeting within a day,
  rest: each greeter's instruction names them as it is composed (an instruction hook, so a later
  greeter knows what an earlier one just said), and a line that still says one is asked again
  once with a hint naming exactly that phrase, then dropped (`phrase: resting`). Simulated with a
  fake model that ignores the list (40 logins): 0.93 greeters a login, 14 with none, 1 dropped.
- **The flirt rule** (`prompt.FLIRT_RULE`) reaches a woman only on a turn that is his (addressed to
  him, a whisper or DM to him, a FLIRT), and a man's "the women only have eyes for him" only on a
  turn that is his or where he is in the last three lines; every other turn reads
  `FLIRT_RULE_AWAY`, which still keeps flirting off every guildmate (and `filters.member_flirt`
  still screens every line). The golden prompts are unchanged: every prompt of the tuning scenario
  is a turn to him, and the scenario keeps its recorded greeter draw.
- No switch (ruling on the #319 review): the dials are `[talk] openers_per_hour` and
  `openers_to_him`. Rollback values: `openers_per_hour = 6`, `openers_to_him = 1`. The greeter draw
  is not a mind.toml key (`reactions.greeter_draw`, which the tuning scenario pins to 2-3); it, the
  topics and the flirt-rule scope roll back only with the code from before.

# DM prompts, owed answers and game names (2026-11-15)

All 18 last-resort trims logged since 11-14 were answers to his Discord DMs: her own 200-word
paragraphs filled "Your last lines", the DM's history was packed into a 1,100-character
instruction at 200 characters a message, and the trim emptied her memories first.

- **The DM's history is the Chat section.** `discord.talk.DiscordTalk.dm_chat` gives the answer
  turn (`TurnMeta.discord_chat`) the DM's last 12 messages, oldest first: his up to 600
  characters, hers as their first 30 words (`prompt.replay`), each with its photo note and age.
  Her own long lines are replayed the same way in "Your last lines" and in the elsewhere block;
  the repeat check still reads them whole. The DM's instruction keeps only where she is and his
  message. The copy check reads his earlier messages there (not hers: hers are the repeat
  check's), so she never sends one of his messages back as her own.
- **His message she answers ends the Chat** (2026-11-16, `Pipeline._his_dm_row`, every DM answer
  to him, any member, no switch: a correctness fix). `dm_chat` leaves it out because the
  instruction quotes it, so the Chat ended on his previous message and her answer to it, and in
  the owner's sandbox audit a romance DM answered that previous message instead (6 of 24 answers
  with the romance-text fixes alone; 0 of 36 with this line). It is shown as `dm_chat` shows his
  lines, after the history, and kept out of the copy check's window, the claim support and the
  beat's items, as a game turn's trigger line is.
- **A DM has its own budget**, `prompt.DM_BUDGET` = 2600 estimated tokens: num_ctx 4096 less a
  full `dm_words` reply (344) leaves room even if the real count runs 25% over the estimate.
  Every other turn keeps `LIVE_BUDGET` (1800). Measured on the 18 logged DM trims (a scratch
  copy, the logged section sizes): the same turns now come to about 1,600-2,200 with five
  memories and twelve history lines, so none reaches its last resort.
- **The trim keeps evidence over her own words.** The awareness card is first fitted without
  its claims part ("Your claims", kept whole); the last resort then empties her own last lines
  first, lets the claims go, keeps two memories (`PROTECTED_MEMORIES`) past the relationship
  cards, and only drops them and the rest of the card at the very end. `PromptParts.untrimmed`
  holds whole sections the trim never touches (for the persona's own "About you" block),
  rendered first in the user message.
- **An answer he is owed never ends in nothing** (owner, 2026-11-15: every message of his gets
  a reply that adds something). Owed is `LiveReview.owed`, the one definition: his whisper, his
  DM, a post naming her, his pushback, a first answer to his question, an emote at her. A draft
  whose tells are all soft and none of `DROP_ON_RETRY` is kept, and sent when the retry is worse
  or silent (`say_owed_kept`). A first silence is asked again. When nothing usable is left,
  `Pipeline.owed_fallback` makes one more short generation on the same prompt, told only
  "Answer what he just said in one or two short sentences, in your own voice"
  (`OWED_FALLBACK_HINT`), reviewed only for silence and the hard screens (`OWED_HARD_TELLS`: AI
  or prompt talk, a flirt at a member, his words said back, asking him over), and sends it
  (`say_owed_fallback`); if even that fails it is dropped (`say_owed_fallback_refused`). An owed
  Discord answer over its length is cut back to a sentence end (`discord_length.fit_words`)
  instead of being asked again. Turns he is not owed keep the old rule. Seen live 11-15: her
  first draft to "leave him for me" was asked again for a repeated move and its length, the
  retry asked him over, and both were dropped.
- **Game names** (`talk/gamenames.py`, the soft tell "game name", dropped on retry): a
  battleground put in or named after a library zone that has none ("a battleground in Tanaris"),
  or a word in a boss context ("parse X", "wipe on X", "get X down") that the library's text
  never uses (`Library.known_words`, its full-text vocabulary) and that is no everyday word
  (or everyday ending: "homework"), boss nickname (`SHORTHAND`: festy, rotty, valy, maexx,
  levi...), known boss or place with its punctuation taken out ("lanathel") or member. A
  battleground "near" a place, in a capital city or in a zone with a battleground's entrance
  (`QUEUE_PLACES`), or named by its own longer name ("dalaran sewers"), is fine. Without a
  library nothing is flagged. Over the live corpus it flags the
  three invented bosses (9 lines) and the 3 misplaced battlegrounds, and only typos the typing
  adds after the check otherwise. "Tonight so far" names the battleground she played
  (`wow.bg_played`) and lists her evening in order ("you were in Tanaris; then you played a game
  of Warsong Gulch").
- **His addons' whispers** (a known addon's own tag, `pastes.ADDON_TAGS`: "<DBM> ... has wiped
  on ...", "<Deadly Boss Mods>", "<BigWigs>", "<RCLootCouncil>", "<Details!>", "[AutoReply]",
  "Auto-reply:") are not his words: never stored, never answered, no handler sees them
  (`pastes.is_addon_whisper`, `app._on_chat`; log `his_addon_whisper_skipped`). "<3", a tag he
  types himself ("<AFK> back in 5", "<Sigh> fine") and his pasted "<Flask>" checks are his.

# Every message of his is answered

Owner, 2026-11-15: "make sure they actually reply something. doesn't have to be a profound reply
but something, and needs to add to the conversation." Code: `owed.py` (its docstring is the
full rule); no switch, no migration, no native rebuild.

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
- **In the turn.** `Pipeline.owed_fallback` is the one fallback (#325, above), extended here:
  its hard screens (`OWED_HARD_TELLS`) also refuse other people's lines, a list, an *action* and a
  copied sample line, and a refused or silent fallback is asked once more with what was wrong in
  words (`OWED_RETRY_HINT`, review-325-r2 P3-C). A turn whose model request failed or ran late
  (`llm_error`, `expired`) sends its late draft when it passes the hard screens
  (`owed_late_draft_sent`), else asks `owed_fallback` under the owed deadline
  (`owed.rescue_text`, log `owed_rescue_line`). An owed turn that still ends with nothing is
  the watchdog's. **There is no canned line** (review-327 P2-1): the only words ever sent are a
  draft of the member's that passed the hard screens.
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
- **Never owed:** his bot commands and raid orders, emotes, addon pastes (one answer per paste
  burst, a second 35% of the time or always when his own share is 95% or more: `pastes.parse_burst`,
  `pastes.meaning` gives each answerer her own rank and share; his rows show as one `pastes.summary` line) and DBM/BigWigs/AFK auto-whispers; a line nobody with a persona can hear (an
  empty voice room, a whisper to someone offline or outside the cast: `owed_given_up
  reason=nobody_present|target_offline`); game lines from before a mind restart.
- **His talk first** (review-327 P2-2). A whisper or opener that starts a conversation with him
  (`TurnMeta.initiates`) waits once, up to 2 min, while answers to him are on their way, and is
  dropped `his_talk` only when he spoke after it was planned (`TurnMeta.planned_at`) and an
  answer to him is still in flight. After-kill and loot whispers (`KEEP_WHISPERS`) are never
  dropped for this.
- **Several answers to him at once** (owner, 2026-11-16: "allow longer periods of gpu usage if
  chatting with multiple bots at the same time"). An owed answer's deadline is its base (90 s
  game, 300 s Discord) times the answers to him in flight (`owed.answers_in_flight`: the turn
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

# The beat before his whisper and DM answers (`[talk] think_private`, 2026-11-16)

Owner, 2026-11-16: "go with structured thinking for dms and whispers". Orion's own thinking (the
`think` flag left out; `think: true` is an HTTP 400) was measured at 5-6 s and 400-550 words a
line, mostly a recap of the prompt, needing ~1,400 tokens of room, and LIVE's blank-line stop
fired inside it. So an answer to his whisper or DM gets a short structured beat first
(`talk/beat.py`, `Pipeline._with_beat` / `_beat`).

- **Which turns** (`Pipeline._beat_on`): an answer to his whisper (`_answers_his_whisper`, or a
  `whisper_reply` turn in a whisper to him) or to his Discord DM (`_answers_his_dm`, `dm:<guid>`).
  Never game channels, Discord channels, group DMs (`gdm:`), voice rooms, templates or the night.
- **The beat**: one request on the turn's own composed prompt with `beat.instruction` after it,
  `think: false` (never left out: Orion would think), Ollama `format` = `beat.schema` and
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
  fit `num_ctx` (`beat.fitting`). `use` 0 counts as null (Orion writes it for nothing to bring in).
- **Bring-in rules** (owner's live DM test, 2026-11-16: every beat set `use`, 6 of 7 wanted
  `flirt`, she raised the same subjects reply after reply; `beat.py`, so they hold wherever a
  beat runs, any channel and any member): the items that fit are shuffled by the turn's own
  seeded draw (`beat.shuffled`, `life.seed.seeded("beat_items", night, guid, minute, turn)`), so
  position carries no bias; an item brought in during the conversation (her last 10 turns there
  within 24 h) is not offered again; at most one Bring in per 3 of her turns there (nothing is
  offered for the 2 turns after one) (`beat.offerable`). The conversation's ledger is meta
  `beat:used:<guid>:<conversation>` (`beat.conversation`: `whisper:<to_guid>`, `dm:<guid>`, the
  channel; JSON `[{"at": ts, "use": "m<id>"|"c<id>"|null}]`, ids only), written when her turn is
  said (`Pipeline._spend` -> `_record_beat`), her ledgers older than 24 h deleted then.
- **His questions** (`talk/asking.py`): when the line she answers is his and asks her something
  (a question: ends with `?`, or opens with a question word or an auxiliary and its subject; a
  request: please, or a verb such as tell, send, show, pick), the wants that answer him lead the
  list (`intent.ASKING_FIRST`: react, logistics, boundary, tease, share, each only where allowed;
  `beat.wants_for(..., asking=True)`, `intent.allowed`) and flirt reads "for when he is flirting
  with you, not for answering a question" (`beat.ASKED_MEANING`).
- **Bake-off, 2026-11-16** (47 real turns, blind-judged 0-3): plain Orion 1.62, Orion with the
  beat 1.60, the beat with trimmed rules 1.62 and the most good lines (72%); Orion's own
  thinking 1.34 with 21% empty. With only the wants' names Orion chose "ask" on 34 of 47, hence
  the meanings; at num_predict 160 two beats were cut off inside a long `lands`, hence 240.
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
- **Room** (estimates at 4 characters a token, real counts up to 25% over, 64 tokens of chat
  template): the beat's ask is 287 tokens with nothing offered and 492 with six items (303 with
  nothing offered when he asks, flirt's longer meaning), its lines at most 118. His DM at
  `DM_BUDGET` 2600 with think_budget 240 keeps 4 items: (2600 + 1 + 430) x 1.25 + 64 + 240 =
  4093 (3 when he asks); at 320, 2 items: 4096. The DM's line: (2600 + 118) x 1.25 + 64 + 344
  = 3806. A whisper at 1800 keeps all 6: 3171 (3251 at 320); its line 2542. All under `num_ctx`
  4096, so no prompt budget changes.
- **Learning**: a line asked for after a beat has recipe `model_id` `<model>+beat` and `beat`
  in its parameters (`learn/recipe.py` `called_model`; only then, so with the switch off a
  receipt is as before): `learn report` separates its rewards. The bandit's context key is
  unchanged, so its arms do pool with lines without a beat (a whisper opener to him shares the
  `whisper` context).
- **Golden prompts**: `golden_prompts.json` records the tuning scenario with the beat off (its
  one whisper answer is unchanged); `golden_beat.json` (`scenario.record_beat`) holds two answers
  to his whispers with it on: every request as sent.
- `[talk] think_private` (default true) and `[talk] think_budget` (120-320, default 240) are
  read at mind start; a login's reload of mind.toml does not change them. Rollback:
  `think_private = false` and restart the mind. Older code logs both keys as unknown and ignores
  them, so they need not be removed before rolling back.

# His questions answered first, and the Lately line (2026-11-16)

The owner's live DM test (2026-11-16: "not answering the questions, repeating back what I said"):
the Lately line ("Tonight you've already ... brought up the actually twice: do something else
this time.") named stopwords as topics and its "do something else" overrode his direct
question. Since then, on every channel and for every member:

- **Topics** (`moves.topic_word`): the Lately line names a topic only when it is a content word:
  never a chat word (`talk.words.COMMON_WORDS`, `everyday.CHAT_WORDS`), a pronoun, a number, a
  stance adverb ("actually", "honestly", an "-ly" of an everyday word) or a word under four
  letters. The full everyday dictionary is not used: it holds every ordinary noun, so no topic
  would be left. Stored `talk_move` rows keep their topics; the line filters when it reads.
- **Question first** (`asking.is_question`, `moves.question_first`): an answer to his line
  (whisper, DM, guild, party, raid, voice, Discord channel or group DM) that asks her something
  reads "Answer his question first, plainly, then whatever else." at the instruction's end; with
  a Lately line it reads "Answer his question first, plainly, then whatever else; tonight you've
  already ..." without "do something else". Not when another member already answered his line
  (the turn then says to add what they didn't), nor on an answer to his pushback (its own
  instruction says to answer him plainly). `his` follows his pronouns.

# Wants (`talk/intent.py`, 2026-11-16)

What she wants from a turn (human-likeness spec section 2). There is one want enum and one block
for every channel, never a second.

- **One enum**: `intent.Intent`, the twelve codes of think-dm's beat in its order (vent, share,
  ask, tease, flirt, reassure_seek, gossip, deflect, small_talk, react, boundary, logistics),
  with the words "You want to:" reads (`WANT_WORDS`, the beat's words as merged in #329; `{who}`
  is the addressee: his called name on his turns, the member's name on a member's, "everyone" on
  an opener). `beat.WANTS` is built from it (keyed by code, `{human}`) and `beat.wants_for` lists
  its codes, so the beat's ask, schema and lines are unchanged (`golden_beat.json`).
- **One block**: `beat.render(read=, lands=, want=, who=, topic=, use=)`, a line for each field
  given, in this order: "You read it as", "It lands", "You want to" (`want_words`: the words,
  then the topic in brackets), "Bring in"; "" for none. `beat.lines` is `render` from the beat.
- **Who chooses**: on his whisper and DM answers the beat (the model) chooses; everywhere else
  code draws (`draw_intent`). Whenever his explicit whisper overlay is in the line's prompt
  (`romance.whisper_tail`, `Composed.tail`), the beat is not offered the wants it rules out
  (`beat.wants_for(..., tail=True)` drops `intent.TAIL_OFF`), whatever `[talk] intent` says
  (review-332). With `[talk] intent` (core plan Task 8; below) the beat chooses among the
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
  | continue | 1 1.5 1 2 0 0 1 .5 1 3 .3 .5 |
  | open | 1.5 3 1.5 0 0 0 1 0 1 0 0 0 |
  | whisper, flirt (hers to him) | 1 2 1 1.5 4 1 0 0 1 0 0 0 |

  Multipliers: flirt only from a woman, to him, with an attitude (fond 0.3, drawn 0.7, lust 1),
  times her forward dial (`IntentContext.forward`, from `romance.forward`: 0-2, 1 when unset; at 0
  she draws no flirt), never toward a member; reassure_seek only then too, x2 when anxious; neither
  in a group DM. Under his explicit whisper overlay (`tail`) vent, gossip, deflect, boundary,
  logistics and small_talk are 0 (PM log 2026-11-16: the overlay wins, for the draw and the beat;
  the beat drops them too, below). An owed answer never just reacts (react 0); owed and his
  question: deflect and boundary x0.3, vent x0.5. Vent x(1 + 2 max(0, stress)), x2 on a bad day or a
  sick kid, x1.5 at work; share x(1 + max(0, valence)), x1.5 on a night out; tease x1.5 for teasing
  humour or agreeableness 4 or less; boundary x(1 + max(0, stress)); deflect x1.5 when shy or
  guarded; small_talk and react x2 when tired (energy -0.3 or less); unsociable (social -0.3 or
  less): react and boundary x1.5, share and ask x0.6. Her feeling about him moves only her turns to
  him (review-332), never how she treats the others: tease 0 when she is sore with him (toward_him
  -0.3 or less), boundary x1.5 when toward_him is below 0, deflect x(1 + max(0, -toward_him)).
  Logistics x3 when his line has a plan (`questions.is_plan`) or a real time of day ("8pm", "8:30
  p.m.", "20:30", "server time"; never "lvl 80 pm me"); gossip 0 in a whisper or DM not to him; her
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
  (`life.presence.presence_at`, her day plan); `state` from her feeling right now (`life.state`,
  plan Task 3, not built yet). An event or block compares by its code (`DayEvent` and `Block` are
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

# The prompt as a situation (human-likeness core, 2026-11-16)

Spec section 9 (bake-off 1: the rule list primed compliance; the variant cut to the hard rules
scored best on public turns: with the beat 1.82 against 1.65, alone 1.71). The pipeline uses them
only with `[talk] situation` (core plan Task 8; below), so with it off every live prompt and
`tests/tuning/golden_prompts.json` are unchanged.

- **The hard rules** (`prompt.SITUATION_RULES`, `situation_rules`): a real person in 2009 in her
  WoW guild who never says the year, not an assistant, only her own words (no name in front, no
  quotes, no one else's lines, no narrated actions), shared history only from her memories, never
  guilt-tripping him, and "(nothing)" when she wouldn't say anything (the measured variant kept
  it; ruling S1 on #333). Same signature, prefix ("In your guild: ...") and suffix (flirt rule,
  tuning lines, nudges) as `comms_rules`, without `length_rule`, so the system message stays the
  same on every turn for a speaker (Ollama's prompt cache). Noted as `talk.situation_rules`.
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
  for it. `long` does not apply to a situation template. The pipeline (Task 8) passes the shape,
  the two-lines sentence or the Discord length explicitly, and `typing=p.typing` for the rest.
- **Right now, last.** `PromptParts.situation` renders "Right now:" after the awareness card,
  just before the instruction (the want and "It lands" stay in the beat's block after the
  instruction). The trim treats it as before: never cut. `mood_line(..., where=, state_words=)`:
  where she is in her day right after the time of day, and her feeling in place of the mood words.

# Her state, want and situation in every prompt (core plan Task 8, 2026-11-16)

Three switches, each `true` by default since 2026-11-25 (invalid means false, logged once by code:
`talk_intent_invalid`, `talk_situation_invalid`, `life_state_invalid`), read at mind start and
at each login: `[talk] intent`, `[talk] situation`
and `[life] state` (with `[life] availability` above 0 for where she is). With all of them off
every prompt is byte-identical (`golden_prompts.json`, `golden_beat.json`); with them on the
prompts are pinned in `tests/tuning/golden_core.json` (`scenario.record(..., core=True)`:
availability 6, state, intent and situation on, the beat off).

- **Her situation** (`Pipeline._draw_situation`, called once a composition, after the turn's
  checks and instruction hooks, before its prompt is built; a failure logs
  `talk_situation_failed: guid= reason=<class>` and leaves the turn as it would be without it):
  - `meta.life_presence` (availability above 0): her Discord presence now on a Discord turn (a
    whisper answer carried to her DM included: review-336), her game presence on a game turn
    the engine did not plan (a planned one keeps the presence it was planned with).
  - `meta.state` (`[life] state`): her feeling, from `LifeService.state_of` (the 30 s snapshot);
    None while the switch is off (`LifeService.state is None`).
  - On an **eligible turn** (`_want_eligible`: `intent.INTENT_KINDS`, the model's own line, and
    none of a template, his pushback's answer, a photo, a selfie request, an outreach item, the
    owner's string, his lore or game question with facts, the watchdog's rescue, a room he is not
    in, a hot mic or the 24/7 server's turn) that answers a line of his (`_his_line`: its trigger
    line when his, his Discord post, or his whisper a carried DM answers): `meta.lands` =
    `life.state.lands(state, tone(his line), agreeableness=, forms=his)`. Never why she is sore,
    and a feeling only, never how much she says ("it barely registers", "you're not feeling it
    right now"; the reply's length is the shape's: review-340).
  - `meta.intent` (`[talk] intent`, an eligible turn): one `draw_intent` over her
    `IntentContext` (her persona and forward dial, her presence's block, event, attention and
    kids, her state, owed by `owes_him`, his explicit overlay as `tail`, her last want in this
    conversation), seeded by `life.seed.seeded("intent", night, her, minute, his line or post)`,
    never `engine.rng`. His explicit overlay (PM log D13, the review-340 S1 ruling): the whisper
    overlay in a whisper to him (`whisper_tail` applies) or, in his DM, her explicit band with
    the owner's `romance_explicit` overlay (`romance.dm_explicit`), whether or not her romance
    text is rolled in this turn; never in guild chat. On a turn only he reads (his whisper and
    DM answers and her own whisper starts) a woman `romance.flirt_chance` keeps from flirting
    with him (a fond one, her forward dial at 0) draws no flirt (review-332, review-340).
    `want_source` "draw"; log `talk_want: guid= kind= want= source=draw owed=0|1`.
- **One block after the instruction** (`beat.render`, where think-dm puts its lines):
  - His private turns with the beat on: the beat still runs. With intent on its wants are
    `intent.allowed(ctx)` (within `beat.wants_for`, so the overlay tail, the owed rule and the
    flirt rules gate the model too) and its ask names the drawn want as a lean ("You lean toward
    tease (tease Zan)."); the beat's want, when it parses, is the turn's (`want_source` "beat";
    `think_beat: ... lean=<code>`), else the drawn one. With state on it is asked without
    `lands` (`ask_lands=False`) and "It lands" is `meta.lands`. Its block then carries the
    want's topic. With intent and state off it is think-dm's, except that under his explicit
    overlay in his DM (her romance text at the explicit band with the `romance_explicit`
    overlay) the beat, like under the whisper overlay, offers none of `intent.TAIL_OFF`
    (`Composed.tail`; the S1 ruling, live whatever `[talk] intent` says).
  - Every other eligible turn (any channel; his private turn with the beat off or skipped):
    `render(lands=meta.lands, want=meta.intent, who=<his called name, the member's name, or
    "everyone" on an opener>, topic=topic_for(...))`; nothing when neither switch gives a line.
  - With a want drawn, a learned "tease" arm yields to it (`learn.apply.yield_families`: its
    style line goes and the recipe credits tease's control).
- **The budget counts the block** (review of #333, requirement 3; Review Focus 5) while intent,
  situation or state is on: the prompt is trimmed to its budget less the block's room (the
  beat's block at its caps before the beat is asked, `beat.block_room`; its own lines after;
  else the code's block), so a DM answer's prompt with the block is within `DM_BUDGET` and,
  with the answer's `num_predict`, inside `num_ctx`. It applies to his whisper answers too
  (about 118-130 of `LIVE_BUDGET`'s 1800 before the beat) and with `situation` alone. Off: as
  before (the beat's block outside the budget, inside `num_ctx`).
- **Her last want** (`last`) is kept per conversation when a line is said, typed or spoken in a
  voice room.
- **Right now** (`mood_line`): her own clock (`day_line` of `discord.presence.her_local`) with
  availability above 0 or, with `[geography]` on, wherever the sheet knows where she lives
  (geography/README.md; her "where you live, right now" line sits just before it on her private
  and Discord turns), and where she is (`life.presence.WHERE_TEXT` by block, medium
  and kids: "You're at work, the game open on your PC.", "Your phone woke you up.", ...; "You're
  at your PC, playing." while she is in his group in game as he plays, as PM log D15 has her
  answer him then; never in a raid call, CALLOUT or URGENT, nor in a voice room he is in:
  `Pipeline._where_line`); with state on her feeling (`life.state.words`, how she feels about
  him only on a turn of his, `_aimed_at_him`) in place of the mood words. While the where line
  shows, the awareness card's self line leaves out her Discord status, and a member free or
  gaming by her day has none anyway (`discord.presence.status_text`; review-340 P2-1: never
  "online (out for a walk), playing WoW"; at availability 0 a member playing WoW takes none of
  the clock's evening phrases either).
- **The situation mode** (`[talk] situation`): `situation_rules` for the system message,
  `PromptParts.situation` ("Right now:" just before the instruction), and every situation
  template's length from `prompt.situation_length` (review of #333, requirement 1): an explicit
  whisper's two lines ("In a line or two."), else the Discord length where one applies (without
  its "more than your usual one line", `prompt.USUAL_LINE`: a situation prompt states no usual
  line; noted as `talk.situation_discord_length`), else her usual line (`length_rule`). Other kinds keep their game
  templates and lengths. The learn recipe versions on the situation rules and template
  (`talk.situation_instruction.<kind>`; requirement 4).

# Reply shape

`talk/shape.py` (human-likeness design, section 4) draws what kind of message a member's reply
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
- **Forced**: a game or whisper answer 120 s or more after his line (`LATE_SHAPE_S`) is LATE
  ("You're only now seeing this (you were at work): ..."). A DM with `dm_mirror` 0 is today's DM:
  a paragraph of up to `dm_words` in `DISCORD_DM`'s words. The explicit whisper band
  (`two_lines`) keeps at least two lines: its short line, question and late reply are sized as a
  burst (twice her line's words over 2 lines), late or not.
- **Words and room** (`ShapeDraw`): a word or two is 1-3 words with `num_predict` 24; in game a
  short line, question or late reply takes her own line's words (`typing.words_per_line`) and a
  burst twice that over 2 lines, with the preset's room; on Discord a short line is 20 words
  (never over `discord_words`), a burst a couple of sentences over 2-3 messages, a paragraph
  `discord_words`, each with `discord_length.num_predict`. Discord at a setting of 0 is sized as
  the game. Left on read and a reaction write nothing.
- **DM mirroring** (`dm_words_for`, `[talk] dm_mirror` 0-10, default 5, Task 9). With
  `m = dm_mirror / 10`:
  - `mirrored` = his words x U(0.7, 1.8), within [max(3, her shortest line), `dm_words`];
  - `habit` = her longest line x U(1, 3), within [3, `dm_words`];
  - `target = mirrored^0.75 * habit^0.25`: his length leads, her habit (her game line, so only a
    tempering term) pulls toward about 16 words;
  - `words = dm_words^(1 - m) * target^m * lognormal(0, 0.35 m)`: the dial pulls from the
    owner's cap toward the target (10 follows it alone) and spreads it;
  - when he wrote 40 words or more, the full cap a quarter of the time; always 3 to `dm_words`.

  At 5, with her line (3, 8), his 3 words get a median of about 33 (p10-p90 25-42), his 28 about
  74 (57-96), his 120 about 141 (101-200). At 10: 5, 28 and 99. `dm_mirror` 0 (or `dm_words` 0)
  is exactly today's, with no draw. (Review of #331: the plan's `sqrt(mirrored * habit)` with no
  spread gave a 3-word DM about 39 words, and only +/-13% for one message.)
- **Shape lines** (`shape_line`, `shape_template` its unfilled words): the one length line the
  shape puts in the prompt ("" for left on read and a reaction). A Discord shape says its medium
  first ("This is Discord chat, not the game." / "This is your private Discord DM, not the
  game."; review of #331 P2-2: without it a short line or a question on Discord reads as game
  chat), and its burst and question their words ("Say it as two or three quick messages, the way
  you'd double-text: short sentences, about 45 words in all, no line breaks."). Discord
  paragraphs keep `DISCORD_LENGTH` / `DISCORD_DM`. `usual` (the system message states her one
  line: `[talk] situation` off) makes a shape of more lines say it is more than that ("Say it as
  two quick lines, more than your usual one line, ..."; review of #333 requirement 7); with
  situation on no "usual one line" is left to point at nothing. A late reply says where she was
  ("(you were asleep)"), in the present while she is still there as "Right now" says ("(you're
  at work)"; review-340), and "these" when he wrote more than once. An answer to him that
  waited out a time she stepped away mid-conversation (`life/interrupt.py`, core plan Task 10)
  is LATE in game or her DM and says only "(you were away)"; a DM's LATE keeps its DM wording
  and length first, and its own-time late note is left out (life/README.md, "Interruptions").
- **Inspect**: `python -m leeroy_mind life --data-dir "$D" shapes --guid N --family dm
  --his-words 28 [--owed] [--kind continue] [--dm-mirror 5] [--samples 1000]` reads her stored
  typing profile (mind.db opened read-only) and `[talk]` from mind.toml, and prints the shapes'
  shares and the words' p10/p50/p90 as JSON: numbers and codes only.

## In the pipeline (`[talk] shape`, core plan Task 9, 2026-11-16)

Two keys, read at mind start and at each login: `[talk] shape` (bool, `false`; invalid means
false, logged once `talk_shape_invalid`) and `[talk] dm_mirror` (0-10, `5`; invalid means 5,
logged once `talk_dm_mirror_invalid`; also the world dial "DM length follows yours", console
Tuning). With shape off every prompt, room and send is as before (`golden_prompts.json`,
`golden_beat.json`); `golden_core.json` is recorded with shape on as well.

- **Which turns** (`Pipeline._draw_shape`, right after `_draw_situation`, before the prompt): an
  eligible turn (`_want_eligible`: the five kinds the shape table names; every other kind keeps
  today's length path) that is typed, not voiced, and not a line of a conversation that owns its
  line count (`meta.single_line`: banter, the 24/7 server's). A DM with `dm_mirror` 0 draws none:
  exactly today's DM (`DISCORD_DM`, `dm_words`, realism's own DM bursts untouched). The draw is
  `life.seed.seeded("shape", night, her, minute, his line or post)`, a stream of its own (never
  `engine.rng`, never the want's). Its context: owed by `owes_him`, her drawn want, her presence's
  attention and her state from `_draw_situation`, `late_by` = now - `meta.heard_at` (game and
  whisper, his first line's time: Task 7), his words (`TurnMeta.his_words`, set by the engine and
  `discord.talk`; else read from the line it answers, a carried DM's from his whisper: review-336),
  the explicit whisper band as `two_lines`, realism's eligibility for Discord bursts. Log
  `talk_shape: guid= kind= shape= words= owed=0|1` (codes only); a failure, in the draw or in
  building its line, logs `talk_shape_failed: guid= reason=<class>` and leaves the turn on
  today's length. What a draw changed (`turn.max_lines`, `meta.burst`) is put back before the
  next draw when the same turn is spoken again (`meta.shape_saved`: a held answer, the answer
  without its photo).
- **Left on read**: dropped `left_on_read` before any prompt or model call. Never an answer he
  is owed (the shape's rows; should a draw ever give him one of the small shapes, the turn keeps
  today's length instead).
- **Reaction** (a Discord or group channel turn replying to a message): her emoji on it with no
  model call, as the 24/7 server's reactor picks one (`server.reacting.pick_emoji` by its words
  and her tie to its author, seeded `("react", ...)`, from its whole palette: `_guard_react`
  takes it as given, so a complaint gets 😬/🫂/😢, never a forced 👍). As that reactor, a feud
  never reacts and a rival only 🙄 at her drama dial 7 or more: else the message is left on read.
  Posted: `guard_verdict` "react", the turn dropped `reacted`; not posted (blocked, refused):
  dropped `react_skipped`. With nothing to react to it is a word or two (review of #343, P2-2).
- **Lengths**: the shape's line is the instruction's `length_text` (it wins over the Discord
  length and `long`), noted as `talk.shape.<shape>` for the learn recipe. A Discord shape's words
  are `_discord_words` (so its wording, `preset_for` room, the "long" tell, the owed answer's
  `fit_words` and the typing cap follow it; a word or two holds the few-words band). A game
  shape's `num_predict` caps the preset's (a word or two: 24); its "long" tell keeps her own
  line's cap on each of its lines, and a word or two holds 3 words, told "Shorter: just a word
  or two." once (the retry loop's two attempts; Review Focus 4). The beat keeps its own
  `think_budget`. Where a word or two is never her shape (an answer he is owed, a whisper or
  DM, her own start) a short line, question or late reply holds at least 3 words
  (`MIN_LINE_WORDS`); elsewhere a short draw under 3 reads "Just a word or two this time.",
  never "about 1 words" (review of #343, P1). A DM of more than 50 words (`FEW_WORDS`) reads in
  today's DM wording, `DISCORD_DM` through the lab's `discord_dm` piece (its question adds "Ask
  him something back.", its burst "Keep the sentences short, the way you'd double-text."); at
  or under 50, "a sentence or two (at most about N words)" (review of #343, P2-1).
- **Bursts**: a game shape of two lines (a burst, the explicit band's) sets `meta.two_lines`
  (her typing styles it as two lines) and `turn.max_lines` at least 2; a Discord burst sets
  `meta.burst`, which realism splits at its sentence ends (`[talk] realism`).
- **Yields**: a drawn shape takes over the learned `length`, `questions` and `followup` arms
  (`learn.apply.yield_families`: their lines leave the style, `length`'s `num_predict` goes, the
  recipe credits their controls; PM log ruling 3), and her state line leaves out how chatty she
  feels ("chatty", "not feeling chatty": the shape says how much she says; PM log D22) and,
  beside a burst or a paragraph, "a bit short".

# Romance realism (`[romance] realism`, 2026-11-16)

The owner's sandbox audit (2026-11-16): a non-romance DM and a game whisper read as a person, a
lust woman's DM read as a bot: 60-150 words to his 5-24, a flirt on every beat, his question often
dodged, the same week-old plan (a "tonight ... tomorrow" intention of hers) in most
answers, and every draft rewritten by the phrase cooldown. Her romance text told her to escalate on
every turn (her heat, the stage's passage, her own recent moves, a rival, "Bring want, longing, a
tease", a game hook), his card's note carried that week-old plan with no age, and recall brought
back one of seven nightly copies of it each turn. With `[romance] realism = true` (default true;
read at mind start and at each login's reload, like `dial`):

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
- **His DM in her Chat** is no longer the switch's: it ends every DM answer's Chat ("His message
  she answers ends the Chat" above), on or off.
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
- **Not here**: the DM's length wording (`DISCORD_DM`, the dm-quality lane), the beat's bring-in
  ledger and question-first wants (dm-quality), the phrase cooldown's topic exemption
  (dm-quality), the reply-shape draw. The owner's overlays are read exactly as before.
- **Golden prompts**: with the switch off every prompt is `golden_prompts.json`'s;
  `golden_romance.json` (`scenario.record_romance`) is the same scenario with it on.
- Rollback: `realism = false` (or remove the key). Older code logs the key as unknown and ignores
  it.

# Recall diversity (`[talk] recall_diversity`, 2026-11-16)

The owner's DM audit: a week-old plan of one member's ("finish X tonight so he sees it
tomorrow") came back as current in five replies (four near-copies of it were active); her most used
memories had been shown 20-25 times, since recall's recency counts from the last use. With the
switch on (read at each turn; `memory/diversity.py`), recall applies three rules after the
scope and audience rules, so they can only drop or lower a memory those already let into the
turn, never add one:

- **Past intentions.** A plan, or a first-person "I need to / I'll / I want to / we're going
  to / let's", bound to a time ("tonight", "today", "tomorrow", "in the morning", "this
  weekend", a weekday, "next raid", "next week") reads as past once that time has gone by
  nights (`clock.night_of`): "- five days ago: (I was going to, but that time has passed) ..."
  (a week or more: "I meant to"). The stored text is never rewritten. Older than 48 h it also
  loses 1.5 from its score (a score is recency, importance and relevance, 0..1 each, plus 1 for
  the addressee). The owner's words, game events and stories are never marked.
- **No repeats in a conversation.** A memory her prompt showed for a line she sent in this
  conversation within 3 h (the utterance log's memory ids: her pair with him in either medium,
  a whisper's pair, else the channel) is left out, unless his line this turn is about it
  (embedding cosine 0.6 or more; on the live guild 0.7% of the pairs of his line and a memory
  recall showed reach it, each one his line being about that memory, while from 0.55 spurious
  matches begin). One memory per subject: content-word Jaccard 0.5 or more keeps the
  best-scored one.
- **Tired subjects.** Talking with him privately, a memory sharing two or more content words
  with three or more of her own lines to him in the last 7 days loses 1.5, unless he raised it
  (his line this turn or his lines to her in the last 3 h share a word with it).

The beat's "Bring in" items are the memories as shown, so they carry the past mark too. A live
line's recipe names the rules (`template_id` gains `recall.diversity-1`, `learn.recipe.recall_used`)
so `learn report` separates its rewards. The same switch varies the server's seeds
(`server/README.md`). Off: recall and its lines are exactly as before. With `[romance] realism`
on too, a plan older than 48 h is no candidate at all (`stale_plans`) and other old memories say
their time words as past as well as carrying this mark.

# Far-apart members stay far apart, and 2009 stays 2009 (2026-11-16)

The evening DM audit found a member who has never met him planning to see him in person turn
after turn (9 of 38 answers with an in-person, era or persona slip); the source was a stored note
toward him and a memory of hers that planned it. No switch; #325's state decides who is far:
`nightly.life.met_him` (romance stage `weekend`/`after` toward him, or an `arc_meetup` row), read
through the owner's lens (`Pipeline._met_him`).

- **"in person"** (`filters.find_tells(far=True)`, `moves.in_person`): on her line to him while her
  arc has not met him and no talked plan stands (`summons_ok` False), seeing him in person ("in
  person", "come on over", "take you out", "you're showing up", "sit next to me", "i need you
  there", "come to the <event>", "face to face"; never a game clause, never denied) is a soft
  tell of its own, hinted `IN_PERSON_HINT`. Not the summons: not in `DROP_ON_RETRY` or
  `OWED_HARD_TELLS`, so a retry that still has it is kept and an owed answer never goes to its
  fallback for it. `classify` (the moves log) is unchanged.
- **Her note and intentions** (`prompt.far_note`, `pipeline._far_memories`): until her arc has met
  him, his card's note loses its sentences that see him in person, and her intentions (a plan,
  or "I'll / I'm going to / I need to ...", `memory.diversity.intends`) that see him in person
  are left out of her prompt. Prompt-build only; nothing stored changes.
- **"era"** (`library.wikitext.names_later`): a later expansion's name or a Cataclysm-and-later
  place, person or faction, as written and capitalised ("Molten Front", "Three Hammers"), is a
  soft tell hinted `ERA_HINT`. The wiki era filter's names only, never its prose rules ("retail",
  years, "mastery"); the guild's stored member lines had none (2026-11-16), lowercase only "mop".

Measured read-only on 2026-11-16: 6 of 1,345 stored member lines to him see him in person (each
on reading an in-person plan or wish); the golden prompts are unchanged.

## Private conversations with him (2026-11-17, the DM self-play audits)

- **So far between you two** (`sofar.py`, `PromptParts.so_far`): in her whisper and Discord DM
  turns with him the prompt carries a few code-built lines after the Chat: the never-met rule
  (until her arc has met him), where and how she said she is, what he asked and is still owed,
  his news (first-person statements about his health, a person, his work or a place, never a
  flirt or a bare plan; at most 6, the least important going first) and plans. What she said
  of herself comes from `talk.position.claims_so_far` when that module is there. No model call; the conversation's lines hold at most 120
  estimated tokens; a conversation ends after 3 idle hours; kept in memory and rebuilt from the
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
# Voice sheets (`Persona.speech`, 2026-11-17)

Members sounded alike because nothing of how a member talks reached a prompt: `speech_habits`,
likes and values are read by no prompt code, the card carried two generic trait sentences and
one of a few canned attachment and humour lines, and most of a prompt is text the whole cast
shares. A voice sheet is an optional persona field (`personas/schema.py` `Speech`): `register`,
`shape` (her sentence shape), `says` (4-8 words or phrases), `never` (up to 4), `brings_up` (1-4
things from her own life), `with_him`, `stance`, and `samples` (one line each for `answer`,
`tease`, `tired`, `flirt` or `warm`, `annoyed`). No model writes it; no switch. **A member
without a sheet is stored, hashed and prompted byte for byte as before** (the four goldens in
`tests/tuning`); `tests/tuning/golden_voice.json` holds the scenario with two invented sheets.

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

- It is **in place of**, not on top of: her card loses the two trait sentences and the
  attachment and humour lines (`render_prompt_card(..., voice=True)`; the card's other sections
  are chosen as they would be with them, so nothing else comes back into the room), and her
  system message loses "How you type" and its five generator samples. Measured in review on
  579 captured requests of members whose sheet imports, each with her own sheet rendered in:
  the card gives back a median 52 estimated tokens (38 in his DM) and the old samples 65-70,
  and the block with its samples is 164-190 (209 at most). Net: **median +46 on Discord
  channels (at most +95), +52 in guild chat, +80 in his DM (at most +117)**. No DM passes its
  2600 budget; channel turns over 1800 went from 4 to 9 of 562, where the trim gives up under
  100 tokens of memories or chat and never a mandatory section. No whisper turn was in the
  capture; a whisper carries the same private block as a DM.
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
  whose four leave no room is refused at import). On the 177 sheets written so far a public
  turn is trimmed by at most a topic and a word, and a private turn of his, which also carries
  `with_him` and `stance`, mostly keeps 6 words and 2 or 3 topics (10 of them no never-words).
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

## Conversations that hold together (`[talk] coherence`, 2026-11-17)

`[talk] coherence` (a boolean, default **true** since 2026-11-25; anything but a boolean is
off) holds the fixes the
2026-11-17 self-play audits asked for (100 graded whisper turns, 67 explicit DM turns, 197
hard-case turns). **It is read with the rest of `mind.toml`: at the mind's start and at each of
his logins, not per turn**; a change mid-session takes effect when he next logs in or the mind
restarts. With it off every rule below is exactly as before, the job shapes, the own-boss
reading and the "tell X he" pronoun reading included (their pure modules carry a `COHERENT`
switch that `LifeService.configure` sets). The rules that change a prompt also need a core
switch on (`[talk] intent`, `[talk] situation` or `[life] availability`/`state`), so
no golden prompt changes: with the switch off every golden file is main's.

**The length rule has its own switch, `[talk] coherence_length`** (a boolean, default
**false**, owner ruling 2026-11-25; anything but `true` is off; read at the mind's start and at his logins, as
`coherence` is; 2026-11-20). A blind sandbox test of `coherence` found Discord DMs better (time
and place errors 21 to 11) and game whispers worse (12 of 16 conversations preferred it off):
the rule's "kept" path never shortens an answer to his question, so whisper lines grew from a
median 8 words to 13 (26 of 127 over 25 words) and invented more game facts. Everything game-
line length does is `coherence_length`'s alone (`Pipeline._length_rule`): the kept, cut and
retry actions, `split_lines`, `tail_lines`, the owed three-line burst, the voice sheet's room
(`_voice_room`), a content question's shape words (`ShapeContext.content`), a kept draft's
room in the styling (`_room`) and a model burst's own line break (`_style`). With `coherence`
on and `coherence_length` off every game line's length is handled exactly as with both off
(main's "long" tell: a fresh line at her length); every other part below stays on. With
`coherence_length` on and `coherence` off the length rule works and nothing else of coherence
does (not even the question echo cut, which is coherence's). `tests/test_coherence_split.py`
holds both halves apart, byte for byte.

**A game line that is only too long is kept** (`[talk] coherence_length`; `talk/length.py`,
`Pipeline._generate_serial`).
The "long" tell used to ask for a fresh generation at her line's length ("Shorter: 2-8 words"),
which lost correct answers. The owner's rule is absolute: a cut that removes the answer is
never acceptable, and three reviews of #370 showed no test of tokens can say where an answer
is. So **an answer to a line of his that asks anything is never cut in code** (`length.asks`: a
question mark, a question, one buried in his line with no question mark, a request to
explain). It is sent as written when `length.split_lines` fits it on the game lines her turn
has by whole clauses, each within
`LINE_BYTES` (230) bytes; else the model is asked again once with her own draft: `You wrote:
"..." Say the same thing shorter, in at most about N words. Keep the answer in it.` **When
that is still too long and the answer is owed to him** it is never byte-trimmed: its whole
clauses go on up to `OWED_LINES` (3) game lines, nothing dropped, as a short burst through her
typing (`TurnMeta.keep_lines`); only if it still does not fit, its tail goes
(`length.tail_lines`: the last sentences that fit, never the head). A turn that is not owed to
him keeps main's behaviour there. **In a game whisper to him only, a kept answer that fits her
lines but runs past `KEEP_SLACK` (2) times her turn's words is asked again once** with her
draft and `length.USUAL_HINT` ("Say it in your usual length, about N words, and keep the answer
in it."); the retry goes as the rule reads it (never asked a third time), and a retry that is
silent or refused, or whose call fails or runs late (`say_usual_failed reason=llm_error|expired`),
sends the first draft whole (the owed answer's kept draft, styled with its room), never the owed
rescue's fresh line: it costs a call, never the answer (log `say_length: ... action=usual`). A
line that asks nothing keeps her leading whole clauses, as many as fit (never ending on a
dangling word or inside a quotation, never under 3 words), goes as written within twice the
turn's words when there is no clean cut, and past that is asked
again with the draft; a turn with its own subject (an opener's topic, an outreach item's
words) is cut only after the last clause that names it. A draft of the turn's words or more
that "fits" is also checked against her lines, so the styling never repacks its last clause
away (`TurnMeta.keep_words`, `_style`'s `room`). The reviews' 92 invented drafts
(`tests/length_drafts.py`) all go out with their answer at 6, 8, 10, 12 and 15 words. A voice
sheet's range gives room for at most `VOICE_LINE_WORDS` (36) words. Discord turns are not
touched: they keep `fit_words` and their bands.
A content question from him gives a game SHORT, QUESTION or LATE shape at least
`shape.CONTENT_WORDS` (12) words, but never more than the longest line her voice sheet names
("three to seven words" answers in seven). A line inside her sheet's range is never long, a
cut never leaves fewer words than the range's low end, and nothing is ever added to a line. A
DM keeps its mirror and its short-line cap. Log: `say_length: guid= kind= attempt= action=cut|kept|retry
words= limit=`.

**Her position holds** (`talk/position.py`, `talk/intent.py`, `personas/card.py`). On his direct
question or his pushback (`position.disagrees`) her want is never `reassure_seek`, `vent`,
`gossip` or `ask` (`intent.ANSWER_OFF`); on his bad news never `tease` or `flirt` (`talk/hisline.py`'s `bad_news`, the one
reader); under his explicit overlay never `reassure_seek`, and the beat brings nothing in.
While his question or disagreement is open her want is the one she had (`position.Hold`, kept
per conversation in the pipeline); it lets go after 10 quiet minutes, a new subject, his "fair
enough", 6 of her answers or 15 minutes from when it was first set, and its words are the first
exchange's (they do not grow). The draw then draws nothing and the beat is offered only that
want. **What she has said so far has one presentation**: the "So far between you two" block of
her whispers and DMs with him (`talk/sofar.py`). Its lines for where and how she said she is
stay as they are; while `[talk] coherence` and a core switch are on her claims
(`position.claims_so_far`: her own sentences with a number beside a word, or a statement of
herself) follow them as "- You said: ..." lines, without a claim that repeats a line the block
shows (`sofar.repeats`: one holding the first `LEAD_WORDS` (3) words of her place or state line,
the whole of a plan of hers, or whose words such a line holds; a clipped place's "..." no longer
hides the repeat, which 10 of 56 sandbox prompts showed), the oldest dropped until they are
within `sofar.CLAIM_TOKENS` (50); when the block is over its 120
tokens the claims are the first lines to go, so none of main's lines is dropped for one. The line's prompt and the beat (which reads the same prompt) both see that one
block; nothing here adds a second. When his line touches an opinion on her card that
reads as a rule ("never", "not optional", "the law"), the line's block and the beat get `You
hold this as a rule: "..." You don't argue against it; if <his name>, as guild leader,
overrules it outright you can give way, and you say that you do.` The opinion his line touches
leads the two her card shows and is the last card section dropped for the budget.

**One "right now"** (`life/presence.py`, `Pipeline._where_line`; `life/README.md` has the job
shapes). Where she said she is in the last 30 minutes of the conversation (`stated_where`: at
work, in bed, out, home; only a sentence of hers that opens with the place, about herself, now:
never someone else's place, a negation, a question, the past or the future; the one reader
is `talk/sofar.py`'s `her_place` and `her_state`, and `stated_where` filters the sentences it
hands them and names the kind of what they read) holds: the situation line says she is still there, and in his group it says she has just
logged on from there, then that she is at her PC in his group or raid with him and in which
instance. Her brb's reason stays in "Right now" for 30 minutes after she is back
(`presence.away_note`).

**His question without a question mark** (`talk/asking.py` `buried_question`, 2026-11-20). With
`coherence` on, every place the pipeline decides whether his line asks something also finds a
question clause buried in it with no "?": "...i have not eaten yet so did you eat yet", "you
ever been out west", "im good, you", "wanna raid later". His line is split at punctuation, at
its line breaks (a Discord post's "long day at work" then "did you eat yet" on the next line:
every reader takes his text as it came, never with its breaks folded to spaces) and at joining
words; a clause after the first asks by stricter rules than the line's start, so "and
when i got home", "and did the dishes" and "so do you" stay statements. Those places: answer
his question first (`question_first`), the beat's answering wants (`Composed.asking`,
`intent.allowed`, the answer-first weights), the position hold, the shape's `his_asks`, his
first question among several waiting lines and their instruction, the "So far" block's open
questions and a DM's `covers_ask`. `length.asks` (the length rule's) always reads them. This
needs no core switch; with `coherence` off every reading is main's (`is_question`/`asks` with
`buried=False`), so no golden changes. Of the sandbox's 59 scripted lines of his it reads all 39
that ask (main's reading: 32) and none of the 20 that do not (`tests/test_buried_questions.py`
holds 32 buried questions and 32 statements).

**Every waiting whisper is answered** (`talk/engine.py` `_life_waiting`, `Pipeline._his_waiting`,
`prompt.unanswered_text`). A whisper that joins her waiting answer is added to
`TurnMeta.coalesced`; the answer's prompt quotes each unanswered line and says to answer every
one, his question first, and the turn is weighed (want, shape, length, "answer his question
first") as an answer to that question. **His DM's posts are `discord/talk.py`'s to list** (the
DM memory work): nothing is listed from here; `Pipeline._dm_waiting` only reads
`DiscordTalk.unanswered` (his posts no stored answer covers, by `discord/covered.py`'s
receipts) to weigh a DM turn against his question. His leaving
words (`select.is_leaving`: "ok im out", "gotta run") hurry an answer still waiting, also behind
her brb, as a goodbye does; they plan no goodnights.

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
lines are about raids, rosters or the bench. A game burst the model wrote as two lines keeps its
own line break (`_style`: each line laid out on its own, where one repacked text ran its clauses
together and dropped the rest). Her brb and back lines take no typing slips, no typos and no
emoticon; every other template line is typed as before. An answer sent within 60 s of his line
makes no late excuse, whatever her brb had planned (`_waited_away`, `SHORT_WAIT_S`). Her brb's
reason follows where she said she is in the conversation (`LifeService._where_she_said`: at home
or in bed never "brb boss"), and `interrupt.own_boss` reads a trade with private clients (a
mobile hairdresser, a personal trainer, "works for herself") as her own boss. His explicit
whisper overlay is gated exactly as before (the owner's setting; not changed here).

# WoW grounding (`[talk] wow_grounding`, 2026-11-20)

The live model changed from Orion to `leeroy-dark-scarlett-vision`: private talk got better, raid
and guild talk got worse. `[talk] wow_grounding` (default **true**; anything but a boolean is off;
read at each compose, so a login reload applies it; no migration or native rebuild) gives a raid
or guild turn facts and her own earlier lines instead of relying on the model's game knowledge
(`talk/grounding.py`).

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
  `2026-11-19T14:22:45-05:00`, the first mind start with a non-Orion live model in mind.log) and
  at least 6 hours old, typed on guild, raid or party chat or a public WoW Discord channel
  (officer chat and `officer-chat` too, only on an officers' turn of an officer); never a whisper,
  DM, group DM, voice line, a template line (`talk_recipe.model_id = 'none'`), a line with a
  thumbs-down or negative reward, or a line a memory of narrower effective scope cites (#372).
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
facts the trim kept may back what she says (the history tell's support). Measured on a read-only
copy of the live mind.db (2026-11-20, 151 cast members, a raid 10 hours old): card 93-120 tokens
(median 113), examples 0-60 (median 41; 17 members had none), glossary 32, all three 133-207
(median 185); reads about 6 ms a turn (her example pool, the heaviest, is kept an hour).

Rollback without code: `wow_grounding = false` under `[talk]`, then restart the mind (or wait for
his next login). Older code ignores both keys with an unknown-key warning.

# WoW turns stay on WoW (`[talk] wow_topic`, 2026-11-20)

A blind A/B of 176 WoW-context turns (the new live model against Orion, raw drafts from before
`wow_grounding`) found the WoW facts on par and the talk worse: Orion won usefulness 67-25 and
naturalness 51-19. The new model drifted into real life mid-raid (33 against 7: a loot channel's
answer turned into a story from work) because it took her voice sheet's "Unasked, you bring up"
hooks literally; wrote generic phrases (15), a formal written register (14: capitalised full
sentences without contractions, "It is ...", "dear"), ran long (12; 8 of 96 game turns hit
num_predict, mostly her flirt mid-raid), said persona tics verbatim (6) and mixed DKP and gold
in loot replies. `[talk] wow_topic` (default **true**; anything but a boolean is off, logged once;
read at each compose, so a login reload applies it; no migration or native rebuild) answers each
(`talk/wowtopic.py`, `guards/register.py`, `talk/entities.py`).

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

**What the mind fed it wrong** (no switch). Culture's loot wishes and the raid's bids judge an
item by its stats against her role and family (`guild/upgrades.py suits`): a stat of another
family's and none of hers is no item of hers, a tank's stats are a tank's alone, a healer wears no
hit, expertise or armour penetration, and a trinket must show a stat of hers (its worth is its
proc, which the armory does not read): a trinket of crit rating alone is nobody's wish. A raid's
kills are never more than its map's fights (`wow.raid_fights`, `guild.raids.shown_kills`): the
session counts no kill for an instance script's step (Halion's intro, a gauntlet:
`wow.NON_FIGHT_STEPS`), an offline raid's native count is capped, and the cards, seeds and
wrap-up show the capped number (Ruby Sanctum's "7 kills" was its 4 fights and 3 intro steps).
The calendar desk's raid night starts at the evening's first login, never at a relog after
midnight (`realm/calendar.py raid_nights`: such relogs had posted raid nights at 03:00), and
the time is said in words with the server's zone (`realm.calendar_time.when_words`: "Raid night
tonight at 9pm server time", "late tonight, at 1am server time"), never a bare "03:00".

Rollback without code: `wow_topic = false` under `[talk]`, then restart the mind (or wait for his
next login). The upstream fixes and the instruction check have no switch. Older code ignores the
key with an unknown-key warning.

## Second round: flirts, sexual wording, DKP, "Right now" (2026-11-24)

A re-measure of the sent lines (W1 Orion 11-16..19, W2 the new model, W3 after #385/#394, 11-20
22:05 to 11-24) found her flirt turns typed in /raid and /guild rising from 1 to 9 to 25 of 38
attempted with similar play. **Why:** nothing in the flirt code or config changed. A social turn
(an opener or follow-on of a burst) becomes a FLIRT at him at `flirt_chance` (0.45 for a lust
woman, 0.3 drawn; by 11-21 102 of the 103 women were lust), on the burst's channel. While the
voice service was up those bursts were placed in his voice room (`voice/comms.py place`: 19 of 21
flirts in W1 were spoken in `voice:raid`/`voice:guild_hall`); from 11-20 the voice service kept
going down (`voice_connect_failed`, `voice_still_down` for hours at a time), and with nobody on
comms every burst was typed on its game channel: 24 of W3's 25 typed flirts fell inside an
outage. The same turns then hit the game length cap (23 of 69 `wow_length_trim`, 20 of 35
`wow_line_cutoff`), and the explicit band's wording (the owner's overlay, no public variant
without `[heat]`) reached the raid. With `[talk] wow_topic` on:

- **While he raids** (`WorldView.human_raiding`: in a raid group, or his map or zone is a raid
  instance's) a flirt is never typed on a public channel: her flirt chance, when it lands, asks
  the whisper planner for a whisper of hers (`WhisperPlanner.take`: her 10 minutes, the hour's 8,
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
(`public_sexual_refused`). On W1-W3's 373 public game lines it caught the 5 sexual ones and
nothing else.

**DKP is hers.** The DKP line adds `DKP is each raider's own: it can't be given, lent or pooled.`,
and a WoW line that treats DKP as something to give, lend, hand over or pool (two W3 loot lines
did: `wowtopic.dkp_transfer`; a clause that refuses it, "can't give you my DKP", is the rule, not
the slip) is the soft tell `dkp transfer`, asked again with its hint and dropped when the retry
still has it.

**"Right now" on a held turn** (the topic hold, a Discord channel's purpose): her availability
only (`life.presence.availability_text`: "You only glance at the game now and then."), in his
group the line of playing with him; never where she is in her day, what she said of it or why she
stepped away, and no "On your mind lately" or "Tonight so far" (the state's own thread included:
55 of 315 held prompts had said "You're at work", 17 "On your mind lately").

**`instruction_entity_dropped`** never fired live, and nothing in it is broken: through the real
checks (the library's vocabulary for a boss in a boss context, the item table for a bracketed
item) it drops what it should (`tests/test_wow_topic_pipeline.py`). The texts it reads are the
mind's own (seeds, topics, asides, outreach), built from stored names; an invented name comes
from the model's draft, which the "game name" tell reads (0 of the 66 boss-context sent lines in
W1-W3 named a word the library lacks).

Rollback: `wow_topic = false` turns off the flirt rules, the public band, the DKP tell and the
WoW hold's "Right now" (a Discord channel's purpose keeps its own); the sexual screen has no
switch.
