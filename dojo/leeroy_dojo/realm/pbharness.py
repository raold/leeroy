"""The upstream playerbots integration-test harness (dojo patches 0002 and 0003) run headless on the dojo worldserver.

A dojo build configured with -IntegrationTests compiles the harness. A run needs three schemas of its own (auth,
characters and playerbots, where the first boot builds the add-class bot pool) and shares the dojo's world schema,
which it never updates. This module creates those schemas in the dojo's own MySQL instance, writes the harness's
test_env (the AC_* overrides upstream's run_test.py loads) under the runtime's secrets, starts the staged dojo
worldserver with exactly those overrides and the requested scenarios, waits for the harness to stop the world itself,
and keeps test_results.json, the exit code and the logs as a receipt in <data>/runs/<stamp>-pb-acceptance-<id>/.

Upstream's run_test.py is not used: it starts the worldserver beside it without the dojo's configs and refuses while
any worldserver.exe runs, which on this machine is always the live one. Every check the dojo's other jobs make applies
instead: the preflight (which also checks test_env), a committed candidate matching its build receipts, mod-leeroy
provably off (its compiled defaults would open the guild bridge on the live port), the MySQL instance's identity, free
dojo ports and a stopped dojo world. On Windows the worldserver runs in a job object that kills it if this tool dies.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from . import conf, mysql, provision, world
from .layout import Layout, LayoutError, db_endpoint, is_loopback, norm, read_conf
from .raids import fingerprint

DEFAULT_SCENARIOS = ("self_test", "bot_smoke", "ready_check")
DEFAULT_TIMEOUT_S = 3600
DB_KEYS = {"auth": "AC_LOGIN_DATABASE_INFO", "characters": "AC_CHARACTER_DATABASE_INFO",
           "playerbots": "AC_PLAYERBOTS_DATABASE_INFO"}
UPDATES_KEY = "AC_UPDATES_ENABLE_DATABASES"
POOL_KEY = "AC_PLAYERBOTS_ADD_CLASS_ACCOUNT_POOL_SIZE"
RUN_KEY = "AC_PLAYERBOTS_INTEGRATION_TEST_RUN"
CONSOLE_KEY = "AC_CONSOLE_ENABLE"
# mod-leeroy's compiled defaults are Leeroy.Enable on and the guild bridge on 127.0.0.1:7878, the live bridge's port.
# A build with -RaidAcceptance or -OfflineAcceptance carries it; the harness never needs it.
LEEROY_KEY = "AC_LEEROY_ENABLE"
LEEROY_OFF = ("Leeroy.Enable", "Leeroy.HumanGuid", "Leeroy.GuildId")
ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
REVIEWED_KEYS = frozenset((*DB_KEYS.values(), UPDATES_KEY, POOL_KEY))
# Login and characters; the world bit (4) stays off, so the shared dojo world schema is never written.
UPDATES_MASK = 3
WORLD_UPDATES_BIT = 4
# The training rules keep playerbots' add-class pool at 0; the harness draws its raids from that pool, so its run
# restores the stock size from the build's own playerbots.conf.dist.
POOL_DIST_KEY = "Playerbots.AddClassAccountPoolSize"
# A scenario name, a prefix of several, or a bench "name*N"; "all" runs every registered scenario.
SCENARIO_RE = re.compile(r"^[A-Za-z0-9_]{1,64}(\*[1-9][0-9]{0,3})?$")
RESULTS = "test_results.json"
LOGS = ("Server.log", "Playerbots.log", "Errors.log", "DBErrors.log")
HARNESS_SYMBOL = "modules.lib AddPlayerbotsIntegrationTestScripts"


class HarnessError(Exception):
    """The harness run was refused or could not be set up. Messages never contain a credential."""


def test_env_path(layout: Layout) -> Path:
    return layout.secrets / "test_env"


def parse_scenarios(values) -> list[str]:
    """Scenario names from the command line, space- or comma-separated as run_test.py takes them."""
    tokens = " ".join(values or DEFAULT_SCENARIOS).replace(",", " ").split()
    if not tokens:
        raise HarnessError("no scenarios requested")
    for token in tokens:
        if token != "all" and not SCENARIO_RE.match(token):
            raise HarnessError(f"{token!r} is not a scenario name, prefix or name*N bench")
    return tokens


def stock_pool_size(layout: Layout) -> int:
    dist = layout.build_bin / "configs" / "modules" / "playerbots.conf.dist"
    try:
        value = conf.parse(dist.read_text(encoding="utf-8")).get(POOL_DIST_KEY, "")
    except OSError as e:
        raise HarnessError(f"cannot read {norm(dist)}: {e}") from None
    if not value.isdigit() or not 1 <= int(value) <= 1000:
        raise HarnessError(f"{norm(dist)} has no usable {POOL_DIST_KEY} ({value!r})")
    return int(value)


def render_test_env(layout: Layout, password: str, pool_size: int) -> str:
    lines = ["# The playerbots integration-test harness's overrides, written by realm pb-acceptance before every run.",
             "# The dojo's own MySQL instance only. It holds the dojo password: never copy or commit it."]
    for kind, key in DB_KEYS.items():
        lines.append(f"{key}={layout.host};{layout.db_port};{layout.db_user};{password};{layout.harness_schemas[kind]}")
    lines += [f"{UPDATES_KEY}={UPDATES_MASK}", f"{POOL_KEY}={pool_size}", ""]
    return "\n".join(lines)


def parse_test_env(text: str) -> dict[str, str]:
    """KEY=VALUE lines, blank lines and #-comments skipped, later keys winning: run_test.py's load_env. A line
    without '=' is recorded under the empty key, so check_test_env refuses it without ever echoing it."""
    env: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep:
            env[""] = ""
            continue
        env[key.strip()] = value.strip()
    return env


def _unreviewed(key: str) -> str:
    """A refusal that names a key only when it is shaped like one: never a whole line, which could be a password."""
    if key == "":
        return "a line without '=' (not KEY=VALUE)"
    if not ENV_NAME_RE.match(key):
        return "a key that is not an environment variable name"
    return f"{key} is not a reviewed harness setting"


def check_test_env(layout: Layout, env: dict[str, str]) -> list[str]:
    """Why env could reach anything but the dojo instance's harness schemas (empty when it cannot). No values echoed
    for the database keys beyond host, port and schema."""
    problems = [_unreviewed(key) for key in sorted(set(env) - REVIEWED_KEYS)]
    harness = layout.harness_schemas
    for kind, key in DB_KEYS.items():
        value = env.get(key)
        if value is None:
            problems.append(f"{key} is missing, so the run would fall back to the dojo's own {kind} schema")
            continue
        endpoint = db_endpoint(value)
        if endpoint is None:
            problems.append(f"{key} cannot be read as host;port;user;password;schema")
            continue
        host, port, schema = endpoint
        where = f"{host}:{port}/{schema}"
        if not is_loopback(host):
            problems.append(f"{key} {where} is not on loopback")
        if port in layout.live_ports:
            problems.append(f"{key} {where} is a live port ({layout.live_ports[port]})")
        elif port != layout.db_port:
            problems.append(f"{key} {where} is not the dojo instance's port {layout.db_port}")
        if schema.lower() in layout.live_schemas or schema.lower().startswith("acore_"):
            problems.append(f"{key} {where} reuses a live schema name")
        if schema != harness[kind]:
            problems.append(f"{key} {where} is not the harness schema {harness[kind]}")
        if value.split(";")[2] != layout.db_user:
            problems.append(f"{key} {where} does not use the dojo's restricted user")
    updates = env.get(UPDATES_KEY)
    if updates is None or not updates.isdigit() or int(updates) & WORLD_UPDATES_BIT:
        problems.append(f"{UPDATES_KEY} {updates!r} must be a mask without the world bit (4): world is shared")
    pool = env.get(POOL_KEY)
    if pool is not None and (not pool.isdigit() or not 1 <= int(pool) <= 1000):
        problems.append(f"{POOL_KEY} {pool!r} is not 1-1000")
    return problems


def describe_env(env: dict[str, str]) -> dict[str, str]:
    """test_env for a receipt: the database keys as host:port/user/schema, never the password."""
    out = {}
    for key, value in sorted(env.items()):
        if key in DB_KEYS.values():
            parts = value.split(";")
            out[key] = f"{parts[0]}:{parts[1]}/{parts[2]}/{parts[4]}" if len(parts) >= 5 else "unreadable"
        else:
            out[key] = value
    return out


def harness_env(layout: Layout, env: dict[str, str], scenarios: list[str]) -> dict[str, str]:
    """The worldserver's environment: no inherited AC_* override, then test_env, the harness's own two keys and
    mod-leeroy off whatever its configuration says (an environment override beats the .conf)."""
    problems = check_test_env(layout, env)
    if problems:
        raise HarnessError("test_env: " + "; ".join(problems))
    child = world.child_env()
    child.update(env)
    child[RUN_KEY] = ",".join(scenarios)
    child[CONSOLE_KEY] = "0"
    child[LEEROY_KEY] = "0"
    return child


def check_side_modules(layout: Layout) -> None:
    """As raid acceptance requires: no arena manifest for mod-dojo, and mod-leeroy provably off. Off means the build
    registers no mod-leeroy, or the runtime's mod_leeroy.conf says Leeroy.Enable, HumanGuid and GuildId = 0; a build
    that carries it with no mod_leeroy.conf would run its defaults, the bridge on the live port."""
    configured = _receipt(Path(layout.roots["build"]) / "dojo-configure.json")
    registered = configured.get("registered")
    built = (configured.get("raid_acceptance") or configured.get("offline_acceptance")
             or not isinstance(registered, list) or "mod_leeroy" in registered)
    path = layout.configs / "modules" / "mod_leeroy.conf"
    settings = read_conf(path)
    if (built or path.is_file()) and any(settings.get(key) != "0" for key in LEEROY_OFF):
        raise LayoutError(f"{norm(path)} must say Leeroy.Enable, Leeroy.HumanGuid and Leeroy.GuildId = 0 for this "
                          "build (without it mod-leeroy runs its defaults, the guild bridge on 127.0.0.1:7878); "
                          "run realm provision")
    if read_conf(layout.configs / "modules" / "mod_dojo.conf").get("Dojo.Scenario.Manifest"):
        raise LayoutError("mod_dojo.conf pins an arena scenario; provision without --scenario for the harness")


def prepare_sql(layout: Layout, fresh: bool = False) -> str:
    """The harness schemas and the restricted user's grants on them; with fresh, those three schemas dropped first."""
    user = mysql.sql_literal(layout.db_user)
    lines = []
    for name in layout.harness_schemas.values():
        if fresh:
            lines.append(f"DROP DATABASE IF EXISTS `{name}`;")
        lines.append(f"CREATE DATABASE IF NOT EXISTS `{name}` "
                     "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;")
        lines.append(f"GRANT ALL PRIVILEGES ON {mysql.grant_db_pattern(name)}.* TO {user}@'127.0.0.1';")
    return "\n".join(lines) + "\n"


