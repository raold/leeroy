"""`realm brc-control`: Blackrock Caverns' control runs (PM, 2026-12-31). A bar that wants a 0 counts for nothing until that
very counter has been above 0 once in the build (gate rule H), and good runs leave three of them at 0. So one world is
started with two settings off (SETTINGS, through `world.start`'s fixed table), and three tries in it make them rise on
purpose:

  zealots   brc-corla, seeds 91-93: nobody stands in a beam, so a zealot evolves (`zealots_evolved`)
  stall     brc-karsh, seeds 94-96: the landing stays shut, so dungeon-clear stalls above it (`stall_samples`)
  skull     brc, stopped after Rom'ogg's first pull, seeds 97-99: nobody runs from the Skullcracker (`skull_hits`)

A control run is no win, no loss and no seed of a round or a set, and no bar reads it. A try shows its counter only if its
own whole mech line has it above 0 and the logs prove that the settings were off: the line has a 0 for the plans at the
beams and at Karsh, the world's logs hold this run and no word of the steep pass, and in Rom'ogg's try no bot was told of
a plan of his either. Whatever is missing, cut, doubled or unknown shows nothing. Such a try is repeated with the next
seed, three at most, and then the PM decides. One that the machine's guard held runs again with its own seed.

Its folder is `<data>/runs/<stamp>-brc-control-<id>`, a kind of its own. `shown_by` reads one, or a folder of the rounds,
for `realm sets --judge <run> --shown-by <folder>`: it hands the judge whole lines of the same build, which can only turn
"never above 0 in this build" into shown, and names every run that gave nothing."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

from . import brc, brc_diag, brc_rounds, gates, raids, runs, sets, world
from .brc_diag import Part, Try
from .layout import LayoutError

KIND = "dojo-brc-control"
NOTICE = ("Control runs: two settings were off on purpose. No win, no loss, no seed of a round or a set, and no bar reads "
          "them; the judge takes a counter from here only where `--shown-by` names this folder.")
SETTINGS = {"Playerbots.ApplyInstanceStrategies": 0, "DungeonClear.SteepPass": 0}
PLANS = ("beam_plans", "karsh_plans")  # what the mech line counts of the strategies that the first one takes away
BOTS = ("chain_bots", "run_bots", "stuck_bots")  # and his own line, of the plans at Rom'ogg
HIS = re.compile(r"brc_romogg|_bots=")  # what no other line of Blackrock's holds, glued to other text or not
# Any piece of the landing's line, cut short or not: with the setting off there is none. No other line that dungeon-clear
# writes begins with `[DC] s`, and one that ends in its `[DC] ` may have been this one.
STEEP = re.compile(r"steep|\[DC\] ?s|\[(?:DC?\]?)? ?$")
# What stands around a run's lines: another run's, the world's start or its end.
AROUND = re.compile(rf"\binstance=\d|{gates.WORLD_READY.pattern}|{brc_diag.SHUTDOWN.pattern}")
COUNTERS = ("skull_hits", "zealots_evolved", "zealot_unbeamed_s_max", "mind_controlled", "stall_samples",
            "flicker_max_10s")  # behind the bars that want a 0 or little, as `shown_by` prints them


@dataclass(frozen=True)
class Control(Part):
    counter: str
    seeds: tuple[int, ...]


CONTROLS = (Control("zealots", "brc-corla", "corla", "Corla", "zealots_evolved", (91, 92, 93)),
            Control("stall", "brc-karsh", "karsh", "Karsh", "stall_samples", (94, 95, 96)),
            Control("skull", "brc", "romogg", "Rom'ogg", "skull_hits", (97, 98, 99)))
NAMES = tuple(part.name for part in CONTROLS)


# Reading a try


def _mech(mine) -> tuple[str, dict]:
    """A run's own mech line and its counts, or Malformed: missing, twice, a field that can't be read, or not whole."""
    counts = brc._mech(mine)
    line = next(line for line in mine if gates.raw([line], "dojo_brc_mech"))
    if not brc.whole_line(line, "dojo_brc_mech"):
        raise gates.Malformed("dojo_brc_mech: glued to other text")
    return line, counts


def _record(entry: dict) -> str | None:
    """Why a run's record can't be read, as the judge reads one, or that it is another run's."""
    record = entry["record"]
    try:
        gates.read_record(gates.Run(record=record, lines=[]))
    except gates.Malformed as error:
        return str(error)
    return ("record: no instance" if runs._instance(record) is None else
            "record: another run's" if record.get("runId") != entry["run"] else None)


