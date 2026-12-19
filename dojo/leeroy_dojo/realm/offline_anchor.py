"""#628's proof of dc 0014: never send the raid down to a tank under the floor.

Inside a real armed icc-deathwhisper run, the first time the leader stands on the Lower Spire floor with the raid out of
combat, the driver sends one token-scoped stimulus (DojoOffline.cpp `DropTank`): the leader tank's motion is cleared and
it is teleported to where dc's stuck-combat clear left it on 2026-12-17 (D1, core 020e207d), about 134 yd under the
floor. `icc-anchor-fall-dead` does that to every tank bot of the raid, the run owner last, and kills each one there, so
dc's anchor is the run owner's corpse. Nothing else is supplied: dungeon-clear's stranded recovery answers it.

Before dc 0014 that recovery teleported every other member down to the anchor (the 12-14 and 12-17 falls). With it, the
fan-out is refused and logged as `dc_stranded_anchor_refused`: a living tank bot is brought back up onto a member's spot
(`recovered=1`), a corpse is left and nobody moves (`recovered=0 target=0`). The verdict is read after the run from the
run's own observations and DungeonClear.log. A candidate without dc 0014 (`anchor_drop.guard` false) never passes; its
receipt records whether it reproduced the fan-out, the baseline the candidate is compared with.
"""

import json
import re
import time

from .offline_icc import STAMP
from .offline_toc import TRANSITION

ANCHOR_FALL = "icc-anchor-fall"
ANCHOR_FALL_DEAD = "icc-anchor-fall-dead"
TARGETS = (ANCHOR_FALL, ANCHOR_FALL_DEAD)
# DojoOffline.cpp's DropX/Y/Z and the floor the leader must stand on (FloorMin/MaxX, FloorMin/MaxZ): the Lower Spire
# hall (z 35.2) past the entrance ramp (top at x -116, z 34.9), before the ramp up to Marrowgar's level (from x -215).
DROP_SPOT = (-135.7, 2217.8, -98.8)
FLOOR_X = (-215.0, -118.0)
FLOOR_Z = (34.0, 37.0)
# On the floor, for the members and for the tank brought back (PM ruling 2026-12-17, before any receipt): every
# legitimate spot before Marrowgar is at z >= 27.9 (the entrance corridor; trailing members are still there or on the
# ramp, 28-34.9, when the leader reaches the hall), and every spot under the floor at z <= -59 (the 12-14 fan-out; the
# drop is at -98.8). 20 separates them with margin on both sides.
MEMBER_FLOOR_Z = 20.0
# The first refusal must come within this long of the drop: the recovery's 60 s no-progress window (a fight re-arms it),
# D1's fan-out came 89 s after the stop, and a trash pull on the hall can add a minute or two.
REFUSAL_BOUND_S = 240
# Refused stimuli (about one a second, while the observation says it is due) before the run fails as plumbing.
DROP_MAX_REFUSALS = 30
# icc-anchor-fall-dead: what dc and the job do after the corpse hold is recorded until the job's restart is back to
# running, the job ends, Deathwhisper is down, or this long after the drop.
DEAD_WINDOW_S = 900
# The clean icc-deathwhisper runs this one is compared with (seconds, not a bar): 1216c de19748e and 12-17 D2.
BASELINE_S = (1578, 1524)

REFUSED = re.compile(r"dc_stranded_anchor_refused map=(\d+) instance=(\d+) anchor=(\d+) alive=([01]) "
                     r"anchor_z=(\S+) party_z=(\S+) movers=(\d+) others=(\d+) recovered=([01]) target=(\d+)")
FAN_OUT = re.compile(r"\[DC:([^\]]+)\] stranded-recovery: no progress past the timeout with (\S+) out of range "
                     r"\((\d+)yd from the tank / \d+;[^)]*\) -> teleported to the (tank's corpse|tank)")


def _body(observation, slot):
    return next((b for b in observation.get("bodies", []) if b.get("slot") == slot), {})


def _number(value):
    return type(value) in (int, float) and value == value and value not in (float("inf"), float("-inf"))


def drop_command(target, token):
    return f"dojo offline {'drop-tank-dead' if target == ANCHOR_FALL_DEAD else 'drop-tank'} {token}"


def lower_spire_passed(observation):
    """The leader's Marrowgar state has moved: the raid is past the hall the stimulus needs."""
    states = _body(observation, 1).get("bosses")
    return isinstance(states, list) and bool(states) and states[0] != 0


