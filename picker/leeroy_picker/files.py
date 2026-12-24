"""The picker's files: JSON lines in UTF-8, outputs that never replace a file, and none of it where git
could pick it up."""
import hashlib
import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path


class Refused(ValueError):
    """Something this package will not do. `code` is all an event says of it, since a GPU run takes nothing
    else; `what`, for a caller in Python, names a file, a corpus or a setting, never a text."""

    def __init__(self, code: str, what: str = ""):
        super().__init__(f"{code}: {what}" if what else code)
        self.code = code


class Failed(Exception):
    """Something that was tried and did not work; `code` says what, never on which text."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def read_jsonl(path: Path) -> list:
    with open(path, encoding="utf-8") as f:    # not str.splitlines, which cuts at U+2028 too
        return [json.loads(line) for line in f]


def sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def jsonl(rows: Iterable[dict]) -> bytes:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")


def check_out(path: Path) -> Path:
    """`path` resolved; refused in a git checkout or worktree, but for its picker-data/, which this
    repository ignores: what the picker writes is chat."""
    target = Path(path).resolve()
    top = next((p for p in (target, *target.parents) if (p / ".git").exists()), None)
    if top is not None and top / "picker-data" not in target.parents:
        raise Refused("output_in_git_checkout")
    return target


def write_new(files: Mapping[Path, bytes], *, again: bool = False) -> None:
    """All of `files`, or none of them when one exists or cannot be written. `again`: one that exists and
    holds just those bytes is as good as written."""
    files = {check_out(path): raw for path, raw in files.items()}
    if again:
        files = {path: raw for path, raw in files.items() if not (path.is_file() and path.read_bytes() == raw)}
    for path in files:
        if path.exists():
            raise Refused("output_exists", path.name)
    new = {path: path.with_name(path.name + ".new") for path in files}
    placed = []
    try:
        for path, raw in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            new[path].write_bytes(raw)
        for path in files:
            os.replace(new[path], path)
            placed.append(path)
    except BaseException:
        for path in placed:
            path.unlink(missing_ok=True)
        raise
    finally:
        for path in new.values():
            path.unlink(missing_ok=True)
