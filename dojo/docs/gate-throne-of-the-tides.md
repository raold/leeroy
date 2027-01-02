# The gate of the Throne of the Tides

Its judge, its observer, its stimuli and the R8 capture, which is a diagnosis and no gate.

### Throne of the Tides gate: the judge

`realm/tott.py` judges the Throne of the Tides gate from its pre-registered bars, G1-G12 and the checklist C1-C7, the
way `brc.py` judges Blackrock Caverns; the parts both share (the `key=value` line contract, runs, the boot log, and the
load, clears, fight-length, deaths, not-trivial, stimulus and XP bars) live in `realm/gates.py`, and `gates.judge("tott"
| "brc", ...)` picks the dungeon. `judge(set_82, set_80, stimuli, boot, ids, counts)` reads mod-leeroy's
`tott_encounter`, `tott_enslave` and `tott_enslave_end` lines and the observer's `dojo_tott_fight`,
`dojo_tott_neptulon`, `dojo_tott_mech`, `dojo_tott_enslave`, `dojo_tott_flat`, `dojo_tott_regen` and `dojo_tott_stim`
lines, whose fields the module's docstring fixes. A clear is the instance's own four boss states done (the mech line's
`done_mask`), never dungeon-clear's `bossesKilled`, which counts objectives. G1's `counts` are the installed rows' sizes
the dry run printed; without them G1 is `no data`. Ozumat has his own floor (no kill under 110 s: his first phase is
fixed at 96 s), and G12 names O2 once three set A kills miss it. C1 reads every run: door 1's samples begin with the
first invaders, before the first boss, so a run without one is unread. C2 and C3 read the runs that got there (rule E,
see Blackrock Caverns' judge): a run that ended before the defense system was used or before the fourth sentry died is
left out and named, at least nine of set A's ten have to be left, and one that tells of that point or of anything behind
it (`COURSE` and `TOLD`: the event's progress and next steps, a sentry, a door, a later boss, his spells and his
victims, a mob's entry, the deaths of four sentries; and dungeon-clear's record: the mobs that it names, by `MET` too,
and, by `STEPS_DONE`, its `bossesKilled`, which is 5 once the defense system is used and 9 once the sentries are dead)
did get there and is unread. A run closed before the corruptions' 120 s reading after door 4 opened got there without a
reading and still makes C3 `no data`. C3 also takes S4's restart line, or its prep's when door 4 stayed shut. A failed
prep ends its stimulus run with an error; its line fails C3 in the sets all the same, as any failing line of the build
does (below, "The dungeon gates' sets"). G7's bars over every kill, G12 and C4 need their kills in nine runs too, and C5
needs nine that engaged Ghur'sha. A run whose lines a bar needs are unusable is unread the same way (G7 and G12 need the
fight lines, which carry every kill-pull reading), and a known fail beats `no data`: a count the unread runs could not
rescue, a read run failing an every-run bar, or one part failing while another has no data fails the bar; the median
bars (G4-G6) stay `no data`. In every dungeon's judge a pull whose end line is lost, or that was still open as the run
closed, may hold one more wipe or kill of its boss than the lines tell. So G5 passes neither its deaths nor its wipes
when such a run could still fail them, and names the count (`with a pull whose end is lost`); what the lines do tell
still fails it. The counts of casts, the members charmed as Ghur'sha ended, the Enslave lines and the stimuli's
`left_over`, `forced`, `missed`, `member`, `gained5` and `paying_kills` are read on their own: one that cannot be read
takes a pass away and hides no fail that other lines show, but a run's Enslaves are read only up to its first bad
Enslave line. A run's `done_mask` must name exactly the bosses with done lines, and Ozumat needs a fight line for each
engage. Ghur'sha's kill pull needs as many of his script's `tott_agony_interrupted` lines as the mech line's
`agony_interrupts`, or G7 has no reading for the run, and an Enslave may run past 20 s by Ghur'sha's update interval
when it ended, at most 500 ms (his script ends it at that update). A bar that passes on zero hits or heals (Geyser, Dark
Fissure, Absorb Magic) needs the cast to have begun: a clean kill with none begun is no success and no miss, and one
whose casts can't be read leaves the bar without data. C5 likewise needs a run that reached Ghur'sha and a member
charmed as he ended. The 20 s bar needs an Enslave the observer timed in at least one run, and names each run whose
lines tell of one it never timed: no data, never a pass. The count behind a bar that wants a 0 must also be shown to
count (rule H, registered 2026-12-24), or its pass is `no data`; a fail stays one. `geyser_hits`, `fissure_streak_s_max`
and `absorb_heal_pct` (G7) and `stall_samples` (C2) have to be above 0 once in the build: in a line of either set, or in
a mech line of a stimulus's instance. A run needs two seconds of `before_ulthok_samples` (C2) and a corruption seen
before door 4 opened (C3), or it is unread there; so is a phase 3 of 0 ms with dealers in it (G12) and a longest Enslave
of 0 ms beside any Enslave line (G7). Where dungeon-clear's own record says that a run ended in a stall (`stallAtEnd`),
`stall_samples` has to have one too, or C2 has no data, as it has none beside a record without that field. G5 passes
only if each run's lines agree (`gates.ends`): the script's wipe lines with the observer's fight lines per boss, the
engages with the ends, the members missing at a kill with its deaths, and the deaths that an event inside a pull tells
of with those at its end. So in every dungeon's judge a pull without its end takes G5's pass even where it could not
decide the bar, and a run that ended on a boss isn't left out of his bars. Every counted Enslave must also be broken by
damage, in every run, killed or not: the member at half health and free before the 20 s timer. Not counted, but listed
by run with the reason: a member taken at half health or less (Ghur'sha lets go of it at once), fewer than two living
free non-healers at any point, and an Enslave that ended because the member died or left, he died, or the fight or the
run ended. A Ghur'sha kill without one counted Enslave has no reading. An unbroken one is named with its cause, which
changes no verdict: `level` when the free non-healers had the member as their target in at least 90% of the looks (one a
second, from the third second on), `R8` under that, and `too short to tell` from fewer than three looks. One that ended
as `charm_gone` fails even without the observer's line, which may lack there, so the number of free non-healers is then
unknown (the strict reading). An Enslave still open at Ghur'sha's wipe or done line lost its end line, which his script
writes first: the run has no Enslave reading then, but an unbroken one before that line still fails, and what comes
after it is not read. Ozumat's end readings come from the last second before his beaten blow, which strips Tidal Surge 3
s before his done. G12 reads no reach in a kill with no damage dealer left, but still its phase 3 time. S3 is one quick
kill of each boss within 5 s of its pull (Ozumat's: of phase 3); a slower kill reads nothing. Its Ozumat kill also
proves that he and his sappers do not heal themselves, as a creature out of combat does (a third of its health every 2
s): each is halved and read 3 s later, and health that went up fails G9. G10 judges `gained5` alone, a member's share of
each kill as if five members were alive (`Tjs::Gained5`, from the rate the core shows just before each payment), and
only of members that missed no paid kill (rule D): the core pays the living more while one is dead, so what each was
paid is printed, never judged. It prints how many of the run's paid kills each member left out has missed, and with
nobody left it is `no data`. Its lines have to name five different members, 1-5: a missing line, or one that names none,
is `no data`, unless another member fails. G8 prints how often S2's pull was forced, which is no bar. It fails closed
the same way, and C6 (Tidal Surge's flat amounts) and C7 (Ozumat's reach) are reported, not judged.

### Throne of the Tides gate: the observer

mod-dojo's `src/Lib/DojoTott.{h,cpp}` writes the judge's ToT lines: one formatter per line kind, and a run
(`Dojo::Tott::Run`, with native tests) on the pull tracker and boss watch it shares with Blackrock Caverns
(`src/Lib/DojoDungeon.h`). The shared fixture `modules/mod-dojo/tests/fixtures/tott_lines.jsonl` holds one case per
line kind: the native tests format each case byte for byte, and `dojo/tests/test_tott_lines_golden.py` reads each line
back through the judge's parsers, with the mech fields in `MECH_FIELDS` order. `src/Runtime/DojoTottObserver.cpp`
(training builds with offline acceptance, registered with raid acceptance's scripts, since ToT's scripts are
mod-leeroy's) writes them to `Server.log` under `module.dojo`. As the Blackrock Caverns observer does, it opens a run
for each map 643 instance on the first player entering, with `dojo_tott_open instance=<id>`, and closes it with the
mech line on the last player leaving (out of the world counts as gone) or the map unloading (with a warning); a party
back in a closed instance opens another run, with another open line under the same instance id. As there, the boss watch
starts from the states at that entry, here with the event progress (past the defense system's use at the entry, that use
is not this run's), and a pull's engage is read up to a second late. The two lines bound a
run's span as `dojo_brc_pool` and `dojo_brc_mech` bound BRC's: `runs.spans` cuts either dungeon's spans by its
(open, close) tags and `runs.pair` pairs them with dungeon-clear's records (`realm sets`, below, under ToT's table
`sets.TOTT`). An instance whose spans are each whole (the party left the map and came back: a full-party release, a
recall) is named `split: the party left the map and came back (N spans)` (`runs.SPLIT`, every dungeon) and, as any
record without its one span, gets no lines.

Each second, on the instance's own map update, it reads the four encounter states and a sample: the event progress
(instance data 4), doors 1 and 4, each living boss's health, whether Erunak has turned friendly, Neptulon's health,
whether Ozumat is attackable (alive and selectable) and his combat reach, whether every living player has Tidal Surge
(and who lacks it),
the living players, the living damage dealers, the charmed players, the living free non-healers with each one's attack
target, whether any dungeon-clear bot is stalled, and the living Unstable Corruptions
(spawns the instance script despawns and respawns under the same spawn id). The hooks add Waterspout Shield's casts,
Shock Blast's kicks (the school lockout tells a kick from the cast's other ends, as for Corla), Unrelenting Agony's
kicks as Ghur'sha's script counts them, Geyser Eruption's and Dark Fissure's (76085) hits on players (before absorbs),
Absorb Magic's heals on Ghur'sha as cast, each of those three's casts as it begins, players' and their pets' damage to
Ozumat, Erunak's hold (76616) with his health as it ends, Enslave and
Tidal Surge as auras, Ghur'sha's update interval, deaths (the sappers', the sentries', Ghur'sha's and Neptulon's),
the players' deaths and raises, every hit on Ozumat (for his beaten blow as it lands), and
kill XP for the xp stimulus. Unrelenting Agony is an instant self-aura that no kick cancels: his script ends it on the
hit of any spell with an interrupt effect while it runs and logs `tott_agony_interrupted`, and an instant spell's hits
come before its cast hook, so a landed hit (not missed or immune) in the tick his Agony ended is that kick; the judge
checks the count against the script's lines. A spell that makes its caster cast 32747 Interrupt (Hammer of Justice,
Silencing Shot, Maim and Feral Charge's bear form) ends his Agony too, even when the spell itself missed, so both the
script and the observer count it as a kick (accepted, PM 2026-12-21). Two rare cases make the counts differ, and that
run's G7 then has no reading, never a pass: a pet's interrupt (a Felhunter's Spell Lock) on the Absorb Magic cast
Ghur'sha starts in the map update his Agony ends, which the observer counts and the script does not; and Agony's own 10
s expiry while his script still holds it running (its end event held over 4 s, as at a wipe), after which the script
counts the next interrupt hit and the observer does not. A tick handles the boss events before it reads the sample, so a
boss's done second is not one of its pull's samples. Ozumat's end readings (`neptulon_alive`, `surge_all`, `p3_dealers`,
`p3_dealers_hit` and the Neptulon line's lowest health) come from the last second before his beaten blow (the first
sample that finds him alive at 1 HP), which strips Tidal Surge from every player three seconds before his done; without
a blow seen, from the last second before his done. Every hook returns at once off map 643. Its ids are in
`Dojo::Tott::Id` in the Lib, and `dojo/tests/test_tott_ids.py` checks the copy against mod-leeroy's scripts,
`LeeroyTottPolicy.h`, patch 0094 and the judge; it also checks that each creature and door the observer reads by
instance data is registered under that data in `Instance.cpp`, and that the instance's encounter names are the judge's.

The bosses' own counters come from their kill pull: each starts afresh at the boss's engage and is kept at its kill, so
a wiped pull adds nothing. They are `nazjar_shields`, `geyser_casts`, `geyser_hits` and `shock_interrupts` (Naz'jar),
`fissure_casts` and `fissure_streak_s_max` (Ulthok: each fissure ticks as its own caster, and a player's streak is the
larger of two
readings, each a run of hits within 1.5 s of the one before: one fissure's ticks on him, and the whole seconds his hits
from any fissure span, plus the first. A player who steps from one fissure into the next keeps his streak, and a second
spent in two overlapping fissures counts once, whatever the offset between their ticks), `erunak_release_pct` (his
health, rounded to nearest, as his hold ends), `erunak_friendly`, `absorb_casts`, `absorb_heal_pct` and
`agony_interrupts` (Ghur'sha), and `neptulon_alive`, `surge_all`, `sappers_killed`, `p3_ms`, `p3_dealers`,
`p3_dealers_hit` and `ozumat_reach` (Ozumat; the Neptulon line, after each of his fight lines, carries the pull's lowest
Neptulon health, rounded down, 0 if he died). `p3_ms` runs from the second before Ozumat is first seen attackable to the
first second his beaten blow is seen (to his done if none is): it errs long, by under two seconds, so a phase 3 over 90
s never reads under it; the three seconds after the blow are his outro. His script caps every hit after the blow to
nothing, so `p3_dealers_hit` stops at the blow too. The rest cover the whole run: `enslave_ms_max` and
`enslave_update_ms` (the longest Enslave, and Ghur'sha's update interval it ended in: his script ends it at his first
update 20 s in; one still on at close ends then, with 0), door 1 sampled outside Ulthok's fights, the defense system and
Ulthok's summon (transitions after the first reading only, timed from the second before the use was seen, so it errs
long) and the stalls between them (one already on when the use is seen counts), door 4 timed from the fourth sentry's
death (opened only if it was seen shut at the sample before), the corruptions read at the first samples 65 s and 120 s
after door 4 opened (`corruptions_read` once both are taken), the players charmed at the last second before each of
Ghur'sha's ends (`charmed_at_end`), and the longest a player stayed charmed after his kill or wipe, read long: from his
death (a wipe: the second before it was seen) to the first second the player is seen free, or to the run's close if
never. Three more say what a 0 among these rests on, which the judge wants shown (C2, C3):
`before_ulthok_samples`, the seconds between the defense system's use and Ulthok in which a bot running dungeon-clear
had its stall reason read (for `stalls_before_ulthok`), `stall_samples`, the seconds of the whole run in which that
reading found a stall anywhere, so that it can find one at all, and `corruptions_before_max`, the most corruptions
alive at one look before door 4 was seen open (for the readings after it; not the last look, since the party can kill
them all just before the fourth sentry falls).

At an Ozumat kill it writes one
`dojo_tott_surge pull= lacking= player= spirit= died_ms= raised_ms= renewed_ms= blow_ms=` line for each
member who was alive without Tidal Surge at the last reading before his beaten blow: whom `surge_all=0` stands on. A
death takes the surge off, and the script gives it back up to 500 ms after a raise, so a reading can fall between the
two. `died_ms` and `raised_ms` say how long before that reading the member last died in this pull and was raised after
it, `renewed_ms` and `blow_ms` how long after it the surge came back and the blow landed (timed as it lands, in this
line only). Each is `na` when it was not seen; a 0 is the reading's own world update. `lacking` is how many such lines
the kill has, so that a lost one shows. `spirit=1` is a priest in Spirit of Redemption: dead, though the core has them
alive for its time, with no raise to see.

A kill with `surge_all=0` fails G7, but for one case (PM, 2026-12-25 and 12-31): the surge was missing only as after a
raise. Then the kill is neither a miss nor a reading, G7 has no data, and a person reads the kill; Neptulon and the
sappers are judged in it as in any other. The kill's own lines have to show all of this, or the fail stays:

- as many whole lines as their `lacking` says, one a member, and no other line of the run damaged, nor any count of its
  mech line;
- without those with `spirit=1`, who are excused as they are, at most one member;
- who died in this pull and was raised before the reading (`died_ms` and `raised_ms` read): no longer before it than
  the pull lasted, and with a death at the kill's own end line;
- whose surge came back, or whom the blow found, within 500 ms of the reading (`renewed_ms` or `blow_ms`), the script's
  renewal;
- and with `raised_ms` plus the smaller of the two at most 750 ms: that renewal and 250 ms for a step of the server's.

A kill with `surge_all=1` and any `dojo_tott_surge` line, also one that lost its front, contradicts itself, for both
come from the same reading: G7 has no data then either.

Beside the script's own Enslave lines it writes one `dojo_tott_enslave` line as the aura goes: the fewest living free
non-healers there were, and how often one of them had the member as its attack target. Every boss pull also ends in one
`dojo_tott_end` line (kill, wipe, reset, lost or unknown, its time, the boss's last health while it fought and the
members alive), for reading a lost pull. The stimuli's gates ask for one of each pull that a stimulus makes; every
other bar reads it only as a trace of how far a run got.

`dojo_tott_trash instance= event= entry= spawn= ms=` says which of the dungeon's own mobs fought the party, and when
(`ms` into the run), so that a short try at a boss shows whether a patrol was in it. No bar counts it, but the judge
reads it as a trace: a fight with a Tainted Sentry, Ghur'sha or Erunak shows that the run got past the defense system,
and four sentries' deaths that it got to door 4. The events:

- `join`: the mob starts on a player or a player's pet. One that starts on somebody else joins at the first reading,
  one a second, that finds it fighting the party.
- `died`: it died in that fight.
- `left`: it no longer fights the party, but didn't die in the fight: it evaded, despawned, or the party got away. Read
  once a second, so it comes up to a second and one world update late.

A mob that is already fighting gives no second `join`; one that left and comes back begins another fight, with another
`join`. A fight still on as the run closes has no last line. A spell on its way begins no fight before it hits. Bosses
get the line too: a boss's `join` is his engage on the same clock, which the script's own engage line doesn't give
(Erunak's for Ghur'sha's fight). Summoned mobs give no line. Ulthok and Ozumat are summoned and give none.

Seven more lines say what Ozumat's fight did to the party, in a lost pull as in a won one, and one what is left of the
hall before Ghur'sha. No judge reads what they say, and they have hooks of their own (`DojoTottWatch.cpp`). But that one
stands there tells that the run got to Ozumat, or to Ghur'sha, so no late bar leaves that run out. Each begins
`instance= pull=`; `ms` is into the pull, which begins and ends with the reading, one a second, that finds it on or over.

- `dojo_tott_hurt phase= player= from= spell= hits= damage= hit_max=`, as the pull ends: what one member took from one
  source in one phase (2 from Ozumat's arrival, 3 once he can be attacked). `from` is the attacker's creature entry, 0
  for a player or nobody. `spell=0` is melee, `na` damage the core named no spell for. `damage` is the health it cost,
  so a killing blow counts up to the health left; `hit_max` is the hardest hit in full.
- `dojo_tott_dealt phase= player= to= hits= damage= hit_max=`, as the pull ends: the same for what a member, pets and
  totems included, dealt to one kind of creature, by its entry.
- `dojo_tott_pace player= s= moving= idle=`, as the pull ends: of the `s` readings, one a second, that found that member
  alive in phase 2, those on the move and those after an idle second, in which they neither swung nor cast nor waited
  for the global cooldown or, at a target in reach, for their next swing. A tick of an earlier spell, a proc and a
  pet's swing count as nothing done, and so does a hunter's time between two auto shots. Phase 2 has some 12 s with no
  Sapper to hit (before they come, and after the last one dies), and they count too. So do a priest's as the Spirit of
  Redemption, and those of a player whose far teleport is still open.
- `dojo_tott_death phase= player= ms=`: that member died, as it comes. One who was raised can die again. A priest
  gets it with the blow, not as their Spirit of Redemption ends.
- `dojo_tott_sapper sapper= event= pct= ms=`: a Faceless Sapper `died`, as it comes; or a living one's health, `alive`,
  every 10 s and as the pull ends.
- `dojo_tott_beast beast= event= after= alive= ms=`: a Blight Beast `comes`, `turns` to somebody else, `died`, or is
  `gone` without dying. `after` is the player it is after, `pet` a member's pet, totem or guardian, `npc` any other
  creature, `na` nobody; `alive` the Beasts alive then. Those that go with a wipe give no line. A kill despawns them 3 s
  before the pull is over, so each living one is `gone` then.
- `dojo_tott_puddle player= s=`, as the pull ends: the readings, one a second, that found that member in a phase 2
  Blight of Ozumat, by a hit at most 0.6 s old. A Blight hits every half second, and what it leaves stays 6 s on whoever
  walks out, so the aura alone wouldn't tell.
- `dojo_tott_hall alive= dead= absent= living=`, as Ghur'sha's pull begins: the hall's ten mobs before him, with the
  living ones' spawn ids. `dead` counts those seen to die since the map was made and not alive again; their bodies are
  gone minutes later. All others are `absent`: not in the world, or a body nobody saw die. So the hall is cleared only
  with `dead=10 absent=0`.

### Throne of the Tides gate: the stimuli

`realm --layout <layout> tott-stim` runs the gate's in-world stimuli S1-S4 and S6 (G8, G9, G11 and C3's S4 half) with
the Blackrock Caverns stimuli's rules, above: the OfflineAcceptance build, mod-leeroy off (its Throne of the Tides
scripts are registered whatever `Leeroy.Enable` says), the same refusals, the human fixture (alone, except S6's four
playerbots from the synthetic RNDBOTDOJO account), and the live realm
asked for 0 players before each boot. Both share one runner, `realm/stim.py`, which takes a dungeon's table
(`brc_stim.DUNGEON`, `tott_stim.DUNGEON`): its native command, its boots in order, its gates and its judge. Throne of
the Tides needs three boots, because a normal dungeon keeps one saved instance a character and S2 and S4 each restart
into their own:

- `before-restarts/`: `wipe` (S1), `quickkill` for each of `nazjar`, `ulthok`, `ghursha` and `ozumat` (S3), then
  `restart-prep`, which leaves the fixture saved where the defense system is used and Ulthok not yet summoned;
- `defense-restart/`: `restart <instance>` into that instance (S2), then `sentries-prep`, which leaves him saved in
  another with the four sentries dead;
- `sentries-restart/`: `sentries <instance>`, door 4 and the corruptions after the restart (S4), then `elevator` (S6),
  last because its party and the fixture's PlayerbotMgr carry the most new cleanup: a failure there costs no other
  stimulus. Its report says what each member was doing at the trigger (`party_at_trigger`) and once the leader is up
  (`party_leader_up`): health, mana, sitting, a bot AI that waits 5 s or longer, and its last action. No bar reads it.

Each goes through the native `dojo tott start <stimulus> <token> [boss | instance]` and `dojo tott status` (one
`dojo-tott {json}` line, the BRC fields). A prep that failed is never restarted into, and the run stops there with the
gates its lines allow. When the thing a stimulus tests goes wrong, it writes the failing line; only a fault of its own
setup ends without one: S1's second attempt does not start or last, or Neptulon never offers his gossip again; Ulthok
is gone before S2's pull; the fixture dies before S2's or S3's pull is read, `fixture_died by=<entry> spell=<id>
at_ms=<ms>` with its killer, the last blow's spell (0 for a swing) and the stimulus's own clock, unless Ulthok or one he
summoned killed him in S2, whose line then reads `engaged=1`, for that fight had begun; door 4 stays shut on the fourth
sentry in S4's prep, whose line C3 reads in this run's own report only (the sets don't, see above); S6's elevator
leaves the leader below. S1 also reads whether the wiped attempt's Ozumat is still alive as the second one starts
(`left_over`): his phase 2 then reads nothing. A stimulus has 480 s (S1 reaches Ozumat's phase 2 twice, 96 s into each
pull) before `dojo tott abort`. `tott.stimulus_gates` judges the lines; the run passes only if G8, G9, G11 and C3-S4
pass, every stimulus ended clean with no failure, and the world stopped. G10 is S5's clear at level 81 in the sets
(`tott.xp_lines`). Reports go under `<data>/runs/*-tott-stim-*/`.

A creature the stimulus loads (`Map::LoadGrid`) runs its `JustRespawned`, hence its `Reset`, at its first `Update`:
in the first full pass of its dungeon map after the load, near a player or not. A dungeon map gets a full pass only in
`MapMgr::Update`'s step 2, every third world tick. Neptulon's `Reset` sets his encounter back to NOT_STARTED, so each of
his gossips (S1's two, S3's Ozumat) waits 2 s and 3 world ticks from the tick he was loaded or seen back
(`GossipSettled`). From his start to the stimulus's own wipe or kill (his beaten blow, for S3's Ozumat), an encounter
out of IN_PROGRESS with the fixture alive fails at once as `neptulon_reset_after_start`, with
`ozumat_state_after_start` naming the state it fell to, `start_undone_phase` the phase that saw it, and
`start_undone_ms` the time since his start. On 2026-12-23 the wipe stimulus (S1), in the stim run on the S3 build,
gossiped in the tick before that pass: started, set back 11 ms later, and no phase 2 (`phase2_not_reached` after
110 s). It cannot happen live: a player's approach loads his grid and runs his first update long before any gossip.

The other starts the stimuli make on a freshly loaded grid, and why each is safe without the wait:

| Start | What a late first `Reset` does | Why it is safe |
|---|---|---|
| Naz'jar's pull (S3) | `BossAI::_Reset` returns at once for an engaged boss; her own `Reset` tail still runs | it sets no boss state back |
| Naz'jar's kill in S2's prep and S3 Ulthok's prep | `BossAI::_Reset` returns at once for a dead boss | nothing of hers runs |
| Erunak's pull and blow (S3 Ghur'sha) | his `Reset` sets no boss state, but clears the release his blow set (`_releasePending`) | the visibility notify delay puts his first full pass before a proximity pull, and the forced pull is at 3 s (5/5 runs released in 11-22 ms); with no release after 5 s and 3 world ticks, `erunak_release_lost` only when the tick shows that cause (Ghur'sha still unselectable, Erunak alive and not evading, the blow at his floor), else `ghursha_not_released`; a dead fixture fails at once as `fixture_died` |
| Blackrock Caverns' bosses (`brc_stim`) | the same `BossAI::_Reset` guard; derived tails still run (Romogg's area index, Karsh's armor, Beauty's puppies and Obsidius's shadows at `JustRespawned`) | none sets a boss state back. `BOSS_RESET` is **not** in `brc_stim`'s core pins (its registration is untouched): a ToT run refusing on it is the canary, and BRC's own pins belong to its fight-from stimuli |

`tott_stim.BOSS_RESET` pins `BossAI::_Reset`'s opening (ScriptedCreature.cpp:648-656 at 020e207d), so a core move
that drops either guard refuses the ToT run. A text pin cannot say what `Creature::IsEngaged()` means; that stays a
limit.

### Throne of the Tides: the R8 capture (diagnostic, no gate)

`realm --layout <layout> tott-diag ghursha` records why no bot attacked the member Ghur'sha holds under Enslave (R8,
patch 0094) in the sets. It is diagnostic only: no gate and no verdict on the dungeon, and the registered stimuli
and judge stay byte-identical (`test_tott_diag.py` pins their files). `tott-diag ghursha nazjar` also records Lady
Naz'jar's fight (below), both cases in one boot. It runs through the stimuli's shared runner (`tott_diag.dungeon`:
one boot, one session per case; `tott_diag.DUNGEON` is Ghur'sha's alone) with their refusals, under its own rules
overlay `tott-r8-trace`:
dungeon-gate's keys plus the playerbots engine trace, `Logger.playerbots = "5,Playerbots"` (every action each bot
tries each tick, at debug, to Playerbots.log only) and `Playerbots.LogInGroupOnly = 0`. `realm/trace.py` holds the
one refusal, and `world.start` applies it after preflight for every runner that boots a world: none boots with that
overlay named or either key set unless its caller opts in (`trace_ok`), and only the capture's runner does, for its
own boots and for the fixture checkpoint's boot when none is saved yet (`offline.prepare_fixture`). It refuses a
traced `Dungeon` that carries a gate, and `tott_diag.dungeon` builds the only traced ones. The stimuli's shared runner,
the sets (`tott.sh`, the BRC and TJS chains) and the foundation's stimuli also refuse it early, before they touch the
world. The check fails closed: a missing `worldserver.conf` or `modules/playerbots.conf`,
a logger level it cannot read, or a `LogInGroupOnly` that is not one of the core's true spellings (`1`, `y`, `on`,
`yes`, `true`, any case) is refused. So a capture's configuration never reaches a gate's measurements. After a
capture, name `dungeon-gate` again and `provision --configs-only` before the next gate run.
The capture's runner also refuses, before the world, a realm where mod-leeroy may be on (`tott_diag.leeroy_refusal`):
a missing `modules/mod_leeroy.conf`, or a `Leeroy.Enable` other than one of the core's false spellings (`0`, `n`, `off`,
`no`, `false`, any case). It defaults to on, and its group rez (GroupRezJob) releases dead bots, which would end a case.
A `Leeroy.Enable` set twice is refused too: the core keeps a key's first value in a file, the check's parser its last.

The native `dojo tottdiag start ghursha <token>` puts four level-80 playerbots from RNDBOTDOJO (a prot paladin, a holy
priest, a fire mage, a combat rogue) under the human fixture, S6's way, in a fresh normal instance. The fixture is a
GM for the fight (SetGameMaster's flag on its player session: never an Enslave pick, never attacked; no faction,
visibility or security change) and stands beside the party. The bots pull Erunak (forced on the tank after 3 s),
S3's blow with the tank as attacker lets Ghur'sha go, and from then on:

- each tick, first, the end of a hold is read: on the first tick the capture sees the member free (Ghur'sha freed it
  in the map update that just ran), before the hold heals anyone, it writes one `dojo_tott_r8_release` line (the
  hold's length by the capture's own per-tick clock, the member's health and maximum health then, and who last took
  it from above half to half or less, with that one's role) and one `dojo_tott_r8_damage` line per source of damage
  on it during the hold (a pet's or totem's hit counts as its owner's; a hit of 0 counts for none). A hold still open
  at the end is written with `cut=1`. The
  damage comes from a unit hook that is inert unless the capture is watching a member of its own party, in its own
  instance, under 76207 or just freed from it;
- a freed member is then left alone for 15 s and gets one `dojo_tott_r8_after` line, at its death or when they are
  over: alive or not, its lowest health, what it lost and how much of that was the party's doing. Ghur'sha's death,
  another Enslave on it or the capture's end cuts the reading short;
- the hold keeps every living member not under Enslave whole each tick by setting its health (no spell, heal, threat
  or combat event); the member under Enslave is never touched, so the bots' damage on it is the reading, and a freed
  one is not healed in its 15 s, or nobody could die of what the party still does to it;
- every 200 ms the sampler writes one `dojo_tott_r8_party` line and one `dojo_tott_r8` line per bot (its current
  target, its victim, R8's `TottForcedTarget`, `TottEngaged` on Ghur'sha, whether the enslaved member is a valid
  enemy for it, and R8's own reasons to refuse it: within 60 yd, in line of sight, selectable) through the playerbots
  logger, in order with the engine's trace; a `dojo_tott_r8_roster` line maps each bot's guid to its role. Ids, roles
  and codes only. The sampler only reads.

It ends at Ghur'sha's death or reset, three closed Enslave windows (about 10, 40 and 70 s after his release) or 120 s,
the last two only once a freed member's 15 s are over, then cleans up as S6 does, removing 76213 beside 76207. The
fixture stops being a GM once home on map 0, and a fixture still a GM when it logs in again fails the run
(`fixture_gm_left`). `tott_diag.readings` reads the retained Playerbots.log and Server.log by the readings re-registered
after review r1 and ruled after review r2, before any run. Each whole release line is checked against the next
`tott_enslave_end` of mod-leeroy's for the same member, within 1 s, or the window reads `error: cross-check`; end lines
nothing pairs (a resisted Enslave logs one at once) are listed as `unseen_holds`. A hold the capture cuts short
(`cut=1`) lists its later end line there too: that is no resisted Enslave. A window is full when his clock reached 20 s,
and it broke when it ended early with the member alive at 50% or less. Per window: `error: no release`, `inconclusive:
unsampled` (a hold shorter than one sample: its release line and no samples), `inconclusive: cut` (cut by the capture's
end, or ended early without a break), `inconclusive: died` (the member died before the hold ended), `inconclusive:
party` (fewer than two free non-healers; these four are left out of the overall reading), `H1` (a full window in which
every free non-healer alternates `tott attack forced target` and `drop target` at least three times), `R8 works` (a
break after R8's attack, with the tank's and damage dealers' damage in the window at least half the member's maximum
health; which hit crossed half decides nothing), `inconclusive: healer` or `inconclusive: other damage` (a break short
of that, named by the largest other source of damage: the priest, or anyone else), `inconclusive: level` (R8 holds its
target but the window runs full), `H4`/`H3`/`H2` (R8 never attacks: never engaged, never a valid enemy, or forced but
never triggered), `R8 refuses the target` (forced stays 0 in every engaged and hostile sample, with the sampled reasons
counted) or `unexplained`. Each window also keeps R8's failed results, the multipliers that made its attack useless, the
healer's samples on the enslaved member and the damage by source. Overall: the first error, else the reading every
decisive window agrees on, `mixed`, or `inconclusive` (one re-run). A missing Playerbots.log, no samples or a malformed
line is an error and fails the run, never a reading. What became of the freed members changes no reading; it is the
capture's own verdict (`accepted`). A member who died within 15 s of its release with any damage by the party in that
time, or was already dead as its release was read with any by the party in the hold (printed as its own case: it was not
freed at all), means the capture is not accepted. So does a free bot, the healer included, whose current target or
victim is the freed member in any sample after the bot's second AI tick since the release, up to that member's own line.
There is no verdict while a whole release lacks its line, when none was read for its 15 s or to a death, or when a
living free bot was never read after its second tick. Every free bot is due from the release on unless its last sample
was dead, so one the samples lose leaves no verdict either. A capture runs clean only when it is accepted: one without a
verdict, for any of these reasons or because it has no release line at all, does not. Reports and `readings.json` go
under `<data>/runs/*-tottdiag-stim-*/`.

#### Lady Naz'jar's case

`dojo tottdiag start nazjar <token>` (its readings registered before any run, corrected before any data) puts the
same four, at level 80, 25 yd from her spawn along its facing, just outside her aggro of about 22 yd. If she has
not engaged after 3 s and 5 world ticks the capture forces her onto the tank, and it gives up after 10 s and 10 ticks
(after a long tick her dungeon's next full update can come on the 4th world tick: the 5th is one spare).
When she is first seen engaged, every bot's health and power are set full once, directly. The `nz_pull` line records
whether she engaged first (`early=1`, which the report names as "pulled early") and the nearest living bot's distance
(`yd=na` with none alive). The capture holds no one: it records the fight as the bots play it, through two Waterspout
shields (75683, at 60% and 30%), each with its three adds. Every tick, in order, it writes:

- the spell hooks' lines, in their order: her raises (`shield_raise wave=`, her shield cast begun, where her script
  restarts its add counter), and Shock Blast's (76008): cast, completed (each with its victim), every cancel
  (`shock_cut kick=1` when the cast's own school is locked, a kick; else `kick=0`), and kicked, naming the party member
  whose interrupt landed on her (`by=0` when nothing names one);
- `shock_failed` for a cast whose bar emptied with neither its cast nor its cancel hook: its check failed at completion
  (its victim dead or out of range), which fires no hook;
- her adds, tracked by guid once seen: each death (`add_died`) or despawn (`add_despawned`, an add gone while alive, as
  her evade leaves them), with its own wave;
- each shield's `shield_up` and `shield_down`. The down line carries the core's removal mode (`expire`, `default`,
  `cancel`, `death` and so on, from an aura-remove hook), the adds still alive after this tick's, and those of the
  shield's own wave (`wave_alive`, report-only);
- each party member's death, with her health as last seen.

The aura and spell hooks are inert outside the capture's open Naz'jar watch in its own instance. Every 200 ms the
sampler writes one `nz_boss` line (her cast bar: her generic slot, else her channel), one `nz_party` line per member
(health, power, alive), one `nz_add` line per add of hers still alive (its health, its victim, how many living members
have it as their victim) and #728's bot line per bot. It ends at the wipe, her kill (her boss state DONE), her reset or
420 s after the pull (the whole trial is capped at 600 s; the runner allows 720 s). Her evade despawns her (dynamic
respawn: her one spawn is in the default spawn group), so her absence after the pull is her reset, never a missing
boss. A dead bot never releases mid-fight: its master, the fixture, is a real player in the same dungeon.

`tott_diag.nazjar_readings` reads each shield from her raise to its down line, in log order, by its removal mode:

- `timer`: removed by `expire` with adds alive. `expire` with no adds alive is still `timer`, marked `tie=1` (the last
  add died on the tick the shield lapsed);
- `inconclusive: superseded`: removed by `cancel` with her next wave's raise in the same update (its ms, before the down
  line): her next shield's raise interrupting this one's channel (a health threshold crossed while it held). Counted
  apart, never an error;
- `inconclusive: moved`: removed by `cancel` with no such raise. The shield's channel breaks on any move of hers
  (ChannelInterruptFlags 8: a knockback, a script's move). Counted apart (`moved`), never an error;
- `inconclusive: cut`: still up at the end, or removed otherwise at the wipe or her reset, within 1 s of the end or
  with no sample of hers after it (her evade's default removal, its adds despawned). A deadline is not the fight's end;
- `handled`: removed by `default` after three add deaths since her raise, of any wave, as her script counts them; each
  death's wave is reported. Deaths are counted by log position, so an old wave's add that died in the update that
  raised her shield (logged after the raise line) counts toward the new shield. That only loosens the error guard:
  `default` itself still needs her script's third death;
- `error: shield`: any other removal. A held time of 59 s or more cross-checks the mode, and a disagreement is this
  error, with its cause named.

A timer shield is read further: `inconclusive: party` with no living non-healer in its samples, `inconclusive: no dps
samples` with no damage dealer in them, `inconclusive: level` when the living non-healers had an add as their current
target in at least half the samples, else a targeting reading, from the damage dealers:

- `drop target` when one alternates three times or more;
- `R8 named no add` when R8 named no add in at least half their samples;
- else `R8 lost to another action`, with their competing actions counted.

Then Shock Blast: casts, kicks by whom, completions, other cuts, failures, and `kicks` when at least two completed on
the tank in a row before its death. Each cast is read by its state at the death: completed on the tank by then adds to
the run; resolved by then any other way (a kick, a cut, a failure, a completion on another victim) resets it; still in
flight then neither, and is reported as `open_at_death` with its cast ms; one begun after the death is not read. Then
the healer's mana at each shield and at the first death (from the last sample strictly before it with the healer
alive; `mana` at 10% or less), and the outcome.

These are errors, in this order, before the shields' own: a missing pull or end line; a roster other than one tank, one
healer and two damage dealers; a shield sample no shield line covers, or a raise, shield or add line out of order (a
silent hook); cast lines that disagree (an outcome with no cast open, a cast before the last one's outcome, a kick's
cut without its kicker or the reverse, or her cast bar showing Shock Blast outside a cast's span; a cast still open at
the end is allowed); a kill before her second shield ended. A case that ends at a wipe or the deadline with no shield,
or at the deadline before the second shield ends, allows one re-run: `tott-diag nazjar-held` (`start nazjar <token>
held`). The re-run holds the party whole as Ghur'sha's case does, until her second shield ends, and is read for the
shields alone. Each case writes its own `dojo_tott_diag_case` line before its roster, so the readings split one
Playerbots.log by case. A case with no line reads `error: no case line`.