def checked_preflight(layout: Layout, log=print) -> tuple[dict, bool]:
    """The preflight, except that a stale test_env alone (from an older layout) does not stop the job that rewrites it:
    (report, True) then, and the caller re-runs the strict preflight once prepare() has written a fresh one."""
    code, report = world.preflight_report(layout)
    if code == 0 and report.get("ok"):
        return report, False
    fails = [c for c in report.get("checks", []) if c.get("status") == "FAIL"]
    if fails and all(c.get("check") == "harness test_env" for c in fails) and test_env_path(layout).is_file():
        log(f"{norm(test_env_path(layout))} is stale ({fails[0].get('detail')}); every other preflight check "
            "passed, so it is rewritten")
        return report, True
    raise world.WorldError(world.preflight_failure(report))


def prepare_checked(layout: Layout, *, fresh: bool = False, log=print) -> dict:
    """--prepare-only: the preflight (a stale test_env allowed), the same mod-leeroy and arena refusal as a run, the
    schemas and a fresh test_env, then the strict preflight again when the old file was stale."""
    _, stale = checked_preflight(layout, log)
    check_side_modules(layout)
    prepared = prepare(layout, fresh=fresh, log=log)
    if stale:
        world.preflight(layout)
    return prepared


def prepare(layout: Layout, *, fresh: bool = False, log=print) -> dict:
    """Creates the harness schemas in the dojo instance and writes test_env. The caller has run the preflight."""
    if world.running(layout):
        raise HarnessError("the dojo world is running; stop it before preparing the harness")
    root = mysql.Client(layout, layout.server.root_cnf)
    mysql.verify_identity(layout, root)
    text = render_test_env(layout, mysql.read_client_cnf(layout.server.dojo_cnf)["password"], stock_pool_size(layout))
    problems = check_test_env(layout, parse_test_env(text))
    if problems:
        raise HarnessError("refusing to write test_env: " + "; ".join(problems))
    root.query(prepare_sql(layout, fresh))
    path = test_env_path(layout)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    note = mysql.restrict_to_owner(layout.secrets)
    schemas = layout.harness_schemas
    log(f"harness schemas {', '.join(schemas.values())} {'recreated' if fresh else 'ready'} on "
        f"127.0.0.1:{layout.db_port}; wrote {norm(path)} ({note})")
    return {"schemas": schemas, "fresh": fresh, "test_env": norm(path)}


