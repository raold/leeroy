# Queue fence

`Leeroy.QueueFence.Enable = 1` (the default, reloadable) prevents new random-bot
queues from taking cast members that `RealmModule::MutationReason` says are
owned. It also protects cast members in the human's group on an instance map.
The human and non-cast characters have no fence of their own. Group admission
checks every member, so a free leader cannot enqueue a held cast member.
Turning this key or `Leeroy.Enable` off disables both refusal and withdrawal.

## Paths and hooks

Checked against core `020e207d73` and the live playerbots series on it (2027-01-01). Core paths are under
`src/server/game/`, playerbots paths under its `src/`.

| Path | Admission and last check |
| --- | --- |
| Random battleground | playerbots `BGJoinAction::JoinQueue` (`Ai/Base/Actions/BattleGroundJoinAction.cpp`) queues `CMSG_BATTLEMASTER_JOIN`; the core's handler (`Handlers/BattleGroundHandler.cpp`) calls `OnPlayerCanJoinInBattlegroundQueue`. |
| Rated and skirmish arena | The same function queues `CMSG_BATTLEMASTER_JOIN_ARENA`; the core's handler in the same file calls `OnPlayerCanJoinInArenaQueue`. |
| BG/arena invitation acceptance | `WorldSession::HandleBattleFieldPortOpcode` calls `OnPlayerCanBattleFieldPort`, before resurrection, group/queue changes and teleport. This also catches playerbots' direct call of that handler in `AcceptBattlegroundInvitationAction.cpp`, which bypasses packet hooks. Declines remain allowed. |
| Dungeon Finder | playerbots `LfgJoinAction::JoinLFG` (`Ai/Base/Actions/LfgActions.cpp`) queues `CMSG_LFG_JOIN`. The core's `LFGMgr::JoinLfg` calls `OnPlayerCanJoinLfg`. `DungeonFinding/LFGQueue.cpp` calls `CanCreateLfgProposal` before creating a proposal; the fence rechecks copied member/group holds there. |
| Raid Browser | playerbots `RandomPlayerbotMgr::CheckRaidBrowser` queues the same `CMSG_LFG_JOIN`. It passes the same admission hook before `LFGMgr::JoinLfg` calls `JoinRaidBrowser`. |
| Wintergrasp accept packets | The core's `HandleBfQueueInviteResponse` and `HandleBfEntryInviteResponse` (`Battlefield/BattlefieldHandler.cpp`) handle queue and war invite responses. `ServerScript::CanPacketReceive` rejects only WG accepts for held sessions, leaving declines and other battlefield packets alone. |

The audited playerbots BG, arena, LFG and Raid Browser enqueue paths do not
bypass these admission hooks. No playerbots or core changes are required for
them. Admission handlers run on the world thread and read current ownership.
Acceptance, packet and LFG compatibility hooks use a synchronized snapshot
published after the module's world-tick actions, because those hooks can run on
other threads. A hold created later by another module is visible to those copied
checks on the next world tick; admission checks already read current ownership.

## Intentional Realm PvP

Realm's arena continuation invokes the same core handler synchronously with a
thread-local native capability. The narrow `RealmPvpQueueCallOwns` accessor
recognizes only an exact nonempty operation token, member guid, watched session,
and PvP queue kind. Only that call crosses its fence. Ordinary queued packets,
another member/session and a mere Realm lease have no authority. Existing Realm
admission, body-identity and group-manifest validation still precede that call.

## Existing queues and limits

At the end of each world tick the fence withdraws held members from solo,
non-rated battleground/skirmish queues using `RemovePlayer` plus the matching
player queue-slot/status update; solo queued LFG and Raid Browser via `LeaveLfg`;
and uninvited WG queues via `AskToLeaveQueue`. Refusals and withdrawals share one
`queue_fence_refused` log per member per observed hold (guid and owner code only).

It leaves group and rated BG/arena queues alone: core removal can remove other
members or change a rated invite's rating. Their held members cannot accept a
BG/arena invitation through the fenced handler. It leaves group LFG queues,
role checks and already-created proposals alone because cancellation affects
other members; new proposals are vetoed. It never alters an active match,
dungeon group or teleport in progress. Realm leases keep their queues for their
own exact cleanup protocol; the fence still refuses foreign admission/acceptance.
This is not a recovery tool for bodies already moved before the hold.

Wintergrasp is not a battleground queue. Its zone entry
(`Battlefield::HandlePlayerEnterZone`), queued and zone war invitations
(`InvitePlayersInQueueToWar`, `InvitePlayersInZoneToWar`) and relogin rejoin
(`TryRejoinAfterLogout`) are separate. The battlefield hooks return `void` and
cannot veto these paths. The audited playerbots source has no direct WG queue
or war-accept call: ordinary travel/teleports can enter zone 4197, where core
offers invitations. Walking/flying into WG, generic zone teleports, automatic
rejoin, an already issued invite's private grace/kick state, and direct calls to
`PlayerAcceptInviteToQueue/War` remain outside this fence. Removing an uninvited
queue entry does not claim those private states are clean. A complete WG fence
would need a boolean core admission hook before queue insertion, war-group
mutation and auto-rejoin; any future playerbots direct call would need to honor
that hook.

## Owner's own group, non-bots, and the WG packet hook

- When the owner (`Leeroy.HumanGuid`) is the requester, `busy:raid_owner` and
  `busy:human_instance` are ignored for every member checked, so his add5/add10
  guild group or arena team can queue as a group. Realm, training and
  offline-raid holds still apply. In the snapshot, a member whose group holds the
  owner outside an instance is not `busy:raid_owner` held either.
- `not_bot` (alts and other non-random-bot guild members) and
  `busy:body_unavailable` (teleporting, self-bot, no AI) are not holds. Withdraw
  also returns early while a player is being teleported.
- The `CanPacketReceive` Wintergrasp hook and the WG withdraw path cover human
  sessions only in practice: playerbots dispatch their packets through
  `PlayerbotHolder::HandleBotPackets`, which never reaches
  `ScriptMgr::CanPacketReceive`, so for the cast they are inert. The BG/arena
  accept fence (`OnPlayerCanBattleFieldPort`) is unaffected.
