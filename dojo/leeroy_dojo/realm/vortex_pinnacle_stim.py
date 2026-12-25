"""`realm vp-stim`: a stub, for its tests."""

import time  # noqa: F401  (stim's clock, patched through this module as the other stimuli's are)

from . import mysql, offline, presence, raids, world  # noqa: F401  (stim's modules, patched the same way)
from .stim import Dungeon
from .stim import run as run_dungeon

CORE_PINS = ()
SESSIONS = ()
SLUGS = ()
STIMULUS_DEADLINE_S = 1
LOG_TAGS = ()
NOT_RUN = ()
DUNGEON = Dungeon(key="", label="", sessions=((),), session_names=("one",), gates=(), judge=lambda stimuli: [],
                  scope="", overlay="", deadline_s=STIMULUS_DEADLINE_S)


def run(layout, log=print):
    return run_dungeon(layout, DUNGEON, log)