def _git(root: str, *args: str) -> str:
    return subprocess.check_output(["git", "-c", "core.fsmonitor=false", "-C", root, *args], text=True,
                                   encoding="utf-8").strip()


def _receipt(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise LayoutError(f"no readable {norm(path)}; configure and build the candidate first") from None
    return data if isinstance(data, dict) else {}


def candidate(layout: Layout) -> dict:
    """The committed candidate a run measures: clean checkouts matching the configure and link receipts of an
    -IntegrationTests build, and a staged worldserver that is the linked one."""
    revisions = {}
    for name in ("source", "core", "playerbots") + (("dungeonclear",) if "dungeonclear" in layout.roots else ()):
        if _git(layout.roots[name], "status", "--porcelain", "--untracked-files=normal"):
            raise LayoutError(f"{name} checkout is dirty; commit the candidate before measuring it")
        revisions[name] = _git(layout.roots[name], "rev-parse", "HEAD")
    build = Path(layout.roots["build"])
    configured = _receipt(build / "dojo-configure.json")
    if configured.get("integration_tests") is not True:
        raise LayoutError("the dojo build was not configured with -IntegrationTests; the harness is not compiled in")
    if configured.get("clean_revisions") != revisions:
        raise LayoutError("configure receipt lacks matching clean-source evidence; configure and build again")
    linked = _receipt(build / "dojo-build.json")
    if (build / "dojo-build.pending.json").exists() or linked.get("clean_revisions") != revisions:
        raise LayoutError("link receipt lacks matching completed clean-source evidence")
    if (linked.get("exit_code") != 0 or linked.get("problems") or linked.get("integration_tests") is not True
            or (linked.get("verified") or {}).get(HARNESS_SYMBOL) is not True):
        raise LayoutError("the link receipt does not show a verified harness build")
    try:
        digest = fingerprint(layout.bin / "worldserver.exe")
        same = digest == fingerprint(layout.build_bin / "worldserver.exe")
    except OSError as e:
        raise LayoutError(f"cannot hash the staged or built worldserver: {e}") from None
    if not same or digest != ((linked.get("artifacts") or {}).get("worldserver.exe") or {}).get("sha256"):
        raise LayoutError("staged worldserver differs from the candidate build; run realm provision")
    return dict(revisions=revisions, variant=configured.get("variant"), worldserver_sha256=digest,
                layout_sha256=fingerprint(layout.path),
                configs={name: fingerprint(layout.configs / name)
                         for name in ("worldserver.conf", "modules/playerbots.conf")})


def read_results(path: Path) -> tuple[dict | None, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return None, f"no {RESULTS}"
    except ValueError as e:
        return None, f"{RESULTS} is not valid JSON ({e.msg} at line {e.lineno})"
    return (data, "") if isinstance(data, dict) else (None, f"{RESULTS} is not a JSON object")


def verdict(*, exit_code, timed_out: bool, results: dict | None, results_problem: str, tokens: list[str]) -> dict:
    """Passed only when the harness stopped the world itself with exit code 0 and every result it wrote passed,
    covering every requested scenario. A missing or unreadable result never passes."""
    problems = []
    if timed_out:
        problems.append("the harness did not stop the world before the timeout; the worldserver was killed")
    elif exit_code is None:
        problems.append("the worldserver did not run to its end")
    elif exit_code != 0:
        shown = exit_code if not isinstance(exit_code, int) or exit_code < 256 else f"{exit_code} ({exit_code:#x})"
        problems.append(f"worldserver exited {shown}; the harness exits 0 only when every scenario passed")
    entries = results.get("results") if results is not None else None
    passed, failed = [], []
    if results is None:
        problems.append(results_problem or f"no {RESULTS}")
    elif not isinstance(entries, list) or not entries:
        problems.append(f"{RESULTS} lists no scenario result")
    else:
        for entry in entries:
            name = entry.get("name") if isinstance(entry, dict) else None
            if not isinstance(name, str):
                problems.append(f"{RESULTS} holds a result without a name")
            elif entry.get("passed") is True:
                passed.append(name)
            else:
                failed.append(name)
                problems.append(f"{name} failed at step {entry.get('failedStep')!r}")
        names = passed + failed
        for token in tokens:
            base = token.split("*")[0]
            if base != "all" and not any(n.startswith(base) or n.startswith("bench " + base) for n in names):
                problems.append(f"no result for {token}")
    return dict(ok=not problems, problems=problems, passed=passed, failed=failed)


def _spawn(args: list[str], *, cwd: Path, env: dict[str, str], stdout) -> subprocess.Popen:
    flags = 0x08000000 | 0x00004000 if os.name == "nt" else 0  # no window, below-normal priority
    return subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=stdout,
                            stderr=subprocess.STDOUT, creationflags=flags)


class _BasicLimits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32)]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BasicLimits), ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000


