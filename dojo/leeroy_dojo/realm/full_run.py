"""`realm full-run --dungeon KEY --seed N`: one run of a dungeon from its entrance to its end, for a person to read (PM,
2026-12-31). It is no gate: it says which bosses fell and when, who died and what the group was fighting then, how long
the run took and where it stopped. Who killed them isn't in dungeon-clear's record.

One reader may count it, for the dungeons in COUNTED alone (PM, 2027-01-01): the release check, as one of the three
clears of the owner's shorter rule. That takes both: every boss died, and `cleared`, which says that dungeon-clear
itself calls the run a success and that its group is known not to have started again at the entrance. No set and no gate
of a set reads it.

The run is a set's one-run plan (`sets.run_one`), at the level and gear of the dungeon's set A, behind the sets' own
checks and in a world of its own. Unlike a set it asks for no stimuli, refuses no party and forces no story: the
instance chooses, as it does on live. It is one plan, never tried again by itself.

A seed below FIRST_SEED belongs to a registered plan and is refused, so that a typed number can't use one up.

A lost run is a result. There is none, and the report's `ok` is false, when the owner is in the game, the plan launched
no run or its group never stood ready, the world ended by itself or did not stop, the machine's guard held the run, the
group wore or rested otherwise than asked, Ctrl+C ended it, or dungeon-clear's record can't be read whole. A record of a
run that was played is read all the same, and the headline says first that it is no result.

The folder is `<data>/runs/<stamp>-<key>-full-<id>`, with report.txt, report.json, state.json in the sets' form (the
guard reads it) and the session's native logs. Its name and kind are neither the sets' nor a stimulus's, so none takes
the run for one of its own."""

from __future__ import annotations

import dataclasses
import time
import uuid
from pathlib import Path

from . import gates, gear, mysql, sets, world
from .layout import LayoutError
from .ra import RaError

FIRST_SEED = 101
NOTICE = "This is one full run for a person to read, not a gate: no gate may read it."
COUNTED = ("tjs", "sc", "tott")  # the owner's shorter rule (2027-01-01) asks three clears of these
COUNTS = ("This is one full run for a person to read, not a gate. Cleared without a regroup, it counts as one of the "
          "three clears of the owner's shorter rule, and nowhere else: no set and no gate of a set may read it.")
ERRORS = ("error", "shutdown_error")
NO_TANK = dict(map=0, x=0, y=0, z=0)  # dungeon-clear found none at the end


def read(record: dict) -> dict:
    """What dungeon-clear's record says of the run. A field that is missing, or isn't what the record always holds
    there, raises: half a record is no result."""
    def take(key, kind, of=record):
        if type(value := of.get(key)) is not kind:
            raise ValueError(f"{key} is no {kind.__name__}")
        return value

    party = {member["name"]: f"{member['class']} {member['role']}" for member in take("comp", list)}
    # A boss the roster doesn't know has no entry, like an objective, which alone comes "via" an anchor.
    beaten = {boss["name"]: take("t", int, boss) for boss in take("bossTimeline", list) if boss["via"] != "anchor"}
    roster, steps, spot = take("bossRoster", list), take("statusTimeline", list), take("finalTankPos", dict)
    try:
        regrouped = [second for second, _ in gates.regroups(gates.Run(record=record, lines=[]))]
    except gates.Malformed:
        regrouped = None  # nobody can tell, so it is no clear either (PM, 2027-01-01)
    return dict(cleared=take("result", str) == "success" and regrouped == [], result=record["result"],
                regrouped=regrouped,
                why=take("failReason", str) or take("disableReason", str), seconds=take("durationS", int),
                bosses=[dict(name=name, at=beaten.get(name)) for name in dict.fromkeys([*roster, *beaten])],
                steps=[take("bossesKilled", int), take("bossesTotal", int)],
                deaths=[dict(at=take("t", int, death), who=party[death["name"]], fighting=death["opponent"])
                        for death in take("deaths", list)],
                last=steps[-1]["detail"] if steps else "", stall=take("stallAtEnd", str),
                tank=None if spot == NO_TANK else dict(map=spot["map"],
                                                       **{axis: round(spot[axis], 1) for axis in "xyz"}))


