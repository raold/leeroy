"""python -m leeroy_mind.gputrain: GPU runs from the command line. Stdlib only.

    python -m leeroy_mind.gputrain --data-dir D plans [--json]
    python -m leeroy_mind.gputrain --data-dir D show ID
    python -m leeroy_mind.gputrain --data-dir D go ID --digest HEX12
    python -m leeroy_mind.gputrain --data-dir D abort
    python -m leeroy_mind.gputrain --data-dir D status [--json]
    python -m leeroy_mind.gputrain --data-dir D ledger [--last N]
    python -m leeroy_mind.gputrain --data-dir D rehearsal [--hold-min 15]

Exit codes are EXIT_CODES below (and `--help`). Claude runs `go` only on his go: `show` prints the preview he is
given, with the checks taken now (a 30 s sample of the GPU) and the first 12 hex of the plan's digest; `go`
needs those 12 hex (a plan changed since is `plan_changed`) and sends the whole digest it computed from the
plan file.

With the mind running (its instance lock held), `go`, `abort` and `status` go through its control endpoint as
the console does (console.mindlink): the go is recorded by the mind as the CLI's (`by` cli) and answered once
the run's own preflight passes (25-30 s). `show` gives the mind's own preview plus this process's GPU sample.
With the mind stopped, `go` records the go (by cli) and runs the plan here in the foreground (CLI mode:
gputrain.clihost), printing each state; Ctrl+C is his Abort (a second one cuts the restore short), and `abort`
from another terminal asks it to stop (gputrain/abort.request). Its exit code says how it ended (run_exit), and
its receipt line the details. `plans`, `ledger` and `rehearsal` read and write the plan and ledger files only.

Nothing printed or logged carries a foreign program's name; logs (CLI mode: logs/gputrain-cli.log in the data
dir) carry ids, codes and counts."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import signal
import sqlite3
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from leeroy_mind.app import instance_lock_held
from leeroy_mind.gputrain import clihost
from leeroy_mind.gputrain.clihost import MIND_STARTED, POSTED, RECEIPT_DB_S, STOP_POLL_S, CliHost
from leeroy_mind.gputrain.control import machine_checks
from leeroy_mind.gputrain.foreign import PREFLIGHT_S
from leeroy_mind.gputrain.ledger import (ABORT, ACTIVE_UNREADABLE, ATTACH_FAILED, DETECTOR_BLIND, PLANS,
                                         RECEIPT_UNREADABLE, RESTORE_FAILED, RUNS, entries, go_digest, plans,
                                         read_active, read_marker, record_go)
from leeroy_mind.gputrain.plan import ID_RE, Check, Phase, Plan, PlanError, digest, dump, load, preview, quiet_min
from leeroy_mind.gputrain.procs import process_created
from leeroy_mind.gputrain.runner import OLLAMA_BLIND, REFUSALS, UNLOAD_UNCONFIRMED, Refusal, Runner, RunRefused
from leeroy_mind.logs import LOGGER, ConsoleFormatter, JsonFormatter
from leeroy_mind.selfies.job import pid_alive

GO_S = 180.0       # a go is answered after the run's own preflight (25-30 s, inputs hashed first)
SHOW_S = 30.0
STATUS_S = 10.0
SAMPLE_WAIT_S = PREFLIGHT_S * 3
CLI_LOG = "gputrain-cli.log"
REHEARSAL = "rehearsal-1"
REHEARSAL_CHECKS = ("kill within 5 s on login", "first reply within 30 s")
MAX_HOLD_MIN = 240.0
GPU_CHECK = "no other GPU program"
_HEX12 = re.compile(r"[0-9a-fA-F]{12}")
MARKERS = {"restore_failed": RESTORE_FAILED, "detector_blind": DETECTOR_BLIND, "ollama_blind": OLLAMA_BLIND,
           "unload_unconfirmed": UNLOAD_UNCONFIRMED, "receipt_unreadable": RECEIPT_UNREADABLE,
           "active_unreadable": ACTIVE_UNREADABLE, "attach_failed": ATTACH_FAILED}
OK, REFUSED, USAGE, RUN_FAILED, NOT_RESTORED, INTERRUPTED, CUT_SHORT = 0, 1, 2, 3, 4, 5, 130
EXIT_CODES = f"""exit codes:
  {OK}    ok; for a go, the run ended as the protocol intends with the GPU given back: done, owner_abort
       (his Abort), stopped_by_owner (his Free GPU), login_abort (his login or post), foreign_abort (another
       program took the GPU). With the mind running, a go exits {OK} once the mind's preflight passed.
  {REFUSED}    refused (a go that did not start, a plan that changed, no run to abort), or the command failed
  {USAGE}    usage
  {RUN_FAILED}    the run failed (outcome failed: the trainer's error, a deadline, Ollama, ...)
  {NOT_RESTORED}    the live model is not known to be back (restore_failed.json written, live_gpu false)
  {INTERRUPTED}    interrupted: the mind started, or the run task was cancelled
  {CUT_SHORT}  a second Ctrl+C cut the run short"""
_OK_OUTCOMES = frozenset({"done", "owner_abort", "stopped_by_owner", "login_abort", "foreign_abort"})


def run_exit(receipt: dict) -> int:
    """The exit code of a CLI-mode go that ran (EXIT_CODES): the restore first, then the outcome."""
    if receipt.get("live_gpu") is False:
        return NOT_RESTORED
    outcome = receipt.get("outcome")
    if outcome in _OK_OUTCOMES:
        return OK
    return INTERRUPTED if outcome == "interrupted" else RUN_FAILED
_WORDS = {MIND_STARTED: "The mind started: the run gave the GPU back before it began."}


# -- arguments ---------------------------------------------------------------------------------------------

def _plan_id(text: str) -> str:
    if not re.fullmatch(ID_RE, text):
        raise argparse.ArgumentTypeError("a plan id is lowercase letters, digits and dashes")
    return text


def _hex12(text: str) -> str:
    if not _HEX12.fullmatch(text):
        raise argparse.ArgumentTypeError("the digest is the 12 hex `show` printed")
    return text.lower()


def _positive(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("a whole number from 1") from None
    if value < 1:
        raise argparse.ArgumentTypeError("a whole number from 1")
    return value


def _minutes(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("minutes, a number") from None
    if not 0 < value <= MAX_HOLD_MIN:
        raise argparse.ArgumentTypeError(f"minutes above 0, at most {MAX_HOLD_MIN:g}")
    return value


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m leeroy_mind.gputrain",
                                 description="GPU runs: preview a plan, record his go, run it, read receipts",
                                 epilog=EXIT_CODES, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", help="the mind's data dir (default: LEEROY_MIND_DATA or the install's)")
    sub = ap.add_subparsers(dest="action", required=True)
    p = sub.add_parser("plans", help="the prepared plans")
    p.add_argument("--json", action="store_true")
    s = sub.add_parser("show", help="a plan's preview with the checks taken now, and its digest's first 12 hex")
    s.add_argument("id", type=_plan_id)
    g = sub.add_parser("go", help="his go: run the plan (through the mind when it runs, else here)")
    g.add_argument("id", type=_plan_id)
    g.add_argument("--digest", required=True, type=_hex12, help="the 12 hex `show` printed")
    sub.add_parser("abort", help="his Abort of the run under way")
    st = sub.add_parser("status", help="the run under way and the markers")
    st.add_argument("--json", action="store_true")
    led = sub.add_parser("ledger", help="the last receipts")
    led.add_argument("--last", type=_positive, default=5)
    r = sub.add_parser("rehearsal", help="write plans/rehearsal-1.toml (the stand-in trainer, exclusive)")
    r.add_argument("--hold-min", type=_minutes, default=15.0)
    return ap


# -- the mind: running or not, and its endpoint -------------------------------------------------------------

def mind_running(data: Path) -> bool:
    """Whether a mind holds this data dir's instance lock."""
    return instance_lock_held(data)


def _mind_pids(data: Path) -> list[int]:
    from leeroy_mind import lifecycle
    from leeroy_mind.console.mindlink import LinkError
    root = Path(data).parent
    try:
        found = lifecycle.family(lifecycle.WindowsProcesses().snapshot(), lifecycle.venv_python(root),
                                 lifecycle.mind_base_python(root), Path(data))
    except lifecycle.OwnershipError as e:
        raise LinkError(str(e)) from None
    except Exception as e:
        raise LinkError(f"the mind's process cannot be identified ({type(e).__name__})") from None
    return [p.pid for p in found]


def mind_link(data: Path):
    """The running mind's control endpoint, as the console reaches it: call(op, args, *, timeout, by=None)."""
    from leeroy_mind.console.mindlink import MindLink
    link = MindLink(data)

    def call(op: str, args: dict, *, timeout: float, by: str | None = None) -> dict:
        return link.call(_mind_pids(data), op, args, timeout=timeout, by=by)
    return call


def _ask(data: Path, args: dict, *, timeout: float, by: str | None = None) -> dict | None:
    """The mind's answer to a gpu_run action, or None (said why) when its endpoint cannot be used."""
    from leeroy_mind.console.mindlink import LinkError
    try:
        return mind_link(data)("gpu_run", args, timeout=timeout, by=by)
    except LinkError as e:
        print(f"{args['action']}: the mind is running, but its control endpoint cannot be used: {e}", file=sys.stderr)
        return None


def _refused(action: str, reply: dict) -> int:
    print(f"{action}: {reply.get('error') or 'refused'}: {reply.get('message') or ''}".rstrip(": "),
          file=sys.stderr)
    return REFUSED


# -- CLI mode: the pieces ------------------------------------------------------------------------------------

@dataclass
class Cli:
    host: CliHost
    runner: Runner
    detector: object
    conn: sqlite3.Connection | None = None

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
        close = getattr(getattr(self.detector, "source", None), "close", None)
        if callable(close):
            close()


def _print_state(state) -> None:
    print(f"{datetime.now():%H:%M:%S} {state}", flush=True)


def make_cli(data: Path, *, on_state=None) -> Cli:
    """CLI mode's host, detector, Ollama control and runner for the data dir (built, nothing started)."""
    from leeroy_mind.clock import SystemClock
    from leeroy_mind.gputrain.foreign import Detector, PdhSource
    from leeroy_mind.gputrain.procs import Ollama
    from leeroy_mind.config import load_config
    data = Path(data)
    cfg = load_config(data / "mind.toml")
    clock = SystemClock()
    ollama = Ollama(cfg.ollama.url)
    host = CliHost(data, live_model=cfg.models.live, embedding_model=cfg.models.embedding, ollama=ollama,
                   clock=clock)
    holder: dict[str, Runner] = {}
    detector = Detector(PdhSource(), own=lambda: holder["runner"].own_pids())
    db = data / "mind.db"
    conn = sqlite3.connect(db, timeout=RECEIPT_DB_S) if db.is_file() else None   # the receipt's gpu_run row
    runner = Runner(host, detector=detector, ollama=ollama, clock=clock, conn=conn, on_state=on_state)
    holder["runner"] = runner
    return Cli(host, runner, detector, conn)


def sample_detector():
    """A detector for one 30 s sample of the GPU (show, with the mind running: its run has none to own)."""
    from leeroy_mind.gputrain.foreign import Detector, PdhSource
    return Detector(PdhSource(), own=frozenset)


async def _gpu_check(detector) -> Check:
    try:
        found = await asyncio.wait_for(detector.preflight(asyncio.sleep), SAMPLE_WAIT_S)
    except Exception:
        return Check(GPU_CHECK, False, "the GPU could not be read")
    if found is not None:
        return Check(GPU_CHECK, False, "another program uses the GPU")
    bad = getattr(detector, "preflight_bad_rows", 0)
    if isinstance(bad, int) and bad > 0:
        return Check(GPU_CHECK, False, "the GPU could not be read")
    return Check(GPU_CHECK, True)


def _verdict(c: Check) -> str:
    return f"{c.label} ok" if c.ok else f"{c.label} FAIL" + (f" ({c.note})" if c.note else "")


def _with_check(text: str, check: Check) -> str:
    marker = "Checks now: "
    if marker in text:
        return text.replace(marker, marker + _verdict(check) + " | ", 1)
    return text + "\n" + marker + _verdict(check)


def _local(ts: float) -> datetime:
    return datetime.fromtimestamp(ts).astimezone()


async def _local_preview(cli: Cli, plan: Plan) -> str:
    host, checks = cli.host, []
    if any(p.quiet for p in plan.phases):
        _, gpu = await asyncio.gather(host.refresh(), _gpu_check(cli.detector))
        presence = host.reading.presence
        checks.append(Check("offline in WoW", presence == "offline",
                            {"in_game": "in WoW", "unknown": "presence unknown"}.get(presence, "")))
        posted = host.posted()
        checks.append(Check("Discord quiet", posted is False,
                            "" if posted is False else "you posted in the last 15 minutes" if posted else "unreadable"))
        checks.append(gpu)
    checks += machine_checks(host, plan)
    return preview(plan, checks, host.waits(quiet_min(plan)), local=_local)


def on_interrupt(loop: asyncio.AbstractEventLoop, runner: Runner, task: asyncio.Task):
    """The SIGINT handler of a CLI-mode run: the first Ctrl+C is his Abort (the full restore), a second one
    cancels the run (its last resort: the tree killed, Ollama started)."""
    presses: list[int] = []

    def abort() -> None:               # on the loop: a print inside the handler could interrupt another print
        print("Ctrl+C: your Abort. The run stops and gives the GPU back; Ctrl+C again cuts the restore short.",
              file=sys.stderr, flush=True)
        runner.stop("owner")

    def handler(signum, frame) -> None:
        presses.append(signum)
        loop.call_soon_threadsafe(abort if len(presses) == 1 else task.cancel)
    return handler


async def _run_cli(cli: Cli, plan: Plan, path: Path, record=None):
    loop, task = asyncio.get_running_loop(), asyncio.current_task()
    try:
        previous = signal.signal(signal.SIGINT, on_interrupt(loop, cli.runner, task))
    except ValueError:                 # not the main thread: Ctrl+C keeps its default
        previous = None
    try:
        return await clihost.go(cli.host, cli.runner, plan, path, record=record)
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)


