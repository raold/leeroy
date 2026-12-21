"""naxx-poison-hall: a real offline raid crossing Naxxramas' Living Poison hall on its own way to Grobbulus.

The fixture (mod-dojo DojoNaxxHall) prepares what a live clear has done when it reaches the hall, as poison-acceptance
does: every boss before it DONE (Patchwerk's real creature killed, the corridor's trash dead), never earned kills, and
the raid set down where that gate's `cross` case starts, between the first two lane heads. Then only the real offline
job acts: dungeon-clear's next boss is Grobbulus, beyond the lanes, so its route crosses them.

Red, on a build without offline hazard awareness (`--baseline`): a valid run with a Living Poison hit on a member or a
death in the hall, whether or not the raid went on to engage Grobbulus. The candidate's bar (3/3 runs): no hit (the
larger of the fixture's count and mod-leeroy's `living_poison_minute`), no death of any cause in the hall, every member
inside the hall aware at every sample, Grobbulus engaged in time (below), cleanup, and no non-combat avoid aoe on any
member after teardown. The humanizer's world-thread time is reported, not judged.

The timing bar, pre-registered with the PM on 2026-12-21 (`timing`): proving red and setting the reference are separate.
Red is run up to three times. The reference is the earliest Grobbulus engagement among the valid red runs that engaged,
and a candidate must engage no later than it + 45 s. If three valid red runs all failed to engage (unaware members can
die in the hall first), the bound falls back to Grobbulus engaged within 600 s of the fixture's ready; the rest of the
bar is unchanged. Fewer than three red runs without an engagement means running red again; no valid red run at all
means the case is reworked before any candidate counts.
"""
from __future__ import annotations

import json
import re

HALL = "naxx-poison-hall"
# Naxx boss-state slots the fixture prepares DONE: Patchwerk, the Arachnid and Plague Quarters, Razuvious and Gothik.
SETUP_BOSSES = [0, 3, 4, 5, 6, 7, 8, 10, 11]
SETUP_MASK = 0x2FF  # their encounter-mask bits, as poison-acceptance prepares them
GROBBULUS = 1
ENGAGE_WINDOW_MS = 45000
RED_RUNS = 3  # red is run up to this many times
FALLBACK_ENGAGE_MS = 600000  # the bound when none of three valid red runs engaged
DEADLINE_MS = 900000  # from the fixture's ready: no Grobbulus by then stops the run
FIELD = re.compile(r"(\w+)=(\S+)")


def _int(value):
    return value if type(value) is int else None


def setup_ok(gate):
    """The fixture's own receipt that the hall was prepared as specified and the members were handed back."""
    measured = _int(gate.get("measured_ms"))
    instance = _int(gate.get("instance"))
    return (gate.get("state") == "ready" and gate.get("setup_bosses") == SETUP_BOSSES
            and gate.get("setup_completed_mask") == SETUP_MASK and gate.get("setup_location") == "poison_cross_start"
            and gate.get("patchwerk_dead") is True and gate.get("strategies_restored") is True
            and measured is not None and measured > 0 and instance is not None and instance > 0)


def reached_hall(observation):
    """Grobbulus engaged in the measured instance, by the real job, after a sound setup."""
    gate = observation.get("naxx_hall", {})
    native = observation.get("native", {})
    event = native.get("event", {})
    engage = _int(gate.get("engage_ms"))
    if (not setup_ok(gate) or gate.get("engaged") is not True or engage is None or not 0 < engage <= DEADLINE_MS
            or native.get("stage") != "running" or native.get("active") is not True
            or event.get("wipes") != 0 or event.get("kills") != 0 or event.get("instance_id") != gate["instance"]):
        return False
    leader = next((b for b in observation.get("bodies", []) if b.get("slot") == 1), {})
    states = leader.get("bosses", [])
    return (leader.get("map") == 533 and leader.get("instance") == gate["instance"] and leader.get("alive") is True
            and leader.get("owned") is True and len(states) == 15 and states[GROBBULUS] == 1
            and all(states[i] == 3 for i in SETUP_BOSSES))


def overdue(observation):
    """A wipe sends the job back to the entrance, and an hour in the hall proves nothing: either stops the run."""
    gate = observation.get("naxx_hall", {})
    if gate.get("state") != "ready":
        return False
    if observation.get("native", {}).get("event", {}).get("wipes", 0) > 0:
        return True
    measured = _int(gate.get("measured_ms"))
    return gate.get("engaged") is not True and measured is not None and measured > DEADLINE_MS


def _red_run(path):
    """A red run's report.json, when the run is a valid red receipt of this target: (its token, its hall verdict)."""
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        hall = report.get("naxx_hall") or {}
    except (OSError, ValueError, AttributeError):
        return None
    if (report.get("target") != HALL or report.get("ok") is not True or type(report.get("token")) is not str
            or hall.get("baseline") is not True or hall.get("red") is not True or hall.get("ok") is not True):
        return None
    return report["token"], hall


