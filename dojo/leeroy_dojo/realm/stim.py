"""The dungeon gates' in-world stimuli on a stopped dojo realm: one runner for each dungeon's table (brc_stim's
Blackrock Caverns, tott_stim's Throne of the Tides, tjs_stim's Temple of the Jade Serpent).

A dungeon's native stimulus (`dojo <key>`, in modules/mod-dojo/src/Runtime/) runs each stimulus with the human fixture
alone in a fresh normal instance of the dungeon's map, mod-leeroy off (the dungeons' scripts are registered whatever its
switch says). The table's sessions run in order, the worldserver restarted between them: a stimulus whose argument is
PREPARED goes back into the instance the session before's last stimulus left the fixture saved in. Before each boot the
live realm must read 0 players (presence.owner_offline), and each session's native logs are kept in their own directory
before the next boot overwrites them. The gates are judged from the stimuli's lines and the end line of each boss pull
in their instances (read_instances), and the report is always written. A dojo world without the dungeon's content (its
install_cata.py --sql-out files' rows) is refused before the fixture or a boot, where it would otherwise fail at the
first stimulus."""

import contextlib
import hashlib
import json
import os
import re
import time
import uuid
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from . import basis, conf, fggame, gates, ids, mysql, offline, presence, runs, trace, world
from .found_run import POLL_S, SWITCH_ON, polls
from .layout import LayoutError, read_conf
from .ra import RaError

LEEROY = "modules/mod_leeroy.conf"
STAMP = "%Y%m%d_%H%M%S"  # how a run's folder begins, by this PC's clock
DATED = re.compile(r"\d{8}_\d{6}-")  # a name that begins so
AGAIN_FILE = "again.json"  # a person's word, in a stimulus run's folder, that one more may follow (unread_twice)
CLEARED_FILE = "cleared.json"  # a person's word, in a stimulus run's folder, that its unread lines fail nothing
VOID_FILE = "guard-void.json"  # the machine's guard writes it into a run's folder before it suspends the run's world
ABORT_WAIT_S = 60
LIVE_REALM = "the live realm: "  # before its reason, where the runner's own guard stops a run over it
PREPARED = "prepared"  # a stimulus argument: the instance the session before left the fixture saved in
CARRY, CARRY_MAX = re.compile(r"[0-9]+(?:,[0-9]+)*"), 500  # the characters a native's command may well take
# What a native writes to Server.log under log_tags: once as each stimulus starts, and once on every way out of it, an
# abort and a failed cleanup too, before its status reads the end.
MARK = re.compile(r"(?:^|\s)dojo_stim_mark token=(\S+) at=(\S+)\s*$")


@dataclass(frozen=True)
class CorePin:
    """A span of the dojo realm's core source that a native stimulus copies, pinned by its digest: comments and spacing
    aside, any change to it refuses the run, so the copy is read again before it can drift from the core."""
    path: str  # under the core's root
    start: str  # the span's first text
    end: str  # the text after it, which ends it
    sha256: str  # of the span with its comments gone and its whitespace collapsed
    why: str  # what copies it, for the refusal


def normalized(code):
    code = re.sub(r"/\*.*?\*/", " ", code, flags=re.S)
    code = re.sub(r"//[^\n]*", " ", code)
    return " ".join(code.split())


