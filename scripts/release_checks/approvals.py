"""The PM's signed lines, and the files that an answer rests on.

A line allows one thing that was found, and only for the report that the file's first line names. A message from another
session is no signature."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import time
from typing import Callable, NamedTuple

WORDS = 3  # with a letter in them, of a reason, at least
# What no report holds and the PM may allow all the same, each by its id. Any other id refuses, or a typo would look
# like an approval (PM, 2026-12-30).
FINDINGS = {"bots-inside": "bots stand inside a dungeon or raid at the release, but never in the released one"}
# How many words of a line name its thing, behind the first.
NAMES = dict(guard=0, rounds=0, restart=0, finding=1, reading=1, restart_run=1, rows_unknown=1, merges=2, strand=2,
             crash=2, set_run=3, rounds_run=1, simple=1, without=1, lost_run=2, reading_run=2, failed_bar=2,
             no_verdict=1, hang=4, holds=0, no_tick=1, no_regroup=1,
             between=1)


def again(does, tries: int = 5):
    """A scanner or an indexer holds a file for a moment on Windows: what fails on that is tried again."""
    for left in reversed(range(tries)):
        try:
            return does()
        except OSError:
            if not left:
                raise
            time.sleep(1)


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
    evidence file, and this says what the file and its content lack; `tells`: the same for a report whose own words
    count, the one of that name (`file`) in the folder that the line names; `reasoned`: with a reason behind it, as
    every line without evidence has one; `reason`: what that has to say; `choice`: a word behind the hash by which the
    PM decides something, always with the reason, and what counts of the report then."""
    why: str
    required: bool = True
    proves: Callable[[Path, bytes], str | None] | None = None
    tells: Callable[[dict], Told] | None = None
    file: str = ""
    reasoned: bool = False
    reason: str = "the reason"
    choice: tuple[str, Callable[[dict], Told]] | None = None

    @property
    def rest(self) -> str:
        """What stands behind the names of its line, in words."""
        evidence, reason = "<evidence file> <its sha256>", f"<{self.reason}, at least {WORDS} words>"
        if self.file:
            evidence = f"<its run folder> <sha256 of its {self.file}>"
        if self.proves is None and self.tells is None:
            return reason
        if self.choice:
            evidence += f" [{self.choice[0]} {reason}]"
        return f"{evidence} {reason}" if self.reasoned else evidence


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


def _whole(data: bytes, kind: type = dict):
    """The record that this is, or the list. Raises for one that is cut, has a key twice or is something else."""
    if not isinstance(said := json.loads(data, object_pairs_hook=_once), kind):
        raise ValueError(f"it holds no {'record' if kind is dict else kind.__name__}")
    return said


class Files:
    """Each file is hashed from what was read of it, and is still the same at the end. One that wasn't there still
    isn't."""

    def __init__(self):
        self.shas: dict[Path, str] = {}
        self.absent: set[Path] = set()
        self.apart: set[Path] = set()  # the outputs and crash dumps that stood.py finds to be no run's

    def read(self, path: Path) -> bytes:
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            self.absent.add(path)
            raise
        digest = hashlib.sha256(data).hexdigest()
        if self.shas.setdefault(path, digest) != digest:
            raise Refused([f"{path} changed after it was read"])
        return data

    def sha(self, path: Path) -> str:
        if path not in self.shas:
            self.read(path)
        return self.shas[path]

    def record(self, path: Path, kind: type = dict):
        """A run's record, or None if it isn't there: what that means its caller says. One that is there and can't be
        read whole refuses here, with its name, so that no caller can forget to (PM, 2026-12-31): cut, empty, with a
        key twice, or something else than a record."""
        try:
            return _whole(self.read(path), kind)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            raise Refused([f"{path.parent.name}/{path.name}: it can't be read whole "
                           f"({type(error).__name__}: {error})"]) from error

    def trace(self, path: Path) -> tuple[int, bool]:
        """Which line of a run's trace is its last whole one, from 1, or 0 if nothing was written yet; and whether a
        piece stands behind it, as a killed runner leaves its last line. Any other line that can't be read whole refuses
        as a record does, and so does a file that is nothing but a piece."""
        *whole, end = self.read(path).split(b"\n")
        for n, line in enumerate([*whole, end], 1):
            try:
                _whole(line)
            except ValueError as error:
                if n > len(whole) and (whole or not end):
                    return len(whole), bool(end)
                raise Refused([f"{path.parent.name}/{path.name}: its line {n} can't be read whole "
                               f"({type(error).__name__}: {error})"]) from error
        return len(whole) + 1, False

    def unchanged(self) -> None:
        for path in list(self.shas):
            try:
                self.read(path)
            except OSError as error:
                raise Refused([f"{path} changed after it was read ({type(error).__name__})"]) from error
        if new := [path for path in sorted(self.absent) if path.exists()]:
            raise Refused([f"{path} is there now, and it wasn't when it was looked for" for path in new])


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


