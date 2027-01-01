"""`realm beside`: the running-world cases for a dead bot raised beside its owner (Leeroy.GroupRez.RaiseBesideOwner,
mod-leeroy), which AGENTS.md asks for before that merges.

    5    switch off: a dead bot that is told `release` never stands alive in the dungeon again, for 12 minutes
    1a   the only one who can raise is dead: one raise after 60 to 75 s, beside the owner, at about half health
    1b   the same with the switch off: no raise in 5 minutes
    2    1a while Rom'ogg fights: none before the fight is over
    3    a shaman with a ready ankh: up by its own, and no raise
    4    all five dead, the owner releases and walks back in: four raises, one a second, and nobody is left outside

The rule was written before any run. Every case is played twice, in this order, each in a world of its own: the fixed
synthetic guild and a character that the core logs in like a player (mod-dojo's DojoBeside.cpp), all at level 80 in
Blackrock Caverns. Nothing here is a dungeon's gate. An unknown run is played once more; unknown again goes to the PM.
A fail of any run counts, also one before a crash or beside a torn line. A case 5 that doesn't pass ends it all: the
argument against a release rests on it."""

import json
import re
import shutil
import time
import uuid
from itertools import takewhile
from pathlib import Path

from . import lent, mysql, offline, raids, world
from .layout import LayoutError, read_conf
from .ra import RaError

KIND, CONF = "dojo-beside", "modules/mod_leeroy.conf"
CASES = ("5", "1a", "1b", "2", "3", "4")
WORDS = {"5": "told", "1a": "beside", "1b": "off", "2": "boss", "3": "ankh", "4": "wipe"}
SWITCH = "Leeroy.GroupRez.RaiseBesideOwner"
SWITCHED_OFF = ("5", "1b")
TIMES = 2
BLACKROCK = 645
SOONEST_MS, LATEST_MS, ANKH_MS = 60_000, 75_000, 180_000
APART_MS = 900  # the rule's second, less one world tick
NEAR_YD, LEVEL_YD, HEALTH = 10.0, 3.0, (45, 60)
FAR_YD = 30  # case 2's body from the owner, or the raise beside them would show nothing
WATCHED_MS = {"5": 720_000, "3": ANKH_MS} | dict.fromkeys(("1a", "1b", "2", "4"), 300_000)  # from `met` to the end
TICK_MS = 1000  # a longer one: somebody held the world, and its clock says nothing
WAIT_S = 1500  # past every case's own limit
RAISE = "group_rez_beside_owner"
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
OURS = re.compile(r"(?:dojo_beside|group_rez_be)(?:(?!dojo_beside|group_rez_be).)*")  # two may have run into each other
FORMS = [re.compile(form + (r" end$" if form.startswith("dojo") else r"$")) for form in (  # the driver ends its own
    r"dojo_beside struck guid=\d+ dead=[01] self_res=\d+", r"dojo_beside told guid=\d+",
    r"dojo_beside (?:met|broken) ms=\d+", r"dojo_beside up guid=\d+ ms=\d+ map=\d+ ghost=[01]",
    r"dojo_beside (?:down|released|moved) guid=\d+ ms=\d+ map=\d+",
    r"dojo_beside stands guid=\d+ ms=\d+ map=\d+ dist=\d+\.\d\d above=-?\d+\.\d\d hp=\d+ mp=\d+",
    r"dojo_beside last guid=\d+ ms=\d+ alive=[01] map=\d+", r"dojo_beside fight on",
    r"dojo_beside fight off ms=\d+ body=\d+",
    r"dojo_beside owner released map=\d+", r"dojo_beside owner back map=\d+ hp=\d+",
    r"group_rez_beside_owner guid=\d+ body_map=\d+ quiet_ms=\d+ ghost=[01] there=[01]",
    r"group_rez_beside_refused guid=\d+ reason=\w+")]


class Unknown(Exception):
    """The setup didn't come about, or the run can't be read."""


class Failed(Exception):
    pass


def own_lines(log, token: str) -> tuple[list[str] | None, bool]:
    """This run's lines of the two families in the log's order, and whether the run's end is there. What was said before
    a log broke off still counts. None: it has no start."""
    ours = None
    for line in log:
        if re.search(rf"\bdojo_beside start token={re.escape(token)} ", line):
            ours = []
        elif ours is not None and re.search(r"\bdojo_beside done\b", line):
            return ours, bool(re.search(rf"\bdojo_beside done token={re.escape(token)} end$", line.rstrip()))
        elif ours is not None:
            ours += [found.strip() for found in OURS.findall(line)]
    return ours, False


