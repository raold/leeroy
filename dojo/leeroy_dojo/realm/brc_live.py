"""`realm brc-live`: the readings between Blackrock Caverns' sets and its release, on the judged build (PM, 2026-12-30).
Which seeds, which realm and what each is read for was registered before any data and is one table here:

    corla-human   seeds 61-65, the sets' realm: Corla with four bots and one character without a bot's AI, five fresh
                  groups from her later start. Three losses or more: the release waits
    like-live     seeds 66-68, `like-live`: three full runs with live's own rest settings and mod-leeroy on. Read for
                  mana and rest alone; the character in them is a bot, so they say nothing about mod-leeroy's rules
    clash         seeds 69 and 70, `like-live`: two full runs with that character as mod-leeroy's owner and the four bots
                  in its guild. Read for whether its rules and the dungeon's own get in each other's way, and nothing else

A reading is no gate. Its folder is `<data>/runs/<stamp>-brc-live-<reading>-<id>`, whose kind is neither the sets', a
stimulus's nor the rounds'. One call plays one reading, since each has a realm of its own, and no seed runs twice on a
build. A seed that the machine's guard held runs again.

The runs with a person are dungeon-clear's lab's (`dojo/lab`). It keeps a group for the next run and does not look at the
seed as it does, so the lab is stopped after every try, and a try in the instance of an older one says nothing."""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
import uuid
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from . import brc, brc_diag, gates, gear, ids, mysql, offline, presence, provision, raids, rest, sets, trace, world
from .conf import LIKE_LIVE, LIVE_KEYS
from .layout import LayoutError, read_conf
from .ra import RaError

KIND, LABEL = "dojo-brc-live", "BRC readings"
NOTICE = "These are readings, not a gate: no gate may read them."
DUNGEON = "Blackrock Caverns"
LAB = Path(__file__).resolve().parents[2] / "lab"
GUILD = "Dojo Acceptance"
CONF = "modules/mod_leeroy.conf"
POLL_S, PROOF_WAIT_S, STOP_WAIT_S = 5, 60, 60
LOGIN_TRIES = 5


@dataclass(frozen=True)
class Reading:
    name: str
    overlay: str
    seeds: tuple[int, ...]
    about: str
    scenario: str | None = None  # the lab's; without one a seed is a plan, as a set's
    limit_s: int = 0  # past it the lab is stopped: its scenario's own limit, the login and the staging
    owner: bool = False  # whether the character without a bot's AI is mod-leeroy's owner


READINGS = {r.name: r for r in (
    Reading("corla-human", "dungeon-gate-lab", (61, 62, 63, 64, 65),
            "Corla with four bots and one character without a bot's AI", "brc/corla-human", 1500),
    Reading("like-live", LIKE_LIVE, (66, 67, 68),
            "Full runs with live's settings, read for mana and rest alone: they say nothing about mod-leeroy, whose rules "
            "act in its owner's group only"),
    Reading("clash", LIKE_LIVE, (69, 70),
            "Full runs with mod-leeroy's owner in the group, read for clashes alone", "brc/full-human", 3300, True))}

WAITS, GOES_ON = "the release waits", "the release goes on, with a note on the beams for the owner"
TO_PM = "two disturbed tries, for the PM"
LOSSES = 3
SHORT_OF_MANA, MANA_HELD = "lost with too little mana", "no pull was lost with too little mana"
LOW_MANA = "Playerbots.LowMana"  # the percentage from which on the bots themselves call a member's mana low
CLASH, NO_CLASH = "places to read for a clash", "no line of a clash"
EMPTY = "empty: no proof that mod-leeroy's rules were on for all four bots"
CAME_TO = dict(kill="won", wipe="lost", reset="lost", lost="lost")

# Registered before the first run (PM, 2026-12-30). mod-leeroy adds its strategy to each bot of its owner's group: one
# line a bot is the proof that its rules were on. In a boss's pull each of ACTS is a place to read: a rule gave way, came
# back or did something of its own; and a minute in which its danger zones moved somebody or cut a cast (MOVED).
PROOF = re.compile(r"\bhazard_avoid_on guid=(\d+)(?!\S)")
ACTS = re.compile(r"\b(hazard_avoid_off|hazard_avoid_readded|hazard_exit_yield|group_rez_\w+|level_follow_\w+)\b"
                  r"(?:.*?\bguid=(\d+))?")