def core_pin_refusal(core, pin):
    """Why the core at `core` no longer matches `pin`, or None."""
    try:
        text = (Path(core) / pin.path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return f"the dojo core has no {pin.path}; {pin.why}"
    begin = text.find(pin.start)
    end = text.find(pin.end, begin) if begin >= 0 else -1
    if end < 0:
        return f"{pin.path} no longer holds the span pinned for {pin.why}"
    digest = hashlib.sha256(normalized(text[begin:end]).encode("utf-8")).hexdigest()
    if digest != pin.sha256:
        return (f"{pin.path} changed in the span pinned for {pin.why} (sha256 {digest[:12]}, pinned "
                f"{pin.sha256[:12]}): read it again and re-pin it")
    return None


@dataclass(frozen=True)
class RowCount:
    """Rows one --sql-out file must hold exactly as many of as a native stimulus counts on, refused at prepare."""
    slug: str
    table: str
    where: tuple  # ((column, value), ...): the rows counted
    count: int
    why: str  # what counts on them, for the refusal


@dataclass(frozen=True)
class Dungeon:
    key: str  # the native command (`dojo <key>`), its status rows (`dojo-<key> `) and its tokens (`<key>-...`)
    label: str  # in messages: "the <label> stimuli"
    sessions: tuple  # each boot's stimuli, (name, arg) in order
    session_names: tuple  # each boot's directory for its native logs
    gates: tuple  # the gates the report keeps, in order
    judge: Callable  # stimulus_gates(lines by stimulus name) -> gates
    scope: str
    overlay: str  # the rules overlay that turns mod-leeroy on, which the stimuli refuse
    deadline_s: int  # one stimulus, start to cleanup proved: the native's own deadline, then the far teleport home
    core_pins: tuple = ()  # CorePin: the core spans its native stimulus copies, checked before anything else
    deadlines: tuple = ()  # ((name, arg), seconds): a stimulus with its own deadline in place of deadline_s
    slugs: tuple = ()  # install_cata.py slugs whose --sql-out files the dojo world must hold, refused at prepare
    spell_slugs: tuple = ()  # a spell layer's --sql-out files, each spell_dbc row of them held the same way
    counts: tuple = ()  # RowCount: rows of the slugs' files counted, refused at prepare
    hits: tuple | None = None  # each spell the judge or observer counts as a hit; one that does no damage of its own
    #                            in the dojo world is refused at prepare (hit_layers), and so is a table that names
    #                            none: () where nothing counts
    trace: bool = False  # the R8 capture's: runs under the engine trace's overlay, which every gate refuses
    presence_gap_s: int = 0  # > 0: each boot's presence check reads the live realm twice, this many seconds apart
    names_ends: bool = False  # the judge also takes endings_of(), and names in a verdict how a stimulus ended
    live_guards: bool = False  # the live realm read again between stimuli, fg_game's now() through each: either stops
    #                            the run, named, and the stimulus it caught is void, never judged
    log_tags: tuple = ()  # the words the judge reads lines by: a stimulus's lines are then its span of its own boot's
    #                       kept Server.log, the instance's lines among its own (log_span); () reads the native's alone
    carry: bool = False  # the prep's facts.carry, numbers between commas, follows the instance in the restart's command
    instance: gates.Instance | None = None  # what else is read of each stimulus's own instance (read_instances)


def sql_path(layout, slug: str) -> Path:
    return Path(layout.data) / "sql" / f"{slug}.sql"


def missing_rows(layout, sources) -> dict[str, int]:
    """How many of G1's entries, guids and spells (ids.by_source: each table's own) the dojo world lacks, by kind
    (SELECT only, on the dojo's own schema). Each source is counted in its own table: a creature's row never stands
    in for a gameobject's of the same guid."""
    client = mysql.Client(layout, layout.server.root_cnf)
    out: dict[str, int] = {}
    for (table, column), ids_ in sorted(sources.items()):
        wanted = sorted(ids_)
        found = 0
        for i in range(0, len(wanted), 500):
            chunk = ",".join(str(int(n)) for n in wanted[i:i + 500])
            rows = client.query(f"SELECT COUNT(*) FROM `{table}` WHERE `{column}` IN ({chunk})",
                                layout.schemas["world"])
            found += int(rows[0][0])
        if found != len(wanted):
            kind = ids.NUMBERS[(table, column)]
            out[kind] = out.get(kind, 0) + len(wanted) - found
    return out


def content_refusal(layout, d):
    """Why the dojo world lacks the dungeon's content, or None: each of its slugs' --sql-out files, readable, and every
    row they name in the dojo world; its spell layer's files, every spell_dbc row of them in the dojo world (#716 review
    r1 I1); and each RowCount's rows, exactly as many (SELECT only)."""
    folder = Path(layout.data) / "sql"
    paths = [sql_path(layout, slug) for slug in d.slugs]
    missing = [slug for slug, path in zip(d.slugs, paths) if not path.is_file()]
    if missing:
        return (f"no --sql-out file for {', '.join(missing)} under {folder}: the {d.label} stimuli "
                "need the dungeon's world content (install_cata.py --sql-out, then sql-load)")
    spell_paths = [sql_path(layout, slug) for slug in d.spell_slugs]
    missing = [slug for slug, path in zip(d.spell_slugs, spell_paths) if not path.is_file()]
    if missing:
        return (f"no spell layer file for {', '.join(missing)} under {folder}: the {d.label} stimuli need the "
                "dungeon's spell layer (its --sql-out file, then sql-load)")
    try:
        sources = ids.by_source(paths)
        spells = ids.by_source(spell_paths, tables={"spell_dbc"}) if spell_paths else {}
        counted = [(c, ids.count_rows(sql_path(layout, c.slug), c.table, dict(c.where))) for c in d.counts]
    except ids.SqlOutError as error:
        return str(error)
    for c, n in counted:
        if n != c.count:
            where = ", ".join(f"{column}={value}" for column, value in c.where)
            return (f"{c.slug}.sql holds {n} {c.table} rows with {where}, not the {c.count} {c.why}: install it "
                    "again from the overlay")
    if gaps := missing_rows(layout, sources):
        return (f"the dojo world lacks rows of the {d.label} --sql-out files: "
                + ", ".join(f"{k} {v}" for k, v in sorted(gaps.items())) + "; sql-load them first")
    if gaps := missing_rows(layout, spells):
        return (f"the dojo world lacks the {d.label} spell layer ({', '.join(d.spell_slugs)}): "
                + ", ".join(f"{k} {v}" for k, v in sorted(gaps.items())) + "; sql-load it first")
    return None


def hit_layers(layout, d) -> tuple[str | None, dict[str, str]]:
    """Why a spell that the judge or observer counts as a hit can hit nobody in the dojo world, or None, and the file
    each one's row was read from: a --sql-out file or spell layer of the dungeon, or the world's own Spell.dbc. The
    core's own spell_dbc rows lie over that one and aren't read, so a spell with such a row is refused (SELECT only)."""
    if d.hits is None:
        return (f"the {d.label} stimuli's table names no hit spells: give Dungeon.hits each spell the judge or the "
                "observer counts as a hit, or () where none does"), {}
    return read_hits(layout, d.label, d.hits, [sql_path(layout, slug) for slug in d.slugs],
                     [sql_path(layout, slug) for slug in d.spell_slugs])


def read_hits(layout, label, hits, paths, layers) -> tuple[str | None, dict[str, str]]:
    """`hit_layers` for these spells over these --sql-out files, those of `layers` read through G1's tables only: the
    sets ask it too."""
    if not hits:
        return None, {}
    try:
        read, harmless = ids.hit_spells(paths, layers, frozenset(hits), Path(layout.assets) / "dbc" / ids.SPELL_DBC)
    except ids.SqlOutError as error:
        return str(error), {}
    if harmless:
        return (f"the {label} judge or observer counts hits of spells that do no damage in the dojo world: "
                + ", ".join(f"{spell} {why}" for spell, why in harmless.items())
                + "; count the spell that does the damage"), {}
    original = sorted(spell for spell, layer in read.items() if layer == ids.SPELL_DBC)
    lacking = missing_rows(layout, {("spell_dbc", "ID"): frozenset(original)}) if original else {}
    if own := len(original) - sum(lacking.values()):
        return (f"the dojo world's spell_dbc holds {own} row{'s' * (own != 1)} for the {label} hit spells read from "
                f"{ids.SPELL_DBC} ({', '.join(map(str, original))}), which none of its --sql-out files gives: that row "
                "is what the world has"), {}
    return None, {str(spell): layer for spell, layer in sorted(read.items())}


def deadline_s(d, name, arg):
    """One stimulus's deadline, by its name and its argument in the table: its own, else the table's."""
    return dict(d.deadlines).get((name, arg), d.deadline_s)


def parse_status(reply, d):
    prefix = f"dojo-{d.key} "
    rows = [line.removeprefix(prefix) for line in reply.splitlines() if line.startswith(prefix)]
    if len(rows) != 1:
        raise world.WorldError(f"native {d.key} status missing or ambiguous")
    return json.loads(rows[0])


def await_abort(client, token, case, d):
    """After `dojo <key> abort`: the stimulus's cleanup, up to ABORT_WAIT_S. True once it is done clean."""
    deadline = time.monotonic() + ABORT_WAIT_S
    for _ in range(polls(ABORT_WAIT_S)):
        observed = parse_status(client.command(f"dojo {d.key} status"), d)
        if observed.get("token") != token:
            return False
        case["observation"] = observed
        if observed.get("state") in ("done", "cleanup_failed"):
            return observed.get("state") == "done" and observed.get("cleanup") is True
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_S)
    return False