def _read(line: str) -> dict:
    """A line's name and values. A torn one as far as it goes: a number that was cut is another one, never the map's."""
    whole = any(form.match(line) for form in FORMS)
    words = line.removesuffix(" end").split()
    name = " ".join(takewhile(lambda word: "=" not in word, words)).removeprefix("dojo_beside ")
    said = dict(what=name, torn=not whole)
    for key, value in (word.split("=", 1) for word in words if "=" in word):
        if NUMBER.fullmatch(value):
            said[key] = float(value) if "." in value else int(value)
        elif whole:
            said[key] = value
        else:
            break  # damaged from here on: what follows may be another line's
    return said


def _need(there, why: str):
    if not there:
        raise Unknown(why)
    return there


def _fail(wrong, why: str) -> None:
    if wrong:
        raise Failed(why)


def _stands(said: list[dict], up: dict) -> None:
    """Beside the owner, at about half health, in the first reading after it was up."""
    at = next((s for s in said if s["what"] == "stands" and s["guid"] == up["guid"] and s["ms"] >= up["ms"]), None)
    _fail(not at, f"{up['guid']} was up and never stood anywhere")
    _beside(at)


def _beside(at: dict) -> None:
    _fail(at["map"] != BLACKROCK or at["dist"] > NEAR_YD or abs(at["above"]) > LEVEL_YD,
          f"{at['guid']} stood on map {at['map']}, {at['dist']} yd from the owner and {at['above']} yd above")
    _fail(not HEALTH[0] <= at["hp"] <= HEALTH[1], f"{at['guid']} stood at {at['hp']} % health")


def _one_raise(said: list[dict], who: int, met: int) -> None:
    """Case 1a, from `met` on."""
    raises, ups = ([s for s in said if s["what"] == what] for what in (RAISE, "up"))
    _fail(len(raises) != 1, f"{len(raises)} raises, not one")
    _fail(raises[0]["guid"] != who or raises[0]["ghost"] or not raises[0]["there"], f"another raise: {raises[0]}")
    _fail([up["guid"] for up in ups] != [who], f"{len(ups)} were up, not the one who was raised")
    after = ups[0]["ms"] - met
    _fail(not SOONEST_MS <= after <= LATEST_MS, f"the raise came after {after / 1000:.1f} s")
    _stands(said, ups[0])


def _wrong_raise(case: str, said: list[dict]) -> None:
    """What a raise's own line or its first reading says against it, in the cases with the switch on. Whole lines only:
    a number that was cut is another one. Who fell once more (`again`) did so in some other fight: how that one got up
    says nothing about the raise."""
    struck = {s["guid"]: s for s in said if s["what"] == "struck" and not s["torn"]}
    all_known = len(struck) == (5 if case == "4" else 1)
    released, raised, again = set(), set(), set()
    for i, s in enumerate(said):
        if s["torn"]:
            continue
        who = s.get("guid")
        if s["what"] == "down":
            again.add(who)
        elif s["what"] == "released":
            released.add(who)
        elif s["what"] == "up" and case != "3":
            _fail(who not in raised | again and not any(line["torn"] for line in said[:i]),
                  f"{who} was up, and by no raise")
        elif s["what"] == RAISE and case == "3":
            _fail(s["quiet_ms"] < ANKH_MS and struck.get(who, {}).get("self_res"),
                  "a raise before the ankh's time was up")
        elif s["what"] == RAISE:
            _fail(all_known and who not in struck.keys() | again, f"{who} was raised, and never struck")
            _fail(not s["there"], f"{who} was raised, and the teleport failed")
            _fail(s["quiet_ms"] < SOONEST_MS, f"{who} was raised after {s['quiet_ms']} ms of quiet")
            if who not in again:
                _fail(s["ghost"] if case != "4" else not s["ghost"] and who in released, f"{who}'s ghost: {s['ghost']}")
                _fail(case == "4" and who in raised, f"{who} was raised twice")
            raised.add(who)
            after = takewhile(lambda line: not line["torn"], said[i + 1:])
            if at := next((line for line in after if line["what"] == "stands" and line["guid"] == who), None):
                _beside(at)