class KillOnClose:
    """A Windows job object that kills the worldserver when its last handle closes: if this tool dies (a closed
    terminal, a stopped background task) the harness world dies with it instead of running on unattended, which
    realm world-stop could not end (its RA account lives in the dojo's auth schema, not the harness's). Elsewhere,
    or when Windows refuses the assignment, it does nothing and the receipt says so."""

    def __init__(self):
        self.handle = None
        self._kernel32 = None

    def assign(self, proc) -> bool:
        process = getattr(proc, "_handle", None)
        if os.name != "nt" or process is None:
            return False
        try:
            return self._assign(int(process))
        except (OSError, AttributeError, ValueError):
            return False

    def _assign(self, process: int) -> bool:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.restype = ctypes.c_void_p
        kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p)
        kernel32.SetInformationJobObject.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
        kernel32.AssignProcessToJobObject.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return False
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not (kernel32.SetInformationJobObject(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits),
                                                 ctypes.sizeof(limits))
                and kernel32.AssignProcessToJobObject(job, process)):
            kernel32.CloseHandle(job)
            return False
        self.handle, self._kernel32 = job, kernel32
        return True

    def close(self) -> None:
        if self.handle:
            self._kernel32.CloseHandle(self.handle)
            self.handle = None


def _stop(proc, report: dict, why: str) -> None:
    """Kills the worldserver and waits for it, recording rather than raising when it outlives the wait."""
    proc.kill()
    try:
        report["exit_code"] = proc.wait(timeout=60)
    except subprocess.TimeoutExpired:
        report["still_running"] = f"worldserver pid {proc.pid} was still running 60 s after it was killed ({why})"