def _cli_logging(data: Path):
    """CLI mode's log: JSON lines in <data>/logs/gputrain-cli.log, warnings on the terminal too."""
    logger = logging.getLogger(LOGGER)
    try:
        (data / "logs").mkdir(parents=True, exist_ok=True)
        to_file = logging.FileHandler(data / "logs" / CLI_LOG, encoding="utf-8", delay=True)
    except OSError:
        return lambda: None
    to_file.setFormatter(JsonFormatter())
    to_file.setLevel(logging.INFO)
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    console.setFormatter(ConsoleFormatter())
    old = logger.level
    logger.addHandler(to_file)
    logger.addHandler(console)
    if old == logging.NOTSET or old > logging.INFO:
        logger.setLevel(logging.INFO)

    def teardown() -> None:
        for handler in (to_file, console):
            logger.removeHandler(handler)
            handler.close()
        logger.setLevel(old)
    return teardown


def _words(host: CliHost, refusal: Refusal) -> str:
    if refusal.code == "owner_active" and host.posted():
        return POSTED                  # no guild answers him with the mind stopped: his post itself waits
    return _WORDS.get(refusal.code, refusal.words)


# -- the commands --------------------------------------------------------------------------------------------

def _load(data: Path, plan_id: str) -> tuple[Plan, Path, str] | None:
    path = data / PLANS / f"{plan_id}.toml"
    if not path.is_file():
        print(f"{plan_id}: there is no plan with that id.", file=sys.stderr)
        return None
    try:
        plan, plan_digest = load(path), digest(path)
    except PlanError as e:
        print(f"{plan_id}: invalid: {e.code}", file=sys.stderr)
        return None
    except OSError:
        print(f"{plan_id}: the plan cannot be read.", file=sys.stderr)
        return None
    if plan.id != plan_id:
        print(f"{plan_id}: invalid: the file names another plan id", file=sys.stderr)
        return None
    return plan, path, plan_digest