def _no_result(t: Try, entry: dict) -> list[str]:
    """Why no line of a run is taken, whatever it holds."""
    if entry["record"] is None:
        return [*t.harness, *filter(None, [t.unproven, brc_diag.down(entry)])] or ["dungeon-clear kept no record of it"]
    return [*t.harness, *filter(None, [t.unproven, brc_diag.down(entry), _record(entry)])]


def _stretch(server, mine) -> list[str]:
    """All that may be a run's: what stands between its first line and its last, and around that up to another run's line,
    the world's start or its end. A line that was cut may name no instance."""
    if not mine:
        return []
    begin = server.index(mine[0])
    end = begin + len(brc_diag.span(server, mine))
    while begin and not AROUND.search(server[begin - 1]):
        begin -= 1
    while end < len(server) and not AROUND.search(server[end]):
        end += 1
    return server[begin:end]


def _damaged(stretch, mine) -> list[str]:
    """What nobody can read in a run's stretch of Server.log. Beside a whole line too, for it may say what that one
    doesn't: a line that the judge calls torn, with the fields that the rounds ask of each kind, or one of Rom'ogg's that
    isn't whole or names another instance."""
    why, mine = [gates.TORN] * gates.torn(stretch, "brc", brc.BOSSES, brc_rounds.LINES), set(mine)
    if any(HIS.search(line) and (line not in mine or not brc.romogg_lines([line])) for line in stretch):
        why.append("a dojo_brc_romogg line can't be read")
    return why


def _not_held(dc, plan: str, run: str) -> list[str]:
    """What keeps a world's DungeonClear.log from holding a run from its start to its end: its launch, the line that names
    its instance and its END stand there once, whole. The judge reads nothing of this log. A line that lost its beginning
    or its end has no time in front or a second one behind it, or is no more than the beginning of one of these three."""
    asked = {f"TESTPLAN {plan} launched": rf" {re.escape(run)} \S+ \(\d+/\d+\)",
             f"TESTRUN {run} running": r": instance \d+ with \d+ bosses/objectives", f"TESTRUN END {run}": r" result=\S+.*"}
    about = {begin: [line for line in dc if re.search(rf"{re.escape(begin)}(?![\w-])", line)] for begin in asked}
    why = ["its world's DungeonClear.log doesn't hold it from its start to its end"] * (not all(about.values()))
    stamp = brc_diag.STAMP.pattern
    if (any(len(lines) > 1 or lines and not re.fullmatch(f"{stamp} {re.escape(begin)}{asked[begin]}", lines[0])
            for begin, lines in about.items())
            or any(not brc_diag.STAMP.match(line) or len(brc_diag.STAMP.findall(line)) > 1
                   or any(begin.startswith(line[20:]) for begin in asked) for line in dc)):
        why.append("a line of its world's DungeonClear.log can't be read")
    return why


def _not_off(part: Control, entry: dict, counts: dict, stretch, server, dc) -> list[str]:
    """What keeps the logs from proving that this try ran with the settings off."""
    why = [f"{name} reads {'na' if counts[name] is None else counts[name]}" for name in PLANS if counts[name] != 0]
    why += _not_held(dc, entry["plan"], entry["run"])
    if any(STEEP.search(line) for lines in (dc, server) for line in lines):
        why.append("its world's logs tell of the steep pass")
    if part.boss == "romogg":
        told = brc.romogg_lines(stretch)
        if not told:
            why.append("no whole dojo_brc_romogg line")
        why += dict.fromkeys(f"{name} reads {'na' if row[name] is None else row[name]}"
                             for row in told for name in BOTS if row[name] != 0)
    return why


def read_try(part: Control, entry: dict, server, dc, errors) -> Try:
    """One try. `shown["control"]`: its counter, the value, and why it shows nothing whatever the value is."""
    t, _, mine = brc_diag._open_run(part, entry, server, dc)
    brc_diag._errors(t, errors)
    stretch = _stretch(server, mine)
    value, why = None, [*_no_result(t, entry), *_damaged(stretch, mine)]
    try:
        _, counts = _mech(stretch)
    except gates.Malformed as error:  # its message names fields alone
        why.append(str(error))
    else:
        if (value := counts.get(part.counter)) is None:
            why.append(f"its mech line has no {part.counter}")
        why += _not_off(part, entry, counts, stretch, server, dc)
    t.shown["control"] = dict(counter=part.counter, value=value, why=list(dict.fromkeys(why)))
    return t


