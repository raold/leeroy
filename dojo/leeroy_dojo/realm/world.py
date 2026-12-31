"""Start, check and stop the dojo worldserver: staged binary, instance configs, loopback ports, dojo MySQL only."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from . import fggame, lent, mysql, trace
from .layout import Layout, LayoutError, norm
from .provision import link_exe_configs, ra_credentials
from .ra import RaClient, RaError, RaTimeout

PREFLIGHT = "scripts/dojo/preflight.ps1"
WORLDSERVER = "worldserver.exe"
GIVEN = "worldserver.settings.json"  # beside the PID record: what the world's start put into its environment
# The settings one world may be started with: each one's name in the environment, where the core looks before it reads its
# files (IniKeyToEnvVarKey in its Config.cpp), and the values it takes. The realm's files stay as they were provisioned.
FROM_ENV = {"DungeonClear.SteepPass": ("AC_DUNGEON_CLEAR_STEEP_PASS", (0,)),
            "DungeonClear.TestRun.PauseGraceS": ("AC_DUNGEON_CLEAR_TEST_RUN_PAUSE_GRACE_S", (300,)),
            "Playerbots.ApplyInstanceStrategies": ("AC_PLAYERBOTS_APPLY_INSTANCE_STRATEGIES", (0,))}


# R12 and the PM's Q4 ruling (2026-12-23): every boot holds on the foreground-game check, up to this cap, before it
# starts anything; past it, or with no answer, the boot is refused.
FG_GAME_CAP_S = 4 * 3600


class WorldError(Exception):
    pass


class StartExited(WorldError):
    """The worldserver ended while it started."""


class FgGameBusy(WorldError):
    """The foreground-game check refused a boot: busy at its cap or no answer; the message names fg_game."""


def child_env(settings: dict[str, int] | None = None) -> dict[str, str]:
    """This environment without AzerothCore's AC_* overrides (which would beat the instance's configs), but for the
    `settings` this one world is to have: names of FROM_ENV, each with a value it takes."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("AC_")}
    env["AC_DISABLE_INTERACTIVE"] = "1"
    for key, value in (settings or {}).items():
        name, takes = FROM_ENV.get(key, ("", ()))
        if type(value) is not int or value not in takes:
            raise WorldError(f"no world takes {key} = {value!r} through its environment")
        env[name] = str(value)
    return env


def given(layout: Layout) -> dict[str, int]:
    """The settings the running world got through its environment. Every start writes them down with that world's PID,
    none as well, so a running world without that note, or with another world's, was started by older code or by hand, and
    nobody knows (PM, 2026-12-31)."""
    path = Path(layout.run_dir) / GIVEN
    unknown = "nobody knows what the running world was started with; a restart of the world clears that"
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise WorldError(f"there is no {norm(path)}, so {unknown}") from None
    except (OSError, ValueError):
        found = None
    if not isinstance(found, dict) or not isinstance(found.get("settings"), dict):
        raise WorldError(f"{norm(path)} can't be read, so {unknown}")
    its, up = found.get("pid"), pid(layout)
    its = its if type(its) is int else 0
    if its != up or not up:
        raise WorldError(f"{norm(path)} is of worldserver pid {its or 'none'} and {norm(_record(layout))} says "
                         f"{up or 'none'}, so {unknown}")
    return found["settings"]


def given_text(layout: Layout) -> str:
    """For the text that refuses a running world: what it got through its environment, if anything, or that nobody
    knows."""
    try:
        found = given(layout)
    except WorldError as why:
        return f"; {why}"
    if not found:
        return ""
    return ("; the one that runs was started with " + ", ".join(f"{k} = {v}" for k, v in found.items())
            + " in its environment")


def status(layout: Layout) -> dict:
    """Whether the worldserver runs, and what it was started with."""
    up = running(layout)
    try:
        settings = given(layout) if up else {}
    except WorldError as why:
        settings = str(why)
    return dict(running=up, pid=pid(layout), settings=settings)


def preflight_report(layout: Layout) -> tuple[int, dict]:
    """Runs scripts/dojo/preflight.ps1 on the layout: its exit code and report, passed or not."""
    script = Path(layout.roots["source"]) / PREFLIGHT
    result = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-File", str(script), "-Layout", layout.path,
                             "-Json"], capture_output=True, text=True, encoding="utf-8", timeout=600)
    try:
        report = json.loads(result.stdout)
    except ValueError:
        raise WorldError(f"preflight produced no report (exit {result.returncode})") from None
    return result.returncode, report


def preflight_failure(report: dict) -> str:
    fails = [f"{c['check']}: {c['detail']}" for c in report.get("checks", []) if c.get("status") == "FAIL"]
    return "preflight did not pass: " + "; ".join(fails[:10])