def _summary(data: Path, plan: Plan, plan_digest: str) -> dict:
    gpu = [p for p in plan.phases if p.quiet]
    return {"id": plan.id, "track": plan.track, "purpose": plan.purpose, "digest": plan_digest,
            "est_min": round(sum(p.est_min for p in plan.phases), 1), "quiet_min": round(quiet_min(plan), 1),
            "vram_gib": max((p.vram_gib for p in gpu), default=0.0), "phases": len(plan.phases),
            "went": go_digest(data, plan.id) == plan_digest}


def cmd_plans(a, data: Path) -> int:
    rows = []
    for path, plan in plans(data):
        if isinstance(plan, PlanError):
            rows.append({"id": path.stem, "error": plan.code})
            continue
        try:
            rows.append(_summary(data, plan, digest(path)))
        except OSError:
            rows.append({"id": path.stem, "error": "bad_plan"})
    if a.json:
        print(json.dumps({"plans": rows}, sort_keys=True))
        return OK
    if not rows:
        print("No plans.")
    for r in rows:
        if "error" in r:
            print(f"{r['id']}  invalid: {r['error']}")
        else:
            print(f"{r['id']}  {r['track']}  {r['est_min']:g} min  quiet {r['quiet_min']:g} min  "
                  f"{r['vram_gib']:g} GB  digest {r['digest'][:12]}  {'go given' if r['went'] else 'no go'}")
    return OK