def _why_not(t: Try) -> list[str]:
    """Why nothing is taken from a control run. No ruling makes one count, and one that says anything ends it."""
    return t.shown["control"]["why"] + ["a person ruled on it"] * (t.ruling is not None)


def _shows(t: Try) -> bool:
    return not _why_not(t) and t.shown["control"]["value"] > 0


# The report


def _control(part: Control, tries: list[Try], unread: str | None) -> dict:
    showed = next((t for t in tries if _shows(t)), None) if not unread else None
    spent = not set(part.seeds) - {t.seed for t in tries}
    return dict(control=part.name, label=part.label, start=part.key, counter=part.counter, seeds=list(part.seeds),
                shown=showed and dict(seed=showed.seed, value=showed.shown["control"]["value"]),
                to_the_pm=spent and showed is None,
                tries=[dict(seed=t.seed, plan=t.shown["plan"], session=t.shown["session"], instance=t.shown["instance"],
                            value=t.shown["control"]["value"], why=_why_not(t) + [unread] * bool(unread),
                            result=t.shown["dc"]["result"], reason=t.shown["dc"]["reason"], faults=brc_diag._faults(t),
                            look=t.look) for t in tries])


def _said(settings: dict) -> str:
    return ", ".join(f"{name} = {value}" for name, value in settings.items())


def text(report: dict) -> str:
    shown = [c for c in report["controls"] if c["shown"]]
    out = [f"Shown to count on this build: {len(shown)} of {len(CONTROLS)}. {report['notice']}",
           f"Its worlds were started with {_said(report['given'])}. No round, set, stimulus or reading runs so.", "",
           *brc_diag._session_text(report, Controls.label)]
    out += [f"Went on {r['at']}: {r['reason']}" for r in report["resumed"]]
    out += [f"Played before on these commits, {b['folder']}: another {', '.join(b['differs'])}. Played again {b['at']}: "
            f"{b['reason']}" for b in report["played_before"]]
    out += brc_diag._voids_text(report)
    for control in report["controls"]:
        said = (f"shown, {control['shown']['value']} in seed {control['shown']['seed']}" if control["shown"] else
                "shown by none of its three seeds, to the PM" if control["to_the_pm"] else "not shown yet")
        out += ["", f"{control['counter']} ({control['label']}, {control['start']}, "
                    f"{brc_diag._seeds(control['seeds'])}): {said}"]
        for t in control["tries"]:
            read = "no value" if t["value"] is None else t["value"]
            out.append(f"  seed {t['seed']} ({t['session']}, instance {t['instance']}, {t['result'] or 'no record'}): {read}"
                       + (f"; shows nothing: {'; '.join(t['why'])}" if t["why"] else ""))
            out += [f"  seed {t['seed']}: {said}" for said in [*t["faults"], *t["look"]]]
    return "\n".join(out) + "\n"


# The session


class Sessions(brc_diag.Sessions):
    """The diagnosis' sessions, whose world is started with SETTINGS; the session's record says so before it is."""

    def start(self) -> None:
        self.live["settings"] = dict(SETTINGS)
        sets._save(self.out, self.state)
        world.start(self.layout, log=self.log, settings=SETTINGS)


def _others(layout, out: Path, source) -> list[tuple[str, list[str]]]:
    """The other folders of control runs that launched one on these commits, each with what it differs in. What a folder
    is stands in its state.json, whatever it is called now, as with the rounds. One that looks like control runs and can't
    be read is refused: nobody knows which seeds it played."""
    found = []
    for folder in sorted((Path(layout.data) / "runs").glob("*")):
        if not folder.is_dir() or folder.resolve() == out.resolve():
            continue
        looks = "-brc-control-" in folder.name or (folder / "control-report.json").exists()
        try:
            written = (folder / "state.json").read_bytes().decode("utf-8", errors="replace")
            looks = looks or KIND in written
            state = json.loads(written)
            if state["kind"] not in (None, KIND):
                continue  # another tool's
            if state["kind"] is None or not state["source"]["revisions"]:
                raise ValueError("no kind or no commits")
            if sets._same_build(state["source"], source) and (state["runs"] or state["inflight"]):
                found.append((folder.name, [] if state["source"] == source else sets._differs(state["source"], source)))
        except (OSError, ValueError, LookupError, TypeError) as error:
            if not looks:
                continue
            raise LayoutError(f"{folder.name} can't be read ({type(error).__name__}), so nobody knows which seeds this "
                              "build has played") from error
    return found


