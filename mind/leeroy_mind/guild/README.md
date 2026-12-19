# Guild loot

## Claiming a drop

The loot master calls each drop in raid chat ("link it or say need") and takes his claim for
`[guild.dkp] claim_window_s` (60 seconds). In raid, party or guild chat, or whispered to the loot
master, these claim:

- the item's link alone, or with a claim word: `need [link]`, `i want [link]`, `[link] mine`;
- a number of DKP, with or without the link: `10 dkp for [link]`, `bid 50 [link]`, `50 dkp`;
- a claim word alone: `need`, `mine`, `gimme`, `i'll take it`, `can i have it?`.

A linked item claims its own slot, so on a boss with several drops each link finds its item; two
links claim both. Without a link the claim takes the oldest drop he has not claimed yet. Only a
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

A reservation interrupted by a server crash, a missing row or a database failure
does **not** prove an award. Such records remain uncertain for operator review;
they are neither re-granted nor charged. In particular, a live inventory change
whose database transaction failed cannot be billed on the strength of an empty
corpse. Old pre-feature uncertain/gone awards have no native proof and are not
retroactively charged. Keep the Characters receipt table with database backups.

No live configuration or database is changed by this PR. No mind migration is
needed; native creates its table asynchronously on the first opted-in give.

## His own group's raid record

When he leads a group built with `.playerbots bot addN` into a raid instance, the mind adopts it as a raid record. An earlier record for the same raid and instance blocks a new one only while it is open or ended less than an hour ago (`RECORD_GRACE_S`), so a re-entry or a brief disband the same night never doubles a raid, while a new night on a carried-over lockout gets its own record. A group event that arrives while the previous raid is still closing (a copy swap can end it a breath before the event) is held, newest only, and adopted when the close drains with every guard checked again; it is dropped on his logout or when a later event shows he no longer leads that group. Logs: `guild_group_held reason=closing`, `guild_group_skipped reason=raid_running|unknown_raid|invalid_mode|tier`.

## Offline raid admission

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
the next minute tick after it (11-29: a 60 s `driver_pending` retry went 120 s later). Before planning, the
same tick asks native for a fresh cast snapshot (`get_cast`: every online member's live map and zone) and
waits for it to land in the store (polling every `CAST_POLL_S`, at most `CAST_WAIT_S`, 10 s), so
`in_dungeon` sees members still inside an instance; with no snapshot in time or a failed request it plans
from the stored one. The snapshot has no dead, combat, battleground or flight state: those come from native's refusal list.
On 2026-11-29 six members inside his ICC copy cost 92 minutes, one refusal a quarter hour; on 2026-11-30
three `setup:grouping:too_few` (dead, in combat, in flight, the reserves in PvP) named nobody and the same
roster went again a quarter hour later, 60 minutes in all.