def abort_past_deadline(client, label, token, case, d):
    client.command(f"dojo {d.key} abort")
    if not await_abort(client, token, case, d):
        raise world.WorldError(f"{label}: the stimulus ran past its deadline, and its cleanup did not end clean "
                               f"within {ABORT_WAIT_S} s")
    raise world.WorldError(f"{label}: the stimulus ran past its deadline")


def guard_voids(case, why):
    """The runner's own guard stopped this stimulus: it is void. `by_guard` says that a game or the owner was there,
    which counts as a hold by the machine's guard (PM, 2026-12-24). A guard without an answer stops it too, but then
    nobody knows whether anything disturbed it."""
    case["void"] = why
    if why in (fggame.BUSY, f"{LIVE_REALM}{presence.ONLINE}"):
        case["by_guard"] = True


def run_stimulus(client, name, arg, out, cases, log, d, seconds=None, guard=None, carry=None, began=lambda: None):
    """One `dojo <key>` stimulus to its end, within `seconds` (the table's deadline when None). A refused start, a lost
    token, a deadline or an unproved cleanup raise: the fixture is then not known to be clean for the next one. A
    failure inside the stimulus (no line) does not. `guard`, read at each of its RA polls (design §2, r1 M-4), answers
    why the run must stop: the stimulus is aborted, void. `carry` is the prep's word, after the restart's instance.
    `began` is called once the stimulus stands among the `cases`, before it is started."""
    label = name + (f"-{arg}" if arg is not None else "")
    token = f"{d.key}-{label}-{uuid.uuid4().hex[:12]}"
    case = dict(name=name, arg=arg, token=token, observation=None)
    if d.log_tags:
        case["log_lines"] = None  # unread until read_logs
    if carry is not None:
        case["carry"] = carry
    cases.append(case)
    began()
    reply = client.command(f"dojo {d.key} start {name} {token}" + "".join(f" {word}" for word in (arg, carry)
                                                                          if word is not None))
    if f"dojo {d.key}: started" not in reply:
        case["refused"] = reply.strip()
        raise world.WorldError(f"{label}: the stimulus was refused: {reply.strip()}")
    limit = d.deadline_s if seconds is None else seconds
    deadline = time.monotonic() + limit
    observed = {}
    with (out / f"{label}.jsonl").open("w", encoding="utf-8") as trace:
        for _ in range(polls(limit)):
            observed = parse_status(client.command(f"dojo {d.key} status"), d)
            trace.write(json.dumps(observed | {"observed_at": time.time()}, sort_keys=True) + "\n")
            trace.flush()
            if observed.get("token") != token:
                raise world.WorldError(f"{label}: the stimulus's token changed")
            case["observation"] = observed
            if observed.get("state") in ("done", "cleanup_failed"):
                break
            if guard is not None:
                if why := guard():
                    guard_voids(case, why)
                    client.command(f"dojo {d.key} abort")
                    await_abort(client, token, case, d)
                    raise world.WorldError(f"{label}: void, {why}")
            if time.monotonic() >= deadline:
                abort_past_deadline(client, label, token, case, d)
            time.sleep(POLL_S)
        else:
            abort_past_deadline(client, label, token, case, d)
    if observed.get("state") != "done" or observed.get("cleanup") is not True:
        raise world.WorldError(f"{label}: the stimulus's cleanup is unproved ({observed.get('failure')})")
    log(f"{d.key} {label}: {observed.get('failure') or 'done'}")
    return case


