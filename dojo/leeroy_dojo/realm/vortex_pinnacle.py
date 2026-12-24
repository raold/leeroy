"""The Vortex Pinnacle gate's judge: not built yet. It gives no verdict a bar can mean, so its tests are seen to fail
one by one before the judge is written (task9-prereg.md)."""

from __future__ import annotations

from .gates import Boot, Gate, LoadIds, Run

MAP = 0
BOSSES = ("ertan", "altairus", "asaad")
ORDER = tuple(f"G{i}" for i in range(1, 12)) + tuple(f"C{i}" for i in range(1, 11)) + ("W",)
STIM_GATES = ("G8", "G9", "G11", "C2", "C3", "C4", "C9")
PLAYER_AURAS: dict = {}
LOOT: dict = {}
DROPS: dict = {}
DROPPED = (0,)
OPEN_TAG = MECH_TAG = ""
RUN_FIELDS: tuple = ()
KILL_FIELDS: dict = {}


def _unbuilt(name: str) -> Gate:
    return Gate(name, "unbuilt", "dojo_vp_ unbuilt")


def stimulus_gates(stimuli: dict[str, list[str]]) -> list[Gate]:
    return [_unbuilt(name) for name in STIM_GATES]


def judge(set_84: list[Run], set_82: list[Run], clear_83: list[Run], stimuli: dict[str, list[str]],
          boot: Boot | tuple[Boot, ...] | None, ids: LoadIds, counts: dict[str, int] | None = None,
          items: frozenset[int] | None = None) -> list[Gate]:
    return [_unbuilt(name) for name in ORDER]
