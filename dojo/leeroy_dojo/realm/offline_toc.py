"""The real offline raid must descend, surface Anub'arak and engage him."""

import re


def reached_intro(observation):
    gate = observation.get("toc_intro", {})
    native = observation.get("native", {})
    event = native.get("event", {})
    counts = ("samples", "max_gap_ms", "trigger_samples", "measured_ms", "emerge_ms", "engage_ms")
    if any(type(gate.get(key)) is not int or gate[key] < 0 for key in counts):
        return False
    return (gate.get("state") == "ready" and gate.get("native_spawn") is True
            and gate.get("initially_blocked") is True and gate.get("emerged") is True
            and gate.get("engaged") is True and gate.get("strategies_restored") is True
            and gate.get("setup_bosses") == [0, 1, 2, 3]
            and gate["samples"] >= 20 and gate["max_gap_ms"] <= 200 and gate["trigger_samples"] >= 1
            and 0 < gate["emerge_ms"] <= gate["engage_ms"] <= gate["measured_ms"] <= 120000
            and native.get("stage") == "running" and native.get("map") == 649
            and native.get("boss_states") == [3, 3, 3, 3, 1]
            and type(event.get("kills")) is int and event["kills"] == 0
            and type(event.get("wipes")) is int and event["wipes"] == 0)


def reached_anub(observation):
    """One real kill after the prepared arena, with native frost and spike effects."""
    gate = observation.get("toc_intro", {})
    native = observation.get("native", {})
    event = native.get("event", {})
    counts = ("samples", "max_gap_ms", "trigger_samples", "measured_ms", "emerge_ms", "engage_ms",
              "grounded_spheres", "stopped_spikes", "boss_start_health", "boss_least_health")
    if any(type(gate.get(key)) is not int or gate[key] < 0 for key in counts):
        return False
    return (gate.get("state") == "ready" and gate.get("complete_encounter") is True
            and gate.get("native_spawn") is True and gate.get("initially_blocked") is True
            and gate.get("emerged") is True and gate.get("engaged") is True
            and gate.get("strategies_restored") is True and gate.get("setup_bosses") == [0, 1, 2, 3]
            and gate["samples"] >= 20 and 0 < gate["max_gap_ms"] <= 200 and gate["trigger_samples"] >= 1
            and 0 < gate["emerge_ms"] <= gate["engage_ms"] <= 120000
            and gate["engage_ms"] <= gate["measured_ms"] <= 900000
            and gate["grounded_spheres"] > 0 and gate["stopped_spikes"] > 0
            and 0 <= gate["boss_least_health"] < gate["boss_start_health"]
            and native.get("map") == 649 and native.get("boss_states") == [3, 3, 3, 3, 3]
            and native.get("active") is False and native.get("cleanup") is True
            and event.get("state") == "done" and event.get("reason") == "cleared"
            and type(event.get("kills")) is int and event["kills"] == 1
            and type(event.get("wipes")) is int and event["wipes"] == 0
            and observation.get("scripted_wipe") is False)


# toc-full-anub-wipe: dc 0011's surface pull on his intro, then a forced wipe once he is engaged, then the respawn and
# the ordinary path. It proves that path and that no latch is held after a wipe that follows a completed surface pull.
# It does not test a latch held at wipe time: the pull ends the latch, the stimulus needs him engaged, and nobody is in
# combat in the trigger-to-pull window (dc's kernel tests cover a latch ended by a wipe).
ANUB_WIPE = "toc-full-anub-wipe"
ANUB_WIPE_AFTER_S = 10.0                  # seconds of his real encounter before the stimulus
ANUB_WIPE_MAX_REFUSALS = 30               # refused tries (about one a second) before the run fails as plumbing
SURFACE_CODES = ("dc_toc_anub_trigger", "dc_toc_anub_surface_pull", "dc_toc_anub_surface_gave_up",
                 "dc_toc_recovery")
