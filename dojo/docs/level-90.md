# The level 90 foundation

What the server needs for characters above level 80, as far as only a running world can show it. The bars, the lines and
their fields are in the docstring of the judge, `realm/found.py`.

| `realm --layout <layout> ...` | What it checks |
|---|---|
| `found` | the six gates below, one stimulus after the other |

| Gate | Stimulus | What it wants |
|---|---|---|
| F4 | `regen` | the mana from Spirit follows the same rule at level 83 as at 84 |
| F6 | `equip` | an item for level 85 is put on at 85 and refused at 80 |
| F7 | `lift` | the follow rule lifts a member from 80 to 85, who keeps gear, talents, guild and place |
| F8 | `regear` | a regear skips a member above 80 and leaves gear and mail as they were |
| F9 | `arena` | a sign-up at 80 and one at 85 land in the same bracket, for 2, 3 and 5 |
| F10 | `charter` | an arena charter can be bought, signed and offered at 85 and not bought at 79 |

**How to read a result.** The run passes only if all six gates pass, every stimulus ended clean with no failure, and the
world stopped. `report.json`, each stimulus's trace and the native logs are in `<data>/runs/*-found-*/`.

## How it runs

`found` runs the stimuli on the OfflineAcceptance build, with the layout under the `brc-foundation-stim` overlay (the
level 90 cap and mod-leeroy on for the synthetic guild; see [the overlays](../README.md#the-overlays)). The world must
be stopped. It switches mod-leeroy off, restores or prepares the synthetic guild's checkpoint, has `provision` fill
mod-leeroy's identity from that guild's rows (and refuses the run unless they name the guild it prepared, and unless
mod-leeroy's follow rule on map 645 and its arena sign-up are on), loads F6's dojo-only item with `load_sql`
(`dojo/sql/found_f6_item.sql`, entry 990085), then boots the world. It runs each stimulus in turn through the native
`dojo found start <stimulus> <token> [item]`, polling `dojo found status` (one `dojo-found {json}` line) to `done`:
`regen`, `equip` (with 990085), `regear`, `arena`, `lift`, `charter`. The regear waits at `ready` while a fake mind
sends one `gear_up` with `"regear": true` through the dojo's own bridge (127.0.0.1 on `ports.leeroy`, never 7878), then
`dojo found finish <token>` lets it record. A failure inside a stimulus is kept and the next one runs; a refused start,
a lost token, a stimulus past 300 s (`dojo found abort`, then up to 60 s for the trial's cleanup and logout before the
world is stopped) or an unproved cleanup stops the run. The lift's after shot waits 15 s past the level change, for the
level-up upkeep playerbots runs on a later AI update (after a far teleport's 2-5 s hold), and its two bodies go back to
the preparation point on map 0 before they log out. The packets the stimuli hand to the core are built in the Lib, field
for field as each handler reads them; a handler that reads past one anyway is caught and noted `packet_parse`, as the
core's own session update does. `found.judge` reads the stimuli's `dojo_found_*` lines and the regear job's events.
mod-leeroy is switched off again after. The native trials refuse unless the cap is 90, the playerbots level reset is off
and mod-leeroy answers to Dojomaster's Dojo Acceptance.
