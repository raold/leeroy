"""MindHost: the runner's Host (runner.Host) over the running mind. Stdlib only.

What it maps:
- refusal(): GpuControl.refusal() in the runner's codes (`gpu_in_game` -> `in_game`,
  `gpu_presence_unknown` -> `presence_unknown`, `gpu_held` with an offline raid's lease ->
  `offline_raid`, any other `gpu_held` -> `gpu_held` with GpuControl's own words), else
  `owner_active` while his Discord post's lease holds (the guild is answering him). After a refused
  pause it answers once with that refusal's own code and words, so the runner refuses in them (D1).
  A CLI host polls the same call every 10 s to stop a run (G6).
- pause(run_id): first, at that moment, what GpuControl lets through: his Discord post being answered
  (`owner_active`) or the voice service on the GPU (`voice_gpu`) refuses it with nothing paused. Then
  GpuControl's pause with the run's id (`gpu:paused` = {"at", "run"}). True once the pause took
  effect and its cleanup is over, even with its unload unfinished (`gpu_pause_failed`). The cleanup
  ends by unloading every model Ollama lists, so while it is under way (`pending`: a lingering LLM
  request keeps the gate from draining) no GPU work may start: past PAUSE_WAIT_S with it, or with
  the op itself, still under way, pause raises TimeoutError, which the runner counts as maybe
  paused (`pause_timeout`, the full restore). An op that never closed the gate by then (it waits
  for GpuControl's lock or a worldserver answer) is cancelled there and refuses (`gpu_busy`). A
  pause his login, post or Resume ended, before its answer or during its cleanup, counts as taken
  and answers False: his stop says why. A pause that joins his own Free GPU (one he pressed before
  his go) took effect too, but stays his.
- resume(): `resume_now("gpu_run")`, which schedules GpuControl's own restore, and only for the
  pause this run owns: his own Free GPU is never ended by a run. Calling it again does nothing.
- ensure_live(): the live model whole on the GPU (/api/ps: size_vram == size) and the embedding
  model listed. When it is not loaded, this loads it at the live num_ctx: with no lease after
  LEASE_WAIT_S as a let-go keeps it (RELEASED_KEEP_ALIVE), under the arbiter's lock so a hand-over
  that comes meanwhile pins it after; with a lease held after LEASE_HELD_WAIT_S pinned, as that
  lease's hand-over would, without the lock (that hand-over may be waiting in the preempt for this
  very restore, after his Abort or Resume). One embed call loads the embedding model. One retry
  inside LIVE_WAIT_S. None when no live model is owed: his own Free GPU stands, or the night took
  the GPU after the resume (it swaps in the reflection model while nobody holds a lease).
- waits(quiet_min): what the run's quiet time holds back. The night: from the night scheduler
  (`running_night()`, else `due()`), displaced when the quiet time runs past the end of the
  night's quiet window (`[server]`'s, which the night uses). An offline raid: from
  `OfflineRaids.due_within`, the decision `_due` makes (the one that logs
  `offline_raid_waiting reason=gpu_paused` while the GPU is paused), asked for the quiet time.
- health(): `python -m leeroy_mind health --json --data-dir <data>` (read-only: no --toast), the
  count of FAIL checks that were not failing at the go (begin() takes that baseline).
- bot_chat_model: mod-ollama-chat's OllamaChat.Model, only while its OllamaChat.Url names this
  machine (loopback or one of its own addresses); None otherwise, as when its chat runs on another
  machine's Ollama. The conf is read only for those two keys and only while a run needs it.

Every call answers within the runner's HOST_WAIT_S, and none blocks the event loop: the release
lock's git lookup runs once in a worker thread (resolve_locks, before a go starts its run).
Logs carry ids and codes only."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import math
import re
import socket
import subprocess
import sys
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from leeroy_mind import gpucontrol
from leeroy_mind.gputrain.runner import HOST_WAIT_S, REFUSALS, RESTORE_WAIT_S
from leeroy_mind.llm.presets import LIVE as LIVE_PRESET
from leeroy_mind.logs import log
from leeroy_mind.nightly.gpu import RELEASED_KEEP_ALIVE, norm

LEASE_WAIT_S = 20.0     # with no lease, a hand-over (his login) gets this long to load the live model first
LEASE_HELD_WAIT_S = 5.0  # with a lease held, its hand-over under way gets this long
LOCK_WAIT_S = 5.0       # a free arbiter lock, before a preload with no lease
LIVE_WAIT_S = RESTORE_WAIT_S - 5.0      # ensure_live, its retry included
PAUSE_WAIT_S = HOST_WAIT_S - 10.0       # past GpuControl's own 60 s cleanup wait
HEALTH_WAIT_S = HOST_WAIT_S - 10.0
POLL_S = 1.0
PS_WAIT_S = 5.0         # one /api/ps read
EMBED_WAIT_S = 20.0
RELEASE_LOCK = "ac-release.lock"
BUILD_LOCK = Path(".superpowers") / "live-build.lock"
WARM = "gpu run restore"  # the embedding warm-up's input: a fixed phrase, never his text
BUSY = "GPU control was busy with another request; start the run again in a moment."
_CHAT_LINE = re.compile(r"^[ \t]*(OllamaChat\.(?:Url|Model))[ \t]*=[ \t]*(.*?)[ \t]*\r?$", re.MULTILINE)
_CHECK_NAME = re.compile(r"[a-z][a-z0-9-]{0,63}")


def _unquote(raw: str) -> str:
    return raw[1:-1] if len(raw) >= 2 and raw[0] == raw[-1] == '"' else raw


def local_host(host: str) -> bool:
    """Whether `host` (a URL's host) is this machine: localhost, a loopback address, or an address
    of its own (one a socket can bind). Names other than localhost and this machine's own are
    not resolved: never "local" by a lookup."""
    host = (host or "").strip().strip("[]")
    if not host:
        return False
    if host.lower() == "localhost" or host.lower() == socket.gethostname().lower():
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if ip.is_loopback:
        return True
    try:
        with socket.socket(socket.AF_INET6 if ip.version == 6 else socket.AF_INET) as s:
            s.bind((str(ip), 0))
    except OSError:
        return False
    return True


def chat_model(conf: Path) -> str | None:
    """mod-ollama-chat's model when its URL is this machine's; else None (missing file too)."""
    try:
        text = Path(conf).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    values = {key: _unquote(raw) for key, raw in _CHAT_LINE.findall(text)}  # the last one wins
    url, model = values.get("OllamaChat.Url"), values.get("OllamaChat.Model")
    if not url or not model:
        return None
    try:
        host = urlsplit(url if "//" in url else "//" + url).hostname
    except ValueError:
        return None
    return model if host and local_host(host) else None


class MindHost:
    mode = "mind"

    def __init__(self, app, *, chat_conf: Path | None = None):
        self.app = app
        self.data_dir = Path(app.data_dir)
        self.root = self.data_dir.resolve().parent  # the install: mind-data, picker-data, .superpowers
        self.chat_conf = chat_conf
        self.lease_wait_s, self.live_wait_s, self.poll_s = LEASE_WAIT_S, LIVE_WAIT_S, POLL_S
        self.pause_wait_s, self.health_wait_s = PAUSE_WAIT_S, HEALTH_WAIT_S
        self.run_id: str | None = None
        self.took_pause = False   # this run's pause took effect (its own, or joining his)
        self._refused: tuple[str, str | None] | None = None
        self._baseline: asyncio.Task | None = None
        self._release_lock: Path | None = None
        self._pausing: set[asyncio.Future] = set()

    # -- what the runner reads -----------------------------------------------------------------------

    @property
    def live_model(self) -> str:
        return self.app.cfg.models.live

    @property
    def embedding_model(self) -> str:
        return self.app.cfg.models.embedding

    @property
    def bot_chat_model(self) -> str | None:
        from leeroy_mind.app import OLLAMA_CHAT_CONF
        conf = self.chat_conf or getattr(self.app, "_chat_conf", None) or OLLAMA_CHAT_CONF
        return chat_model(conf)

    def begin(self, run_id: str) -> None:
        """A new run: its state reset, and the health baseline taken (FAIL checks at the go)."""
        self.run_id, self.took_pause, self._refused = run_id, False, None
        if self._baseline is not None and not self._baseline.done():
            self._baseline.cancel()
        self._baseline = asyncio.get_running_loop().create_task(self._fails(), name=f"gpu-run-health-{run_id}")
        self._baseline.add_done_callback(_retrieve)

    async def baselined(self) -> frozenset[str] | None:
        """The FAIL checks at the go, once taken; None when none could be taken."""
        task = self._baseline
        if task is None:
            return None
        try:
            return await asyncio.wait_for(asyncio.shield(task), self.health_wait_s)
        except Exception:
            return None

    # -- refusals, leases, locks ---------------------------------------------------------------------

    def _map(self, code: str | None, words: str | None) -> tuple[str | None, str | None]:
        if code is None:
            return None, None
        if code == "gpu_in_game":
            return "in_game", words
        if code == "gpu_presence_unknown":
            return "presence_unknown", words
        if code == "gpu_held" and "offline_raid" in self.app.arbiter.holders:
            return "offline_raid", words
        return "gpu_held", words

    def current_refusal(self) -> tuple[str | None, str | None]:
        """GpuControl's refusal now, in the runner's codes; else `owner_active` while his Discord
        conversation holds its lease (DiscordTalk takes it at his post and keeps it while the guild
        answers him: the presence his post's hook already sets). GpuControl itself lets Free GPU
        through that lease; a run never takes the GPU from under it."""
        from leeroy_mind.discord.talk import LEASE as DISCORD_LEASE
        code, words = self._map(*self.app.gpu.refusal())
        if code is None and DISCORD_LEASE in self.app.arbiter.holders:
            return "owner_active", REFUSALS["owner_active"].words
        return code, words

    def refusal(self) -> tuple[str | None, str | None]:
        """current_refusal(), but once after a refused pause that pause's own code and words."""
        if self._refused is not None:
            refused, self._refused = self._refused, None
            return refused
        return self.current_refusal()

    def holders(self) -> frozenset[str]:
        return frozenset(self.app.arbiter.holders)

    async def resolve_locks(self) -> None:
        """The release lock's path (git rev-parse, once) resolved in a worker thread, so locks() never
        runs git on the event loop."""
        if self._release_lock is None:
            await asyncio.to_thread(self._release_lock_path)

    def _release_lock_path(self) -> Path:
        if self._release_lock is None:
            self._release_lock = release_lock_path(self.root)
        return self._release_lock

    def locks(self) -> list[str]:
        return lock_codes(self.root, self._release_lock_path())

    # -- the pause and the resume --------------------------------------------------------------------

    async def pause(self, run_id: str) -> bool:
        gpu = self.app.gpu
        self.run_id, self._refused = run_id, None
        # What GpuControl lets through, read at the moment of pausing (the detector sample before it takes
        # 30 s): his Discord post being answered, and the voice service's engines on the GPU. With his
        # presence unknown, a fresh worldserver answer first (bounded): the sample may have aged it.
        await gpu.world_fresh()
        code, words = self.current_refusal()
        if code is None and "voice_gpu" in self.app.arbiter.holders:
            code, words = "voice_gpu", REFUSALS["voice_gpu"].words
        if code in ("owner_active", "voice_gpu"):
            self._refused = (code, words)
            log("gpu_run_pause_refused", id=run_id, reason=code)
            return False
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.pause_wait_s
        ends = gpu.ends
        work = asyncio.ensure_future(gpu.action({"action": "pause"}, run=run_id))
        self._pausing.add(work)
        work.add_done_callback(self._paused)
        done, _ = await asyncio.wait({work}, timeout=self.pause_wait_s)
        if not done and not gpu.paused:
            if gpu.ends == ends:
                # It never closed the gate: it still waits for GpuControl's lock (another op) or a
                # worldserver answer, and nothing was paused. Cancelled there, it is a refusal.
                work.cancel()
                self._refused = ("gpu_busy", BUSY)
                log("gpu_run_pause_refused", id=run_id, reason="gpu_busy")
                return False
            self.took_pause = True  # it closed the gate, then his login, post or Resume opened it
            return False
        if not done:  # the op itself is still under way with the gate closed: it may yet unload
            self.took_pause = True
            log("gpu_run_pause_unfinished", level=logging.WARNING, id=run_id, code="op")
            raise TimeoutError("pause_unfinished")  # maybe paused: the runner restores
        reply = work.result()  # an exception goes to the runner: maybe paused
        error = reply.get("error")
        if not (reply.get("ok") or reply.get("pending") or error in ("gpu_pause_failed", "gpu_resumed")):
            self._refused = self._map(error, reply.get("message"))
            return False
        self.took_pause = True  # it took effect (a pause his login, post or Resume ended: a hand-off to check)
        if error == "gpu_resumed":
            return False  # his stop says why
        # Its cleanup ends by unloading every model Ollama lists: GPU work starts only once it is over.
        state = await gpu.settle(max(deadline - loop.time(), 0.0))
        if state == "busy":
            log("gpu_run_pause_unfinished", level=logging.WARNING, id=run_id, code="cleanup")
            raise TimeoutError("pause_unfinished")  # maybe paused: the runner restores, no GPU work
        return state == "done"  # 'ended': his login, post or Resume ended it meanwhile; his stop says why

    def _paused(self, work: asyncio.Future) -> None:
        self._pausing.discard(work)
        _retrieve(work)

    async def close(self) -> None:
        """The shutdown drain's part: a pause request still waiting (past its bound) and the health
        baseline end with the mind."""
        work = [t for t in (*self._pausing, self._baseline) if t is not None and not t.done()]
        for t in work:
            t.cancel()
        if work:
            await asyncio.gather(*work, return_exceptions=True)

    def owns_pause(self) -> bool:
        gpu = self.app.gpu
        return bool(gpu.paused and gpu.run is not None and gpu.run == self.run_id)

    async def resume(self) -> None:
        if self.owns_pause():
            self.app.gpu.resume_now("gpu_run")  # its own restore follows as a task (D2)

    # -- the live model ------------------------------------------------------------------------------

    async def _loaded(self, timeout: float) -> list[dict] | None:
        try:
            return await asyncio.wait_for(gpucontrol.loaded(self.app.arbiter.admin, timeout=PS_WAIT_S),
                                          max(timeout, 0.01))
        except Exception:
            return None

    def _whole(self, models: list[dict] | None) -> tuple[bool, bool]:
        """(the live model loaded whole on the GPU, the embedding model loaded)."""
        live, embed = norm(self.live_model), norm(self.embedding_model)
        live_ok = embed_ok = False
        for m in models or ():
            name = norm(m.get("name", ""))
            size, vram = m.get("size", 0), m.get("size_vram", 0)
            if name == live and isinstance(size, int) and size > 0 and vram == size:
                live_ok = True
            if name == embed:
                embed_ok = True
        return live_ok, embed_ok

    def _owed(self) -> bool:
        """Whether the live model is owed now: not while his own Free GPU stands, nor while the
        night (which swaps in the reflection model when nobody holds a lease) has the GPU."""
        gpu = self.app.gpu
        if gpu.paused and gpu.run is None:
            return False
        try:
            sched = getattr(self.app, "night_scheduler", None)
            return sched is None or sched.running_night() is None
        except Exception:
            return True

    async def _until(self, deadline: float, want: tuple[bool, bool]) -> bool | None:
        """True once /api/ps shows what is wanted; False at the deadline; None once it is not owed."""
        loop = asyncio.get_running_loop()
        while True:
            got = self._whole(await self._loaded(deadline - loop.time()))
            if all(g or not w for g, w in zip(got, want)):
                return True
            if not self._owed():
                return None
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(min(self.poll_s, max(deadline - loop.time(), 0.0)))

    async def _preload(self, deadline: float) -> None:
        """The live model loaded at the live num_ctx. While a lease holds it is pinned, as that lease's
        own hand-over pins it, and without the arbiter's lock: that hand-over may be waiting in the
        preempt for this very restore. With no lease it is kept as a let-go keeps it
        (RELEASED_KEEP_ALIVE), under the lock, so a hand-over that comes meanwhile pins it after; a
        lock held longer than LOCK_WAIT_S is GPU work under way, which is left alone."""
        arbiter = self.app.arbiter
        loop = asyncio.get_running_loop()
        options = {"num_ctx": LIVE_PRESET.options["num_ctx"]}
        locked = False
        if arbiter.paused:
            return
        if not arbiter.holders:
            try:
                await asyncio.wait_for(arbiter._lock.acquire(), max(min(LOCK_WAIT_S, deadline - loop.time()), 0.01))
            except TimeoutError:
                return
            locked = True
        try:
            if arbiter.paused or (locked and arbiter.holders):
                return  # a pause, or a lease taken meanwhile: its hand-over pins it next
            keep = -1 if arbiter.holders else RELEASED_KEEP_ALIVE
            await asyncio.wait_for(arbiter.admin.preload(self.live_model, keep, options=options),
                                   max(deadline - loop.time(), 0.01))
        except Exception as e:
            log("gpu_run_preload_failed", level=logging.WARNING, error=type(e).__name__)
        finally:
            if locked:
                arbiter._lock.release()

    async def _warm(self, deadline: float) -> None:
        loop = asyncio.get_running_loop()
        try:
            await asyncio.wait_for(self.app.llm.embed(self.embedding_model, [WARM]),
                                   max(min(EMBED_WAIT_S, deadline - loop.time()), 0.01))
        except Exception as e:
            log("gpu_run_embed_failed", level=logging.WARNING, error=type(e).__name__)

    async def ensure_live(self) -> bool | None:
        gpu = self.app.gpu
        if gpu.paused and gpu.run is not None:
            return False  # the run's own pause is still in force: the resume did not happen
        if not self._owed():
            return None
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.live_wait_s
        for attempt in range(2):
            # A lease's hand-over loads it pinned: wait a moment for one under way, LEASE_WAIT_S for
            # one that may come (his login); the retry waits for nothing.
            held = min(self.lease_wait_s, LEASE_HELD_WAIT_S)
            wait = 0.0 if attempt else held if self.app.arbiter.holders else self.lease_wait_s
            whole = await self._until(min(loop.time() + wait, deadline), (True, False))
            if whole is None:
                return None
            if not whole:
                await self._preload(deadline)
            await self._warm(deadline)
            confirmed = await self._until(min(deadline, loop.time() + self.live_wait_s / 2), (True, True))
            if confirmed is not False:
                return confirmed
            if loop.time() >= deadline:
                break
        return False

    # -- what waits ----------------------------------------------------------------------------------

    def _night(self, quiet_min: float) -> str | None:
        app = self.app
        sched = getattr(app, "night_scheduler", None)
        if sched is None:
            return None
        try:
            night = sched.running_night() or sched.due()
        except Exception:
            return None
        if night is None:
            return None
        quiet = getattr(sched.settings, "quiet", None)
        if quiet is not None:
            from leeroy_mind.server.clock import in_window, window_bounds
            local = app.clock.local()
            if in_window(local, quiet):
                _, end = window_bounds(local, quiet, clock=app.clock)
                if app.clock.now() + quiet_min * 60 > end:
                    return f"tonight's night run is displaced (its window ends {quiet[1]:%H:%M})"
        return f"tonight's night run (paused {math.ceil(quiet_min)} min)"

    def _raid(self, quiet_min: float) -> str:
        app = self.app
        offline = getattr(getattr(app, "guild", None), "offline", None)
        try:
            at = offline.due_within(quiet_min * 60) if offline is not None else None
        except Exception:
            at = None
        if at is None:
            return "no offline raid due"
        when = datetime.fromtimestamp(at, app.clock.local().tzinfo)
        return f"an offline raid due at {when:%H:%M} waits"

    def waits(self, quiet_min: float) -> list[str]:
        night = self._night(quiet_min)
        return ([night] if night else []) + [self._raid(quiet_min)]

    # -- health --------------------------------------------------------------------------------------

    def health_argv(self) -> list[str]:
        return [sys.executable, "-m", "leeroy_mind", "health", "--json", "--data-dir", str(self.data_dir)]

    async def _fails(self) -> frozenset[str] | None:
        """The names of the FAIL checks `health --json` prints now; None when it gave no answer."""
        return await health_fails(self.health_argv())

    async def health(self) -> int:
        """FAIL checks new since the go (all of them when the go's baseline is missing). Raises
        TimeoutError past health_wait_s; the runner records that as a metric."""
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        base = await self.baselined()
        now = await asyncio.wait_for(self._fails(), max(self.health_wait_s - (loop.time() - t0), 0.01))
        if now is None:
            raise ValueError("health gave no answer")
        return len(now - (base or frozenset()))


def release_lock_path(root: Path) -> Path:
    """Where `ac-release.sh` keeps its lock for the checkout at `root` (git rev-parse --git-path; a
    blocking git call), or `<root>/.git/ac-release.lock` when git cannot say."""
    root = Path(root)
    path = root / ".git" / RELEASE_LOCK
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-path", RELEASE_LOCK],
                             capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if out.returncode == 0 and out.stdout.strip():
            found = Path(out.stdout.strip())
            path = found if found.is_absolute() else root / found
    except (OSError, subprocess.SubprocessError):
        pass
    return path


def lock_codes(root: Path, release_lock: Path) -> list[str]:
    """`release_lock` and/or `build_lock` while one is present."""
    found = []
    if Path(release_lock).exists():
        found.append("release_lock")
    if (Path(root) / BUILD_LOCK).exists():
        found.append("build_lock")
    return found


async def health_fails(argv: list[str]) -> frozenset[str] | None:
    """The names of the FAIL checks a `health --json` command line prints now (read-only: no --toast);
    None when it gave no answer."""
    code_dir = Path(__file__).resolve().parents[2]  # mind/: where leeroy_mind imports from
    proc = await asyncio.create_subprocess_exec(
        *argv, cwd=str(code_dir), stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        out, _ = await proc.communicate()
    finally:
        if proc.returncode is None:  # cancelled (its bound passed): the check ends with it
            with suppress(ProcessLookupError, OSError):
                proc.kill()
    try:
        checks = json.loads(out.decode("utf-8", "replace"))["checks"]
        return frozenset(c["name"] for c in checks if c.get("status") == "fail"
                         and isinstance(c.get("name"), str) and _CHECK_NAME.fullmatch(c["name"]))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def _retrieve(fut: asyncio.Future) -> None:
    if not fut.cancelled():
        fut.exception()