MOVED = re.compile(r"\b(?:exit|escape|interrupt|wake)_members=[1-9]")
RULES = re.compile(r"\b(brc_\w+) (?:.*? )?instance=(\d+)(?!\S)")  # the dungeon's own rules
PROVISIONED = re.compile(r"\bTESTRUN \S+ provisioned (\S+) \(")
ATTACHED = re.compile(r"\bLAB \S+ puppet (\S+) attached\b")
STAGED = re.compile(r"\bLAB \S+ staged .*\b(\d+) hidden\b")
QUEUED = re.compile(r"Lab batch (\S+): 1 run\(s\) of 1 scenario")


# Reading a run's lines


def corla(lines, server=()) -> dict:
    """How a try at Corla ended by her first pull's end line, and what became of her zealots. `came_to` is None where
    nobody can tell."""
    first = brc_diag._fights(lines)[0]
    pull = first if first["pull"] == 1 else dict(result=None, ms=None)
    try:
        counts = brc_diag._counters(lines, "dojo_brc_mech", ("zealots_evolved", "zealot_unbeamed_s_max"), "corla", 1)
    except gates.Malformed:
        counts = {}
    return dict(came_to=CAME_TO.get(pull["result"]), result=pull["result"], ms=pull["ms"], look=[], named=[], doubt=None,
                evolved=counts.get("zealots_evolved"), unbeamed_s=counts.get("zealot_unbeamed_s_max"))


def corla_answer(results, disturbed=0) -> str | None:
    """What the tries say of the release, or None while the open and the missing ones could still change it."""
    lost = results.count("lost")
    left = len(READINGS["corla-human"].seeds) - lost - results.count("won")
    return WAITS if lost >= LOSSES else GOES_ON if lost + left < LOSSES else None


def _healer(reading: dict) -> float | None:
    return next((m["mana"] for m in reading["members"] if m["role"] == "h" and m["hp"]), None)


def mana(lines, low: int) -> list[dict]:
    """The healer's mana in each boss pull with an end line: as it began and the lowest before the first death. `short`:
    a loss before whose first death it had fallen below `low` %; None where no line tells."""
    found = []
    for boss in brc.BOSSES:
        for end in brc_diag._ends(lines, boss):
            died = brc_diag.first_death(lines, boss, end["pull"])
            until = end["ms"] if died is None or died["ms"] is None else died["ms"]
            told = [(s["at"], left) for s in brc_diag.states(lines, boss, end["pull"])
                    if s["ms"] <= until and (left := _healer(s)) is not None]
            engage = next((left for at, left in told if at == "engage"), None)
            lowest = min((left for _, left in told), default=None)
            lost = CAME_TO.get(end["result"]) == "lost"
            short = lost and (None if lowest is None else lowest < low)
            found.append(dict(boss=boss, pull=end["pull"], result=end["result"], ms=end["ms"], engage=engage, lowest=lowest,
                              short=short, unread=None))
    return found


def _step(marks, column: int, at: int) -> int:
    """Between which two polls a log had grown past `at`."""
    return next((n for n, mark in enumerate(marks) if mark[column] > at), len(marks))


