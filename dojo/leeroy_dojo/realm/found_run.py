"""`realm found`: the level 90 foundation's in-world stimuli (brc-dojo-gate 2b: F4, F6, F7, F8, F9's in-world half and
F10) on a stopped dojo realm under the brc-foundation-stim overlay. mod-leeroy is off while the synthetic guild is
prepared, filled from its rows by provision for the run (never the live install's identity) and off again after.
Each `dojo found` stimulus runs in turn; F8's regear is sent by the fake mind while the native trial waits at ready.
found.judge reads the stimuli's lines and the regear job's events; the report is always written."""

import json
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from . import conf, fakemind, found, mysql, offline, provision, raids, trace, world
from .layout import LayoutError, read_conf
from .ra import RaError

OVERLAY = "brc-foundation-stim"
LEEROY = "modules/mod_leeroy.conf"
# The regear before the two stimuli that log the synthetic guild's human in: a regear is refused while he is online,
# and a human cleanup that failed (a failure inside the trial, which does not stop the run) leaves him so.
ORDER = ("regen", "equip", "regear", "arena", "lift", "charter")
ITEM = 990085  # F6's dojo-only copy of Signet of Transformation, RequiredLevel 85
ITEM_SQL = "dojo/sql/found_f6_item.sql"
OFF = {"Leeroy.Enable": "0", "Leeroy.GuildId": "0", "Leeroy.HumanGuid": "0"}
STIMULUS_DEADLINE_S = 300  # the native trial's own 180 s, then its cleanup and up to 60 s of logout
REGEAR_TIMEOUT_S = 60  # well inside the native trial's 120 s wait at ready
ABORT_WAIT_S = 60  # an aborted trial's cleanup and logout, before the world is stopped under it
POLL_S = 0.5
SWITCH_ON = ("1", "y", "yes", "on", "true")  # mod-leeroy's ReadSwitch, in any case; anything else is off


def parse_status(reply):
    rows = [line.removeprefix("dojo-found ") for line in reply.splitlines() if line.startswith("dojo-found ")]
    if len(rows) != 1:
        raise world.WorldError("native found status missing or ambiguous")
    return json.loads(rows[0])


def switch_problems(settings):
    """mod-leeroy's own rules the stimuli exercise: its follow rule on map 645 (F7) and its arena sign-up (F10).
    Their compiled defaults are on; a conf may still turn them off, with any value ReadSwitch does not read as on."""
    problems = []
    if settings.get("Leeroy.LevelFollow.Enable", "1").lower() not in SWITCH_ON:
        problems.append("Leeroy.LevelFollow.Enable is off")
    if "645" not in [m.strip() for m in settings.get("Leeroy.LevelFollow.Maps", "960,645").split(",")]:
        problems.append("Leeroy.LevelFollow.Maps lacks 645")
    if settings.get("Leeroy.ArenaSignup.Enable", "1").lower() not in SWITCH_ON:
        problems.append("Leeroy.ArenaSignup.Enable is off")
    return problems


def polls(seconds):
    """A poll loop's budget besides its deadline: one poll each POLL_S, and one more, so a clock that does not move
    still ends it."""
    return int(seconds / POLL_S) + 1


def await_abort(client, token, case):
    """After `dojo found abort`: the trial's cleanup and logout, up to ABORT_WAIT_S. True once it is done."""
    deadline = time.monotonic() + ABORT_WAIT_S
    for _ in range(polls(ABORT_WAIT_S)):
        observed = parse_status(client.command("dojo found status"))
        if observed.get("token") != token:
            return False
        case["observation"] = observed
        if observed.get("state") in ("done", "cleanup_failed"):
            return observed.get("state") == "done" and observed.get("cleanup") is True
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_S)
    return False


def abort_past_deadline(client, name, token, case):
    client.command("dojo found abort")
    if not await_abort(client, token, case):
        raise world.WorldError(f"{name}: the stimulus ran past its deadline, and its cleanup did not end clean "
                               f"within {ABORT_WAIT_S} s")
    raise world.WorldError(f"{name}: the stimulus ran past its deadline")


