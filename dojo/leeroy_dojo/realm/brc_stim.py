"""`realm brc-stim`: the Blackrock Caverns gate's in-world stimuli (brc-dojo-gate S1-S4) on a stopped dojo realm.

The native stimulus (modules/mod-dojo/src/Runtime/DojoBrcStimulus.cpp, `dojo brc`) runs each one with the human fixture
alone in a fresh normal instance of map 645, mod-leeroy off (its Blackrock Caverns scripts are registered whatever its
switch says): S1 wipe, S3 a quick kill of each boss, S4 the puppy, then S2's restart-prep, which leaves the fixture
saved in an instance with Obsidius' wardens dead. The worldserver is restarted, and S2's restart takes the fixture back
into that instance. Before each boot the live realm must read 0 players (presence.owner_offline), and each session's
native logs are kept in their own directory before the next boot overwrites them. G8, G9 and C8 are judged from their
lines (brc.stimulus_gates); G10 is S5's clear at level 81 in the sets, whose xp lines brc.xp_lines takes from the runs.
The report is always written."""

import json
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from . import brc, conf, mysql, offline, presence, raids, world
from .found_run import POLL_S, SWITCH_ON, polls
from .layout import LayoutError, read_conf
from .ra import RaError

LEEROY = "modules/mod_leeroy.conf"
LEEROY_OVERLAY = "brc-foundation-stim"  # the overlay that turns mod-leeroy on for the synthetic guild
BEFORE_RESTART = (("wipe", None),) + tuple(("quickkill", b) for b in brc.BOSSES) + (("puppy", None),
                                                                                      ("restart-prep", None))
GATES = ("G8", "G9", "C8")
SESSIONS = ("before-restart", "after-restart")  # each boot's directory for its native logs
STIMULUS_DEADLINE_S = 300  # the native stimulus's own 180 s, then its cleanup and the far teleport home
ABORT_WAIT_S = 60


def parse_status(reply):
    rows = [line.removeprefix("dojo-brc ") for line in reply.splitlines() if line.startswith("dojo-brc ")]
    if len(rows) != 1:
        raise world.WorldError("native brc status missing or ambiguous")
    return json.loads(rows[0])


def await_abort(client, token, case):
    """After `dojo brc abort`: the stimulus's cleanup, up to ABORT_WAIT_S. True once it is done clean."""
    deadline = time.monotonic() + ABORT_WAIT_S
    for _ in range(polls(ABORT_WAIT_S)):
        observed = parse_status(client.command("dojo brc status"))
        if observed.get("token") != token:
            return False
        case["observation"] = observed
        if observed.get("state") in ("done", "cleanup_failed"):
            return observed.get("state") == "done" and observed.get("cleanup") is True
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_S)
    return False


def abort_past_deadline(client, label, token, case):
    client.command("dojo brc abort")
    if not await_abort(client, token, case):
        raise world.WorldError(f"{label}: the stimulus ran past its deadline, and its cleanup did not end clean "
                               f"within {ABORT_WAIT_S} s")
    raise world.WorldError(f"{label}: the stimulus ran past its deadline")


def run_stimulus(client, name, arg, out, cases, log=print):
    """One `dojo brc` stimulus to its end. A refused start, a lost token, a deadline or an unproved cleanup raise: the
    fixture is then not known to be clean for the next one. A failure inside the stimulus (no line) does not."""
    label = name + (f"-{arg}" if arg is not None else "")
    token = f"brc-{label}-{uuid.uuid4().hex[:12]}"
    case = dict(name=name, arg=arg, token=token, observation=None)
    cases.append(case)
    reply = client.command(f"dojo brc start {name} {token}" + (f" {arg}" if arg is not None else ""))
    if "dojo brc: started" not in reply:
        case["refused"] = reply.strip()
        raise world.WorldError(f"{label}: the stimulus was refused: {reply.strip()}")
    deadline = time.monotonic() + STIMULUS_DEADLINE_S
    observed = {}
    with (out / f"{label}.jsonl").open("w", encoding="utf-8") as trace:
        for _ in range(polls(STIMULUS_DEADLINE_S)):
            observed = parse_status(client.command("dojo brc status"))
            trace.write(json.dumps(observed | {"observed_at": time.time()}, sort_keys=True) + "\n")
            trace.flush()
            if observed.get("token") != token:
                raise world.WorldError(f"{label}: the stimulus's token changed")
            case["observation"] = observed
            if observed.get("state") in ("done", "cleanup_failed"):
                break
            if time.monotonic() >= deadline:
                abort_past_deadline(client, label, token, case)
            time.sleep(POLL_S)
        else:
            abort_past_deadline(client, label, token, case)
    if observed.get("state") != "done" or observed.get("cleanup") is not True:
        raise world.WorldError(f"{label}: the stimulus's cleanup is unproved ({observed.get('failure')})")
    log(f"brc {label}: {observed.get('failure') or 'done'}")
    return case


