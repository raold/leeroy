"""The console's GPU runs panel (the GPU training track's G7; leeroy_mind/gputrain/README.md): his prepared
plans with their previews and digests, his Go, Not now and Abort run, the run under way, the markers a run
left and the last receipts. The mind decides everything through its `gpu_run` op: this view forwards his
actions, as the mind checks them, and shows its answers in its words.

    GET  /api/gpurun        {"mind": running | stopped | unknown, "enabled", "why", "plans", "active",
                            "foreign_names", "refused", "error", "markers", "restore_failed", "receipts"}:
                            each plan with its digest and preview (or {"id", "error"}), the run under way,
                            the names of the foreign GPU programs while a hold lasts (shown to him only, never
                            logged), every marker file, and the last RECEIPTS receipts. With the mind running,
                            the plans, the run and the previews are its op's (a preview, with the checks the
                            mind took for it, is kept PREVIEW_S for its digest); otherwise the plan, ledger,
                            receipt and active.json files are read, read-only, and a preview takes no checks.
                            ?brief=1 (the closed panel's poll: the button's count, the strip's line) reads
                            the files only, whatever the mind's state, with no previews and no receipts: the
                            mind's endpoint logs every request, and this one comes every minute.
    POST /api/gpurun        {"action": "show", "id"} | {"action": "go", "id", "digest"} | {"action": "abort"} |
                            {"action": "veto", "guid", "on"} | {"action": "clear", "marker"}: checked as the
                            mind checks them (gputrain.control.arguments), then on to its op. A go waits GO_S,
                            the CLI's own wait: the mind answers once the run's own preflight passed (25-30 s,
                            more for large inputs); every other action the link's usual STATUS_S (show,
                            SHOW_S). /api/gpu's gates: --no-control refuses every action but show (403), and
                            a start or stop of the mind under way refuses every one (409). With the mind
                            stopped a go answers mind_stopped, show reads the plan file, and abort asks a
                            CLI-mode run to stop through gputrain/abort.request, the file the CLI honours.
    GET  /api/gpurun/sheet  ?guid=<int>&version=<int>: <selfie data>/identity/<guid>/<version>/sheet.jpg (the
                            photo identity track's contact sheet), its path built from those two integers
                            only: 400 for anything else, 404 when there is none (imagefiles.read_image: a
                            regular JPEG, no link or junction on the way).
    POST /api/gpu           Free GPU. With the mind stopped, a CLI-mode GPU run may hold the GPU, and the
                            console's own unload (gpuview.stopped) would drive Ollama beside it. So a pause
                            first looks for one: a run under way (cli.lock held, active.json in CLI mode) is
                            asked to stop (abort.request: his stop wins, and the CLI's own stop unloads its
                            models; with the mind stopped nothing loads the live model again); a CLI go that
                            holds the lock but has not claimed its run yet, or a lock that cannot be probed,
                            is refused in words; with none, the app's own route (ConsoleApp._api_gpu) runs as
                            before. Everything else on /api/gpu goes to that route unchanged. routes() is
                            unpacked right after the app's /api/gpu entries, so this entry is the one in force.

cli.lock is probed without waiting for it (cli_held). On Windows, the live machine, it is never taken: msvcrt's
byte lock is mandatory, so a read of the locked byte fails while a CLI go holds it. Elsewhere (flock is advisory;
only CI runs there) the probe takes the lock for an instant and releases it, as app.instance_lock_held does, so
a CLI go at that very instant would be refused run_active. A lock that cannot be probed is unknown: nothing is
asked to stop and nothing is unloaded, and he is told so. Logs carry ids and codes only: never a plan's text, a
preview or a program name."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
from datetime import datetime
from pathlib import Path
from weakref import WeakKeyDictionary

from .. import endpoint
from ..gputrain.ledger import (ABORT, ATTACH_FAILED, CLI_LOCK, PLANS, RUNS, entries, go_digest, plans,
                               read_active, read_marker)
from ..gputrain.plan import ID_RE, RESTORE_MIN, Check, Plan, PlanError, digest, load, preview, quiet_min
from ..imagefiles import MAX_FACE_BYTES, read_image
from . import mindlink
from .httpd import BadRequest, Request, Response, digits, json_response, text
from .mindlink import LinkError

GO_S = 180.0        # a go is answered after the run's own preflight: the CLI's GO_S (gputrain.__main__)
SHOW_S = 10.0       # a preview: the mind awaits a fresh worldserver answer (1 s at most) and git, once
PREVIEW_S = 30.0    # a plan's preview, with the checks the mind took for it, is asked again after this
# All the previews one GET asks for, together: with plans and status (STATUS_S each) well inside the page's 30 s
# GET deadline. A plan whose preview has not come by then is "not ready" (no Go) until a later GET brings it.
PREVIEWS_S = 10.0
ASK_MIN_S = 1.0     # less time than this left: that preview is not asked for in this GET
RECEIPTS = 5
MAX_PLANS = 24
MAX_NAMES = 8
POST_ACTIONS = ("show", "go", "abort", "veto", "clear")
READS = ("show",)   # what --no-control still allows: it changes nothing
MIND_STOPPED = "The mind is stopped: ask Claude to run it from the CLI."
NO_CLI_RUN = "The mind is stopped and no GPU run from the command line is under way."
CLI_STARTING = "A GPU run from the command line is starting: press Abort run again in a moment."
CLI_UNDER_WAY = "A GPU run started from the command line is under way: press Abort run to stop it first."
CLI_UNKNOWN = ("Can't tell whether a GPU run from the command line holds the GPU: GPU use was not changed. "
               "Try again in a moment.")
CLI_UNKNOWN_ABORT = ("Can't tell whether a GPU run from the command line is under way: nothing was asked to stop. "
                     "Try again in a moment, or press Ctrl+C in its window.")
FREE_GPU_CLI = ("A GPU run started from the command line holds the GPU: it was asked to stop, and gives the GPU "
                "back as it ends.")
UNWRITTEN = "The stop request could not be written: nothing was asked to stop."
CONTROL_OFF = "Control is off: GPU runs are read-only in this console."
BUSY = "Wait for the current mind action to finish."
UNKNOWN = "The mind's state is unknown: GPU runs wait until it is known."
UNANSWERED = "The mind did not confirm this GPU run action. Check its state before trying again."
GO_UNANSWERED = "The mind did not answer in time: the run may have started. Check its state before trying again."
NO_PLAN = "There is no plan with that id."
BAD_PLAN = "This plan cannot be read: prepare it again."
_ID = re.compile(ID_RE)
_HEX = re.compile(r"[0-9a-f]{64}")
_CODE = re.compile(r"[a-z0-9_]{1,40}")
_STATE = re.compile(r"[A-Z_]{1,30}")

log = logging.getLogger("leeroy_mind.console")


# -- what the page may be shown -------------------------------------------------------------------------------

def _num(x) -> bool:
    return type(x) in (int, float) and math.isfinite(x)


def _int(x) -> int | None:
    return x if type(x) is int else None


def _text(x, most: int) -> str | None:
    return x[:most] if isinstance(x, str) else None


def _code(x) -> str | None:
    return x if isinstance(x, str) and _CODE.fullmatch(x) else None


def _plan_id(x) -> str | None:
    return x if isinstance(x, str) and _ID.fullmatch(x) else None


def plan_entry(p) -> dict | None:
    """One plan as the panel shows it: {"id", "error"} for one that cannot be run, else its summary
    (the mind's `plans` shape) with its 64-hex digest."""
    if not isinstance(p, dict):
        return None
    pid = _plan_id(p.get("id"))
    if "error" in p or not (isinstance(p.get("digest"), str) and _HEX.fullmatch(p["digest"])) or pid is None:
        return {"id": pid, "error": _code(p.get("error")) or "bad_plan"}
    return {"id": pid, "track": _text(p.get("track"), 20) or "", "purpose": _text(p.get("purpose"), 300) or "",
            "digest": p["digest"], **{k: p[k] if _num(p.get(k)) else None for k in ("est_min", "quiet_min", "vram_gib")},
            "phases": _int(p.get("phases")), "went": p.get("went") is True}


def active_entry(s) -> dict | None:
    """The run under way from the mind's status (runner.STATUS_KEYS); None when there is none."""
    if not isinstance(s, dict) or _plan_id(s.get("id")) is None:
        return None
    f = s.get("foreign")
    return {"id": s["id"], "state": s["state"] if isinstance(s.get("state"), str) and _STATE.fullmatch(s["state"])
            else "UNKNOWN", "phase": _text(s.get("phase"), 64), "index": _int(s.get("index")),
            "phases": _int(s.get("phases")), "elapsed_s": s["elapsed_s"] if _num(s.get("elapsed_s")) else None,
            "est_left_min": s["est_left_min"] if _num(s.get("est_left_min")) else None,
            "vram_peak_mb": _int(s.get("vram_peak_mb")),
            "foreign": {"pids": _int(f.get("pids")), "vram_mb": _int(f.get("vram_mb"))} if isinstance(f, dict) else None}


def foreign_names(names, active: dict | None) -> list[str]:
    """The foreign programs' names while a hold lasts (FOREIGN_ABORT), for him to read; never logged."""
    if active is None or active["state"] != "FOREIGN_ABORT" or not isinstance(names, list):
        return []
    return [n[:64] for n in names[:MAX_NAMES] if isinstance(n, str) and n]


def refused_entry(r) -> dict | None:
    if not isinstance(r, dict):
        return None
    return {"code": _code(r.get("code")) or "refused", "message": _text(r.get("message"), 300) or ""}


def receipt_entry(r: dict) -> dict:
    return {"id": _plan_id(r.get("id")), "attempt": _int(r.get("attempt")), "track": _text(r.get("track"), 20),
            "outcome": _code(r.get("outcome")), "code": _code(r.get("code")) or "", "by": _code(r.get("by")),
            "kill_ms": _int(r.get("kill_ms")), "restore_ms": _int(r.get("restore_ms")),
            "live_gpu": r.get("live_gpu") if isinstance(r.get("live_gpu"), bool) else None,
            **{k: r[k] if _num(r.get(k)) else None for k in ("quiet_s", "ended")}}


# -- the files, read-only --------------------------------------------------------------------------------------

def marker_files() -> dict[str, str]:
    """Every marker a run or a start leaves: the mind's op clears all but attach_failed (a start ends it)."""
    from ..gputrain.control import MARKERS
    return {**MARKERS, "attach_failed": ATTACH_FAILED}


def last_receipts(data_dir: Path, n: int = RECEIPTS) -> list[dict]:
    """The ledger's last `n` receipts, each read from its receipt.json when that can be read (the ledger line
    otherwise), as `python -m leeroy_mind.gputrain ledger` reads them."""
    out = []
    for row in [r for r in entries(data_dir) if r.get("kind") == "receipt"][-n:]:
        found = row
        run_id, attempt = _plan_id(row.get("id")), _int(row.get("attempt"))
        if run_id is not None and attempt is not None and attempt >= 1:
            try:
                raw = json.loads((Path(data_dir) / RUNS / run_id / str(attempt) / "receipt.json").read_text(
                    encoding="utf-8"))
                found = raw if isinstance(raw, dict) else row
            except (OSError, ValueError):
                found = row
        out.append(receipt_entry(found))
    return out


def read_files(data_dir: Path, *, receipts: bool) -> dict:
    markers = {name: read_marker(data_dir, rel) for name, rel in marker_files().items()}
    out = {"markers": markers, "restore_failed": markers["restore_failed"] is not None}
    if receipts:
        out["receipts"] = last_receipts(data_dir)
    return out


def _local(ts: float) -> datetime:
    return datetime.fromtimestamp(ts).astimezone()


def summary(data_dir: Path, plan: Plan, plan_digest: str) -> dict:
    """A plan's summary in the mind's own shape (GpuRuns._summary)."""
    gpu = [p for p in plan.phases if p.quiet]
    return {"id": plan.id, "track": plan.track, "purpose": plan.purpose, "digest": plan_digest,
            "est_min": round(sum(p.est_min for p in plan.phases), 1), "quiet_min": round(quiet_min(plan), 1),
            "vram_gib": max((p.vram_gib for p in gpu), default=0.0), "phases": len(plan.phases),
            "went": go_digest(data_dir, plan.id) == plan_digest}


def file_preview(plan: Plan, note: str) -> str:
    """The preview with no checks taken: only the mind takes them (`note` says why there are none)."""
    return preview(plan, [Check("mind running", False, note)], [], local=_local)


def file_plans(data_dir: Path, *, previews: bool, note: str) -> list[dict]:
    out = []
    for path, plan in plans(data_dir)[:MAX_PLANS]:
        stem = _plan_id(path.stem)
        if isinstance(plan, PlanError):
            out.append({"id": stem, "error": plan.code})
            continue
        try:
            entry = plan_entry(summary(data_dir, plan, digest(path)))
        except OSError:
            out.append({"id": stem, "error": "bad_plan"})
            continue
        if previews:
            entry["preview"] = file_preview(plan, note)
        out.append(entry)
    return out


def file_show(data_dir: Path, plan_id: str, note: str) -> dict:
    path = Path(data_dir) / PLANS / f"{plan_id}.toml"
    if not path.is_file():
        return {"ok": False, "error": "no_plan", "message": NO_PLAN}
    try:
        plan, plan_digest = load(path), digest(path)
    except (PlanError, OSError):
        return {"ok": False, "error": "bad_plan", "message": BAD_PLAN}
    return {"ok": True, **summary(data_dir, plan, plan_digest), "preview": file_preview(plan, note)}


def cli_held(data_dir: Path) -> bool | None:
    """Whether a CLI-mode go holds gputrain/cli.lock, probed without waiting. On Windows (the live machine) it is
    never taken: msvcrt's byte lock is mandatory, so a read of the locked byte fails while another handle holds
    it. Elsewhere (flock is advisory; CI only) the lock is taken for an instant and released, as
    app.instance_lock_held does. None: unknown."""
    from ..app import AlreadyRunning, InstanceLock
    path = Path(data_dir) / CLI_LOCK
    if not path.exists():
        return False
    if os.name == "nt":
        try:
            with open(path, "rb") as f:
                f.read(1)
        except PermissionError:
            return True
        except OSError:
            return None
        return False
    try:
        probe = InstanceLock(path).acquire()
    except AlreadyRunning:
        return True
    except OSError:
        return None
    probe.release()
    return False


def cli_state(data_dir: Path) -> tuple[str, dict | None]:
    """("running", its active.json) while a CLI-mode run is under way (its lock held and active.json in CLI
    mode); "starting" while a CLI go holds the lock with no run claimed yet; "unknown" when the lock cannot be
    probed, whatever active.json says; "none" when no CLI go holds the lock (an active.json a dead CLI run left
    included: the mind's next start records it)."""
    held = cli_held(data_dir)
    if held is None:
        return "unknown", None
    if held is False:
        return "none", None
    active = read_active(data_dir)
    if active is not None and active.get("mode") == "cli":
        return "running", active
    return "starting", None


def file_active(data_dir: Path, mind: str, now: float) -> dict | None:
    """The run active.json records, with the mind not running: a CLI-mode run's own state (its process
    running while it holds cli.lock), or one a mind left (gone once the mind is stopped)."""
    a = read_active(data_dir)
    if a is None or _plan_id(a.get("id")) is None:
        return None
    entry = active_entry({k: a.get(k) for k in ("id", "state", "phase", "index")})
    phases = total = None
    try:
        plan = load(Path(data_dir) / PLANS / f"{a['id']}.toml")
        phases = len(plan.phases)
        gpu = [p for p in plan.phases if p.quiet]
        total = sum(p.est_min for p in plan.phases) + (RESTORE_MIN[gpu[-1].mode] if gpu else 0.0)
    except (PlanError, OSError):
        pass
    elapsed = max(now - a["started"], 0.0) if _num(a.get("started")) else None
    mode = "cli" if a.get("mode") == "cli" else "mind"
    if mode == "cli":
        held = cli_held(data_dir)
        owner = "running" if held else "gone" if held is False else "unknown"
    else:
        owner = "gone" if mind == "stopped" else "unknown"
    entry.update(phases=phases, elapsed_s=None if elapsed is None else round(elapsed, 1),
                 est_left_min=None if total is None or elapsed is None else round(max(total - elapsed / 60, 0.0), 1),
                 mode=mode, owner=owner, attempt=_int(a.get("attempt")))
    return entry


def request_abort(data_dir: Path, now: float) -> None:
    """His abort of a CLI-mode run: gputrain/abort.request, which its poll looks for every second (the same
    file `python -m leeroy_mind.gputrain abort` writes); its owner abort ends with the full restore."""
    path = Path(data_dir) / ABORT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"by": "console", "at": now}), encoding="utf-8")