def preflight(layout: Layout) -> dict:
    """Runs scripts/dojo/preflight.ps1 on the layout; raises unless it passes, or while a config is lent (`lent`)."""
    if why := lent.refusal(layout):
        raise WorldError(why)
    code, report = preflight_report(layout)
    if code != 0 or not report.get("ok"):
        raise WorldError(preflight_failure(report))
    return report


def worldserver_args(layout: Layout, dry_run: bool = False) -> list[str]:
    exe = layout.bin / WORLDSERVER
    if not exe.is_file():
        raise WorldError(f"no staged {exe}; run realm provision first")
    conf = layout.configs / "worldserver.conf"
    if not conf.is_file():
        raise WorldError(f"no {conf}; run realm provision first")
    args = [str(exe), "-c", str(conf)]
    if dry_run:
        args.append("--dry-run")
    return args


def _ports_free(layout: Layout) -> None:
    for name in ("world", "ra"):
        port = layout.ports[name]
        layout.check_port(port, name)
        if mysql.port_listening(port):
            raise WorldError(f"{name} port {port} is already in use")


def _require_mysql(layout: Layout) -> None:
    if not mysql.port_listening(layout.server.port):
        raise WorldError("the dojo MySQL instance is not running; run realm db-start")
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))


def clean_tmp(layout: Layout) -> None:
    """AzerothCore's updater leaves its mysql option file (with the dojo password) in TempDir."""
    (layout.tmp / "mysql_ac.conf").unlink(missing_ok=True)


def dry_run(layout: Layout, timeout: float = 3600, log=print) -> int:
    """Builds or updates the dojo schemas with the core's own auto-setup, loads the world once and exits."""
    preflight(layout)
    _require_mysql(layout)
    _ports_free(layout)
    link_exe_configs(layout, log=log)
    stdout = layout.logs / f"worldserver-dry-run-{time.strftime('%Y%m%d_%H%M%S')}.log"
    layout.logs.mkdir(parents=True, exist_ok=True)
    log(f"worldserver --dry-run (auto-setup from {layout.roots['core']}); output -> {norm(stdout)}")
    flags = 0x08000000 | 0x00004000 if os.name == "nt" else 0  # no window, below-normal priority
    try:
        with open(stdout, "wb") as out:
            result = subprocess.run(worldserver_args(layout, dry_run=True), cwd=layout.runtime, env=child_env(),
                                    stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                    timeout=timeout, creationflags=flags)
    finally:
        clean_tmp(layout)
    verdict = dry_run_verdict(layout.logs / "Server.log", result.returncode)
    log(f"worldserver --dry-run exited {result.returncode}: {verdict[1]}")
    return 0 if verdict[0] else 1


DRY_RUN_DONE = "AzerothCore Dry Run Completed, Terminating."
DRY_RUN_FAILED = "Dry Run Completed With"


def dry_run_verdict(server_log: Path, code: int) -> tuple[bool, str]:
    """The server's own completion line decides: worldserver calls exit() from inside its world thread after a dry
    run, and on Windows the static teardown that follows can fault (0xC0000005) after every update has applied."""
    try:
        text = server_log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    if DRY_RUN_FAILED in text:
        return False, "the dry run reported failed database updates"
    if DRY_RUN_DONE in text:
        if code == 0:
            return True, "completed"
        return True, f"completed (the process then faulted at exit, code {code:#x})"
    return False, "no completion line in Server.log"


def _record(layout: Layout) -> Path:
    """The file that the worldserver writes its PID into (`PidFile`)."""
    return Path(layout.run_dir) / "worldserver.pid"