def cmd_show(a, data: Path) -> int:
    found = _load(data, a.id)
    if found is None:
        return REFUSED
    plan, _, plan_digest = found
    if mind_running(data):
        reply = _ask(data, {"action": "show", "id": plan.id}, timeout=SHOW_S)
        if reply is None:
            return REFUSED
        if not reply.get("ok"):
            return _refused("show", reply)
        text = str(reply.get("preview") or "")
        if any(p.quiet for p in plan.phases):
            detector = sample_detector()
            try:
                text = _with_check(text, asyncio.run(_gpu_check(detector)))
            finally:
                close = getattr(getattr(detector, "source", None), "close", None)
                if callable(close):
                    close()
    else:
        cli = make_cli(data)
        try:
            text = asyncio.run(_local_preview(cli, plan))
        finally:
            cli.close()
    print(text)
    print(f"Digest: {plan_digest[:12]}")
    print(f"His go: python -m leeroy_mind.gputrain --data-dir \"{data}\" go {plan.id} --digest {plan_digest[:12]}")
    return OK


def _receipt_line(r: dict) -> str:
    def v(x):
        return "-" if x is None else ("true" if x is True else "false" if x is False else x)
    try:
        ended = f"{_local(float(r.get('ended'))):%m-%d %H:%M}"
    except (TypeError, ValueError, OSError, OverflowError):
        ended = "-"
    quiet = r.get("quiet_s")
    return (f"{r.get('id')} #{r.get('attempt')} {r.get('outcome')} code={r.get('code') or '-'} by={r.get('by')} "
            f"kill_ms={v(r.get('kill_ms'))} restore_ms={v(r.get('restore_ms'))} live_gpu={v(r.get('live_gpu'))} "
            f"quiet_s={v(round(quiet) if isinstance(quiet, (int, float)) else None)} ended={ended}")


