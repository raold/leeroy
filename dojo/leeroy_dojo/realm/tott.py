"""The Throne of the Tides gate's judge: the pre-registered bars (tot-creatures-plan.md "Gates": G1-G12, C1-C7; G2, C1,
C3 and G9 as re-registered 2026-12-21; G7's Enslave bar and the counts behind the bars that pass on zero as registered
2026-12-24, and the proof that those counts do count as ruled that night) over two sets of dungeon-clear test runs (ten
at level 82, five at 80), the stimulus runs and the boot log.
Shared parts and field types: gates.py.

Inputs per run: its dc_testruns.jsonl record and the Server.log lines written while it ran: mod-leeroy's
`tott_encounter` and Enslave lines and the dojo observer's. A boss is nazjar, ulthok, ghursha or ozumat (Ozumat's engage
is Neptulon's gossip).

    tott_encounter boss=<boss> event=engage|wipe|done ms=<count> alive=<count> deaths=<count>
        one engage per pull, one wipe per lost pull, at most one done per boss
    dojo_tott_open instance=<count>
        one per run, at its first player in: it and the mech line bound the run's span and name its instance, which the
        runner pairs with the dc record; the judge reads neither
    dojo_tott_fight boss=<boss> pull=<count1> result=kill|wipe ms=<count> tank_loss_pct_s=<rate>
        one per boss pull; exactly one kill line for each boss with a done line, none for any other
    dojo_tott_neptulon pull=<count1> result=kill|wipe min_pct=<count>
        one per Ozumat pull, with that fight line's pull and result: Neptulon's lowest health in it
    dojo_tott_mech instance=<count> <every MECH field>
        exactly once per run, at its close. A "kill pull" field starts afresh at that boss's engage and is kept at its
        kill; the others cover the whole run.
            done_mask             the instance's boss states at close, bit i set when boss i is DONE (G2, G3)
            nazjar_shields        kill pull: Waterspout Shield phases
            geyser_casts, geyser_hits   kill pull: Geyser Eruptions (75700) begun, and players hit by one
            shock_interrupts      kill pull: Shock Blast (76008) interrupted
            fissure_casts         kill pull: Dark Fissure's damage (76085, each second of each fissure) begun
            fissure_streak_s_max  kill pull: most seconds in a row one player took Dark Fissure damage: the larger of
                                  one fissure's ticks and the whole seconds his hits from any fissure span, plus one
            erunak_release_pct    kill pull: Erunak's health % as his hold (76616) ended; 0 never
            erunak_friendly       at Ghur'sha's done, Erunak friendly
            absorb_casts, absorb_heal_pct   kill pull: Absorb Magic (76307) begun, and its heals (76308) in % of
                                  Ghur'sha's maximum health
            enslave_ms_max, enslave_update_ms   the longest Enslave (76207) on a player, and Ghur'sha's update
                                  interval when it ended: the script ends it at his first update 20 s in
            agony_interrupts      kill pull: hits on Ghur'sha by a spell with an interrupt-cast effect while he has
                                  Unrelenting Agony (76339), as his script counts them; it must equal the script's
                                  tott_agony_interrupted lines in that pull
            neptulon_alive, sappers_killed, surge_all   Neptulon alive and Tidal Surge (76155) on every living member at
                                  the last second before Ozumat's beaten blow (the blow strips the surge from every
                                  player, and his done follows 3 s later), and Faceless Sappers killed in the kill pull
            p3_ms                 kill pull: phase 3, to his beaten blow (the 3 s after it are his outro), read
                                  long: from the second before he is seen attackable to the first second the blow
                                  is seen
            p3_dealers, p3_dealers_hit   the damage dealers alive at the last second before his beaten blow, and
                                  those of them who damaged Ozumat in the kill pull
            ozumat_reach          his combat reach seen in phase 3
            door1_samples, door1_shut   samples of door 1 (204338) from the first event progress to Ulthok's engage and
                                  after his done, and those that found it shut
            defense_used          the defense system (203199) used
            ulthok_summoned, ulthok_after_defense_ms, stalls_before_ulthok   Ulthok summoned after its use, how long
                                  after (read long: from the second before the use is seen), and dc stalls between
                                  them
            sentry4_dead          the fourth Tainted Sentry (40925) died
            door4_opened, door4_after_ms   door 4 (204341) opened, and how long after the fourth sentry's death
            corruptions_read      both corruption readings taken: the run lasted 120 s past door 4's opening
            corruptions_65s, corruptions_120s, corruptions_new   Unstable Corruptions alive 65 s and 120 s after door 4
                                  opened, and corruption lives begun after it (alive, and not at the second before)
            charmed_at_end        players charmed at the last second before each end of Ghur'sha's: his death, a wipe or
                                  an evade
            charm_after_ms_max    the longest a player stayed charmed after Ghur'sha's death, a wipe or an evade,
                                  read long: from his death (a wipe or an evade: the second before it is seen) to the
                                  first second the player is seen free, or to the run's close
            before_ulthok_samples   seconds between the defense system's use and Ulthok in which a bot running
                                  dungeon-clear had its stall reason read
            corruptions_before_max   the most Unstable Corruptions alive at one look before door 4 was seen open
            stall_samples         seconds of the whole run in which that reading found a stall, anywhere
                                  (these three since 2026-12-25: a log without them has no reading for C2 and C3)
    tott_enslave player=<count> hp=<rate>
    dojo_tott_enslave player=<count> free_min=<count> looks=<count> on=<count> of=<count>
    tott_enslave_end player=<count> ms=<count> hp=<rate>|- why=<ENSLAVE_WHY>
        each Enslave, in this order: the script takes a member, at its health then; the observer's line as the aura goes
        (the fewest living free non-healers there were; and over the seconds from the third on, how often one of them
        had the member as its attack target); the script lets go, at the member's health then (- for one who left the
        instance, and only then), with its reason. The script takes the aura off before it writes, so a break or a timer
        always has the observer's line; at any other end it can come late or be missing. The script also lets go before
        it writes Ghur'sha's wipe or done line: an Enslave still open there lost its end line, and one open as the
        lines stop means that the run closed.
    dojo_tott_end instance=<count> pull=<count> boss=<boss> result=<result> ms=<count> boss_pct=<rate|na>
                  alive=<count|na>
        one per boss pull, for reading a lost one: the sets' bars read it as a trace of the boss, no more, and a
        stimulus's gate asks for one of each pull it makes (INSTANCE)
    dojo_tott_trash instance=<count> event=join|died|left entry=<count> spawn=<count> ms=<count>
        a spawned mob's fight with the party, bosses included: a trace, of the sentries, Ghur'sha and Erunak, no more
    dojo_tott_surge pull=<count1> lacking=<count1> player=<count> spirit=<flag> died_ms=<count|na>
                  raised_ms=<count|na> renewed_ms=<count|na> blow_ms=<count|na>
        at an Ozumat kill, one for each member alive without Tidal Surge at the last reading before his beaten blow,
        whom surge_all=0 stands on. lacking: how many such lines there are; spirit: Spirit of Redemption, so dead
        but for the core. From that reading, back: the member's last death in the pull, and the raise after
        it; on: the surge's return, and the blow as it landed. na: not seen. With them G7 tells a kill that missed the
        surge only as after a raise (_surge_excused); that a line stands there shows the kill
    dojo_tott_flat spell=<count> amount=<int>
        each flat amount seen applied
    dojo_tott_stim name=wipe gossip_back_ms=<count> phase2=<flag> left_over=<flag>   S1; left_over: the wiped attempt's
                                  Ozumat still alive as the second attempt starts, so its phase 2 reads nothing
    dojo_tott_stim name=restart ulthok_summoned=<flag> engaged=<flag> forced=<flag>  S2; forced: the pull was forced
    dojo_tott_stim name=quickkill boss=<boss> kill_ms=<count> auras_left=<count>   S3 (QUICK_KILL_AURAS, one second
                                  after the kill, kill_ms after the pull; Ozumat's: after phase 3 began)
    dojo_tott_regen unit=sapper|ozumat max=<count> half=<count> after=<count> ms=<count>   S3's Ozumat kill, before its
                                  own line: the unit's health halved, and read `ms` later
    dojo_tott_stim name=sentries door4_open=<flag> corruptions=<count>       S4, and its prep when door 4 stays shut
    dojo_tott_stim name=xp member=<count1> level=81 gained=<count> gained5=<count|na> needed=<count1> missed=<count>
                                  paying_kills=<count>   S5, from the runs' spans. member: its number, from 1 in order
                                  of entry, and G10 needs a line for each of 1-5. gained5: its share of each kill as if
                                  five members were alive, for the core pays the living more while one is dead; na once
                                  a payment's rate was unread. missed: the paid kills the member was not there alive
                                  for, of the run's paying_kills. G10 judges gained5 of the members who missed none;
                                  gained is printed, never judged
    dojo_tott_stim name=elevator members=<count1> reached=<count> slowest_ms=<count>   S6

The record needs `bossesKilled` and `durationS` (non-negative integers) and `deaths` (a list, or a count); its
`stallAtEnd` is dungeon-clear's stall reason as the run ended, empty without one. A clear is the instance's own four
boss states DONE (the mech line's done_mask), never dc's `bossesKilled`, which counts objectives (#682 review r1 I2). An
"every kill" bar reads the runs that killed its boss; an "n of 10" bar counts all ten runs, a run without the kill
counting against it, as BRC's do. A bar that passes on zero hits or heals needs the cast to have begun: a clean kill
with none begun is no success, and no miss either (PM, 2026-12-24, rule A).

And the count behind such a bar has to be shown to count (rule H, PM, 2026-12-24), or its pass is no data; a fail stays
one. In the build, in any line of either set or of a stimulus, above 0 once: geyser_hits, fissure_streak_s_max and
absorb_heal_pct (G7), stall_samples (C2). In the run itself, or it is unread for that part: BEFORE_ULTHOK_S of
before_ulthok_samples (C2), a corruption before door 4 opened (C3), a phase 3 longer than 0 ms with dealers in it (G12),
a longest Enslave longer than 0 ms beside any Enslave line (G7). Where dungeon-clear's own record says that a run ended
in a stall, that run needs stall_samples above 0, or C2 has no data: the reading missed one. Lines that say the same
have to agree, or G5 has no data (gates.ends): the wipe lines and the fight lines' wipes, the engages and the ends, the
members missing at a kill and its deaths.

A bar on a fight or a door that a run may not reach reads the runs that reached it (rule E, the owner's decision of
2026-12-24): G7's bars over every kill, G12, C4, C5 (the runs that engaged Ghur'sha), C2 (those that used the defense
system) and C3 (those whose fourth sentry died). It needs REACHED_NEED of set A's ten, each of which has to meet the
bar, and names the others for C2 and C3; with fewer it is no data. C1 reads every run: door 1's samples begin before
the first boss. A run that got there without its reading is unread, never left out: one whose lines tell of that point
or of anything behind it (COURSE, TOLD, a mob's entry by MET, four sentries' deaths; tests/test_judge_traces.py holds
every line), or whose count of a later boss cannot be read, although the reading says it never came so far, one closed
before the corruptions' 120 s reading after door 4 opened, one whose mask names an Ozumat kill without his lines, or,
for a bar over a boss's kills, one that tells of his death, or of him while no encounter line does. So is one with any
of these lines glued to other text or damaged, for nobody can say what it told (gates.torn; PM, 2026-12-30).
dungeon-clear's record tells of them too: the mobs that it names (gates.met, MET), and its bossesKilled (STEPS_DONE). A
run that ended before Naz'jar has no encounter line. Every bar on a fight leaves it out, Naz'jar's own too (the owner's
decision of 2026-12-30), and G5 reads it as a run that fought nobody, if both sources say so and every line of it can
be read (PM, 2026-12-25 and 12-30): the record, whole and no success, names no boss and counts no more than the three
objectives before her, and the log has the opening line and a whole mech line with every count of a fight or a step at
0, and no line but those of the way to her (gates.leave_out_early). At most one of set A's ten is read so, beside nine
whose lines show Naz'jar and the end of each of her pulls; else it is unread. A crashed run has no line at all and is
unread. A run whose lines a bar needs are unusable is unread the same way: G7 and G12 need the fight lines, since every
kill-pull reading is written with its kill line. An unread run makes the bar no data, never a pass. A known fail beats
no data (PM, 2026-12-21, #686 review r1): a count the unread runs could not rescue, a read run failing an every-run
bar, at any count of runs, or one part of a bar failing while another has no data, fails it; a median bar (G4-G6)
cannot know that and stays no data. The APART fields and the Enslave lines are read on their own: one that cannot be
read takes a pass away and hides no fail that other lines show, but a run's Enslaves are read only up to its first bad
Enslave line. A run's done_mask must name exactly the bosses with done lines, and Ozumat needs one fight line for each
engage. Verdicts carry ids and counts only."""

