"""`realm tott-stim`: the Throne of the Tides gate's in-world stimuli (S1-S4 and S6) on a stopped dojo realm, through
the shared runner (stim.py) with the Blackrock Caverns stimuli's rules: the human fixture in a fresh normal instance of
map 643 (alone, except S6's four playerbots from the synthetic RNDBOTDOJO account), mod-leeroy off (its Throne of the
Tides scripts are registered whatever its switch says).

The native stimulus (modules/mod-dojo/src/Runtime/DojoTottStimulus.cpp, `dojo tott`) runs three boots. The first: S1's
wipe, S3's quick kill of each boss, and S2's restart-prep, which leaves the fixture saved in an instance whose defense
system is used and Ulthok not yet summoned. The second: S2's restart into that instance, then S4's sentries-prep, which
leaves the fixture saved in another with the four sentries dead. The third: S4's look at door 4 after the restart, then
S6's elevator, last because its party and the fixture's PlayerbotMgr carry the most new cleanup: a failure there costs
no other stimulus. A normal dungeon keeps one saved instance a character, so each prep has its own boot. G8, G9, G11
and C3's S4 half are judged from their lines (tott.stimulus_gates); G10 is S5's clear at level 81 in the sets, whose xp
lines tott.xp_lines takes from the runs.

S6 takes the elevator's up trigger as a client does. The fixture's session has no socket, so WorldSession::Update never
reads its queue, and the native stimulus makes that loop's two in-world calls itself: CanPacketReceive, then the
opcode's handler. RECEIVE_LOOP pins the loop it copies, so a step the core adds there refuses the run."""

import time  # noqa: F401  (stim's clock: test_tott_stim patches it through this module)

from . import mysql, offline, presence, raids, tott, world  # noqa: F401  (stim's modules, patched the same way)
from .found_run import OVERLAY
from .stim import PREPARED, CorePin, Dungeon
from .stim import run as run_dungeon

FIRST_BOOT = (("wipe", None),) + tuple(("quickkill", b) for b in tott.BOSSES) + (("restart-prep", None),)
SESSIONS = ("before-restarts", "defense-restart", "sentries-restart")  # each boot's directory for its native logs
GATES = ("G8", "G9", "G11", "C3-S4")
STIMULUS_DEADLINE_S = 480  # the native's own 360 s (S1 reaches Ozumat's phase 2 twice, 96 s in), cleanup, home
# WorldSession::Update at core 020e207d (WorldSession.cpp:515-574): the receive loop to the end of its in-world branch,
# AntiDOS's evaluation (which the replay skips), then CanPacketReceive and the handler.
RECEIVE_LOOP = CorePin(path="src/server/game/Server/WorldSession.cpp",
                       start="while (m_Socket && _recvQueue.next(packet, updater))",
                       end="case STATUS_LOGGEDIN_OR_RECENTLY_LOGGOUT:",
                       sha256="965bf16de28ea6627393acd900400ca7ce4a4d8af1de8553c1d22c1ada9441b2",
                       why="the replay of its in-world calls in DojoTottStimulus.cpp")

DUNGEON = Dungeon(key="tott", label="ToT",
                  sessions=(FIRST_BOOT, (("restart", PREPARED), ("sentries-prep", None)),
                            (("sentries", PREPARED), ("elevator", None))),
                  session_names=SESSIONS, gates=GATES, judge=tott.stimulus_gates,
                  scope="S1-S4 and S6: G8, G9, G11 and C3's S4 half; G10 comes from S5's clear at level 81 in the "
                        "sets (tott.xp_lines)",
                  overlay=OVERLAY, deadline_s=STIMULUS_DEADLINE_S, core_pins=(RECEIVE_LOOP,),
                  slugs=("throne-of-the-tides", "throne-of-the-tides-creatures"))


def run(layout, log=print):
    return run_dungeon(layout, DUNGEON, log)
