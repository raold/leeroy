"""CliHost: the runner's Host (runner.Host) with the mind stopped, for `python -m leeroy_mind.gputrain go` in
CLI mode. Stdlib only.

With no mind there is no pause to take, no lease to read and no hand-over to wait for, so the host keeps the
r004 guards the fine-tune runs used instead:
- his presence from the worldserver itself, `scripts/ac-soap.py server info` (exit 0 and `Connected players:
  0`: offline; more: in game). SOAP that did not answer (exit 1) counts as offline only while the worldserver's
  port is closed (he cannot be in WoW then); with the port open it is unknown. SOAP that is not set up (exit 2)
  is unknown. Unknown refuses a go, as GpuControl's own does;
- his newest Discord post (mind.db's `discord_message`, his rows, opened read-only) at least DISCORD_QUIET_S
  old, else the code `in_game` with the words POSTED; a post that cannot be read is unknown presence;
- the foreign-workload detector and everything else the runner checks itself (a voice service's engines
  on the GPU are one of his programs to it).
`pause`/`resume` change nothing (no mind); `ensure_live` is Ollama answering with the live model listed; `waits`
names nothing (no night or raid runs while the mind is stopped).

SOAP and mind.db are read in a worker thread (`refresh`), and `refusal()` answers from that reading (older than
STALE_S: unknown). While a run is under way `watch` takes a reading every CLI_POLL_S and stops the run when it
changes: his login (`login`), unknown presence (`login`, code `presence_unknown`), a new post (`discord`), his
abort from another terminal (`gputrain/abort.request`: `owner`, the full restore), and the mind starting (its
instance lock held, or its `gputrain/stop.request`: `shutdown`, code `mind_started`, so its start, which waits at
most 30 s, finds the GPU given back). `go` removes both request files when the run ends.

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
from leeroy_mind.app import instance_lock_held
from leeroy_mind.gputrain.host import HEALTH_WAIT_S, health_fails, lock_codes, release_lock_path
from leeroy_mind.gputrain.ledger import ABORT, STOP, Receipt
from leeroy_mind.gputrain.plan import Plan
from leeroy_mind.gputrain.runner import REFUSALS, Runner
from leeroy_mind.logs import log
from leeroy_mind.nightly.gpu import norm

CLI_POLL_S = 10.0
DISCORD_QUIET_S = 900.0
STALE_S = 6 * CLI_POLL_S    # a reading older than this is unknown presence (a poll stuck past SOAP's own bounds)
SOAP_S = 10.0               # ac-soap.py's own wait for the worldserver's answer
MIND_STARTED = "mind_started"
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
        if code == 0:
            m = _PLAYERS.search(out or "")
            return "unknown" if m is None else "offline" if int(m.group(1)) == 0 else "in_game"
        if code != 1:
            return "unknown"           # not set up (2), or an answer nothing here knows
        try:
            open_ = bool(self._world_open())
        except Exception:
            open_ = True               # a check that fails is never "offline"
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
            return "in_game", POSTED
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
        except OSError as e:
            log("gpu_run_cli_lock_unread", level=logging.WARNING, error=type(e).__name__)
            return False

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
        code, words = self.refusal()
        if code is None:
            return
        if words == POSTED:
            self._stop(runner, "discord")
        elif code == "in_game":
            self._stop(runner, "login")
        else:
            self._stop(runner, "login", code)

    async def watch(self, runner: Runner) -> None:
        """Every CLI_POLL_S until cancelled: check()."""
        while True:
            await self.clock.sleep(CLI_POLL_S)
            try:
                await self.check(runner)
            except Exception as e:
                log("gpu_run_cli_poll_failed", level=logging.WARNING, id=self.run_id or "-", error=type(e).__name__)


async def go(host: CliHost, runner: Runner, plan: Plan, path: Path) -> Receipt:
    """A recorded go of `plan` run in the foreground with the mind stopped: a fresh reading of his presence,
    the run with the host's poll beside it, the request files removed when it ends. RunRefused when its
    preflight refuses (nothing changed)."""
    for rel in (STOP, ABORT):                  # an old request is never this run's
        (host.data_dir / rel).unlink(missing_ok=True)
    host.begin(plan.id)
    try:
        await host.refresh()
        poll = asyncio.create_task(host.watch(runner), name=f"gpu-run-cli-poll-{plan.id}")
        try:
            return await runner.run(plan, path, by="cli")
        finally:
            poll.cancel()
            await asyncio.gather(poll, return_exceptions=True)
    finally:
        host.end()


def _retrieve(fut: asyncio.Future) -> None:
    if not fut.cancelled():
        fut.exception()