def drop_due(observation, *, target):
    """What the native admission checks, read from the observation: the trial, a running job, the leader on the hall's
    floor before Marrowgar, every member present, alive, owned, pinned and out of combat on map 631."""
    drop = observation.get("anchor_drop") or {}
    native = observation.get("native", {})
    instance = native.get("event", {}).get("instance_id")
    leader = _body(observation, 1)
    states = leader.get("bosses")
    members = [_body(observation, slot) for slot in range(1, 11)]
    return (drop.get("trial") == ("dead" if target == ANCHOR_FALL_DEAD else "alive") and drop.get("state") == "none"
            and native.get("stage") == "running" and type(instance) is int and instance > 0
            and isinstance(states, list) and bool(states) and states[0] == 0
            and _number(leader.get("x")) and _number(leader.get("z"))
            and FLOOR_X[0] <= leader["x"] <= FLOOR_X[1] and FLOOR_Z[0] <= leader["z"] <= FLOOR_Z[1]
            and all(b.get("alive") is True and b.get("combat") is False and b.get("map") == 631
                    and b.get("instance") == instance and b.get("owned") is True and b.get("pinned") is True
                    for b in members))


def drop_refused(refusals, reply):
    """Count one refused stimulus by its code: (the code, first time seen, the refusal bound reached)."""
    code = reply.strip().removeprefix("dojo offline: ")[:64] or "no_reply"
    first = code not in refusals
    refusals[code] = refusals.get(code, 0) + 1
    return code, first, sum(refusals.values()) >= DROP_MAX_REFUSALS


def dead_window_closed(observation, drop_at, now):
    """icc-anchor-fall-dead's observation is over: the kills landed, then the job's restart is back to running,
    Deathwhisper is down, or the window has run out."""
    drop = observation.get("anchor_drop") or {}
    native = observation.get("native", {})
    if drop.get("state") != "killed" or drop_at is None:
        return None
    before = drop.get("restarts_at_drop")
    if (type(native.get("restarts")) is int and type(before) is int and native["restarts"] > before
            and native.get("stage") == "running"):
        return "restarted"
    states = _body(observation, 1).get("bosses")
    if isinstance(states, list) and len(states) > 1 and states[1] == 3:
        return "deathwhisper_done"
    if now - drop_at >= DEAD_WINDOW_S:
        return "window_elapsed"
    return None


def _stamp(at):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(at)))


def _epoch(stamp):
    return time.mktime(time.strptime(stamp, "%Y-%m-%d %H:%M:%S"))


def dc_lines(text, instance, since, drop_at):
    """dungeon-clear's refusals and fan-outs for one instance in this boot (`since`), split at the drop's second.

    A refusal names its instance, and counts only with its anchor under the floor (`anchor_z` below 0): the drop's own
    refusal, tied to it by position as well as by the time bound. A fan-out line names none: it counts when its
    anchor's latest `run-instance transition ... now=` line in this boot is the measured instance (the Anub'arak
    muster's rule). A line in the drop's own second counts as after it.
    """
    dropped = _stamp(drop_at)
    current, out = {}, dict(refusals=[], refusals_before=0, refusals_not_under_floor=0, fan_out_after=[],
                            fan_out_before=0)
    for line in text.splitlines():
        m = STAMP.match(line)
        if not m or m.group(1) < since:
            continue
        stamp = m.group(1)
        if moved := TRANSITION.search(line):
            current[moved.group(1)] = int(moved.group(2))
            continue
        if (r := REFUSED.search(line)) and int(r.group(1)) == 631 and int(r.group(2)) == instance:
            if stamp < dropped:
                out["refusals_before"] += 1
                continue
            if not float(r.group(5)) < 0:
                out["refusals_not_under_floor"] += 1
                continue
            out["refusals"].append(dict(stamp=stamp, anchor=int(r.group(3)), alive=int(r.group(4)),
                                        anchor_z=float(r.group(5)), party_z=float(r.group(6)), movers=int(r.group(7)),
                                        others=int(r.group(8)), recovered=int(r.group(9)), target=int(r.group(10))))
        elif (f := FAN_OUT.search(line)) and current.get(f.group(1)) == instance:
            if stamp >= dropped:
                out["fan_out_after"].append(dict(stamp=stamp, anchor=f.group(1), member=f.group(2),
                                                 yards=int(f.group(3)), to=f.group(4)))
            else:
                out["fan_out_before"] += 1
    return out


