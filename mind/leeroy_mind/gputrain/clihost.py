"""CliHost: the runner's Host (runner.Host) with the mind stopped, for `python -m leeroy_mind.gputrain go` in
CLI mode. Stdlib only.

With no mind there is no pause to take, no lease to read and no hand-over to wait for, so the host keeps the
r004 guards the fine-tune runs used instead:
- his presence from the worldserver itself, `scripts/ac-soap.py server info` (exit 0 and `Connected players:
  0`: offline; more: in game). Any other answer (no answer, not set up, no players line) counts as offline
  while the worldserver's port is closed (he cannot be in WoW then: GpuControl's WorldWatch rule, the 11-30
  fix); with the port open, or a dial that fails, it is unknown. Unknown refuses a go, as GpuControl's own does;
- his newest Discord post (mind.db's `discord_message`, his rows, opened read-only) at least DISCORD_QUIET_S
  old, else the code `owner_active` (MindHost's code for his Discord conversation) with the words POSTED; a
  post that cannot be read is unknown presence;
- the foreign-workload detector and everything else the runner checks itself (a voice service's engines
  on the GPU are one of his programs to it).
`pause`/`resume` change nothing (no mind); `ensure_live` is Ollama answering with the live model listed; `waits`
names nothing (no night or raid runs while the mind is stopped).

SOAP and mind.db are read in a worker thread (`refresh`), and `refusal()` answers from that reading (older than
STALE_S: unknown). While a run is under way `watch` looks for the request files every STOP_POLL_S and takes a
reading every CLI_POLL_S, and stops the run:
- his login (`login`), unknown presence (`login`, code `presence_unknown`), a new post (`discord`, code
  `owner_active`);
- his abort from another terminal (`gputrain/abort.request`: `owner`, the full restore);
- the mind starting (its `gputrain/stop.request`, or its instance lock held: `shutdown`, code `mind_started`; a
  lock that cannot be probed counts as held, logged with code `lock_unreadable`).
  A starting mind waits CLI_STOP_S for active.json to go: the most this run can take to give the GPU back
  (see CLI_STOP_S); past that it starts paused for the run and leaves Ollama alone until active.json is gone
  (control.py).
`go` takes the CLI lock first (gputrain/cli.lock, an exclusive OS lock for its whole run: a second CLI go is
refused `run_active` before it records or touches anything) and notes how the request files stand then (each
one's mtime, size and file id, or none). Only once the run is claimed (active.json created exclusively) does it
remove the request files still exactly as noted: an earlier run's, which never stop this one. A file written or
replaced since (his Abort from the console or another terminal right after the claim, a starting mind's stop)
differs and stays, so it reaches this run. A go refused at its lock or its claim removes nothing; the run
removes both files when it ends.

Logs carry ids, codes and counts only: never SOAP's answer, a post or a process name."""
from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from leeroy_mind import gpucontrol
from leeroy_mind.app import AlreadyRunning, InstanceLock, instance_lock_held
from leeroy_mind.gputrain.host import HEALTH_WAIT_S, health_fails, lock_codes, release_lock_path
from leeroy_mind.gputrain.ledger import ABORT, CLI_LOCK, STOP, Receipt, set_aside_active
from leeroy_mind.gputrain.plan import Plan
from leeroy_mind.gputrain.procs import KILL_S, OLLAMA_START_S
from leeroy_mind.gputrain.runner import OLLAMA_START_TRIES, REFUSALS, Runner, RunRefused
from leeroy_mind.logs import log
from leeroy_mind.nightly.gpu import norm