from __future__ import annotations

import contextlib
import re
from dataclasses import dataclass, field

from . import gates as g
from .gates import Boot, Gate, LoadIds, Malformed, Run  # noqa: F401

MAP = 643
LABEL = "Throne of the Tides"
BOSSES = ("nazjar", "ulthok", "ghursha", "ozumat")
WINDOWS_MS = {"nazjar": (120000, 240000), "ulthok": (50000, 120000), "ghursha": (70000, 170000),
              "ozumat": (140000, 300000)}
MIN_KILL_MS = 30000
FLOORS_MS = {"ozumat": 110000}  # his first phase is fixed at 96 s
CLEAR_LIMIT_S = 3000
ALL_DONE = 0b1111
SET_82, SET_80 = 10, 5
CLEARS_82, CLEARS_80 = 9, 3
REACHED_NEED = 9  # rule E: a late fight's bar needs this many of set A's ten to have reached it
TOUGH, TOUGH_NEED = ("nazjar", "ulthok", "ghursha"), 2
XP_LEVEL = 81
# G1: both slugs' staged rows as ids.load_ids reads their --sql-out files (tot-creatures-plan.md setup notes):
# creature_template 39 + gameobject_template 14 entries, creature 171 + gameobject 13 guids (177 numbers, 7 in
# both), spell_dbc 129.
LOAD_COUNTS = {"entries": 53, "guids": 177, "spells": 129}
FLAT_SPELLS = (76155,)
QUICK_KILL_AURAS = (80564, 75992, 76026, 76094, 76207, 76213, 76230, 76155, 83561, 83608)
QUICK_KILL_MS = 5000  # S3: within 5 s of the pull (Ozumat's: of phase 3)
ERUNAK_RELEASE_PCT = (45, 50)  # the script holds him at ceil(max/2); the observer reads him as the hold ends (PM)
ENSLAVE_MS = 20000
ENSLAVE_UPDATE_CAP_MS = 500  # the script's backstop ends Enslave at Ghur'sha's update; allowed past 20 s (PM)
ENSLAVE_BREAK_PCT = 50  # Ghur'sha lets go of a member at half health or less
ENSLAVE_FREE_MIN = 2  # fewer living free non-healers at any moment cannot be asked to break it
ENSLAVE_LOOKS_MIN = 3  # fewer looks at what the party did name no cause
BEFORE_ULTHOK_S = 2  # C2: both recorded kills had 4.1 s between the defense system and Ulthok, 3 whole seconds or so
REGEN_READ_MS = 3000  # past the two seconds between two heals of a creature out of combat
NEPTULON_FLOOR_PCT = 30
P3_LIMIT_MS = 90000
O2_AT = 3
# The bars that leave a run out of a boss's fight, and whose (g.both_say): door 4 opens between the last two.
LEAVES = {**dict.fromkeys(("G4", "G5", "G7"), BOSSES), "G6": TOUGH, "G12": ("ozumat",), "C2": ("ulthok",),
          "C3": ("ghursha", "ozumat"), "C4": ("ozumat",), "C5": ("ghursha",)}
ORDER = tuple(f"G{i}" for i in range(1, 13)) + tuple(f"C{i}" for i in range(1, 8))

ENCOUNTER = {"boss": "boss", "event": ("engage", "wipe", "done"), "ms": "count", "alive": "count", "deaths": "count"}
FIGHT = {"boss": "boss", "pull": "count1", "result": ("kill", "wipe"), "ms": "count", "tank_loss_pct_s": "rate"}
NEPTULON = {"pull": "count1", "result": ("kill", "wipe"), "min_pct": "count"}
OPEN_TAG = "dojo_tott_open"
OPEN = {"instance": "count"}
AGONY = {"spell": "count"}
MECH_FIELDS = (
    ("done_mask", "count"), ("nazjar_shields", "count"), ("geyser_casts", "count"), ("geyser_hits", "count"),
    ("shock_interrupts", "count"), ("fissure_casts", "count"), ("fissure_streak_s_max", "count"),
    ("erunak_release_pct", "count"), ("erunak_friendly", "flag"), ("absorb_casts", "count"),
    ("absorb_heal_pct", "rate"), ("enslave_ms_max", "count"), ("enslave_update_ms", "count"),
    ("agony_interrupts", "count"),
    ("neptulon_alive", "flag"), ("sappers_killed", "count"), ("surge_all", "flag"), ("p3_ms", "count"),
    ("p3_dealers", "count"), ("p3_dealers_hit", "count"), ("ozumat_reach", "rate"), ("door1_samples", "count"),
    ("door1_shut", "count"), ("defense_used", "flag"), ("ulthok_summoned", "flag"),
    ("ulthok_after_defense_ms", "count"), ("stalls_before_ulthok", "count"), ("sentry4_dead", "flag"),
    ("door4_opened", "flag"), ("door4_after_ms", "count"), ("corruptions_read", "flag"), ("corruptions_65s", "count"),
    ("corruptions_120s", "count"), ("corruptions_new", "count"), ("charmed_at_end", "count"),
    ("charm_after_ms_max", "count"), ("before_ulthok_samples", "count"), ("corruptions_before_max", "count"),
    ("stall_samples", "count"))
