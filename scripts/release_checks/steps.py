"""A release's steps, one after the other. Each one says what it does and its way back before it does it, and the notes
in the work folder say how far a run got, so that another run can take back what a killed one left.

Up to the start of the new server a step that fails takes back itself and everything before it. After that somebody may
have played, so only a server that doesn't live does that (`Dead`); anything else is told and left to the PM."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Callable, NamedTuple

from .approvals import again, Refused, _once

HOW = ("begun", "done", "undone")
FAILURES = (Refused, OSError, ValueError, LookupError, TypeError, subprocess.SubprocessError)


class Dead(Refused):
    """The new server doesn't come up, or it died."""


class Step(NamedTuple):
    name: str
    does: str
    back: str
    do: Callable[[], object]
    undo: Callable[[], object] | None = None  # None: it leaves nothing that has to be taken back
    new_server: bool = False  # from here on the new server runs


class Notes:
    """`phases.json`: every step that began, in order, and what a later step has to know of an earlier one."""
    def __init__(self, path: Path):
        self.path = Path(path)

    def _read(self) -> dict:
        if not self.path.exists():
            return dict(version=1, steps={}, kept={})
        try:
            said = json.loads(self.path.read_text(encoding="utf-8"), object_pairs_hook=_once)
            if (said["version"] != 1 or not set(said["steps"].values()) <= set(HOW)
                    or not isinstance(said["kept"], dict)):
                raise ValueError("not in its form")
            return said
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as error:
            raise Refused([f"{self.path} can't be read ({type(error).__name__}), so nobody knows how far a run "
                           "got"]) from error

    def _write(self, said: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        pending = self.path.with_name(f"{self.path.name}.tmp")
        with pending.open("w", encoding="utf-8") as file:
            file.write(json.dumps(said, indent=1) + "\n")
            file.flush()
            os.fsync(file.fileno())  # before the step acts: a power cut must not lose it
        again(lambda: os.replace(pending, self.path))

    def steps(self) -> dict[str, str]:
        return self._read()["steps"]

    def put(self, name: str, how: str) -> None:
        said = self._read()
        said["steps"][name] = how
        self._write(said)

    def keep(self, name: str, what) -> None:
        said = self._read()
        said["kept"][name] = what
        self._write(said)

    def holds(self, name: str) -> bool:
        return name in self._read()["kept"]

    def kept(self, name: str):
        if name not in (kept := self._read()["kept"]):
            raise Refused([f"the notes hold no {name}"])
        return kept[name]


def _why(name: str, error: Exception) -> list[str]:
    return [f"{name}: {why}" for why in getattr(error, "reasons", [f"{type(error).__name__}: {error}"])]


def _known(steps: list[Step], notes: Notes) -> dict[str, str]:
    found = notes.steps()
    if strange := found.keys() - {step.name for step in steps}:
        raise Refused([f"{notes.path} names a step that this release doesn't have: {', '.join(sorted(strange))}"])
    return found


def state(steps: list[Step], notes: Notes) -> None:
    """How each step stands. Printed at every end of a run, so it raises nothing over the reason for that end."""
    try:
        found = _known(steps, notes)
    except Refused as error:
        return print(f"How it stands: {'; '.join(error.reasons)}")
    print("How it stands:")
    for step in steps:
        how = found.get(step.name, "not begun")
        print(f"  {step.name}: {how}{', so perhaps half done' * (how == 'begun')}")


def in_place(steps: list[Step], notes: Notes) -> list[str]:
    """What another run could take back. Nothing if the notes can't be read: it would refuse them."""
    try:
        found = _known(steps, notes)
    except Refused:
        return []
    return [step.name for step in steps if step.undo and found.get(step.name) in ("begun", "done")]


def back(steps: list[Step], notes: Notes) -> None:
    """Takes back every step that began, the newest first. The first one that fails ends it: what is below may rest
    on it. A note that can't be written doesn't: each part can be done again, and what is left would keep the servers
    down."""
    found = _known(steps, notes)
    began = [step for step in steps if found.get(step.name) in ("begun", "done")]
    left = [step for step in began if step.undo]
    if not left:
        return print("nothing to take back")

    def undone(step):
        try:
            notes.put(step.name, "undone")
        except FAILURES as error:
            print(f"  the notes can't say that {step.name} was taken back ({type(error).__name__})")
    after = [step for step in began[began.index(left[0]):] if not step.undo]  # nothing of theirs is left either
    while left:
        print(f"Taking {left[-1].name} back: {left[-1].back}")
        try:
            left[-1].undo()
        except FAILURES as error:
            raise Refused([*_why(f"taking {left[-1].name} back", error),
                           f"still in place: {', '.join(step.name for step in left)}"]) from error
        undone(left.pop())
    for step in after:
        undone(step)


def go(steps: list[Step], notes: Notes) -> None:
    if _known(steps, notes):
        raise Refused([f"{notes.path.parent} holds the notes of another run"])
    new = False  # whether the new server may run
    for number, step in enumerate(steps, 1):
        print(f"{number} of {len(steps)}, {step.name}: {step.does}\n  way back: {step.back}")
        try:
            notes.put(step.name, "begun")
            new = step.new_server
            step.do()
            notes.put(step.name, "done")
        except FAILURES as error:
            why = _why(step.name, error)
            if new and not isinstance(error, Dead):
                raise Refused([*why, "nothing was taken back by itself: that is the PM's to say"]) from error
            try:
                back(steps, notes)
            except Refused as more:
                raise Refused(why + more.reasons) from error
            raise Refused([*why, "everything before it was taken back"]) from error