CLI_POLL_S = 10.0
DISCORD_QUIET_S = 900.0
STOP_POLL_S = 1.0           # the mind's stop.request and his abort.request are looked for this often
STALE_S = 6 * CLI_POLL_S    # a reading older than this is unknown presence (a poll stuck past SOAP's own bounds)
SOAP_S = 10.0               # ac-soap.py's own wait for the worldserver's answer
RECEIPT_DB_S = 10.0         # the receipt's gpu_run row waits this long at most on a busy mind.db
# The most a CLI-mode run takes from a starting mind's stop.request to its active.json gone (PM ruling, G6), from
# the bounds that apply: the request seen (STOP_POLL_S); a runner step that does not race a stop finishing first
# (the longest is an Ollama start, tried OLLAMA_START_TRIES times; /api/ps, an unload, /api/tags, Ollama's stop,
# nvidia-smi and CliHost's own calls are each shorter); the end's kill, its one retry and the wait for survivors
# (KILL_S each; none is waited out once the mind is stopping); the hand-back's Ollama start (tried as often); the
# receipt's row (RECEIPT_DB_S). Not covered: an `ollama:` phase's restore or hand-back unloading several of the
# run's own models while Ollama hangs (each unload waits up to 30 s); past CLI_STOP_S the starting mind holds the
# GPU for the run until its active.json is gone (control.after_cli), so that case is safe, only slower.
CLI_STOP_S = (STOP_POLL_S + OLLAMA_START_TRIES * OLLAMA_START_S + 3 * KILL_S
              + OLLAMA_START_TRIES * OLLAMA_START_S + RECEIPT_DB_S)
MIND_STARTED = "mind_started"
LOCK_UNREADABLE = "lock_unreadable"  # the instance lock could not be probed: taken as the mind starting
POSTED = "You posted on Discord in the last 15 minutes."
_PLAYERS = re.compile(r"(?:^|[\r\n])\s*Connected players:\s*(\d+)")
_UNKNOWN = ("presence_unknown", REFUSALS["presence_unknown"].words)