def clashes(server: bytes, bots: bytes, marks, instance: int, members: set[int], span=(0, None)) -> dict:
    """What a run's logs hold of mod-leeroy's rules: the bots without a line of proof, and each place in a boss's pull
    where they acted. Neither log has times, so `marks` holds both logs' sizes at each poll ([seconds, Server.log,
    Playerbots.log]), and `beside` counts the dungeon's own rules within a poll of it. `span` is the run's own part of
    Server.log: the next group is often the same characters, and one run's proof is none for another."""
    rules, at = [], 0
    for line in bots.splitlines(keepends=True):
        text = line.decode("utf-8", errors="replace")
        if (m := RULES.search(text)) and int(m.group(2)) == instance:
            rules.append((_step(marks, 2, at), m.group(1)))
        at += len(line)
    on, found, pull, at = set(), [], None, span[0]
    for line in server[slice(*span)].splitlines(keepends=True):
        text, step = line.decode("utf-8", errors="replace"), _step(marks, 1, at)
        at += len(line)
        if m := PROOF.search(text):
            on.add(int(m.group(1)))
        elif m := re.search(rf"\bdojo_brc_(state|end|beam) instance={instance} pull=(\d+)(?: boss=(\w+))?", text):
            if m.group(1) == "beam":
                rules.append((step, "dojo_brc_beam"))
            else:
                pull = (m.group(3), int(m.group(2))) if m.group(1) == "state" else None
        elif pull and ((m := ACTS.search(text)) or "hazards_minute" in text and MOVED.search(text)):
            found.append(dict(boss=pull[0], pull=pull[1], step=step, line=m.group(1) if m else "hazards_minute", outside=False,
                              guid=int(m.group(2)) if m and m.group(2) else None, text=text.strip()))
    for one in found:
        step = one.pop("step")
        one["beside"] = dict(Counter(name for n, name in rules if abs(n - step) <= 1))
    return dict(unproven=sorted(members - on), pulls=[], found=found)


def bosses(reading: Reading, tries: list[dict]) -> dict:
    """The bosses the tries read, those they met without a reading and those nobody met."""
    return dict(read=[], unread=[], never=[])


# The checks before the first boot


def settings(layout) -> dict[str, str]:
    """What the realm runs of the keys that `like-live` takes from live, by its own configs."""
    found = {}
    for name, keys in LIVE_KEYS.items():
        values = read_conf(layout.configs / name)
        found.update({key: values.get(key, "not set").strip('"') for key in sorted(keys)})
    return found


def low_mana(layout) -> int:
    value = read_conf(layout.configs / "modules/playerbots.conf").get(LOW_MANA, "")
    if not value.isdigit():
        raise LayoutError(f"the realm's playerbots.conf gives {LOW_MANA} no number, and the reading goes by it")
    return int(value)


def table(layout, reading: Reading) -> sets.Sets:
    """The sets' own table for a plan under the reading's overlay: its groups must have rested as the realm says."""
    if reading.overlay != LIKE_LIVE:
        return replace(sets.BRC, overlay=reading.overlay)
    live = settings(layout)
    try:
        asked = dict(restManaPct=int(live["DungeonClear.RestManaPct"]), restHealthPct=int(live["DungeonClear.RestHealthPct"]),
                     smartRest=live["DungeonClear.SmartRest"].lower() in sets.SWITCH_ON)
    except ValueError:
        raise LayoutError("the realm's rest settings are no numbers; provision it again") from None
    return replace(sets.BRC, overlay=reading.overlay, rest={**rest.GATE, **asked})


def check(layout, reading: Reading) -> sets.Checked:
    """The sets' checks (`sets.check`), but for the overlay and whether mod-leeroy is on: `sets` refuses both here."""
    if redirected := [name for name in os.environ if name in sets.LEDGERS or name.startswith("DC_LAB")]:
        raise LayoutError(f"{', '.join(redirected)} would send dungeon-clear's records elsewhere; unset it")
    if (overlay := getattr(layout, "rules_overlay", None)) != reading.overlay:
        raise LayoutError(f"{reading.name} runs under the {reading.overlay} overlay; the layout names {overlay or 'none'}")
    if why := trace.refusal(layout):
        raise LayoutError(why)
    path = layout.configs / CONF
    on = (read_conf(path) if path.is_file() else {}).get("Leeroy.Enable", "1").lower() in sets.SWITCH_ON
    if on != (reading.overlay == LIKE_LIVE):
        raise LayoutError(f"{CONF} leaves mod-leeroy {'on' if on else 'off'}, and {reading.overlay} doesn't; provision again")
    if world.running(layout):
        raise world.WorldError("the readings require a stopped dedicated dojo realm")
    if missing := [slug for slug in sets.BRC.slugs if not sets.sql_path(layout, slug).is_file()]:
        raise LayoutError(f"no --sql-out file for {', '.join(missing)} under {Path(layout.data) / 'sql'}")
    paths, layers = sets._paths(layout, sets.BRC)
    try:
        load_ids = ids.load_ids(paths, layers=layers)
    except ids.SqlOutError as error:
        raise LayoutError(str(error)) from None
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    source = raids.provenance(layout)
    if gaps := sets.missing_rows(layout, ids.by_source(paths, layers=layers)):
        raise LayoutError("the dojo world lacks rows of the BRC --sql-out files: "
                          + ", ".join(f"{k} {v}" for k, v in sorted(gaps.items())) + "; sql-load them first")
    return sets.Checked(load_ids, preflight, source, ids.fingerprints(paths + layers), sets._cap(layout))


