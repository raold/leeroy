"""The PM's signed lines, and the files that an answer rests on.

A line allows one thing that was found, and only for the report that the file's first line names. A message from another
session is no signature."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Callable, NamedTuple

WORDS = 3  # with a letter in them, of a reason, at least
# What no report holds and the PM may allow all the same, each by its id. Any other id refuses, or a typo would look
# like an approval (PM, 2026-12-30).
FINDINGS = {"bots-inside": "bots stand inside a dungeon or raid at the release, but never in the released one"}
# How many words of a line name its thing, behind the first.
NAMES = dict(guard=0, rounds=0, restart=0, finding=1, reading=1, rows_unknown=1, merges=2, strand=2, crash=2, set_run=3)


class Refused(RuntimeError):
    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


class Told(NamedTuple):
    """What a signed report says. `says`: its own words, for whoever reads what the line allowed; `lacks`: what no
    line can sign away; `asks`: what it leaves to the PM, whose reason then stands behind the hash."""
    says: str
    lacks: str | None = None
    asks: str | None = None


class Need(NamedTuple):
    """What an approval line may sign. `why`: what it is; `required`: refused without one; `proves`: the line names an
    evidence file instead of a reason, and this says what the file and its content lack; `tells`: the same for a file
    whose own words count, the one of that name (`file`) in the folder that the line names."""
    why: str
    required: bool = True
    proves: Callable[[Path, bytes], str | None] | None = None
    tells: Callable[[bytes], Told] | None = None
    file: str = ""


Needs = dict[tuple[str, ...], Need]


class Found(NamedTuple):
    bad: list[str]
    needs: Needs
    rests: list[str]  # the runs that were looked at, for a yes to name


def _once(pairs: list[tuple[str, object]]) -> dict:
    found = dict(pairs)
    if len(found) < len(pairs):
        raise ValueError("a key is there twice")
    return found


class Files:
    """Each file is hashed from what was read of it, and is still the same at the end."""

    def __init__(self):
        self.shas: dict[Path, str] = {}

    def read(self, path: Path) -> bytes:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if self.shas.setdefault(path, digest) != digest:
            raise Refused([f"{path} changed after it was read"])
        return data

    def sha(self, path: Path) -> str:
        if path not in self.shas:
            self.read(path)
        return self.shas[path]

    def json(self, path: Path):
        return json.loads(self.read(path), object_pairs_hook=_once)

    def unchanged(self) -> None:
        for path in list(self.shas):
            try:
                self.read(path)
            except OSError as error:
                raise Refused([f"{path} changed after it was read ({type(error).__name__})"]) from error


def findings() -> Needs:
    return {("finding", name): Need(what, required=False) for name, what in FINDINGS.items()}


def _lines(data: bytes) -> tuple[list[str], list[str]]:
    """The file's lines, and each that holds a character that isn't plain: an editor may show another text than the one
    that is read here."""
    lines = [line.removesuffix("\r") for line in data.decode("utf-8", "replace").split("\n")]
    return lines, [f"approvals: line {n} holds U+{ord(odd[0]):04X}, and only plain characters can be signed"
                   for n, line in enumerate(lines, 1) if (odd := [c for c in line if not " " <= c <= "~"])]


def _reasoned(said: list[str]) -> bool:
    return sum(any(c.isalpha() for c in word) for word in said) >= WORDS


def _lacks(files: Files, needs: Needs, what: str, rest: list[str]) -> tuple[tuple[str, ...], str | None, str]:
    """What this line would sign, what it lacks for that, and what the report that it names says."""
    names = NAMES.get(what, 0)
    key = (what, *rest[:names])
    if (need := needs.get(key)) is None:
        return key, "anything here that it fits", ""
    said = rest[names:]
    if need.proves is None and need.tells is None:
        return key, None if _reasoned(said) else f"a reason of at least {WORDS} words", ""
    if len(said) < 2 or len(said) > 2 and need.tells is None:
        return key, f"one {'folder' if need.file else 'evidence file'} and its sha256 behind the name", ""
    proof = Path(said[0]) / need.file
    if not proof.is_file() or not (data := files.read(proof)).strip() or files.sha(proof) != said[1]:
        return key, f"its evidence {proof.name} with that hash and something in it", ""
    if need.tells is None:
        return key, need.proves(proof, data), ""
    told = need.tells(data)
    if told.lacks is None and told.asks and not _reasoned(said[2:]):
        return key, f"a reason of at least {WORDS} words behind the hash, since {told.asks}", ""
    return key, told.lacks, told.says


def signed(files: Files, needs: Needs, path: Path, build: str, report: str) -> tuple[dict[str, str], list[str]]:
    """The lines of the approvals file that fit, each with what it allows, and every reason against the file: what is
    missing in it, fits nothing or was written for another report than this one of this build."""
    lines, bad = _lines(files.read(path))
    if lines[0] != f"release {build} {report}":
        bad.append(f"approvals: its first line is not: release {build} {report}")
    used, met = {}, set()
    for line in lines[1:]:
        if not line.strip() or line.startswith("#"):
            continue
        what, *rest = line.split()
        key, lacks, says = _lacks(files, needs, what, rest)
        if lacks or key in met:
            bad.append(f"approvals: a line lacks {lacks}: {line}" if lacks else f"approvals: twice: {line}")
        else:
            met.add(key)
            used[line] = f"{needs[key].why}: {says}" if says else needs[key].why
    bad += [f"{key[0]}: no signed line{' for ' * (len(key) > 1)}{' '.join(key[1:])} ({need.why})"
            for key, need in needs.items() if need.required and key not in met]
    return used, bad