MECH = dict(MECH_FIELDS)
COUNTERS = ("geyser_hits", "fissure_streak_s_max", "absorb_heal_pct", "stall_samples")  # behind bars that pass on a 0
# What the mech line counts from a boss's pull on. It stays 0 in a run that ended before him.
COUNTED = {"ulthok": ("fissure_casts", "fissure_streak_s_max"),
           "ghursha": ("erunak_release_pct", "erunak_friendly", "absorb_casts", "absorb_heal_pct", "enslave_ms_max",
                       "enslave_update_ms", "agony_interrupts", "charmed_at_end", "charm_after_ms_max"),
           "ozumat": ("neptulon_alive", "sappers_killed", "surge_all", "p3_ms", "p3_dealers", "p3_dealers_hit",
                      "ozumat_reach")}
# A run's way from the defense system on: the mech line's steps and the bosses. Whatever is told of proves the steps
# before it.
COURSE = ("defense_used", "before_ulthok_samples", "ulthok_summoned", "ulthok_after_defense_ms", "stalls_before_ulthok",
          "ulthok", "ghursha", "sentry4_dead", "door4_opened", "door4_after_ms", "corruptions_read", "corruptions_65s",
          "corruptions_120s", "corruptions_new", "ozumat")
# The lines that name no boss, and the step of COURSE that each proves: the event's progress (3 the defense system, 4
# Ulthok's arrival, 5 Neptulon's intro behind door 4), the sentries behind Ulthok, Ghur'sha's Enslaves and Unrelenting
# Agony, and of Ozumat's fight Neptulon's health and Tidal Surge, the one flat amount. A boss's own lines tell of his
# fight as his name does, and dojo_tott_surge of his death: it stands at a kill alone. What the watch writes of Ozumat's
# fight alone, and of the hall as Ghur'sha's pull begins, is read for no bar, but it says the same by being there.
OWN_LINES = {"ghursha": r"tott_(?:enslave|enslave_end|agony_interrupted|hall)",
             "ozumat": r"tott_(?:neptulon|flat|surge|surge_renewed|hurt|dealt|pace|death|sapper|beast|puddle)"}
TOLD = ((r"tott_progress .*\b(?:from|to)=3", "defense_used"), (r"tott_progress .*\b(?:from|to)=4", "ulthok_summoned"),
        (r"tott_sentry", "ulthok_summoned"),
        (r"tott_sentry .*\bdead=4", "sentry4_dead"), (r"tott_progress .*\b(?:from|to)=5", "ozumat"))
# The lines that tell how far a run got, and the fields that say so (gates.torn).
LINES = {"tott_encounter": "boss event ms", "dojo_tott_fight": "boss pull result ms",
         "dojo_tott_end": "boss result ms", "dojo_tott_trash": "event entry spawn", "tott_progress": "from to",
         "tott_sentry": "dead", "dojo_tott_neptulon": "pull result min_pct", "tott_agony_interrupted": "spell",
         "dojo_tott_flat": "spell amount", "dojo_tott_surge": "pull", "tott_enslave": "player hp",
         "dojo_tott_enslave": "player free_min", "tott_enslave_end": "player ms", "tott_surge_renewed": "player",
         "dojo_tott_hurt": "pull phase", "dojo_tott_dealt": "pull phase", "dojo_tott_death": "pull phase",
         "dojo_tott_pace": "pull player", "dojo_tott_puddle": "pull player", "dojo_tott_sapper": "pull sapper",
         "dojo_tott_beast": "pull beast", "dojo_tott_hall": "pull alive"}
# The bosses' entries, and beside them the other mobs that prove a step: those that cannot be fought without their boss
# (the adds that Naz'jar and Ozumat's fight summon, and Erunak, whom Ghur'sha holds), and the sentries and corruptions
# of the wing, which the tentacles bar until the defense system is used and which lies behind Ulthok's hall.
ENTRIES = {"nazjar": 40586, "ulthok": 40765, "ghursha": 40788, "ozumat": 44566}
MET = {entry: boss for boss, entry in ENTRIES.items()} | {
    40633: "nazjar", 44404: "nazjar", 40825: "ghursha", 40925: "ulthok_summoned", 40923: "ulthok_summoned",
    **dict.fromkeys((44658, 44715, 44648, 44752, 44841), "ozumat")}
# The fourth sentry's death: the script counts deaths, one that came back dies again, and the observer writes each once.
SENTRY_DIED = re.compile(r"tott_trash .*\bevent=died .*\bentry=40925(?!\d)")
SENTRIES = 4
# Its bossesKilled counts objectives too, in its clear's order: the first invaders, the elevator, the gauntlet, Naz'jar,
# the defense system, Ulthok, the elevator, Ghur'sha, the sentries and Ozumat.
STEPS_DONE = {"defense_used": 5, "sentry4_dead": 9}
BEFORE_NAZJAR = 3
# What a run that ended before Naz'jar may have written, and the counts that begin before her.
EARLY_LINES = re.compile(r"(?:^|\s)(?:dojo_tott_open instance=\d+|dojo_tott_mech instance=\d+ .*|"
                         r"tott_progress from=(?:0 to=1|1 to=2)|"
                         r"dojo_tott_trash instance=\d+ event=\w+ entry=(\d+) spawn=\d+ ms=\d+)\s*$")
WHOLE_WAY = ("door1_samples", "door1_shut", "corruptions_before_max", "stall_samples")
ENSLAVE = {"player": "count", "hp": "rate"}
PARTY_ENSLAVE = {"player": "count", "free_min": "count", "looks": "count", "on": "count", "of": "count"}
ENSLAVE_WHY = ("half", "timer", "died", "left", "charm_gone", "ghursha_dead", "reset")  # EnslaveEnd, LeeroyTottPolicy.h
ENSLAVE_END = {"player": "count", "ms": "count", "hp": "rate", "why": ENSLAVE_WHY}
ENSLAVE_CUT = ("died", "left", "ghursha_dead", "reset")  # nobody could still break it
FLAT = {"spell": "count", "amount": "int"}
SURGE_TAG = "dojo_tott_surge"
SURGE = {"pull": "count1", "lacking": "count1", "player": "count", "spirit": "flag", "died_ms": "count|na",
         "raised_ms": "count|na", "renewed_ms": "count|na", "blow_ms": "count|na"}
SURGE_RENEW_MS = 500  # the script gives Tidal Surge back every 500 ms
SURGE_GAP_MS = 750    # and a raise is at most that and 250 ms, a step of the server's, before it or the blow
STIM_TAG = "dojo_tott_stim"
STIM = {"wipe": {"gossip_back_ms": "count", "phase2": "flag", "left_over": "flag"},
        "restart": {"ulthok_summoned": "flag", "engaged": "flag", "forced": "flag"},
        "quickkill": {"boss": "boss", "kill_ms": "count", "auras_left": "count"},
        "sentries": {"door4_open": "flag", "corruptions": "count"},
        "xp": {"member": "count1", "level": "count", "gained": "count", "gained5": "count|na", "needed": "count1",
               "missed": "count", "paying_kills": "count"},
        "elevator": {"members": "count1", "reached": "count", "slowest_ms": "count"}}
# Read each on its own (_apart): one that cannot be read takes a pass away, and never hides what the line's other
# fields fail.
APART = ("geyser_casts", "fissure_casts", "absorb_casts", "charmed_at_end", "before_ulthok_samples",
         "corruptions_before_max", "stall_samples", "left_over", "forced", "missed", "member", "gained5",
         "paying_kills")
XP_MEMBERS = frozenset(range(1, 6))
REGEN_TAG = "dojo_tott_regen"
REGEN_UNITS = ("sapper", "ozumat")
REGEN = {"unit": REGEN_UNITS, "max": "count", "half": "count", "after": "count", "ms": "count"}


def _rows(lines, tag: str, schema: dict) -> list[dict]:
    return g.rows(lines, tag, schema, BOSSES)


def _whole(schema: dict) -> dict:
    return {name: kind for name, kind in schema.items() if name not in APART}


def _apart(fields: dict[str, str], schema: dict) -> dict:
    """The line's APART fields, None for one that cannot be read."""
    return g.apart(fields, {name: schema[name] for name in APART if name in schema})


def _mech(lines) -> dict:
    """The one mech line among these."""
    rows = _rows(lines, "dojo_tott_mech", _whole(MECH))
    if len(rows) != 1:
        raise Malformed("dojo_tott_mech: missing" if not rows else "dojo_tott_mech: twice")
    return rows[0] | _apart(g.raw(lines, "dojo_tott_mech")[0], MECH)


def enslave_end(line: str) -> dict:
    """A tott_enslave_end line. A member who left has no health to read: hp=- there, read as None, and nowhere else."""
    fields, = g.raw([line], "tott_enslave_end")
    gone = fields.get("why") == "left"
    row = g.typed(fields, {**ENSLAVE_END, "hp": ("-",)} if gone else ENSLAVE_END, "tott_enslave_end")
    return {**row, "hp": None} if gone else row