def run_stimulus(client, layout, name, out, cases, log=print):
    """One `dojo found` stimulus to its end. A refused start, a lost token, a deadline or an unproved cleanup raise:
    the fixture is then not known to be clean for the next one. A failure inside the trial does not."""
    token = f"found-{name}-{uuid.uuid4().hex[:12]}"
    case = dict(name=name, token=token, observation=None)
    cases.append(case)
    reply = client.command(f"dojo found start {name} {token}" + (f" {ITEM}" if name == "equip" else ""))
    if "dojo found: started" not in reply:
        case["refused"] = reply.strip()
        raise world.WorldError(f"{name}: the stimulus was refused: {reply.strip()}")
    deadline = time.monotonic() + STIMULUS_DEADLINE_S
    finished = False
    with (out / f"{name}.jsonl").open("w", encoding="utf-8") as trace:
        for _ in range(polls(STIMULUS_DEADLINE_S)):
            observed = parse_status(client.command("dojo found status"))
            trace.write(json.dumps(observed | {"observed_at": time.time()}, sort_keys=True) + "\n")
            trace.flush()
            if observed.get("token") != token:
                raise world.WorldError(f"{name}: the trial's token changed")
            case["observation"] = observed
            if name == "regear" and observed.get("state") == "ready" and not finished:
                finished = True
                try:
                    sent = fakemind.regear(layout, observed.get("guid"), timeout=REGEAR_TIMEOUT_S)
                    case["regear"] = dict(ack=sent.ack, events=sent.events)
                except (fakemind.FakeMindError, ValueError, OSError) as error:
                    case["regear_error"] = str(error)
                answer = client.command(f"dojo found finish {token}")
                if "dojo found: finishing" not in answer:
                    case["finish"] = answer.strip()
            if observed.get("state") in ("done", "cleanup_failed"):
                break
            if time.monotonic() >= deadline:
                abort_past_deadline(client, name, token, case)
            time.sleep(POLL_S)
        else:
            abort_past_deadline(client, name, token, case)
    if observed.get("state") != "done" or observed.get("cleanup") is not True:
        raise world.WorldError(f"{name}: the stimulus's cleanup is unproved ({observed.get('failure')})")
    log(f"found {name}: {observed.get('failure') or 'done'}")
    return case


def passed(report):
    cases = report["stimuli"]
    clean = len(cases) == len(ORDER) and all(
        (c.get("observation") or {}).get("cleanup") is True and not (c.get("observation") or {}).get("failure")
        and "regear_error" not in c and "finish" not in c for c in cases)
    return (clean and bool(report["gates"]) and all(g["verdict"] == "pass" for g in report["gates"])
            and report["stopped"]
            and not any(k in report for k in ("error", "verdict_error", "restore_error", "logs_error")))


def run(layout, log=print):
    if getattr(layout, "rules_overlay", None) != OVERLAY:
        raise LayoutError(f"the foundation's stimuli run under the {OVERLAY} overlay: name it in the layout's "
                          "rules_overlay, then provision --configs-only")
    if why := trace.refusal(layout):
        raise LayoutError(why)
    if world.running(layout):
        raise world.WorldError("the foundation's stimuli require a stopped dedicated dojo realm")
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    configured = json.loads((Path(layout.roots["build"]) / "dojo-configure.json").read_text(encoding="utf-8"))
    if not configured.get("offline_acceptance"):
        raise LayoutError("the foundation's stimuli require the synthetic-guild OfflineAcceptance build")
    source = raids.provenance(layout)
    offline._fixture_accounts(layout, log)
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + "-found-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, exist_ok=False)
    report = dict(kind="dojo-found", format=1, ok=False, source=source, preflight=preflight, overlay=OVERLAY,
                  out=str(out), stimuli=[], gates=[], stopped=False,
                  scope="the level 90 foundation's in-world checks F4, F6, F7, F8, F9 (in world) and F10")
    events = []
    started_at = None
    try:
        offline._set(layout, LEEROY, OFF)
        prepared, report["fixture_checkpoint_sha256"] = offline.prepare_fixture(layout, log)
        report["fixture"] = prepared
        provision.write_configs(layout, only={LEEROY}, log=log)
        filled = read_conf(layout.configs / LEEROY)
        if (filled.get("Leeroy.Enable"), filled.get("Leeroy.GuildId"), filled.get("Leeroy.HumanGuid")) != \
                ("1", str(prepared["guild"]), str(prepared["owner"])):
            raise world.WorldError("the overlay's fill does not name the prepared synthetic guild")
        problems = switch_problems(filled)
        if problems:
            raise world.WorldError("the stimuli need mod-leeroy's own rules on: " + "; ".join(problems))
        provision.load_sql(layout, Path(layout.roots["source"]) / ITEM_SQL, log=log)
        report["run_source"] = raids.provenance(layout)
        started_at = time.time()
        world.start(layout, log=log)
        with world.ra(layout) as client:
            for name in ORDER:
                case = run_stimulus(client, layout, name, out, report["stimuli"], log)
                events += (case.get("regear") or {}).get("events", [])
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError, conf.ConfError) as error:
        report["error"] = str(error)
    finally:
        # Whatever the teardown raises, the receipt is written.
        try:
            if world.running(layout):
                world.stop(layout, log=log)
            report["stopped"] = not world.running(layout)
        except Exception as error:
            report["shutdown_error"] = f"{type(error).__name__}: {error}"
        if report["stopped"]:
            try:
                offline._set(layout, LEEROY, OFF)
            except Exception as error:
                report["restore_error"] = f"{type(error).__name__}: {error}"
            try:
                report["native_logs"] = offline.retain_runtime_logs(layout, out, started_at)
            except Exception as error:
                report["logs_error"] = f"{type(error).__name__}: {error}"
        lines = [line for c in report["stimuli"] for line in ((c.get("observation") or {}).get("lines") or [])]
        try:
            report["gates"] = [asdict(g) for g in found.judge(lines, events)]
        except Exception as error:  # a malformed observation must never cost the receipt
            report["verdict_error"] = f"{type(error).__name__}: {error}"
        report["ok"] = passed(report)
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
