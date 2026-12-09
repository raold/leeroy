# Member awareness

`card(app_or_stores, guid, *, context=CardContext())` returns a structured `Card`.
`Card.render(budget_tokens=600)` returns deterministic plain text. This package
is read-only. The talk adapter includes one delimited card when `[talk] aware =
true`; it is on by default. The card never calls a model, probes a server,
migrates a database, commits, or logs.

```python
from leeroy_mind.awareness import CardContext, card

result = card(store, 101, context=CardContext(channel="guild", now=receipt_time))
text = result.render(600)
```

The source may be an app with `.store`, a `Store`, a borrowed SQLite connection,
or `CardSources`. The caller owns its connection and transaction. Use a read
transaction when several reads must share one snapshot; the reader leaves an
existing transaction untouched. A copied database is appropriate for inspection.

`CardSources` can additionally carry an already-observed `world`, per-guid `game`
mapping (`area`, `instance_id`, `combat`), fresh `bank_snapshot`, detached body
`holds`, and a clock. The app adapter reads only its stored connection, world,
clock, and cached control bank reply. It does not invoke world role lookups,
body-ledger settlement, or control callbacks. A detached hold snapshot can include
the body ledger's `ALL` sentinel. Private scope ids and payloads are never rendered.

## Sources and priority

Parts occur in this order; the renderer drops whole parts from the end until the
result fits. It uses the existing `text.estimate_tokens` character estimate,
including headings and separators. If even the first part cannot fit, it returns
an empty string. It does not trim a sentence or partially expose a part.