@dataclass
class _Enslave:
    player: int
    taken: float              # the member's health %, as Ghur'sha took it
    party: dict | None = None  # the observer's line
    end: dict | None = None    # the script's, none when the run closed first

    def uncounted(self) -> str | None:
        """Why the party could not have broken it, or none: only such an Enslave says nothing about the party."""
        if self.taken <= ENSLAVE_BREAK_PCT:
            return "taken under half"
        if self.end is None:
            return "run closed"
        if self.end["why"] in ENSLAVE_CUT:
            return self.end["why"]
        if self.party and self.party["free_min"] < ENSLAVE_FREE_MIN:
            return "fewer than two free"
        return None

    def broken(self) -> bool:
        return (self.end["why"] == "half" and self.end["hp"] <= ENSLAVE_BREAK_PCT and self.end["ms"] < ENSLAVE_MS)

    def failure(self) -> str:
        """How it ended unbroken, and the cause the party's targets name (PM 2026-12-24): on the member and too weak
        ("level"), or not on it ("R8")."""
        at = f"{self.end['why']} at {self.end['hp']:.2f}%"
        if self.party is None:
            return f"{at}, the party not read"
        on, of = self.party["on"], self.party["of"]
        cause = ("too short to tell" if self.party["looks"] < ENSLAVE_LOOKS_MIN else
                 "level" if 10 * on >= 9 * of else "R8")
        return f"{at} ({cause}: on the member in {on} of {of})"


@dataclass
class _Parsed:
    run: Run
    number: int = 0  # the run's place in its set, from 1, for details
    early: bool = False  # it ended before the first boss, so no encounter line is missing (gates.leave_out_early)
    no_encounter: bool = False
    bad: dict[str, str] = field(default_factory=dict)
    killed: int | None = None
    duration: int | None = None
    deaths: int | None = None
    done: dict[str, dict] = field(default_factory=dict)
    engaged: set[str] = field(default_factory=set)
    engages: dict[str, int] = field(default_factory=dict)
    wiped: set[str] = field(default_factory=set)
    unended: set[str] = field(default_factory=set)  # the bosses with a pull whose end no script line tells
    kills: dict[str, dict] = field(default_factory=dict)
    ozumat: set[tuple[int, str]] = field(default_factory=set)  # his fight lines' pulls and results
    neptulon: list[dict] = field(default_factory=list)
    mech: dict = field(default_factory=dict)
    enslaves: list[_Enslave] = field(default_factory=list)
    flats: list[dict] = field(default_factory=list)
    told: set[str] = field(default_factory=set)  # the bosses and steps that a name or a mob's entry in any line proves
    dead: set[str] = field(default_factory=set)  # the bosses whose death any line tells of
    torn: bool = False  # whether a line that may have told of one can't be read (gates.torn)

    @classmethod
    def of(cls, run: Run, number: int = 0, early: bool = False) -> "_Parsed":
        p = cls(run, number, early)
        for kind, step in (("record", p._record), ("encounter", p._encounter), ("fight", p._fight),
                           ("neptulon", p._neptulon), ("mech", p._mech), ("agony", p._agony),
                           ("enslave", p._enslave), ("flat", p._flat)):
            if run.no_lines is not None and kind != "record":
                p.bad[kind] = run.no_lines
                continue
            try:
                step()
            except Malformed as e:
                p.bad[kind] = str(e)
        p.unended = g.unended(run.lines, "tott_encounter", "dojo_tott_fight")
        p.told = g.told(run.lines, "tott", MET, own=OWN_LINES)
        p.dead = g.dead(run.lines, "tott", ENTRIES, {"ozumat": "neptulon"}, {"ozumat": "surge"})
        p.torn = g.torn(run.lines, "tott", BOSSES, LINES)
        if "mech" not in p.bad and "encounter" not in p.bad:
            mask = p.mech["done_mask"]
            if mask > ALL_DONE or {b for i, b in enumerate(BOSSES) if mask >> i & 1} != set(p.done):
                p.bad["mech"] = "dojo_tott_mech: done_mask does not match the done lines"
        return p

    def _record(self):
        got = g.read_record(self.run, ENTRIES)
        if got is not None:
            self.killed, self.duration, self.deaths = got

    def _encounter(self):
        rows = _rows(self.run.lines, "tott_encounter", ENCOUNTER)
        if not rows and not self.early:
            self.no_encounter = True
            raise Malformed("tott_encounter: missing")
        for r in rows:
            boss, event = r["boss"], r["event"]
            if event == "done":
                if boss in self.done:
                    raise Malformed("tott_encounter: done twice")
                self.done[boss] = r
            (self.engaged if event == "engage" else self.wiped if event == "wipe" else set()).add(boss)
            if event == "engage":
                self.engages[boss] = self.engages.get(boss, 0) + 1

    def before_nazjar(self):
        """Malformed, with the reason, unless dungeon-clear's record and the log both say that the run ended before the
        first boss: the opening line and the mech line whole, every count of a fight or a step 0, and no line but those
        of the way to her."""
        g.met_no_boss(self.run, MET, BEFORE_NAZJAR, ENTRIES)
        if len(_rows(self.run.lines, OPEN_TAG, OPEN)) != 1:
            raise Malformed("not one opening line")
        if "mech" in self.bad:
            raise Malformed("no usable mech line")
        if told := [k for k, v in self.mech.items() if v is None or v and k not in WHOLE_WAY]:
            raise Malformed(f"its {told[0]} reads {self.mech[told[0]]}")
        g.no_more(self, "tott", EARLY_LINES, MET)

    def _fight(self):
        if "encounter" in self.bad:
            raise Malformed("dojo_tott_fight: tott_encounter unusable")
        seen = set()
        for r in _rows(self.run.lines, "dojo_tott_fight", FIGHT):
            key = (r["boss"], r["pull"])
            if key in seen or (r["result"] == "kill" and r["boss"] in self.kills):
                raise Malformed("dojo_tott_fight: twice")
            seen.add(key)
            if r["boss"] == "ozumat":
                self.ozumat.add((r["pull"], r["result"]))
            if r["result"] == "kill":
                self.kills[r["boss"]] = r
        if set(self.kills) != set(self.done):
            raise Malformed("dojo_tott_fight: kill lines do not match the done lines")
        if len(self.ozumat) != self.engages.get("ozumat", 0):
            raise Malformed("dojo_tott_fight: not one Ozumat fight line for each engage")

    def _neptulon(self):
        if "fight" in self.bad:
            raise Malformed("dojo_tott_neptulon: dojo_tott_fight unusable")
        rows = _rows(self.run.lines, "dojo_tott_neptulon", NEPTULON)
        if len({r["pull"] for r in rows}) != len(rows):
            raise Malformed("dojo_tott_neptulon: twice")
        if {(r["pull"], r["result"]) for r in rows} != self.ozumat:
            raise Malformed("dojo_tott_neptulon: not one reading for each Ozumat pull")
        self.neptulon = rows

    def _mech(self):
        self.mech = _mech(self.run.lines)

    def _agony(self):
        """The script's tott_agony_interrupted lines in Ghur'sha's kill pull, against the observer's count."""
        if "encounter" in self.bad or "mech" in self.bad:
            raise Malformed("tott_agony_interrupted: tott_encounter or dojo_tott_mech unusable")
        engage = done = None
        pull = kill_pull = 0
        for line in self.run.lines:
            if g.raw([line], "tott_agony_interrupted"):
                _rows([line], "tott_agony_interrupted", AGONY)
                if not engage:
                    raise Malformed("tott_agony_interrupted: outside a Ghur'sha pull")
                pull += 1
                continue
            for r in _rows([line], "tott_encounter", ENCOUNTER):
                if r["boss"] != "ghursha":
                    continue
                engage = r["event"] == "engage"
                if r["event"] == "done":
                    done, kill_pull = True, pull
                pull = 0 if engage else pull
        if done and kill_pull != self.mech["agony_interrupts"]:
            raise Malformed("tott_agony_interrupted: not the kill pull's agony_interrupts")

    def _enslave(self):
        """Every Enslave of the run, its lines in the order the docstring gives."""
        held: _Enslave | None = None
        for line in self.run.lines:
            for r in _rows([line], "tott_enslave", ENSLAVE):
                if held:
                    raise Malformed("tott_enslave: inside another")
                held = _Enslave(r["player"], r["hp"])
                self.enslaves.append(held)
            for r in _rows([line], "dojo_tott_enslave", PARTY_ENSLAVE):
                of = held or (self.enslaves[-1] if self.enslaves else None)  # the aura can outlive the charm
                if not of or of.party or of.player != r["player"]:
                    raise Malformed("dojo_tott_enslave: not one for each tott_enslave")
                if r["on"] > r["of"] or r["looks"] > r["of"]:
                    raise Malformed("dojo_tott_enslave: more than were looked at")
                of.party = r
            if held and any(r["boss"] == "ghursha" for r in _rows([line], "tott_encounter", ENCOUNTER)):
                raise Malformed("tott_enslave: no end before Ghur'sha's next line")
            if g.raw([line], "tott_enslave_end"):
                r = enslave_end(line)
                if not held or held.player != r["player"]:
                    raise Malformed("tott_enslave_end: without its tott_enslave")
                if r["why"] in ("half", "timer") and held.party is None:
                    raise Malformed("tott_enslave_end: no dojo_tott_enslave before it")
                held.end, held = r, None

    def _flat(self):
        self.flats = _rows(self.run.lines, "dojo_tott_flat", FLAT)

    def cleared(self) -> bool | None:
        """True or False for a judged run, None when its record or its mech line is unusable. Never True once the party
        regrouped."""
        if self.run.crashed or self.run.manual or g.has_regrouped(self.run):
            return False
        if "record" in self.bad or "mech" in self.bad:
            return None
        return self.mech["done_mask"] == ALL_DONE and self.duration <= CLEAR_LIMIT_S

    def clear_problem(self) -> str:
        return self.bad.get("record") or self.bad["mech"]


