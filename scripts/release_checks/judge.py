"""Questions to the judge's own code: taken out of its commit into a folder of its own, never this checkout's copy,
which may be older or newer, and asked in a process that can't write a file."""
from __future__ import annotations

import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

from .approvals import Refused

COMMIT = re.compile(r"[0-9a-f]{40}")
HASH = re.compile(r"[0-9a-f]{64}")
REVISIONS = {"source", "core", "playerbots", "dungeonclear"}  # the commits that a build is made of
# Before any of the judge's code: argv is its dojo/ and what a question adds.
ONLY_READS = r'''
import json, os, sys
_opened = set()
def _only_reads(event, args):
    writes = event in ("os.rename", "os.remove", "os.mkdir", "os.rmdir", "os.truncate", "os.link", "os.symlink")
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)) and args[0] != os.devnull:
        writes = args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        _opened.add(os.fsdecode(args[0]))
    if writes:
        raise PermissionError(f"the judge may not write here ({event} {args[0]})")
sys.addaudithook(_only_reads)
sys.path.insert(0, sys.argv[1])
def ask(what, *args):
    try:
        return dict(said=what(*args))
    except Exception as error:
        return dict(error=f"{type(error).__name__}: {error}")
def answer(**said):  # with every file that the judge's code opened for it, there or not
    print(json.dumps(dict(said, opened=sorted(_opened))))
'''


def commit_of(record: dict | None) -> str | None:
    """The source commit that a run's record names, if it does, or if there is one."""
    try:
        commit = record["source"]["revisions"]["source"]
    except (KeyError, TypeError):
        return None
    return commit if COMMIT.fullmatch(str(commit)) else None


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def run(dojo: Path, question: str, *args) -> dict:
    """What `question`, which prints one JSON object, says with this dojo/."""
    done = subprocess.run([sys.executable, "-I", "-B", "-c", ONLY_READS + question, str(dojo), *map(str, args)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
    if done.returncode:
        raise Refused([f"judge: it could not be asked: {(done.stderr.strip().splitlines() or ['no word'])[-1]}"])
    return json.loads(done.stdout)


def ask(repo: Path, commit: str, question: str, *args) -> dict:
    with tempfile.TemporaryDirectory(prefix="leeroy-release-judge-") as temporary:
        packed = git(repo, "archive", "--format=tar", commit, "dojo/leeroy_dojo")
        if packed.returncode:
            raise Refused([f"judge: {commit[:8]} has no dojo/ to ask"])
        with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as tar:
            tar.extractall(temporary, filter="data")
        return run(Path(temporary) / "dojo", question, *args)