def folders(files: Files, needs: Needs, path: Path) -> list[tuple[str, Path, str]]:
    """What each line signs whose report counts by its own words, the folder that it names, and the report's file."""
    try:
        lines, _ = _lines(files.read(path))
    except OSError:
        return []  # `signed` says so
    found = []
    for what, *rest in (line.split() for line in lines[1:] if line.strip() and not line.startswith("#")):
        names = NAMES.get(what, 0)
        need = needs.get((what, *rest[:names]))
        if need and need.tells and len(rest) > names:
            found.append((what, Path(rest[names]).resolve(), need.file))
    return found


def said(files: Files, path: Path, *begins: str) -> list[list[str]]:
    """The words of every line that begins with these, whether it fits or not: `signed` says that."""
    try:
        lines, _ = _lines(files.read(path))
    except OSError:
        return []  # `signed` says so
    return [words for line in lines[1:] if tuple((words := line.split())[:len(begins)]) == begins]


def _lacks(files: Files, needs: Needs, what: str, rest: list[str]) -> tuple[tuple[str, ...], str | None, str]:
    """What this line would sign, what it lacks for that, and what the report that it names says."""
    names = NAMES.get(what, 0)
    key = (what, *rest[:names])
    if (need := needs.get(key)) is None:
        return key, "anything here that it fits", ""
    said = rest[names:]
    if need.choice and said[2:3] == [need.choice[0]]:
        need, said = need._replace(tells=need.choice[1], reasoned=True), said[:2] + said[3:]
    evidenced = need.proves is not None or need.tells is not None
    evidence, reason = (said[:2], said[2:]) if evidenced else ([], said)
    if (not evidenced or need.reasoned) and not _reasoned(reason):
        return key, f"a reason of at least {WORDS} words", ""
    if not evidenced:
        return key, None, ""
    if len(evidence) != 2 or reason and not need.reasoned and need.tells is None:
        return key, f"one {'folder' if need.file else 'evidence file'} and its sha256 behind the name", ""
    proof = Path(evidence[0]) / need.file
    report = files.record(proof) if need.tells else None  # raises for one that can't be read whole
    if not proof.is_file() or not (data := files.read(proof)).strip() or files.sha(proof) != evidence[1]:
        return key, f"its evidence {proof.name} with that hash and something in it", ""
    if need.tells is None:
        return key, need.proves(proof, data), ""
    told = need.tells(report)
    if told.lacks is None and told.asks and not _reasoned(reason):
        return key, f"a reason of at least {WORDS} words behind the hash, since {told.asks}", ""
    return key, told.lacks, told.says


def signed(files: Files, needs: Needs, path: Path, build: str, report: str) -> tuple[dict[str, str], list[str]]:
    """The lines of the approvals file that fit, each with what it allows, and every reason against the file: what is
    missing in it, fits nothing or was written for another report than this one of this build."""
    try:
        lines, bad = _lines(files.read(path))
    except OSError as error:
        lines, bad = [""], [f"approvals: {path.name} can't be read ({type(error).__name__})"]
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
    bad += [f"{key[0]}: no signed line{' for ' * (len(key) > 1)}{' '.join(key[1:])} ({need.why}); write: "
            f"{' '.join(key)} {need.rest}" for key, need in needs.items() if need.required and key not in met]
    return used, bad