def prepared_instance(case):
    """The instance restart-prep left the fixture saved in. A restart-prep that failed reports the instance it entered,
    but its cleanup unbound the fixture from it."""
    observed = case.get("observation") or {}
    if observed.get("failure"):
        raise world.WorldError(f"restart-prep failed ({observed['failure']}): no instance to restart into")
    instance = (observed.get("facts") or {}).get("instance")
    if type(instance) is not int or instance <= 0:
        raise world.WorldError("restart-prep: no instance to restart into")
    return instance


def stimuli_of(cases):
    """Each stimulus's lines by name, as the judge reads them."""
    out = {}
    for c in cases:
        out.setdefault(c["name"], []).extend((c.get("observation") or {}).get("lines") or [])
    return out


def passed(report):
    cases = report["stimuli"]
    clean = len(cases) == len(BEFORE_RESTART) + 1 and all(
        (c.get("observation") or {}).get("cleanup") is True and not (c.get("observation") or {}).get("failure")
        for c in cases)
    return (clean and [g["name"] for g in report["gates"]] == list(GATES)
            and all(g["verdict"] == "pass" for g in report["gates"]) and report["stopped"]
            and not any(k in report for k in ("error", "verdict_error", "logs_error", "shutdown_error")))


def leeroy_refusal(layout):
    """Why mod-leeroy may be on: the stimuli run the human fixture alone, with none of mod-leeroy's own rules."""
    if getattr(layout, "rules_overlay", None) == LEEROY_OVERLAY:
        return f"the {LEEROY_OVERLAY} overlay turns mod-leeroy on; the BRC stimuli run without it"
    path = layout.configs / LEEROY
    settings = read_conf(path) if path.is_file() else {}
    if settings.get("Leeroy.Enable", "1").lower() in SWITCH_ON:
        return f"{LEEROY} leaves mod-leeroy on; the BRC stimuli run with Leeroy.Enable = 0"
    return None


def owner_offline(layout, log):
    """Each boot of the dojo's realm waits for a live realm with nobody on it, as the A/B wrappers' do."""
    if stopped := presence.owner_offline(layout, log, label="BRC stimuli"):
        raise world.WorldError(f"the live realm stops the BRC stimuli before a boot: {stopped}")


def run(layout, log=print):
    why = leeroy_refusal(layout)
    if why:
        raise LayoutError(why)
    if world.running(layout):
        raise world.WorldError("the BRC stimuli require a stopped dedicated dojo realm")
    configured = json.loads((Path(layout.roots["build"]) / "dojo-configure.json").read_text(encoding="utf-8"))
    if not configured.get("offline_acceptance"):
        raise LayoutError("the BRC stimuli require the OfflineAcceptance build (its human fixture)")
    owner_offline(layout, log)
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    source = raids.provenance(layout)
    offline._fixture_accounts(layout, log)
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + "-brc-stim-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, exist_ok=False)
    report = dict(kind="dojo-brc-stim", format=1, ok=False, source=source, preflight=preflight,
                  overlay=getattr(layout, "rules_overlay", None), out=str(out), stimuli=[], gates=[], stopped=False,
                  native_logs={},
                  scope="S1-S4: G8, G9 and C8; G10 comes from S5's clear at level 81 in the sets (brc.xp_lines)")
    booted = []  # (session, boot time) of each boot whose native logs are not kept yet

    def boot(session):
        booted.append((session, time.time()))
        world.start(layout, log=log)

    def keep_logs():
        # A worldserver rewrites Server.log when it boots: each session's logs go to their own directory first.
        while booted:
            session, started_at = booted.pop(0)
            (out / session).mkdir(exist_ok=True)
            report["native_logs"][session] = offline.retain_runtime_logs(layout, out / session, started_at)

    try:
        prepared, report["fixture_checkpoint_sha256"] = offline.prepare_fixture(layout, log)
        report["fixture"] = prepared
        boot(SESSIONS[0])
        with world.ra(layout) as client:
            for name, arg in BEFORE_RESTART:
                case = run_stimulus(client, name, arg, out, report["stimuli"], log)
        instance = prepared_instance(case)
        world.stop(layout, log=log)
        keep_logs()
        owner_offline(layout, log)
        boot(SESSIONS[1])
        with world.ra(layout) as client:
            run_stimulus(client, "restart", instance, out, report["stimuli"], log)
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError, conf.ConfError) as error:
        report["error"] = str(error)
    finally:
        try:
            if world.running(layout):
                world.stop(layout, log=log)
            report["stopped"] = not world.running(layout)
        except Exception as error:
            report["shutdown_error"] = f"{type(error).__name__}: {error}"
        if report["stopped"]:
            try:
                keep_logs()
            except Exception as error:
                report["logs_error"] = f"{type(error).__name__}: {error}"
        try:
            judged = brc.stimulus_gates(stimuli_of(report["stimuli"]))
            report["gates"] = [asdict(g) for g in judged if g.name in GATES]
        except Exception as error:  # a malformed observation must never cost the receipt
            report["verdict_error"] = f"{type(error).__name__}: {error}"
        report["ok"] = passed(report)
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
