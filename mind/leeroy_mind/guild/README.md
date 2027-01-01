# The guild

Raids, loot and DKP, the offline raids the members run while he is away, and gear. The settings are
the tables `[guild]` and `[guild.dkp]` in `mind.toml`; their defaults and limits are in `config.py`,
classes `GuildConfig` and `DkpConfig`. The ones that change what he notices:

| Key | What it does |
|---|---|
| `offline_raids_per_day` | how many raids the members run without him in a day; 0 turns them off |
| `offline_window`, `offline_min_away_min` | when such a raid may start, and how long he must have been away |
| `offline_rotation` | the raids they take in turn; `toc` and `ulduar` only run on a worldserver that offers them |
| `offline_max_wipes`, `offline_max_wipes_per_boss`, `offline_timeout_min` | when they give up |
| `[guild.dkp] claim_window_s` | how long he can claim a drop |
| `[guild.dkp] prices`, `kill`, `attendance`, `standby`, `decay` | what items cost, what raiding earns, and the weekly loss |

# Guild loot

## Claiming a drop

The loot master calls each drop in raid chat ("link it or say need") and takes his claim for
`[guild.dkp] claim_window_s` (60 seconds). In raid, party or guild chat, or whispered to the loot
master, these claim:

- the item's link alone, or with a claim word: `need [link]`, `i want [link]`, `[link] mine`;
- a number of DKP, with or without the link: `10 dkp for [link]`, `bid 50 [link]`, `50 dkp`;
- a claim word alone: `need`, `mine`, `gimme`, `i'll take it`, `can i have it?`.

A linked item claims its own slot, so on a boss with several drops each link finds its item; two
links claim both. A claim word alone takes the oldest drop he has not claimed yet; said again within
5 seconds it is the same claim, unless a new drop was called meanwhile. The loot master answers each
new claim once (`{item}: noted`): in raid chat, or by whisper when he whispered the claim. A
whispered claim is private: the raid hears nothing of it, only the hand-out once the window closes.

A number without a claim word is about the drop he claimed last: `need [link]`, then `10 dkp`, is one
claim with a number, and so is `10 dkp for [link]` raised to `20 dkp for [link]` with two copies on
the corpse. It claims a drop only when he holds no open claim, or when he links an item he has not
claimed. A second copy takes a claim word (`need [link]` again). Only a
whole short line counts (`guild/pick.py`, `claim`): "I need a break", "grats on [link]", a
question ("need [link]?") and a quoted line claim nothing. Each claim logs `guild_loot_claim
raid= item= open= matched=`, ids and counts only.

He pays the item's list price. A number he names changes nothing today; it is kept on the slot's
record as `human_bid`.

# Guild loot receipts

Currency tokens (including all Wrath raid emblems) stay on the core's automatic
per-player distribution path. They do not open a DKP claim window, announce an
item or produce a “no takers” line. Gear and tier-set tokens retain master loot.

Durable hand-out proof is on by default: `[guild] loot_receipts = true` in `mind.toml`
and `Leeroy.LootReceipts.Enable = 1` in the native configuration. Deploy the native
and mind changes together and reconnect after enabling so the mind sees the new
hello capability. Both settings default on. When the mind setting is on but the
bridge's hello lacks `loot_receipts_v1` (native `Leeroy.LootReceipts.Enable = 0`, or an older
worldserver), new hand-outs go without receipts, exactly as with `loot_receipts = false`, and the
mind logs `loot_receipts_unavailable feature=loot_receipts_v1 held=N` once a connection. An award
already waiting on its receipt (`held`) stays held and is never given twice; it settles once a
bridge with `loot_receipt_status_v1` answers for it.

