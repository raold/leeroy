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
Throne of the Tides' elevator does: the same RECEIVE_LOOP pin refuses the run when the core changes that loop. Its
placements are a player's Unit::NearTeleportTo with the answer kept (NearTo), pinned the same way (#716 review r1 M5).

Before the fixture it refuses a dojo world without the spell layer (jade-serpent-spells.sql's spell_dbc rows) or
whose creatures file holds other than the 10 Bottom volley triggers Mari's stand counts on (#716 review r1 I1, M4)."""

import time  # noqa: F401  (stim's clock: test_tjs_stim patches it through this module)
from dataclasses import replace

from . import mysql, offline, presence, raids, tjs, world  # noqa: F401  (stim's modules, patched the same way)
from .found_run import OVERLAY
from .stim import PREPARED, CorePin, Dungeon, RowCount
from .stim import run as run_dungeon
from .tott_stim import RECEIVE_LOOP as TOTT_RECEIVE_LOOP

FIRST_BOOT = ((("wipe", None),) + tuple(("quickkill", b) for b in tjs.BOSSES)
              + tuple(("lorewalker-wipe", c) for c in tjs.CASES) + (("s7", "a"), ("s7", "b"), ("restart-prep", None)))
SECOND_BOOT = (("restart", PREPARED), ("figments", None), ("entrance", None))
SESSIONS = ("before-restart", "restart")  # each boot's directory for its native logs
STIMULUS_DEADLINE_S = 480  # the native's own 360 s, cleanup, the far teleport home
DEADLINES = ((("lorewalker-wipe", "scroll-decay"), 600),)  # the Scroll's corpse's 310 s, then the case
RECEIVE_LOOP = replace(TOTT_RECEIVE_LOOP, why="the replay of its in-world calls in DojoTjsStimulus.cpp")
NEAR_TELEPORT = CorePin(path="src/server/game/Entities/Unit/Unit.cpp",
                        start="void Unit::NearTeleportTo(float x, float y, float z, float orientation",
                        end="void Unit::SendTameFailure(uint8 result)",
                        sha256="45a5c17ec469b2bf6c505715cfd44df03a23229a35050b734809ab1afb1cd589",
                        why="NearTo in DojoTjsStimulus.cpp, a player's NearTeleportTo with its answer kept")
SLUGS = ("temple-of-the-jade-serpent", "temple-of-the-jade-serpent-creatures")
SPELL_SLUGS = ("jade-serpent-spells",)
HYDROLANCE_TRIGGERS = 10  # the runtime's StandTriggers: npc 56542 on map 960
TRIGGERS = RowCount(slug=SLUGS[1], table="creature", where=(("id", 56542), ("map", 960)), count=HYDROLANCE_TRIGGERS,
                    why="Wise Mari's Bottom volley triggers the runtime's StandTriggers counts on")

DUNGEON = Dungeon(key="tjs", label="TJS", sessions=(FIRST_BOOT, SECOND_BOOT), session_names=SESSIONS,
                  gates=tjs.STIM_GATES, judge=tjs.stimulus_gates, instance=tjs.INSTANCE,
                  scope="S1-S7: G7's S7 and S5 clauses, G8, G9, G11, C1's restart and Scroll clauses, C2's restart "
                        "clause, C4 and C8 at S5",
                  overlay=OVERLAY, deadline_s=STIMULUS_DEADLINE_S, core_pins=(RECEIVE_LOOP, NEAR_TELEPORT),
                  deadlines=DEADLINES, slugs=SLUGS, spell_slugs=SPELL_SLUGS, counts=(TRIGGERS,), names_ends=True,
                  hits=tuple(sorted(set(tjs.HIT_SPELLS) - {0} | {tjs.NOTHINGNESS})))  # 0 is the Sha's melee


def run(layout, log=print):
    return run_dungeon(layout, DUNGEON, log)