def _go_cli(data: Path, plan: Plan, path: Path, plan_digest: str) -> int:
    cli = make_cli(data, on_state=_print_state)
    teardown = _cli_logging(data)
    def record() -> None:              # behind the CLI lock: a go another CLI run refuses records nothing
        record_go(data, plan.id, plan_digest, by="cli", now=time.time())
        print(f"{plan.id}: go recorded (by cli). The mind is stopped: the run goes here, in this window. "
              "Ctrl+C is your Abort.", flush=True)
    try:
        receipt = asyncio.run(_run_cli(cli, plan, path, record))
    except RunRefused as e:
        print(f"go {plan.id}: {e.refusal.code}: {_words(cli.host, e.refusal)}", file=sys.stderr)
        return REFUSED
    except (KeyboardInterrupt, asyncio.CancelledError):
        print(f"go {plan.id}: cut short; its receipt says interrupted (`ledger --last 1`).", file=sys.stderr)
        return CUT_SHORT
    finally:
        cli.close()
        teardown()
    line = asdict(receipt)
    print(_receipt_line(line))
    return run_exit(line)


def cmd_go(a, data: Path) -> int:
    found = _load(data, a.id)
    if found is None:
        return REFUSED
    plan, path, plan_digest = found
    if not plan_digest.startswith(a.digest):
        r = REFUSALS["plan_changed"]
        print(f"go {plan.id}: {r.code}: {r.words}", file=sys.stderr)
        return REFUSED
    if mind_running(data):
        reply = _ask(data, {"action": "go", "id": plan.id, "digest": plan_digest}, timeout=GO_S, by="cli")
        if reply is None:
            return REFUSED
        if not reply.get("ok"):
            return _refused(f"go {plan.id}", reply)
        print(f"{plan.id}: started; its preflight passed and the mind runs it (`status` follows it, `abort` stops "
              "it).")
        return OK
    return _go_cli(data, plan, path, plan_digest)