The native build requires core commit `c8bd1f28c20c72560fa5014eda3b0aa7c3d63dec`
(`fix(Core/Database): Restart lost transactions`, upstream #28020). The core owns
COMMIT and does not replay a transaction whose commit acknowledgement was lost;
exact persisted readback still decides whether the award completed.

The native Characters table `leeroy_loot_give_receipt` reserves the original
`give_loot` command ID, scoped by realm, guild and owner, before touching loot.
The award receipt and recipient inventory are committed in one transaction.
A positive acknowledgement follows an independent readback of the exact item,
recipient, source entry, instance, map and slot. Database work runs off the world
thread; delayed work rechecks ownership, connection and source generation.

After an unknown outcome, the mind uses `get_loot_receipt` with a fresh transport
ID and the original give ID and fields. It never repeats that give. Matching
persisted proof charges once, even after raid closure or a mind/server restart.
Recovery continues when new receipt awards are disabled. Outstanding bids remain
held across later raids; a persisted rejection releases them without a charge.

A proven rejection names its reason: native acks `loot_receipt_rejected:<reason>` once the
receipt row reads back as rejected, and the mind settles the slot at once, with the reason as its
`error` and in `guild_loot_give_refused ... code=`. The row keeps the state alone, so a later
`get_loot_receipt` (and an older native) answers the plain `loot_receipt_rejected`. Any other
answer is unproven: the slot is held, with native's code as its `error`. The reasons:

| Reason | Why native refused |
|---|---|
| `not_master_loot` | the group is on another loot method |
| `no_loot_master` | the group's master looter is offline, elsewhere or not one of the guild |
| `no_source` | the corpse or chest is gone, changed, or not one whose loot can be handed out |
| `no_item` | the slot is empty or holds another item |
| `not_eligible` | the winner is not one of the guild |
| `offline`, `not_ready`, `not_in_group` | the winner is offline, not on the map yet, or not in the raid that owns the loot |
| `not_allowed` | the winner or the master looter has no right to this loot |
| `on_a_roll` | the item is being rolled for or a roll has settled it |
| `unique`, `bags_full`, `cannot_store` | the winner cannot hold it |
| `admission_changed` | the bridge, owner or guild changed while the reservation was written |

Chests are handed out like corpses; the core opens every chest with its skinning loot type, and
native accepts that.

## Loot off master loot

The raid's leader picks the loot method and the mind never overrides it. `loot_drop` carries
`master_loot`, whether the loot's own group is on master loot. While it is false the loot master
calls no bids and charges nothing, and says once in raid chat that loot is off master loot and that
setting it back brings bids back (`guild_loot_off_master raid=`). The next drop on master loot
calls bids again, and a later switch is said again. A switch while bids are open settles them as
`not_master_loot`, with the same single line. A native that does not send `master_loot` gets its
bids called as before.

A reservation interrupted by a server crash, a missing row or a database failure
does **not** prove an award. Such records remain uncertain for operator review;
they are neither re-granted nor charged. In particular, a live inventory change
whose database transaction failed cannot be billed on the strength of an empty
corpse. Old pre-feature uncertain/gone awards have no native proof and are not
retroactively charged. Keep the Characters receipt table with database backups.

No mind migration is needed; native creates its table asynchronously on the first opted-in give.

## His own group's raid record

When he leads a group built with `.playerbots bot addN` into a raid instance, the mind adopts it as a raid record. An earlier record for the same raid and instance blocks a new one only while it is open or ended less than an hour ago (`RECORD_GRACE_S`), so a re-entry or a brief disband the same night never doubles a raid, while a new night on a carried-over lockout gets its own record. A group event that arrives while the previous raid is still closing (a copy swap can end it a breath before the event) is held, newest only, and adopted when the close drains with every guard checked again; it is dropped on his logout or when a later event shows he no longer leads that group. Logs: `guild_group_held reason=closing`, `guild_group_skipped reason=raid_running|unknown_raid|invalid_mode|tier`.

## Offline raid admission

Members who went past level 80 with him keep that level, so an offline Wrath raid takes level-80 members
first (`level_80_first` in `comp.py`): a member past 80 gets a seat, the tank's or the loot officer's job, or
an earlier place on the bench only when no level-80 member of the role is left. Guild rank, bench streak and
attendance decide within each of the two. His own raid nights and posted lineups pick as before.

An offline raid start refused for roster members, or a setup that could not use them, is replanned from the
bench a minute later (`RETRY_S`) without every member native named: the refusal's own guid, the ack's
`unavailable` list (native lists every unavailable roster member at once; a start checked by a day-plan
owner check carries its list through `ActionRejected.unavailable`) and a failed setup's skipped members. A member owned elsewhere
(`busy:realm_owner`, `busy:realm_group`, a dummy trial's `busy`, `not_cast`) stays out for the rest of the
day (day receipt `excluded`); one named for her body's state now (`dead`, `in_combat`, `in_pvp`,
`in_flight`, `in_bg`, `in_instance` and the rest) is held out for `HOLD_S` (15 minutes, day receipt
`held`). The quarter-hour wait (`BUSY_RETRY_S`, `offline_raid_waiting reason=too_few`) is kept only for a
cast genuinely too small, or without a tank, once they are left out; the holds lapse during it. A refusal
naming nobody in the roster (`busy`, `training_*`, his come_to_me stay without a list) waits as before.
Logs: `offline_raid_refused error= retry= excluded=<guids> held=<guids>`, `offline_raid_setup_excluded
excluded= held=`. Each start is still one of the day's `MAX_ATTEMPTS` (8).

The guild service searches for a new offline run once a minute, and wakes once more as soon as the day's
`next_try` passes (`OfflineRaids.retry_at`), so a `RETRY_S` replan goes about 60 s after the refusal instead of
the next minute tick after it. Before planning, the
same tick asks native for a fresh cast snapshot (`get_cast`: every online member's live map and zone) and
waits for it to land in the store (polling every `CAST_POLL_S`, at most `CAST_WAIT_S`, 10 s), so
`in_dungeon` sees members still inside an instance; with no snapshot in time or a failed request it plans
from the stored one. The snapshot has no dead, combat, battleground or flight state: those come from native's refusal list.