def run(layout: Layout, *, scenarios=DEFAULT_SCENARIOS, timeout: int = DEFAULT_TIMEOUT_S, fresh_db: bool = False,
        log=print, spawn=_spawn) -> dict:
    tokens = parse_scenarios(scenarios)
    if not 60 <= timeout <= 6 * 3600:
        raise HarnessError("--timeout must be 60-21600 seconds")
    if world.running(layout):
        raise world.WorldError("the playerbots harness needs a stopped dojo world")
    preflight, stale = checked_preflight(layout, log)
    source = candidate(layout)
    check_side_modules(layout)
    world._require_mysql(layout)
    world._ports_free(layout)
    prepared = prepare(layout, fresh=fresh_db, log=log)
    if stale:
        preflight = world.preflight(layout)
    test_env = parse_test_env(test_env_path(layout).read_text(encoding="utf-8"))
    env = harness_env(layout, test_env, tokens)
    args = world.worldserver_args(layout)
    provision.link_exe_configs(layout, log=log)

    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + "-pb-acceptance-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, exist_ok=False)
    report = dict(kind="dojo-pb-acceptance", format=1, ok=False, scenarios=tokens, source=source, preflight=preflight,
                  schemas=prepared["schemas"], fresh_db=fresh_db, test_env=describe_env(test_env), timeout_s=timeout,
                  exit_code=None, timed_out=False, out=str(out))
    # The harness writes its results into the working directory (the runtime, where the configs are found).
    results = layout.runtime / RESULTS
    if results.exists():
        shutil.move(results, out / f"stale-{RESULTS}")
        report["stale_results_moved"] = True
    proc = None
    job = KillOnClose()
    started = time.monotonic()
    try:
        with open(out / "worldserver.out", "wb") as stdout:
            proc = spawn(args, cwd=layout.runtime, env=env, stdout=stdout)
            report["pid"] = proc.pid
            report["kill_on_close"] = job.assign(proc)
            log(f"playerbots harness: worldserver pid {proc.pid} running {', '.join(tokens)} (timeout {timeout} s)")
            try:
                report["exit_code"] = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                report["timed_out"] = True
                _stop(proc, report, "timeout")
    except (OSError, subprocess.SubprocessError) as e:
        report["error"] = f"{type(e).__name__}: {e}"
    finally:
        if proc is not None and "still_running" not in report and proc.poll() is None:
            report["killed"] = True
            _stop(proc, report, "the job ended early")
        job.close()
        report["elapsed_s"] = round(time.monotonic() - started, 1)
        problems = []
        if "still_running" in report:
            problems.append(report["still_running"] + "; its PID record is kept")
        else:
            try:
                world._clean_stopped(layout, proc.pid if proc is not None else 0)
            except world.WorldError as e:
                report["pid_record_error"] = str(e)
                problems.append(f"PID record: {e}")
        data, problem = None, "the worldserver did not start"
        try:
            world.clean_tmp(layout)
            if results.exists():
                shutil.move(results, out / RESULTS)
                report["results_sha256"] = fingerprint(out / RESULTS)
                data, problem = read_results(out / RESULTS)
            elif proc is not None:
                problem = f"the harness wrote no {RESULTS}"
            report["logs"] = {}
            for name in LOGS:
                if (layout.logs / name).is_file():
                    shutil.copyfile(layout.logs / name, out / name)
                    report["logs"][name] = fingerprint(out / name)
        except OSError as e:
            report["collect_error"] = f"{type(e).__name__}: {e}"
            problems.append(f"collecting the run's files failed: {report['collect_error']}")
        report["results"] = (data or {}).get("results")
        report.update(verdict(exit_code=report["exit_code"], timed_out=report["timed_out"], results=data,
                              results_problem=problem, tokens=tokens))
        if "error" in report:
            problems.append(report["error"])
        if problems:
            report["problems"] += problems
            report["ok"] = False
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