def _owner(active: dict) -> str:
    pid, born = active.get("owner_pid"), active.get("owner_created")
    if type(pid) is not int or pid <= 0:
        return "gone"
    try:
        if not pid_alive(pid):
            return "gone"
    except Exception:
        return "running"
    now = process_created(pid) if type(born) is int else None
    return "gone" if now is not None and now != born else "running"


def cmd_abort(a, data: Path) -> int:
    if mind_running(data):
        reply = _ask(data, {"action": "abort"}, timeout=STATUS_S)
        if reply is None:
            return REFUSED
        if not reply.get("ok"):
            return _refused("abort", reply)
        print(f"{reply.get('id')}: stopping (your Abort: the run ends and gives the GPU back).")
        return OK
    active = read_active(data)
    if active is None:
        print("No GPU run is active.", file=sys.stderr)
        return REFUSED
    run_id = active.get("id") if isinstance(active.get("id"), str) and re.fullmatch(ID_RE, active["id"]) else "-"
    if active.get("mode") != "cli" or _owner(active) != "running":
        print(f"{run_id}: its process is not running; the mind's next start records it as interrupted.",
              file=sys.stderr)
        return REFUSED
    request = data / ABORT
    request.parent.mkdir(parents=True, exist_ok=True)
    request.write_text(json.dumps({"by": "cli", "at": time.time()}), encoding="utf-8")
    print(f"{run_id}: asked to stop; it sees the request within {STOP_POLL_S:g} s and ends with the full restore.")
    return OK


def _status_text(s: dict) -> str:
    lines = []
    if s.get("id") is None:
        lines.append("No GPU run is active.")
    else:
        where = f", phase {s['phase']} ({s['index'] + 1}/{s['phases']})" if s.get("phase") else ""
        elapsed = s.get("elapsed_s")
        lines.append(f"GPU run {s['id']}: {s.get('state')}{where}, "
                     f"{round(elapsed / 60) if isinstance(elapsed, (int, float)) else '-'} min in, "
                     f"about {s.get('est_left_min')} min left, VRAM peak {s.get('vram_peak_mb') or '-'} MB")
        f = s.get("foreign")
        if f:
            lines.append(f"Another program is using the GPU ({f.get('pids')} processes, {f.get('vram_mb')} MB): "
                         "the guild stays quiet until it has been gone 5 minutes.")
    for name in MARKERS:
        m = s.get(name)
        if m:
            lines.append(f"{name}: {m.get('code') or '-'} (run {m.get('id') or '-'})")
    refused = s.get("refused")
    if refused:
        lines.append(f"Last go refused: {refused.get('code')}: {refused.get('message')}")
    return "\n".join(lines)