def _down_at_the_end(case: str, said: list[dict]) -> None:
    """Who was struck and is dead or outside after the whole watch. Nothing that comes later explains it."""
    whole = [s for s in said if not s["torn"]]
    began, broken, struck, last = ([s for s in whole if s["what"] == what]
                                   for what in ("met", "broken", "struck", "last"))
    if len(began) == 1 and not broken:
        down = [s["guid"] for s in last if s["guid"] in {one["guid"] for one in struck}
                and s["ms"] - began[0]["ms"] >= WATCHED_MS[case] and not (s["alive"] and s["map"] == BLACKROCK)]
        _fail(down, f"dead or outside after five minutes: {sorted(down)}")


def _inexcusable(case: str, said: list[dict], steady: bool) -> None:
    """What is wrong however the run ended, and whatever the clock says: read from every line, torn ones included.
    `steady`: no tick was too long, so the clock can be believed."""
    def of(what, *keys):
        return [s for s in said if s["what"] == what and all(key in s for key in keys)]

    raises, ups = of(RAISE), of("up")
    lived = {s["guid"] for s in of("struck", "guid", "dead") if not s["dead"]}
    died = {s["guid"] for what in ("struck", "told") for s in of(what, "guid")} - lived
    died |= {s["guid"] for what in ("released", "down", "up") for s in of(what, "guid")}
    at_end = [s for s in of("last", "guid", "alive") if s["alive"] and s["guid"] in died]
    if case in SWITCHED_OFF:
        _fail(raises, "a raise, and the switch is off")
    if case == "1b":
        _fail(ups or at_end, "alive, and the switch is off")
    if case == "5":
        there = ups + of("stands") + [s for s in of("moved", "guid") if s["guid"] in died] + at_end
        _fail(any(s.get("map") == BLACKROCK for s in there), "alive in the dungeon")
    if case == "2":  # they are struck once the fight runs
        over = next((i for i, s in enumerate(said) if s["what"] in ("fight off", "met")), len(said))
        _fail(any(s["what"] in (RAISE, "up") for s in said[:over]), "a raise while the boss fought")
    if case in ("1a", "2") and len(raises) > 1:  # the rule fails these after another death too, so it says so
        second = max(i for i, s in enumerate(said) if s["what"] == RAISE)
        fell = [f"{s['guid']} died again at {s['ms'] / 1000:.1f} s" for s in said[:second]
                if s["what"] == "down" and not s["torn"]]
        raise Failed(f"{len(raises)} raises, not one" + (": " + ", ".join(fell) if fell else ""))
    if case == "4":
        by_it = {s["guid"] for s in of(RAISE, "guid")}
        ticks = [s["ms"] for s in of("up", "guid", "ms") if s["guid"] in by_it]
        _fail(len(set(ticks)) < len(ticks), f"two raises within one tick: {ticks}")
    if case not in SWITCHED_OFF:
        _wrong_raise(case, said)
    if steady and case in ("1a", "2", "4"):
        _down_at_the_end(case, said)


def _judge(case: str, status: dict, lines, whole: bool) -> None:
    said = [_read(line) for line in lines or []]
    gap = status.get("max_gap_ms")
    steady = type(gap) is int and gap <= TICK_MS
    _inexcusable(case, said, steady)
    for key, want in (("kind", KIND), ("state", "done"), ("failure", ""), ("cleanup", True)):
        _need(status.get(key) == want, f"{key} is {status.get(key)!r}")
    _need(steady, f"a world tick took {gap} ms")
    _need(lines is not None, "its lines aren't in the log")
    _need(whole, "the log breaks off before its end")
    for line, read in zip(lines, said):
        _need(not read["torn"], f"a line can't be read: {line[:80]}")

    def of(what):
        return [s for s in said if s["what"] == what]

    raises, ups, dead = of(RAISE), of("up"), of("struck")
    _need(dead and all(s["dead"] for s in dead), "nobody died")
    who, bots = dead[0]["guid"], {s["guid"] for s in of("last")}
    _need(len(bots) == 4, f"it has the end of {len(bots)} of the four bots")
    if case == "5":
        _need(any(s["guid"] == who for s in of("released")), "the bot was never released")
    if case == "2":
        _need(of("fight on") and of("fight off"), "the fight has no beginning or no end")
        _need(of("fight off")[0]["body"] > FAR_YD, "the body lay beside the owner already")
    if case == "3":
        _need(dead[0]["self_res"], "the ankh wasn't ready")
    if case == "4":
        _need(len(dead) == 5, f"{len(dead)} of five died")
        _need(of("owner back") and bots <= {s["guid"] for s in of("released")},
              "the owner didn't come back, or a bot was never released")
    _need(of("met"), "the case's condition never came")
    _need(len(of("met")) == 1 and not of("broken"), "the case's condition broke in between")
    met = of("met")[0]["ms"]
    _need(all(s["ms"] - met >= WATCHED_MS[case] for s in of("last")), "it ended too soon")
    if case in ("1a", "2"):
        _one_raise(said, who, met)
    elif case == "3":
        if raises:
            risen = next((up["ms"] for up in ups if said.index(up) > said.index(raises[0])), met)
            _fail(risen - met < ANKH_MS, "a raise before the ankh's time was up")
            raise Unknown("the limit raised it, not the ankh")
        _need(ups and ups[0]["guid"] == who and ups[0]["ms"] - met <= ANKH_MS, "the ankh raised nobody")
    elif case == "4":
        _fail(len(raises) != 4 or {s["guid"] for s in raises} != bots
              or not all(s["ghost"] and s["there"] for s in raises),
              f"{len(raises)} raises, not one for each of the four ghosts")
        _fail([up["guid"] for up in ups] != [s["guid"] for s in raises], "raises and bots that were up don't match")
        times = [up["ms"] for up in ups]
        first = times[0] - met
        _fail(not SOONEST_MS <= first <= LATEST_MS, f"the first raise came after {first / 1000:.1f} s")
        _fail(any(b - a < APART_MS for a, b in zip(times, times[1:])), f"two raises at once: {times}")
        for up in ups:
            _stands(said, up)