def run(layout, table: sets.Sets, seed: int, log=print) -> dict:
    if seed < FIRST_SEED:
        raise LayoutError(f"seeds below {FIRST_SEED} belong to registered plans; take {FIRST_SEED} or higher")
    table = dataclasses.replace(table, variants=None, party=None)
    spec, label = table.specs[0], f"{table.label} full run"
    checked = sets.check(layout, table)
    kind = f"dojo-{table.key}-full"
    out = Path(layout.data) / "runs" / f"{time.strftime('%Y%m%d_%H%M%S')}-{table.key}-full-{uuid.uuid4().hex[:8]}"
    out.mkdir(parents=True, exist_ok=False)
    state = dict(kind=kind, format=1, source=checked.source, sql=checked.sql, cap=checked.cap, rows=checked.rows,
                 overlay=layout.rules_overlay, quality=gear.QUALITY, settings=dict(table.rest), sessions=[], runs=[],
                 faults=[], inflight=None)
    sets._save(out, state)
    report = dict(kind=kind, format=1, ok=False, out=str(out), dungeon=table.key, label=table.label, seed=seed,
                  level=spec.level, ilvl=spec.ilvl, source=checked.source, overlay=layout.rules_overlay, paused=None,
                  manual=False, void=None, run=None)
    sessions = sets.Sessions(layout, out, state, label, log)
    entry: dict = {}

    def started(plan):
        entry.update(set=spec.name, seed=seed, session=sessions.live["name"], plan=plan)
        state["inflight"] = dict(entry)
        sets._save(out, state)

    def launched(plan, its_run):
        entry.update(run=its_run, record=None, manual=False, crashed=False, pending=True)
        state.update(inflight=None, runs=[entry])
        sets._save(out, state)

    def stopping(plan):
        entry["manual"] = True
        sets._save(out, state)

    def say(key, why):
        report[key] = f"{report[key]}; {why}" if report.get(key) else why

    def where() -> dict:
        return dict(when=f"under seed {seed}", set=spec.name, seed=seed, plan=entry.get("plan"))

    try:
        report["paused"] = sessions.boot()
        if not report["paused"]:
            sets.run_one(lambda: world.ra(layout), layout, table, spec, seed, log, on_start=started,
                         on_launch=launched, on_stop=stopping)
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError) as error:
        say("error", world.ra_error_text(error))
    except KeyboardInterrupt:  # perhaps after the record came and before anyone looked at what the group wore
        say("error", "cut off by Ctrl+C")
        raise
    finally:
        try:
            if sessions.up and not world.running(layout):  # the runner did not stop it
                say("error", sets._ended_text(sessions.note_end(where())))
            sessions.end(where)
        except Exception as error:  # the report is always written
            say("shutdown_error", f"{type(error).__name__}: {world.ra_error_text(error)}")
        if cut := state["inflight"]:  # the runner may have been cut off before it read of the launch
            logs = (*sets._dc_log(layout), out / cut["session"] / "DungeonClear.log")
            if its_run := sets.plan_events(logs, cut["plan"])[0]:
                launched(cut["plan"], its_run)
        if state["runs"]:
            entry.pop("pending")
            report["manual"] = entry["manual"]
            try:
                entry["record"] = sets.find_record(layout, entry["plan"])
            except OSError as error:
                say("error", f"dungeon-clear's records can't be read ({error})")
            else:
                if entry["record"] is None:
                    entry["crashed"] = True
                    say("error", "dungeon-clear wrote no record of the run")
        elif not report["paused"]:
            if report.get("error") in (None, "cut off by Ctrl+C"):
                say("error", "no run launched")
            if state["inflight"]:
                state["faults"].append(dict(entry, why=report["error"]))
                state["inflight"] = None
        sets._save(out, state)
        try:
            if held := sets.voids(out).get(entry.get("plan")):
                report["void"] = held["void"]
        except sets.VoidsUnread as error:
            say("error", str(error))
        if failed := sets.setup_failure(entry.get("record")):
            say("error", f"its group never stood ready ({failed['setupStage']}: {failed['failReason']})")
        elif entry.get("record"):
            try:
                report["run"] = read(entry["record"])
            except (KeyError, TypeError, ValueError) as error:
                say("error", f"its record can't be read ({type(error).__name__}: {error})")
        report["ok"] = bool(report["run"]) and not report["void"] and not any(report.get(key) for key in ERRORS)
        (out / "report.txt").write_text(text(report), encoding="utf-8")
        sets._write_report(out, report)
    return report


def _clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02}"


def text(report: dict) -> str:
    found, says = report["run"], []
    faults = ", ".join(name.replace("_", " ") for name in ("void", *ERRORS) if report.get(name))
    if found is None:
        state = "NOT played" if report["paused"] else "no result"
    else:
        again = "not known" if found["regrouped"] is None else ", ".join(map(_clock, found["regrouped"]))
        fell = f"{sum(boss['at'] is not None for boss in found['bosses'])} of {len(found['bosses'])} bosses"
        if found["result"] == "success" and again:
            what = "it is not known whether the group regrouped" if found["regrouped"] is None else (
                f"the group regrouped at {again}")
            state = f"{fell} dead, but {what}, so it does NOT count as a clear, {_clock(found['seconds'])}"
        else:
            state = f"{'cleared' if found['cleared'] else 'NOT cleared'}, {fell}, {_clock(found['seconds'])}"
        if faults:  # the headline is what people pass on
            state = f"no result ({faults}), the record says: {state}"
    if report["paused"]:
        says.append(f"paused: {report['paused']}")
    if report["void"]:
        says.append(f"void: held by the machine's guard ({report['void']})")
    says += [f"{key}: {report[key]}" for key in ERRORS if report.get(key)]
    if report["manual"]:
        says.append(f"stopped by the runner after {sets.HARD_CAP_S // 60} minutes")
    if found is not None:
        tank = found["tank"]
        says += [f"{boss['name']}: {'not beaten' if boss['at'] is None else _clock(boss['at'])}"
                 for boss in found["bosses"]]
        if again:
            says.append(f"regrouped: {'at ' * bool(found['regrouped'])}{again}")
        says += [f"steps: {found['steps'][0]} of {found['steps'][1]}",
                 "ended: " + ", ".join(filter(None, (found["result"], found["why"], found["stall"]))),
                 f"last: {found['last'] or 'nothing noted'}",
                 f"tank: map {tank['map']}, {tank['x']} {tank['y']} {tank['z']}" if tank else "tank: not found",
                 f"deaths: {len(found['deaths'])}"]
        says += [f"  {_clock(death['at'])} {death['who']}"
                 + (f", while fighting {death['fighting']}" if death["fighting"] else "") for death in found["deaths"]]
    head = (f"{report['label']} full run, seed {report['seed']}, level {report['level']}, item level {report['ilvl']}: "
            f"{state} ({report['out']})")
    notice = COUNTS if report["dungeon"] in COUNTED else NOTICE
    return "\n".join([notice, head, *(f"     {line}" for line in says)]) + "\n"