def cleared(run: Run) -> bool | None:
    """A clear as G2 and G3 count it: all four bosses done within the clear limit, never a crashed or manual run nor one
    whose party regrouped; None when the record or the mech line is unusable."""
    return _Parsed.of(run).cleared()


def _set_gate(name: str, runs: list[_Parsed], kinds: tuple[str, ...], parts_of, unread_aware: bool = False) -> Gate:
    """A bar over set A. A run missing one of its kinds is unread: the bar is no data, never a pass. An unread-aware
    bar (parts_of(read runs, unread count)) still fails when the read runs fail it whatever the unread ones hold; the
    others (medians) cannot know that and stay no data. Across parts, a fail beats no data (PM 2026-12-21)."""
    if len(runs) != SET_82:
        return Gate(name, "no data", f"{len(runs)} runs; the bar needs {SET_82}")
    unread = [p for p in runs if any(k in p.bad for k in kinds)]
    if not unread:
        return g.gate(name, parts_of(runs, 0) if unread_aware else parts_of(runs), fail_first=True)
    first = unread[0]
    why = (None, f"run {first.number}: {next(first.bad[k] for k in kinds if k in first.bad)}")
    if not unread_aware:
        return Gate(name, "no data", why[1])
    blank = {id(p) for p in unread}
    return g.gate(name, parts_of([p for p in runs if id(p) not in blank], len(unread)) + [why], fail_first=True)


def _m(p: _Parsed, key: str):
    return p.mech[key]


def _enslave_over(p: _Parsed) -> bool:
    return _m(p, "enslave_ms_max") <= ENSLAVE_MS + min(_m(p, "enslave_update_ms"), ENSLAVE_UPDATE_CAP_MS)


def _killed(runs: list[_Parsed], boss: str) -> list[_Parsed]:
    return [p for p in runs if boss in p.done]


def _lost(p: _Parsed, boss: str) -> bool:
    """Whether a boss without a done line may have lost his lines: another one tells of his death or can't be read,
    dungeon-clear's record names his kill, or anything tells of him while no encounter line does. A run that fought him
    and never killed him has those, and is none of his kills."""
    return boss not in p.done and boss not in g.late(p) and (
        p.torn or boss in p.dead or any(MET.get(entry) == boss for entry in g.killed(p.run.record))
        or boss not in p.engaged | p.wiped and _fought(p, boss))


def _unproven(p: _Parsed, boss: str) -> str | None:
    """Why a run without the boss's kill isn't shown by its lines and its record to have ended before it, or None."""
    if "mech" not in p.bad and _lost(p, boss):
        return g.TORN if p.torn else f"{boss}'s encounter lines are lost"
    return g.unsaid(p, boss, BOSSES[BOSSES.index(boss) + 1:], MET, p.engaged | p.wiped)


def _every_kill(runs: list[_Parsed], boss: str, ok, label: str, unread: int):
    lost = [p for p in runs if _lost(p, boss)]
    verdict, detail = g.every(_killed(runs, boss), ok, label, unread + len(lost))
    return verdict, detail + _lost_note(lost, boss)