def pid(layout: Layout) -> int:
    try:
        return int(_record(layout).read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return 0


def alive(number: int) -> bool:
    """Whether that process runs and is a worldserver: a world that crashed leaves its PID record, and Windows gives the
    number to another program."""
    return mysql.pid_alive(number, WORLDSERVER)


class RaHeld:
    """The RA sessions this process holds, and the RA-port probes it made to a listening port while one was held and no
    live PID answered. The core serves RA one session at a time (its acceptor arms the next accept only once a session
    ends), so each such probe waits in the backlog and costs about a second there, ahead of the next session: enough of
    them time that session out. Probes from other processes are not counted."""
    sessions = 0
    probes = 0


class _HeldRa(RaClient):
    def __init__(self, *args, **kwargs):
        self._held = False
        super().__init__(*args, **kwargs)
        RaHeld.probes = 0  # greeted: the backlog ahead of this session is drained
        RaHeld.sessions += 1
        self._held = True

    def close(self) -> None:
        if self._held:
            self._held = False
            RaHeld.sessions -= 1
        super().close()


def running(layout: Layout) -> bool:
    """A live PID answers without RA: a port probe while an RA session is held waits in the one-session backlog."""
    if alive(pid(layout)):
        return True
    listening = mysql.port_listening(layout.ports["ra"])
    if listening and RaHeld.sessions:  # a port nothing listens on queues nothing
        RaHeld.probes += 1
    return listening


def ra_error_text(error: BaseException) -> str:
    """An error's words, named an RA backlog when it is a timeout after this process's probes queued behind its own
    held RA session (RaHeld)."""
    if isinstance(error, (TimeoutError, RaTimeout)) and RaHeld.probes:
        return f"RA backlog: {error} ({RaHeld.probes} RA-port probes queued behind a held RA session)"
    return str(error)


def _clean_stopped(layout: Layout, stopped_pid: int) -> None:
    """After proving shutdown, retire only that world's PID record, and the note of what it was started with."""
    current = pid(layout)
    if current and current != stopped_pid:
        raise WorldError("worldserver PID record changed during shutdown")
    if stopped_pid > 0 and current == stopped_pid:
        _record(layout).unlink(missing_ok=True)
    (layout.run_dir / GIVEN).unlink(missing_ok=True)
    clean_tmp(layout)


def start(layout: Layout, timeout: float = 900, log=print, *, trace_ok: bool = False, fg_watch=None,
          ready=None, settings: dict[str, int] | None = None) -> int:
    """Boot the realm's worldserver and wait for RA. A realm whose configs carry the playerbots engine trace (or name
    its overlay) never boots unless the caller opts in with trace_ok: only the R8 capture's runner does. After
    preflight and that refusal, the boot holds on the foreground-game check (fg_watch, a reader the tests stub; by
    default fggame.watch on its configured script); a busy or unknown hold refuses it before anything runs. `ready`,
    the caller's last check, runs after the hold and right before the boot; its error refuses the boot (the guarded
    stimuli read the live realm there again, r1 M-4). `settings` go into this one world's environment (child_env) and are
    written down before it runs, and again with its PID: where `given` reads them, and beside the world's own output."""
    env = child_env(settings)
    preflight(layout)
    if not trace_ok and (why := trace.refusal(layout)):
        raise LayoutError(why)
    log(f"fg_game: holding the world start until the check reads free (up to {FG_GAME_CAP_S} s)")
    hold = fg_watch or (lambda cap_s: fggame.watch(cap_s, fggame.script_path()))
    if why := hold(FG_GAME_CAP_S):
        raise FgGameBusy(why)
    if ready is not None:
        ready()
    _require_mysql(layout)
    _ports_free(layout)
    if (up := pid(layout)) and alive(up):  # its ports are closed until it has loaded
        raise WorldError(f"worldserver pid {up} of {norm(_record(layout))} still runs")
    link_exe_configs(layout, log=log)
    stdout = layout.logs / f"worldserver-{time.strftime('%Y%m%d_%H%M%S')}.out"
    args = worldserver_args(layout)
    notes = (stdout.with_suffix(".settings.json"), Path(layout.run_dir) / GIVEN)
    for note in notes:
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(json.dumps(dict(pid=None, settings=settings or {})), encoding="utf-8")
    p = mysql.spawn_detached(args, cwd=layout.runtime, stdout=stdout, env=env)
    for note in notes:
        try:
            note.write_text(json.dumps(dict(pid=p, settings=settings or {})), encoding="utf-8")
        except OSError as error:  # the world runs by now, and without its PID there the note is one that says nothing
            log(f"{norm(note)} did not take the worldserver's pid ({type(error).__name__})")
    log(f"started worldserver pid {p}; waiting for RA on 127.0.0.1:{layout.ports['ra']}")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if mysql.port_listening(layout.ports["ra"]):
            try:
                with ra(layout) as client:
                    client.command("server info")
                log("worldserver is up")
                return p
            except (RaError, OSError):
                pass
        if not mysql.pid_alive(p):
            clean_tmp(layout)
            raise StartExited(f"worldserver exited during start; see {norm(stdout)} and {norm(layout.logs)}")
        time.sleep(2)
    raise WorldError(f"worldserver did not open RA within {timeout:.0f} s")


def ra(layout: Layout) -> RaClient:
    user, password = ra_credentials(layout)
    return _HeldRa(layout.ports["ra"], user, password)


def stop(layout: Layout, timeout: float = 180, log=print) -> None:
    """Asks the worldserver to shut down through RA (saving players), then waits for the process to exit."""
    p = pid(layout)
    if not mysql.port_listening(layout.ports["ra"]):
        if alive(p):
            raise WorldError(f"worldserver pid {p} of {norm(_record(layout))} runs but RA is closed; stop it by hand")
        _clean_stopped(layout, p)
        log("not running")
        return
    with ra(layout) as client:
        log(client.command("server shutdown 1") or "shutdown requested")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not alive(p) and not mysql.port_listening(layout.ports["ra"]):
            _clean_stopped(layout, p)
            log("worldserver stopped")
            return
        time.sleep(1)
    raise WorldError(f"worldserver pid {p} still running {timeout:.0f} s after shutdown")


def check_layout_ports(layout: Layout) -> None:
    for name in ("world", "ra"):
        if name not in layout.ports or not layout.ports[name]:
            raise LayoutError(f"the layout needs ports.{name}")