def named_ahead(layout, d):
    """The dungeon's stimulus folder that is named ahead of this PC's clock, or None. The sets take the last by its name
    (sets.stim_report), so a new run would come before it, and one that ends badly would go unseen."""
    now = time.strftime(STAMP)
    last = max((path.name for path in (layout.data / "runs").glob(f"*-{d.key}-stim-*")), default="")
    return last if last[:len(now)] > now else None


def undated(name):
    """Why no new run can come after a folder of this name, which sorts after the clock, if it begins with no date;
    None if it does. Its lines count for the build as long as it is there, so it is never to be taken away."""
    if DATED.match(name):
        return None
    return f"{name} begins with no date, so every new run would come before it by its name: give it back its old name"


def _json(path):
    """What a JSON file of an earlier run holds, or None: one that can't be read says nothing."""
    try:
        said = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return said if isinstance(said, dict) else None


def _word(path, **about):
    """Whether this file holds a person's word about just these runs, with the reason and who gave it."""
    said = _json(path) or {}
    return all(said.get(key) == value for key, value in about.items()) and all(
        isinstance(said.get(key), str) and said[key].strip() for key in ("reason", "by"))


def _fault(observed, d):
    """Why a stimulus has no reading, None if it has a line for its gate. A crash or a lost connection leaves its last
    poll, without a failure: only a native that is done has none and needs none, a prep step's."""
    if any(f"dojo_{d.key}_stim " in line for line in observed.get("lines") or []):
        return None
    state = observed.get("state")
    if observed.get("failure") or state == "done":
        return observed.get("failure") or None
    return f"cut off in {state}" if state else "cut off at its start"


