# Guild Discord engine

The guild's own Discord life while he is away: conversations among members, reactions, private
openers to him, and who is shown as present. It never sends game chat, game emotes or unattended
voice audio. Answers to his own posts come from the talk pipeline (D1 below), with this engine on or
off.

## Switches

`[server]` in `mind.toml`, on by default. An unknown key, a wrong type or a value out of range turns
the whole table off. Restart the mind and the console after a change.

| Key | What it does |
| --- | --- |
| `enabled` | the engine, the quiet window's lease and the members' Discord knowledge |
| `quiet_window` | two distinct `HH:MM` times, `["03:00", "08:00"]`; may cross midnight. Inside it the server is quiet and the night has the GPU |
| `conversations_per_hour` | 0 to 12, default 2.5, before the time of day and the chattiness dial weigh in |
| `in_game_share` | 0 to 1, default 0.5: that rate's share while he is in game |
| `dms_per_day` | 0 to 12, default 3: openers to him from all members together; 0 means none |
| `reactions` | members react to messages |
| `channel_topics` | each channel keeps to what it is for ([below](#channel-topics)) |

New lines also need `[guards] enabled`: without it the engine logs `server_needs_guards` once a day
and stays quiet. Contradiction checks need `[claims] enabled` (`server_needs_claims`).

With the switch off, the night's own clock, prompts and leases stay as they are without a server.

## Conversations

At most two run at once, one per channel, 5 to 20 messages each.

**What they are about.** An opener first draws a kind of subject (`seeds.SUBJECTS`: raid, loot, life,
meme, chat, rival, calendar, officer, and what he asked for in godmode), by `rhythm.SUBJECT_WEIGHT`
and the godmode hangouts. Then it draws a seed and a channel within that kind. So a kind with many
seeds, such as one life beat per member, never crowds out the rest.

- Seeds come from what was observed: raids, loot, life beats, public plans, calendar dates, public
  rival activity and officers' business. Rival activity carries no invented contents, and a private
  poaching offer never becomes a seed.
- Only a life beat's owner may open it, and only observed participants may open his group's kill.
  Native `loot_won` events carry no member list, so his loot seeds nothing.
- With `[decisions]` on, each guild decision seeds one conversation per stage (proposed, poll open,
  settled) from a fact built in code (`decisions/seeds.py`). A public one counts as raid or loot
  business by its channel; an officers' one stays officer business.
- Officers' business stays in officer chat.
- A seed rests after the first opener attempted from it, even when its lines were dropped: three days,
  a channel's purpose one day, a plan or officers' business a week (`seeds.FRESH_S`).
- Later speakers see only what was actually posted. A dropped restricted opener ends the
  conversation. An owner who is unavailable leaves the seed unused.

**Attendance** is one weekly thread among the officers, never one seed per member. It names regulars
who are dropping off: at least 2 of 8 raids attended, then 3 or more of the last 4 missed. Only raids
with attendance rows count, so a failed offline start counts for nobody. A raid he called counts only
for its roster and bench, an offline raid for everyone. A member on leave is never named. Up to six are named and the rest counted. There is no thread until six raids
with attendance have finished, nor when more than a tenth of the cast would be named.

**Variety** (`[talk] recall_diversity`). The attendance thread starts at most once in seven days. A
life beat or plan about the bench or attendance seeds nothing. A topic seed (life, plan, purpose,
officer, rival) too much like one of the last seven days is passed over while another seed is
available. Its receipt (`server:subject:<key>`) holds the words as hashes, never the fact.

**When they stop.** Raid holds and the 180 quiet seconds after his login stop new and running ones.
His post ends the conversation in its channel and holds new ones there for five minutes; D1 answers
him. They also end on shutdown, at the quiet window, when the lease is lost, when the parent is
deleted, and after two dry turns.

## Who speaks

- Members in play, away or unavailable are left out, and checked again before sending.
- A reply never answers its own author: the speaker is drawn from the cast without the last speaker
  and the parent's author. When only that author could answer an earlier message, the reply takes the
  last one instead.
- A member who is the seed's subject is told to say it in the first person.
- The thread is the messages each turn stored (`TurnMeta.discord_messages`), never a lookup by turn id.
- With `[talk] realism`, 12% of replies go out as a quick burst of two or three messages. Only the
  first is a formal reply.
- Each conversation has its own pacing and length, so its messages don't use up the game's talk budget.
- Everything here runs at BACKGROUND priority, below answers to him. An answer owed to him cancels
  that member's server turn or DM opener in flight, and a member with an answer pending isn't drawn.
- Banter leaves its Discord part to this engine; its game-chat part is unchanged.

## Reactions

They use observed ties and no model call. How many react is drawn once per message, from a skewed
count: most messages get none or one, some two to four, a rare popular one up to eight. A joke, a
meme, a photo, a win and his own post draw more; a question or a few words draw fewer. Then that many
members are picked by tie, and later ones often reuse an emoji already there. A feud never reacts; a
dramatic rival can only roll eyes. Visibility and ties are checked again when the delay ends.

## Private openers to him

DM openers run only while he is out of game, spread across the server's hours. Their rate follows the
world's chattiness dial; zero turns them off. Logging out draws the gap anew, with at least five
minutes before an opener. A member opens at most once per local day, and waits for his answer or 48
hours before she does it again. Only a posted opener counts against the day. Men, and members whose
forward dial is zero, open casually. Pending DMs
drop when he logs in or the recipient/owner scope changes. His own DM cancels an
opener still being selected or written and gives that pair five minutes of quiet;
the normal D1 answer still runs.

Members have deterministic regional status text and observed game participation.
The mind writes `server:playing` every 60 seconds; the console ignores it after
180 seconds. His online group and the accepted raid rosters override scheduled
presence. Planned members who have not joined do not count. A called raid has no
roster yet. Discord activity never advances the game activity clock.

## Presence and voice seats

Silent away seats in the voice rooms show scheduled presence only: they start no session and no
audio. They are drawn every five minutes between 17:00 and 03:00 local, and cleared outside those
hours, while he plays and during a real voice session. Members in play or away are left out. A
snapshot is stale after fifteen minutes. The browser works with the server's age plus its own elapsed
time, so a phone with a wrong clock still shows fresh seats. `server:voice_seats` and `server:playing`
are neither chat nor a clock of game activity.

## What a member knows

With `[talk] aware`, Discord cards show presence, recent company, claims, emotes directed at someone
and public guild facts. Company means the channel she is speaking in, never a DM. Romantic emotes
appear only in her DM with him, and the bank's details only in officer channels. DMs hold
conversation, presence, claims and that pair's drama only. Claims cross between game and Discord
without ever widening a private or officer audience.

## Guards

`server:` turns are always reviewed with the semantic checks, even when `semantic_enabled` is false.
A draft is compared with the member's own last 64 Discord lines and with the channel's recent ones.
Private evidence of a repeat never enters the prompt.

- An opener must be near its seed's subject (`anchor_cosine`).
- Short agreement, laughter, congratulations, thanks and sympathy become a reaction 40% of the time
  (`guards.review.FILLER_REACT_SHARE`, drawn from the speaker, the parent and the words). The rest is
  posted as it is, without the repeat, nothing-new and relevance checks. Filler with no parent is
  dropped. Emoticons such as `:P` or `<3` don't turn filler into a text line.
- Embeddings wait for the one low-priority slot. While extraction holds it longer than five seconds,
  a review drops its draft as `review_unavailable`. Priority protects his answers, but sustained load
  can dry a conversation out.

The thresholds are in `guards/config.py` ([guards](../guards/README.md)).

## Channel topics

`channel_topics` keeps each channel to what it is for:

- **Routing.** Every channel of the layout has a purpose (`discord/layout.py`, `about` and
  `not_here`); `#general` takes anything. A seed keeps only the channels it fits
  (`server/topics.py`, `route`). A life beat, a weekend or a plan goes where its words take it, else
  to `#irl` when it is her real life, and to `#general`. A joke opens only in `#general`. A public
  seed with nowhere left falls back to `#general`. His godmode requests, decisions, bank requests,
  heroics and a group's introduction keep the channels their modules chose.
- **No talk about nothing.** Where talk rests on something posted (`#pics`, `#memes`, `#logs`,
  `#applications`, `#bank-requests`), the channel's purpose seeds no conversation.
- **`#memes` holds meme posts only:** a text meme or the night's meme picture, and one to three short
  reactions to the meme itself. Its poster may answer a reaction.
- **No channel floods.** Each takes a number of member posts a local day (`topics.DAILY`), counted
  from the store. A conversation opens only where three more fit, runs no longer than the room left
  and ends `channel_full`. A burst is drawn only while all its posts fit. The guild's own business
  above is never held back; answers to him are counted but never refused.
- **Held in the prompt.** A turn on a channel with a purpose gets its line, "Stay on what this channel
  is about (...)". Outside `#irl`, her unasked topics, life thread, "lately" and where she lives are
  left out. Not held: `#general`, DMs, group DMs, templates and what he asked for in godmode. A WoW
  channel under `[talk] wow_topic` keeps that switch's own hold.
- **Checked by the guards.** A draft clearly off its channel's purpose is the soft verdict
  `channel_topic` (`channel_meme` in `#memes`): one rewrite, then a drop. The check is lexical and
  narrow (`discord/topics.py`, `off_topic`). Any word of the channel's own subject keeps a draft, and a
  word the game shares with everyday English never counts against it. A turn that strays is dropped,
  not moved: its parent and thread are in its own channel.

An answer owed to him is never checked or held for its topic.

Off: seeds, lengths, prompts and verdicts as without it. Older code doesn't know the key and turns the
whole table off: remove it before rolling back.

## The quiet window and the GPU

The server holds a live lease outside the window and lets it go when the window opens. A night still
running when it closes gets at most one more hour before the lease preempts it; what is unfinished
goes on in the next window. His game login or Discord activity can interrupt a night separately; after
ten idle minutes on Discord it can resume within the same window.

The photo booth renders inside the window only while the server is on. His Render selfies button
([console/RENDER.md](../console/RENDER.md)) renders at any hour he is out of WoW: it lets go of the
server's lease for its run and takes it back at the end.

Nights that don't finish are no reason to change the chatter: look at which stage took the time
(`nightly status`).

## State and failures

| `meta` row | What it holds |
| --- | --- |
| `server:day:<date>` | that day's conversations, messages, reactions and DMs |
| `server:seed:<key>`, `server:subject:<key>` | what was used, and when |
| `server:conversation:<id>` | keeps a conversation from being counted twice |
| `server:dm:open:<guid>`, `server:dm:day:<date>:<guid>` | the openers' fences |
| `server:recent` | the last twenty conversations, without message text |

- A post and its receipt commit together, before anything in memory hears of it. Dated rows go after
  seven days. A conversation isn't resumed after a restart.
- The guild's state is read on worker connections, read-only, with a budget of CPU time
  (`runtime.READ_CPU_S`, more for each of three tries). The live loop only writes receipts and makes
  small indexed checks. A tick that keeps failing waits longer each time, up to ten minutes.
- A malformed daily counter stops new server posts and logs `server_day_counter_bad` once. It is
  neither repaired nor overwritten. Answers to him and reactions go on.

## Status

`python -m leeroy_mind server status --data-dir PATH [--json]` reads `mind.db` without a migration, a
model or a connection. It shows the settings in the file, the quiet window, today's counters, the five
latest conversations (channel, seed kind, messages, why it ended) and the DM openers waiting for an
answer. It shows what was recorded, not who holds the lease now, nor what the running mind read at its
start. Missing or malformed state is reported as `server_status_unavailable`.

To judge the talk itself, run `python -m leeroy_mind eval talk --since 1` and compare Discord's rates of
contradiction, repetition, non-sequitur and unawareness with guild chat's ([eval](../eval/README.md)).

## Tests

`tests/server` runs the real engine, rhythm, routing, pipeline and guards with a fake bridge, a fake
model and synthetic embeddings. The rehearsal goes from 07:30 to 09:30 the next day, with a game
session, a Discord post that interrupts the night, and a shutdown. Its counts come from a fixture with
ample topics: they test wiring and boundaries, and say nothing about a real day's volume or a real
guard's rate of false alarms. A threshold is judged only by a replay with real embeddings on a copy of
the database.
