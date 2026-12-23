"""The Stonecore gate's judge: the registered bars (stonecore-plan.md "Dojo gate: REGISTERED", with the PM's fills of
2026-12-23), read as task9-prereg.md pins them: R1-R12, the line contract, the reading table and the PM's rulings of
2026-12-23. Set A is ten runs at 84 (G2, G4-G7, C1-C5, C6, C8-C10, the watch lines), set B five at 82 (G3, C8), S5's
clear at 83 (G10), and S1-S8 the stimuli (G8, G9, G11, C2b, C5b, C7).

Red skeleton: the constants are the registration's and Task 3's; the judge follows."""

from __future__ import annotations

from .gates import Boot, Gate, LoadIds, Run

MAP = 725
LABEL = "the Stonecore"
BOSSES = ("corborus", "slabhide", "ozruk", "azil")  # the instance's encounter numbers 0-3 (Stonecore.h, DATA_*)
ENCOUNTER_TAG = "sc_encounter"  # mod-leeroy's line (LeeroyStonecorePolicy.cpp EncounterLine, #713)

ORDER = tuple(f"G{i}" for i in range(1, 12)) + ("C1", "C2", "C2b", "C3", "C4", "C5", "C5b", "C6", "C7", "C8", "C9",
                                                "C10", "W")
STIM_GATES = ("G8", "G9", "G11", "C2b", "C5b", "C7")

SET_84, CLEARS_84 = 10, 9
SET_82, CLEARS_82 = 5, 3
CLEAR_LIMIT_S = 3000
ALL_DONE = 0b1111
WINDOWS_MS = {"corborus": (90000, 220000), "slabhide": (120000, 300000), "ozruk": (120000, 280000),
              "azil": (95000, 250000)}
MIN_KILL_MS = 30000
WIPES_MAX = 2
TOUGH_NEED, TOUGH_PCT_S = 2, 2.0
ROW_NEED = 8  # G7's "in >= 8/10"
FOLLOWER_NEED = 9  # C4's "no wipe in >= 9/10"
STREAK_S = 3  # G7 Azil: Gravity Well "3 s in a row" (R6)
WALLS_CLOSED_MS, WALLS_OPEN_MS = 6000, 2000  # C3
XP_LEVEL = 83
XP_NEEDED = 1738600  # level 83's XP
XP_RANGE = (521580, 625896)  # 30-36% of it
XP_MEMBERS = frozenset(range(1, 6))

QUICK_KILL_MS = 5000  # G9
BACK_MS = 40000  # G8 S1/S2 and C5b: summoned again, or back, within 40 s
SPOT_YD = 5.0  # G8, G11 and C5b: at the respawn spot (P6)
S2_WALLS_MS = 2000  # G8 S2: the rock walls open within 2 s of the wipe
FOLLOWERS_GONE_MS = 10000  # C5b
INTO_P2_MS = 20000  # S8: the wipe at least 20 s into her phase 2 (P9)
TELEPORT_MEMBERS, TELEPORT_MS = 4, 30000  # C7 (S6)
REENTRY_MS, SAMPLE_MS = 2000, 200  # M4: back inside within 2 s, read from 200 ms samples (P2)

# C8 (P7): Task 3's batch on main (modules/mod-leeroy/tools/level90_items/stonecore.json), pinned by the tests.
LOOT = {"corborus": (55792, 55793, 55794, 55796), "slabhide": (55797, 55798, 55799, 55801),
        "ozruk": (55802, 55803, 55804, 55811), "azil": (55812, 55813, 55815, 55817, 55818, 55819, 55820)}
DROPS = {"corborus": 1, "slabhide": 1, "ozruk": 1, "azil": 2}
DROPPED = (52325, 52506, 55822, 58256, 58268, 68197, 68198, 63043)
GOLD_RANGE = (10000, 15000)

# G9: StonecorePolicy::PlayerAuras(boss), and every creature the Stonecore's scripts name, Millhouse and the Gravity
# Well among them (a caster of one of these is a Stonecore creature).
PLAYER_AURAS = {"corborus": (82415, 80028), "slabhide": (), "ozruk": (78859,), "azil": (79345, 79351, 79354, 79332)}
STONECORE_ENTRIES = frozenset((43438, 43214, 42188, 42333, 22515, 43391, 43743, 43242, 43357, 43159, 42189, 42428,
                               42355, 42499))
HOOKS = {76: "corborus", 77: "slabhide"}  # dc 0017's intro hooks (R11)


def stimulus_gates(stimuli: dict[str, list[str]]) -> list[Gate]:
    raise NotImplementedError("Stonecore Task 9: the stimulus gates")


def cleared(run: Run) -> bool | None:
    raise NotImplementedError("Stonecore Task 9: a clear")


def judge(set_84: list[Run], set_82: list[Run], clear_83: list[Run], stimuli: dict[str, list[str]],
          boot: Boot | tuple[Boot, ...] | None, ids: LoadIds, counts: dict[str, int] | None = None,
          items: frozenset[int] | None = None) -> list[Gate]:
    raise NotImplementedError("Stonecore Task 9: the judge")
