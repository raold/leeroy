"""The owner movement tap's bridge messages (README.md): native's owner_move batch, at most one
event a second carrying that second's samples as one array per field, and the mind's owner_move
arm for its own connection.

The arm goes only to a hello that lists FEATURE, so an older native is never sent it, and an older
mind, which never arms it, never gets a batch. Positions and ids only."""
from dataclasses import dataclass

from leeroy_mind.protocol import register_command, register_event

FEATURE = "owner_move"
TYPE = "owner_move"
MAX_SAMPLES = 64  # native sends at most 48 (LeeroyOwnerMove.h kMaxBatch)

# A sample's flag bits (`f`), as modules/mod-leeroy/src/Lib/LeeroyOwnerMove.h sets them.
FORWARD, BACKWARD, STRAFE_LEFT, STRAFE_RIGHT, TURN_LEFT, TURN_RIGHT = 1, 2, 4, 8, 16, 32
JUMP, FALLING, SWIMMING, FLYING, WALKING, FACING = 64, 128, 256, 512, 1024, 2048
MOUNTED, COMBAT, PACKET, DEAD, TAXI = 4096, 8192, 16384, 32768, 65536
MOVING = FORWARD | BACKWARD | STRAFE_LEFT | STRAFE_RIGHT | FALLING

_U32, _I64 = (1 << 32) - 1, (1 << 63) - 1
_I32 = (-(1 << 31), (1 << 31) - 1)
# Each sample field and its bounds: server Unix ms, his client's ms (0 for a world-tick read), map,
# centi-yards, milliradians, flag bits, run speed in centi-yards a second, target guid counter and
# creature entry, the spell he is casting.
BOUNDS = {"t": (1, _I64), "ct": (0, _U32), "map": (0, _U32), "x": _I32, "y": _I32, "z": _I32,
          "o": (0, 6283), "f": (0, _U32), "speed": (0, 65535), "target": (0, _U32),
          "target_entry": (0, _U32), "spell": (0, _U32)}
COLUMNS = tuple(BOUNDS)


@dataclass(frozen=True, slots=True)
class OwnerMove:
    ts: int
    guid: int
    seq: int        # 1, 2, ... per worldserver process; a jump is a batch that never arrived
    hz: int
    dropped: int    # samples native kept that did not fit in a batch
    t: tuple[int, ...]
    ct: tuple[int, ...]
    map: tuple[int, ...]
    x: tuple[int, ...]
    y: tuple[int, ...]
    z: tuple[int, ...]
    o: tuple[int, ...]
    f: tuple[int, ...]
    speed: tuple[int, ...]
    target: tuple[int, ...]
    target_entry: tuple[int, ...]
    spell: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class OwnerMoveArm:
    id: str
    on: bool


def _int(value, low, high) -> bool:
    return type(value) is int and low <= value <= high


def problem(ev: OwnerMove) -> str | None:
    """Why a batch cannot be kept, as a code (header, shape, range); None when it can."""
    if not (_int(ev.ts, 0, _I64) and _int(ev.guid, 1, _U32) and _int(ev.seq, 1, _I64) and _int(ev.hz, 2, 20)
            and _int(ev.dropped, 0, _U32)):
        return "header"
    n = len(ev.t)
    if not 1 <= n <= MAX_SAMPLES or any(len(getattr(ev, name)) != n for name in COLUMNS):
        return "shape"
    if any(not _int(value, *BOUNDS[name]) for name in COLUMNS for value in getattr(ev, name)):
        return "range"
    return None


def register() -> None:
    register_event(TYPE, OwnerMove)
    register_command(TYPE, OwnerMoveArm)