def cmd_status(a, data: Path) -> int:
    if mind_running(data):
        reply = _ask(data, {"action": "status"}, timeout=STATUS_S)
        if reply is None:
            return REFUSED
        if not reply.get("ok"):
            return _refused("status", reply)
        shown = {k: v for k, v in reply.items() if k != "foreign_names"}   # names stay in the console
        print(json.dumps(shown, sort_keys=True) if a.json else _status_text(shown))
        return OK
    active = read_active(data)
    out = {"mind": "stopped", "active": None, **{name: read_marker(data, rel) for name, rel in MARKERS.items()}}
    if active is not None:
        out["active"] = {k: active.get(k) for k in ("id", "attempt", "state", "phase", "mode", "by")}
        out["active"]["owner"] = _owner(active)
    if a.json:
        print(json.dumps(out, sort_keys=True))
        return OK
    act = out["active"]
    lines = ["No GPU run is active." if act is None else
             f"GPU run {act['id']} attempt {act['attempt']}: {act['state']} (phase {act['phase'] or '-'}), "
             f"{act['mode']} mode, its process {act['owner']}"]
    lines += [f"{name}: {m.get('code') or '-'} (run {m.get('id') or '-'})"
              for name in MARKERS if (m := out[name])]
    print("\n".join(lines))
    return OK


def cmd_ledger(a, data: Path) -> int:
    rows = [r for r in entries(data) if r.get("kind") == "receipt"][-a.last:]
    if not rows:
        print("No receipts yet.")
    for row in rows:
        run_id, attempt = row.get("id"), row.get("attempt")
        receipt = row
        if isinstance(run_id, str) and re.fullmatch(ID_RE, run_id) and type(attempt) is int and attempt >= 1:
            try:
                receipt = json.loads((data / RUNS / run_id / str(attempt) / "receipt.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                receipt = row
        print(_receipt_line(receipt if isinstance(receipt, dict) else row))
    return OK


def rehearsal_plan(data: Path, hold_min: float, *, now: float) -> Plan:
    """rehearsal-1: one `hold` phase, exclusive, the stand-in trainer (it loads nothing on the GPU) for
    `hold_min` minutes on the mind venv's python."""
    from leeroy_mind.lifecycle import venv_python
    steps = max(int(round(hold_min * 60)), 1)
    python = venv_python(Path(data).resolve().parent)
    return Plan(id=REHEARSAL, track="rehearsal",
                purpose=f"rehearse the run protocol: a stand-in trainer holds the GPU for {hold_min:g} minutes, "
                        "loading nothing",
                prepared=float(now), inputs=(), disk_gib=0.0, ram_gib=0.0, checks=REHEARSAL_CHECKS,
                phases=(Phase("hold", "exclusive", float(hold_min), 0.0,
                              (str(python), "-m", "leeroy_mind.gputrain.fake_trainer", "--steps", str(steps),
                               "--every-ms", "1000")),))


def cmd_rehearsal(a, data: Path) -> int:
    active = read_active(data)
    if active is not None and active.get("id") == REHEARSAL:
        print(f"{REHEARSAL} is under way: wait for its end before preparing it again.", file=sys.stderr)
        return REFUSED
    plan = rehearsal_plan(data, a.hold_min, now=time.time())
    path = data / PLANS / f"{REHEARSAL}.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(dump(plan).encode("utf-8"))
    os.replace(tmp, path)
    load(path)                         # the file is a valid plan
    print(f"wrote {REHEARSAL} (digest {digest(path)[:12]}, about {a.hold_min:g} min): preview it with "
          f"`show {REHEARSAL}`")
    return OK


COMMANDS = {"plans": cmd_plans, "show": cmd_show, "go": cmd_go, "abort": cmd_abort, "status": cmd_status,
            "ledger": cmd_ledger, "rehearsal": cmd_rehearsal}


def main(argv: list[str] | None = None) -> int:
    try:
        a = parser().parse_args(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else OK if e.code is None else USAGE
    from leeroy_mind.config import default_data_dir
    data = (Path(a.data_dir) if a.data_dir else default_data_dir()).resolve()
    if not data.is_dir():
        print(f"{a.action}: the data dir does not exist; pass --data-dir with the mind's data dir", file=sys.stderr)
        return USAGE
    try:
        return COMMANDS[a.action](a, data)
    except KeyboardInterrupt:
        return CUT_SHORT
    except Exception as e:
        print(f"{a.action} failed: code={type(e).__name__}", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    sys.exit(main())