MUSTER = "raid muster: staging at Anub'arak"
TRANSITION = re.compile(r"\[DC:([^\]]+)\] run-instance transition: last=\d+ now=(\d+)")
MUSTER_TAG = re.compile(r"\[DC:([^\]]+)\] raid muster: staging at Anub'arak")


def anub_engaged(observation):
    """His actual encounter is under way in the leader's instance, before any stimulus."""
    leader = next((b for b in observation.get("bodies", []) if b.get("slot") == 1), {})
    states = leader.get("bosses")
    return (observation.get("scripted_wipe") is False and observation.get("native", {}).get("stage") == "running"
            and isinstance(states, list) and len(states) == 5 and states[4] == 1)


def wipe_refused(refusals, reply):
    """Count one refused stimulus by its code: (the code, first time seen, the refusal bound reached)."""
    code = reply.strip().removeprefix("dojo offline: ")[:64] or "no_reply"
    first = code not in refusals
    refusals[code] = refusals.get(code, 0) + 1
    return code, first, sum(refusals.values()) >= ANUB_WIPE_MAX_REFUSALS


def track_latch(trace, observation):
    """Fold one observation's read-only dc 0011 latch fields into the run's latch trace."""
    latches = [b.get("toc_surface_latch") for b in observation.get("bodies", []) if b.get("slot") in range(1, 11)]
    if any(isinstance(latch, dict) for latch in latches):
        trace["supported"] = True
    held = any(isinstance(latch, dict) and latch.get("instance") for latch in latches)
    spent = any(isinstance(latch, dict) and latch.get("spent") for latch in latches)
    phase = "after_wipe" if observation.get("scripted_wipe") is True else "before_wipe"
    trace[phase + "_samples"] = trace.get(phase + "_samples", 0) + 1
    trace[phase + "_held"] = trace.get(phase + "_held", 0) + held
    trace[phase + "_spent"] = trace.get(phase + "_spent", 0) + spent
    return trace


def surface_lines(text, instance, since, wipe_at):
    """dungeon-clear's surface pull lines for one instance, split at the forced wipe's second.

    Stamps are local "YYYY-MM-DD HH:MM:SS"; only this boot's lines (`since`) count. A line in the wipe's own
    second counts as before it: the stimulus waits ANUB_WIPE_AFTER_S after the encounter starts.
    The muster line names no instance: it counts only when its run owner's latest `run-instance transition ... now=`
    line in this boot is the measured instance.
    """
    from .offline_icc import STAMP
    counts, current = {}, {}
    for line in text.splitlines():
        m = STAMP.match(line)
        if not m or m.group(1) < since:
            continue
        if moved := TRANSITION.search(line):
            current[moved.group(1)] = int(moved.group(2))
            continue
        phase = "after" if m.group(1) > wipe_at else "before"
        for code in SURFACE_CODES:
            if re.search(rf"{code} instance={instance}(?![0-9])", line):
                counts[f"{code}_{phase}"] = counts.get(f"{code}_{phase}", 0) + 1
        if (muster := MUSTER_TAG.search(line)) and current.get(muster.group(1)) == instance:
            counts[f"muster_{phase}"] = counts.get(f"muster_{phase}", 0) + 1
    return counts


def surface_agrees(counts, latch):
    """One trigger and one surface pull before the wipe, with the latch seen held then (the field is wired to the
    log); afterwards no latch, no pull, no give-up, and a muster in the same instance."""
    c = lambda key: counts.get(key, 0)
    return (c("dc_toc_anub_trigger_before") == 1 and c("dc_toc_anub_surface_pull_before") == 1
            and c("dc_toc_anub_trigger_after") == 0 and c("dc_toc_anub_surface_pull_after") == 0
            and c("dc_toc_anub_surface_gave_up_before") == 0 and c("dc_toc_anub_surface_gave_up_after") == 0
            and c("muster_after") >= 1
            and latch.get("supported") is True and latch.get("before_wipe_held", 0) > 0
            and latch.get("after_wipe_samples", 0) > 0 and latch.get("after_wipe_held", 0) == 0)