def unread_twice(layout, d, source):
    """Why no run may start: the last two runs of this build that began one stimulus both ended it on a fault of its
    own, with no line for its gate (PM, 2026-12-30). A fault is no data, which a later run clears, so what the stimulus
    tests could make its setup fail until one run passes. None without such a stimulus, or once a person has let one
    more run go: an again.json in this build's newest run, whatever that one began, with both runs, the reason and who.
    The next run is then the newest, so the file lets no second one go. A build is its commits, as for a failing line
    (sets.py). A void stimulus, or a run the machine's guard held, says nothing either way. A run whose files
    are there but tell nobody its build may hide a fault, so none starts over it until a person has cleared it, as in
    the sets (cleared.json)."""
    ends, newest = {}, None
    for folder in sorted((layout.data / "runs").glob(f"*-{d.key}-stim-*"), key=lambda p: p.name, reverse=True):
        ended = _json(folder / "report.json")
        report = ended or _json(folder / "progress.json") or {}
        built = report.get("source") or {}
        if built and built != source and (not built.get("revisions")
                                          or built["revisions"] != source.get("revisions")):
            continue
        newest = newest or folder
        if (folder / VOID_FILE).exists():
            continue
        if not built:  # a folder with neither file began nothing that anyone knows of
            broken = any((folder / file).exists() for file in ("report.json", "progress.json"))
            if broken and not _word(folder / CLEARED_FILE, run=folder.name):
                return (f"{folder.name} can't be read, so nobody knows its build or what its stimuli ended on. No "
                        f"other run starts until a person has cleared it in {folder / CLEARED_FILE} (run: its name, "
                        "reason, by)")
            continue
        begun = Counter()
        for case in report.get("stimuli") or []:
            stimulus = case["name"]
            if isinstance(case.get("arg"), str):  # a number is its run's own instance, and says nothing
                stimulus += f"-{case['arg']}"
            begun[stimulus] += 1
            if begun[stimulus] > 1:  # Stonecore's second restart, into its other instance
                stimulus += f" (no. {begun[stimulus]})"
            observed = case.get("observation") or {}
            if case.get("void") or case.get("refused") or not (observed or ended):  # killed with it: nobody knows
                continue
            ends.setdefault(stimulus, []).append((folder, _fault(observed, d)))
    for stimulus, ((later, last), *before) in ends.items():
        if last and before and before[0][1]:
            earlier, first = before[0]
            if not _word(newest / AGAIN_FILE, runs=[earlier.name, later.name]):
                return (f"{stimulus} had no reading twice in a row on this build: {first} in {earlier.name}, {last} in "
                        f"{later.name}. No other run starts until a person lets one go in {newest / AGAIN_FILE} (runs: "
                        "those two in this order, reason, by)")
    return None


def save_progress(out, report):
    """What a run killed before its report leaves of it: its build, its rows and the stimuli it began, whose failing
    lines count (sets.py); of the one under way only that it began. report.json comes at the end only: the machine's
    guard takes it for the end of the run."""
    written = out / "progress.json.tmp"
    with contextlib.suppress(OSError):  # a file another process holds open costs no run
        kept_so_far = {key: report[key] for key in ("kind", "source", "rows", "stimuli")}
        written.write_text(json.dumps(kept_so_far, indent=2) + "\n", encoding="utf-8")
        with written.open("rb+") as kept:  # on the disk first, so that a power loss leaves one of the two whole
            os.fsync(kept.fileno())
        written.replace(out / "progress.json")


def label_of(case):
    return case["name"] + (f"-{case['arg']}" if case.get("arg") is not None else "")


def entered(case):
    """The instance that a stimulus's native reported, or None."""
    instance = ((case.get("observation") or {}).get("facts") or {}).get("instance")
    return instance if type(instance) is int and instance > 0 else None


def prepared_instance(case):
    """The instance a session's last stimulus left the fixture saved in. One that failed reports the instance it
    entered, but its cleanup unbound the fixture from it."""
    observed = case.get("observation") or {}
    if observed.get("failure"):
        raise world.WorldError(f"{case['name']} failed ({observed['failure']}): no instance to restart into")
    if (instance := entered(case)) is None:
        raise world.WorldError(f"{case['name']}: no instance to restart into")
    return instance


def carried(case):
    """The word a prep's facts hand to the restart, for a table that carries one."""
    word = ((case.get("observation") or {}).get("facts") or {}).get("carry")
    if type(word) is not str or len(word) > CARRY_MAX or not CARRY.fullmatch(word):
        raise world.WorldError(f"{case['name']}: no sound word to carry over the restart")
    return word