def _lost_note(lost: list[_Parsed], boss: str) -> str:
    return "".join(f"; run {p.number}: {g.TORN if p.torn else f"{boss}'s encounter lines are lost"}" for p in lost)


def _reached(runs: list[_Parsed], *bosses: str):
    """Rule E's floor for the bars over every kill of these bosses."""
    kills = {b: len(_killed(runs, b)) for b in bosses}
    return (True if min(kills.values()) >= REACHED_NEED else None,
            ", ".join(f"{b} killed in {n}/{SET_82}" for b, n in kills.items()) + f" (needs {REACHED_NEED})")


def _begun(runs: list[_Parsed], boss: str, casts: str, clean, label: str, unread: int, need: int = 8):
    """`need` of the runs killed the boss clean of a cast that did begin (PM 2026-12-24, rule A). A clean kill with none
    begun is unknown: no success, and no miss. One whose casts cannot be read is unread, as a run is (PM 2026-12-31)."""
    casts_of = [_m(p, casts) for p in _killed(runs, boss) if clean(p)]
    good, blank, blind = sum(1 for n in casts_of if n), casts_of.count(0), casts_of.count(None)
    detail = f"{label} {good}/{len(runs)} (needs {need})"
    if blank:
        detail += f", {blank} clean with none cast"
    if blind:
        detail += f", {blind} clean with the casts not read"
    if unread:
        detail += f", {unread} unread"
    if good + blank + blind + unread < need:
        return False, detail
    return (True if good >= need and not blind and not unread else None), detail


def _enslaves_timed(runs: list[_Parsed], unread: int):
    """No Enslave longer than its 20 s, in every run. With none timed in any run nothing could have been, and a run
    whose lines tell of one the observer never timed has no reading: no data, never a pass (PM 2026-12-24, rule A)."""
    verdict, detail = g.every(runs, _enslave_over, "every Enslave over in 20 s", unread)
    if not runs:
        return verdict, detail
    timed = sum(1 for p in runs if _m(p, "enslave_ms_max"))
    aura = r"tott_enslave(?:_end)?(?:\s|$)"  # the lines of the same Enslave, glued to other text or not
    lost = [f"run {p.number}" for p in runs
            if not _m(p, "enslave_ms_max") and any(re.search(aura, x) for x in p.run.lines)]
    detail += f", timed in {timed} of {len(runs)} runs"
    if lost:
        detail += ", not timed in " + ", ".join(lost)
    return (None if verdict and (lost or not timed) else verdict), detail


def _enslave_hidden(runs: list[_Parsed]) -> list:
    """The runs left out after a regroup whose longest Enslave may hide a shorter one that broke the bar before it. Over
    the script's 20 s what it may last hangs on the update interval of that one alone (PM, 2027-01-01)."""
    rest = {id(p) for p in g.before_regroup(runs, "ghursha")[0]}
    return [(None, f"run {p.number}: the party regrouped, and its longest Enslave of {_m(p, 'enslave_ms_max')} ms may "
                   f"hide another one") for p in runs if id(p) not in rest and _m(p, "enslave_ms_max") > ENSLAVE_MS]


def _enslaves(runs: list[_Parsed], unread: int):
    """Every counted Enslave broken by damage, in every run, killed or not (registered 2026-12-24). One that nobody
    could have been asked to break is listed and not counted, and a kill without a counted one has no reading. A run
    whose Enslave lines cannot be read is unread here and nowhere else, and what it shows before the bad line still
    fails."""
    counted, failed, listed, blank = 0, [], [], []
    torn = [f"run {p.number}: {p.bad['enslave']}" for p in runs if "enslave" in p.bad]
    unread += len(torn)
    for p in runs:
        mine = 0
        for enslave in p.enslaves:
            if "enslave" in p.bad and enslave.end is None:
                continue
            if why := enslave.uncounted():
                listed.append(f"run {p.number} {why}")
                continue
            mine += 1
            if not enslave.broken():
                failed.append(f"run {p.number}: {enslave.failure()}")
        counted += mine
        if "ghursha" in p.done and not mine and "enslave" not in p.bad:
            blank.append(f"run {p.number}")
    detail = f"every counted Enslave broken by damage {counted - len(failed)}/{counted}"
    if failed:
        detail += ": " + ", ".join(failed)
    if listed:
        detail += "; not counted: " + ", ".join(listed)
    if blank:
        detail += "; a kill without a counted Enslave: " + ", ".join(blank)
    if unread:
        detail += f", {unread} unread"
    if torn:
        detail += "; " + ", ".join(torn)
    if failed:
        return False, detail
    return (True if counted and not blank and not unread else None), detail


def _surge_line(line: str) -> bool:
    """Whether it is one that a member lacked Tidal Surge, also without its front: no other line has `lacking`."""
    return SURGE_TAG in line or re.search(r"\blacking=", line) is not None


def _surge_excused(p: _Parsed) -> bool:
    """Whether a kill with surge_all=0 missed Tidal Surge only as after a raise (PM, 2026-12-25): the script gives it
    back at its next renewal, and the last reading before the blow can fall between the two. There are as many whole
    lines as each says, one a member. Those in Spirit of Redemption are dead but for the core and drop out. At most one
    is left, who died in this pull, as its length and the deaths at its end have to allow, was raised before the
    reading, and had the surge or the blow within SURGE_RENEW_MS of it and SURGE_GAP_MS of the raise. A run with any
    line that can't be read excuses nothing, nor one with a late count (APART) that can't."""
    if p.bad or p.torn or any(name in p.mech and p.mech[name] is None for name in APART):
        return False
    try:
        rows = _rows(p.run.lines, SURGE_TAG, SURGE)
    except Malformed:
        return False
    if not rows or len({r["player"] for r in rows}) != len(rows) or any(
            r["lacking"] != len(rows) or r["pull"] != p.kills["ozumat"]["pull"] for r in rows):
        return False
    living = [r for r in rows if not r["spirit"]]
    if len(living) > min(1, p.done["ozumat"]["deaths"]):
        return False
    for r in living:
        ends = [ms for ms in (r["renewed_ms"], r["blow_ms"]) if ms is not None]
        if r["died_ms"] is None or r["raised_ms"] is None or not ends:
            return False
        if not r["raised_ms"] <= r["died_ms"] <= p.kills["ozumat"]["ms"]:
            return False
        if min(ends) > SURGE_RENEW_MS or r["raised_ms"] + min(ends) > SURGE_GAP_MS:
            return False
    return True


def _ozumat_end(runs: list[_Parsed], unread: int):
    """G7 at Ozumat's end. A kill that _surge_excused is no miss for the surge and no reading of it either: it leaves
    the bar without data, for a person to read (PM, 2026-12-31). Nor is one with surge_all=1 and a line that a member
    lacked it: both come from one reading and have to agree (gate rule H). The rest of such a kill is judged as any
    other's."""
    def rest(p):
        return _m(p, "neptulon_alive") == 1 and _m(p, "sappers_killed") >= 3

    kills = [p for p in _killed(runs, "ozumat") if rest(p)]
    excused = [p for p in kills if _m(p, "surge_all") == 0 and _surge_excused(p)]
    split = [p for p in kills if _m(p, "surge_all") == 1 and any(map(_surge_line, p.run.lines))]
    out = {id(p) for p in excused + split}
    verdict, detail = _every_kill([p for p in runs if id(p) not in out], "ozumat",
                                  lambda p: rest(p) and _m(p, "surge_all") == 1,
                                  "Neptulon alive, three sappers dead, Tidal Surge on everyone", unread + len(out))
    return verdict, detail + "".join(f"; run {p.number}: Tidal Surge missing only as after a raise or in Spirit of "
                                     f"Redemption, for a person to read" for p in excused) + "".join(
        f"; run {p.number}: surge_all=1 beside a {SURGE_TAG} line" for p in split)


def _mechanics(runs: list[_Parsed], unread: int, most: dict | None = None):
    """G7. `most`: what the build's lines show of each count (gate rule H)."""
    most = most or {}

    def did(boss, ok):
        return lambda p: boss in p.done and ok(p)

    lo, hi = ERUNAK_RELEASE_PCT
    his, left = g.before_regroup(runs, "ghursha")
    return [
        _every_kill(runs, "nazjar", lambda p: _m(p, "nazjar_shields") >= 2, "both shield phases in Naz'jar kills",
                    unread),
        g.shown(_begun(runs, "nazjar", "geyser_casts", lambda p: _m(p, "geyser_hits") == 0,
                       "nobody hit by a Geyser eruption", unread), most, "geyser_hits"),
        g.ratio(runs, did("nazjar", lambda p: _m(p, "shock_interrupts") >= 1), 8, "Shock Blast interrupted", unread),
        g.shown(_begun(runs, "ulthok", "fissure_casts", lambda p: _m(p, "fissure_streak_s_max") < 3,
                       "nobody in Dark Fissure 3 s in a row", unread), most, "fissure_streak_s_max"),
        _every_kill(runs, "ghursha",
                    lambda p: lo <= _m(p, "erunak_release_pct") <= hi and _m(p, "erunak_friendly") == 1,
                    f"Erunak let go at {lo}-{hi}%, then friendly", unread),
        g.shown(_begun(runs, "ghursha", "absorb_casts", lambda p: _m(p, "absorb_heal_pct") < 5,
                       "Absorb Magic healed under 5%", unread), most, "absorb_heal_pct"),
        _enslaves_timed(his, unread),
        *_enslave_hidden(runs),
        g.ratio(runs, did("ghursha", lambda p: _m(p, "agony_interrupts") >= 1), 8, "Unrelenting Agony interrupted",
                unread),
        _ozumat_end(runs, unread),
        _enslaves(his, unread),
        _reached(runs, "nazjar", "ghursha", "ozumat"), *left,
    ]


def _reach(runs: list[_Parsed], unread: int):
    """A kill with no damage dealer alive at the last second before the beaten blow has no reach reading and is no
    miss toward O2; its phase 3 time is still read (PM 2026-12-21)."""
    kills = _killed(runs, "ozumat")
    if not kills:
        return [(None, "no Ozumat kill")]
    lost = [p for p in runs if _lost(p, "ozumat")]
    read = [p for p in kills if _m(p, "p3_dealers") >= 1]
    blind = [p for p in kills if _m(p, "p3_dealers") == 0]
    misses = sum(1 for p in read if _m(p, "p3_dealers_hit") != _m(p, "p3_dealers") or _m(p, "p3_ms") > P3_LIMIT_MS)
    timeless = sum(1 for p in read if _m(p, "p3_dealers_hit") == _m(p, "p3_dealers") and not _m(p, "p3_ms"))
    slow = sum(1 for p in blind if _m(p, "p3_ms") > P3_LIMIT_MS)
    detail = (f"{len(read) - misses}/{len(read)} Ozumat kills with every dealer on him in phase 3 within "
              f"{P3_LIMIT_MS // 1000} s")
    if blind:
        detail += f"; {len(blind)} with no dealer left, no reach reading ({slow} past {P3_LIMIT_MS // 1000} s)"
    if timeless:
        detail += f"; {timeless} with dealers in a phase 3 of 0 ms, no reading"
    if misses >= O2_AT:
        detail += f"; {misses} misses: O1 out, build O2"
    return [(False if misses or slow else None if blind or timeless or unread or lost else True,
             detail + _lost_note(lost, "ozumat")), _reached(runs, "ozumat")]


def _fought(p: _Parsed, boss: str) -> bool:
    """Whether the run fought a boss: any line that names him or a mob of his, torn or not, its mask or a count of his
    pulls says so."""
    return (boss in p.engaged | p.wiped | p.told | set(p.done) or bool(_m(p, "done_mask") >> BOSSES.index(boss) & 1)
            or any(_m(p, k) for k in COUNTED.get(boss, ())))


def _past(p: _Parsed, key: str) -> str:
    """The first thing at or behind this step of COURSE that the run tells of beside its count, or may have told of in
    a line that can't be read, or nothing: its log before dungeon-clear's record."""
    behind = COURSE[COURSE.index(key):]
    for step in behind:
        if step in BOSSES and _fought(p, step):
            return f"{step} was fought"
        if any(_m(p, k) is None for k in COUNTED.get(step, ())):
            return f"a count of {step}'s cannot be read"
        if step not in BOSSES and _m(p, step) is None:
            return f"its {step} cannot be read"
        if step not in BOSSES and _m(p, step):
            return f"its {step} reads {_m(p, step)}"
        if step in p.told or any(proves == step and any(re.search(rf"(?:^|\s)(?:{line})(?:\s|$)", x)
                                                        for x in p.run.lines) for line, proves in TOLD):
            return f"a line of its log proves {step}"
        if step == "sentry4_dead" and sum(1 for x in p.run.lines if SENTRY_DIED.search(x)) >= SENTRIES:
            return f"{SENTRIES} sentries died"
    for entry in sorted(g.met(p.run.record)):
        if MET.get(entry) in behind:
            return f"dungeon-clear's record names {entry}"
    if p.killed is not None and any(p.killed >= n for step, n in STEPS_DONE.items() if step in behind):
        return f"dungeon-clear's record counts {p.killed} kills and objectives"
    return g.TORN if p.torn else ""


def _every_read(runs: list[_Parsed], unread: int, start: tuple[str, str], ok, label: str, torn=(), closers=()):
    """Rule E for a reading that begins somewhere in the run. `start` is its step of COURSE and why a run without it has
    no reading: one that tells of anything behind it did get there, and is unread. `torn` holds other (without(run),
    why) of an unread run. The runs that never got there are left out by name, and so are those whose party regrouped
    before the `closers` were dead."""
    key, why = start
    everyone = len(runs)
    runs, left = g.before_regroup(runs, *closers)
    without = [p for p in runs if _m(p, key) == 0]
    gone = [p for p in without if not _past(p, key)]
    blank = [(p, f"{why}, though {_past(p, key)}") for p in without if _past(p, key)]
    blank += [(p, w) for p in runs for w in [w for absent, w in torn if absent(p)][:1]]
    out = {id(p) for p in without} | {id(p) for p, _ in blank}
    verdict, detail = g.every([p for p in runs if id(p) not in out], ok, label, unread + len(blank))
    if blank:
        detail += "; no reading in " + ", ".join(f"run {p.number} ({w})" for p, w in blank)
    there = SET_82 - unread - len(gone) - (everyone - len(runs))
    named = ", not " + ", ".join(f"run {p.number} ({why})" for p in gone) if gone else ""
    return [(verdict, detail), (True if there >= REACHED_NEED else None,
                                f"{there} of {SET_82} runs got there (needs {REACHED_NEED}){named}"), *left]


def _door1(runs: list[_Parsed], unread: int):
    """C1 reads every run. The samples begin with the first invaders, before the first boss: a run without one has lost
    them, or it ended before any fight, and then no other bar on a fight can read it either. Only a run whose party
    regrouped is left out, beside nine others: its invaders come until the end."""
    runs, left = g.before_regroup(runs, need=REACHED_NEED)
    blank = [p for p in runs if not _m(p, "door1_samples")]
    verdict, detail = g.every([p for p in runs if _m(p, "door1_samples")], lambda p: _m(p, "door1_shut") == 0,
                              "door 1 open at every sample", unread + len(blank))
    if blank:
        detail += "; no reading in " + ", ".join(f"run {p.number} (no door 1 sample)" for p in blank)
    return [(verdict, detail), *left]


def _ulthok(most: dict, both: list[_Parsed]):
    """C2. That no stall was read between the two says something only where dungeon-clear was read there, and where a
    stall is found at all (g.stalls, over `both` sets)."""
    def parts(runs: list[_Parsed], unread: int):
        def ok(p):
            return (_m(p, "ulthok_summoned") == 1 and _m(p, "ulthok_after_defense_ms") <= 60000
                    and _m(p, "stalls_before_ulthok") == 0)
        unseen = (lambda p: (_m(p, "defense_used") and (_m(p, "before_ulthok_samples") or 0) < BEFORE_ULTHOK_S
                             and ok(p)), f"dungeon-clear not read for {BEFORE_ULTHOK_S} s before Ulthok")
        verdict, *there = _every_read(runs, unread, ("defense_used", "the defense system never used"), ok,
                                      "Ulthok summoned within 60 s of the defense system, no dc stall between",
                                      (unseen,), ("ulthok",))
        return [g.stalls(verdict, most, both), *there]
    return parts


def _door4(s4: Gate):
    def parts(runs: list[_Parsed], unread: int):
        def ok(p):
            return (_m(p, "door4_opened") == 1 and _m(p, "door4_after_ms") <= 2000 and _m(p, "corruptions_65s") == 0
                    and _m(p, "corruptions_120s") == 0 and _m(p, "corruptions_new") == 0)
        # What such a run shows by then can still break the bar.
        closed = (lambda p: _m(p, "sentry4_dead") and not _m(p, "corruptions_read") and ok(p),
                  "closed before the corruptions' 120 s reading")
        unseen = (lambda p: _m(p, "sentry4_dead") and not _m(p, "corruptions_before_max") and ok(p),
                  "no corruption seen before door 4 opened")  # so none could have been found after it
        return _every_read(runs, unread, ("sentry4_dead", "the fourth sentry never died"), ok,
                           "door 4 open on the fourth sentry, no corruption left or new", (closed, unseen)) + [
            ({"pass": True, "fail": False}.get(s4.verdict), s4.detail)]
    return parts


def _sentries(stimuli: dict):
    """S4's line after the restart, and its prep's: written only when door 4 stayed shut, which is the fail."""
    after, why = _stim(stimuli, "sentries")
    lines = [line for line in stimuli.get("sentries-prep", []) if STIM_TAG in line]
    prep, prep_why = _stim({"sentries": lines}, "sentries") if lines else ([], "")
    rows = [*(after or []), *(prep or [])]
    good = sum(1 for s in rows if s["door4_open"] == 1 and s["corruptions"] == 0)
    detail = f"S4: door 4 open and no corruption after the restart in {good}/{len(rows)}"
    if good < len(rows):
        return False, detail
    if after is None:
        return None, why + (" after the restart" if prep else "")
    return (None, f"the prep's {prep_why}") if prep is None else (True, detail)


def _neptulon(runs: list[_Parsed], unread: int):
    kills = [r["min_pct"] for p in runs for r in p.neptulon if r["result"] == "kill"]
    wipes = [r["min_pct"] for p in runs for r in p.neptulon if r["result"] == "wipe"]
    him = 1 << BOSSES.index("ozumat")

    def lost(p):
        """The mask names a kill without its lines, or there is none to tell or to believe, or another line tells of
        him."""
        return "ozumat" not in {*p.done, *g.late(p)} and (
            "mech" in p.bad or p.mech.get("done_mask", him) & him or _lost(p, "ozumat"))
    unread += sum(1 for p in runs if lost(p))
    if not kills:
        return [(None, "no Ozumat kill")]
    above = min(kills) >= NEPTULON_FLOOR_PCT
    return [(above if not above or not unread else None,
             f"Neptulon's lowest in a kill {min(kills)}% (fails under {NEPTULON_FLOOR_PCT}: then R14), "
             f"kills {len(kills)}" + (f", {unread} unread" if unread else "")),
            _reached(runs, "ozumat"),
            (True, f"lowest in a wipe {min(wipes)}%, wipes {len(wipes)}" if wipes else "no wipe")]


def _charm(runs: list[_Parsed], unread: int):
    """Nobody charmed at any of his ends could not have stayed charmed after one: no data (PM 2026-12-24, rule A). No
    more could they in a set whose lines tell of no pull of his, unless one shows a member still charmed."""
    runs, left = g.before_regroup(runs, "ghursha")
    if not unread and not any("ghursha" in p.engaged or _m(p, "charm_after_ms_max") > 2000 for p in runs):
        return [(None, "no run reached Ghur'sha"), *left]
    verdict, detail = g.every(runs, lambda p: _m(p, "charm_after_ms_max") <= 2000,
                              "nobody charmed 2 s after Ghur'sha's death, a wipe or an evade", unread)
    fought = sum(1 for p in runs if "ghursha" in p.engaged)
    parts = [(True if fought >= REACHED_NEED else None,
              f"Ghur'sha fought in {fought}/{SET_82} (needs {REACHED_NEED})")]
    seen = [_m(p, "charmed_at_end") for p in runs]
    if None in seen:
        parts.append((None, f"who was charmed as he ended not read in {seen.count(None)}"))
    else:
        charmed = sum(seen)
        parts.append((True, f"{charmed} charmed as he ended") if charmed else
                     (None, "nobody charmed as Ghur'sha ended"))
    return [(verdict, detail), *parts, *left]


def _flat(runs: list[_Parsed]) -> Gate:
    why = g.problem(runs, SET_82, ("flat",))
    if why:
        return Gate("C6", "no data", why)
    seen: dict[int, set[int]] = {s: set() for s in FLAT_SPELLS}
    for p in runs:
        for f in p.flats:
            if f["spell"] in seen:
                seen[f["spell"]].add(f["amount"])
    return Gate("C6", "report", " ".join(f"{s}=" + (",".join(str(a) for a in sorted(v)) if v else "none")
                                         for s, v in seen.items()))


def _reach_seen(runs: list[_Parsed]) -> Gate:
    why = g.problem(runs, SET_82, ("encounter", "mech"))
    if why:
        return Gate("C7", "no data", why)
    seen = sorted({_m(p, "ozumat_reach") for p in _killed(runs, "ozumat")})
    return Gate("C7", "report", "Ozumat's reach in phase 3: " + (", ".join(f"{r:.2f}" for r in seen) or "no kill"))


def _stim(stimuli: dict, name: str) -> tuple[list[dict] | None, str]:
    rows, why = g.stim(stimuli, name, STIM_TAG, {name: _whole(STIM[name])}, XP_LEVEL, BOSSES)
    if rows is None:
        return None, why
    return [row | _apart(fields, STIM[name]) for row, fields in zip(rows, g.raw(stimuli[name], STIM_TAG))], why


def _wipe_restart(stimuli: dict) -> Gate:
    parts = []
    wipes, why = _stim(stimuli, "wipe")
    if wipes is None:
        parts.append((None, why))
    else:
        back = [s for s in wipes if s["gossip_back_ms"] <= 60000 and s["phase2"] == 1]
        over, blind = (sum(1 for s in wipes if s["left_over"] == v) for v in (1, None))
        good = sum(1 for s in back if s["left_over"] == 0)
        ok = False if over or len(back) < len(wipes) else None if blind else True
        parts.append((ok, f"S1: gossip back in 60 s and phase 2 again in {good}/{len(wipes)}"
                          + (f", Ozumat left over from the wipe in {over}" if over else "")
                          + (f", left_over not read in {blind}" if blind else "")))
    restarts, why = _stim(stimuli, "restart")
    if restarts is None:
        parts.append((None, why))
    else:
        good = sum(1 for s in restarts if s["ulthok_summoned"] == 1 and s["engaged"] == 1)
        # A forced pull is printed, never a bar (PM 2026-12-24, rule G); one that cannot be read is no pass.
        forced, blind = (sum(1 for s in restarts if s["forced"] == v) for v in (1, None))
        ok = False if good < len(restarts) else None if blind else True
        parts.append((ok, f"S2: Ulthok summoned and engaged in {good}/{len(restarts)}, {forced} by a forced pull"
                          + (f", forced not read in {blind}" if blind else "")))
    return g.gate("G8", parts, fail_first=True)


def _quick_kill(stimuli: dict) -> Gate:
    """S3: the quick kills, and the two units that never fight showing they don't heal themselves. Either failing fails
    the bar whatever the other could not read."""
    return g.gate("G9", [_quick_kills(stimuli), _regen(stimuli)], fail_first=True)


def _regen(stimuli: dict):
    """A sapper and Ozumat, each halved and read at least REGEN_READ_MS later (PM 2026-12-24): a creature out of combat
    gives itself a third of its health every two seconds, unless its script stops that. Health that went up fails."""
    rows, unread = [], []
    for line in stimuli.get("quickkill", []):
        try:
            rows += _rows([line], REGEN_TAG, REGEN)
        except Malformed as e:
            unread.append(str(e))
    healed = [r for r in rows if r["after"] > r["half"]]
    if healed:
        return False, ", ".join(f"{r['unit']} healed itself: {r['half']} to {r['after']} of {r['max']} in {r['ms']} ms"
                                for r in healed)
    for unit in REGEN_UNITS:
        mine = [r for r in rows if r["unit"] == unit]
        if not mine:
            unread.append(f"{unit} not read for healing itself")
        elif any(r["half"] != r["max"] // 2 or not r["after"] or r["ms"] < REGEN_READ_MS for r in mine):
            unread.append(f"{unit} read dead, not halved or too soon")
    if unread:
        return None, ", ".join(unread)
    return True, f"halved and read {REGEN_READ_MS // 1000} s later, neither healed itself: " + " ".join(
        f"{r['unit']}={r['half']}->{r['after']}" for r in rows)


def _quick_kills(stimuli: dict):
    """One quick kill of each boss (PM 2026-12-21: four runs). A kill past QUICK_KILL_MS is no quick kill and reads
    nothing; a quick kill that left an aura fails the bar whatever else is missing."""
    rows, why = _stim(stimuli, "quickkill")
    if rows is None:
        return None, why
    quick = [s for s in rows if s["kill_ms"] <= QUICK_KILL_MS]
    left = {b: max((s["auras_left"] for s in quick if s["boss"] == b), default=0) for b in BOSSES}
    detail = (f"{len(quick)} of {len(rows)} kills within {QUICK_KILL_MS // 1000} s, most auras left: "
              + " ".join(f"{b}={n}" for b, n in left.items()))
    if any(left.values()):
        return False, detail
    if sorted(s["boss"] for s in quick) != sorted(BOSSES) or len(rows) != len(BOSSES):
        missing = [b for b in BOSSES if b not in {s["boss"] for s in quick}]
        return None, (f"S3 needs one quick kill of each boss, {len(BOSSES)} in all"
                      + (f"; none of {', '.join(missing)}" if missing else "") + f"; {detail}")
    return True, detail


def _xp(stimuli: dict) -> Gate:
    """The share as if five were alive inside 30-36%, for every member alive at every paid kill (the owner's decision of
    2026-12-24): the core pays the living more while a member is dead. What each was paid is printed, and so are those
    left out. The lines name five different members; a missing one's, or a line with anything unread, is no data,
    unless a judged one already fails, and with nobody to judge the bar is no data."""
    rows, torn = [], []
    for line in stimuli.get("xp", ()):
        got, why = _stim({"xp": [line]}, "xp")
        if got:
            rows += got
        elif STIM_TAG in line:
            torn.append(why)
    if not rows:
        return g.xp(None, torn[0] if torn else "no xp stimulus", "G10")
    members = {r["member"] for r in rows}

    def share(r):
        return f"{100 * r['gained'] / r['needed']:.3f}%"
    alive = [r for r in rows if r["missed"] == 0]
    missed = [r for r in rows if r["missed"]]
    read = [{**r, "gained": r["gained5"]} for r in alive if r["gained5"] is not None]
    five = g.xp(read or None, "no share of five to judge" if alive else "nobody was alive at every paid kill", "G10")
    parts = [five.detail] + ([f"paid {' '.join(map(share, alive))}"] if alive else [])
    unread = {name: sum(1 for r in rows if r[key] is None) for name, key in (
        ("share of five", "gained5"), ("missed kills", "missed"), ("paying kills", "paying_kills"))}
    problems = torn + [f"no {name} in {n} of {len(rows)} lines" for name, n in unread.items() if n]
    if len(rows) != len(XP_MEMBERS) or members != XP_MEMBERS:
        problems.append(f"xp lines for {len(XP_MEMBERS & members)} of {len(XP_MEMBERS)} members ({len(rows)} lines)")
    parts += problems
    if missed:
        of = sorted({r["paying_kills"] for r in rows if r["paying_kills"] is not None})
        parts.append("left out, paid kills missed" + (f" of {'/'.join(map(str, of))}" if of else "") + ": "
                     + ", ".join(f"{share(r)} {r['missed']}" for r in missed))
    return Gate("G10", "no data" if problems and five.verdict == "pass" else five.verdict, "; ".join(parts))


def _elevator(stimuli: dict) -> Gate:
    rows, why = _stim(stimuli, "elevator")
    if rows is None:
        return Gate("G11", "no data", why)
    good = sum(1 for s in rows if s["reached"] == s["members"] and s["slowest_ms"] <= 30000)
    return Gate("G11", "pass" if good == len(rows) else "fail",
                f"every member upstairs within 30 s of the leader in {good}/{len(rows)}")


def shows(line: str) -> dict[str, float]:
    """What a whole mech line shows to be above 0 (gate rule H)."""
    if g.whole_line(line, "dojo_tott_mech"):
        with contextlib.suppress(Malformed):
            row, = _rows([line], "dojo_tott_mech", MECH)
            return {name: row[name] for name in COUNTERS if row[name]}
    return {}


# S1 pulls Ozumat twice, S3 each boss once, S2 Ul'thok after the restart. The preps kill Naz'jar without a fight.
INSTANCE = g.Instance(
    tags=("dojo_tott_open", "dojo_tott_mech"), shows=shows, end="dojo_tott_end", fields=g.PULL_END, bosses=BOSSES,
    engaged={"wipe": (("ozumat", "ozumat"),), "quickkill": tuple((boss,) for boss in BOSSES), "restart-prep": ((),),
            "restart": (("ulthok",),), "sentries-prep": ((),), "sentries": ((),), "elevator": ((),)},
    reads={"G8": ("wipe", "restart-prep", "restart"), "G9": ("quickkill",), "G11": ("elevator",),
           "C3-S4": ("sentries-prep", "sentries")})


def stimulus_gates(stimuli: dict[str, list[str]]) -> list[Gate]:
    """G8, G9, G10, G11 and C3's S4 half (C3-S4) from the stimuli's lines and their instances' alone: the stimulus
    runner's verdicts."""
    ok, why = _sentries(stimuli)
    s4 = Gate("C3-S4", "no data" if ok is None else "pass" if ok else "fail", why)
    return g.ended([_wipe_restart(stimuli), _quick_kill(stimuli), _xp(stimuli), _elevator(stimuli), s4], stimuli,
                   INSTANCE)


def xp_lines(runs: list[Run], cap: int) -> tuple[list[str], str]:
    """S5's xp lines for judge()'s stimuli["xp"], from the runs' spans (gates.xp_lines)."""
    return g.xp_lines(runs, cap, STIM_TAG, XP_LEVEL)


def judge(set_82: list[Run], set_80: list[Run], stimuli: dict[str, list[str]], boot: Boot | tuple[Boot, ...] | None,
          ids: LoadIds, counts: dict[str, int] | None = None, named=()) -> list[Gate]:
    """Every gate, in ORDER. Set A (level 82) judges everything but G3; set B (level 80) judges G3 only. `counts` are
    the installed rows' sizes the dry run printed (G1). `named`: whole lines of the stimuli's instances, which only
    show that a counter counts."""
    a = [_Parsed.of(r, i) for i, r in enumerate(set_82, 1)]
    a = g.leave_out_early(a, BOSSES[0], _Parsed.before_nazjar, lambda p, early: _Parsed.of(p.run, p.number, early))
    b = [_Parsed.of(r, i) for i, r in enumerate(set_80, 1)]
    most = g.seen(a + b, stimuli, shows, named)
    stim = {gate.name: gate for gate in stimulus_gates(stimuli)}

    def gates_of(a, b):
        return {
            "G1": g.load(boot, ids, counts, MAP, LABEL),
            "G2": g.clears("G2", a, SET_82, CLEARS_82, True), "G3": g.clears("G3", b, SET_80, CLEARS_80, True),
            "G4": _set_gate("G4", a, ("encounter",),
                            lambda rs: g.fight_length(rs, BOSSES, WINDOWS_MS, MIN_KILL_MS, FLOORS_MS)),
            "G5": g.ends(_set_gate("G5", a, ("record", "encounter", "mech"), lambda rs: g.deaths(rs, BOSSES)), a, "tott",
                         BOSSES),
            "G6": _set_gate("G6", a, ("encounter", "fight"), lambda rs: g.not_trivial(rs, TOUGH, TOUGH_NEED)),
            "G7": _set_gate("G7", a, ("encounter", "fight", "mech", "agony"),
                            lambda rs, unread: _mechanics(rs, unread, most), True),
            **{name: stim[name] for name in ("G8", "G9", "G10", "G11")},
            "G12": _set_gate("G12", a, ("encounter", "fight", "mech"), _reach, True),
            "C1": _set_gate("C1", a, ("mech",), _door1, True),
            "C2": _set_gate("C2", a, ("encounter", "mech"), _ulthok(most, a + b), True),
            "C3": _set_gate("C3", a, ("encounter", "mech"), _door4(stim["C3-S4"]), True),
            "C4": _set_gate("C4", a, ("encounter", "fight", "neptulon"), _neptulon, True),
            "C5": _set_gate("C5", a, ("encounter", "mech"), _charm, True),
            "C6": _flat(a), "C7": _reach_seen(a),
        }
    gates = g.after_regroups(gates_of, (a, b), ENTRIES)
    return g.both_say([gates[n] for n in ORDER], a, LEAVES, _unproven)