class Controls(brc_diag.Diagnosis):
    kind, label, noun, no_part = KIND, "BRC control runs", "folder of control runs", "there is no control run"
    folder, file = "brc-control", "control-report"
    parts, one_world, sessions = CONTROLS, True, Sessions

    def begin(self, checked: sets.Checked) -> dict:
        return dict(given=dict(SETTINGS), resumed=[], played_before=[])

    def admit(self, layout, out: Path, state: dict, parts, reason: str | None, resumed: bool) -> None:
        reason, now = (reason or "").strip(), time.strftime("%Y-%m-%d %H:%M")
        if resumed:
            if sets._unexplained(out, state):
                sets._explain(out, state, reason)
            if not reason:
                raise LayoutError("one call starts one world, so the control runs go on only with --reason \"...\": why "
                                  "the last call ended, in a person's words")
            state["resumed"].append(dict(at=now, reason=reason))
            return
        others = _others(layout, out, state["source"])
        if same := [folder for folder, differs in others if not differs]:
            raise LayoutError(f"this build has control runs in {', '.join(same)}: go on there with --resume and --reason")
        if others and not reason:
            raise LayoutError("these commits have control runs: " + "; ".join(
                f"{folder}, another {', '.join(differs)}" for folder, differs in others)
                + ". Their seeds are played again only with --reason \"...\"")
        if reason and not others:
            raise LayoutError("--reason says why the control runs go on, or why seeds are played again, and this is "
                              "neither")
        state["played_before"] = [dict(folder=folder, differs=differs, at=now, reason=reason) for folder, differs in others]

    def world_lines(self, dc: list[str], since: str) -> list[str]:
        """From the world's first line on, so that a word of the steep pass in another world of the same log says
        nothing here. A line without a time belongs to the one after it as well as to the one before, and one with two
        times to both."""
        first = next((i for i, line in enumerate(dc) if any(at >= since for at in brc_diag.STAMP.findall(line))), len(dc))
        while 0 < first < len(dc) and not brc_diag.STAMP.match(dc[first - 1]):
            first -= 1
        return dc[first:]

    def read_try(self, part: Part, entry: dict, server, dc, errors) -> Try:
        return read_try(part, entry, server, dc, errors)

    def jobs(self, parts, found: brc_diag.Found, again: bool) -> list[tuple[Part, int]]:
        ahead = [(part, sorted(set(part.seeds) - {t.seed for t in found.tries[part.name]})) for part in parts
                 if found.unread or not any(map(_shows, found.tries[part.name]))]
        return [(part, seeds[0]) for part, seeds in ahead if seeds]

    def notice(self) -> dict:
        return dict(notice=NOTICE)

    def findings(self, out: Path, state: dict, found: brc_diag.Found, ended: list[str], left: list[str]) -> dict:
        return dict(given=state["given"], resumed=state["resumed"], played_before=state["played_before"],
                    controls=[_control(part, found.tries[part.name], found.unread) for part in CONTROLS])

    def unread(self, why: str | None = None) -> dict:
        return dict(given=dict(SETTINGS), resumed=[], played_before=[], controls=[])

    def text(self, report: dict) -> str:
        return text(report)


GAME = Controls()


def run(layout, only=None, resume=None, reason=None, log=print) -> dict:
    return brc_diag.run(layout, only=only, resume=resume, reason=reason, log=log, game=GAME)


def reread(out) -> dict:
    """The report again from the folder alone. Nothing starts."""
    return brc_diag.reread(out, GAME)


def not_shown(report: dict, only=None) -> list[str]:
    """The control runs asked for that have shown nothing: all of them where the folder couldn't be read."""
    shown = {control["control"] for control in report["controls"] if control["shown"]}
    return [name for name in only or NAMES if name not in shown]


# The judge's way in


def _game(folder: Path) -> brc_diag.Diagnosis:
    try:
        kind = json.loads((folder / "state.json").read_text(encoding="utf-8"))["kind"]
    except (OSError, ValueError, LookupError, TypeError) as error:
        raise LayoutError(f"--shown-by {folder.name}: it holds no readable state.json ({type(error).__name__})") from error
    if kind not in (KIND, brc_rounds.KIND):
        raise LayoutError(f"--shown-by takes a folder of control runs or of the rounds, and {folder.name} is neither")
    return GAME if kind == KIND else brc_rounds._planned(folder)


