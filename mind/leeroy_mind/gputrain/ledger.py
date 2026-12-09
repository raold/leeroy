"""His go and each attempt's receipt: files under the data dir, an append-only ledger, a gpu_run row."""
from __future__ import annotations

import json
import math
import os
import re
import secrets
import sqlite3
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from .plan import ID_RE, Plan, PlanError, load

PLANS = "gputrain/plans"
RUNS = "gputrain/runs"
LEDGER = "gputrain/ledger.jsonl"
ACTIVE = "gputrain/active.json"
STOP = "gputrain/stop.request"      # a starting mind asks a CLI-mode run to give the GPU back
ABORT = "gputrain/abort.request"    # his abort of a CLI-mode run, from another terminal (the mind stopped)
RESTORE_FAILED = "gputrain/restore_failed.json"
DETECTOR_BLIND = "gputrain/detector_blind.json"
ATTACH_FAILED = "gputrain/attach_failed.json"  # GPU runs could not start in this mind
CLI_LOCK = "gputrain/cli.lock"     # a CLI-mode go holds an exclusive OS lock on it for its whole run
RECEIPT_UNREADABLE = "gputrain/receipt_unreadable.json"  # a crashed run's receipt.json could not be replayed
ACTIVE_UNREADABLE = "gputrain/active_unreadable.json"    # an active.json that could not be read was moved aside
CLAIM_SUFFIX = ".claim"            # claim_active's temporary beside active.json, linked into place
OUTCOMES = ("done", "login_abort", "foreign_abort", "owner_abort", "stopped_by_owner",
            "failed", "interrupted")


@dataclass
class Receipt:
    id: str
    attempt: int
    track: str
    digest: str
    outcome: str
    code: str
    started: float
    ended: float
    phases: list[dict]
    quiet_s: float
    vram_peak_mb: int | None
    last_checkpoint: str | None
    outputs: dict[str, str]
    metrics: dict[str, float]
    kill_ms: int | None
    restore_ms: int | None
    live_gpu: bool | None
    by: str
    kill_failed: bool = False


def plans(data_dir: Path) -> list[tuple[Path, Plan | PlanError]]:
    """Every plan file, loaded, or the PlanError that refused it."""
    found: list[tuple[Path, Plan | PlanError]] = []
    for path in sorted((Path(data_dir) / PLANS).glob("*.toml")):
        try:
            found.append((path, load(path)))
        except PlanError as e:
            found.append((path, e))
    return found


def _append(data_dir: Path, line: dict) -> None:
    path = Path(data_dir) / LEDGER
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(line, sort_keys=True, allow_nan=False) + "\n"
    with open(path, "ab") as f:
        f.write(text.encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())


def _ledger(data_dir: Path) -> list[dict]:
    path = Path(data_dir) / LEDGER
    if not path.is_file():
        return []
    rows = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def entries(data_dir: Path) -> list[dict]:
    """The ledger's lines, oldest first (`go` and `receipt`); a line that cannot be read is left out."""
    return _ledger(data_dir)


def record_go(data_dir: Path, plan_id: str, digest: str, *, by: Literal["console", "cli"],
              now: float) -> None:
    if not re.fullmatch(ID_RE, plan_id):
        raise ValueError("bad plan id")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("bad digest")
    _append(data_dir, {"kind": "go", "id": plan_id, "digest": digest, "by": by, "at": now})


def go_digest(data_dir: Path, plan_id: str) -> str | None:
    """The digest of the newest go for the plan, or None."""
    for row in reversed(_ledger(data_dir)):
        if row.get("kind") == "go" and row.get("id") == plan_id:
            return row.get("digest")
    return None


def next_attempt(data_dir: Path, plan_id: str) -> int:
    seen = [0]
    run_dir = Path(data_dir) / RUNS / plan_id
    if run_dir.is_dir():
        seen += [int(p.name) for p in run_dir.iterdir() if p.name.isdigit()]
    seen += [int(r["attempt"]) for r in _ledger(data_dir)
             if r.get("kind") == "receipt" and r.get("id") == plan_id and isinstance(r.get("attempt"), int)]
    return max(seen) + 1


