"""ICC Saurfang intro (dc 0010): the real job clicks the captain, holds through the intro and pulls the boss."""

import re

SETUP_BOSSES = [0, 1, 2]                 # Marrowgar, Deathwhisper, Gunship Battle: prepared, never earned.
SETUP_DEATHS = [36612, 36855]            # Lord Marrowgar and Lady Deathwhisper, killed without player credit.
ENGAGE_BOUND_MS = 300000
HOLD_BOUND_YARDS = 10.0
COUNTS = ("setup_ms", "measured_ms", "samples", "max_gap_ms", "setup_completed_mask", "click_ms",
          "intro_done_ms", "hold_samples", "engage_ms", "engage_bound_ms", "instance")


def _number(value):
    return type(value) in (int, float) and value == value and value not in (float("inf"), float("-inf"))


def _setup(gate, *, control):
    return (gate.get("state") == "ready" and gate.get("control") is control
            and gate.get("strategies_restored") is True and gate.get("captain_ready") is True
            and gate.get("setup_location") == "deathbringers_rise"
            and gate.get("setup_bosses") == SETUP_BOSSES and gate.get("setup_boss_deaths") == SETUP_DEATHS
            and all(type(gate.get(k)) is int and gate[k] >= 0 for k in COUNTS)
            and gate["setup_completed_mask"] == 0 and gate["engage_bound_ms"] == ENGAGE_BOUND_MS
            and type(gate.get("candidate_intro")) is bool and type(gate.get("latched_refused")) is bool
            and _number(gate.get("hold_max_displacement")) and gate["hold_max_displacement"] >= 0)


def reached_saurfang(observation, *, control):
    gate = observation.get("saurfang_intro", {})
    native = observation.get("native", {})
    event = native.get("event", {})
    if (not isinstance(gate, dict) or not _setup(gate, control=control)
            or type(event.get("wipes")) is not int or event["wipes"] != 0
            or type(event.get("kills")) is not int or event["kills"] != 0
            or observation.get("scripted_wipe") is not False
            or gate["instance"] != event.get("instance_id")):
        return False
    if control:
        # The candidate's own refused latch, or a candidate without dc 0010: the ordinary door hold ends it.
        return (gate["latched_refused"] is gate["candidate_intro"]
                and gate.get("clicked") is False and gate.get("intro_done") is False
                and gate.get("engaged") is False and gate.get("engaged_during_intro") is False
                and gate["click_ms"] == gate["engage_ms"] == 0
                and native.get("active") is False and native.get("cleanup") is True
                and native.get("map") == 631 and event.get("state") == "done"
                and event.get("reason") == "dc_door_blocked")
    if (gate["candidate_intro"] is not True or gate["latched_refused"] is not False
            or gate.get("clicked") is not True or gate.get("intro_done") is not True
            or gate.get("engaged") is not True or gate.get("engaged_during_intro") is not False
            or not 0 < gate["click_ms"] < gate["intro_done_ms"] <= gate["engage_ms"] <= ENGAGE_BOUND_MS
            or gate["engage_ms"] > gate["measured_ms"]
            or gate["hold_samples"] < 20 or gate["hold_max_displacement"] > HOLD_BOUND_YARDS
            or gate["samples"] < 20 or not 0 < gate["max_gap_ms"] <= 1000
            or native.get("stage") != "running" or native.get("active") is not True
            or native.get("map") != 631):
        return False
    leader = next((b for b in observation.get("bodies", []) if b.get("slot") == 1), {})
    states = leader.get("bosses")
    return (isinstance(states, list) and len(states) > 3
            and all(type(s) is int and s in range(6) for s in states)
            and states[:3] == [3, 3, 3] and states[3] == 1
            and leader.get("map") == 631 and leader.get("instance") == event.get("instance_id")
            and leader.get("alive") is True and leader.get("owned") is True and leader.get("pinned") is True)


STAMP = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) ")


def intro_lines(text, instance, since=None):
    """Counts dungeon-clear's own intro lines for one instance (ids and codes only).

    DungeonClear.log is appended across worlds and instance ids restart, so with `since` (a local
    "YYYY-MM-DD HH:MM:SS" stamp) only lines this world wrote count; an unstamped line then never does.
    """
    if since is not None:
        text = "\n".join(line for line in text.splitlines()
                         if (m := STAMP.match(line)) and m.group(1) >= since)
    counts = {}
    for code in ("dc_icc_saurfang_intro", "dc_icc_saurfang_intro_refused", "dc_icc_saurfang_intro_stuck",
                 "dc_icc_saurfang_intro_missing"):
        counts[code] = len(re.findall(rf"{code} instance={instance}(?![0-9])", text))
    return counts


def lines_agree(counts, *, control, candidate_intro):
    if control:
        return counts.get("dc_icc_saurfang_intro") == 0 and counts.get("dc_icc_saurfang_intro_stuck") == 0
    return (candidate_intro is True and counts.get("dc_icc_saurfang_intro", 0) >= 1
            and counts.get("dc_icc_saurfang_intro_refused") == 0 and counts.get("dc_icc_saurfang_intro_stuck") == 0)
