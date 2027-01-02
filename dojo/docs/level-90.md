# The level 90 foundation

Its checks in a running world.

### The level 90 foundation's in-world checks

`realm --layout <layout> found` runs phase 0's in-world stimuli (brc-dojo-gate
2b: F4 in world, F6, F7, F8, F9's in-world half and F10) on the OfflineAcceptance
build, with the layout under the `brc-foundation-stim` overlay (the level 90 cap
and mod-leeroy on for the synthetic guild; see the rules overlay above). The world
must be stopped. It switches mod-leeroy off, restores or prepares the synthetic
guild's checkpoint, has `provision` fill mod-leeroy's identity from that guild's
rows (and refuses the run unless they name the guild it prepared, and unless
mod-leeroy's follow rule on map 645 and its arena sign-up are on), loads F6's
dojo-only item with `load_sql` (`dojo/sql/found_f6_item.sql`, entry 990085), then
boots the world. It runs each stimulus in turn through the native
`dojo found start <stimulus> <token> [item]`, polling `dojo found status` (one
`dojo-found {json}` line) to `done`: `regen`, `equip` (with 990085), `regear`,
`arena`, `lift`, `charter`. The regear waits at `ready` while a fake mind sends one
`gear_up` with `"regear": true` through the dojo's own bridge (127.0.0.1 on
`ports.leeroy`, never 7878), then `dojo found finish <token>` lets it record. A
failure inside a stimulus is kept and the next one runs; a refused start, a lost
token, a stimulus past 300 s (`dojo found abort`, then up to 60 s for the trial's
cleanup and logout before the world is stopped) or an unproved cleanup stops the
run. The lift's after shot waits 15 s past the level change, for the level-up
upkeep playerbots runs on a later AI update (after a far teleport's 2-5 s hold),
and its two bodies go back to the preparation point on map 0 before they log out.
The packets the stimuli hand to the core are built in the Lib, field for field as
each handler reads them; a handler that reads past one anyway is caught and noted
`packet_parse`, as the core's own session update does. `found.judge` reads the stimuli's `dojo_found_*` lines and the regear job's
events; the run passes only if all six gates pass, every stimulus ended clean
with no failure, and the world stopped. mod-leeroy is switched off again after.
Each stimulus's status trace, the native logs and `report.json` are saved under
`<data>/runs/*-found-*/`. The native trials refuse unless the cap is 90, the
playerbots level reset is off and mod-leeroy answers to Dojomaster's Dojo
Acceptance.

The separate raid acceptance build exercises the real playerbots strategies,
core encounter scripts and mod-leeroy hazard filter. It uses a dedicated dojo
layout, MySQL instance, synthetic `DOJORAID` account and two fixture characters.
It cannot adopt an already running worldserver. It does not use the live guild,
mind, GPU, training lab or raid scheduler. Keep the G1 arena layout separate.

The layout's isolated core must have `mod-playerbots`, `mod-dojo`, and
`mod-leeroy` linked to the isolated source checkouts. Record a current production
baseline with preflight, then apply the dojo controller patch on top of the
candidate playerbots series. No other modules are admitted to this variant.
Older production revisions lack `Playerbots.EnablePeriodicOnlineOffline`.
The config checks allow that option to be absent from both files; when present,
both the build's `.dist` and the runtime config must keep its reviewed value `0`.

```powershell
pwsh -NoProfile -File scripts/dojo/preflight.ps1 -Layout <raid-layout.json> -WriteProvenance
pwsh -NoProfile -File scripts/dojo/configure.ps1 -Layout <raid-layout.json> -Variant training -RaidAcceptance -ApplyPatches
pwsh -NoProfile -File scripts/dojo/build.ps1 -Layout <raid-layout.json> -Jobs 4
cd dojo
python -m leeroy_dojo realm --layout <raid-layout.json> db-init
python -m leeroy_dojo realm --layout <raid-layout.json> db-start
python -m leeroy_dojo realm --layout <raid-layout.json> provision
python -m leeroy_dojo realm --layout <raid-layout.json> schema-build
python -m leeroy_dojo realm --layout <raid-layout.json> accounts --fixture-account DOJORAID
python -m leeroy_dojo realm --layout <raid-layout.json> raid-acceptance
```

Commit the candidate before configuring/building. The gate verifies clean source,
core and playerbots revisions against both configure and successful link receipts,
and hashes the staged worldserver against the linked artifact. Configure and build
check clean trees before and after their work. An old,
unattested or interrupted build forces a clean rebuild before it can supply a
receipt; reverting a dirty experiment cannot certify its existing binary.
Provision without
an arena manifest; it disables `Leeroy.Enable` so no guild bridge starts.
`AC_DOJO_RAID_ACCEPTANCE` defaults off and requires `AC_ENABLE_DOJO=ON`.

| Scenario | Actual runtime assertion | Negative control |
|---|---|---|
| Valithria | At least two effective heals on her GUID, with stock healer strategies and a distant injured raid member competing for heal reach | Remove the ICC strategy; no effective dragon heals |
| Twin Val'kyr | Light Essence acquired through the core interaction (SpellClick, or gossip on older cores), then Dark Essence in response to the core's Dark Touch spell | Disable Twin interactions; no essence acquired |
| Living Poison | At least two completed hall crossings, real moving slimes present, no damage from them, sampled clearance above their 1.5-yard trigger radius | Disable the hazard group context; require a real poison hit |
| Lich King: Terenas | At least two effective heals on the real Terenas in Frostmourne, with ordinary follow targeting a leader outside the room | Disable `LichKingMechanics`; require no effective Terenas healing |
| Lich King: Defile | Actual exposure to a real Defile cast; leave its scaled radius within four seconds, remain outside and take no damage after a one-second escape grace | Disable `LichKingMechanics`; require real Defile damage |

The default invocation keeps the original three scenarios. Select the Lich King
probes explicitly with `raid-acceptance --scenario lk-terenas --scenario lk-defile`.
The Terenas setup casts the actual Harvest Soul on the healer and observes its
damage aura and native strangulate vehicle before the core teleports the actor.
Both controls must then supply the existing room-exposure evidence; a direct
teleport or manually summoned Terenas cannot establish this entry.
The scripted outside anchor uses the stock `bear pve` talent template, native
epic equipment capped at item level 245 and Dire Bear Form. It retains the same
100,000-health reserve used by the other mechanic probes; all native damage and
death checks remain active. The measured paladin is unchanged. The boss starts
at the native intro's final platform point with its post-intro aggression, and
every observation requires the anchor and boss to remain engaged. The receipt
requires the anchor's actual armour/item-level preparation and continuous combat.

This fixes a supporting-fixture defect: diagnostic run
`20261127_091419-lk-diagnostic-c202e29b` reproduced the original failure class in
its third disabled control. At 33,072 ms a Shambling Horror (37698) killed the
ungeared, externally held restoration anchor (slot 1), after 3,553 ghoul damage
and a 159,644 Horror hit in the same update. The measured healer (slot 0) remained
alive. The native death callback and terminal snapshot agree. This is evidence
about the probe's supporting actor, not a stock playerbots healer defect or proof
of a full raid kill; the older trace cannot identify its attacker retroactively.
Lich King receipts retain the last 32 damage observations with sequence, actor,
spell and current/maximum health counters: stage 0 is `OnDamage`, 1 is spell calculation and 2
is periodic calculation. These precede final application and are not lethal-hit
assertions. Separate native death callbacks retain the actual victim and killer
entry, position and clock. Up to 64 aura IDs per actor accompany each snapshot,
with the full count to expose truncation. On a failure during Harvest Soul or
observation, `fixture_failure` preserves both actors' connection, life, world-removal,
AI and teleport state, health, position, aura IDs and available boss state before
cleanup resurrects or logs them out. It survives cleanup and resets at the next run.
Native Lich King and Terenas snapshots also record engagement, combat, victim slot,
health and current spell. A forced `IN_PROGRESS` boss state alone does not prove
that the outside anchor actually engaged the native boss; inspect these facts when
comparing control failures with later diagnostic runs.
An empty death list alone cannot rule out a lost actor; use this terminal snapshot
to distinguish a dead actor from one that is disconnected or leaving the world.
None of these diagnostics changes a verdict or makes a failed control acceptable.
Each selected scenario always runs both controls. These probes establish specific
mechanics only; they do not certify an entire Lich King kill, heroic Frostmourne,
Val'kyr rescue or spirit handling. Release acceptance requires passing campaign
receipts for the intended encounter scope. Existing live enablement, adding these
gates or passing their verdict tests does not establish that runtime evidence.

Every normal case and negative control must pass. A missing boss, stalled bot,
absent slimes, insufficient samples, login failure or unproved cleanup fails the
gate. Poison samples more than 200 ms apart cannot certify a crossing. Controls
prove sensitivity to these disabled behaviours, not detection of every possible
raid regression. The scripted leader's ordinary AI is fenced; the measured bot
keeps its stock AI. Valithria uses a holy paladin assigned to the dragon and a
restoration druid reserved for the raid, held at 65% health beyond heal range;
this exercises the stock heal-reach competitor without changing its thresholds.
Fixture health/mana reserves are refilled during observation
(never Valithria's HP, and never the recorded damage counters); these are
mechanic integration checks, not DPS, healing throughput, full raid-clear or
difficulty-parity claims. The initial suite uses 10-player normal difficulty.

The training-only hazard seam supplies the synthetic owner and same-account
members in place of the live guild roster. The real scan, reconciliation,
playerbots movement callbacks and navmesh execute unchanged. Guild roster
discovery and production scheduler integration are outside this gate.
The filter serves only bots whose master is the owner, a game client: their AI
takes a turn every `Playerbots.ReactDelay` (0.1 s). Under a bot master
playerbots waits 1-3 s between turns out of combat (`GetReactDelay`), which no
member of his group meets, so between teleports the Living Poison case holds its
leader as a self-bot (its own master), which playerbots counts as a game client
master; a self-bot's teleport waits for a client's acknowledgement, so the
leader is an ordinary bot while it moves. Under a game client master
playerbots also gives the combat engine `avoid aoe` (`Playerbots.AutoAvoidAoe`),
which runs the hazard exit; the fixture's engines are built under a bot master,
so the case adds it. A Sludge Belcher patrol pulls the leader into combat
about 55 s in, so the crossing under way then is made in the combat engine. The negative control keeps a bot master and neither.

Reports and polled native observations go under `<data>/runs/*-raids-*/`.
`report.json` includes candidate revisions, binary/layout hashes, all selected case
verdicts and shutdown confirmation. The native `OnHeal` hook counts the core's
effective health gain; neither a requested heal nor an action success counts.
`dojo raid status` reports the current token and observations; `dojo raid abort`
requests fixture cleanup. A failed cleanup refuses further scenarios.