def write_active(data_dir: Path, state: dict) -> None:
    path = Path(data_dir) / ACTIVE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, sort_keys=True, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def claim_active(data_dir: Path, state: dict) -> bool:
    """Creates active.json with `state` only when none exists, atomically and with its content in place: the
    JSON is written and fsynced to a temporary file beside it (CLAIM_SUFFIX), then hard-linked as active.json
    (os.link fails when the target exists, on NTFS as elsewhere), so of two claims, in one process or two, one
    wins, and a crash at any step leaves either no active.json or a whole one, never an empty one (at worst a
    temporary, which set_aside_active sweeps). False when a file is there already, whatever it holds."""
    path = Path(data_dir) / ACTIVE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(4)}{CLAIM_SUFFIX}")
    try:
        with open(tmp, "x", encoding="utf-8") as f:
            json.dump(state, f, sort_keys=True, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            return False
        return True
    finally:
        with suppress(OSError):
            tmp.unlink(missing_ok=True)


def set_aside_active(data_dir: Path, now: float) -> str | None:
    """For a caller that holds the claim's exclusivity (no CLI-mode go holds cli.lock, or it is the one that
    does; no run of its own under way): leftover claim temporaries are removed, and an active.json that exists
    but cannot be read (older code's torn write, a torn disk, a hand edit) is moved aside to
    active.json.unreadable-<ms> and marked (ACTIVE_UNREADABLE, code active_unreadable: a run's receipt may be
    missing), so a go is accepted again. The moved-aside name, or None when there was nothing to move. OSError
    when the move fails (the file stays)."""
    path = Path(data_dir) / ACTIVE
    for tmp in path.parent.glob(f"{path.name}.*{CLAIM_SUFFIX}"):
        with suppress(OSError):
            tmp.unlink()
    if not path.exists() or read_active(data_dir) is not None:
        return None
    aside = path.with_name(f"{path.name}.unreadable-{int(now * 1000)}")
    os.replace(path, aside)
    marker = Path(data_dir) / ACTIVE_UNREADABLE
    with suppress(OSError):
        tmp = marker.with_name(marker.name + ".tmp")
        tmp.write_text(json.dumps({"id": None, "attempt": None, "at": now, "code": "active_unreadable",
                                   "moved": aside.name}), encoding="utf-8")
        os.replace(tmp, marker)
    return aside.name


def read_active(data_dir: Path) -> dict | None:
    try:
        state = json.loads((Path(data_dir) / ACTIVE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) else None


def clear_active(data_dir: Path) -> None:
    (Path(data_dir) / ACTIVE).unlink(missing_ok=True)


def read_marker(data_dir: Path, rel: str) -> dict | None:
    """A marker's id, attempt and code, each only when well-formed; None when there is no marker."""
    path = Path(data_dir) / rel
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    run_id, attempt, code = raw.get("id"), raw.get("attempt"), raw.get("code")
    return {"id": run_id if isinstance(run_id, str) and re.fullmatch(ID_RE, run_id) else None,
            "attempt": attempt if type(attempt) is int else None,
            "code": code if isinstance(code, str) and re.fullmatch(r"[a-z0-9_]{1,40}", code) else None}


def _check(r: Receipt) -> None:
    if not re.fullmatch(ID_RE, r.id):
        raise ValueError("bad run id")
    if isinstance(r.attempt, bool) or not isinstance(r.attempt, int) or r.attempt < 1:
        raise ValueError("bad attempt")
    if r.outcome not in OUTCOMES:
        raise ValueError(f"unknown outcome {r.outcome!r}")
    for name, value in r.metrics.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"metric {name!r} is not a finite number")
    for name, value in r.outputs.items():
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError(f"output {name!r} is not a sha256 digest")
    for name in ("started", "ended", "quiet_s"):
        v = getattr(r, name)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"{name} is not a finite number")


def _same_receipt(path: Path, r: Receipt) -> bool:
    """Whether the receipt file at `path` reads back as `r` (its fields, a defaulted one it lacks included)."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return isinstance(raw, dict) and Receipt(**raw) == r
    except (OSError, ValueError, TypeError):
        return False


def write_receipt(data_dir: Path, r: Receipt, conn: sqlite3.Connection | None = None) -> Path:
    """Write runs/<id>/<attempt>/receipt.json, one ledger line and (if conn has the table) a gpu_run row.

    Refuses an unknown outcome, a non-finite or non-number metric, an output that is not a sha256
    digest, and a different receipt already written for that attempt. Writing the identical receipt
    again completes whatever an earlier call left out (the ledger line, the row) and never
    overwrites the file or repeats the line. A file that reads back as the same Receipt (one written
    before a defaulted field existed) counts as identical and is left as it is."""
    _check(r)
    path = Path(data_dir) / RUNS / r.id / str(r.attempt) / "receipt.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(asdict(r), sort_keys=True, indent=2, allow_nan=False).encode("utf-8")
    try:
        with open(path, "xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        if path.read_bytes() != data and not _same_receipt(path, r):
            raise
    rel = f"{RUNS}/{r.id}/{r.attempt}/receipt.json"
    line = {
        "kind": "receipt", "id": r.id, "attempt": r.attempt, "track": r.track, "digest": r.digest,
        "outcome": r.outcome, "code": r.code, "started": r.started, "ended": r.ended,
        "quiet_s": r.quiet_s, "by": r.by, "receipt": rel}
    if line not in _ledger(data_dir):
        _append(data_dir, line)
    if conn is not None:
        # A write unit starts as Store.transaction's does: end the read snapshot a read outside a unit leaves
        # open on the shared connection, or the INSERT meets a commit made since and fails at once ("database
        # is locked"). Callers never hold a write unit open across this call.
        conn.commit()
        try:
            if conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='gpu_run'").fetchone():
                conn.execute(
                    "INSERT INTO gpu_run(run,attempt,track,digest,outcome,code,started,ended,quiet_s,"
                    "vram_peak_mb,receipt) VALUES(?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(run, attempt) DO NOTHING",
                    (r.id, r.attempt, r.track, r.digest, r.outcome, r.code, r.started, r.ended,
                     r.quiet_s, r.vram_peak_mb, rel))
                conn.commit()
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise
    return path