def judge(case: str, status: dict, lines, whole: bool = True) -> dict:
    """A run's verdict. `lines`: its own in the log, None without its start; `whole`: the log has its end."""
    found = dict(verdict="passed", why="")
    try:
        _judge(case, status, lines, whole)
    except Failed as why:
        found = dict(verdict="FAILED", why=str(why))
    except Unknown as why:
        found = dict(verdict="unknown", why=str(why))
    if case == "4":  # the PM looks at each one under a second
        ups = [s["ms"] for s in map(_read, lines or []) if s["what"] == "up" and "ms" in s]
        found["gaps_ms"] = [b - a for a, b in zip(ups, ups[1:])]
    return found


def line_of(run: dict) -> str:
    said = f"{run['case']}.{run['number']}: {run['verdict']} ({run['why'] or 'as written'})"
    if gaps := run.get("gaps_ms"):
        said += f"; raises {', '.join(map(str, gaps))} ms apart" + (", LOOK: under 1.0 s" if min(gaps) < 1000 else "")
    return said


def headline(report: dict) -> str:
    """It never says more than was played: a case that is left out here may have failed in another command."""
    cases = [case for case in CASES if case in report["cases"]]
    which = "all six cases" if len(cases) == len(CASES) else f"only {' and '.join(cases)} of its six cases"
    return f"Raise beside the owner, {which}: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})"


def play_all(cases, play) -> dict:
    """Each case twice, an unknown one once more. `play(case, number)` gives a run with its verdict."""
    answer = dict(ok=True, stopped=None, runs=[])
    for case in cases:
        passed = unknown = 0
        while passed < TIMES and unknown < 2:
            run = play(case, passed + unknown + 1)
            answer["runs"].append(run)
            if run["verdict"] == "FAILED":
                answer["ok"] = False
                if case == "5":
                    break
                passed += 1  # played; the others still tell something
            elif run["verdict"] == "unknown":
                unknown += 1
            else:
                passed += 1
        if passed < TIMES:
            answer["ok"] = False
            if case == "5":
                answer["stopped"] = "case 5 did not pass: the PM rules before any other case"
                break
    return answer


def settings_before(configs, bridge_port: int) -> dict[str, str]:
    """mod-leeroy's settings that a run changes, as they are. Refused: a build without the switch, a module that is on,
    and a guild bridge that isn't this realm's own, which the live guild's mind could dial."""
    found = read_conf(Path(configs) / CONF)
    keys = settings_for("5", dict(guild=0, owner=0))
    if missing := [key for key in keys if key not in found]:
        raise LayoutError(f"{CONF} has no {', '.join(missing)}: this build can't play the cases")
    if found["Leeroy.Enable"] != "0":
        raise LayoutError(f"{CONF}: Leeroy.Enable is {found['Leeroy.Enable']}; 'realm provision' sets it to 0")
    if (found.get("Leeroy.Bridge.Host"), found.get("Leeroy.Bridge.Port")) != ("127.0.0.1", str(bridge_port)):
        raise LayoutError(f"{CONF}: the bridge isn't this realm's own (127.0.0.1:{bridge_port})")
    return {key: found[key] for key in keys}


