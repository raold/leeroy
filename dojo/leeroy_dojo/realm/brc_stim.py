"""`realm brc-stim`: the Blackrock Caverns gate's in-world stimuli (brc-dojo-gate S1-S4) on a stopped dojo realm.

The native stimulus (modules/mod-dojo/src/Runtime/DojoBrcStimulus.cpp, `dojo brc`) runs each one with the human fixture
alone in a fresh normal instance of map 645, mod-leeroy off (its Blackrock Caverns scripts are registered whatever its
switch says): S1 wipe, S3 a quick kill of each boss, S4 the puppy, then S2's restart-prep, which leaves the fixture
saved in an instance with Obsidius' wardens dead. The worldserver is restarted, and S2's restart takes the fixture back
into that instance. Before each boot the live realm must read 0 players (presence.owner_offline), and each session's
native logs are kept in their own directory before the next boot overwrites them. G8, G9 and C8 are judged from their
lines (brc.stimulus_gates); G10 is S5's clear at level 81 in the sets, whose xp lines brc.xp_lines takes from the runs.
The report is always written."""

import time  # noqa: F401  (stim's clock: test_brc_stim patches it through this module)

from . import brc, mysql, offline, presence, raids, world  # noqa: F401  (stim's modules, patched the same way)
from .stim import PREPARED, Dungeon
from .stim import run as run_dungeon

LEEROY_OVERLAY = "brc-foundation-stim"  # the overlay that turns mod-leeroy on for the synthetic guild
BEFORE_RESTART = (("wipe", None),) + tuple(("quickkill", b) for b in brc.BOSSES) + (("puppy", None),
                                                                                      ("restart-prep", None))
GATES = ("G8", "G9", "C8")
SESSIONS = ("before-restart", "after-restart")  # each boot's directory for its native logs
STIMULUS_DEADLINE_S = 300  # the native stimulus's own 180 s, then its cleanup and the far teleport home

DUNGEON = Dungeon(key="brc", label="BRC", sessions=(BEFORE_RESTART, (("restart", PREPARED),)), session_names=SESSIONS,
                  gates=GATES, judge=brc.stimulus_gates, instance=brc.INSTANCE,
                  scope="S1-S4: G8, G9 and C8; G10 comes from S5's clear at level 81 in the sets (brc.xp_lines)",
                  overlay=LEEROY_OVERLAY, deadline_s=STIMULUS_DEADLINE_S,
                  slugs=("blackrock-caverns", "blackrock-caverns-creatures"),
                  # Magma Blast, Berserker Charge, Little Big Flame Breath, Heat Wave, Karsh's Cleave, which is the
                  # original game's, and the Skullcracker's blow, which 75543 triggers
                  hits=(76070, 76030, 76665, 75851, 15284, 75428))


def run(layout, log=print):
    return run_dungeon(layout, DUNGEON, log)
