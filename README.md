<p align="center">
  <img src=".github/assets/logo.svg" width="96" alt="Leeroy" />
</p>

<h1 align="center">leeroy</h1>

<p align="center">
  <a href="https://github.com/raold/leeroy/actions/workflows/ci.yml"><img src="https://github.com/raold/leeroy/actions/workflows/ci.yml/badge.svg" alt="ci" /></a>
  <a href="https://github.com/raold/leeroy/actions/workflows/patches.yml"><img src="https://github.com/raold/leeroy/actions/workflows/patches.yml/badge.svg" alt="patches" /></a>
  <a href="https://github.com/raold/leeroy/actions/workflows/build.yml"><img src="https://github.com/raold/leeroy/actions/workflows/build.yml/badge.svg" alt="build" /></a>
</p>

A single-player World of Warcraft 3.3.5a (Wrath of the Lich King) server: one
human, a world full of [playerbots](https://github.com/mod-playerbots/mod-playerbots),
and a guild that is alive. The world's bots talk through a local LLM
([mod-ollama-chat](https://github.com/DustinHendrickson/mod-ollama-chat)). The
player's own guild, well over a hundred level-80 bots kept online for good, is
different: each member has a persona, memories and relationships, and speaks
through the mind in this repo, in guild chat, in a private guild Discord and,
with the voice service, aloud.

This repo is the customization layer on top of the
[mod-playerbots fork of AzerothCore](https://github.com/mod-playerbots/azerothcore-wotlk):
the guild module and its mind, the guild console, the voice service, the
profile-photo worker, the dojo, maintenance scripts, the tuned configs and local
patches. It contains no Blizzard data and no core source. Everything runs on
one PC, with local models only.

The goal it is named for is a bot raid leader. Much of it exists now:
[mod-dungeon-clear](https://github.com/jrad7/mod-dungeon-clear) has the group's
tank bot route boss to boss and pull, and the mind's raid nights assemble the
raid from the guild and give it a raid leader who calls the plan before each
boss. When the player leads, he can name a member as raid lead, and she runs
the calls and the marks while he gives orders in plain words. The boss fights
themselves are still played by playerbots' raid strategies, now with written
boss playbooks and better hazard avoidance beside them; teaching the bots to
fight better is the work of the
[training ground and the dojo](#teaching-the-bots-to-fight).

## A tour

What the player sees:

- **In game**, the guild greets him, talks in guild chat, whispers him, answers
  his questions, reacts to his emotes, and remembers what happened between
  them. Each member has her own way of talking, her own mood and her own view
  of the others.
- **Raids**: he asks for one and the guild answers. It picks a fair
  composition, forms and summons the raid, and a raid leader calls each boss.
  Loot goes through master loot and DKP. `.playerbots bot add10` fills his
  group from the guild rather than with strangers.
- **PvP ranks**: players and bots alike hold vanilla's ranks again, from their
  standing in their faction on the last week's honor, so "HK: <rank>" after a
  kill names the victim's real rank.
- **Voice rooms**: members speak aloud, each in a voice of her own, and he
  answers with push-to-talk.
- **The guild's Discord**, a private server inside the console: members talk
  there around the clock, in and out of game, about their raids, their days
  and the guild's running jokes. They DM him, answer his DMs at length, send
  him their photos (and a fresh selfie when he asks for one) and voice notes,
  and bring up what they meant to tell him. He can start group DMs with a few
  of them.
- **The guild console**, a browser page beside the game (and on his phone over
  his tailnet): tonight at a glance, the guild's chat and its Discord, the raid
  night, the roster and DKP, the members' profiles and photos, the guild's
  drama, the forum, the bank, what the guild is learning and the health of
  everything behind it.
- **While he is away**, the guild lives on. At night members gossip, make and
  break friendships, remember and forget, write stories and a chronicle, and
  pose for new profile photos. The guild runs raids of its own. Rival guilds
  in the realm race it for first kills.

## How it works

```mermaid
flowchart LR
  client["WoW client"] <--> world["worldserver<br/>AzerothCore + playerbots"]
  world --- leeroy["mod-leeroy<br/>(guild module)"]
  leeroy <-->|"bridge, 127.0.0.1:7878"| mind["the mind<br/>(leeroy_mind)"]
  mind <--> ollama["Ollama<br/>local LLMs"]
  mind <--> voice["voice service"]
  mind -->|"at night"| selfie["selfie worker<br/>(GPU)"]
  console["guild console<br/>(browser)"] <-->|"control endpoint"| mind
```

- **The game server** is the mod-playerbots fork of AzerothCore with a handful
  of local [patches](#patches). The world's ordinary bots are playerbots, and
  they chat through mod-ollama-chat.
- **mod-leeroy**, the guild module (`modules/mod-leeroy`), keeps the guild's
  bots pinned online with their consumables topped up, mutes them in
  mod-ollama-chat so only their own mind speaks for them, and runs a local
  bridge: newline-delimited JSON on `127.0.0.1:7878`, through which an outside
  process sees the guild and speaks and acts for its members.
- **The mind** (`mind/`, Python) is that process. It keeps every member's
  persona, memories and relationships in a local SQLite database, decides who
  speaks and when, and writes each line on a local model through Ollama.
- **The guild console** (part of `mind/`) is a separate local web server. It
  reads the mind's database and asks the mind to act through a loopback control
  endpoint, so it can also start and stop the mind.
- **The voice service** (`voice/`) speaks lines aloud and turns push-to-talk
  into text; **the selfie worker** (`selfie/`) renders profile photos on the
  GPU: at night, in a photo booth between nights, and on request. Each is a
  separate process with its own environment.
- **The dojo** (`dojo/`) is apart from all of this: its own worldserver,
  database and ports, for training combat policies, never touching the live
  realm.

A shipped feature is on: each one sits behind a switch in `mind.toml` or the
module config so it can be turned off safely, but a merged feature defaults to
on and the live config is set to match at release. A feature that is not ready
to run is not merged. A switch is off only by an explicit owner ruling, kept as
an explicit `false` with a comment (today `[heat] public_cap`,
`[talk] coherence_length`, `[talk] dm_own_time`, `[lab] promote` and
`[voice] autostart`). An invalid setting still means off, and the console's Ops tab shows each switch's state.
Known exceptions pending patch re-export: `Playerbots.LichKingMechanics`,
`Playerbots.YoggBrainSupport`, `Playerbots.RaidVehicleSupport`,
`Playerbots.RaidVehicleDiagnostics` and `DungeonClear.OfflineValithria` are on in this install's live config but still
default off in their patches (`patches/`), until the patches are re-exported
with the new defaults. The package sections below that call them opt-in describe
those patch defaults.
Personas, memories, prompts, photos and logs stay in the ignored `mind-data/`.

## The mind

Each guild member has a persona card, memories with privacy scopes, moods and
relationships. The mind decides who speaks and when, and writes each line in
that member's own voice and typing style, without letting a member say what she
could not know: whispers stay with their pair, officer chat with the officers,
and a member knows only what she saw, was told or overheard. Each member has
one mind across game and Discord: her whispers and her DMs with him are one
conversation, officer chat and the officers' Discord channels are one officer
audience, and a group DM is shared only with those who were in it.

- **Talk**: guild chat, whispers and replies to the player, conversations
  members start with him, things each member means to tell him, answers to his
  emotes, and reactions to raids, loot and what happens in game. Members keep
  their own typing rhythm, banter, and share running jokes born from things
  that really happened, teasing only where they are friends, and talk about
  the server's real calendar events and real loot. Before a line is
  sent, guards check it against what she knows and recently said, and drop
  repeats, filler and a reply that only says his message back.
- **Decisions**: the guild records what it decides, who argued what and how
  each member voted, with officers' polls; votes and positions come from each
  member's data, never from model text, and he can overrule a decision where
  the game allows it.
- **Godmode**: he can edit a member's traits, feelings, mood, life events and
  memories, and start or end a feud, each as an overlay that undo removes
  exactly; and he can give a member something to do in Discord, which she
  carries out in her own way or reports back as not taken.
- **Invitations**: when he says in game "come to the inn", "meet me at the
  bank" or "let's go fishing in Dalaran", the members he asks answer in their
  own words and actually come, go there, sit, join him or fish, by their day
  and how they feel about him; her answer waits for the game and never says
  she is on her way unless she is.
- **She leads**: when he says "you lead", "take us questing", "go grind" or
  "lead us to the inn", a member of his group takes the lead and he follows:
  in the open world she picks the quests and mobs (playerbots' own) and the
  others follow her, waiting whenever he falls behind; in a dungeon or raid
  dungeon-clear's tank takes the group boss to boss while she calls it.
- **Guild life**: raid nights from call to loot (a fair composition, a rotating
  raid lead, summons, the dungeon-clear run, DKP and an MVP vote), offline
  raids the guild runs on its own while he is away, a group he fills with
  `.playerbots bot addN` counted like a called raid night, and the ranks,
  specs, gear, flask and feast habits kept current between raids. In a group he
  leads he can name a raid lead (from the console or in raid chat) who does the
  pull countdown, the marks and the boss calls, and he can give orders in raid
  chat or by push-to-talk (follow, stack, spread, wait for my pull, kill skull,
  tanks swap, Bloodlust now) that the bodies carry out, acknowledged only once
  the game confirms them. Offline raids skip any raid he is saved to that week
  and say in words why a run stopped. A healer in
  his group rezzes the dead out of combat. Optional play styles let members use
  potions and hold a moment before a pull in their own way outdoors, never in
  instances or raids.
- **Nights**: once he is offline and the GPU is idle, the mind consolidates and
  forgets old memories, spreads gossip and corrects rumours, moves
  relationships, feuds and mentorships along, lets jokes, nicknames and slang
  spread and fade, and writes stories, raid recaps, a guild chronicle and
  season awards. It stops the moment he logs in and resumes where it left off.
  Members who join the cast later can be given a persona at night.
- **The Realm**: the world outside the guild. Three rival bot guilds (a
  progression rival, a drama farm and Alliance gankers) talk in Trade and
  General and race the guild for first kills. There are also canon
  achievements, the guild bank, a guild calendar with raid nights and
  birthdays, mail and gifts to the player, a guard against kicking the cast,
  and a forum whose posts and letters he can answer from the console.
- **The game library**: the [library](mind/leeroy_mind/library/README.md) the
  mind reads for facts in its answers: warcraft.wiki.gg's WotLK pages,
  AtlasLoot, the world database and client data, pinned AzerothCore
  documentation and the server's own command references, with text and vector
  search.
- **Measuring it**: a weekly evaluation checks persona consistency, social
  behaviour, memory and secret-keeping, and talk quality (contradiction,
  repetition, non sequiturs, unawareness), always on scratch copies of the
  database and never by sending anything in game.
- **The Turing judge** (`[turing]`): how easily the members are told apart from
  the player, with his own lines as the human baseline: a model-free style
  classifier per channel family and, at night, a blind judge on name-masked
  conversation windows. See the [Turing guide](mind/leeroy_mind/turing/README.md).

### Learning

A self-improvement loop in which the guild learns from how the player
responds. Each piece is on by default, and none writes chat text to its logs.

- **Member claims** (`[claims]`): a night stage remembers each member's own
  facts, opinions and plans, with a model-free contradiction check. See the
  [claims guide](mind/leeroy_mind/claims/README.md).
- **Signals** (`[signals]`): numbers only on how the player responds to each
  member's line (a reply, how soon, how long), plus his thumbs.
- **Rewards** (`[learn]`): each member line gets a score from his measured
  response, with quality defects deducted; silence scores zero.
- **Variants and a bandit** (`[learn] bandit`): variants of how a line is
  written, and a learner that keeps the ones that land.
- **A nightly coach** (`[learn] coach`): lessons from each member's best and
  worst exchanges, held for the player's approval.
- **Live use** (`[learn] apply`): learned variants and approved lessons shape
  live lines, each within its own audience.
- **Typing style** (`[fingerprint]`): each member's measured way of typing, so
  she keeps her own voice.
- **Shared memories** (`[callbacks]`): picks a fitting memory for a member to
  bring up, within the same privacy rules.
- **Preference data** (`learn export`, `learn evalset`): private preference
  pairs and an evaluation set for an optional fine-tune, never committed.

The console's Lab tab shows the rewards, variants and lessons, puts thumbs on
every member line, and can freeze learning. See the
[learning guide](mind/leeroy_mind/learn/README.md).

## The guild console

`python -m leeroy_mind console` serves one local browser page on
`127.0.0.1:7881`, dark by default with a remembered light/dark switch and a
Hide photos switch. A Free GPU button in its top bar unloads every model so the
player can play something else, until he resumes or logs into WoW. Its 16 tabs:

| Tab | What |
|---|---|
| Tonight | Tonight at a glance: raids and sign-ups, what is waiting for him (DMs, letters, photo picks, polls), who is due loot, bank items running low, his own flasks, potions and food, the week ahead and the last night; plus which feature switches are on |
| Comms | The voice rooms and the game's chat in one feed with the members' faces, channels, whispers, a voice transcript, mute and deafen, a reply box that speaks in game as the player, and **the guild's Discord**: channels, private DMs and group DMs, emoji, reactions, reply quotes, threads, pins, photos and voice notes both ways. Members talk there on their own around the clock and answer even while he is out of game; DMs are as private as whispers, nothing in it becomes WoW chat, and every conversation is kept |
| Raid | The raid night as it happens (call, composition, members, loot, DKP), recent raids, the raid actions (call, form, summon, start, stop, end), and the raid lead picker |
| Guild | Roster, DKP ladder and stats (attendance, who is due an item), loot history, season awards, the chronicle, and the guild's decisions and polls with his vote and overrule |
| Social | Feuds, jealousy, romances, how members feel about him, rumours, the guild mood |
| Personas | The cast as a wall of faces or a table: mood, stance, ties, memories, persona versions, what each means to tell him; their insight (claims, awareness, talk quality); tuning dials at world, group and member level with undo; temporary nudges; godmode edits with undo; choosing profile photos and browsing each member's gallery |
| Board | The Realm's forum, letters and write-ups, where he can reply |
| Calendar | Raid nights, the officers' meeting, birthdays and sign-ups |
| Bank | The guild bank's gold, tabs and money log, read through the mind so the database password stays with it |
| Realm | Rival guilds, the race for first kills, poaching, Trade lines |
| Training | The training ground's fights, gate, trials and cards, what hurt the members per boss, and the raid playbooks |
| Dojo | The dojo's builds, baselines and runs, read from its own files |
| Library | Search of the game library, text first, the mind's semantic search as a fallback |
| Lab | What the guild is learning: line rewards, variants and lessons (approve, veto, retire), reward weights, a freeze, and the Turing judge's trend and tells; thumbs on every member line feed it |
| Ops | Health, nights, held Realm moves, raids, photos, backups and release drift; optional actions, each previewed and confirmed |
| Mind | The game server, the mind and the voice service, with start, restart and stop |

It runs apart from the mind and talks to it only through the loopback control
endpoint, with a per-start key. Away from home the player opens it over his
tailnet (`tailscale serve` to `https://<pc>.<tailnet>.ts.net`, never Funnel)
with a bookmarked stable key, rotated with `console rotate-key` if a device is
lost; a logon task (`scripts/ac-console-schedule.ps1`) keeps it running.

## Voice

The voice service speaks the guild's lines aloud in voice rooms, each member in
a voice of her own, and turns the player's push-to-talk into text for the mind.
It runs beside the mind; if it is down, the guild types in chat as before.
It also renders members' voice notes for Discord DMs and transcribes the ones
he records back. Playback keeps each engine's native sound. Every voice is a blend of synthetic
stock voices, none cloned from a real person.

Off by default (owner, 2026-11-30): start it from the console or with `ac-voice.sh start`.
With `[voice] autostart = true` in `mind.toml` the mind starts it, and starts it
again whenever it has been unreachable for a minute (then 2, 5, 10 and every 30
minutes while it stays down; `voice_relaunched` in the mind's log). A stop asked
for in the console or with `ac-voice.sh stop` leaves `voice.stopped` in its data
dir and holds it down until his next login (`voice_relaunch_held`,
`voice_hold_lifted`); any start removes it.

Its default loopback ports are 7879 for the mind and 7880 for its browser
panel. Runtime settings and models stay in the ignored `voice-data/`; voice
specs and synthetic references stay in `mind-data/voices/`. The
[voice README](voice/README.md) covers setup, GPU warmup and the optional
Chatterbox Turbo CPU fallback. A
[headless regression rehearsal](voice/tools/rehearsal/README.md) checks the two
services together in CI, with synthetic data and fake audio devices.

Voice dependencies include pedalboard (GPL-3.0) and
[eSpeak NG](https://github.com/espeak-ng/espeak-ng/blob/master/COPYING)
(GPL-3.0, loaded through espeakng-loader). The model pins in
[models.py](voice/leeroy_voice/models.py) record revisions and licenses:
Kokoro-82M (Apache-2.0), NVIDIA Parakeet TDT 0.6B v2 (CC-BY-4.0),
Silero VAD (MIT), SpeechBrain ECAPA (Apache-2.0), and the optional
Whisper large-v3-turbo and Chatterbox Turbo models (MIT).

## Profile photos

With `[selfies] enabled = true` the mind picks a photo kind for each member who
has looks and, at night only, has the `selfie/` worker render four candidates
each with RealVisXL on the local GPU. The player picks one, undoes it or asks
for four more in the console's Personas tab, and can browse each member's
earlier photos and make any of them the cover. An optional photo booth renders
requested sets between nights, and the console's Render selfies button renders the
whole queue at once while he is out of the game. Only a photo he asked for renders while he
plays (`[photos] request_priority`, on by default); everything else waits until he is out, and
every image passes a local NSFW check first; members are adults, clothed, and
never anyone's likeness. See [selfie/README.md](selfie/README.md).

With `snaps = true` as well, the night plans and renders situational photos
from members' days and a guild photo after a raid night, each keeping the
member's face through an IP-Adapter. With `[photos] send = true` members send
them: to him in a DM, or posted in the Discord channel the scene fits, rationed
by a weekly dial, and never a private one in a channel. With `requests = true`,
a member he asks for a photo of herself sends a fresh one, rendered on request,
also while he plays (`request_priority`). With `scene_from_words = true` the
live model reads the place, outfit and moment out of his words and the screens
check them before they reach the image prompt; without it a fixed list of
scenes is used. He can post his own photos and short videos in the Discord too,
and members look at them ([photos](mind/leeroy_mind/photos/README.md),
[videos](mind/leeroy_mind/videos/README.md)).

## Teaching the bots to fight

### The training ground

The optional training ground records completed fights, checks observable
mechanics, and compares tactics on established farm encounters. Adaptation
requires at least 28 days of eligible received records and a passed overhead
gate. Reports separate fixed score bases, incomplete coverage, desired setups
and verified observations. An offline tactic win followed by recorded use in a
human raid proves adoption; it does not establish a causal improvement in that
raid. Requested damage counters cannot establish actual boss DPS, and dummy
results cannot establish a field rotation win. Voice send records do not prove
audible playback or complete callouts.

Training is enabled by default. Private records live in the mind data
directory's `mind.db` (`tg_` tables and scoped receipts). Use `python -m
leeroy_mind training status`, `training report --week YYYY-Www` and `training
trials` to inspect them. With the mind stopped, `training rollback --context
MAP:BOSS:DIFFICULTY` or `training stock --context ...` changes the stored card
selection under the service lock, while preserving pending command journals.
Native `Leeroy.Training.Enable = 0` stops additions and requests verified
cleanup, which may remain pending; `Leeroy.Telemetry.Enable = 0` stops
recording.
Implementation and passing tests are separate from live observation and
acceptance.

It records the player's own raids as well as the guild's offline ones: while
its overhead check runs, recorded and unrecorded pulls alternate, and nothing
but the recording switch reaches his raid. `python -m leeroy_mind training
hurt` (and a Training tab panel) reports, per boss, what killed members, the
spells that hurt them most, the mechanics they failed and who took avoidable
hits.

### Raid playbooks

`mind/leeroy_mind/raidplay/` holds a playbook per boss and difficulty for
Naxxramas, Ulduar, the Eye of Eternity, Trial of the Crusader, Icecrown Citadel
and the Ruby Sanctum, as data: each mechanic's
spell ids, kind (avoid the ground, leave a cone, spread, stack, run out with a
debuff, interrupt, dispel, tank swap and so on), roles, distances and whether
playerbots' own boss script already handles it. The entries are checked
against the core's boss scripts and spell data; tactics are written in this
project's own words. The training ground scores each entry, and a local-only
extractor can read facts from an installed boss-mod addon into the data
directory for cross-checks (never into the repo). See the
[raidplay README](mind/leeroy_mind/raidplay/README.md).

### Hazards

With `Leeroy.Hazards.Enable = 1`, guild members in the player's group step out
of avoidable ground effects out of combat as well as in it, never take a
follow spot inside one, and walk around one rather than through it, with a
breaker so a bot is never stranded between overlapping hazards.

### The dojo

The dojo is where the bots' combat is to be trained with deep reinforcement
learning, on a worldserver of its own. It has its own AzerothCore and
playerbots checkouts, build tree, MySQL instance, loopback ports and synthetic
fixture characters, and its preflight (`scripts/dojo/preflight.ps1`) refuses
any layout that overlaps the live install. Nothing in it touches the live
realm.

What exists:

- **Protocol**: an environment protocol written twice, in pure C++
  (`modules/mod-dojo/src/Lib`, no AzerothCore includes) and in Python
  (`leeroy_dojo`), with a loopback transport.
- **Native side**: `mod-dojo`, a module built only into the dojo's core, and a
  short playerbots series (`patches/dojo/`) whose first commit hands chosen
  actors to an outside controller.
- **Training realm**: a disposable arena with two fixture actors. The
  controller has exclusive control of them through a narrow executor that acts
  like a client, and each actor sees only what is visible to it, after a
  perceptual delay.
- **Episodes**: each one resets by tearing the arena down and building it
  again. The dojo decides the outcomes and rewards, and a checksummed recorder
  writes episodes that replay without a game client.
- **Baselines**: `noop`, `random_legal` and `frost_duelist` (an authored Frost
  Mage script). The stock playerbots AI runs as a separate system benchmark.
- **The G1 evidence run**: it runs all of the above and checks each episode
  against the core's own scoreboard.
- **Acceptance runs**: the same isolated realm runs real raid mechanics, offline
  raid jobs, Strand of the Ancients matches, the humanizer A/B, playerbots'
  integration tests, and gates for the ported dungeons (Blackrock Caverns,
  Throne of the Tides, Temple of the Jade Serpent and The Stonecore) before a
  bot patch is released.
- **Micro-sim**: `leeroy_dojo.microsim` simulates one raid mechanic (Lady
  Deathwhisper's Death and Decay) without a server and compares CMA-ES and PPO
  answers to it.
- **Owner preference tuning**: the owner compares short replays and a
  preferential optimiser tunes the humanizer's settings
  ([guide](dojo/leeroy_dojo/prefs/README.md)).

The realm itself has no learner yet, and no learned policy drives a bot. The
micro-sim trains small PPO policies offline; PPO and its multi-agent form are
the planned first baselines for the realm (see [Research](#research)). The
Python package needs only the standard library, on Python 3.12, apart from two
optional extras (`microsim`, `prefs`; the PPO trainer also needs Torch). CI
runs its suite, the micro-sim's tests, the C++ protocol tests and a fake-worker
smoke test. The
[dojo README](dojo/README.md) has the layout, the protocol and the commands.

## Patches

The local commits this server carries on its modules, as `git format-patch`
output in `patches/`:

- **Raid Browser listings**: idle randombots list themselves in the Raid
  Browser, so it is not empty.
- **`.playerbots bot add5|add10|add25|add40`**: fills your group to a 5-man
  party or a 10/25/40-man raid with a sensible tank/healer/damage mix at your
  level, with proper specs and gear. For the player, mod-leeroy fills it from
  his guild instead. It leaves out members saved to another copy of a raid or
  heroic he is saved to at that size, and when he takes the group into an
  instance, members saved to another copy of it (whom the core would turn away)
  are named, leave his group and are replaced from the guild.
- **Raid habits**: those bots follow in arrow formation, and damage dealers
  hold a few seconds into a pull so the tank gets threat.
- **Bots past level 80**: bots that take the level of a master above 80 get the
  level-80 premade talents instead of none.
- **Equipment past level 80** (playerbots patch 0089): a bot above 80 is offered
  equipment up to the server's `MaxPlayerLevel`, and quest rewards above 80
  count too. Both stopped at 80. Ammo, potions, food and trade goods still do,
  and level-80 bots pick from the same items as before.
- **Bots sign arena charters under a higher level cap** (playerbots patch 0091):
  a bot's charter signature now goes past the server's packet scripts, as a
  client's does. mod-leeroy uses them to let level 80 sign up for arena teams
  while `MaxPlayerLevel` is above 80 ([details](modules/mod-leeroy/README.md)).
- **Ready check answers** (playerbots patch 0102): a bot now answers a ready check
  the way the game client does. Its answer used to carry a byte of the bot's own
  id where the "ready" belongs.
- **Ghur'sha's enslaved member** (playerbots patch 0103): in Throne of the Tides
  the bots now stay on the party member he controls until half health frees them,
  and let go at once when it does. They used to drop that member every other tick
  ([details](patches/mod-playerbots/TOTT.md)).
- **Blackrock Caverns** (playerbots patches 0092, 0104 and 0105): a `cata-brc` strategy
  for the Cataclysm dungeon ported as map 645, whose bosses mod-leeroy scripts.
  Damage dealers break Rom'ogg's Chains of Woe, with their pets and held
  cooldowns since 0104, and run from The Skullcracker, bot
  damage dealers hold Corla's beams in turns and hand them over before
  Evolution turns them (since 0105),
  Karsh's tank walks him through the lava to heat his armour, ranged bots
  spread for Beauty and leave Runty alone, and nobody attacks Obsidius'
  shadows ([details](patches/mod-playerbots/BRC.md)). Live since 2027-01-01,
  by a shorter release rule than the full gate: the bots won 13 of the 17 full
  runs that counted, and how often a group wins isn't known beyond that.
- **More ported dungeons** (playerbots): Throne of the Tides (map 643, patch
  0094, [details](patches/mod-playerbots/TOTT.md)), Temple of the Jade Serpent
  (map 960, patch 0097, [details](patches/mod-playerbots/TJS.md)) and The
  Stonecore (map 725, patch 0099,
  [details](patches/mod-playerbots/STONECORE.md)) each get a strategy like
  Blackrock Caverns', for bosses mod-leeroy scripts; patches 0098 and 0100
  refine Blackrock Caverns. The Vortex Pinnacle (map 657) has its strategy
  (patch 0101, [details](patches/mod-playerbots/VORTEXPINNACLE.md)); its boss
  scripts come with #754. The maps, creatures and spells themselves are local
  data and not in this repo, so without them these patches do nothing.
- **Later rules for those dungeons** (playerbots; each page above has the detail):
  - 0108, 0109: a bot free to leave The Skullcracker keeps running, by the way
    with the least time in the blast.
  - 0112: nobody attacks Corla's kneeling zealots.
  - 0114: Beauty's spread stays near the tank.
  - 0115: a bot uses a defensive spell on whoever can't get out of The
    Skullcracker.
  - 0116: a healer held by Rom'ogg's chain hits it while nobody needs a heal.
  - 0118: bots walk to Corla's beam posts round the ramp.
  - 0119: in Throne of the Tides a bot left a floor below goes up before it rests.
  - 0122: the damage dealers kill Ozumat's sappers together, and the tank holds
    the rest.
  - 0124: two Corla fights at once can't take each other's posts.
- **Portals** (playerbots patch 0107): a bot keeps walking to the portal its
  master went through until it is through as well.
- **No step without a floor** (playerbots patches 0120 and 0121): a bot refuses a
  spot, or a move down, where the dungeon's floor has a gap.
- **An unreadable switch is off** (playerbots patch 0117, mod-dungeon-clear 0041
  to 0043, mod-individual-progression 0004): a switch these patches add counts as
  off when its value can't be read, and the log names it. Upstream's own switches
  in mod-dungeon-clear keep their default then, and so does a number.
- **Routes through the ported dungeons** (mod-dungeon-clear patches 0012, 0015,
  0017, 0018, 0023 and 0024): `.dc on` runs Blackrock Caverns, Throne of the
  Tides, The Stonecore and Temple of the Jade Serpent.
- **How the tank pulls there** (mod-dungeon-clear):
  - 0021: a boss that reset is announced as back shortly.
  - 0027: a door that has despawned counts as open.
  - 0031, 0032, 0045: trash round a boss who walks a round is fought at a camp,
    pulled while he is away, and if he joins early the tank fights where it stands.
  - 0033, 0034: the floor before Corla is cleared first, her kneeling zealots never
    pulled.
  - 0036: bots eat again after playerbots renamed that action; 0040 tests that
    every action asked for by name exists.
  - 0038: a room-clear rule can count on some difficulties only.
  - 0039, 0049: on normal, Beauty's puppies are pulled one at a time before her and
    fought at the camp.
  - 0044: no member is sent to a spot without a floor.
  - 0052: in Temple of the Jade Serpent the tank goes for the trial's two foes
    when they wait beside the group.
- **Test runs for the dojo** (mod-dungeon-clear): a `.dc test` run can start at a
  later boss (0025 Blackrock Caverns, 0030 Throne of the Tides) and records its
  rest settings (0037). In The Stonecore and The Vortex Pinnacle it lasts five
  seconds past its last kill (0020, 0029).
- **Pinned random bots** (playerbots): an API other modules use to keep chosen
  random bots permanent and online, never re-rolled, teleported or pulled out
  of their group, and never logged out to meet the online bot count. A pinned
  bot revives in place, skips playerbots' canned status and hello whispers,
  and stays out of random bot arena teams. mod-leeroy pins the guild with it.
- **No level-up upkeep past 80** (playerbots patch 0090): when a bot levels up,
  playerbots picks its talents, purges its consumables and equips upgrades. Past
  level 80 that stops, as there is nothing to learn and it could equip over what
  the bot has won. It also stops when a level is lowered, which used to count as
  a level-up. mod-leeroy raises his group to his level on the maps past 80 and
  relies on it ([details](modules/mod-leeroy/README.md)).
- **No second login for a connected bot** (playerbots patch 0088): a bot that
  logs in inside a raid without its group is teleported straight out, and while
  it was out of the world the login scheduler could load it again. The server
  then held two copies of one character, and a battleground invite that reached
  the wrong copy stopped it. A connected bot is now always refused; refusing one
  that is out of the world logs `bot_add_refused`, at most once a minute.
- **Random bots give up trips they never finish** (playerbots patch 0070): a
  random bot heading for a grind spot or a camp (RPG `GO_GRIND`/`GO_CAMP`)
  picks something else to do after 15 minutes, or at its third death since it
  set out. Those trips used to end only on arrival; since upstream #3032 stopped
  the stuck teleport in combat, bots bound for Ymirheim kept fighting and dying
  at Icecrown's Vrykul Central graveyard until a restart, and the pile grew the
  world tick by about 15 ms an hour.
- **PvP fights don't pause the travel stuck clock** (playerbots patch 0071):
  upstream #3032 paused a random bot's 90-second stuck clock in every fight,
  so bots spawn-camping each other at a contested graveyard never reached the
  stuck teleport, the one exit that also works for bots in a battleground
  queue. About 200 piled up at the Storm Peaks' Foot Steppes graveyard. Now
  only a fight with mobs pauses the clock; a trip caught in a PvP loop
  teleports to its destination as it did before #3032.
- **Bots play Strand of the Ancients** (playerbots patches 0095-0096): bots
  used to stand at their spawn. Now attackers land, drive demolishers at the
  next gate they can reach, take the banners and open the relic; defenders man
  the cannons of the attacked gates, hunt demolishers and fall back gate by
  gate; roles swap with the round. A pure planner (0095, unit tested in
  `patches/mod-playerbots/tests`) gives each bot one order, and the `strand`
  strategy (0096) carries it out without walking through a gate that still
  stands. Random bots plan their own match; a bot whose master is a real
  player in the match follows him instead (the master decides, not the group,
  since a battleground puts his whole side in one raid). An attacking bot of
  his first lands from its own boat, which can be the other one, then follows
  him, and a seated one leaves its seat first. A bot told to stay, follow,
  guard or run away keeps that command. No bot takes a demolisher or
  cannon he sits in or stands by. Random bots get
  no auto-join setting for it. `Playerbots.SotaTactics = 0` restores the stock
  behaviour; the live server has it at 0 since 2027-01-01, until these tactics
  have passed their own test.
- **Hazard-aware follow spots** (playerbots): an inert hook another module can
  install so a bot's follow position, and its way out of a ground effect,
  avoid known hazards. mod-leeroy installs it for the player's group only.
- **Raid vehicles** (playerbots, opt-in): `Playerbots.RaidVehicleSupport = 1`
  adds Malygos phase-3 drake positioning, damage/healer assignments, real combo
  points and Surge shields. The encounter summons and seats its own drakes;
  bots never grant themselves a mount, kill or achievement. In Ulduar, after a
  real player in the raid boards a siege vehicle, bots fill empty main drivers
  before their group's spare gunner seats and drive into attack range. The
  human's vehicle is never driven by a bot passenger. The switch defaults to
  `0`; it needs a native rebuild and a `playerbots.conf` change to enable.
  Malygos works without a human master; Flame Leviathan's existing offline
  bypass is unchanged. See [vehicle validation](patches/mod-playerbots/VEHICLES.md)
  before enabling it for a raid.
- **Lich King mechanics** (playerbots, opt-in): `Playerbots.LichKingMechanics = 1`
  adds separate normal/heroic Frostmourne handling, growing Defile avoidance,
  Val'kyr passenger rescue and Vile Spirit avoidance using ordinary casts and
  movement. It disables the existing LK teleport, instant-kill and free-aura
  shortcuts. The default is `0`; see the [supervised checks and limitations](patches/mod-playerbots/LICH_KING.md)
  before enabling it after a native release.
- **Lich King's Remorseless Winter** (playerbots patch 0084): the winter hits
  everyone within 45 yards of the Lich King every second. Non-tank bots used to
  wait 4 seconds at a staging spot 29-38 yards from him while he cast it, so
  the first tick always found them there. Now a non-tank inside 45 yards plus
  its reach plus 1.5 yards walks straight out at once (or straight for its
  winter spot when that costs at most a yard more), starting when he turns to
  walk to the center. Every winter move, a tank's too, goes around the radius
  instead of through it (tanks keep out of the damage line only), plague
  carriers skip horrors inside it, and until the second winter rebuilds the
  outer ring nobody walks past the central platform's edge. It applies with
  `Playerbots.LichKingMechanics` on or off ([details](patches/mod-playerbots/LICH_KING.md#remorseless-winter-patch-0084)).
- **Lich King's heroic Infest** (playerbots patch 0085): heroic Infest stays
  on a raider until its tick finds them above 90% health, but healer bots stop
  topping up at 85% (`AlmostFullHealth`). Healers now top up raiders with it in
  that gap only, spread across healers and within their focus list and mana
  floor, below every ordinary party heal ([details](patches/mod-playerbots/LICH_KING.md#heroic-infest-patch-0085)).
- **Lich King's phase 2: Defile and the Val'kyrs** (playerbots patch 0086):
  bots with a stay or passive order used to drop out of the Lich King
  mechanics silently, so nobody ran out of Defile or attacked a Val'kyr. Now
  every bot dodges (real players and self-bots are still left out); a combat
  stay or passive only gives up its attack and heal slots, and
  `lk_mechanic_inactive` logs who is left out and why. All rescuers focus one
  Val'kyr, the savable one with the least time to spare (else the one nearest
  the center), until it dies, and stun or slow any carrier in reach. While
  Defile is cast, the raid keeps off its target and stops stacking, a refused
  dodge is retried, the target runs one line out, and a boxed-in bot steps out
  as far as it can. A phase-2 puddle no longer holds the second winter's
  escape, and a bot whose winter spot or way a puddle covers goes to the
  nearest clear place, or walks round the puddle, instead of circling, looping
  or standing in the winter. Every winter step, its end and each yard of its
  line, keeps to the platform's own floor, where the bot would otherwise drop
  through the platform or down the stairs past its edge; a ring walk goes the
  long way round the throne stairs, and a walk round a puddle that runs out of
  floor holds outside the winter ([details](patches/mod-playerbots/LICH_KING.md#phase-2-defile-and-the-valkyrs-patch-0086)).
- **Valithria's healers** (playerbots): the one or two raid healers heal the
  dragon whenever nobody in range of them is below 80% and they keep 40% mana,
  a healer on the dragon
  no longer runs off after a hurt raid member (holy paladins' stock reach move
  outranked the dragon heal), and Beacon of Light is not tried on her. While
  her encounter runs, `Playerbots.log` gets a `valithria_watch` line every 5 s
  with one `valithria_healer` line per bot healer (duty, `icc` strategy, health,
  mana, range, heals cast on her, mana cooldowns, last spell and target).
  `Playerbots.ValithriaHealerFocus` (playerbots patch 0021, default `1`) keeps
  every healer but one on her at any size and difficulty, brings a healer who
  does not portal back to her side while portals are up, steps a healer on her
  out of a Column of Frost or Mana Void (her heal outranked the sidestep), stops
  any raider's step out of a void, column or worm being replaced by its next
  move, has each healer spend
  its mana cooldown before running dry (Divine Plea below 65% mana,
  Shadowfiend below 60% and Hymn of Hope below 25%, Mana Tide Totem and
  Innervate below 50%), and on heroic stops a portal healer taking Nightmare
  clouds at 6 stacks of Twisted Nightmares, after which it heals itself (each
  stack is 200 Nature damage a second for 40 s; both portal healers died of it
  on 2026-11-25). `Playerbots.ValithriaPortals` (default `1`) has the healers on
  her take the portals and collect the clouds: their stacks are the mana and
  healing the fight is built on, and on heroic each cloud left hurts her for
  1,000 a second. `0` keeps every healer out of the dream. `ValithriaHealerFocus
  = 0` restores the earlier allocation and portal handling. The dojo's
  `valithria-encounter` pulls her with a fixed ten-player bot raid on 10-player
  normal and heroic with the switches off and on ([dojo](dojo/README.md)).
- **Valithria's adds** (playerbots patch 0022, `Playerbots.ValithriaAdds`,
  default `1`): in a 10-player raid the bot tanks within 80 yards of her split
  her adds. The first by guid holds the abominations and faces their Gut Spray
  away from the raid, the second holds the archmages, skeletons and blistering
  zombies, and both share the rot worms (a tank takes another stray worm only
  while it holds no more than the other; a lone bot tank, or one whose partner
  is a human, dead or far away, holds them all, and leaves an add that is on a
  human or out-of-reach tank with him); a ranked tank's own target leaves out
  the adds it does not hold. One skull marks the kill order there: a
  skeleton (Lay Waste reaches the whole room), a zombie, the worms, the
  suppressers, the archmages and a lone abomination last (with two up, one of
  them right after the worms), with worms and suppressers marked where the most
  stand; melee never takes a zombie and, while the skull is one, fights the
  best target nearest to itself and clear of zombies. In any raid size
  warriors, rogues, mages, shamans, hunters and death knights interrupt a
  Frostbolt Volley in reach, and a tank under her adds uses its own defensive
  cooldowns (stock Shield Wall sat under the rotation); a 25-player raid
  otherwise tanks and marks as before. `valithria_watch` lines carry `adds=`.
  `Playerbots.ValithriaPortalTurns` (default `1`) sends the bot healers on her
  through 10-player heroic's Nightmare portals one at a time: at most one
  healer, a bot or a human, is in the dream or on the way to a portal, never so
  many that fewer than one (two with four or more healers) stay on her, and the
  turn goes to the free bot healer with the fewest trips (live on 2026-11-26
  both went through every wave together and she stalled); one a zombie or worm
  chases, or below half health, is passed over, and a human healer takes his
  own portals and is never given a turn. On normal they all still go: the
  Dream clouds hurt nobody and their Emerald Vigor stacks are the healing. A
  25-player raid keeps the earlier portals. A healer back from a heroic dream
  carrying Twisted Nightmares (200 Nature a second per stack for 40 s, the
  largest damage either healer on her takes) heals itself first below 70% and
  steps out of Mana Voids even while stacked, and the walk to a portal steps
  out of Columns of Frost and Mana Voids. `valithria_watch` lines carry
  `turns=`. Both switches at `0` restore the patch 0021 behaviour exactly;
  `ValithriaAdds = 0` alone still takes heroic portals in turns, and
  `ValithriaPortalTurns = 0` alone sends the healers on her through each heroic
  wave together.
- **ToC worm cures** (playerbots patches 0024-0028, `Playerbots.TocWormSupport`,
  default `1`): in Northrend Beasts' Jormungar phase a bot with Paralytic
  Toxin walks to a Burning Bile carrier and waits inside the cure radius. For a
  victim already rooted, one mobile bot carrier (a non-tank first) goes to it.
  Afterwards the unaffected bots spread out of the Bile. Bots on `stay` or
  `passive` are never sent to rescue but can still be cured, and a human is
  never sent. The cure moves at normal priority, so the mechanic guard refuses
  a cure spot inside a Slime Pool; that protection needs mod-leeroy's mechanic
  responder, which runs for his group and offline raids. Nothing removes an
  aura or teleports anyone. `0` turns the cure and spacing actions off. Notes
  and limits: `patches/mod-playerbots/TOC_WORMS.md`.
- **Yogg-Saron's Guardians** (playerbots patch 0087): in phase 1 Sara takes
  damage only from the Shadow Nova a dying Guardian of Yogg-Saron casts 15
  yards round it, and it takes eight; every timed Guardian spawns at least 20
  yards from her. Bots killed them where they spawned, so she never changed.
  Now damage dealers, healers and their pets stop attacking a Guardian more
  than 10 yards from her (damage already on it, such as a DoT, still runs;
  tanks still fetch them), a non-tank a Guardian attacks walks to her so it
  follows, and a ranged bot or healer that walked one in goes back out to 28
  yards once a tank has it. A tank that holds a Guardian stays on her spot;
  the tanks that hold none split the loose Guardians, nearest first, and when
  none is free, the holding tank nearest a loose Guardian inside 10 yards
  taunts it from where it stands. The main tank puts the skull on the Guardian
  inside 10 yards nearest her. Each Guardian death logs `yogg_guardian_died`
  with its distance from her, and `yogg_sara_transformed` counts them when she
  changes ([details](patches/mod-playerbots/YOGG.md#guardians-next-to-sara-patch-0087)).
- **Speaker filter** (mod-ollama-chat): lets another module keep chosen bots
  out of the LLM chat, so the guild speaks only through its own mind. A queued
  reply asks the filter again before it is delivered, and the LLM autopilot
  never enrolls a bot the filter keeps silent. Its automatic picks (random
  percent, alt bots) also skip bots in a guild with a human member.
- **Trial of the Crusader** (mod-dungeon-clear): the tank runs the raid stage by
  stage from Barrett Ramsey's gossip, pulls the faction champions and the twins,
  and takes the bots down into Anub'arak's chamber when the floor breaks.
- **Offline Valithria** (mod-dungeon-clear patch 0005):
  `DungeonClear.OfflineValithria = 1` adds her missing healing objective before
  Sindragosa. The default is off. After arrival and the normal raid muster, an
  idle autonomous raid with a healer pulls a nearby Risen Archmage. Playerbots'
  Valithria strategy supplies the actual heals and portal work; the objective
  waits for the core's `DONE` and remusters after a wipe. There is no fake kill,
  healing, loot or achievement credit. A human anywhere in the instance,
  absent/dead/remote members, missing healer or pending loot prevents the pull.
  Requires a native rebuild with playerbots patch 0016 and dungeon-clear 0005.
  After release, validate a supervised offline run using `dc_icc_valithria_start`
  and the `valithria_watch`/`valithria_healer` logs, then prove her core completion
  and progression to Sindragosa. Local policy/registry checks are not a live raid
  rehearsal. Roll back by disabling the setting; it has no saved-state mutation.
- **Ulduar's Flame Leviathan** (mod-dungeon-clear): the offline siege-vehicle
  bypass. He is never fought or credited there; a raid of bots only is taken past
  his gate by the Ulduar Teleporter's Colossal Forge destination, which the
  instance offers once he is dead, and every boss after him is fought for real.
  Razorscale is started at the Expedition Commander. Both raids are advertised
  in a header mod-leeroy probes, so the guild's offline raids run them only on a
  build that has them.

Apply them to a checkout of each module with
`git am /path/to/leeroy/patches/<module>/*.patch`.

## Running it

### Layout

| Path | What |
|---|---|
| `scripts/` | Update, backup, build, release, start/stop, health, voice, guild-backup and snapshot scripts (Git Bash on Windows), and `scripts/dojo/` (PowerShell, for the dojo's isolated build); `scripts/pr-ready.sh <pr> [--json] [--codex-skip "<reason>"]` is the pre-merge gate: base main, not a draft, mergeable, the required checks green, every review thread resolved, the last commit reviewed, and Codex finished with no open finding. Its header has the exact rules (exit 0 ready, 1 not ready, 2 tool error) |
| `config/` | Snapshots of the live server and module configs, secrets masked |
| `patches/mod-playerbots/` | Local playerbots commits, as `git format-patch` output |
| `patches/mod-ollama-chat/` | Local mod-ollama-chat commits, same format |
| `patches/mod-dungeon-clear/` | Local mod-dungeon-clear commits, same format |
| `patches/mod-individual-progression/` | Local mod-individual-progression commits (level 80 and above enter WotLK Onyxia; `IndividualProgression.VanillaPvpRanks.Enable` turns its kill-count PvP rank titles off, so mod-leeroy's weekly standing owns them; levels 80 to 90 share one battleground and arena bracket), same format |
| `patches/dojo/mod-playerbots/` | The dojo's own playerbots commits (an external-controller hook, upstream's integration-test harness, hooks that tell the dojo what Blackrock Caverns' bots plan and do) and their tests, applied on top of the local commits in the dojo's isolated checkout only |
| `modules/mod-leeroy/` | The guild module and its bridge, with unit tests and a smoke test in `tools/` |
| `modules/mod-dojo/` | The dojo's native module, built only into the dojo's isolated core (the CI build compiles its disabled variant and checks the training variant for compile errors) |
| `mind/` | The mind (`python -m leeroy_mind run`) and the guild console (`python -m leeroy_mind console`) |
| `voice/` | The voice service (`python -m leeroy_voice`), Python 3.12; GPL-3.0-or-later, with its own [LICENSE](voice/LICENSE) and [README](voice/README.md) |
| `selfie/` | The profile-photo worker (`python -m leeroy_selfie`), Python 3.12, started by the mind at night, for the photo booth and for requested photos; GPL-3.0-or-later, with its own [LICENSE](selfie/LICENSE) and [README](selfie/README.md) |
| `picker/` | The reply picker's training code (`python -m leeroy_picker`), Python 3.12: it trains the small model that orders drafts of a reply by how human they sound; GPL-3.0-or-later, with its own [LICENSE](picker/LICENSE) and [README](picker/README.md) |
| `dojo/` | The dojo (`python -m leeroy_dojo`); see [its README](dojo/README.md) |
| `references.bib` | The research, software and models behind the project, each entry annotated with what it shaped |

### Package guides

Each part keeps its detail beside its code. The ones the sections above do not link:

- Talk and members: [talk](mind/leeroy_mind/talk/README.md), [guards](mind/leeroy_mind/guards/README.md),
  [claims](mind/leeroy_mind/claims/README.md), [her day](mind/leeroy_mind/life/README.md),
  [audiences](mind/leeroy_mind/memory/AUDIENCES.md), [callbacks](mind/leeroy_mind/memory/CALLBACKS.md),
  [awareness](mind/leeroy_mind/awareness/README.md), [outreach](mind/leeroy_mind/outreach/README.md),
  [heat](mind/leeroy_mind/heat/README.md), [drama](mind/leeroy_mind/drama/README.md),
  [geography](mind/leeroy_mind/geography/README.md), [group DMs](mind/leeroy_mind/groups/README.md).
- Guild and game: [culture](mind/leeroy_mind/culture/README.md), [loot](mind/leeroy_mind/guild/README.md),
  [his invitations](mind/leeroy_mind/invites/README.md), [his "you lead"](mind/leeroy_mind/lead/README.md),
  [the raid lead](mind/leeroy_mind/raidlead/README.md), [play styles](mind/leeroy_mind/playstyle/README.md),
  [world personas](mind/leeroy_mind/world/README.md), [the guild module](modules/mod-leeroy/README.md).
- Learning and measuring: [learning](mind/leeroy_mind/learn/README.md), [signals](mind/leeroy_mind/signals/README.md),
  [evaluation](mind/leeroy_mind/eval/README.md), [the Turing judge](mind/leeroy_mind/turing/README.md),
  [the conversation lab](mind/leeroy_mind/lab/README.md), [the bake-off](mind/leeroy_mind/bakeoff/README.md),
  [the sandbox](mind/leeroy_mind/sandbox/README.md), [GPU runs](mind/leeroy_mind/gputrain/README.md),
  [the movement tap](mind/leeroy_mind/telemetry/README.md).
- Running it: [the console](mind/leeroy_mind/console/README.md), [the night](mind/leeroy_mind/nightly/README.md),
  [the watchdog](mind/leeroy_mind/watchdog/README.md), [profile photos](mind/leeroy_mind/selfies/README.md).

### Setting up the mind

**The game side first.** The mind speaks for the members of one guild on a
running server. Build the server as
[AzerothCore](https://www.azerothcore.org/wiki/installation) and
[mod-playerbots](https://github.com/mod-playerbots/mod-playerbots) describe,
from the mod-playerbots fork of the core, and add what this repo holds: the
[patches](#patches), `modules/mod-leeroy` in the core's `modules/`, and
`mod_leeroy.conf`, copied from `modules/mod-leeroy/conf/mod_leeroy.conf.dist`
into the server's `configs/modules/`. `.github/workflows/build.yml` pins the
commits of the core and the modules that CI builds the patches on. Set
`Leeroy.GuildId` to the guild and `Leeroy.HumanGuid` to your own character in
it. The cast is that guild's members at level 80 or higher, except you.

**What it runs on.** Python 3.14, and [Ollama](https://ollama.com) on the same
machine. This install runs on Windows, and `scripts/` and the console's start
and stop buttons need it; CI runs the mind's tests on Linux, where the venv's
Python is `.venv/bin/python`. `[models]` in `mind.toml` names a model for each
role: `live` speaks as the members, `reflection` writes personas and does the
night's work, `embedding` indexes memories, in 512 dimensions. The names in
the default file are this install's own choices, not a recommendation;
`live_fallback` need not be pulled.

From `mind/`, in Git Bash:

```bash
py -3.14 -m venv .venv
.venv/Scripts/python -m pip install -e ".[test]"
.venv/Scripts/python -m leeroy_mind init      # makes mind-data/ beside mind/, with a default mind.toml
# edit mind-data/mind.toml ([models], [human]), then `ollama pull` the live, reflection and embedding models
.venv/Scripts/python -m leeroy_mind roster --from-mysql --guild <guild id> \
    --conf <the server's worldserver.conf> --mysql <path of mysql.exe>
.venv/Scripts/python -m leeroy_mind personas generate --dry-run   # the plan, without a model
.venv/Scripts/python -m leeroy_mind personas generate             # one persona for each cast member
.venv/Scripts/python -m leeroy_mind doctor --ollama-conf <the server's mod_ollama_chat.conf>
.venv/Scripts/python -m leeroy_mind run                           # Ctrl+C once stops it cleanly
.venv/Scripts/python -m leeroy_mind console                       # in a second terminal; prints its URL
```

- `--data-dir`, or `LEEROY_MIND_DATA`, puts the data somewhere else; then every
  command needs it.
- `roster` reads the guild from the characters database with the login in
  `worldserver.conf`, and changes nothing there. MySQL must be running, the
  worldserver need not be. Without `--conf` and `--mysql` it looks at this
  install's own paths.
- `personas` takes the guild master to be you; name another character with
  `--human-guid`. To write some of the members yourself, run `personas seed
  --brainstorm <file>` before `generate`, with sketches in the format of
  `mind/tests/fixtures/sketches_sample.md`.
- `doctor` prints one ok, FAIL or note line for each check. The bridge fails
  while the server is down. The photo worker fails until it is installed or
  `mind.toml` has `[selfies]` with `enabled = false`. The mod-ollama-chat line
  fails unless that module uses the same live model and a context of 4096.
- `run` refuses to start without a `mind.toml` and at least one persona. It
  keeps trying to reach the server, and stays silent while the live model is
  missing.

The voice service and the photo worker are optional; their setup is in
[voice/README.md](voice/README.md) and [selfie/README.md](selfie/README.md).

### Scripts

```bash
./ac-update.sh [--dry-run]   # pull core + git modules, rebasing local patches
./ac-backup.sh [label]       # mysqldump all four databases; keeps the newest five sets of each label
./ac-build.sh                # preflight checks, configure, build
./ac-release.sh [--native [--build]] [--allow-scripts] [--edits <folder>] [--dry-run] <commit>...  # deploy merged main commits
./ac-server.sh start|stop|status # the game servers and the mind; stops the worldserver cleanly over local SOAP
                             # (only this install's servers, by executable path: never a dojo's)
./ac-voice.sh start|stop|status  # the voice service; a stop holds it down until his next login
./ac-health.sh [--json]      # read-only health check of the live install
./ac-guild-backup.sh         # verified, pruned backups of the guild's data to another machine
./ac-snapshot.sh             # copy live configs and module patches into this repo
./ac-module-to-git.sh [--go] [--subdir P] <module> <url> <commit>  # swap a zip-extracted module for its git clone
./verify/run.sh [--plan] [BASE]  # before a release: only the checks this branch's diff needs
```

Modules converted with `--subdir` now record their prefix, upstream branch and
source/split revisions in local Git configuration (`leeroy.subtreePrefix`,
`leeroy.subtreeUpstream`, `leeroy.subtreeRevision`). `ac-update.sh` fetches the
upstream, splits that folder in a temporary checkout and rebases only the local
module edits. Local merge commits require manual updating: recreating a merge
can discard edits made only in that merge. The upstream's client files never
enter the module directory. After an interrupted metadata write, the updater
recovers the applied split from the shared ancestry even if upstream has advanced
again, so it does not replay upstream commits as local edits.
`--dry-run` fetches and computes the split without changing the module HEAD or
revision metadata. Conflicting local edits abort back to the original HEAD;
rewritten upstream history, a removed source folder and incomplete metadata
require manual review. Rollback needs both the HEADs in `scripts/.last-update`
and the matching metadata commands in `scripts/.last-update.subtrees`; restore
the HEADs, then run the latter with Bash before updating again. Both files are
local, overwritten by the next real update, and absent from a dry run.

The Slavery Valley conversion still belongs in a quiet native release: stop both
servers, run the converter with `--subdir server-side/mod-bg-slaveryvalley` at the
verified zip source commit, then run `ac-build.sh`. This change performs no live
swap or release. An older conversion without metadata remains skipped; do not
guess its split base or set its Git upstream to the unsplit repository.

`verify/run.sh` reads `git diff BASE...HEAD` (default `origin/main`) and runs the
matching checks, fastest first: `<windows.h>` macro names in added module code,
mind migration numbering against the merge target, the patch series entries the
live module checkouts lack (rehearsed in temporary clones, then the pin guard),
the modules' scripts that see sent packets against the list the guild calendar accepts,
the mind's bridge, protocol, wire and contract test files, an MSVC `cl /Zs`
of the changed mod-leeroy files with the live build's include paths and
defines, and the branch's
`db migrate` on an online-backup copy of the live `mind.db` with an integrity
check. It only reads the live install and deletes what it writes. Its self-test,
`bash scripts/tests/verify-run.sh`, uses temporary repositories and a stub mind.

On server startup, native `*.log.YYYY-MM-DD HH-MM-SS` rotations older than
14 days are pruned by their local rotation timestamp. Every rotation within
that window survives, even after frequent restarts. Active logs, invalid or
future timestamps, symlinks and subdirectories are untouched. For a separate
maintenance run, `python scripts/prune-native-logs.py <log-directory> --days N`
accepts a positive retention period; startup uses 14 days.

They assume this repo is the install root, with the core checked out in
`azerothcore-wotlk/` and the build in `build/`.

`ac-release.sh` takes commits from the local `origin/main`; fetch first. It
rehearses the complete release in temporary Git checkouts before stopping any
service. `.github/` and `mind/tests/` are accepted, and conflicts in those paths
take the version from the main tip captured at the start of the release. Runtime
conflicts still refuse the release. Changes under `scripts/` require
`--allow-scripts`; native modules, config and patches require `--native`.
The dojo's paths (`patches/dojo/`, `modules/mod-dojo/`, `scripts/dojo/`) are
refused whatever the flags, since the live branch carries no dojo.
Both flags acquire the native-build lock, so scripts cannot be replaced during
a separate native build.
Uncommitted edits in the live checkout are set aside with `ac-release-edits.py aside`
and come home with `back`. If the release changes one of the same files, `check`
merges both in a scratch clone first and runs the tests that name the file;
`aside --merge` then takes the result along. `ac-release.sh --edits <folder>`
refuses a release that the edits couldn't come home to: another than the checked
one, or one that changes a file whose edit was never merged. If the release has to
go back once they are home, set them aside again first (`aside --undo <folder>`),
then run the printed rollback, then `back`.
Commits already in the live branch and confirmed empty cherry-picks are skipped,
including merge commits whose constituent changes were already released.

For a native release, numbered `.patch` files in `patches/mod-playerbots/`,
`patches/mod-dungeon-clear/` and `patches/mod-individual-progression/` are checked against each module's Git history.
Missing patches are rehearsed, then applied with `git am` in filename order
before the build. Original commit ancestry or an equivalent stable patch ID
counts as installed, preserving later local edits and intentional reverts.
So does a history commit with the patch's subject that the patch reproduces
exactly from its parent, since a re-export with other context changes the
patch ID. Otherwise, in series order on the rehearsed tip, a patch is already
installed when undoing and redoing it gives back exactly that tree; one that
would also still change the tree when applied is ambiguous and refuses the
release.
The release runner freezes the installed helpers before cherry-picking, so a
release that adds a module to the planner's list (`MODULES` in
`scripts/ac-release-patches.py`) needs the updated helper on the live branch
first, through an earlier `--allow-scripts` release; otherwise the old list
skips the new series.
Reapplying a reverted change requires a new patch entry. The playerbot pin guard
is checked before services stop and again before building. Dirty module repos,
unfinished Git operations and failed rehearsal refuse the release. Even if all
requested commits are already live, missing module patches still trigger the
native release and build; a complete no-op leaves services alone. `--build`,
only with `--native`, builds even then: what a judged release brings to
`modules/` is on the live branch before this script runs.

After preflight, the tool stops services, snapshots the mind database, applies
the release, and builds native code when requested, with `AC_JOBS` sized to the
free memory (4 to 16); if the compilers still run out of memory, it builds once
more with 4. A failed release restores the prior checkout, every affected module head, database and
saved binaries. It refuses to discard commits or edits made by another process.
Recovery helpers, journals and the original service-stop code remain beside the
database snapshot in `mind-data/snapshots/pre-release-*-recovery/`; keep these
with the snapshot until the release is accepted. The printed recovery command
uses these copies, so it survives an update to the release scripts themselves.
It acquires the same release and native-build locks before stopping services.
Preflight refusals and dry runs print that no rollback is needed.
A health-check failure after successful restart leaves the running release in
place and prints the recovery command.

`ac-server.sh` finds its service helpers relative to its own script directory, so
the retained stop code keeps working after a checkout change. The owner-offline, raid, voice and release/build-lock
checks always apply; `--dry-run` never changes services or the real checkouts.
Run `bash scripts/tests/ac-release.sh` and
`python scripts/tests/test_ac_release_patches.py` for isolated verification using
temporary repositories, synthetic databases and stub services.

A dungeon that the dojo has judged goes live with `ac-release-judged.py`, started
from a checkout of `main` and never from the live one. It rests on
`ac-release-native.py`, which reads the evidence: the dojo's reports and the lines
a person has signed. Its `restart` reads a finished restart test alone, with the
same code, so that whatever lacks in it is known right after the test.

```bash
python scripts/ac-release-judged.py check ...   # read, rehearse and say how the gate stands; changes nothing live
python scripts/ac-release-judged.py go --go ... # the release; takes itself back if it fails before the new server runs
python scripts/ac-release-judged.py back --go --settings <file> --out <folder>  # take a release back later
python scripts/ac-release-judged.py after --settings <file> --out <folder>      # look at the running server once more
```

`--help` on each lists its arguments. Every end prints how each step stands and, if
something is wrong, what runs now and the command that takes the release back.
`go` ends with the hash of the server that it left running, in `worldserver.sha256`
in its folder: a later release that needs the same build asks for it. `after` adds it
if it is missing.

If the live server already runs the judged build and only the dungeon's rows, map
files and settings are missing, `ac-release-rows.py` takes its place. It compiles
nothing and leaves the checkout alone. Its first command puts everything into a
copy of the live world database, takes it out again and compares every table; no
release starts without that proof. `check`, `go`, `back` and `after` are as above,
and releases of rows are taken back newest first. After a power cut `back` may ask
for `tables`: that puts the changed tables back as they were before the first part,
unless a server has run on them since.

```bash
python scripts/ac-release-rows.py prove --go --settings <file> --out <folder> --dump <backup set>  # starts a MySQL of its own
```

### CI

| Workflow | When | What |
|---|---|---|
| `ci` | main pushes and nightly (every suite), pull requests (the suites the changes can affect, see below) | shellcheck on `scripts/` and the scripts' self-tests, those of the release scripts in two jobs of their own, whose failure also fails the required `shellcheck` job, gitleaks over each push's and pull request's commits and nightly over the whole history, the mod-leeroy and mod-dojo unit tests, the client addons' Lua tests and the level 81-90 data tests, the mind's Python 3.14 suite (its Hypothesis property tests derandomized under the `ci` profile), the console's browser tests, the voice, selfie and picker Python 3.12 suites, the dojo's suite, micro-sim tests and fake-worker protocol smoke, and a headless cross-service rehearsal in separate environments |
| `patches` | patch or base changes, nightly | on such a change to the live install's pinned bases, nightly and by hand to the newest upstream: applies the patches to mod-playerbots, then the dojo's series on top (plus playerbots' codestyle check and both series' regression tests), to mod-ollama-chat, to mod-dungeon-clear (plus its lints) and to mod-individual-progression (plus the level 80-90 PvP bracket test); a nightly failure opens a `patch-drift` issue; the nightly-only `upstream-tip` job also runs `scripts/verify/run.sh`'s patch check (pin guard included) on the newest upstream tips of mod-playerbots, mod-dungeon-clear and mod-individual-progression, and opens its own issue |
| `build` | patch or module changes, weekly | compiles the fork core with the patched playerbots, patched mod-ollama-chat, patched mod-dungeon-clear, mod-transmog, mod-leeroy and mod-dojo's disabled variant (clang, `-Werror`, ccache), then runs dungeon-clear's gtest suites, upstream's and its patches', and checks mod-dojo's training variant for compile errors (`scripts/ci/dojo_syntax.py`; no objects, no linking) |
| `verify` | pull requests | the portable parts of `scripts/verify/run.sh` (macro names, the patch series on the live install's pinned upstream bases with the pin guard, the modules' packet scripts against the calendar's list, migrations on a fixture database at the base's schema) and a warning when a pull request changes workflows together with code; a failed check fails the job, a warning does not (the job is still called `verify-observe`, the required check's name) |
| `release` | `v*` tag | GitHub release with the patches, modules, configs and scripts |

On a pull request the `plan` job of `ci` reads the changed files and skips each
suite that reads none of them. The table is in `scripts/ci/suites.py`. Every
suite runs when the change touches a workflow, the table, a `conftest.py`, a
fixture folder that suites share or a path the table does not know, when the
pull request does not target `main`, and when it carries the label `full-ci`. A
skipped suite shows as skipped, which the ruleset counts as passed. Each suite's
job also records which files the suite read, and fails when a change to one of
them would not have run it; add that path to the suite in the table. Every push to
`main` and a nightly run there run every suite. A failure there opens a `main-red`
issue, and so does a cancelled run when none on `main` has finished for a day.

There is no deploy job: the server runs on one PC and is updated with the
scripts above. A self-hosted runner on a public repo would let any pull request
run code on that PC.

`python scripts/flaky-report.py [--runs 300]` lists the tests that failed and
then passed on the same commit in recent CI runs (read only, through `gh`). A
flaky test is fixed at its cause or deleted with the reason in its pull
request, never retried, slept on or skipped.

## Research

[references.bib](references.bib) lists the papers, books, software and models
behind the project. Each entry notes what it shaped, or, in the dojo's
section, what it is planned for. The main threads:

- **Generative agents.** Park et al.'s *Generative Agents* (2023) is the
  Smallville experiment, in which 25 agents lived in a simulated town. It gave
  the mind its memory stream, the recall score (recency, importance,
  relevance), nightly reflection and per-pair relationships. Anderson and
  Schooler (1991) and the FSRS forgetting curve shape how memories fade.
  MemGPT's self-editing memory was kept off the live path because of its
  latency.
- **Theory of mind.** Each member must know only what they could know. LLMs'
  theory of mind breaks under trivial changes to a task (Ullman 2023), so the
  mind tracks per member who knows what rather than trusting the model, after
  FANToM (Kim et al. 2023) and TimeChara (Ahn et al. 2024). The weekly
  evaluation probes secret-keeping, after Mireshghallah et al. (2024).
- **Relationships and social life.**
  - Disclosure is paced by social penetration theory (Altman and Taylor 1973)
    and Aron et al.'s closeness procedure (1997).
  - Moods follow ALMA (Gebhard 2005) and emotional contagion (Hatfield et al.
    1993).
  - Gossip, nicknames and slang follow the psychology of rumour (Allport and
    Postman 1947), naming-game dynamics (Baronchelli et al. 2006) and Dunbar et
    al. on conversation (1997).
  - Each member's drives are weighted by Yee's motivations for play (2006).
- **Evaluation.** SOTOPIA (Zhou et al. 2024), PersonaGym (Samuel et al. 2025)
  and LoCoMo (Maharana et al. 2024) shaped the weekly persona, social and
  memory checks.
- **Reinforcement learning for combat.**
  - PPO (Schulman et al. 2017) and its cooperative multi-agent form, MAPPO (Yu
    et al. 2022), are the dojo's planned first baselines. The Death and Decay
    micro-sim already trains with PPO.
  - AlphaStar's league (Vinyals et al. 2019) and OpenAI Five (OpenAI 2019) are
    the references for later self-play.
  - Reflexion (Shinn et al. 2023) and Voyager (Wang et al. 2024) are the models
    for the training ground's planned post-fight reflection and growing tactic
    library.

## License

GPL-2.0, matching AzerothCore and mod-playerbots, with two exceptions:
- The mind (`mind/`) is GPL-2.0-or-later. It is a separate program that talks to the server over a socket, so it can
  take GPL-3.0 and Apache-2.0 code.
- The separate `voice/` service, `selfie/` worker and `picker/` are GPL-3.0-or-later, under
  [voice/LICENSE](voice/LICENSE), [selfie/LICENSE](selfie/LICENSE) and [picker/LICENSE](picker/LICENSE).

The patches in `patches/` are changes to other projects and stay under each project's own licence:
mod-playerbots GPL-2.0, mod-dungeon-clear and mod-ollama-chat AGPL-3.0, mod-individual-progression MIT.
The dungeon scripts in `modules/mod-leeroy/src/Dungeons/` are ports of GPL-2.0-or-later work by the
Cataclysm Preservation Project (based on TrinityCore) and, for Temple of the Jade Serpent, of the
Pandaria 5.4.8 Project; each ported file keeps its notice.

Three bundled data sets keep their own permissive licences:
the console's fonts (SIL OFL, `mind/leeroy_mind/console/static/fonts/OFL-*.txt`), the selfie worker's
Anton caption font (SIL OFL, `selfie/leeroy_selfie/fonts/OFL.txt`) and the everyday
English word list the slang filter reads, a selection from SCOWL
([mind/leeroy_mind/talk/data/SCOWL-Copyright.txt](mind/leeroy_mind/talk/data/SCOWL-Copyright.txt)).