def settings_for(case: str, fixture: dict) -> dict[str, str]:
    return {"Leeroy.Enable": "1", "Leeroy.GuildId": str(fixture["guild"]), "Leeroy.HumanGuid": str(fixture["owner"]),
            "Leeroy.GroupRez.Enable": "1", "Leeroy.GroupRez.ReleaseSeconds": "60",
            SWITCH: "0" if case in SWITCHED_OFF else "1"}


def parse_status(said: str) -> dict:
    rows = [line.removeprefix("dojo-beside ") for line in said.splitlines() if line.startswith("dojo-beside ")]
    if len(rows) != 1:
        raise ValueError("the driver's status is missing or there twice")
    return json.loads(rows[0])


def _watched(layout, word: str, token: str, trace) -> dict:
    with world.ra(layout) as client:
        reply = client.command(f"dojo beside start {word} {token}")
        if "dojo beside: started" not in reply:
            raise world.WorldError(f"the driver refused: {reply.strip()}")
        deadline = time.monotonic() + WAIT_S
        while time.monotonic() < deadline:
            status = parse_status(client.command("dojo beside status"))
            trace.write(json.dumps(status | {"observed_at": time.time()}) + "\n")
            if status.get("state") in ("done", "cleanup_failed"):
                return status
            time.sleep(2)
        client.command("dojo beside abort")
    raise world.WorldError("the driver did not end")


def run(layout, cases=CASES, log=print) -> dict:
    if world.running(layout):
        raise world.WorldError(f"the cases need a stopped dedicated dojo realm{world.given_text(layout)}")
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    configured = json.loads((Path(layout.roots["build"]) / "dojo-configure.json").read_text(encoding="utf-8"))
    if not configured.get("offline_acceptance"):
        raise LayoutError("the cases need an OfflineAcceptance build")
    before = settings_before(layout.configs, layout.ports.get("leeroy"))
    source = raids.provenance(layout)
    offline._fixture_accounts(layout, log)
    out = Path(layout.data) / "runs" / f"{time.strftime('%Y%m%d_%H%M%S')}-beside-{uuid.uuid4().hex[:8]}"
    out.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(Path(layout.configs) / CONF, out / lent.COPY)  # should this command be killed while a run's are in

    report = dict(kind=KIND, format=1, ok=False, out=str(out), source=source, preflight=preflight, cases=list(cases),
                  stopped=None, runs=[])

    def save():
        (out / "report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")

    def record(case: str, number: int, token: str, status: dict, error: str | None) -> dict:
        """The run as its log tells it, whatever ended it: an error may have come after a fail."""
        lines, whole, kept = None, False, out / f"{case}-{number}" / "Server.log"
        if (layout.logs / "Server.log").is_file():
            shutil.copyfile(layout.logs / "Server.log", kept)
            with kept.open(encoding="utf-8", errors="replace") as text:
                lines, whole = own_lines(text, token)
        found = judge(case, status, lines, whole)
        if error and found["verdict"] != "FAILED":
            found.update(verdict="unknown", why=error)
        played = dict(case=case, number=number, token=token, status=status, lines=lines, whole=whole, error=error,
                      **found)
        report["runs"].append(played)
        save()
        log(f"case {line_of(played)}")
        return played

    def play(case: str, number: int) -> dict:
        folder = out / f"{case}-{number}"
        folder.mkdir()
        token, status, error = uuid.uuid4().hex, {}, "cut off"
        try:
            fixture, _ = offline.prepare_fixture(layout, log)
            offline._set(layout, CONF, settings_for(case, fixture))
            world.start(layout, log=log)
            with (folder / "status.jsonl").open("w", encoding="utf-8") as trace:
                status = _watched(layout, WORDS[case], token, trace)
            error = None
        except (world.WorldError, mysql.MysqlError, RaError, OSError, ValueError) as caught:
            error = str(caught) or type(caught).__name__
        finally:
            try:
                if world.running(layout):
                    world.stop(layout, log=log)
            finally:
                try:
                    if not world.running(layout):
                        offline._set(layout, CONF, before)
                finally:
                    played = record(case, number, token, status, error)
        return played

    try:
        report.update(play_all(cases, play))
    finally:
        save()
    return report