def soap_server_info(root: Path) -> tuple[int, str]:
    """`scripts/ac-soap.py server info` under `root`: (exit code, its answer). A call past its bound is exit 1
    (no answer); a script that cannot be started is exit 2 (not set up)."""
    script = Path(root) / "scripts" / "ac-soap.py"
    try:
        out = subprocess.run([sys.executable, "-I", str(script), "--timeout", str(SOAP_S), "server", "info"],
                             capture_output=True, text=True, timeout=SOAP_S + 10.0,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return 1, ""
    except OSError:
        return 2, ""
    return out.returncode, out.stdout or ""


def newest_post(db: Path) -> float | None:
    """When he last posted on the guild's Discord: the newest `discord_message` row of his (origin human, his
    guid once the mind has stored it), read-only; None when he has none (or the table does not exist yet).
    sqlite3.Error when mind.db cannot be read."""
    conn = sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
    try:
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'human_guid'").fetchone()
        except sqlite3.OperationalError as e:
            if "no such table" not in str(e):
                raise
            row = None
        guid = int(row[0]) if row and str(row[0]).isdigit() and int(row[0]) > 0 else None
        sql = "SELECT max(ts) FROM discord_message WHERE origin = 'human'" + (" AND author = ?" if guid else "")
        try:
            out = conn.execute(sql, (guid,) if guid else ()).fetchone()
        except sqlite3.OperationalError as e:
            if "no such table" in str(e):
                return None
            raise
        return float(out[0]) if out and out[0] is not None else None
    finally:
        conn.close()


_read_post = newest_post


def _world_conf(data_dir: Path) -> Path:
    try:
        from leeroy_mind.guild.config import load_guild_config
        return load_guild_config(Path(data_dir) / "mind.toml").worldserver_conf
    except Exception:
        return gpucontrol.WORLDSERVER_CONF


@dataclass(frozen=True)
class Reading:
    presence: str            # "offline", "in_game" or "unknown"
    post_at: float | None    # his newest Discord post, None when he has none
    post_read: bool          # False: mind.db could not be read
    at: float                # the clock's monotonic time of the reading


class CliHost:
    mode = "cli"

    def __init__(self, data_dir: Path, *, live_model: str, embedding_model: str, ollama, clock,
                 root: Path | None = None, soap=None, world_open=None, newest_post=None,
                 release_lock: Path | None = None, chat_conf: Path | None = None, lock_held=instance_lock_held):
        self.data_dir = Path(data_dir)
        self.root = Path(root) if root is not None else self.data_dir.resolve().parent
        self.live_model, self.embedding_model = live_model, embedding_model
        self.ollama, self.clock = ollama, clock
        self._soap = soap or (lambda: soap_server_info(self.root))
        conf = None if world_open is not None else _world_conf(self.data_dir)
        self._world_open = world_open or (lambda: gpucontrol.world_server_listening(conf))
        self._newest_post = newest_post or (lambda: _read_post(self.data_dir / "mind.db"))
        self._release_lock = release_lock if release_lock is not None else release_lock_path(self.root)
        self.chat_conf = chat_conf
        self._lock_held = lock_held
        self.reading: Reading | None = None
        self.run_id: str | None = None
        self._asked: set[str] = set()
        self._baseline: asyncio.Task | None = None

    @property
    def bot_chat_model(self) -> str | None:
        """mod-ollama-chat's model while it talks to this machine's Ollama (the worldserver runs it with the
        mind stopped too): never a foreign load in a hold or the restore's check."""
        from leeroy_mind.app import OLLAMA_CHAT_CONF
        from leeroy_mind.gputrain.host import chat_model
        return chat_model(self.chat_conf or OLLAMA_CHAT_CONF)

    # -- his presence ------------------------------------------------------------------------------------

    def _presence(self) -> str:
        try:
            code, out = self._soap()
        except Exception:
            code, out = 1, ""
        m = _PLAYERS.search(out or "") if code == 0 else None
        if m is not None:
            return "offline" if int(m.group(1)) == 0 else "in_game"
        try:                           # no answer, not set up (2), or none read: the worldserver's port says
            open_ = bool(self._world_open())
        except Exception:
            open_ = True               # a dial that fails is never "offline"
        return "unknown" if open_ else "offline"

    def _read(self) -> Reading:
        presence = self._presence()
        try:
            post_at, post_read = self._newest_post(), True
        except Exception:
            post_at, post_read = None, False
        return Reading(presence, post_at, post_read, self.clock.monotonic())

    async def refresh(self) -> Reading:
        """A new reading, taken in a worker thread (SOAP waits up to SOAP_S)."""
        self.reading = await asyncio.to_thread(self._read)
        return self.reading

    def posted(self) -> bool | None:
        """Whether his newest Discord post is under DISCORD_QUIET_S old; None when it cannot be told."""
        r = self.reading
        if r is None or not r.post_read:
            return None
        return r.post_at is not None and self.clock.now() - r.post_at < DISCORD_QUIET_S

    def refusal(self) -> tuple[str | None, str | None]:
        r = self.reading
        if r is None or self.clock.monotonic() - r.at > STALE_S:
            return _UNKNOWN
        if r.presence == "in_game":
            return "in_game", REFUSALS["in_game"].words
        if r.presence != "offline":
            return _UNKNOWN
        posted = self.posted()
        if posted is None:
            return _UNKNOWN
        if posted:
            return "owner_active", POSTED
        return None, None

    current_refusal = refusal

    def holders(self) -> frozenset[str]:
        return frozenset()             # no mind, no leases

    def locks(self) -> list[str]:
        return lock_codes(self.root, self._release_lock)

    # -- what the runner asks of a host ------------------------------------------------------------------

    async def pause(self, run_id: str) -> bool:
        return True                    # no mind to pause: nothing of the guild talks meanwhile

    async def resume(self) -> None:
        return None

    async def ensure_live(self) -> bool:
        """Ollama answering, with the live model listed (no mind loads it: it comes back at the mind's start)."""
        try:
            if not await self.ollama.running():
                return False
            listed = {norm(n) for n in await self.ollama.listed()}
        except Exception:
            return False
        return norm(self.live_model) in listed

    def waits(self, quiet_min: float) -> list[str]:
        return []

    def health_argv(self) -> list[str]:
        return [sys.executable, "-m", "leeroy_mind", "health", "--json", "--data-dir", str(self.data_dir)]

    async def _fails(self) -> frozenset[str] | None:
        return await health_fails(self.health_argv())

    async def health(self) -> int:
        """FAIL checks new since the go (all of them when its baseline is missing)."""
        loop = asyncio.get_running_loop()
        t0, base = loop.time(), None
        if self._baseline is not None:
            try:
                base = await asyncio.wait_for(asyncio.shield(self._baseline), HEALTH_WAIT_S)
            except Exception:
                base = None
        now = await asyncio.wait_for(self._fails(), max(HEALTH_WAIT_S - (loop.time() - t0), 0.01))
        if now is None:
            raise ValueError("health gave no answer")
        return len(now - (base or frozenset()))

    # -- the run -----------------------------------------------------------------------------------------

    def begin(self, run_id: str) -> None:
        """A new run: its stops forgotten, its health baseline taken (FAIL checks at the go)."""
        self.run_id, self._asked = run_id, set()
        self._baseline = asyncio.get_running_loop().create_task(self._fails(), name=f"gpu-run-health-{run_id}")
        self._baseline.add_done_callback(_retrieve)

    def end(self) -> None:
        """The run is over: the request files it may have been sent are removed, its baseline ended."""
        for rel in (STOP, ABORT):
            try:
                (self.data_dir / rel).unlink(missing_ok=True)
            except OSError as e:
                log("gpu_run_cli_request_left", level=logging.WARNING, file=Path(rel).name, error=type(e).__name__)
        if self._baseline is not None and not self._baseline.done():
            self._baseline.cancel()

    def _mind_started(self) -> bool:
        if (self.data_dir / STOP).exists():
            return True
        try:
            return bool(self._lock_held(self.data_dir))
        except Exception as e:             # a lock that cannot be read may be a starting mind's: fail closed
            log("gpu_run_cli_lock_unread", level=logging.WARNING, id=self.run_id or "-", code=LOCK_UNREADABLE,
                error=type(e).__name__)
            return True

    def _stop(self, runner: Runner, reason: str, code: str | None = None) -> None:
        key = f"{reason}:{code or reason}"
        if key in self._asked:
            return
        self._asked.add(key)
        taken = runner.stop(reason, code=code)
        log("gpu_run_stop", id=self.run_id or "-", reason=reason, code=code or reason, taken=int(taken), by="cli")

    async def check(self, runner: Runner) -> None:
        """One poll: the mind starting, his abort request, his presence and his post."""
        if self._mind_started():
            self._stop(runner, "shutdown", MIND_STARTED)
            return
        if (self.data_dir / ABORT).exists():
            self._stop(runner, "owner")
        await self.refresh()
        code, _ = self.refusal()
        if code is None:
            return
        if code == "owner_active":
            self._stop(runner, "discord", code)    # his post, coded as MindHost codes his Discord conversation
        elif code == "in_game":
            self._stop(runner, "login")
        else:
            self._stop(runner, "login", code)

    def requests(self, runner: Runner) -> None:
        """The request files alone (cheap): the mind's stop.request, his abort.request."""
        if (self.data_dir / STOP).exists():
            self._stop(runner, "shutdown", MIND_STARTED)
        elif (self.data_dir / ABORT).exists():
            self._stop(runner, "owner")

    async def watch(self, runner: Runner) -> None:
        """Until cancelled: the request files every STOP_POLL_S, check() every CLI_POLL_S (a slow SOAP answer
        never delays the mind's stop.request)."""
        await asyncio.gather(self._every(STOP_POLL_S, self._requests, runner),
                             self._every(CLI_POLL_S, self.check, runner))

    async def _requests(self, runner: Runner) -> None:
        self.requests(runner)

    async def _every(self, seconds: float, step, runner: Runner) -> None:
        while True:
            await self.clock.sleep(seconds)
            try:
                await step(runner)
            except Exception as e:
                log("gpu_run_cli_poll_failed", level=logging.WARNING, id=self.run_id or "-", error=type(e).__name__)


def cli_lock(data_dir: Path, run_id: str = "-") -> InstanceLock:
    """This process's hold on CLI-mode GPU runs: an exclusive OS lock on gputrain/cli.lock (app.InstanceLock,
    the mind's own lock primitive), released by release() or by the OS when the process ends. RunRefused
    `run_active` while another CLI-mode go holds it."""
    try:
        return InstanceLock(Path(data_dir) / CLI_LOCK).acquire()
    except AlreadyRunning:
        log("gpu_run_refused", id=run_id, reason="run_active", by="cli")
        raise RunRefused(REFUSALS["run_active"]) from None


async def go(host: CliHost, runner: Runner, plan: Plan, path: Path, *, record=None) -> Receipt:
    """A go of `plan` run in the foreground with the mind stopped. First the CLI lock (cli_lock, held until the
    run ends): a second CLI-mode go is refused `run_active` there, before it records, removes or writes
    anything. Holding it, how the request files stand is noted (request_stats), and (the mind stopped) an
    active.json that cannot be read is set aside and marked (ledger.set_aside_active). Then a fresh reading of
    his presence, the run's claim (Runner.start: active.json created atomically and exclusively, RunRefused
    `run_active` while one stands), and only once claimed `record()` (the go's ledger line, before the run's own
    preflight reads it), the request files removed that are still exactly as noted (an earlier run's: never this
    run's), the run with the host's poll beside it, and the request files removed when it ends. A request
    written or replaced after the note (his Abort right after the claim) is kept and reaches the run. A go
    refused at its claim records nothing and touches no request file. RunRefused when its preflight refuses."""
    lock = cli_lock(host.data_dir, plan.id)
    try:
        before = request_stats(host.data_dir)     # what an earlier run left: removed once this run is claimed
        try:
            if set_aside_active(host.data_dir, host.clock.now()) is not None:
                log("gpu_run_active_unreadable", level=logging.WARNING, code="set_aside", by="cli")
        except OSError as e:                       # it stays; the claim below refuses on it
            log("gpu_run_active_unreadable", level=logging.WARNING, code="set_aside_failed", by="cli",
                error=type(e).__name__)
        await host.refresh()                       # his presence for the preflight; no file is touched
        task = runner.start(plan, path, by="cli")  # the claim: this run's active.json, created exclusively
        try:
            if record is not None:
                try:
                    record()                       # only a claimed go is recorded; its first step reads it
                except BaseException:              # never ran: its claim ends with it (Runner._unclaim)
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    raise
            drop_unchanged(host.data_dir, before)  # an earlier run's request; one written since stays
            host.begin(plan.id)
            poll = asyncio.create_task(host.watch(runner), name=f"gpu-run-cli-poll-{plan.id}")
            try:
                return await task
            finally:
                poll.cancel()
                await asyncio.gather(poll, return_exceptions=True)
        finally:
            host.end()
    finally:
        lock.release()


_UNREAD = "unreadable"                     # a request file whose stat failed at the note: never taken as unchanged


def _stat(path: Path) -> tuple[int, int, int]:
    st = path.stat()
    return st.st_mtime_ns, st.st_size, st.st_ino


def request_stats(data_dir: Path) -> dict[str, tuple[int, int, int] | str | None]:
    """How stop.request and abort.request stand now: each one's (mtime ns, size, file id), None when absent."""
    out: dict[str, tuple[int, int, int] | str | None] = {}
    for rel in (STOP, ABORT):
        try:
            out[rel] = _stat(Path(data_dir) / rel)
        except FileNotFoundError:
            out[rel] = None
        except OSError:
            out[rel] = _UNREAD
    return out


def drop_unchanged(data_dir: Path, before: dict) -> None:
    """Removes each request file that is still exactly as `before` noted it (an earlier run's). A file written or
    replaced since differs and stays (a stop it asks for is the safe side), as does one whose stat fails."""
    for rel, seen in before.items():
        if seen is None or seen == _UNREAD:
            continue
        path = Path(data_dir) / rel
        try:
            if _stat(path) != seen:
                continue                           # written since the note: this run's
            path.unlink()
        except FileNotFoundError:
            continue
        except OSError as e:                       # it stays: a stop it asks for is the safe side
            log("gpu_run_cli_request_left", level=logging.WARNING, file=Path(rel).name, error=type(e).__name__)


def _retrieve(fut: asyncio.Future) -> None:
    if not fut.cancelled():
        fut.exception()
