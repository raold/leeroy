"""`realm vp-stim`: the Vortex Pinnacle gate's in-world stimuli (Task 9, task9-stim-design.md and the PM's rulings of
2026-12-24) on a stopped dojo realm with mod-leeroy off, through the shared runner (stim.py), judged from their lines
(vortex_pinnacle.stimulus_gates).

The native stimulus (modules/mod-dojo/src/Runtime/DojoVortexPinnacleStimulus.cpp, `dojo vp`) runs three boots. The
first: S4's quick kill of each boss, S1-S3's wipes, then S5's first prep, which kills some of Ertan's trash before and
after him and logs the fixture out on C. The second: S5's restart into that instance, then the prep at Altairus. The
third: that restart, then the stimuli with playerbots, whose cleanup is the longest: S10's catch boxes, S8's gale, S7's
followers. S6 is no stimulus: it is the sets' clear at level 83.

S9, the way back to Asaad after a wipe, is a dungeon-clear run. It waits for that dungeon's route and then gets a boot
of its own. Until then no line speaks for it, C4 has no data and no report of these stimuli passes.

The judge reads lines the stimulus doesn't write, in their order among its own: the instance's vp_slipstream and
vp_catch in S5, S7 and S10, and in every stimulus with a pull the instance's vp_encounter and the observer's
dojo_vp_end, without which the pull is unknown. Hence LOG_TAGS: each stimulus is judged on its span of its boot's
Server.log. And a restart counts against what its prep left, the dead by spawn id, which only the prep knows: hence
`carry`.

All three bosses are rows of the map without a Reset of their own, so BOSS_RESET alone keeps a late first Reset off a
pull the stimuli start. They replay area triggers through the receive loop and teleport the fixture near with its
answer kept, as the Stonecore's do."""

import time  # noqa: F401  (stim's clock, patched through this module as the other stimuli's are)
from dataclasses import replace

from . import mysql, offline, presence, raids, stonecore_stim, vortex_pinnacle, world  # noqa: F401  (stim's, likewise)
from .found_run import OVERLAY
from .stim import PREPARED, Dungeon
from .stim import run as run_dungeon

NATIVE = "DojoVortexPinnacleStimulus.cpp"
BOSS_RESET = replace(stonecore_stim.BOSS_RESET, why=f"the pulls {NATIVE} starts on bosses of freshly loaded grids, "
                                                    "which a boss's late first Reset must leave alone")
RECEIVE_LOOP = replace(stonecore_stim.RECEIVE_LOOP, why=f"the replay of its in-world calls in {NATIVE}")
NEAR_TELEPORT = replace(stonecore_stim.NEAR_TELEPORT, why=f"NearTo in {NATIVE}, a player's NearTeleportTo with its "
                                                          "answer kept")
CORE_PINS = (RECEIVE_LOOP, NEAR_TELEPORT, BOSS_RESET)

FIRST_BOOT = (tuple(("quickkill", boss) for boss in vortex_pinnacle.BOSSES)
              + tuple(("wipe", boss) for boss in vortex_pinnacle.BOSSES) + (("restart-prep", "ertan"),))
SECOND_BOOT = (("restart", PREPARED), ("restart-prep", "altairus"))
THIRD_BOOT = (("restart", PREPARED), ("box", None), ("gale", None), ("followers", None))
SESSIONS = ("first", "ertan-restart", "altairus-restart")  # each boot's directory for its native logs
NOT_RUN = ("reentry",)  # S9, until the dungeon-clear route
LOG_TAGS = (vortex_pinnacle.STIM_TAG, vortex_pinnacle.STEP_TAG, vortex_pinnacle.SLIP_TAG, vortex_pinnacle.CATCH_TAG,
            vortex_pinnacle.ENCOUNTER_TAG, vortex_pinnacle.END_TAG)
STIMULUS_DEADLINE_S = 480  # the native's own deadline (TrialMs), cleanup, the far teleport home
SLUGS = ("vortex-pinnacle", "vortex-pinnacle-creatures")
PRESENCE_GAP_S = 300  # each boot reads the live realm twice, 5 min apart

DUNGEON = Dungeon(key="vp", label="Vortex Pinnacle", sessions=(FIRST_BOOT, SECOND_BOOT, THIRD_BOOT),
                  session_names=SESSIONS, gates=vortex_pinnacle.STIM_GATES, judge=vortex_pinnacle.stimulus_gates,
                  scope="S1-S5, S7, S8 and S10: G8, G9, G11, C9 and the stimulus halves of C2 and C3; S9 is not run "
                        "until the dungeon-clear route exists, so C4 has no data; G10 comes from S6's clear at level "
                        "83 in the sets",
                  overlay=OVERLAY, deadline_s=STIMULUS_DEADLINE_S, core_pins=CORE_PINS, slugs=SLUGS,
                  presence_gap_s=PRESENCE_GAP_S, live_guards=True, log_tags=LOG_TAGS, carry=True,
                  hits=tuple(sorted(vortex_pinnacle.HIT_SPELLS)))


def run(layout, log=print):
    return run_dungeon(layout, DUNGEON, log)