| Part | Source and limits |
| --- | --- |
| In game | Current WorldView presence/map/zone and owner group when supplied; otherwise `cast_member` and recent receipt-time `game_event` observations. `meta.human_guid` identifies the owner. The model card's "Location: Orgrimmar, Kalimdor" names her zone and its map, the map only while it was seen at least as late as the zone (`WorldView.place_of`; a zone event from an older native carries no map, which leaves "Location: Orgrimmar"), a zone named like its instance once, "the" aside ("Location: Naxxramas", "Location: The Ruby Sanctum"), and no line when neither is known. Area and combat remain unknown unless explicitly supplied, and an unknown combat state is never written ("Combat: rest" is); a boss event can supply a labeled last-encounter instance. Group and event ids identify participants without fetching names. Durable holds use active root `realm_action` reservations and training/benchmark metadata, or supplied snapshots; only allowlisted codes or generic `realm` appear, and no Holds line without one. |
| Battleground | Her own match from mod-leeroy's `bg_start`/`bg_join`/`bg_leave`/`bg_update`/`bg_score` rows (`talk/battleground.py`), in game cards and Discord cards alike (it is first in a Discord card, which has no In game part). While she is in a match whose newest scoreboard is at most 90 s old: "In Arathi Basin with Rabbi, 4:12 in: Horde 1210, Alliance 430. You: 2 killing blows, 0 deaths. Rabbi: 31 killing blows." Otherwise her last finished match for six hours: "Last battleground (35 min ago): Arathi Basin with Rabbi, Horde won 1600-0 in 4:58, a shutout. You: 3 killing blows, 0 deaths, 2 bases assaulted. Rabbi: 69 killing blows, 0 deaths." Only a member who entered the match or is on its scoreboard gets it; one who left has no live line and reads "You left before the end." after it. Him and up to three other guild members in it are named through the card's name map; a map without him names him "the guild master", and the CLI's diagnostic card (no map) shows him as his id ("#1") and names no other member. Team scores the core does not keep (every type but Warsong Gulch, Arathi Basin and Eye of the Storm send -1) are never numbers: "Horde won in 18:40". Times are the game's match clock, preparation included; objectives are her non-zero scoreboard columns by type. Waiting at the gates (joined, no scoreboard yet) shows the last match, not a live one. On a game turn with the "What just happened" block (`recent` false) a match that ended in the block's last 30 minutes is the block's, not the card's. A worldserver stop sends no result and reuses instance ids: such a match is never shown as finished and never joins the next one on its id, and the same `bg_score` stored twice is one match. |
| Conversation | Caller-supplied channel/purpose, reply, last eight thread items, first four pins, last four directed Discord events. A game channel (`GAME_CHANNELS`) has no part for its channel and purpose alone: the prompt's Chat already shows its lines and says their channels, so the talk caller passes game turns no reply and no thread but her Discord DM's photo lines, which no Chat shows. |
| Recent events | Last 15 minutes, at most 80 candidate bridge events and five rendered lines: emotes at her, "Received <item>", "Earned <achievement>", deaths ("Died in Naxxramas", "Died in Crystalsong Forest (killed by a player)" when the Realm's `pvp_kill` with her as victim is within 2 s, the zone it names) and her group's boss kills, each named by `wow.boss_name` (the bridge's name, then the raids' and dungeons' tables) with the fight's length from its engage by the server's milliseconds ("Boss kill: Heigan the Unclean (4 s) 3 min ago"). Two or more kills are one line ("3 boss kills in 12 min: Heigan the Unclean (4 s), Loatheb (6 s), Thaddius; the last 2 min ago"), as are two or more deaths in one place by one cause; gauntlet and intro steps are no kill. Her battleground is the Battleground part's, never a line here. With `recent` false (the turn carries the "What just happened" block) the kinds that block says (boss kills, deaths, loot, achievements) are left out; emotes and his whispers stay. Up to three owner whispers only in the matching private conversation. Receipt seconds, not server milliseconds, govern recency. |
| Your claims | At most eight own, live, unsuperseded claims. With a supplied query vector and vector table, use `claims.store.nearest`; otherwise use latest observation order. No embedding is generated. Chat claims must have visible, same-author provenance. |
| Guild raid | Current recorded or most recent `guild_raid`, with kills and wipes. A durable active row is labeled recorded active, rather than treated as a live server probe. |
| Upcoming calendar | First four posted events within 14 days, plus the next posted raid even when later. `realm_rsvp` joins through the native `event_id`, with up to four signups per event so later guild facts still fit. Pending/failed posts are omitted. |
| Your standing | `dkp_ledger` balance/rank and `guild_attendance` status counts. |
| Guild decisions | Only with `[decisions]` on (`CardContext.decisions`): up to five lines of live `guild_decision` rows that touch her (her lineup or bench, the loot rule, a strategy, her request or rank; a proposal only with her position), her vote or code-built position on each, and at most two open `guild_poll` rows she votes in. Bank, rank and officers'-channel polls (and positions on a proposal its officers' poll settles, until that poll is linked) reach only officers' channels (game officer chat, the officers' voice room, officers' Discord channels), never a group DM. See `decisions/README.md`. |
| Guild bank | Cached balance only when observed within 15 minutes; `realm_bank` movement counts over seven days. The ledger is not a current balance; without a fresh snapshot that balance is unknown. |
| Your recent guild drama | At most four active/recent `feud` rows involving this member, gated on visible direct chat/encounter evidence. Only counterpart/id/status, never the generated cause or evidence text. |

A match also becomes a memory when its `bg_score` arrives (`memory/events.py` `on_bg_score`): one
`event` memory, `source` game, evidence the `bg_score` row, for each cast member who played it (never
him), only when he played in it too (he entered it or is on its scoreboard: the cast's own random
queues would otherwise crowd conversation memories out of the writer's per-member limits; such a
match still shows on the card), in her words ("I played Arathi Basin with Rabbi: we won 1600-0 in 4:58, a shutout. I had 3
killing blows, 0 deaths and 2 bases assaulted; Rabbi had 69 killing blows."), importance 4 for a
shutout or an achievement of hers during the match, else 3. The logout's "Tonight: N battlegrounds"
memory still counts `bg_end`.

Missing tables or older tables without required columns omit affected facts.
`Card.missing` lists affected source names for callers; it is not rendered.
An empty/older database still supplies an explicit unknown game state. SQLite
errors other than missing schema/extension errors propagate to the API caller.
The renderer never treats missing facts as an instruction to invent them.

## Caller context and privacy

Every `CardContext` content field is empty by default:

- `channel`, `purpose`: the current channel identifier and description.
- `to_guid`: the private reply partner, required for matching whispers.
- `readers`: explicit member ids authorized to know a non-WoW channel's purpose.
- `thread`: chronological `ContextItem` messages visible to this turn.
- `reply_to`: the particular `ContextItem` being answered.
- `pins`: relevant pinned `ContextItem` messages.
- `discord_events`: `ContextItem` reactions, mentions, or replies directed at the member.
- `embedding`: optional already-computed 512-dimensional query bytes in the claims
  model's vector space; the reader does not derive it from the text slots.
- `now`: optional receipt-time seconds for deterministic replay and expiry.
- `names`: optional visible-member name map for model cards. This switches IDs
  and epochs to names, named places and relative ages; omitted maps retain the
  diagnostic format used by the CLI.
- `recent`: false leaves out the Recent events lines the "What just happened" block
  (`[talk] episodes`) says, and a game card's Battleground part takes only a match that ended
  `episodes.EPISODE_WINDOW_S` (30 min) ago or longer (the block has the newer ones; a match being
  played stays, the block having finished ones only). True by default; the live caller
  (`talk/awareness.py`) passes false on a game turn (a game channel or a whisper) with
  `[talk] episodes` on, the turns whose prompt carries the block.
- `grounded`: the turn also carries the WoW grounding card (`[talk] wow_grounding`,
  `talk/grounding.py`), which says the raid, her DKP and the next raid night: the Guild raid
  part, the DKP line and the calendar's raid rows are left out (false by default).

Each `ContextItem` carries text, its original channel, sender/recipient ids, and
optional `readers`. The Discord caller captures the correct audience
when obtaining the content. Non-WoW, party, raid, and local channel text requires
explicit reader membership and a matching current channel. Guild text is public
within the guild. An explicit audience always further restricts access.

The existing `whisper_ok` pair rule gates private chat and `scope_ok` gates
encounter privacy, including secret encounter/feud roots in the fact ledger.
Whispers stay with the same pair and private turn. Officer
content requires both the stored officer role and a current officer context.
This includes caller slots and claim evidence, not only recent chat reads.
All claims, including owner corrections, require visible cited provenance.
Discord cards omit all game-state sections. Text emotes at the member appear
only in game say or the matching whisper pair; romantic emotes appear only in
the matching pair's whisper card. They never enter guild, raid or Discord cards.
Uncited claims and drama with missing or indirect memory evidence are omitted
conservatively. These omissions can hide otherwise legitimate facts; storage alone
does not establish that a particular conversation may repeat them. Long text
(over 500 characters per item) is omitted, WoW markup removed, and controls folded.

## Live card fitting

Live cards retain their detached sections after the first rendering. If the full
prompt exceeds its budget, they render again into the remaining space, dropping
whole low-priority sections first. Wrappers count toward that allowance. Below
32 available tokens, or when even the highest-priority section cannot fit, the
optional card is omitted. The observation block stays before the instruction;
the switches-off prompts and the live prompt budget are unchanged.

## CLI and checks

From `mind/`, using its Python environment:

```sh
python -m leeroy_mind awareness card 101 --data-dir /path/to/copy
python -m leeroy_mind awareness card 101 --data-dir /path/to/copy --budget-tokens 400
python -m pytest -q tests/awareness tests/claims
```

The CLI opens an existing `mind.db` with `mode=ro`, never creates or migrates it,
and prints only to the terminal. It supplies empty conversation slots and no
query embedding. Errors expose exception classes only. It starts no model client
or service and does not configure logging. The root CLI registration is independent
of the existing `claims` and `eval` commands.

The reader uses a bounded number of SQL statements, with no per-claim/per-evidence
query loop. Row scans such as DKP aggregation still depend on database size.
Measurements belong in the PR with their dataset and warm-cache conditions;
they are not latency guarantees. Tests use invented members and cover missing
schemas, privacy, budget boundaries, deterministic reads, and transaction safety.
