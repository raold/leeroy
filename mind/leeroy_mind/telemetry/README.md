# The owner movement tap

His own movement, recorded finely enough for a small model to learn later how he moves: turn rate,
reaction lag, strafing and jumping, spacing. It samples only `Leeroy.HumanGuid`, on every map, raid
or not. Positions and ids only, local only: no chat or text of any kind.

## Native (mod-leeroy)

`src/Lib/LeeroyOwnerMove.h` (pure policy, unit-tested) and `src/Training/OwnerMoveTap.cpp` (game glue).

- **Source.** His client's own movement packets (`MovementHandlerScript::OnPlayerMove`, his map's
  thread): the only place the server learns where he is. Between packets the server holds his last
  position, so a read on the world tick would only repeat it. Each packet sample carries his client's
  own clock (`ct`) besides the server's (`t`), for exact spacing.
- **Rate.** Every change of his movement state (forward, backward, strafe, turn keys, falling,
  swimming, flying, walking) and every jump is kept at its own time. Between changes, at most
  `Leeroy.OwnerMove.Hz` samples a second (default 10, clamped to 2-20): the newest packet is held until
  its spacing has passed, and a mouse turn it replaced stays marked `facing`. With no packet, the world
  tick reads him once a second (still), or at the rate when his map, target, cast, run speed, mount,
  combat, death or taxi state changed.
- **Switch.** `Leeroy.OwnerMove.Enable` (default 1, `.reload config`): a value that is not a boolean is
  off, with one `owner_move_invalid reason=switch_not_boolean` line per config load.
- **Server.log:** `owner_move on|off hz=`, `owner_move_hz_clamped`, `owner_move_armed on= switch= hz=`,
  `owner_move_active hz=`, `owner_move_inactive reason=off|disabled|no_owner|mind`.

## Transport

Hello lists the feature `owner_move`. On such a hello the mind arms it for its connection with the
command `owner_move {"on": true}`; native holds the arm while that connection lasts, whatever the
switch, so a `.reload config` that turns the switch on starts sampling at once. While armed, native
sends at most one `owner_move` event a second (droppable), that second's samples as one array per
field:

`guid seq hz dropped t ct map x y z o f speed target target_entry spell`

`seq` counts batches per worldserver process (a jump: batches that never arrived); `dropped` counts
samples that did not fit in a batch (48 at most). An older mind never arms it, so it never gets the
event; an older native's hello lacks the feature, so it is never sent the command
(`owner_move_native_unsupported`, logged once).

## move.db

`mind-data/telemetry/move.db`, made on demand at the first batch, outside `mind.db` and its migration
chain (`PRAGMA user_version` 1; a newer one is refused). Never pruned: about 1-2 MB an hour of his play.

- `batch(id, received, ts, guid, seq, hz, samples, dropped)`
- `sample(batch, t, guid, ct, map, x, y, z, o, f, speed, target, target_entry, spell)`, indexed on `t`

Units: `t` server Unix ms; `ct` his client's ms (0: a world-tick read); `x y z` centi-yards; `o`
milliradians (0-6283); `speed` his run speed in centi-yards a second; `target` his target's guid counter
and `target_entry` its creature entry (0 for a player or none); `spell` the spell he is casting or
channelling (0 for none). Flag bits `f`:

| bit | value | | bit | value |
|---|---|---|---|---|
| forward | 1 | | swimming | 256 |
| backward | 2 | | flying | 512 |
| strafe left | 4 | | walking | 1024 |
| strafe right | 8 | | facing (a mouse turn) | 2048 |
| turn left (keys) | 16 | | mounted | 4096 |
| turn right (keys) | 32 | | in combat | 8192 |
| jump | 64 | | packet (0: a world-tick read) | 16384 |
| falling | 128 | | dead | 32768 |
| | | | taxi | 65536 |

## The mind

`[telemetry] owner_move` (default true): off attaches nothing. An invalid table, an unknown key or a
value that is not a boolean is off, logged once (`telemetry_config_invalid key=`). Its batches never
reach `mind.db`'s `game_event`. mind.log: `owner_move_armed`, `owner_move_refused code=`,
`owner_move_arm_failed error=`, `owner_move_native_unsupported`, `owner_move_batch_invalid code=`
(once per code), `owner_move_db_failed code=` (once per failing stretch), and every ten minutes while
he plays `owner_move_stored batches= samples= dropped= gaps= invalid= failed=`.

Read path, read-only: `python -m leeroy_mind telemetry move --data-dir D [--since DAYS] [--json]`:
samples and batches, hours covered (silences over 5 s are not), the moving share of that time, and the
median and p90 of these, over steps between two of his packets at most 1 s apart:

- `turn_rate_moving_deg_s` ("turn rate over all moving steps"): every step from a moving packet, a
  straight one counting as 0 deg/s: how much he turns while he moves.
- `turn_rate_turning_deg_s` ("turn rate over turning steps only"): only the steps his facing changed
  in, moving or standing (a mouse turn on the spot included): how fast he turns when he turns.
- `speed_yd_s`: ground speed over the moving steps (above 100 yd/s is a blink or a teleport, left out).

A step is timed by his client's clock (`ct`) when both packets carry it and it agrees the step is at
most 1 s long; otherwise by the server's `t`, which is stamped when his map updates and jitters by a
world tick (about 45-113 ms). Exit codes: 0 printed (also with no move.db yet), 1 the file could not
be read, 2 not a move.db this code reads (a newer schema, or no owner movement tables).

## The bots' heading (tg_track)

The training recorder's 1 Hz member tracks carry each member's heading `o` (radians x100, as the
boss's) and height `zs` (x10 yards) for a mind that asked for them: `telemetry`'s `member_pose` (this
mind always sends it). A mind from before them refuses a member track with headings, and a pull is
sent when it closes, perhaps to another mind than the one connected when it opened. So native always
records them and decides when it sends the pull (`PoseGate`): only the mind connected then, and only
if it asked for them on that connection, gets them; with no mind connected they are left out. The pull
goes whole either way. A track some chunks of which lack them keeps neither.