def log_span(lines, token, tags, own):
    """(one stimulus's lines in its boot's Server.log, None): those between its two marks with one of the tags, each
    of its `own` among them, in order. Else (None, why): without them nothing says the span is whole."""
    marks = [(i, m[2]) for i, m in enumerate(map(MARK.search, lines)) if m and m[1] == token]
    if [at for _, at in marks] != ["start", "end"]:
        return None, f"its marks in Server.log read {', '.join(at for _, at in marks) or 'none'}, not start, end"
    span = lines[marks[0][0] + 1:marks[1][0]]
    if any("dojo_stim_mark" in line for line in span):
        return None, "another mark stands between its two in Server.log"
    tag = re.compile(rf"(?:^|\s)(?:{'|'.join(map(re.escape, tags))})(?:\s|$)")
    kept = [line for line in span if tag.search(line)]
    rest = iter(kept)
    if not all(any(f" {line}".endswith(f" {said}") for line in rest) for said in own):
        return None, "Server.log lacks a line it reported"
    return kept, None


def unjudged(case):
    """What a person reads of a stimulus whose log can't be used: why, and the lines its native reported."""
    why = f"void: {case['void']}" if case.get("void") else "never read"
    said = " | ".join((case.get("observation") or {}).get("lines") or [])
    return f"{case['token']} {why}; it reported: {said or 'no line'}"


def read_logs(out, begun, cases, tags):
    """Each stimulus's lines from its own boot's kept Server.log, begun being each boot's directory and the number of
    stimuli before it. One whose span can't be read is void; one void already or refused has none. Answers each void
    with its reason and the lines its native reported: they aren't judged, for some of their fields may rest on the
    log's, so a person reads them."""
    voids = []
    ends = [first for _, first in begun[1:]] + [len(cases)]
    for (session, first), end in zip(begun, ends):
        path = out / session / "Server.log"
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
        for case in cases[first:end]:
            if case.get("void") or case.get("refused"):
                continue
            own = (case.get("observation") or {}).get("lines") or []
            kept, why = log_span(lines, case["token"], tags, own)
            case.update({"void": why} if why else {"log_lines": kept})
            if why:
                voids.append(unjudged(case))
    return voids


def read_instances(out, begun, cases, own):
    """What each stimulus's own instance wrote into its boot's kept Server.log, by the stimulus's token. `pulls`: the
    instance's first line, which says that its log was read, and each line that ends a boss pull. `shows`: the lines that
    show a count above 0 (gate rule H), each only where it shows more than those before it. Or `unread`: why it can't be
    read, which is no error of the run: the judge says what goes without data then. A void stimulus, or one refused at
    its start, has nothing here."""
    read = {}
    ends = [first for _, first in begun[1:]] + [len(cases)]
    for (session, first), end in zip(begun, ends):
        why, found = None, []
        try:
            log = (out / session / "Server.log").read_text(encoding="utf-8", errors="replace")
            found = runs.spans(log.splitlines(), own.tags)
        except OSError as error:
            why = f"{session}/Server.log can't be read ({type(error).__name__})"
        named = Counter(map(entered, cases[first:end]))
        for case in cases[first:end]:
            if not case.get("void") and not case.get("refused"):
                read[case["token"]] = dict(unread=why) if why else _of_instance(found, entered(case), named, own)
    return read


def _of_instance(found, instance, named, own):
    mine = [span for span in found if span.instance == instance]
    if instance is None:
        return dict(unread="its native reported no instance")
    if named[instance] > 1:
        return dict(unread=f"instance {instance} is {named[instance]} stimuli's of this boot")
    if len(mine) != 1 or mine[0].broken:
        return dict(unread="; ".join(span.broken or f"instance {instance}: a span" for span in mine)
                    or f"instance {instance}: no span")
    lines, shows, most = mine[0].lines, [], {}
    for line in lines:
        shown = own.shows(line)
        if any(value > most.get(name, 0) for name, value in shown.items()):
            shows.append(line)
            most |= {name: max(value, most.get(name, 0)) for name, value in shown.items()}
    return dict(pulls=[lines[0], *(line for line in lines[1:] if own.end and own.end in line)], shows=shows)