def selfie_data(data_dir: Path) -> Path:
    """The selfie worker's data dir, as the mind finds it ([selfies] data, LEEROY_SELFIE_DATA, the checkout's)."""
    from ..selfies.config import SelfieCfg, load_selfie_config, worker_data
    try:
        cfg = load_selfie_config(Path(data_dir) / "mind.toml")
    except Exception:
        cfg = SelfieCfg()
    return worker_data(cfg)


# -- the routes -----------------------------------------------------------------------------------------------

class GpuRunView:
    """The panel's routes over one ConsoleApp (its controls, its view of the mind, its link)."""

    def __init__(self, app):
        self.app = app
        self.data_dir = Path(app.s.data_dir)
        self._previews: dict[str, tuple[str, float, str]] = {}  # plan id -> (digest, when, the mind's preview)

    def _mind(self) -> str:
        state = self.app.view.state
        if state == "running" and self.app.link is not None:
            return "running"
        return "stopped" if state in ("stopped", "crashed") else "unknown"

    def _why(self, mind: str) -> str | None:
        controls = self.app.controls
        if not controls.enabled:
            return controls.reason or CONTROL_OFF
        if controls.busy is not None:
            return BUSY
        return {"stopped": MIND_STOPPED, "unknown": UNKNOWN}.get(mind)

    async def _ask(self, args: dict, timeout: float = mindlink.STATUS_S) -> dict:
        reply = await asyncio.to_thread(self.app.link.call, self.app._mind_pids(), "gpu_run", args, timeout=timeout)
        return reply if isinstance(reply, dict) else {"ok": False, "error": "bad_reply", "message": UNANSWERED}

    def _keep(self, reply: dict) -> None:
        pid, d, text_ = reply.get("id"), reply.get("digest"), reply.get("preview")
        if (reply.get("ok") is True and _plan_id(pid) and isinstance(d, str) and _HEX.fullmatch(d)
                and isinstance(text_, str)):
            self._previews[pid] = (d, self.app._monotonic(), text_[:8000])

    async def _preview(self, entry: dict, deadline: float) -> str | None:
        """The plan's preview: one kept for its digest, else the mind's `show` within what is left of this GET's
        PREVIEWS_S. None: not ready (not asked in time, or no answer), and no Go is offered for it."""
        kept = self._previews.get(entry["id"])
        now = self.app._monotonic()
        if kept is not None and kept[0] == entry["digest"] and now - kept[1] < PREVIEW_S:
            return kept[2]
        if deadline - now >= ASK_MIN_S:
            try:
                self._keep(await self._ask({"action": "show", "id": entry["id"]}, min(SHOW_S, deadline - now)))
            except LinkError:
                pass
        kept = self._previews.get(entry["id"])
        return kept[2] if kept is not None and kept[0] == entry["digest"] else None

    async def get(self, req: Request):
        brief = req.query.get("brief") == ["1"]
        app, mind = self.app, self._mind()
        out = {"ok": True, "mind": mind, "enabled": app.controls.enabled, "why": self._why(mind), "plans": [],
               "active": None, "foreign_names": [], "refused": None, "error": None,
               **await asyncio.to_thread(read_files, self.data_dir, receipts=not brief)}
        if mind == "running" and not brief:
            try:
                listed = await self._ask({"action": "plans"})
                status = await self._ask({"action": "status"})
                if listed.get("ok") is not True or status.get("ok") is not True:
                    refusal = listed if listed.get("ok") is not True else status
                    raise LinkError(_text(refusal.get("message"), 200) or _code(refusal.get("error")) or "refused")
            except LinkError as e:
                out["error"] = str(e)[:200]
            else:
                found = listed.get("plans") if isinstance(listed.get("plans"), list) else []
                out["plans"] = [e for e in map(plan_entry, found[:MAX_PLANS]) if e is not None]
                out["active"] = active_entry(status)
                out["foreign_names"] = foreign_names(status.get("foreign_names"), out["active"])
                out["refused"] = refused_entry(status.get("refused"))
                if not brief:
                    deadline = app._monotonic() + PREVIEWS_S
                    for entry in out["plans"]:
                        if "error" not in entry:
                            entry["preview"] = await self._preview(entry, deadline)
                self._previews = {k: v for k, v in self._previews.items()
                                  if any(e.get("id") == k for e in out["plans"])}
                return json_response(200, out)
        note = "no answer" if mind == "running" else "stopped" if mind == "stopped" else "unknown"
        out["plans"] = await asyncio.to_thread(file_plans, self.data_dir, previews=not brief, note=note)
        out["active"] = await asyncio.to_thread(file_active, self.data_dir, mind, app._clock())
        return json_response(200, out)

    async def post(self, req: Request):
        app = self.app
        body = req.json()
        action = body.get("action")
        if action not in POST_ACTIONS:
            return json_response(400, {"ok": False, "error": "invalid_action",
                                       "message": "GPU runs take show, go, abort, veto or clear."})
        if action not in READS and not app.controls.enabled:
            return json_response(403, {"ok": False, "error": "control_disabled",
                                       "message": app.controls.reason or CONTROL_OFF})
        if app.controls.busy is not None:
            return json_response(409, {"ok": False, "error": "mind_unavailable", "message": BUSY})
        mind = self._mind()
        if action == "go" and mind == "stopped":  # whatever it names: no go without the mind
            return json_response(409, {"ok": False, "error": "mind_stopped", "message": MIND_STOPPED})
        try:
            args = endpoint.gpu_run_args(body)
        except endpoint.BadRequest as exc:
            return json_response(400, {"ok": False, "error": "invalid_action", "message": str(exc)})
        if mind != "running":
            return await self._without_mind(args, mind)
        timeout = GO_S if action == "go" else SHOW_S if action == "show" else mindlink.STATUS_S
        try:
            reply = await self._ask(args, timeout)
        except LinkError as e:
            if not e.unanswered:  # never sent: the endpoint could not be located or checked
                message = f"The console cannot reach the mind ({str(e)[:200]}): nothing was sent."
            else:
                message = GO_UNANSWERED if action == "go" else UNANSWERED
            return json_response(409, {"ok": False, "error": "mind_unavailable", "message": message})
        if action == "show":
            self._keep(reply)
        ok = reply.get("ok") is True
        return json_response(200 if ok else 409, {**reply, "ok": ok})

    async def _without_mind(self, args: dict, mind: str):
        action = args["action"]
        if action == "show":
            reply = await asyncio.to_thread(file_show, self.data_dir, args["id"], mind)
            return json_response(200 if reply["ok"] else 409, reply)
        error = "mind_stopped" if mind == "stopped" else "mind_unavailable"
        if action != "abort":
            return json_response(409, {"ok": False, "error": error,
                                       "message": MIND_STOPPED if mind == "stopped" else UNKNOWN})
        state, active = await asyncio.to_thread(cli_state, self.data_dir)
        if state == "running":
            run_id = await self._ask_cli_to_stop(active, "abort")
            if run_id is None:
                return json_response(409, {"ok": False, "error": "abort_unwritten", "message": UNWRITTEN})
            return json_response(200, {"ok": True, "id": run_id, "stopping": True,
                                       "message": f"{run_id}: asked to stop. It sees the request within a second "
                                                  "and ends with the full restore."})
        words = {"starting": CLI_STARTING, "unknown": CLI_UNKNOWN_ABORT}.get(
            state, NO_CLI_RUN if mind == "stopped" else UNKNOWN)
        return json_response(409, {"ok": False, "error": error, "message": words})

    async def _ask_cli_to_stop(self, active: dict, why: str) -> str | None:
        """abort.request for the CLI-mode run `active` names; its id ("-" when unreadable), None when the file
        could not be written."""
        run_id = _plan_id(active.get("id")) or "-"
        try:
            await asyncio.to_thread(request_abort, self.data_dir, self.app._clock())
        except OSError as e:
            log.warning("console_gpu_run_abort_failed id=%s why=%s error=%s", run_id, why, type(e).__name__)
            return None
        log.info("console_gpu_run_abort_requested id=%s why=%s", run_id, why)
        return run_id

    async def free_gpu(self, req: Request):
        """POST /api/gpu: a Free GPU press with the mind stopped is checked for a CLI-mode run first (the
        module docstring); anything else is the app's own route, unchanged."""
        app = self.app
        try:
            args = endpoint.gpu_args(req.json())
        except (endpoint.BadRequest, BadRequest):
            return await app._api_gpu(req)
        if (args["action"] != "pause" or not app.controls.enabled or app.controls.busy is not None
                or app.view.state not in ("stopped", "crashed")):
            return await app._api_gpu(req)
        state, active = await asyncio.to_thread(cli_state, self.data_dir)
        if state == "none":
            return await app._api_gpu(req)
        view = app._gpu_view()
        if state == "running":
            if await self._ask_cli_to_stop(active, "free_gpu") is None:
                return json_response(409, {**view, "ok": False, "error": "gpu_run_cli", "message": UNWRITTEN,
                                           "refusal": UNWRITTEN})
            return json_response(200, {**view, "ok": True, "message": FREE_GPU_CLI})
        words = CLI_UNDER_WAY if state == "starting" else CLI_UNKNOWN
        return json_response(409, {**view, "ok": False, "error": "gpu_run_cli", "message": words, "refusal": words})

    async def sheet(self, req: Request):
        guids, versions = req.query.get("guid", []), req.query.get("version", [])
        guid = digits(guids[0], 10) if len(guids) == 1 else None
        version = digits(versions[0], 10) if len(versions) == 1 else None
        if guid is None or not 0 < guid < 1 << 32 or version is None or not version < 1 << 31:
            return json_response(400, {"ok": False, "error": "guid: one member's guid; version: one persona version"})
        root = await asyncio.to_thread(selfie_data, self.data_dir) / "identity"
        data = await asyncio.to_thread(read_image, root / str(guid) / str(version) / "sheet.jpg", root,
                                       maximum=MAX_FACE_BYTES)
        if data is None:
            return text(404, "no sheet")
        return Response(200, data, "image/jpeg", [("Cache-Control", "private, max-age=60"),
                                                  ("Cross-Origin-Resource-Policy", "same-origin")])


_VIEWS: WeakKeyDictionary = WeakKeyDictionary()


def view(app) -> GpuRunView:
    """The app's one GpuRunView (its preview cache lives there)."""
    found = _VIEWS.get(app)
    if found is None:
        found = _VIEWS[app] = GpuRunView(app)
    return found


def routes(app) -> dict:
    """The panel's routes for ConsoleApp._handle, which builds its table per request: Free GPU's POST
    included (it is unpacked after the app's own /api/gpu entries, so this one is in force)."""
    v = view(app)
    return {("GET", "/api/gpurun"): v.get, ("POST", "/api/gpurun"): v.post,
            ("GET", "/api/gpurun/sheet"): v.sheet, ("POST", "/api/gpu"): v.free_gpu}