def guids(layout, names) -> dict[str, int]:
    """The characters' numbers by name (SELECT only, on the dojo's own schema)."""
    client = mysql.Client(layout, layout.server.root_cnf)
    listed = ", ".join(mysql.sql_literal(name) for name in names)
    return {name: int(guid) for name, guid in client.query(f"SELECT name, guid FROM characters WHERE name IN ({listed});",
                                                           layout.schemas["characters"])}


def _refuse_played(layout, reading: Reading, source) -> None:
    for folder in sorted((Path(layout.data) / "runs").glob("*-brc-live-*")):
        try:
            state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
            played = state["reading"] == reading.name and sets._same_build(state["source"], source) and state["runs"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise LayoutError(f"{folder.name} can't be read ({type(error).__name__}), so nobody knows which seeds this "
                              "build has played") from error
        if played:
            raise LayoutError(f"this build has played {reading.name} in {folder.name}: go on there with --resume and "
                              "--reason")


def _resumed(out: Path, reading: Reading, checked: sets.Checked, live: dict, low: int | None, reason: str | None) -> dict:
    try:
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LayoutError(f"{out.name} can't be read ({type(error).__name__})") from error
    if (state.get("kind"), state.get("reading")) != (KIND, reading.name):
        raise LayoutError(f"{out.name} holds no {reading.name} reading")
    if (state["source"], state["sql"], state["live"], state["low_mana"]) != (checked.source, checked.sql, live, low):
        raise LayoutError(f"the build, its rows or its settings changed since {out.name} began")
    if not (reason := (reason or "").strip()):
        raise LayoutError("a reading goes on only with --reason \"...\": why the last call ended, in a person's words")
    if sets._unexplained(out, state):
        sets._explain(out, state, reason)
    if cut := state["inflight"]:  # only a try whose group was in the dungeon has spent its seed
        spent = cut.get("run") or cut.get("person")
        state["runs" if spent else "faults"].append(dict(cut, cut=True))
        state["inflight"] = None
    state["resumed"].append(dict(at=time.strftime("%Y-%m-%d %H:%M"), reason=reason))
    return state


# Playing a seed


@contextlib.contextmanager
def _lab_files(out: Path):
    """The lab's scenarios from here, never from the module's checkout, and what it writes into the run's folder."""
    files = dict(DC_LAB_DIR=LAB, DC_LAB_TRACE_DIR=out / "lab", DC_LABRUNS_FILE=out / "lab" / "labruns.jsonl",
                 DC_LAB_LIVE_FILE=out / "lab" / "live.json", DC_LAB_HEATMAP_DIR=out / "lab")
    (out / "lab").mkdir(exist_ok=True)
    os.environ.update({name: str(path) for name, path in files.items()})
    try:
        yield
    finally:
        for name in files:
            os.environ.pop(name, None)


def _size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else 0


def _tail(path: Path, at: int) -> list[str]:
    if not path.is_file():
        return []
    with path.open("rb") as f:
        f.seek(at)
        return f.read().decode("utf-8", errors="replace").splitlines()


class Player:
    """One call's tries. A try is an entry of the state from its start on, as the sets' runs are: the machine's guard
    finds it there by its plan, which is the lab's batch in a run with a person."""

    def __init__(self, layout, reading: Reading, out: Path, state: dict, sessions: sets.Sessions, log):
        self.layout, self.reading, self.out, self.state, self.sessions, self.log = layout, reading, out, state, sessions, log

    def save(self) -> None:
        sets._save(self.out, self.state)

    def ask(self, text: str) -> str:
        with world.ra(self.layout) as client:
            return (client.command(text) or "").strip()

    def start(self, seed: int, plan: str, **more) -> dict:
        self.state["inflight"] = entry = dict(set=self.reading.name, seed=seed, session=self.sessions.live["name"],
                                              plan=plan, record=None, **more)
        self.save()
        return entry

    def done(self, entry: dict) -> None:
        self.state["runs"].append(entry)
        self.state["inflight"] = None
        self.save()

    def play(self, seed: int) -> dict:
        return self.lab(seed) if self.reading.scenario else self.plan(seed)

    def plan(self, seed: int) -> dict:
        entry: dict = {}

        def started(plan):
            entry.update(self.start(seed, plan))
            self.state["inflight"] = entry

        def launched(plan, run):
            entry["run"] = run
            self.save()

        def stopping(plan):
            entry["manual"] = True

        table_ = table(self.layout, self.reading)
        spec = next(spec for spec in table_.specs if spec.name == "A")
        found = sets.run_one(lambda: world.ra(self.layout), self.layout, table_, spec, seed, self.log, on_start=started,
                             on_launch=launched, on_stop=stopping)
        entry.update(record=found["record"], gear=found["gear"], manual=found["manual"], gone=found["world_gone"])
        self.done(entry)
        if not found["world_gone"]:
            sets._drain(self.layout, entry["plan"])
        return entry

    def lab(self, seed: int) -> dict:
        logs = {name: Path(self.layout.logs) / f"{name}.log" for name in ("DungeonClear", "Server", "Playerbots")}
        begun, dc_from, server_from = time.monotonic(), _size(logs["DungeonClear"]), _size(logs["Server"])
        reply = self.ask(f".dc lab run {self.reading.scenario} seed={seed}")
        if (queued := QUEUED.search(reply)) is None:
            raise world.WorldError(f"{self.reading.name} seed {seed}: the lab started nothing: {reply}")
        entry = self.start(seed, queued.group(1), names=[], person=None, hidden=None, marks=[], manual=False,
                           span=[server_from, None])  # the run's own part of Server.log
        self.log(f"{self.reading.name} seed {seed}: batch {entry['plan']}")
        with contextlib.ExitStack() as after:
            while True:
                time.sleep(POLL_S)
                entry["marks"].append([round(time.monotonic() - begun), _size(logs["Server"]), _size(logs["Playerbots"])])
                entry["gone"], entry["record"] = not world.running(self.layout), self.record(entry["plan"])
                dc = _tail(logs["DungeonClear"], dc_from)
                entry["names"] = [m.group(1) for line in dc if (m := PROVISIONED.search(line))]
                entry["hidden"] = next((int(m.group(1)) for line in dc if (m := STAGED.search(line))), None)
                attached = next((m.group(1) for line in dc if (m := ATTACHED.search(line))), None)
                if attached and entry["person"] is None:
                    entry["person"], entry["guids"] = attached, guids(self.layout, entry["names"])
                    if self.reading.owner and not entry["gone"]:
                        after.enter_context(self.owned(entry))
                self.save()
                if entry["gone"] or entry["record"] is not None:
                    break
                if time.monotonic() - begun >= self.reading.limit_s:
                    entry["manual"] = True
                    break
                if "unowned_at" in entry and time.monotonic() >= entry["unowned_at"] and not self.proven(entry, logs):
                    entry["manual"] = True  # an hour of it would say nothing
                    break
            if not entry["gone"]:
                self.log(self.ask(".dc lab stop"))
                for _ in range(STOP_WAIT_S // POLL_S if entry["record"] is None else 0):
                    if (record := self.record(entry["plan"])) is not None:
                        entry["record"] = record
                        break
                    time.sleep(POLL_S)
                entry["gear"], entry["gear_fault"] = self.dressed(entry)
                entry["span"][1] = _size(logs["Server"])
        entry.pop("unowned_at", None)
        self.done(entry)
        return entry

    def record(self, batch: str) -> dict | None:
        for line in _tail(self.out / "lab" / "labruns.jsonl", 0):
            with contextlib.suppress(ValueError):
                if isinstance(found := json.loads(line), dict) and found.get("batchId") == batch:
                    return found
        return None

    def dressed(self, entry: dict) -> tuple[dict | None, str | None]:
        """What the group wore, read as a set's group is once it has logged out."""
        spec = next(spec for spec in sets.BRC.specs if spec.name == "A")
        record = dict(comp=[dict(guid=guid) for guid in entry.get("guids", {}).values()],
                      endedAtMs=int((entry["record"] or {}).get("endedAt") or time.time() * 1000))
        return gear.checked(self.layout, record, spec.ilvl, spec.ilvl)

    # mod-leeroy's owner and guild

    def proven(self, entry: dict, logs: dict) -> bool:
        told = {int(m.group(1)) for line in _tail(logs["Server"], entry["span"][0])
                if (m := PROOF.search(line))}
        return self.members(entry) <= told

    @staticmethod
    def members(entry: dict) -> set[int]:
        return {guid for name, guid in entry.get("guids", {}).items() if name != entry["person"]}

    @contextlib.contextmanager
    def owned(self, entry: dict):
        """The person as mod-leeroy's owner and the four bots in the synthetic guild, for this try alone. The dojo's own
        config gets back what it held, byte for byte."""
        path = self.layout.configs / CONF
        before, bots = path.read_bytes(), [name for name in entry["names"] if name != entry["person"]]
        self.state["guests"] = bots
        self.save()
        try:
            for name in bots:
                self.ask(f'guild invite {name} "{GUILD}"')
            offline._set(self.layout, CONF, {"Leeroy.HumanGuid": str(entry["guids"][entry["person"]])})
            self.ask(".reload config")
            entry["unowned_at"] = time.monotonic() + PROOF_WAIT_S
            yield
        finally:
            path.write_bytes(before)
            if world.running(self.layout):
                self.ask(".reload config")
                self.clear_guild()

    def clear_guild(self) -> None:
        """Whoever an earlier try left in the guild leaves it: also in the next world, where this one went down."""
        for name in self.state.get("guests", []):
            self.ask(f"guild uninvite {name}")
        self.state["guests"] = []
        self.save()


def _left(reading: Reading, out: Path, state: dict) -> list[int]:
    held = sets.voids(out)
    return [seed for seed in reading.seeds if seed not in {r["seed"] for r in state["runs"] if r["plan"] not in held}]


def run(layout, name: str, resume=None, reason: str | None = None, log=print) -> dict:
    reading = READINGS[name]
    checked = check(layout, reading)
    live = settings(layout) if reading.overlay == LIKE_LIVE else {}
    low = low_mana(layout) if live else None
    if resume:
        out = Path(resume)
        state = _resumed(out, reading, checked, live, low, reason)
    else:
        if reason:
            raise LayoutError("--reason says why a reading goes on, and this one begins")
        _refuse_played(layout, reading, checked.source)
        out = Path(layout.data) / "runs" / f"{time.strftime('%Y%m%d_%H%M%S')}-brc-live-{name}-{uuid.uuid4().hex[:8]}"
        out.mkdir(parents=True)
        state = dict(kind=KIND, format=1, reading=name, source=checked.source, sql=checked.sql, overlay=reading.overlay,
                     live=live, low_mana=low, sessions=[], runs=[], faults=[], inflight=None, resumed=[], guests=[])
    sets._save(out, state)
    sessions = sets.Sessions(layout, out, state, LABEL, log)
    player = Player(layout, reading, out, state, sessions, log)
    seed, ended = None, {}

    def where() -> dict:
        plan = (state["inflight"] or {}).get("plan")
        return dict(when=f"{'at' if plan else 'after'} {name} seed {seed}", set=name, seed=seed, plan=plan)

    with _lab_files(out) if reading.scenario else contextlib.nullcontext():
        try:
            while left := _left(reading, out, state):
                seed = left[0]
                if sum(v["seed"] == seed for v in sets.voids(out).values()) >= sets.VOIDS_PER_SEED:
                    raise world.WorldError(f"seed {seed}: {sets.VOIDS_PER_SEED} void attempts, for the PM")
                if sessions.live is None:
                    if why := sessions.boot():
                        ended["paused"] = why
                        break
                    player.clear_guild()
                entry = player.play(seed)
                if entry["gone"] or not world.running(layout):
                    sessions.by_itself(dict(where(), when=f"under {name} seed {seed}", plan=entry["plan"]), True)
                elif why := presence.owner_offline(layout, log, label=LABEL):
                    ended["paused"] = why
                    break
        except (world.WorldError, sets.VoidsUnread, RaError, OSError, ValueError, LayoutError, mysql.MysqlError) as error:
            ended["error"] = world.ra_error_text(error)
        finally:
            try:
                if sessions.up and not world.running(layout):
                    sessions.note_end(where())
                sessions.end(where)
            except Exception as error:  # the report is always written
                ended["shutdown_error"] = f"{type(error).__name__}: {world.ra_error_text(error)}"
            state["ended"] = ended
            sets._save(out, state)
            report = write(out)  # after Ctrl+C too
    return report


# The report


def _try(reading: Reading, out: Path, state: dict, entry: dict, older: set) -> dict:
    folder, record = out / entry["session"], entry.get("record") or {}
    found = dict(seed=entry["seed"], plan=entry["plan"], session=entry["session"], gear=entry.get("gear"), came_to=None,
                 instance=record.get("instance" if reading.scenario else "instanceId"), end=record.get("end", record.get("result")))
    why = ["the server went down or hung under it"] * bool(entry.get("gone")) + ["cut off"] * bool(entry.get("cut"))
    if reading.scenario:
        why += ["no character without a bot's AI was in the group"] * (entry.get("person") is None)
        why += [f"the lab hid {entry['hidden']} creatures"] * bool(entry.get("hidden"))
        why += list(filter(None, [entry.get("gear_fault")]))
        why += ["it was in an older try's instance"] * ((entry["session"], found["instance"]) in older)
        older.add((entry["session"], found["instance"]))
    why += ["stopped at the runner's own limit"] * bool(entry.get("manual"))
    why += ["it left no record"] * (not record and not why)
    server, bots = ((folder / log).read_bytes() if (folder / log).is_file() else b"" for log in ("Server.log", "Playerbots.log"))
    span = entry.get("span", (0, None))
    lines = brc_diag.own_lines(server[slice(*span)].decode("utf-8", errors="replace").splitlines(), found["instance"])
    try:
        if reading.owner:
            found.update(clashes(server, bots, entry.get("marks", []), found["instance"] or 0, Player.members(entry), span))
            found["proven"] = bool(entry.get("guids")) and not found["unproven"]
        elif reading.scenario:
            read = corla(lines)
            why += ["her first pull has no end line that can be read"] * (read["came_to"] is None and not why)
            found.update(read, came_to=None if why else read["came_to"])
        else:
            found["pulls"] = mana(lines, state["low_mana"])
    except gates.Malformed as error:  # its message names fields alone
        why.append(f"an unreadable line ({error})")
        found.update(dict(proven=False, found=[], unproven=[]) if reading.owner else {} if reading.scenario else dict(pulls=[]))
    return dict(found, why="; ".join(why) or None)


def _answer(reading: Reading, tries: list[dict], left: list[int]) -> str | None:
    if reading.name == "corla-human":
        return corla_answer([t["came_to"] for t in tries])
    if reading.owner:
        if places := sum(len(t["found"]) for t in tries):
            return f"{places} {CLASH}"
        return None if left else EMPTY if not all(t["proven"] for t in tries) else None if any(t["why"] for t in tries) else NO_CLASH
    pulls = [(p["short"], f"seed {t['seed']} {p['boss']} pull {p['pull']}") for t in tries for p in t["pulls"]]
    unread = ", ".join(name for short, name in pulls if short is None)
    beside = f" (not known for {unread})" if unread else ""
    if short := ", ".join(name for short, name in pulls if short):
        return f"{SHORT_OF_MANA}: {short}, so live gets the judged rest settings at the release{beside}"
    return None if left or any(t["why"] for t in tries) else MANA_HELD + beside


def write(out) -> dict:
    """The report from the folder alone; nothing starts."""
    out = Path(out)
    state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    if state.get("kind") != KIND:
        raise LayoutError(f"{out.name} holds no reading")
    reading, held, older = READINGS[state["reading"]], sets.voids(out), set()
    tries = [_try(reading, out, state, entry, older) for entry in state["runs"] if entry["plan"] not in held]
    left = _left(reading, out, state)
    report = dict(kind=KIND, format=1, notice=NOTICE, reading=reading.name, about=reading.about, dungeon=DUNGEON, out=str(out),
                  source=state["source"], overlay=state["overlay"], live=state["live"], low_mana=state["low_mana"], tries=tries, left=left,
                  answer=_answer(reading, tries, left), held=[v["seed"] for v in held.values()], resumed=state["resumed"],
                  guests=state["guests"], world_ended=state.get("world_ended", []), paused=None)
    report.update(state.get("ended", {}))
    (out / "live-report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    (out / "live-report.txt").write_text(text(report), encoding="utf-8")
    return report


def _say(value, unit="") -> str:
    return "not known" if value is None else f"{value:g}{unit}"


def _try_text(t: dict) -> list[str]:
    out = [f"{DUNGEON} seed {t['seed']} ({t['plan']}, {t['session']}, instance {_say(t['instance'])}): "
           + (t["came_to"] or f"ended by {t['end'] or 'nothing known'}") + (f"; says nothing: {t['why']}" if t["why"] else "")]
    if "evolved" in t:
        out.append(f"  Corla's first pull {_say(t['ms'] and t['ms'] / 1000, ' s')}, zealots evolved {_say(t['evolved'])}, "
                   f"longest without a beam held {_say(t['unbeamed_s'], ' s')}")
    out += [f"  {p['boss']} pull {p['pull']}: {p['result']} in {p['ms'] / 1000:.0f} s, healer's mana {_say(p['engage'], ' %')} as "
            f"it began, lowest before the first death {_say(p['lowest'], ' %')}"
            + (f", {SHORT_OF_MANA}" if p["short"] else "") for p in t.get("pulls", [])]
    if "proven" in t:
        out.append("  mod-leeroy's rules were on for all four bots" if t["proven"] else
                   f"  no proof that mod-leeroy's rules were on (without a line: {len(t['unproven'])} bots)")
        out += [f"  {f['boss']} pull {f['pull']}: {f['text']} | beside it: "
                + (", ".join(f"{k} {v}" for k, v in f["beside"].items()) or "none of the dungeon's own rules") for f in t["found"]]
    return out


def text(report: dict) -> str:
    out = [f"{report['reading']}: {report['about']}. {report['answer'] or 'No answer yet'}.", report["notice"], report["out"]]
    if report["live"]:
        out.append("Like live meant, that day: " + "; ".join(f"{k} = {v}" for k, v in report["live"].items()))
        out.append(f"A healer's mana is low below {LOW_MANA} = {report['low_mana']} %, by the realm's own config")
    out += [f"Stopped: {report[k]}" for k in ("error", "paused", "shutdown_error") if report.get(k)]
    out += [f"Went on {r['at']}: {r['reason']}" for r in report["resumed"]]
    if report["guests"]:
        out.append(f"{', '.join(report['guests'])} are still in the guild; the next world of this reading takes them out")
    if report["held"]:
        out.append(f"Held by the machine's guard, so played again: {brc_diag._seeds(report['held'])}")
    if report["left"]:
        out.append(f"Left: {brc_diag._seeds(report['left'])}")
    return "\n".join([*out, "", *(line for t in report["tries"] for line in _try_text(t))]) + "\n"