def stimuli_of(cases, instances=None):
    """Each stimulus's lines by name, as the judge reads them, and behind them its instance's pulls (read_instances).
    One whose log is still to be read has none yet: its native's own lines alone would read as if the instance had
    written nothing."""
    out = {}
    for c in cases:
        if c.get("void") or c.get("log_lines", ()) is None:
            continue
        lines = c["log_lines"] if "log_lines" in c else (c.get("observation") or {}).get("lines") or []
        its = (instances or {}).get(c.get("token")) or {}
        out.setdefault(c["name"], []).extend([*lines, *its.get("pulls", ())])
    return out


def endings_of(cases):
    """How each stimulus that failed ended, by its name and argument."""
    return {label_of(c): c["observation"]["failure"] for c in cases if (c.get("observation") or {}).get("failure")}


def passed(report, d):
    cases = report["stimuli"]
    clean = len(cases) == sum(len(s) for s in d.sessions) and all(
        (c.get("observation") or {}).get("cleanup") is True and not (c.get("observation") or {}).get("failure")
        and not c.get("void") for c in cases)
    return (clean and [g["name"] for g in report["gates"]] == list(d.gates)
            and all(g["verdict"] == "pass" for g in report["gates"]) and report["stopped"]
            and not any(k in report for k in ("error", "verdict_error", "logs_error", "shutdown_error")))


def leeroy_refusal(layout, d):
    """Why mod-leeroy may be on: the stimuli run the human fixture alone, with none of mod-leeroy's own rules."""
    if getattr(layout, "rules_overlay", None) == d.overlay:
        return f"the {d.overlay} overlay turns mod-leeroy on; the {d.label} stimuli run without it"
    path = layout.configs / LEEROY
    settings = read_conf(path) if path.is_file() else {}
    if settings.get("Leeroy.Enable", "1").lower() in SWITCH_ON:
        return f"{LEEROY} leaves mod-leeroy on; the {d.label} stimuli run with Leeroy.Enable = 0"
    return None


def owner_offline(layout, log, d):
    """Each boot of the dojo's realm waits for a live realm with nobody on it, as the A/B wrappers' do: read twice,
    presence_gap_s apart, when the table sets it."""
    for read in range(2 if d.presence_gap_s else 1):
        if read:
            log(f"{d.label} stimuli: the live realm is read again in {d.presence_gap_s} s")
            time.sleep(d.presence_gap_s)
        if stopped := presence.owner_offline(layout, log, label=f"{d.label} stimuli"):
            raise world.WorldError(f"the live realm stops the {d.label} stimuli before a boot: {stopped}")


def presence_again(layout, log, d):
    """Right before a guarded boot, after world.start's fg_game hold (up to its FG_GAME_CAP_S): the live realm read once
    more, so no boot follows a reading hours old (r1 M-4)."""
    if stopped := presence.owner_offline(layout, log, label=f"{d.label} stimuli"):
        raise world.WorldError(f"the live realm stops the {d.label} stimuli before a boot: {stopped}")


def fg_game_busy():
    """Why fg_game stops a guarded run now, or None."""
    return fggame.now(fggame.script_path())


def guards_stop(layout, log, d):
    """Between two guarded stimuli: why the run stops, fg_game first, then the live realm read again; or None."""
    if why := fg_game_busy():
        return why
    if stopped := presence.owner_offline(layout, log, label=f"{d.label} stimuli"):
        return f"{LIVE_REALM}{stopped}"
    return None


