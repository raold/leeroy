"""`realm tjs-stim`: the Temple of the Jade Serpent gate's in-world stimuli (S1-S7) on a stopped dojo realm, through
the shared runner (stim.py) with the other dungeons' rules: the human fixture in a fresh normal instance of map 960
(alone, except the parties S6 and some others bring from the synthetic RNDBOTDOJO account), mod-leeroy off (its
Temple of the Jade Serpent scripts are registered whatever its switch says).

The native stimulus (modules/mod-dojo/src/Runtime/DojoTjsStimulus.cpp, `dojo tjs`) runs two boots. The first: S1's
wipe at Liu, S3's quick kill of each boss, S4's four Lorewalker wipes, S7's two parts, and S2's restart-prep, which
leaves the fixture saved in an instance with nine courtyard kills. The second: S2's restart into that instance, S5's
figments and S6's entrance, last because its party and the fixture's PlayerbotMgr carry the most new cleanup. Every
gate here is judged from their lines (tjs.stimulus_gates).

The Scroll's slow case waits out its corpse's 310 s before the wipe, so it alone has 600 s (Task 10 design D4).

S6 takes niche 7's trigger and the temple's exit as a client does, replaying WorldSession::Update's in-world calls as
Throne of the Tides' elevator does: the same RECEIVE_LOOP pin refuses the run when the core changes that loop."""

import time  # noqa: F401  (stim's clock: test_tjs_stim patches it through this module)
from dataclasses import replace

from . import mysql, offline, presence, raids, tjs, world  # noqa: F401  (stim's modules, patched the same way)
from .found_run import OVERLAY
from .stim import PREPARED, Dungeon
from .stim import run as run_dungeon
from .tott_stim import RECEIVE_LOOP as TOTT_RECEIVE_LOOP

FIRST_BOOT = ((("wipe", None),) + tuple(("quickkill", b) for b in tjs.BOSSES)
              + tuple(("lorewalker-wipe", c) for c in tjs.CASES) + (("s7", "a"), ("s7", "b"), ("restart-prep", None)))
SECOND_BOOT = (("restart", PREPARED), ("figments", None), ("entrance", None))
SESSIONS = ("before-restart", "restart")  # each boot's directory for its native logs
STIMULUS_DEADLINE_S = 480  # the native's own 360 s, cleanup, the far teleport home
DEADLINES = ((("lorewalker-wipe", "scroll-decay"), 600),)  # the Scroll's corpse's 310 s, then the case
RECEIVE_LOOP = replace(TOTT_RECEIVE_LOOP, why="the replay of its in-world calls in DojoTjsStimulus.cpp")

DUNGEON = Dungeon(key="tjs", label="TJS", sessions=(FIRST_BOOT, SECOND_BOOT), session_names=SESSIONS,
                  gates=tjs.STIM_GATES, judge=tjs.stimulus_gates,
                  scope="S1-S7: G7's S7 clause, G8, G9, G11, C1's restart and Scroll clauses, C2's restart clause, "
                        "C4 and C8 at S5",
                  overlay=OVERLAY, deadline_s=STIMULUS_DEADLINE_S, core_pins=(RECEIVE_LOOP,), deadlines=DEADLINES,
                  slugs=("temple-of-the-jade-serpent", "temple-of-the-jade-serpent-creatures"))


def run(layout, log=print):
    return run_dungeon(layout, DUNGEON, log)