def timing(paths):
    """The candidate's engagement bound from the red runs' report.json files: (bound, None), or (None, why not)."""
    if not paths:
        return None, "no red run given"
    if len(paths) > RED_RUNS:
        return None, f"at most {RED_RUNS} red runs"
    reds = dict(found for found in map(_red_run, paths) if found)  # one run named twice is one run
    if not reds:
        return None, "no valid red run among them: rework the case before any candidate counts"
    engaged = [hall["engage_ms"] for hall in reds.values()
               if hall.get("engaged") is True and type(hall.get("engage_ms")) is int and hall["engage_ms"] > 0]
    if engaged:
        reference = min(engaged)
        return dict(kind="red", reference_ms=reference, limit_ms=reference + ENGAGE_WINDOW_MS, red_runs=len(reds)), None
    if len(reds) < RED_RUNS:
        return None, (f"{len(reds)} valid red run{'s' if len(reds) != 1 else ''}, none engaged Grobbulus: run red again "
                      f"(up to {RED_RUNS})")
    return dict(kind="fallback", reference_ms=None, limit_ms=FALLBACK_ENGAGE_MS, red_runs=len(reds)), None


def _world_time(text):
    windows = total = 0
    for line in text.splitlines():
        if "humanizer_minute" in line:
            value = dict(FIELD.findall(line)).get("world_us", "")
            if value.isdigit():
                windows += 1
                total += int(value)
    return windows, total


def verdict(gate, log_text, *, baseline, timing, cleanup):
    from .poison import log_counts
    instance = _int(gate.get("instance"))
    log_hits = log_counts(log_text, instance)["hit_events"] if instance else 0
    native_hits = _int(gate.get("hits")) or 0
    hall_deaths = _int(gate.get("hall_deaths")) or 0
    inside = _int(gate.get("inside_samples")) or 0
    aware_samples = _int(gate.get("aware_samples")) or 0
    engage = _int(gate.get("engage_ms"))
    windows, world_us = _world_time(log_text)
    result = dict(baseline=baseline, native_hits=native_hits, log_hits=log_hits, hits=max(native_hits, log_hits),
                  setup_hits=gate.get("setup_hits"), hit_slots=gate.get("hit_slots"), deaths=gate.get("deaths"),
                  hall_deaths=hall_deaths, inside_samples=inside, aware_samples=aware_samples,
                  aware=inside > 0 and aware_samples == inside, engaged=gate.get("engaged") is True,
                  engage_ms=engage, timing=timing["kind"] if timing else None,
                  reference_ms=timing["reference_ms"] if timing else None,
                  engage_limit_ms=timing["limit_ms"] if timing else None,
                  teardown_avoid_aoe=gate.get("teardown_avoid_aoe"), humanizer_windows=windows, world_us=world_us)
    problems = []
    if not setup_ok(gate):
        problems.append("setup")
    if not cleanup:
        problems.append("cleanup")
    if inside == 0:
        problems.append("never_in_hall")
    if baseline:
        result["red"] = result["hits"] > 0 or hall_deaths > 0
        if not result["red"]:
            problems.append("baseline_green")
    else:
        if result["hits"]:
            problems.append("hits")
        if hall_deaths:
            problems.append("hall_deaths")
        if inside and not result["aware"]:
            problems.append("aware")
        if not result["engaged"] or engage is None or engage <= 0:
            problems.append("not_engaged")
        elif timing is None:
            problems.append("no_timing")
        elif engage > result["engage_limit_ms"]:
            problems.append("engage_late")
        if gate.get("teardown_checked") is not True or gate.get("teardown_avoid_aoe") != 0:
            problems.append("avoid_aoe_after_teardown")
    result["problems"] = problems
    result["ok"] = not problems
    return result


def judge(report, out, *, baseline, timing):
    """Reads the run's last fixture observation and its Server.log into report['naxx_hall']; True when it passed."""
    observed = report.get("terminal") or report.get("milestone") or report.get("failure_observation") or {}
    gate = observed.get("naxx_hall")
    if not isinstance(gate, dict):
        report["naxx_hall"] = dict(baseline=baseline, ok=False, problems=["no_observation"])
        return False
    log = out / "Server.log"
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    result = verdict(gate, text, baseline=baseline, timing=timing, cleanup=report.get("cleanup") is True)
    report["naxx_hall"] = result
    return result["ok"]


def summary(report):
    """One line for the CLI."""
    hall = report.get("naxx_hall")
    if not isinstance(hall, dict):
        return None
    if hall.get("baseline") and hall.get("ok"):
        return f"naxx hall: red receipt (hits {hall['hits']}, hall deaths {hall['hall_deaths']})"
    problems = hall.get("problems") or []
    return f"naxx hall: {'passed' if hall.get('ok') else 'NOT passed'}" + (f" ({', '.join(problems)})" if problems else "")