def run(layout, d, log=print):
    if d.trace and d.gates:
        raise LayoutError(f"the {d.label} run carries both the engine trace and a gate: a traced run is never a gate")
    why = leeroy_refusal(layout, d)
    if why:
        raise LayoutError(why)
    if not d.trace and (why := trace.refusal(layout)):
        raise LayoutError(why)
    for pin in d.core_pins:
        if why := core_pin_refusal(layout.roots["core"], pin):
            raise LayoutError(why)
    if world.running(layout):
        raise world.WorldError(f"the {d.label} stimuli require a stopped dedicated dojo realm{world.given_text(layout)}")
    configured = json.loads((Path(layout.roots["build"]) / "dojo-configure.json").read_text(encoding="utf-8"))
    if not configured.get("offline_acceptance"):
        raise LayoutError(f"the {d.label} stimuli require the OfflineAcceptance build (its human fixture)")
    if ahead := named_ahead(layout, d):
        if why := undated(ahead):
            raise LayoutError(f"{why}; no {d.label} stimuli start before that")
        raise LayoutError(f"{ahead} is named ahead of this PC's clock ({time.strftime(STAMP)}), so the sets would not "
                          f"see a new run as the last: check the clock; the {d.label} stimuli start once it has passed "
                          "that name")
    owner_offline(layout, log, d)
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    if why := content_refusal(layout, d):
        raise LayoutError(why)
    why, hits = hit_layers(layout, d)
    if why:
        raise LayoutError(why)
    source, rows = basis.read(layout)
    if why := unread_twice(layout, d, source):
        raise LayoutError(why)
    merges = basis.merges(source["revisions"]["source"], source["judge"])
    for said in basis.to_read(merges):
        log(f"{d.label} stimuli: {said}")
    offline._fixture_accounts(layout, log)
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + f"-{d.key}-stim-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, exist_ok=False)
    report = dict(kind=f"dojo-{d.key}-stim", format=1, ok=False, source=source, rows=rows, merges=merges,
                  preflight=preflight,
                  overlay=getattr(layout, "rules_overlay", None), out=str(out), stimuli=[], gates=[], stopped=False,
                  native_logs={}, scope=d.scope, hits=hits)
    save_progress(out, report)
    booted = []  # (session, boot time) of each boot whose native logs are not kept yet
    begun = []  # (session, the stimuli before it) of every boot

    def boot(session):
        booted.append((session, time.time()))
        begun.append((session, len(report["stimuli"])))
        if d.live_guards:
            world.start(layout, log=log, trace_ok=d.trace, ready=lambda: presence_again(layout, log, d))
        else:
            world.start(layout, log=log, trace_ok=d.trace)

    def keep_logs():
        # A worldserver rewrites Server.log when it boots: each session's logs go to their own directory first.
        while booted:
            session, started_at = booted.pop(0)
            (out / session).mkdir(exist_ok=True)
            report["native_logs"][session] = offline.retain_runtime_logs(layout, out / session, started_at)

    try:
        prepared, report["fixture_checkpoint_sha256"] = offline.prepare_fixture(layout, log, trace_ok=d.trace)
        report["fixture"] = prepared
        case = None
        for index, (session, stimuli) in enumerate(zip(d.session_names, d.sessions)):
            instance = carry = None
            if index:
                if any(arg == PREPARED for _, arg in stimuli):
                    instance = prepared_instance(case)
                    carry = carried(case) if d.carry else None
                world.stop(layout, log=log)
                keep_logs()
            basis.hold(layout, rows)
            if index:
                owner_offline(layout, log, d)
            boot(session)
            with world.ra(layout) as client:
                for name, arg in stimuli:
                    case = run_stimulus(client, name, instance if arg == PREPARED else arg, out, report["stimuli"],
                                        log, d, deadline_s(d, name, arg), guard=fg_game_busy if d.live_guards else None,
                                        carry=carry if arg == PREPARED else None,
                                        began=lambda: save_progress(out, report))
                    save_progress(out, report)  # before the guard, which may wait long for the live realm
                    if d.live_guards and (why := guards_stop(layout, log, d)):
                        guard_voids(case, why)
                        raise world.WorldError(f"{label_of(case)}: void, {why}")
    except (world.WorldError, RaError, OSError, ValueError, LayoutError, mysql.MysqlError, conf.ConfError) as error:
        report["error"] = str(error)
    finally:
        save_progress(out, report)  # with the stimulus that ended the run, before the world takes its time to stop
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
            voids = []
            if d.log_tags:
                try:
                    voids = read_logs(out, begun, report["stimuli"], d.log_tags)
                except Exception as error:  # the lines the natives reported are all there is of these
                    voids = [f"{type(error).__name__}: {error}",
                             *(unjudged(c) for c in report["stimuli"] if c.get("log_lines", ()) is None)]
            if voids:
                report["logs_error"] = "; ".join([*filter(None, [report.get("logs_error")]), *voids])
                log(report["logs_error"])
            if d.instance:
                try:
                    report["instances"] = read_instances(out, begun, report["stimuli"], d.instance)
                except Exception as error:  # it costs the gates that read them, never the receipt
                    report["instances"] = {c["token"]: dict(unread=f"{type(error).__name__}: {error}")
                                           for c in report["stimuli"]}
                for case in report["stimuli"]:
                    if why := report["instances"].get(case["token"], {}).get("unread"):
                        log(f"{d.label} stimuli: {label_of(case)}'s instance is not read: {why}")
            ends = (endings_of(report["stimuli"]),) if d.names_ends else ()
            judged = d.judge(stimuli_of(report["stimuli"], report.get("instances")), *ends)
            report["gates"] = [asdict(g) for g in judged if g.name in d.gates]
        except Exception as error:  # a malformed observation must never cost the receipt
            report["verdict_error"] = f"{type(error).__name__}: {error}"
        report["ok"] = passed(report, d)
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