def _another(its, source) -> str | None:
    """Why a folder isn't of this build: its commits, its worldserver and its world's rows. What nobody knows is
    another."""
    if not (isinstance(its, dict) and its.get("revisions") and sets._same_build(its, source)):
        return "another build's commits"
    for name, what in (("worldserver_sha256", "worldserver"), ("rows_sha256", "rows of the world")):
        if not its.get(name) or its[name] != source.get(name):
            return f"another {what}" if its.get(name) else f"nobody knows its {what}"
    return None


def _kept(folder: Path, session: dict) -> bool:
    """Whether a session's two logs are the ones that its runner kept, by their hashes."""
    kept = session.get("native_logs") or {}
    paths = {name: folder / session["name"] / name for name in ("Server.log", "DungeonClear.log")}
    return all(path.is_file() and kept.get(name) == raids.fingerprint(path) for name, path in paths.items())


def _given(folder: Path, state: dict, game: brc_diag.Diagnosis, said: dict) -> list[str]:
    """The whole mech and Rom'ogg lines of a folder's runs that count; `said` takes each counter's highest value, with its
    seed, and what gave nothing."""
    found = brc_diag._read(folder, state, brc_diag.read_rulings(folder), game=game)
    if found.unread:
        said["nothing"].append(found.unread)
        return []
    tries = {t.shown["plan"]: t for tries in found.tries.values() for t in tries}
    kept = {session["name"]: _kept(folder, session) for session in state["sessions"]}
    given = []
    for entry in state["runs"]:
        who, t = f"{entry['set']} seed {entry['seed']}", tries.get(entry["plan"])
        if t is None:
            said["nothing"].append(f"{who}: held by the machine's guard")
            continue
        server = sets._lines(folder / entry["session"] / "Server.log")
        mine = brc_diag.own_lines(server, t.shown["instance"])
        stretch = _stretch(server, mine)
        why = _why_not(t) if game is GAME else [*_no_result(t, entry), *_damaged(stretch, mine)]
        if not kept[entry["session"]]:
            why = [*why, "its logs aren't the ones that its runner kept"]
        try:
            line, counts = _mech(stretch)
        except gates.Malformed as error:
            why = [*why, str(error)]
        if why:
            said["nothing"].append(f"{who}: {'; '.join(dict.fromkeys(why))}")
            continue
        romogg = [x for x in mine if brc.romogg_lines([x])]
        given += [line, *romogg]
        told = brc.told_apart(romogg) or {}
        for name, value in [*((name, counts.get(name) or 0) for name in COUNTERS), *told.items()]:
            if value > said["counters"].get(name, dict(value=0))["value"]:
                said["counters"][name] = dict(value=value, by=who)
    return given


def shown_by(folders, source) -> tuple[list[str], list[dict]]:
    """What folders of control runs or of the rounds show of a build's counters: the lines for the judge, and for the
    report each folder with its hashes, its counters' values and what gave nothing. A folder of another kind, or one that
    can't be read or isn't settled, is refused; one of another build gives nothing."""
    lines, told = [], []
    for folder in dict.fromkeys(Path(folder).resolve() for folder in folders):
        game = _game(folder)
        state = brc_diag._state(folder, game)
        try:
            if brc_diag.still_held(state):
                raise LayoutError(f"--shown-by {folder.name}: it isn't settled, its runner still holds it, or was killed")
            its = state["source"]
            said = dict(folder=folder.name, kind=state["kind"], counters={}, nothing=[], differs=[],
                        worldserver_sha256=its.get("worldserver_sha256") if isinstance(its, dict) else None,
                        logs={session["name"]: (session.get("native_logs") or {}).get("Server.log")
                              for session in state["sessions"]})
            if why := _another(its, source):
                said["nothing"].append(why)
            else:
                said["differs"] = sets._differs(its, source)
                lines += _given(folder, state, game, said)
        except LayoutError:
            raise
        except (OSError, ValueError, LookupError, TypeError, AttributeError, StopIteration) as error:
            raise LayoutError(f"--shown-by {folder.name}: it can't be read ({type(error).__name__})") from error
        told.append(said)
    return lines, told