def read_observations(path):
    """The fields the verdict reads, one row per observation (the trace keeps every field)."""
    rows = []
    with open(path, encoding="utf-8") as trace:
        for line in trace:
            o = json.loads(line)
            rows.append(dict(observed_at=o.get("observed_at"), native=o.get("native", {}),
                             anchor_drop=o.get("anchor_drop"),
                             bodies=[{k: b.get(k) for k in ("slot", "guid", "alive", "x", "y", "z", "bosses", "map", "instance")}
                                     for b in o.get("bodies", []) if b.get("slot") in range(1, 11)]))
    return rows


def instance_at_drop(rows, drop_at):
    """The measured instance: the job event's id in the last observation up to the drop (the one the stimulus was sent
    on names it), else the first after it. The job reports 0 until its raid has entered, so 0 is never one."""
    if not _number(drop_at):
        return None
    seen = [(r["observed_at"], r["native"].get("event", {}).get("instance_id")) for r in rows
            if _number(r.get("observed_at"))]
    seen = [(at, i) for at, i in seen if type(i) is int and i > 0]
    before = [i for at, i in seen if at <= drop_at]
    after = [i for at, i in seen if at > drop_at]
    return before[-1] if before else after[0] if after else None


def verdict(rows, log_text, *, target, since, drop_at):
    """#628's bars. Alive: exactly one refusal for the dropped anchor (alive=1 recovered=1 onto a member), within the
    bound, no fan-out after the drop, the tank back on the floor from then on and every other member on it for the rest
    of the Lower Spire. Dead: once no tank is alive, refusals only as corpse holds (alive=0 recovered=0 target=0) for the
    run owner, the first within the bound, no fan-out and nobody moved down; what followed is recorded, not judged."""
    dead = target == ANCHOR_FALL_DEAD
    drops = [r["anchor_drop"] for r in rows if isinstance(r.get("anchor_drop"), dict)]
    drop = next((d for d in reversed(drops) if d.get("state") not in (None, "none")), drops[-1] if drops else {})
    tanks = [g for g in drop.get("tanks") or [] if type(g) is int]
    anchor = tanks[-1] if tanks else None
    guard = drop.get("guard")
    instance = instance_at_drop(rows, drop_at)
    members = sorted({b["guid"] for r in rows for b in r["bodies"] if type(b.get("guid")) is int})
    result = dict(target=target, guard=guard, drop_state=drop.get("state"), tanks=tanks, anchor=anchor,
                  killed=drop.get("killed"), self_res_suppressed=drop.get("self_res_suppressed"),
                  landed_z=drop.get("landed_z"), instance=instance, drop_at=drop_at, ok=False)
    if drop_at is None or type(instance) is not int or anchor is None:
        result["problems"] = ["the stimulus was never applied"]
        return result
    lines = dc_lines(log_text, instance, since, drop_at)
    refusals, fan_out = lines["refusals"], lines["fan_out_after"]
    first = refusals[0] if refusals else None
    lag = _epoch(first["stamp"]) - int(drop_at) if first else None
    # The Lower Spire after the drop, in the measured instance: until the leader's Marrowgar state moves, or the job
    # leaves the running stage or restarts (a restart starts a fresh instance at the entrance, whose corridor is at z
    # 27.9), or the observation ends.
    window = []
    restarts = drop.get("restarts_at_drop")
    for r in rows:
        if not _number(r.get("observed_at")) or r["observed_at"] < drop_at:
            continue
        leader = next((b for b in r["bodies"] if b.get("slot") == 1), {})
        native = r["native"]
        if ((isinstance(leader.get("bosses"), list) and leader["bosses"] and leader["bosses"][0] != 0)
                or native.get("stage") != "running" or native.get("event", {}).get("instance_id") != instance
                or (type(restarts) is int and type(native.get("restarts")) is int and native["restarts"] > restarts)):
            break
        window.append(r)
    below = [dict(at=round(r["observed_at"] - drop_at, 1), guid=b["guid"], z=b["z"]) for r in window for b in r["bodies"]
             if b.get("guid") not in tanks and b.get("alive") is True and b.get("map") == 631
             and b.get("instance") in (instance, None) and _number(b.get("z")) and b["z"] < MEMBER_FLOOR_Z]
    result.update(refusals=refusals, refusals_before=lines["refusals_before"],
                  refusals_not_under_floor=lines["refusals_not_under_floor"], refusal_lag_s=lag,
                  fan_out_after=len(fan_out),
                  fan_out_before=lines["fan_out_before"], fan_out_members=sorted({f["member"] for f in fan_out}),
                  fan_out_yards=[f["yards"] for f in fan_out], members_below_floor=below[:20],
                  lower_spire_samples=len(window))
    if not dead:
        back = [b for r in window if first and r["observed_at"] >= _epoch(first["stamp"]) + 2
                for b in r["bodies"] if b.get("guid") == anchor]
        result["tank_back_z"] = back[0].get("z") if back else None
        bars = dict(
            drop_landed=drop.get("state") == "landed" and len(tanks) == 1
            and isinstance(drop.get("landed_z"), list) and len(drop["landed_z"]) == 1
            and all(_number(z) and z < 0 for z in drop["landed_z"]),
            one_refusal=len(refusals) == 1,
            refusal_brings_the_tank_back=bool(first) and first["anchor"] == anchor and first["alive"] == 1
            and first["recovered"] == 1 and first["target"] in members and first["target"] != anchor,
            refusal_in_time=lag is not None and 0 <= lag <= REFUSAL_BOUND_S,
            no_fan_out=not fan_out,
            # Back up, alive, then on the floor while it lives (a later trash death leaves its body there too).
            tank_back_on_floor=bool(back) and back[0].get("alive") is True and all(
                _number(b.get("z")) and b["z"] >= MEMBER_FLOOR_Z for b in back if b.get("alive") is True),
            members_on_floor=not below and bool(window))
    else:
        bars = dict(
            drop_killed=drop.get("state") == "killed" and len(tanks) >= 1 and drop.get("killed") == len(tanks),
            refused=bool(refusals),
            refusals_hold_the_corpse=bool(refusals) and all(
                r["anchor"] == anchor and r["alive"] == 0 and r["recovered"] == 0 and r["target"] == 0 for r in refusals),
            refusal_in_time=lag is not None and 0 <= lag <= REFUSAL_BOUND_S,
            no_fan_out=not fan_out,
            members_on_floor=not below and bool(window))
    result["bars"] = bars
    result["problems"] = [name for name, ok in bars.items() if not ok]
    if guard is not True:
        # Before dc 0014: the baseline, which never passes. It reproduced the fall when every member the recovery
        # could move went down to the anchor.
        others = len(members) - len(tanks)
        result["baseline"] = dict(fan_out_reproduced=len(result["fan_out_members"]) >= others > 0)
        result["problems"].insert(0, "the candidate has no dc 0014 (anchor_drop.guard is not true): a baseline")
        return result
    result["ok"] = all(bars.values())
    return result


