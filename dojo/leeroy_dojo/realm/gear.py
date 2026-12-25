"""What a dungeon gate's group really wears."""

QUALITY, QUALITY_ID = "epic", 4
WAIT_S, POLL_S = 60, 2


class Unread(Exception):
    """What a run's group wore cannot be read."""


def worn(layout, record: dict) -> dict:
    return dict(average=None, lowest=None, members=[])


def fault(reading: dict, cap: int, expected: int) -> str | None:
    return None