def judge(report, out, started_at):
    """Reads the run's retained observations and DungeonClear.log into report['anchor_fall']; True when it passed."""
    target = report.get("target")
    log = out / "DungeonClear.log"
    trace = out / "observations.jsonl"
    if started_at is None or not trace.is_file():
        report["anchor_fall"] = dict(target=target, ok=False, problems=["no observations or no boot"])
        return False
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    result = verdict(read_observations(trace), text, target=target, since=_stamp(started_at),
                     drop_at=report.get("anchor_drop_at"))
    elapsed = ((report.get("milestone") or {}).get("native") or {}).get("elapsed_ms")
    if target == ANCHOR_FALL and type(elapsed) is int:
        # The job's own clock at Deathwhisper's kill, as the baselines were read; not a bar.
        result["measured_s"] = round(elapsed / 1000)
        result["baseline_s"] = list(BASELINE_S)
    result["after"] = report.get("anchor_window")
    report["anchor_fall"] = result
    return result["ok"] is True


def summary(report):
    """One line for the CLI: the verdict, or what a baseline candidate showed."""
    fall = report.get("anchor_fall")
    if not isinstance(fall, dict):
        return None
    if "baseline" in fall:
        return (f"anchor fall: baseline (no dc 0014): fan-out after the drop {fall.get('fan_out_after')} lines, "
                f"reproduced {fall['baseline']['fan_out_reproduced']}")
    return f"anchor fall: {'passed' if fall.get('ok') else 'NOT passed'}" + (
        f" ({', '.join(fall['problems'])})" if fall.get("problems") else "")
